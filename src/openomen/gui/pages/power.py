from PySide6.QtWidgets import QHBoxLayout

from ...core import power
from ..widgets import ChoiceBlock, clear_layout, label, section
from .base import Page

PROFILES = {
    "gaming": ("Gaming", "Full performance with the fans at max, for games and long heavy loads."),
    "balanced": ("Balanced", "Balanced power with automatic fans. Good for everyday use."),
    "quiet": ("Quiet", "Lower power and automatic fans, so the laptop stays cool and quiet."),
}


def profile_detail(key):
    preferred, fan_mode = power.COMBINED_PROFILES[key]
    return f"Power mode {' or '.join(preferred)}, fans {fan_mode}"


class PowerPage(Page):
    def __init__(self, parent=None):
        super().__init__(parent)
        # Last state the hardware reported (or a change we just made).
        self.current = None      # platform profile, e.g. "balanced"
        self.choices = None      # platform profiles this machine offers
        self.fan_mode = "unknown"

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

        self.gap()
        self.content.addWidget(section("Power mode"))
        self.content.addWidget(label("The firmware's own power setting, without touching the fans. "
                                     "Which modes you get depends on the laptop.", "Steel", wrap=True))
        self.mode_row = QHBoxLayout()
        self.mode_row.setSpacing(8)
        self.content.addLayout(self.mode_row)
        self.mode_blocks = {}
        self._shown_choices = None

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
            block.update()
        for choice, block in self.mode_blocks.items():
            block.setChecked(choice == self.current)
            block.update()

    def set_controls_enabled(self, enabled):
        for block in list(self.blocks.values()) + list(self.mode_blocks.values()):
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

    # ---- polling ---------------------------------------------------------

    def update_snapshot(self, s):
        pw = s.get("power") or {}
        fan = s.get("fan") or {}
        self.current = pw.get("current")
        self.choices = pw.get("choices")
        self.fan_mode = fan.get("mode", "unknown")
        self.rebuild_modes()
        if not self.busy:
            self.show_state()
