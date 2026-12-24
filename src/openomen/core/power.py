""" Platform (power) profiles and combined (power + fan) profiles. """

import glob
import os

from . import fans, log
from .errors import NeedsRootError, OpenOMENError, UnsupportedError

# Linux 6.14+ exposes one class device per profile driver; older kernels
# only have the legacy ACPI files (which newer kernels keep as an aggregate).
CLASS_BASE = "/sys/class/platform-profile"
HP_DRIVER_NAME = "hp-wmi"
LEGACY_PROFILE_PATH = "/sys/firmware/acpi/platform_profile"
LEGACY_CHOICES_PATH = "/sys/firmware/acpi/platform_profile_choices"

# Combined profiles: name -> (platform profiles in order of preference, fan_mode).
# The first platform profile the machine actually offers is used, since boards
# expose different sets (e.g. 'quiet' vs 'cool' vs 'low-power').
COMBINED_PROFILES = {
    "gaming":   (["performance"],               "max"),
    "balanced": (["balanced"],                  "auto"),
    "quiet":    (["quiet", "low-power", "cool"], "auto"),
}

KERNEL_HINT = "Make sure your kernel supports platform profiles (Linux 5.16+)."


def _read_name(device_dir):
    try:
        with open(os.path.join(device_dir, "name"), 'r') as f:
            return f.read().strip()
    except IOError:
        return None


def profile_interface():
    """
    Where to read and write the platform profile:
        {"interface": "class" | "legacy", "driver": str|None,
         "profile_path": str, "choices_path": str}
    Prefers the hp-wmi device under /sys/class/platform-profile (or the only
    device there), then the legacy /sys/firmware/acpi files. When neither
    exists the legacy paths are returned, so error messages name a real path.
    """
    devices = [d for d in sorted(glob.glob(os.path.join(CLASS_BASE, "*")))
               if os.path.exists(os.path.join(d, "profile"))]
    named = [(d, _read_name(d)) for d in devices]
    chosen = next(((d, n) for d, n in named if n == HP_DRIVER_NAME), None)
    if chosen is None and len(named) == 1:
        chosen = named[0]
    if chosen is None and named and not os.path.exists(LEGACY_PROFILE_PATH):
        chosen = named[0]
    if chosen is not None:
        device_dir, name = chosen
        return {"interface": "class", "driver": name,
                "profile_path": os.path.join(device_dir, "profile"),
                "choices_path": os.path.join(device_dir, "choices")}
    return {"interface": "legacy", "driver": None,
            "profile_path": LEGACY_PROFILE_PATH, "choices_path": LEGACY_CHOICES_PATH}


def profile_path():
    return profile_interface()["profile_path"]


def choices_path():
    return profile_interface()["choices_path"]


def read_choices_file():
    """ Platform profile choices; raises OSError if the file can't be read. """
    with open(choices_path(), 'r') as f:
        return f.read().strip().split()


def _choices_error(e):
    """ A user-facing OpenOMENError for an OSError from read_choices_file(). """
    path = choices_path()
    if isinstance(e, FileNotFoundError):
        return UnsupportedError("Error: This machine does not expose platform profiles "
                                f"({path} is missing).",
                                "Power profiles are not supported on this laptop or kernel. " + KERNEL_HINT)
    if isinstance(e, PermissionError):
        return NeedsRootError(f"Error: Permission denied reading {path}.")
    return OpenOMENError(f"Error: Could not read {path}: {e.strerror or e}", KERNEL_HINT)


def read_power_profile_choices():
    """ Return the list of platform profiles this machine supports, or None if unreadable (logged). """
    try:
        return read_choices_file()
    except IOError as e:
        for line in _choices_error(e).lines:
            log.error(line)
        return None


def require_choices():
    """ The list of platform profiles, or raise (UnsupportedError when there are none). """
    try:
        return read_choices_file()
    except IOError as e:
        raise _choices_error(e)


def read_power_profile():
    """ Current platform profile, or None if unavailable (logged). """
    path = profile_path()
    if not os.path.exists(path):
        log.error("Error: platform_profile not found.")
        log.error(KERNEL_HINT)
        return None
    try:
        with open(path, 'r') as f:
            return f.read().strip()
    except IOError as e:
        log.error(f"Error reading power profile: {e}")
        return None


