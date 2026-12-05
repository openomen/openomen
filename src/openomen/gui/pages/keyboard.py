from PySide6.QtWidgets import QGridLayout

from ...core import OpenOMENError, rgb
from ..widgets import ChoiceBlock, KeyboardPreview, Notice, clear_layout, label, section
from .base import Page


def safe_colors(profile):
    try:
        return ["#" + c for c in rgb.profile_colors(profile)]
    except OpenOMENError:
        return ["#000000"] * rgb.ZONE_COUNT


class KeyboardPage(Page):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.hardware = None
        self.enabled = False
        self.profile_blocks = {}

        self.no_hw = Notice()
        self.no_hw.setVisible(False)
        self.content.addWidget(self.no_hw)
        self.keyboard = KeyboardPreview()
        self.content.addWidget(self.keyboard)
        self.state_line = label("", "Steel")
        self.content.addWidget(self.state_line)

        lights = self.row(8)
        self.power_blocks = {}
        for state in ("on", "off"):
            block = ChoiceBlock(f"Lights {state}", compact=True)
            block.setFixedWidth(block.sizeHint().width())
            block.clicked.connect(lambda _checked=False, s=state: self.choose_power(s))
            lights.addWidget(block)
            self.power_blocks[state] = block
        lights.addStretch(1)

        self.gap()
        self.content.addWidget(section("Profiles"))
        self.content.addWidget(label("Saved as JSON files in ~/.config/openomen/rgb/profiles.", "Steel"))
        self.profile_list = QGridLayout()
        self.profile_list.setHorizontalSpacing(16)
        self.profile_list.setVerticalSpacing(16)
        self.content.addLayout(self.profile_list)
        self._state = None

        self.gap(6)
        self.add_status()
        self.finish()

    # ---- showing state -------------------------------------------------

    def show_power(self):
        for state, block in self.power_blocks.items():
            block.setChecked((state == "on") == self.enabled)
            block.update()

    def set_controls_enabled(self, enabled):
        enabled = enabled and bool(self.hardware)
        for block in self.power_blocks.values():
            block.setEnabled(enabled)
        for block in self.profile_blocks.values():
            block.setEnabled(enabled)

    def render(self, status):
        state = (status["enabled"], status["active_profile"], status["hardware"], repr(status["profiles"]))
        if state == self._state:
            return
        self._state = state
        self.hardware = status["hardware"]
        self.enabled = status["enabled"]

        if self.hardware:
            self.no_hw.setVisible(False)
        else:
            self.no_hw.set_text(
                "No keyboard lighting control found",
                "OpenOMEN can't change the keyboard lighting on this laptop. It needs an hp-wmi driver "
                "that provides <b style='color:#F2F2F0'>rgb_zones</b>, <b style='color:#F2F2F0'>keyboardleds</b> "
                "or <b style='color:#F2F2F0'>zone_colors</b>.<br>The preview below only shows how your saved "
                "profile would look.")
            self.no_hw.setVisible(True)

        profiles = status["profiles"]
        current = status["active_profile"]
        active = profiles.get(current) if current else None
        lit = bool(active) and self.enabled
        self.keyboard.set_state(safe_colors(active), lit)
        self.keyboard.set_available(bool(self.hardware))
        name = status["active_name"]
        self.state_line.setText(f"Lights {'on' if self.enabled else 'off'}"
                                + (f", showing {name}" if name and lit else "")
                                + (f" ({self.hardware})" if self.hardware else ""))
        self.show_power()

        clear_layout(self.profile_list)
        self.profile_blocks = {}
        columns = 3
        for i, (profile_id, profile) in enumerate(profiles.items()):
            block = ChoiceBlock(profile.get("name", profile_id),
                                profile.get("description", "") or f"{profile_id}.json",
                                swatches=safe_colors(profile))
            block.setChecked(profile_id == current)
            block.clicked.connect(lambda _checked=False, k=profile_id: self.choose_profile(k))
            self.profile_list.addWidget(block, i // columns, i % columns)
            self.profile_blocks[profile_id] = block
        for column in range(columns):
            self.profile_list.setColumnStretch(column, 1)
        if not profiles:
            self.profile_list.addWidget(label("No profiles yet.", "Steel"), 0, 0)
        self.set_controls_enabled(not self.busy)

    def refresh(self):
        """ Re-read the saved state right after a change instead of waiting for the next poll. """
        try:
            self.render(rgb.get_rgb_status())
        except Exception:  # the next poll will try again
            pass

    # ---- changes ---------------------------------------------------------

    def after_change(self, _ok):
        self._state = None  # redraw even if nothing changed (cancelled or failed)
        self.show_power()
        self.refresh()

    def show_profile(self, profile_id):
        for key, block in self.profile_blocks.items():
            block.setChecked(key == profile_id)

    def choose_profile(self, profile_id):
        current = self._state[1] if self._state else None
        if profile_id == current:
            self.show_profile(current)   # clicking the selected box doesn't unselect it
            return
        self.show_profile(profile_id)
        if not self.run_change("rgb-profile", profile_id, "the lighting", self.after_change):
            self.show_profile(current)

    def choose_power(self, state):
        if (state == "on") == self.enabled:
            self.show_power()
            return
        if not self.run_change("rgb-power", state, "the lights", self.after_change):
            self.show_power()

    # ---- polling ---------------------------------------------------------

    def update_snapshot(self, s):
        status = s.get("rgb")
        if status is None or self.busy:
            return
        self.render(status)
