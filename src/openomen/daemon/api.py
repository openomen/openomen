"""
The daemon's D-Bus API: names, the API version and error names.

Shared by the daemon and its clients (the CLI and the desktop app), so it
must not import jeepney or Qt.

    Bus name    io.github.openomen.Daemon   (on the system bus)
    Object      /io/github/openomen/Daemon
    Interface   io.github.openomen.Daemon1

Properties (read-only, no permission needed):
    Version     s   the daemon's OpenOMEN version, e.g. "0.7.0"
    ApiVersion  u   API_VERSION below

Methods:
    GetStatus() -> s                    JSON: {"schema_version", "fans", "power", "keyboard"}
    SetFanMode(s mode) -> s             "max" or "auto"
    SetPowerProfile(s profile) -> s     one of the machine's platform profiles
    ApplyProfile(s name) -> s           a combined profile: "gaming", "balanced", "quiet"
    SetKeyboardColors(as colors) -> s   4 zone colors, "#RRGGBB" or "RRGGBB"
    KeyboardOff() -> s
    GetSettings() -> s                  JSON, see Controller.settings() in controller.py
    SetRules(b enabled, s battery, s ac) -> s
                                        switch combined profile with the power source
    SetThermal(b enabled, u above_c, u below_c) -> s
                                        max fans at above_c, back at below_c

The daemon saves what it last set (power mode, fan mode, lighting) and its
rules, and applies them again at boot and after sleep.

The Set/Apply/Keyboard methods change settings and are checked with polkit
(ACTION_CHANGE_SETTINGS). They return a short message for the user. A
caller that can show a password prompt should set the D-Bus
ALLOW_INTERACTIVE_AUTHORIZATION flag on the call, and use a long reply
timeout, since the reply waits until the password is typed.

Signals:
    SettingsChanged(s what)             after a change; what is "fans", "power", "keyboard",
                                        "rules" or "thermal". Also sent when a rule or the
                                        temperature safety net changes something by itself.

Rules for changing the API (clients of a different version may be talking
to this daemon, e.g. a new desktop app before the daemon was restarted):
- Only add: new methods, properties, signals and JSON fields. Never change
  or remove existing ones within the same interface.
- Bump API_VERSION with every addition, so a client can check whether the
  daemon it found has what it needs.
- A change that can't be made by adding gets a new interface
  (io.github.openomen.Daemon2), served next to the old one for a while.

Errors carry one string: the lines of the OpenOMENError ("Error: ..."
first, then hints), joined with newlines. ERROR_CANCELLED means the user
closed the password prompt.
"""

from ..core.errors import NeedsRootError, OpenOMENError, UnsupportedError

BUS_NAME = "io.github.openomen.Daemon"
OBJECT_PATH = "/io/github/openomen/Daemon"
INTERFACE = "io.github.openomen.Daemon1"

API_VERSION = 1

# polkit action for every method that changes hardware
# (packaging/io.github.openomen.daemon.policy)
ACTION_CHANGE_SETTINGS = "io.github.openomen.daemon.change-settings"

ERROR_FAILED = "io.github.openomen.Error.Failed"
ERROR_UNSUPPORTED = "io.github.openomen.Error.Unsupported"
ERROR_NEEDS_ROOT = "io.github.openomen.Error.NeedsRoot"
ERROR_NOT_AUTHORIZED = "io.github.openomen.Error.NotAuthorized"
ERROR_CANCELLED = "io.github.openomen.Error.Cancelled"   # the user closed the password prompt
ERROR_INVALID_ARGS = "io.github.openomen.Error.InvalidArgs"


class Cancelled(OpenOMENError):
    """ The user closed the password prompt; apps can stay quiet about it. """
    kind = "cancelled"


class InvalidArgs(OpenOMENError):
    """ A call's arguments were out of range or unknown. """
    kind = "invalid_args"

_KIND_TO_ERROR = {
    UnsupportedError.kind: ERROR_UNSUPPORTED,
    NeedsRootError.kind: ERROR_NEEDS_ROOT,
    Cancelled.kind: ERROR_CANCELLED,
    InvalidArgs.kind: ERROR_INVALID_ARGS,
}
_ERROR_TO_CLASS = {
    ERROR_UNSUPPORTED: UnsupportedError,
    ERROR_NEEDS_ROOT: NeedsRootError,
    ERROR_CANCELLED: Cancelled,
    ERROR_INVALID_ARGS: InvalidArgs,
}


def error_name(error):
    """ The D-Bus error name for an OpenOMENError. """
    return _KIND_TO_ERROR.get(error.kind, ERROR_FAILED)


def error_text(error):
    """ The D-Bus error message for an OpenOMENError. """
    return "\n".join(error.lines)


def error_from_dbus(name, text):
    """ An OpenOMENError (of the matching kind) for a D-Bus error reply. """
    lines = [line for line in (text or "").split("\n") if line] or [f"Error: {name}"]
    return _ERROR_TO_CLASS.get(name, OpenOMENError)(*lines)
