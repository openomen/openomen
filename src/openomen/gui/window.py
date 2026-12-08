from PySide6.QtCore import QEasingCurve, QEvent, QPropertyAnimation, Qt
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QMainWindow, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from .. import VERSION
from . import motion
from .pages import KeyboardPage, OverviewPage, PerformancePage, SystemPage
from .poller import StatsPoller
from .update_ui import UpdateController
from .widgets import Mark, NavButton, NavIndicator, label

# Older names for pages, still accepted by --page.
PAGE_ALIASES = {"fans": "performance", "power": "performance"}


class TopBar(QFrame):
    def __init__(self, names, parent=None):
        super().__init__(parent)
        self.setObjectName("TopBar")
        self.setFixedHeight(57)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 0, 24, 0)
        layout.setSpacing(0)

        layout.addWidget(Mark(), 0, Qt.AlignVCenter)
        layout.addSpacing(11)
        wordmark = label("OpenOMEN", "Wordmark")
        layout.addWidget(wordmark, 0, Qt.AlignVCenter)
        layout.addSpacing(36)

        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for index, name in enumerate(names):
            button = NavButton(name)
            self.group.addButton(button, index)
            layout.addWidget(button, 0, Qt.AlignBottom)
        layout.addStretch(1)
        self.indicator = NavIndicator(self)
        self.indicator.hide()
        self.group.idToggled.connect(self._on_toggled)
        # Shown when a newer release is out; opens the update popup.
        self.update_button = QPushButton()
        self.update_button.setObjectName("RedButton")
        self.update_button.setCursor(Qt.PointingHandCursor)
        self.update_button.setVisible(False)
        layout.addWidget(self.update_button, 0, Qt.AlignVCenter)
        layout.addSpacing(14)
        layout.addWidget(label(f"Version {VERSION}", "Version"), 0, Qt.AlignVCenter)

    def _on_toggled(self, index, checked):
        if checked:
            self.indicator.move_under(self.group.button(index))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        current = self.group.checkedButton()
        if current:
            self.indicator.move_under(current, animate=False)

    def show_update(self, version_label):
        self.update_button.setText(f"Update to {version_label}")
        self.update_button.setVisible(bool(version_label))


class MainWindow(QMainWindow):
    def __init__(self, log_handler=None):
        super().__init__()
        self.setWindowTitle("OpenOMEN")
        self.resize(1160, 800)
        self.setMinimumSize(900, 620)

        self.pages = [
            ("Overview", OverviewPage()),
            ("Performance", PerformancePage()),
            ("Keyboard", KeyboardPage()),
            ("System", SystemPage(log_handler)),
        ]

        root = QWidget()
        root.setObjectName("Chassis")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.topbar = TopBar([name for name, _page in self.pages])
        layout.addWidget(self.topbar)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        for _name, page in self.pages:
            self.stack.addWidget(page)
        self.topbar.group.idClicked.connect(self.stack.setCurrentIndex)
        self.topbar.group.button(0).setChecked(True)
        self._fade = None
        self.stack.currentChanged.connect(self._fade_in)

        self.poller = StatsPoller(self)
        self.poller.updated.connect(self.on_snapshot)
        self.pages[0][1].wake_gpu.connect(self.poller.wake_gpu)
        self.poller.start()

        self.updates = UpdateController(self)
        self.updates.available.connect(self.topbar.show_update)
        self.topbar.update_button.clicked.connect(lambda: self.updates.show_dialog())
        self.updates.start()

    def _fade_in(self, index):
        """ Fade the page in when switching tabs. """
        if not motion.ENABLED:
            return
        if self._fade:
            self._fade.stop()
        page = self.stack.widget(index)
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        self._fade = QPropertyAnimation(effect, b"opacity", self)
        self._fade.setDuration(motion.PAGE_MS)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.setEasingCurve(QEasingCurve.OutCubic)
        # The effect renders the page offscreen; drop it once the fade is done.
        self._fade.finished.connect(lambda: page.setGraphicsEffect(None))
        self._fade.start()

    def show_page(self, name):
        name = PAGE_ALIASES.get(name.lower(), name.lower())
        for index, (page_name, _page) in enumerate(self.pages):
            if page_name.lower() == name:
                self.topbar.group.button(index).setChecked(True)
                self.stack.setCurrentIndex(index)

    def on_snapshot(self, snapshot):
        # Every page keeps its peak-hold history up to date, visible or not.
        for _name, page in self.pages:
            page.update_snapshot(snapshot)

    # Nobody sees the readings while the window is minimized or hidden, so don't
    # take them; coming back polls right away. Losing focus alone keeps polling.
    def _sync_polling(self):
        if self.isVisible() and not self.isMinimized():
            self.poller.resume()
        else:
            self.poller.pause()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange:
            self._sync_polling()

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_polling()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._sync_polling()

    def closeEvent(self, event):
        self.poller.stop()
        super().closeEvent(event)
