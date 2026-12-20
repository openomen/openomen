"""
openomen-daemon: the root service that owns the hardware.

Runs as root (started by systemd as `openomen daemon run`) and offers the API in
api.py on the system bus. Reads are open to everyone; every change is
checked with polkit first, so the bus policy only has to let callers talk
to us and the decision lives in one place (the polkit action).

What it does with the hardware (and the settings it saves, the rules and
the temperature safety net) lives in controller.py.

One asyncio loop handles everything. Each incoming call gets its own task,
so a caller sitting at a password prompt doesn't block the others. The
hardware write itself runs without awaiting anything, so two changes never
interleave.

`openomen daemon run --session` serves on the session bus instead, for
development: no polkit there, only the user running the daemon may make
changes, and writes fail unless that user is root.
"""

import asyncio
import json
import logging
import os
import signal
import sys
from xml.sax.saxutils import escape

from jeepney import DBusAddress, MatchRule, MessageType, new_error, new_method_call, new_method_return, new_signal
from jeepney.bus_messages import message_bus
from jeepney.io.asyncio import open_dbus_router
from jeepney.low_level import HeaderFields, MessageFlag

from .. import VERSION
from ..core import SCHEMA_VERSION, fans, power, rgb
from ..core.errors import EXIT_FAILURE, EXIT_NEEDS_ROOT, EXIT_OK, OpenOMENError
from . import api, controller

log = logging.getLogger("openomen.daemon")

PROPERTIES = "org.freedesktop.DBus.Properties"
INTROSPECTABLE = "org.freedesktop.DBus.Introspectable"
PEER = "org.freedesktop.DBus.Peer"

DBUS_UNKNOWN_METHOD = "org.freedesktop.DBus.Error.UnknownMethod"
DBUS_UNKNOWN_OBJECT = "org.freedesktop.DBus.Error.UnknownObject"
DBUS_UNKNOWN_INTERFACE = "org.freedesktop.DBus.Error.UnknownInterface"
DBUS_UNKNOWN_PROPERTY = "org.freedesktop.DBus.Error.UnknownProperty"
DBUS_PROPERTY_READ_ONLY = "org.freedesktop.DBus.Error.PropertyReadOnly"
DBUS_INVALID_ARGS = "org.freedesktop.DBus.Error.InvalidArgs"

POLKIT = DBusAddress("/org/freedesktop/PolicyKit1/Authority",
                     bus_name="org.freedesktop.PolicyKit1",
                     interface="org.freedesktop.PolicyKit1.Authority")
POLKIT_ALLOW_USER_INTERACTION = 0x1

# RequestName flag and replies
DBUS_NAME_FLAG_DO_NOT_QUEUE = 0x4
DBUS_REQUEST_NAME_REPLY_PRIMARY_OWNER = 1
DBUS_REQUEST_NAME_REPLY_ALREADY_OWNER = 4

RESUME_DELAY = 3  # seconds after waking before settings are applied again


class CallError(Exception):
    """ Reply to the current call with this D-Bus error. """

    def __init__(self, name, *lines):
        super().__init__(lines[0] if lines else name)
        self.name = name
        self.lines = list(lines)


# ------------------------------------------------------------------ methods
# Each runs Controller.<name> with the call's arguments (except GetStatus).
# Changes return a message for the user, like the CLI prints.

def get_status():
    return {
        "schema_version": SCHEMA_VERSION,
        "fans": fans.get_fan_status(),
        "power": power.get_power_status(),
        "keyboard": {"interface": rgb.detect_rgb_interface(),
                     "hardware": rgb.detect_rgb_hardware()},
    }


class Method:
    def __init__(self, func, args=(), out_sig="s", changes=None):
        self.func = func            # Controller method name, or a plain function
        self.args = args            # [(name, signature)], for checking and introspection
        self.in_sig = "".join(sig for _name, sig in args)
        self.out_sig = out_sig
        self.changes = changes      # None for reads; else what SettingsChanged reports


METHODS = {
    "GetStatus": Method(get_status),
    "GetSettings": Method("get_settings"),
    "SetFanMode": Method("set_fan_mode", [("mode", "s")], changes="fans"),
    "SetPowerProfile": Method("set_power_profile", [("profile", "s")], changes="power"),
    # A combined profile sets power and fans; clients refresh both on "power".
    "ApplyProfile": Method("apply_profile", [("name", "s")], changes="power"),
    "SetKeyboardColors": Method("set_keyboard_colors", [("colors", "as")], changes="keyboard"),
    "KeyboardOff": Method("keyboard_off", changes="keyboard"),
    "SetRules": Method("set_rules", [("enabled", "b"), ("battery", "s"), ("ac", "s")], changes="rules"),
    "SetThermal": Method("set_thermal", [("enabled", "b"), ("above_c", "u"), ("below_c", "u")],
                         changes="thermal"),
}

