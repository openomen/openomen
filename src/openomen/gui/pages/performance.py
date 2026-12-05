"""
Performance: fan speeds, the profile (power mode + fan mode in one choice),
and the two settings a profile is made of, for when no profile fits.
"""

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

from ...core import power
from ..widgets import ChamferPanel, ChoiceBlock, ScaleMeter, clear_layout, label, section
from .base import Page

PROFILES = {
    "gaming": ("Gaming", "Full performance with the fans at max, for games and long heavy loads."),
    "balanced": ("Balanced", "Balanced power with automatic fans. Good for everyday use."),
    "quiet": ("Quiet", "Lower power and automatic fans, so the laptop stays cool and quiet."),
}

FAN_MODES = {"auto": "Auto", "max": "Max"}


def profile_detail(key):
    preferred, fan_mode = power.COMBINED_PROFILES[key]
    return f"Power mode {' or '.join(preferred)}, fans {fan_mode}"


def rpm_tick(value):
    return "0" if value == 0 else f"{value / 1000:.0f}k"


def compact_row(layout):
    row = QHBoxLayout()
    row.setSpacing(8)
    layout.addLayout(row)
    return row


class PerformancePage(Page):
    def __init__(self, parent=None):
        super().__init__(parent)
        # Last state the hardware reported (or a change we just made).
        self.current = None      # platform profile, e.g. "balanced"
        self.choices = None      # platform profiles this machine offers
        self.fan_mode = "unknown"

        panel = ChamferPanel()
        # Scale grows in 1000 rpm steps if a fan spins faster than 6000.
        self.scale = ScaleMeter(0, 6000, 1000, "rpm", tick_format=rpm_tick, auto_max_step=1000)
        self.scale.set_rows(["Fan 1", "Fan 2"])
        panel.body.addWidget(self.scale)
        self.content.addWidget(panel)

        self.gap(6)
        self.content.addWidget(section("Profile"))
        self.content.addWidget(label("A profile sets the power mode and the fan mode together.", "Steel"))
        cards = self.row(16)
        self.blocks = {}
        for key in power.COMBINED_PROFILES:
            title, description = PROFILES.get(key, (key.capitalize(), ""))
            block = ChoiceBlock(title, description, profile_detail(key))
            block.clicked.connect(lambda _checked=False, k=key: self.choose_profile(k))
            cards.addWidget(block, 1)
            self.blocks[key] = block

        self.gap(6)
        settings = self.row(48)
        power_col = QVBoxLayout()
        power_col.setSpacing(10)
        power_col.addWidget(section("Power mode"))
        power_col.addWidget(label("The firmware's own power setting. Which modes you get depends on the laptop.",
                                  "Steel", wrap=True))
        self.mode_row = compact_row(power_col)
        power_col.addStretch(1)
        settings.addLayout(power_col, 1)
        self.mode_blocks = {}
        self._shown_choices = None

        fan_col = QVBoxLayout()
        fan_col.setSpacing(10)
        fan_col.addWidget(section("Fans"))
        fan_col.addWidget(label("Auto lets the BIOS follow the temperature. Max runs both fans at full speed.",
                                "Steel", wrap=True))
        fan_row = compact_row(fan_col)
        self.fan_blocks = {}
        for key, title in FAN_MODES.items():
            block = ChoiceBlock(title, compact=True)
            block.setFixedWidth(block.sizeHint().width() + 12)
            block.clicked.connect(lambda _checked=False, k=key: self.choose_fan_mode(k))
            fan_row.addWidget(block)
            self.fan_blocks[key] = block
        fan_row.addStretch(1)
        fan_col.addStretch(1)
        settings.addLayout(fan_col, 1)

        self.gap(6)
        self.add_status()
        self.finish()

    # ---- showing state -------------------------------------------------

    def rebuild_modes(self):
        """ One button per power mode; only rebuilt when the list of modes changes. """
        if self.choices == self._shown_choices:
            return
        self._shown_choices = self.choices
        clear_layout(self.mode_row)
        self.mode_blocks = {}
        if not self.choices:
            self.mode_row.addWidget(label("This kernel doesn't expose power modes (needs Linux 5.15 or newer).",
                                          "Steel"))
        for choice in self.choices or []:
            block = ChoiceBlock(choice.capitalize(), compact=True)
            block.setFixedWidth(block.sizeHint().width())
            block.setEnabled(not self.busy)
            block.clicked.connect(lambda _checked=False, c=choice: self.choose_mode(c))
            self.mode_row.addWidget(block)
            self.mode_blocks[choice] = block
        self.mode_row.addStretch(1)

    def show_state(self):
        active = power.current_combined_profile(self.current, self.fan_mode)
        for key, block in self.blocks.items():
            block.setChecked(key == active)
        for choice, block in self.mode_blocks.items():
            block.setChecked(choice == self.current)
        for key, block in self.fan_blocks.items():
            block.setChecked(key == self.fan_mode)

    def set_controls_enabled(self, enabled):
        for block in [*self.blocks.values(), *self.mode_blocks.values(), *self.fan_blocks.values()]:
            block.setEnabled(enabled)

    # ---- changes ---------------------------------------------------------

    def choose_profile(self, key):
        if key == power.current_combined_profile(self.current, self.fan_mode):
            self.show_state()
            return
        preferred, fan_mode = power.COMBINED_PROFILES[key]

        def done(ok):
            if ok:
                # Same choice the helper made: the first preferred mode on offer.
                self.current = next((p for p in preferred if p in (self.choices or [])), self.current)
                self.fan_mode = fan_mode
            self.show_state()

        if not self.run_change("power-apply", key, "the profile", done):
            self.show_state()

    def choose_mode(self, choice):
        if choice == self.current:
            self.show_state()
            return

        def done(ok):
            if ok:
                self.current = choice
            self.show_state()

        if not self.run_change("power-profile", choice, "the power mode", done):
            self.show_state()

    def choose_fan_mode(self, key):
        if key == self.fan_mode:
            self.show_state()
            return

        def done(ok):
            if ok:
                self.fan_mode = key  # the helper read it back, so it's set
            self.show_state()

        if not self.run_change("fan-mode", key, "the fan mode", done):
            self.show_state()

    # ---- polling ---------------------------------------------------------

    def update_snapshot(self, s):
        fan = s.get("fan") or {"rpm": {}, "mode": "unknown"}
        for i, key in enumerate(("fan1", "fan2")):
            rpm = fan["rpm"].get(key)
            self.scale.set_value(i, rpm, "" if rpm is not None else "Not reported by this laptop")
        pw = s.get("power") or {}
        self.current = pw.get("current")
        self.choices = pw.get("choices")
        self.fan_mode = fan.get("mode", "unknown")
        self.rebuild_modes()
        if not self.busy:
            self.show_state()
