"""
Talk to openomen-daemon from the CLI and the desktop app.

Both use the daemon when it's running, so changes need no sudo or pkexec,
and fall back to their old way (writing directly as root) when it isn't:

    daemon = client.connect()      # None when there's no usable daemon
    if daemon:
        message = daemon.set_fan_mode("max")

connect() returns None, without raising, when jeepney isn't installed, there
is no system bus, the daemon isn't running, or it is too old for this
client (state() tells these apart, for `openomen doctor` and the app).

Calls are blocking; the desktop app makes them on a worker thread.

Setting OPENOMEN_DAEMON_BUS=session talks to `openomen daemon run --session`
instead, for development.
"""

import os

from .. import VERSION
from ..core import rgb
from ..core.errors import OpenOMENError
from . import api

# The API version this client needs (see api.py: it only grows).
REQUIRED_API_VERSION = 1

# Seconds to wait for a reply. Changes can sit at a password prompt first.
READ_TIMEOUT = 10
CHANGE_TIMEOUT = 120

# state() values
RUNNING = "running"          # usable
OUTDATED = "outdated"        # running, but older than REQUIRED_API_VERSION
NOT_RUNNING = "not_running"  # nobody owns the bus name
NO_BUS = "no_bus"            # couldn't reach the bus
NO_LIBRARY = "no_library"    # jeepney isn't installed (running from a checkout)


def _bus():
    return "SESSION" if os.environ.get("OPENOMEN_DAEMON_BUS") == "session" else "SYSTEM"


class DaemonClient:
    """ A connection to a running daemon. Use connect() to get one. """

    def __init__(self, conn, version, api_version):
        self._conn = conn
        self.version = version
        self.api_version = api_version

    def close(self):
        try:
            self._conn.close()
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    # -------------------------------------------------------------- calls

    def _call(self, member, signature=None, body=(), change=False):
        from jeepney import DBusAddress, MessageType, new_method_call
        from jeepney.low_level import HeaderFields, MessageFlag

        address = DBusAddress(api.OBJECT_PATH, bus_name=api.BUS_NAME, interface=api.INTERFACE)
        msg = new_method_call(address, member, signature, body)
        if change:
            # Let polkit ask for a password when one is needed.
            msg.header.flags |= MessageFlag.allow_interactive_authorization
        try:
            reply = self._conn.send_and_get_reply(msg, timeout=CHANGE_TIMEOUT if change else READ_TIMEOUT)
        except TimeoutError:
            raise OpenOMENError("Error: The OpenOMEN daemon didn't answer in time.")
        except (OSError, ConnectionError) as e:
            raise OpenOMENError(f"Error: Lost the connection to the OpenOMEN daemon: {e}")
        if reply.header.message_type == MessageType.error:
            name = reply.header.fields.get(HeaderFields.error_name, "")
            text = reply.body[0] if reply.body and isinstance(reply.body[0], str) else ""
            raise api.error_from_dbus(name, text)
        return reply.body

    def get_status(self):
        import json
        return json.loads(self._call("GetStatus")[0])

    def set_fan_mode(self, mode):
        return self._call("SetFanMode", "s", (mode,), change=True)[0]

    def set_power_profile(self, profile):
        return self._call("SetPowerProfile", "s", (profile,), change=True)[0]

    def apply_profile(self, name):
        return self._call("ApplyProfile", "s", (name,), change=True)[0]

    def set_keyboard_colors(self, colors):
        return self._call("SetKeyboardColors", "as", (list(colors),), change=True)[0]

    def keyboard_off(self):
        return self._call("KeyboardOff", change=True)[0]

    def get_settings(self):
        """ {"rules", "thermal", "thermal_active", "temperature_c", "power_source", "saved"} """
        import json
        return json.loads(self._call("GetSettings")[0])

    def set_rules(self, enabled, battery, ac):
        return self._call("SetRules", "bss", (bool(enabled), battery, ac), change=True)[0]

    def set_thermal(self, enabled, above_c, below_c):
        return self._call("SetThermal", "buu", (bool(enabled), int(above_c), int(below_c)), change=True)[0]

    # ---------------------------------------------- keyboard, as the user
    # Lighting profiles live in the user's home, so the client (running as
    # that user) reads them and records the result; the daemon only gets
    # the colors.

    def set_rgb_profile(self, name):
        """ Show a profile and record it as active. Returns rgb.set_profile()'s dict. """
        profile_id, profile = rgb.resolve_profile(name)
        written = self.set_keyboard_colors(rgb.profile_colors(profile))
        rgb.save_active_profile(profile_id)
        return {"profile_id": profile_id, "name": profile.get("name", profile_id),
                "enabled": True, "written": written}

    def set_rgb_power(self, on):
        """ Lights on (with the active profile) or off. Returns rgb.set_power()'s dict. """
        if on:
            profile_id, profile = rgb.active_profile_for_power_on()
            written = self.set_keyboard_colors(rgb.profile_colors(profile))
        else:
            profile_id, profile = None, None
            written = self.keyboard_off()
        rgb.save_enabled(on)
        return {"profile_id": profile_id, "name": profile.get("name", profile_id) if profile else None,
                "enabled": on, "written": written}


def _open():
    """ (state, DaemonClient or None, daemon version or None). Never raises. """
    try:
        from jeepney import DBusAddress, MessageType, Properties
        from jeepney.bus_messages import message_bus
        from jeepney.io.blocking import open_dbus_connection
    except ImportError:
        return NO_LIBRARY, None, None
    try:
        conn = open_dbus_connection(_bus())
    except (OSError, KeyError, ValueError):
        # KeyError: no DBUS_SESSION_BUS_ADDRESS for the session bus
        return NO_BUS, None, None

    try:
        reply = conn.send_and_get_reply(message_bus.NameHasOwner(api.BUS_NAME), timeout=READ_TIMEOUT)
        if not reply.body[0]:
            conn.close()
            return NOT_RUNNING, None, None
        address = DBusAddress(api.OBJECT_PATH, bus_name=api.BUS_NAME, interface=api.INTERFACE)
        reply = conn.send_and_get_reply(Properties(address).get_all(), timeout=READ_TIMEOUT)
        if reply.header.message_type == MessageType.error:
            # Owns the name but doesn't have our properties: treat as too old.
            conn.close()
            return OUTDATED, None, None
        props = {name: value for name, (_sig, value) in reply.body[0].items()}
    except (OSError, TimeoutError):
        conn.close()
        return NO_BUS, None, None

    version, api_version = props.get("Version"), props.get("ApiVersion", 0)
    if api_version < REQUIRED_API_VERSION:
        conn.close()
        return OUTDATED, None, version
    return RUNNING, DaemonClient(conn, version, api_version), version


def connect():
    """ A DaemonClient for the running daemon, or None if there's no usable one. """
    return _open()[1]


def state():
    """
    {"state": RUNNING | OUTDATED | NOT_RUNNING | NO_BUS | NO_LIBRARY,
     "version": the daemon's version or None, "client_version": ours}
    """
    status, daemon, version = _open()
    if daemon:
        daemon.close()
    return {"state": status, "version": version, "client_version": VERSION}