# name -> (signature, value)
DAEMON_PROPERTIES = {
    "Version": ("s", VERSION),
    "ApiVersion": ("u", api.API_VERSION),
}


def introspection_xml():
    lines = ['<!DOCTYPE node PUBLIC "-//freedesktop//DTD D-BUS Object Introspection 1.0//EN"',
             ' "http://www.freedesktop.org/standards/dbus/1.0/introspect.dtd">',
             "<node>",
             f'  <interface name="{api.INTERFACE}">']
    for name, method in METHODS.items():
        lines.append(f'    <method name="{name}">')
        # Signatures here are all single complete types ("s", "as"), one per argument.
        for arg, sig in method.args:
            lines.append(f'      <arg name="{arg}" type="{sig}" direction="in"/>')
        if method.out_sig:
            lines.append(f'      <arg name="result" type="{method.out_sig}" direction="out"/>')
        lines.append("    </method>")
    for name, (sig, _value) in DAEMON_PROPERTIES.items():
        # Constant for the life of the process: a new version means a restart.
        lines.append(f'    <property name="{name}" type="{sig}" access="read">'
                     '<annotation name="org.freedesktop.DBus.Property.EmitsChangedSignal" value="const"/>'
                     '</property>')
    lines += ['    <signal name="SettingsChanged">',
              '      <arg name="what" type="s"/>',
              "    </signal>",
              "  </interface>",
              f'  <interface name="{PROPERTIES}">',
              '    <method name="Get"><arg name="interface" type="s" direction="in"/>'
              '<arg name="name" type="s" direction="in"/><arg name="value" type="v" direction="out"/></method>',
              '    <method name="GetAll"><arg name="interface" type="s" direction="in"/>'
              '<arg name="properties" type="a{sv}" direction="out"/></method>',
              '    <method name="Set"><arg name="interface" type="s" direction="in"/>'
              '<arg name="name" type="s" direction="in"/><arg name="value" type="v" direction="in"/></method>',
              "  </interface>",
              f'  <interface name="{INTROSPECTABLE}">',
              '    <method name="Introspect"><arg name="xml" type="s" direction="out"/></method>',
              "  </interface>",
              f'  <interface name="{PEER}">',
              '    <method name="Ping"/>',
              '    <method name="GetMachineId"><arg name="machine_uuid" type="s" direction="out"/></method>',
              "  </interface>",
              "</node>"]
    return "\n".join(lines)


def parent_node_xml(path):
    """ Introspection for /, /io, ...: just the next node on the way to OBJECT_PATH. """
    prefix = path.rstrip("/") + "/"
    child = api.OBJECT_PATH[len(prefix):].split("/")[0]
    return f'<node>\n  <node name="{escape(child)}"/>\n</node>'


def machine_id():
    for path in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        try:
            with open(path) as f:
                return f.read().strip()
        except OSError:
            continue
    raise CallError("org.freedesktop.DBus.Error.FileNotFound", "No machine id")


# ------------------------------------------------------------------ service

