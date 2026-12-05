"""
Root helper for the GUI: `openomen-gui --helper <action> <value>`.

The window runs as the normal user. When it needs to change a setting it
starts this mode through pkexec (see privileged.py), which asks for the
password and runs it as root. It never loads Qt, does one thing, prints one
JSON line and exits:

    {"ok": true, "message": "..."}
    {"ok": false, "error": {"kind", "exit_code", "message", "hints"}}

Only the actions in ACTIONS are accepted, each with a fixed set of values,
because anyone allowed to run this as root can pass it any arguments.
"""

import json
import sys

from ..core import fans
from ..core.errors import EXIT_USAGE, NeedsRootError, OpenOMENError
from ..core.runtime import is_root


def _fan_mode(mode):
    fans.set_fan_mode(mode)
    return fans.MODE_SET_MESSAGES[mode]


# action -> (function taking the value, allowed values)
ACTIONS = {
    "fan-mode": (_fan_mode, frozenset(fans.MODE_TO_RAW)),
}


def _reply(ok, **fields):
    print(json.dumps({"ok": ok, **fields}), flush=True)


def _fail(error):
    _reply(False, error=error.to_dict())
    return error.exit_code


def main(argv):
    if len(argv) != 2 or argv[0] not in ACTIONS:
        error = OpenOMENError("Error: Unknown helper command.",
                              "Usage: openomen-gui --helper <action> <value>",
                              "Actions: " + ", ".join(sorted(ACTIONS)))
        error.exit_code = EXIT_USAGE
        return _fail(error)

    action, value = argv
    run, allowed = ACTIONS[action]
    if value not in allowed:
        error = OpenOMENError(f"Error: Invalid value for {action}: {value!r}",
                              "Allowed: " + ", ".join(sorted(allowed)))
        error.exit_code = EXIT_USAGE
        return _fail(error)

    if not is_root():
        return _fail(NeedsRootError("Error: The helper must run as root.",
                                    "The app starts it through pkexec."))

    try:
        message = run(value)
    except OpenOMENError as e:
        return _fail(e)
    except Exception as e:  # report anything unexpected as JSON too
        return _fail(OpenOMENError(f"Error: {type(e).__name__}: {e}"))
    _reply(True, message=message)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
