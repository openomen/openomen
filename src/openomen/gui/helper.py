"""
Root helper for the GUI: `openomen-desktop --helper <action> <value>`.

The window runs as the normal user. When it needs to change a setting it
starts this mode through pkexec (see privileged.py), which asks for the
password and runs it as root. It never loads Qt, does one thing, prints one
JSON line and exits:

    {"ok": true, "message": "..."}
    {"ok": false, "error": {"kind", "exit_code", "message", "hints"}}

Only the actions in ACTIONS are accepted, each with a known set of values,
because anyone allowed to run this as root can pass it any arguments.
"""

import contextlib
import json
import os
import re
import sys

from ..core import fans, power, rgb
from ..core.errors import EXIT_USAGE, NeedsRootError, OpenOMENError
from ..core.runtime import is_root, real_user, restore_child_library_path


def _fan_mode(mode):
    fans.set_fan_mode(mode)
    return fans.MODE_SET_MESSAGES[mode]


def _power_profile(profile):
    return f"Power mode set to {power.set_power_profile(profile)}."


def _power_apply(name):
    result = power.apply_combined_profile(name)
    return (f"Profile {result['name']} applied: power mode {result['platform_profile']}, "
            f"fans {result['fan_mode']}.")


@contextlib.contextmanager
def as_real_user():
    """
    Run the block with the invoking user's identity (from PKEXEC_UID / SUDO_USER).

    RGB profiles and state live in that user's home. Reading and writing them
    as root would follow any symlink the user planted there (state.json ->
    /etc/shadow), so all file work happens as the user and only the hardware
    write runs as root. Without a known user (a real root login) nothing changes.
    """
    pw = real_user()
    if pw is None:
        yield
        return
    groups = os.getgroups()
    home = os.environ.get("HOME")
    os.setgroups(os.getgrouplist(pw.pw_name, pw.pw_gid))
    os.setegid(pw.pw_gid)
    os.seteuid(pw.pw_uid)
    # core finds the config through real_user_home(), which falls back to
    # ~ once we no longer look like root; pkexec sets HOME=/root.
    os.environ["HOME"] = pw.pw_dir
    try:
        yield
    finally:
        os.seteuid(0)
        os.setegid(0)
        os.setgroups(groups)
        if home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = home


def _rgb_profile(name):
    with as_real_user():
        profile_id, profile = rgb.resolve_profile(name)
    rgb.require_rgb_hardware()
    rgb.apply_rgb_hardware(profile)
    with as_real_user():
        rgb.save_active_profile(profile_id)
    return f"Keyboard lighting set to {profile.get('name', profile_id)}."


def _rgb_power(state):
    on = state == "on"
    rgb.require_rgb_hardware()
    with as_real_user():
        profile = rgb.active_profile_for_power_on()[1] if on else None
    rgb.apply_rgb_hardware(profile)
    with as_real_user():
        rgb.save_enabled(on)
    return f"Keyboard lights turned {state}."


def _self_update(_value):
    # Imported here: only this action needs the network code.
    from .updates import self_update
    return self_update()


def _rgb_profile_ids():
    with as_real_user():
        return frozenset(rgb.list_rgb_profiles())


# action -> (function taking the value, allowed values). The allowed values are
# a set, or a function returning one when they depend on the machine (read
# from sysfs here, as root, never taken from the caller).
ACTIONS = {
    "fan-mode": (_fan_mode, frozenset(fans.MODE_TO_RAW)),
    "power-profile": (_power_profile, lambda: frozenset(power.require_choices())),
    "power-apply": (_power_apply, frozenset(power.COMBINED_PROFILES)),
    "rgb-profile": (_rgb_profile, _rgb_profile_ids),
    "rgb-power": (_rgb_power, frozenset({"on", "off"})),
    # Takes no version or URL: the helper finds and verifies the release itself.
    "self-update": (_self_update, frozenset({"latest"})),
}

# Every value is a short word (profile ids are file names, so they may use
# capitals and underscores); anything else is rejected before the action
# is even looked at.
VALUE_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")


def _reply(ok, **fields):
    print(json.dumps({"ok": ok, **fields}), flush=True)


def _fail(error):
    _reply(False, error=error.to_dict())
    return error.exit_code


def main(argv):
    # The release binary's bundled libraries must not leak into the programs
    # self-update runs (the new binary, bash, install).
    restore_child_library_path()
    if len(argv) != 2 or argv[0] not in ACTIONS:
        error = OpenOMENError("Error: Unknown helper command.",
                              "Usage: openomen-desktop --helper <action> <value>",
                              "Actions: " + ", ".join(sorted(ACTIONS)))
        error.exit_code = EXIT_USAGE
        return _fail(error)

    action, value = argv
    run, allowed = ACTIONS[action]
    if not VALUE_PATTERN.fullmatch(value):
        error = OpenOMENError(f"Error: Invalid value for {action}: {value!r}")
        error.exit_code = EXIT_USAGE
        return _fail(error)

    if not is_root():
        return _fail(NeedsRootError("Error: The helper must run as root.",
                                    "The app starts it through pkexec."))

    try:
        if callable(allowed):
            allowed = allowed()
        if value not in allowed:
            error = OpenOMENError(f"Error: Invalid value for {action}: {value!r}",
                                  "Allowed: " + ", ".join(sorted(allowed)))
            error.exit_code = EXIT_USAGE
            return _fail(error)
        message = run(value)
    except OpenOMENError as e:
        return _fail(e)
    except Exception as e:  # report anything unexpected as JSON too
        return _fail(OpenOMENError(f"Error: {type(e).__name__}: {e}"))
    _reply(True, message=message)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
