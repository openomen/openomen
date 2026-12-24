"""
What the daemon does with the hardware, apart from D-Bus: every change, the
settings it saves, and the automations that run by themselves.

Saved settings (STATE_PATH, root-owned JSON):
- the last power mode, fan mode and keyboard lighting a client set. They
  are applied again when the daemon starts (at boot) and after sleep.
- rules: switch to a combined profile when the power source changes
  ("quiet" on battery, "balanced" on AC).
- thermal: the temperature safety net. When the CPU stays at or above
  above_c the fans go to max; once it stays at or below below_c they go
  back to the mode they had. The gap between the two, and needing a few
  readings in a row, keeps the fans from flipping back and forth.

Everything here is synchronous: the service calls it without awaiting in
between, so two changes never interleave.
"""

import json
import logging
import os

from ..core import cpu, fans, power, rgb
from ..core.errors import OpenOMENError
from .api import InvalidArgs

log = logging.getLogger("openomen.daemon")

SYSTEM_STATE_PATH = "/var/lib/openomen/state.json"   # systemd's StateDirectory=openomen

# How often the automations look, in seconds. Nothing is read at all while
# they're off.
THERMAL_INTERVAL = 2
RULES_INTERVAL = 5

# Readings in a row before the safety net acts: hot to trip, cool to release.
TRIP_READINGS = 2        # 4 s at or above above_c
RELEASE_READINGS = 5     # 10 s at or below below_c

THERMAL_MIN_C = 50
THERMAL_MAX_C = 105
THERMAL_MIN_GAP_C = 3

DEFAULT_SETTINGS = {
    "power_profile": None,      # last platform profile set, e.g. "balanced"
    "fan_mode": None,           # "max" / "auto"
    "keyboard": None,           # {"on": bool, "colors": ["RRGGBB" x4]}
    "rules": {"enabled": False, "battery": "quiet", "ac": "balanced"},
    "thermal": {"enabled": False, "above_c": 90, "below_c": 80},
}


def session_state_path():
    """ Where `openomen daemon run --session` keeps its settings (it isn't root). """
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(base, "openomen", "daemon-state.json")


def _quiet(read):
    """ Call a core read without its error logging (the automations read every few seconds). """
    logger = logging.getLogger("openomen")
    level = logger.level
    logger.setLevel(logging.CRITICAL)
    try:
        return read()
    finally:
        logger.setLevel(level)


def read_cpu_temperature():
    result = _quiet(cpu.find_cpu_temperature)
    return result["temperature_c"] if result else None


def _merge(defaults, saved):
    """ defaults with the saved values of the same keys (unknown keys dropped). """
    merged = {}
    for key, default in defaults.items():
        value = saved.get(key, default) if isinstance(saved, dict) else default
        if isinstance(default, dict) and isinstance(value, dict):
            value = _merge(default, value)
        merged[key] = value
    return merged


