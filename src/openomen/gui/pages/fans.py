from PySide6.QtWidgets import QButtonGroup

from .. import theme
from ..privileged import Cancelled, run_privileged
from ..widgets import ChamferPanel, ChoiceBlock, ScaleMeter, label, section, set_color
from .base import Page

MODES = {
    "auto": ("Auto", "The BIOS sets fan speed from temperature. Quiet when the laptop is idle.",
             "openomen fan auto"),
    "max": ("Max", "Both fans run at full speed. Loud, but keeps temperatures down during long loads.",
            "openomen fan max"),
}


def rpm_tick(value):
    return "0" if value == 0 else f"{value / 1000:.0f}k"


class FansPage(Page):
    def __init__(self, parent=None):
        super().__init__(parent)
        panel = ChamferPanel()
        # Scale grows in 1000 rpm steps if a fan spins faster than 6000.
        self.scale = ScaleMeter(0, 6000, 1000, "rpm", tick_format=rpm_tick, auto_max_step=1000)
        self.scale.set_rows(["Fan 1", "Fan 2"])
        panel.body.addWidget(self.scale)
        self.content.addWidget(panel)

        self.gap()
        self.content.addWidget(section("Mode"))
        modes = self.row(16)
        self.blocks = {}
        group = QButtonGroup(self)
        for key, (title, description, command) in MODES.items():
            block = ChoiceBlock(title, description, command)
            block.clicked.connect(lambda _checked=False, k=key: self.choose(k))
            group.addButton(block)
            modes.addWidget(block, 1)
            self.blocks[key] = block
        self.status = label("", "Note", wrap=True)
        self.status.setVisible(False)
        self.content.addWidget(self.status)
        self.mode = "unknown"
        self.pending = None
        self.busy = False
        self.finish()

    def show_status(self, text, error=False):
        self.status.setText(text)
        set_color(self.status, theme.RED if error else theme.STEEL)
        self.status.setVisible(bool(text))

    def show_mode(self, mode):
        for key, block in self.blocks.items():
            block.setChecked(mode == key)
            block.update()

    def choose(self, key):
        if self.busy or key == self.mode:
            self.show_mode(self.mode)
            return
        self.busy = True
        self.pending = key
        for block in self.blocks.values():
            block.setEnabled(False)
        self.show_status("Waiting for permission…")
        run_privileged("fan-mode", key, self.finished)

    def finished(self, _message, error):
        self.busy = False
        for block in self.blocks.values():
            block.setEnabled(True)
        if error is None:
            self.mode = self.pending  # the helper read it back, so it's set
            self.show_status("")
        elif isinstance(error, Cancelled):
            self.show_status("")
        else:
            hints = "".join(f"<br>{hint}" for hint in getattr(error, "hints", []))
            self.show_status(f"Couldn't change the fan mode: {error}{hints}", error=True)
        self.show_mode(self.mode)

    def update_snapshot(self, s):
        fan = s.get("fan") or {"rpm": {}, "mode": "unknown"}
        for i, key in enumerate(("fan1", "fan2")):
            rpm = fan["rpm"].get(key)
            self.scale.set_value(i, rpm, "" if rpm is not None else "Not reported by this laptop")
        self.mode = fan["mode"]
        if not self.busy:
            self.show_mode(self.mode)
