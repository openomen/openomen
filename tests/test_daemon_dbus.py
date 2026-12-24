"""
The daemon over D-Bus: starts `openomen daemon run --session` and talks to
it through the same client the CLI and the app use.

Needs jeepney and a session bus (run the tests under `dbus-run-session`);
skipped otherwise. The daemon isn't root here, so hardware writes fail,
which also tests that those errors reach the client intact.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock

import support

try:
    import jeepney  # noqa: F401
    HAVE_JEEPNEY = True
except ImportError:
    HAVE_JEEPNEY = False

from openomen import VERSION
from openomen.core.errors import OpenOMENError
from openomen.daemon import api, client

START_TIMEOUT = 15


def daemon_command(*args):
    code = ("import sys; sys.path.insert(0, %r); from openomen.cli import main; "
            "sys.exit(main(['daemon', 'run', '--session']))" % support.SRC)
    return [sys.executable, "-c", code, *args]


@unittest.skipUnless(HAVE_JEEPNEY, "jeepney isn't installed")
@unittest.skipUnless(os.environ.get("DBUS_SESSION_BUS_ADDRESS"), "no session bus (use dbus-run-session)")
class DaemonOverDBusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.state_path = os.path.join(cls.tmp.name, "state.json")
        cls.env = dict(os.environ, OPENOMEN_DAEMON_BUS="session", OPENOMEN_DAEMON_STATE=cls.state_path)
        cls.saved_env = {k: os.environ.get(k) for k in ("OPENOMEN_DAEMON_BUS", "OPENOMEN_DAEMON_STATE")}
        os.environ.update(OPENOMEN_DAEMON_BUS="session", OPENOMEN_DAEMON_STATE=cls.state_path)

        if client.state()["state"] != client.NOT_RUNNING:
            raise unittest.SkipTest("another openomen-daemon already owns the name on this bus")
        cls.log = open(os.path.join(cls.tmp.name, "daemon.log"), "w+")
        cls.proc = subprocess.Popen(daemon_command(), env=cls.env, stdout=cls.log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + START_TIMEOUT
        while client.state()["state"] != client.RUNNING:
            if cls.proc.poll() is not None or time.monotonic() > deadline:
                cls.stop_daemon()
                raise RuntimeError("the daemon didn't start:\n" + cls.daemon_log())
            time.sleep(0.1)

    @classmethod
    def stop_daemon(cls):
        if cls.proc.poll() is None:
            cls.proc.terminate()
            cls.proc.wait(timeout=10)

    @classmethod
    def daemon_log(cls):
        cls.log.flush()
        cls.log.seek(0)
        return cls.log.read()

    @classmethod
    def tearDownClass(cls):
        cls.stop_daemon()
        cls.log.close()
        cls.tmp.cleanup()
        for key, value in cls.saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def setUp(self):
        self.daemon = client.connect()
        self.assertIsNotNone(self.daemon, self.daemon_log())
        self.addCleanup(self.daemon.close)

    def test_version_and_api(self):
        self.assertEqual(self.daemon.version, VERSION)
        self.assertGreaterEqual(self.daemon.api_version, client.REQUIRED_API_VERSION)
        self.assertEqual(client.state(), {"state": client.RUNNING, "version": VERSION,
                                          "client_version": VERSION})

    def test_status(self):
        status = self.daemon.get_status()
        self.assertEqual(set(status), {"schema_version", "fans", "power", "keyboard"})
        self.assertIn("supported", status["fans"])
        self.assertIn("supported", status["power"])

    def test_invalid_arguments_come_back_as_invalid_args(self):
        with self.assertRaises(api.InvalidArgs):
            self.daemon.set_fan_mode("turbo")
        with self.assertRaises(api.InvalidArgs):
            self.daemon.set_keyboard_colors(["ff0000"])
        with self.assertRaises(api.InvalidArgs):
            self.daemon.set_thermal(True, 90, 89)
        with self.assertRaises(api.InvalidArgs):
            self.daemon.set_rules(True, "quiet", "turbo")

    def test_hardware_errors_reach_the_client(self):
        # Not root (and in CI, no OMEN hardware): the write fails in the daemon.
        with self.assertRaises(OpenOMENError) as caught:
            self.daemon.set_fan_mode("max")
        self.assertNotIsInstance(caught.exception, api.InvalidArgs)
        self.assertTrue(caught.exception.message)

    def test_rules_and_thermal_are_saved(self):
        self.daemon.set_rules(True, "quiet", "gaming")
        self.daemon.set_thermal(True, 92, 82)
        settings = self.daemon.get_settings()
        self.assertEqual(settings["rules"], {"enabled": True, "battery": "quiet", "ac": "gaming"})
        self.assertEqual(settings["thermal"], {"enabled": True, "above_c": 92, "below_c": 82})
        with open(self.state_path) as f:
            saved = json.load(f)
        self.assertEqual(saved["thermal"]["above_c"], 92)

        self.daemon.set_rules(False, "quiet", "gaming")
        self.daemon.set_thermal(False, 92, 82)
        settings = self.daemon.get_settings()
        self.assertFalse(settings["rules"]["enabled"])
        self.assertFalse(settings["thermal"]["enabled"])

    def test_introspection_lists_the_api(self):
        from jeepney import Introspectable
        message = Introspectable(api.OBJECT_PATH, api.BUS_NAME).Introspect()
        reply = self.daemon._conn.send_and_get_reply(message, timeout=10)
        xml = reply.body[0]
        for member in ("GetStatus", "GetSettings", "SetFanMode", "SetPowerProfile", "ApplyProfile",
                       "SetKeyboardColors", "KeyboardOff", "SetRules", "SetThermal",
                       "SettingsChanged", "Version", "ApiVersion"):
            self.assertIn(f'name="{member}"', xml)

    def test_second_instance_refuses_to_start(self):
        result = subprocess.run(daemon_command(), env=self.env, capture_output=True, text=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("already running", result.stderr + result.stdout)


@unittest.skipUnless(HAVE_JEEPNEY, "jeepney isn't installed")
class NoDaemonTest(unittest.TestCase):
    def test_no_bus_means_no_daemon(self):
        env = {"OPENOMEN_DAEMON_BUS": "session", "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent/bus"}
        with unittest.mock.patch.dict(os.environ, env):
            self.assertIsNone(client.connect())
            self.assertEqual(client.state()["state"], client.NO_BUS)


if __name__ == "__main__":
    unittest.main()