class Daemon:
    def __init__(self, router, controller, session_bus=False):
        self.router = router
        self.controller = controller
        self.session_bus = session_bus
        self.wake = asyncio.Event()   # set when the automations' settings change

    async def call_bus(self, message):
        """ Send a method call and return the reply body; raise CallError on an error reply. """
        reply = await self.router.send_and_get_reply(message)
        if reply.header.message_type == MessageType.error:
            name = reply.header.fields.get(HeaderFields.error_name, "")
            text = reply.body[0] if reply.body and isinstance(reply.body[0], str) else ""
            raise CallError(name, text)
        return reply.body

    async def caller_uid(self, sender):
        return (await self.call_bus(message_bus.GetConnectionUnixUser(sender)))[0]

    async def authorize(self, msg, uid):
        """ Raise CallError unless the caller may change settings. """
        if uid == 0:
            return
        if self.session_bus:
            if uid != os.getuid():
                raise CallError(api.ERROR_NOT_AUTHORIZED, "Error: Not authorized.")
            return

        sender = msg.header.fields[HeaderFields.sender]
        # Only bring up a password prompt when the caller said it can wait for one.
        interactive = bool(msg.header.flags & MessageFlag.allow_interactive_authorization)
        check = new_method_call(POLKIT, "CheckAuthorization", "(sa{sv})sa{ss}us", (
            ("system-bus-name", {"name": ("s", sender)}),
            api.ACTION_CHANGE_SETTINGS,
            {},
            POLKIT_ALLOW_USER_INTERACTION if interactive else 0,
            "",
        ))
        try:
            authorized, challenge, details = (await self.call_bus(check))[0]
        except CallError as e:
            log.error(f"polkit check failed: {e.name}: {' '.join(e.lines)}")
            raise CallError(api.ERROR_NOT_AUTHORIZED,
                            "Error: Couldn't check permission to change settings.",
                            "Make sure polkit is installed and running.")
        if not authorized:
            if details.get("polkit.dismissed") == "true":
                raise CallError(api.ERROR_CANCELLED, "Error: Cancelled.")
            lines = ["Error: Not authorized to change OpenOMEN settings."]
            if challenge:
                lines.append("A password is needed; run the command again from your desktop session.")
            raise CallError(api.ERROR_NOT_AUTHORIZED, *lines)

    async def call_method(self, msg, member, body):
        method = METHODS.get(member)
        if method is None:
            raise CallError(DBUS_UNKNOWN_METHOD, f"No method {member} on {api.INTERFACE}")
        signature = msg.header.fields.get(HeaderFields.signature, "")
        if signature != method.in_sig:
            raise CallError(DBUS_INVALID_ARGS,
                            f"{member} takes ({method.in_sig}), got ({signature})")
        func = method.func if callable(method.func) else getattr(self.controller, method.func)
        if method.changes is None:
            return method.out_sig, (json.dumps(func(*body)),)

        uid = await self.caller_uid(msg.header.fields[HeaderFields.sender])
        await self.authorize(msg, uid)
        # No await from here to the reply: one change at a time.
        message = func(*body)
        log.info(f"uid {uid}: {member}({', '.join(map(repr, body))}): {message}")
        if method.changes in ("rules", "thermal"):
            self.wake.set()  # the automations' timing may have changed
        await self.emit("SettingsChanged", "s", (method.changes,))
        return method.out_sig, (message,)

    def properties_call(self, member, body):
        interface = body[0] if body else ""
        if interface not in (api.INTERFACE, ""):
            raise CallError(DBUS_UNKNOWN_INTERFACE, f"No interface {interface}")
        if member == "GetAll":
            return "a{sv}", (dict(DAEMON_PROPERTIES),)
        if member == "Get":
            name = body[1]
            if name not in DAEMON_PROPERTIES:
                raise CallError(DBUS_UNKNOWN_PROPERTY, f"No property {name}")
            return "v", (DAEMON_PROPERTIES[name],)
        if member == "Set":
            raise CallError(DBUS_PROPERTY_READ_ONLY, "All properties are read-only")
        raise CallError(DBUS_UNKNOWN_METHOD, f"No method {member} on {PROPERTIES}")

    async def dispatch(self, msg):
        """ The reply's (signature, body) for a method call, or raise CallError. """
        fields = msg.header.fields
        path = fields.get(HeaderFields.path, "")
        interface = fields.get(HeaderFields.interface)
        member = fields.get(HeaderFields.member, "")
        body = msg.body

        if interface == PEER:
            if member == "Ping":
                return None, ()
            if member == "GetMachineId":
                return "s", (machine_id(),)
            raise CallError(DBUS_UNKNOWN_METHOD, f"No method {member} on {PEER}")

        if path != api.OBJECT_PATH:
            on_the_way = api.OBJECT_PATH.startswith(path.rstrip("/") + "/")
            if on_the_way and interface == INTROSPECTABLE and member == "Introspect":
                return "s", (parent_node_xml(path),)
            raise CallError(DBUS_UNKNOWN_OBJECT, f"No object at {path}")

        if interface == INTROSPECTABLE:
            if member == "Introspect":
                return "s", (introspection_xml(),)
            raise CallError(DBUS_UNKNOWN_METHOD, f"No method {member} on {INTROSPECTABLE}")
        if interface == PROPERTIES:
            return self.properties_call(member, body)
        if interface in (api.INTERFACE, None):  # the interface field is optional in calls
            return await self.call_method(msg, member, body)
        raise CallError(DBUS_UNKNOWN_INTERFACE, f"No interface {interface}")

    async def handle(self, msg):
        try:
            signature, body = await self.dispatch(msg)
            reply = new_method_return(msg, signature, body)
        except CallError as e:
            reply = new_error(msg, e.name, "s", ("\n".join(e.lines),))
        except OpenOMENError as e:
            log.warning(f"{msg.header.fields.get(HeaderFields.member)}: {e}")
            reply = new_error(msg, api.error_name(e), "s", (api.error_text(e),))
        except Exception as e:  # never let one call take the daemon down
            log.exception("Unexpected error handling a call")
            reply = new_error(msg, api.ERROR_FAILED, "s", (f"Error: {type(e).__name__}: {e}",))
        if msg.header.flags & MessageFlag.no_reply_expected:
            return
        try:
            await self.router.send(reply)
        except Exception:
            log.exception("Couldn't send a reply")

    async def emit(self, name, signature, body):
        emitter = DBusAddress(api.OBJECT_PATH, interface=api.INTERFACE)
        try:
            await self.router.send(new_signal(emitter, name, signature, body))
        except Exception:
            log.exception(f"Couldn't send the {name} signal")


    async def monitor(self):
        """ Run the automations (power source rules, temperature safety net) while any is on. """
        while True:
            try:
                await asyncio.wait_for(self.wake.wait(), timeout=self.controller.interval())
            except TimeoutError:
                pass
            self.wake.clear()
            for what in self.controller.tick():
                await self.emit("SettingsChanged", "s", (what,))

    async def restore(self, reason):
        for what in self.controller.restore(reason):
            await self.emit("SettingsChanged", "s", (what,))

    async def watch_sleep(self):
        """ Apply the saved settings again after the laptop wakes up (logind's PrepareForSleep). """
        fields = dict(type="signal", interface="org.freedesktop.login1.Manager",
                      member="PrepareForSleep", path="/org/freedesktop/login1")
        try:
            # The bus resolves the well-known sender name; the local filter can't
            # (messages carry logind's unique name), so it matches without it.
            await self.call_bus(message_bus.AddMatch(MatchRule(sender="org.freedesktop.login1", **fields)))
        except CallError as e:
            log.warning(f"Can't watch for sleep, settings won't be restored after it: {e.name}")
            return
        with self.router.filter(MatchRule(**fields), queue=asyncio.Queue()) as signals:
            while True:
                (sleeping,) = (await signals.get()).body
                if not sleeping:
                    # Give the firmware a moment; it resets some settings on wake.
                    await asyncio.sleep(RESUME_DELAY)
                    await self.restore("After sleep")