def get_power_status():
    """
    {"supported": bool, "current": str|None, "choices": [..]|None, "combined": [..],
     "interface": "class"|"legacy", "driver": str|None}
    Reads quietly (nothing logged); "supported" is False when the machine exposes
    no platform profiles at all. Callers decide how to report that.
    """
    iface = profile_interface()
    try:
        with open(iface["choices_path"], 'r') as f:
            choices = f.read().strip().split()
    except IOError:
        choices = None
    try:
        with open(iface["profile_path"], 'r') as f:
            current = f.read().strip() or None
    except IOError:
        current = None
    supported = choices is not None or current is not None
    return {
        "supported": supported,
        "current": current,
        "choices": choices,
        "combined": list(COMBINED_PROFILES.keys()),
        "interface": iface["interface"] if supported else None,
        "driver": iface["driver"] if supported else None,
    }


def validate_power_profile(profile):
    """ Return the normalised profile name, or raise if this machine doesn't offer it. """
    valid = require_choices()
    profile = profile.lower()
    if profile not in valid:
        raise OpenOMENError(f"Error: '{profile}' is not a valid profile.",
                            f"Available profiles: {', '.join(valid)}")
    return profile


def set_power_profile(profile):
    """ Set the platform profile. Needs root. Returns the profile that was set. """
    profile = validate_power_profile(profile)
    try:
        with open(profile_path(), 'w') as f:
            f.write(profile)
    except PermissionError:
        raise NeedsRootError("Error: Permission denied. Run with sudo.")
    except IOError as e:
        raise OpenOMENError(f"Error writing power profile: {e}")
    return profile


def resolve_combined_profile(name):
    """
    Validate a combined profile without touching hardware.
    Returns (name, platform_profile, fan_mode) or raises.
    """
    name = name.lower()
    if name not in COMBINED_PROFILES:
        raise OpenOMENError(f"Error: Unknown profile '{name}'.",
                            f"Available profiles: {', '.join(COMBINED_PROFILES.keys())}")
    preferred, fan_mode = COMBINED_PROFILES[name]

    choices = require_choices()
    platform_profile = next((p for p in preferred if p in choices), None)
    if platform_profile is None:
        raise UnsupportedError(f"Error: this machine offers none of {', '.join(preferred)} "
                               f"for the '{name}' profile.",
                               f"Available platform profiles: {', '.join(choices)}")
    fans.require_hwmon()
    return name, platform_profile, fan_mode


POWER_SUPPLY_BASE = "/sys/class/power_supply"


def _read_supply(supply_dir, name):
    try:
        with open(os.path.join(supply_dir, name), 'r') as f:
            return f.read().strip()
    except IOError:
        return None


def power_source():
    """
    "ac" when plugged in, "battery" when running on battery, None when it
    can't be told (no AC adapter or battery reported). Reads quietly.
    """
    supplies = sorted(glob.glob(os.path.join(POWER_SUPPLY_BASE, "*")))
    mains = [s for s in supplies if _read_supply(s, "type") == "Mains"]
    online = [_read_supply(s, "online") for s in mains]
    if "1" in online:
        return "ac"
    if "0" in online:
        return "battery"
    # No adapter to read: go by what the batteries say.
    statuses = [_read_supply(s, "status") for s in supplies if _read_supply(s, "type") == "Battery"]
    if "Discharging" in statuses:
        return "battery"
    if any(status in ("Charging", "Full", "Not charging") for status in statuses):
        return "ac"
    return None


def current_combined_profile(acpi_profile, fan_mode):
    """
    Name of the combined profile the given state matches ('gaming', ...), or None.
    `fan_mode` is 'max' / 'auto' as returned by fans.get_fan_status().
    """
    for name, (preferred, profile_fan_mode) in COMBINED_PROFILES.items():
        if acpi_profile in preferred and fan_mode == profile_fan_mode:
            return name
    return None


def apply_combined_profile(name):
    """
    Apply a combined profile (power mode + fan mode). Needs root.
    Stops on the first failure so a profile is never left half-applied
    unnoticed; the raised error (same kind as the cause) says how far it got.
    Returns {"name", "platform_profile", "fan_mode"}.
    """
    name, platform_profile, fan_mode = resolve_combined_profile(name)
    try:
        set_power_profile(platform_profile)
    except OpenOMENError as e:
        raise e.with_hint(f"Profile '{name}' was not applied; fan mode left unchanged.")
    try:
        fans.set_fan_mode(fan_mode)
    except OpenOMENError as e:
        raise e.with_hint(f"Profile '{name}' only partly applied: power profile is "
                          f"'{platform_profile}', but the fan mode could not be set.")
    return {"name": name, "platform_profile": platform_profile, "fan_mode": fan_mode}
