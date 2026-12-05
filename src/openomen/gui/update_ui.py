"""
"New version" popup and the background update check.

UpdateController checks GitHub a few seconds after start and then every few
hours. When there is a newer release it shows the popup once per version
(after "Later" it stays quiet for that version) and tells the window to show
its "Update to X" button, which opens the same popup again.
"""

import os

from PySide6.QtCore import QObject, QProcess, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QPushButton, QVBoxLayout

from .. import VERSION
from ..core import log
from . import theme, updates
from .poller import run_in_background
from .privileged import Cancelled, run_privileged
from .widgets import label, set_color

FIRST_CHECK_MS = 4000
CHECK_EVERY_MS = 12 * 60 * 60 * 1000


class UpdateDialog(QDialog):
    def __init__(self, release, kind, parent=None):
        super().__init__(parent)
        self.release = release
        self.kind = kind
        self.busy = False
        self.done_updating = False
        self.setObjectName("Chassis")
        self.setWindowTitle("Update available")
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 22)
        layout.setSpacing(10)
        self.title = label("", "Section")
        layout.addWidget(self.title)
        self.body = label("", wrap=True)
        self.body.setTextFormat(Qt.RichText)
        self.body.setOpenExternalLinks(True)
        layout.addWidget(self.body)
        self.status = label("", "Note", wrap=True)
        self.status.setVisible(False)
        layout.addWidget(self.status)
        layout.addSpacing(8)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.secondary = QPushButton()
        self.primary = QPushButton()
        self.primary.setObjectName("RedButton")
        buttons.addWidget(self.secondary)
        buttons.addWidget(self.primary)
        # Each state sets what the two buttons do.
        self._actions = {self.primary: None, self.secondary: None}
        self.primary.clicked.connect(lambda: self._actions[self.primary]())
        self.secondary.clicked.connect(lambda: self._actions[self.secondary]())
        layout.addLayout(buttons)
        self.show_available()

    # ---- states ------------------------------------------------------------

    def _set_buttons(self, primary=None, secondary=None):
        for button, spec in ((self.primary, primary), (self.secondary, secondary)):
            button.setVisible(spec is not None)
            button.setEnabled(True)
            if spec:
                button.setText(spec[0])
                self._actions[button] = spec[1]
        if primary:
            self.primary.setDefault(True)

    def _show_status(self, text, error=False):
        self.status.setText(text)
        set_color(self.status, theme.RED if error else theme.STEEL)
        self.status.setVisible(bool(text))

    def show_available(self):
        self.title.setText(f"OpenOMEN {self.release['label']} is available")
        page = self.release.get("page")
        notes = (f" <a href='{page}' style='color:{theme.WHITE}'>See what's new</a>" if page else "")
        text = f"You have {VERSION}.{notes}"
        if self.kind == "tarball":
            self.body.setText(text)
            self._set_buttons(primary=("Update now", self.start_update), secondary=("Later", self.reject))
        elif self.kind == "apt":
            self.body.setText(f"{text}<br><br>You installed OpenOMEN with APT, so update it there: "
                              "<b>sudo apt update &amp;&amp; sudo apt upgrade</b>")
            self._set_buttons(primary=("OK", self.reject))
        elif self.kind == "source":
            self.body.setText(f"{text}<br><br>You're running OpenOMEN from source. "
                              "Pull the latest code to update.")
            self._set_buttons(primary=("OK", self.reject))
        else:
            self.body.setText(f"{text}<br><br>This copy can't update itself. Download the new version "
                              "from the release page.")
            self._set_buttons(primary=("OK", self.reject))

    def start_update(self):
        self.busy = True
        self.primary.setEnabled(False)
        self.secondary.setEnabled(False)
        self._show_status("Waiting for permission…")
        # The helper reports back once; show progress after the password step.
        QTimer.singleShot(1500, lambda: self.busy and self._show_status(
            f"Downloading and installing {self.release['label']}. This can take a minute…"))
        run_privileged("self-update", "latest", self.finished)

    def finished(self, _message, error):
        self.busy = False
        if isinstance(error, Cancelled):
            self._show_status("")
            self.show_available()
            return
        if error is not None:
            hints = "".join(f"<br>{hint}" for hint in getattr(error, "hints", []))
            self._show_status(f"Couldn't update: {error}{hints}", error=True)
            self.show_available()
            return
        self._show_status("")
        self.title.setText(f"OpenOMEN {self.release['label']} is installed")
        self.body.setText("Restart OpenOMEN to start using it.")
        self._set_buttons(primary=("Restart now", self.restart), secondary=("Later", self.accept))
        self.done_updating = True

    def restart(self):
        binary = updates.installed_binary()
        if binary:
            # A fresh start for the new binary's bootloader, not our unpacked copy.
            os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
            QProcess.startDetached(binary, [])
        QApplication.quit()

    def reject(self):
        if not self.busy:  # don't close while the update runs
            super().reject()


class UpdateController(QObject):
    """
    Runs the checks and owns the popup. `available(label)` drives the top-bar
    button: a version label shows it, "" hides it.
    """

    available = Signal(str)

    def __init__(self, parent_window):
        super().__init__(parent_window)
        self.window = parent_window
        self.release = None
        self.dialog = None
        self.updated = False
        self.timer = QTimer(self)
        self.timer.setInterval(CHECK_EVERY_MS)
        self.timer.timeout.connect(self.check)

    def start(self):
        QTimer.singleShot(FIRST_CHECK_MS, self.check)
        self.timer.start()

    def check(self):
        if self.updated:
            return
        run_in_background(updates.check_for_update, self.checked)

    def checked(self, release, error):
        if error is not None:
            # Offline, rate-limited, or no release with the desktop app yet: try again later.
            log.debug(f"Update check failed: {error}")
            return
        if release is None:
            return
        is_new = self.release is None or release["version"] != self.release["version"]
        self.release = release
        self.available.emit(release["label"])
        if is_new and release["label"] != updates.skipped_version():
            self.show_dialog(remember_later=True)

    def show_dialog(self, remember_later=False):
        if self.release is None or (self.dialog is not None and self.dialog.isVisible()):
            return
        self.dialog = UpdateDialog(self.release, updates.install_kind(), self.window)
        result = self.dialog.exec()
        if self.dialog.done_updating:
            self.updated = True
            self.available.emit("")  # nothing left to update until a restart
        elif result == QDialog.Rejected and remember_later:
            # "Later" on the automatic popup: don't pop up again for this version.
            updates.skip_version(self.release["label"])