async def request_name(router):
    """ Own BUS_NAME, or raise OpenOMENError when that's not possible. """
    reply = await router.send_and_get_reply(
        message_bus.RequestName(api.BUS_NAME, DBUS_NAME_FLAG_DO_NOT_QUEUE))
    if reply.header.message_type == MessageType.error:
        detail = reply.body[0] if reply.body else reply.header.fields.get(HeaderFields.error_name)
        raise OpenOMENError(f"Error: Couldn't take the D-Bus name {api.BUS_NAME}: {detail}",
                            "Is the D-Bus policy (io.github.openomen.Daemon.conf) installed?")
    if reply.body[0] not in (DBUS_REQUEST_NAME_REPLY_PRIMARY_OWNER,
                             DBUS_REQUEST_NAME_REPLY_ALREADY_OWNER):
        raise OpenOMENError("Error: openomen-daemon is already running.")


async def serve(session_bus=False):
    bus = "SESSION" if session_bus else "SYSTEM"
    state_path = os.environ.get("OPENOMEN_DAEMON_STATE") or (
        controller.session_state_path() if session_bus else controller.SYSTEM_STATE_PATH)
    async with open_dbus_router(bus) as router:
        await request_name(router)
        daemon = Daemon(router, controller.Controller(state_path), session_bus=session_bus)
        log.info(f"openomen-daemon {VERSION} (API {api.API_VERSION}) running on the {bus.lower()} bus, "
                 f"settings in {state_path}")

        loop = asyncio.get_running_loop()
        main_task = asyncio.current_task()
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            loop.add_signal_handler(sig, main_task.cancel)

        tasks = set()

        def start(coro):
            task = asyncio.create_task(coro)
            tasks.add(task)
            task.add_done_callback(tasks.discard)

        # Unbounded queue: the router drops messages that don't fit, and a
        # dropped call would leave its caller waiting for a reply.
        with router.filter(MatchRule(type="method_call"), queue=asyncio.Queue()) as calls:
            try:
                await daemon.restore("At start")
                start(daemon.monitor())
                if not session_bus:  # logind is on the system bus only
                    start(daemon.watch_sleep())
                while True:
                    start(daemon.handle(await calls.get()))
            except asyncio.CancelledError:
                log.info("Stopping")
            finally:
                for task in list(tasks):
                    task.cancel()


def main(session_bus=False):
    """ `openomen daemon run`: run until stopped. Returns the exit code. """
    logging.getLogger("openomen").setLevel(logging.INFO)
    if not session_bus and os.geteuid() != 0:
        print("Error: openomen-daemon must run as root (systemd starts it).",
              "Use 'openomen daemon run --session' to try it on the session bus.", sep="\n", file=sys.stderr)
        return EXIT_NEEDS_ROOT
    try:
        asyncio.run(serve(session_bus))
    except OpenOMENError as e:
        for line in e.lines:
            log.error(line)
        return e.exit_code
    except (ConnectionError, FileNotFoundError, KeyError) as e:
        # No bus to connect to (KeyError: DBUS_SESSION_BUS_ADDRESS unset).
        log.error(f"Error: Couldn't connect to the D-Bus {'session' if session_bus else 'system'} bus: {e}")
        return EXIT_FAILURE
    return EXIT_OK
