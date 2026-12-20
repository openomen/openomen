"""
Performance: fan speeds, the profile (power mode + fan mode in one choice),
the two settings a profile is made of, for when no profile fits, and the
daemon's automatic changes (profile by power source, max fans when hot).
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

SWITCH = {False: "Off", True: "On"}
SOURCES = {"battery": "On battery", "ac": "Plugged in"}
TRIP_PRESETS = [80, 85, 90, 95]   # °C; a value set with the CLI gets its own button
DEFAULT_GAP_C = 10                # how far it has to cool before the fans go back
NO_DAEMON = ("These need the OpenOMEN daemon, which isn't running. "
             "Start it with: sudo openomen daemon enable")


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


def choice_row(layout, options, on_click, caption=None):
    """ A row of compact ChoiceBlocks {key: title}, optionally after a caption. Returns {key: block}. """
    row = compact_row(layout)
    if caption:
        text = label(caption, "Steel")
        text.setFixedWidth(96)
        row.addWidget(text)
    blocks = {}
    for key, title in options.items():
        block = ChoiceBlock(title, compact=True)
        block.setFixedWidth(block.sizeHint().width() + 12)
        block.clicked.connect(lambda _checked=False, k=key: on_click(k))
        row.addWidget(block)
        blocks[key] = block
    row.addStretch(1)
    return blocks, row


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
        self.build_automatic()

        self.gap(6)
        self.add_status()
        self.finish()

    def build_automatic(self):
        self.daemon = None       # the daemon's settings, None when it isn't running
        self.content.addWidget(section("Automatic"))
        self.content.addWidget(label("The OpenOMEN daemon makes these changes by itself, "
                                     "also while the app is closed.", "Steel", wrap=True))
        self.auto_note = label(NO_DAEMON, "Note", wrap=True)
        self.auto_note.setVisible(False)
        self.content.addWidget(self.auto_note)

        columns = self.row(48)
        source_col = QVBoxLayout()
        source_col.setSpacing(10)
        source_col.addWidget(section("Power source"))
        source_col.addWidget(label("Switch profile when you plug in or unplug.", "Steel", wrap=True))
        self.rules_switch, _ = choice_row(source_col, SWITCH, self.choose_rules_enabled)
        profile_titles = {key: PROFILES.get(key, (key.capitalize(),))[0] for key in power.COMBINED_PROFILES}
        self.rule_blocks = {}
        for source, caption in SOURCES.items():
            self.rule_blocks[source], _ = choice_row(
                source_col, profile_titles, lambda key, src=source: self.choose_rule_profile(src, key), caption)
        source_col.addStretch(1)
        columns.addLayout(source_col, 1)

        thermal_col = QVBoxLayout()
        thermal_col.setSpacing(10)
        thermal_col.addWidget(section("Temperature safety"))
        thermal_col.addWidget(label("Run the fans at max while the CPU is hot, until it has cooled down again.",
                                    "Steel", wrap=True))
        self.thermal_switch, _ = choice_row(thermal_col, SWITCH, self.choose_thermal_enabled)
        self.trip_blocks, self.trip_row = choice_row(
            thermal_col, {c: f"{c}°C" for c in TRIP_PRESETS}, self.choose_trip, "Max fans at")
        self._shown_trips = list(TRIP_PRESETS)
        self.thermal_state = label("", "Steel")
        thermal_col.addWidget(self.thermal_state)
        thermal_col.addStretch(1)
        columns.addLayout(thermal_col, 1)

    def auto_blocks(self):
        return [*self.rules_switch.values(), *self.thermal_switch.values(), *self.trip_blocks.values(),
                *(b for blocks in self.rule_blocks.values() for b in blocks.values())]

    def rebuild_trips(self, above):
        """ The preset temperatures, plus the current one when it was set to something else. """
        wanted = sorted(set(TRIP_PRESETS) | {above})
        if wanted == self._shown_trips:
            return
        self._shown_trips = wanted
        # Drop the old buttons (the caption stays at index 0).
        for block in self.trip_blocks.values():
            self.trip_row.removeWidget(block)
            block.deleteLater()
        self.trip_blocks = {}
        for i, c in enumerate(wanted):
            block = ChoiceBlock(f"{c}°C", compact=True)
            block.setFixedWidth(block.sizeHint().width() + 12)
            block.clicked.connect(lambda _checked=False, k=c: self.choose_trip(k))
            self.trip_row.insertWidget(1 + i, block)
            self.trip_blocks[c] = block

    # ---- showing state -------------------------------------------------

    def rebuild_modes(self):
        """ One button per power mode; only rebuilt when the list of modes changes. """
        if self.choices == self._shown_choices:
            return
        self._shown_choices = self.choices
        clear_layout(self.mode_row)
        self.mode_blocks = {}
        if not self.choices:
            self.mode_row.addWidget(label("This kernel doesn't expose power modes (needs Linux 5.16 or newer).",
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

    def show_automatic(self):
        d = self.daemon
        self.auto_note.setVisible(d is None)
        for block in self.auto_blocks():
            block.setEnabled(d is not None and not self.busy)
        if d is None:
            for block in self.auto_blocks():
                block.setChecked(False)
            self.thermal_state.setText("")
            return
        rules, thermal = d["rules"], d["thermal"]
        for key, block in self.rules_switch.items():
            block.setChecked(key == rules["enabled"])
        for source, blocks in self.rule_blocks.items():
            for key, block in blocks.items():
                block.setChecked(key == rules[source])
        for key, block in self.thermal_switch.items():
            block.setChecked(key == thermal["enabled"])
        self.rebuild_trips(thermal["above_c"])
        for c, block in self.trip_blocks.items():
            block.setEnabled(not self.busy)
            block.setChecked(c == thermal["above_c"])
        temp = d.get("temperature_c")
        if thermal["enabled"] and d.get("thermal_active"):
            text = f"Fans held at max until the CPU cools to {thermal['below_c']}°C"
            text += f" (now {temp:.0f}°C)." if temp is not None else "."
        elif thermal["enabled"]:
            text = f"Back to normal at {thermal['below_c']}°C."
            text += f" CPU now {temp:.0f}°C." if temp is not None else ""
        else:
            text = ""
        self.thermal_state.setText(text)

    def set_controls_enabled(self, enabled):
        for block in [*self.blocks.values(), *self.mode_blocks.values(), *self.fan_blocks.values()]:
            block.setEnabled(enabled)
        for block in self.auto_blocks():
            block.setEnabled(enabled and self.daemon is not None)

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

    def _change_automatic(self, action, value, what, update):
        """ Send a rules change; on success apply `update` to the shown settings right away. """
        def done(ok):
            if ok and self.daemon is not None:
                update(self.daemon)
            self.show_automatic()

        if self.daemon is None or not self.run_change(action, value, what, done):
            self.show_automatic()

    def choose_rules_enabled(self, enabled):
        r = (self.daemon or {}).get("rules")
        if not r or r["enabled"] == enabled:
            return self.show_automatic()
        self._change_automatic("rules", (enabled, r["battery"], r["ac"]), "the power source rule",
                               lambda d: d["rules"].update(enabled=enabled))

    def choose_rule_profile(self, source, key):
        r = (self.daemon or {}).get("rules")
        if not r or r[source] == key:
            return self.show_automatic()
        new = dict(r, **{source: key})
        self._change_automatic("rules", (new["enabled"], new["battery"], new["ac"]), "the power source rule",
                               lambda d: d["rules"].update(new))

    def choose_thermal_enabled(self, enabled):
        t = (self.daemon or {}).get("thermal")
        if not t or t["enabled"] == enabled:
            return self.show_automatic()
        self._change_automatic("thermal", (enabled, t["above_c"], t["below_c"]), "the temperature safety net",
                               lambda d: d["thermal"].update(enabled=enabled))

    def choose_trip(self, above):
        t = (self.daemon or {}).get("thermal")
        if not t or t["above_c"] == above:
            return self.show_automatic()
        gap = (t["above_c"] - t["below_c"]) or DEFAULT_GAP_C
        below = above - gap
        self._change_automatic("thermal", (t["enabled"], above, below), "the temperature safety net",
                               lambda d: d["thermal"].update(above_c=above, below_c=below))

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
        self.daemon = s.get("daemon")
        if not self.busy:
            self.show_state()
            self.show_automatic()