class Controller:
    def __init__(self, state_path):
        self.state_path = state_path
        self.settings = self._load()
        self.tripped = False         # the safety net is holding the fans at max
        self.temperature_c = None    # last reading, while the safety net is on
        self._hot = 0
        self._cool = 0
        self.source = None           # last power source seen: "ac" / "battery" / None

    # ---------------------------------------------------------- storage

    def _load(self):
        try:
            with open(self.state_path) as f:
                return _merge(DEFAULT_SETTINGS, json.load(f))
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            log.warning(f"Ignoring unreadable settings in {self.state_path}: {e}")
        return _merge(DEFAULT_SETTINGS, {})

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
            tmp = f"{self.state_path}.tmp"
            with open(tmp, "w") as f:
                json.dump(self.settings, f, indent=2)
            os.replace(tmp, self.state_path)
        except OSError as e:
            log.error(f"Couldn't save settings to {self.state_path}: {e}")

    # ---------------------------------------------------------- changes
    # Each returns a message for the user and saves what it set, but only
    # after the hardware took it.

    def _write_fans(self, mode):
        """ Set the fan mode, unless the safety net holds them at max. """
        if not self.tripped:
            fans.set_fan_mode(mode)

    def _held_note(self, mode):
        below = self.settings["thermal"]["below_c"]
        return (f" The fans stay at max until the CPU cools to {below}°C (temperature safety net); "
                f"then they go to {mode}.")

    def set_fan_mode(self, mode):
        if mode not in fans.MODE_TO_RAW:
            raise InvalidArgs(f"Error: Invalid fan mode {mode!r}.", "Use 'max' or 'auto'.")
        self._write_fans(mode)
        self.settings["fan_mode"] = mode
        self.save()
        if self.tripped and mode != "max":
            return f"Fan mode set to {mode}." + self._held_note(mode)
        return fans.MODE_SET_MESSAGES[mode]

    def set_power_profile(self, profile):
        profile = power.set_power_profile(profile)
        self.settings["power_profile"] = profile
        self.save()
        return f"Power mode set to {profile}."

    def apply_profile(self, name):
        name, platform_profile, fan_mode = power.resolve_combined_profile(name)
        if self.tripped:
            power.set_power_profile(platform_profile)
        else:
            power.apply_combined_profile(name)
        self.settings["power_profile"] = platform_profile
        self.settings["fan_mode"] = fan_mode
        self.save()
        message = f"Profile {name} applied: power mode {platform_profile}, fans {fan_mode}."
        if self.tripped and fan_mode != "max":
            message += self._held_note(fan_mode)
        return message

    def set_keyboard_colors(self, colors):
        if len(colors) != rgb.ZONE_COUNT:
            raise InvalidArgs(f"Error: Expected {rgb.ZONE_COUNT} zone colors, got {len(colors)}.")
        normalized = []
        for i, color in enumerate(colors):
            value = rgb.normalize_hex_color(color)
            if value is None:
                raise InvalidArgs(f"Error: Invalid color {color!r} for zone {i} (expected #RRGGBB).")
            normalized.append(value)
        rgb.apply_rgb_hardware({"zones": {str(i): c for i, c in enumerate(normalized)}})
        self.settings["keyboard"] = {"on": True, "colors": normalized}
        self.save()
        return "Keyboard lighting set to " + ", ".join("#" + c for c in normalized) + "."

    def keyboard_off(self):
        rgb.apply_rgb_hardware(None)
        colors = (self.settings["keyboard"] or {}).get("colors")
        self.settings["keyboard"] = {"on": False, "colors": colors}
        self.save()
        return "Keyboard lights turned off."

    def set_rules(self, enabled, battery, ac):
        for value in (battery, ac):
            if value not in power.COMBINED_PROFILES:
                raise InvalidArgs(f"Error: Unknown profile {value!r}.",
                                  f"Available profiles: {', '.join(power.COMBINED_PROFILES)}")
        self.settings["rules"] = {"enabled": bool(enabled), "battery": battery, "ac": ac}
        self.save()
        if not enabled:
            return "Power source rules turned off."
        message = f"Power source rules on: {battery} on battery, {ac} when plugged in."
        # Apply the rule for the current source right away.
        self.source = power.power_source()
        if self.source:
            try:
                self.apply_profile(self.settings["rules"][self.source])
                message += f" Applied {self.settings['rules'][self.source]} now."
            except OpenOMENError as e:
                message += f" Couldn't apply it now: {e.message}"
        return message

    def set_thermal(self, enabled, above_c, below_c):
        if not THERMAL_MIN_C <= below_c < above_c <= THERMAL_MAX_C:
            raise InvalidArgs(f"Error: Temperatures must be between {THERMAL_MIN_C} and {THERMAL_MAX_C}°C, "
                              "with the release temperature below the trip temperature.")
        if above_c - below_c < THERMAL_MIN_GAP_C:
            raise InvalidArgs(f"Error: Leave at least {THERMAL_MIN_GAP_C}°C between the two temperatures, "
                              "or the fans would flip back and forth.")
        self.settings["thermal"] = {"enabled": bool(enabled), "above_c": int(above_c), "below_c": int(below_c)}
        self.save()
        self._hot = self._cool = 0
        if not enabled:
            if self.tripped:
                self._release()
            self.temperature_c = None
            return "Temperature safety net turned off."
        return (f"Temperature safety net on: fans to max at {above_c}°C, "
                f"back to normal at {below_c}°C.")

    def get_settings(self):
        """ The JSON GetSettings returns. """
        return {
            "rules": dict(self.settings["rules"]),
            "thermal": dict(self.settings["thermal"]),
            "thermal_active": self.tripped,
            "temperature_c": self.temperature_c,
            "power_source": self.source if self.settings["rules"]["enabled"] else power.power_source(),
            "saved": {key: self.settings[key] for key in ("power_profile", "fan_mode", "keyboard")},
        }

    # ---------------------------------------------------------- restoring

    def restore(self, reason):
        """
        Apply the saved settings again (at start and after sleep). Each part
        on its own, so one missing interface doesn't stop the rest.
        Returns the list of what changed.
        """
        changed = []
        s = self.settings
        self.source = power.power_source()
        rule_profile = s["rules"][self.source] if s["rules"]["enabled"] and self.source else None

        def attempt(what, action, description):
            try:
                action()
                changed.append(what)
                log.info(f"{reason}: {description}")
            except OpenOMENError as e:
                log.warning(f"{reason}: couldn't restore {description}: {e.message}")

        if rule_profile:
            attempt("power", lambda: self.apply_profile(rule_profile),
                    f"profile {rule_profile} ({self.source} rule)")
        else:
            if s["power_profile"]:
                attempt("power", lambda: power.set_power_profile(s["power_profile"]),
                        f"power mode {s['power_profile']}")
            if s["fan_mode"]:
                attempt("fans", lambda: fans.set_fan_mode("max" if self.tripped else s["fan_mode"]),
                        f"fan mode {s['fan_mode']}")
        keyboard = s["keyboard"]
        if keyboard and keyboard.get("on") and keyboard.get("colors"):
            attempt("keyboard", lambda: rgb.apply_rgb_hardware(
                {"zones": {str(i): c for i, c in enumerate(keyboard["colors"])}}), "keyboard lighting")
        elif keyboard and not keyboard.get("on"):
            attempt("keyboard", lambda: rgb.apply_rgb_hardware(None), "keyboard lights off")
        return sorted(set(changed))

    # ---------------------------------------------------------- automations

    def interval(self):
        """ Seconds until the next tick(), or None when no automation is on. """
        if self.settings["thermal"]["enabled"]:
            return THERMAL_INTERVAL
        if self.settings["rules"]["enabled"]:
            return RULES_INTERVAL
        return None

    def tick(self):
        """ One look at the power source and temperature. Returns the list of what changed. """
        changed = []
        if self.settings["rules"]["enabled"]:
            changed += self._check_power_source()
        if self.settings["thermal"]["enabled"]:
            changed += self._check_temperature()
        return changed

    def _check_power_source(self):
        source = power.power_source()
        if source == self.source or source is None:
            return []
        previous, self.source = self.source, source
        if previous is None:
            return []  # first look after start: restore() already applied the rule
        profile = self.settings["rules"][source]
        try:
            self.apply_profile(profile)
        except OpenOMENError as e:
            log.warning(f"Power source is now {source}; couldn't apply {profile}: {e.message}")
            return []
        log.info(f"Power source is now {source}: applied {profile}")
        return ["power"]

    def _check_temperature(self):
        temp = read_cpu_temperature()
        self.temperature_c = temp
        if temp is None:
            return []
        thermal = self.settings["thermal"]
        if not self.tripped:
            self._hot = self._hot + 1 if temp >= thermal["above_c"] else 0
            if self._hot >= TRIP_READINGS:
                return self._trip(temp)
        else:
            self._cool = self._cool + 1 if temp <= thermal["below_c"] else 0
            if self._cool >= RELEASE_READINGS:
                return self._release(temp)
        return []

    def _trip(self, temp):
        self._hot = 0
        try:
            fans.set_fan_mode("max")
        except OpenOMENError as e:
            log.error(f"CPU at {temp:.0f}°C, but couldn't set the fans to max: {e.message}")
            return []
        self.tripped = True
        log.warning(f"CPU at {temp:.0f}°C: fans to max until it cools to "
                    f"{self.settings['thermal']['below_c']}°C")
        return ["fans"]

    def _release(self, temp=None):
        self._cool = 0
        self.tripped = False
        mode = self.settings["fan_mode"] or "auto"
        try:
            fans.set_fan_mode(mode)
        except OpenOMENError as e:
            log.error(f"Couldn't set the fans back to {mode}: {e.message}")
            return []
        log.info(f"CPU cooled{f' to {temp:.0f}°C' if temp is not None else ''}: fans back to {mode}")
        return ["fans"]
