from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from .. import theme
from ..privileged import Cancelled, run_privileged
from ..widgets import label, set_color

MAX_CONTENT_WIDTH = 1180


class Page(QScrollArea):
    """ Scrollable page body; the top bar already names the page, so no title here. """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        inner = QWidget()
        inner.setObjectName("Chassis")
        self.setWidget(inner)
        self.content = QVBoxLayout(inner)
        self.content.setContentsMargins(32, 28, 32, 32)
        self.content.setSpacing(18)
        self.busy = False
        self.status = None

    def row(self, spacing=24):
        layout = QHBoxLayout()
        layout.setSpacing(spacing)
        self.content.addLayout(layout)
        return layout

    def gap(self, px=14):
        self.content.addSpacing(px)

    def read_only_note(self, what, command):
        """ One quiet line explaining how to change this until the app can. """
        w = label(f"{what} from here comes in the next update. Until then, run "
                  f"<b style='color:#F2F2F0'>{command}</b> in a terminal.", "Note", wrap=True)
        self.content.addWidget(w)
        return w

    def add_status(self):
        """ A line for "Waiting for permission…" and errors from changes. Hidden while empty. """
        self.status = label("", "Note", wrap=True)
        self.status.setVisible(False)
        self.content.addWidget(self.status)

    def show_status(self, text, error=False):
        self.status.setText(text)
        set_color(self.status, theme.RED if error else theme.STEEL)
        self.status.setVisible(bool(text))

    def set_controls_enabled(self, enabled):
        """ Override: enable/disable the page's buttons while a change runs. """

    def run_change(self, action, value, what, done):
        """
        Run a helper action as root (asks for the password). While it runs the
        page is busy: controls are disabled and snapshots shouldn't move the
        selection. Afterwards done(succeeded) is called; errors are shown as
        "Couldn't change <what>: ...". Returns False if a change is already running.
        """
        if self.busy:
            return False
        self.busy = True
        self.set_controls_enabled(False)
        self.show_status("Waiting for permission…")

        def finished(_message, error):
            self.busy = False
            self.set_controls_enabled(True)
            if error is None or isinstance(error, Cancelled):
                self.show_status("")
            else:
                hints = "".join(f"<br>{hint}" for hint in getattr(error, "hints", []))
                self.show_status(f"Couldn't change {what}: {error}{hints}", error=True)
            done(error is None)

        run_privileged(action, value, finished)
        return True

    def finish(self):
        self.content.addStretch(1)

    def update_snapshot(self, snapshot):
        """ Called with every poller snapshot (see poller.StatsPoller). """
