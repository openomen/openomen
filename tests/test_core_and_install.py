""" Smaller pieces: D-Bus error mapping, power source detection, the daemon's installer. """

import os
import stat
import tempfile
import unittest
from unittest import mock

import support  # noqa: F401  (puts src/ on sys.path)

from openomen.core import power
from openomen.core.errors import NeedsRootError, OpenOMENError, UnsupportedError
from openomen.daemon import api, install


class ErrorMappingTest(unittest.TestCase):
    def test_round_trip(self):
        for error in (OpenOMENError("Error: It broke.", "Try again."),
                      UnsupportedError("Error: No hwmon."),
                      NeedsRootError("Error: Permission denied."),
                      api.InvalidArgs("Error: Bad mode.", "Use 'max' or 'auto'."),
                      api.Cancelled("Error: Cancelled.")):
            with self.subTest(kind=error.kind):
                back = api.error_from_dbus(api.error_name(error), api.error_text(error))
                self.assertIs(type(back), type(error))
                self.assertEqual(back.lines, error.lines)
                self.assertEqual(back.exit_code, error.exit_code)

    def test_unknown_error_names(self):
        error = api.error_from_dbus("org.freedesktop.DBus.Error.AccessDenied", "")
        self.assertIs(type(error), OpenOMENError)
        self.assertIn("AccessDenied", error.message)


class PowerSourceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(power, "POWER_SUPPLY_BASE", self.tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def supply(self, name, **files):
        path = os.path.join(self.tmp.name, name)
        os.makedirs(path)
        for key, value in files.items():
            with open(os.path.join(path, key), "w") as f:
                f.write(value + "\n")

    def test_adapter_online(self):
        self.supply("ADP1", type="Mains", online="1")
        self.supply("BAT0", type="Battery", status="Charging")
        self.assertEqual(power.power_source(), "ac")

    def test_adapter_offline(self):
        self.supply("ADP1", type="Mains", online="0")
        self.supply("BAT0", type="Battery", status="Discharging")
        self.assertEqual(power.power_source(), "battery")

    def test_any_online_adapter_counts(self):
        self.supply("ACAD", type="Mains", online="0")
        self.supply("USB-C", type="Mains", online="1")
        self.assertEqual(power.power_source(), "ac")

    def test_battery_only(self):
        self.supply("BAT0", type="Battery", status="Discharging")
        self.assertEqual(power.power_source(), "battery")
        os.remove(os.path.join(self.tmp.name, "BAT0", "status"))
        self.supply("BAT1", type="Battery", status="Full")
        self.assertEqual(power.power_source(), "ac")

    def test_nothing_to_go_by(self):
        self.supply("hidpp_battery_0", type="Battery")   # a mouse, no status
        self.assertIsNone(power.power_source())


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def staged(self, *parts):
        with open(os.path.join(self.tmp.name, *parts)) as f:
            return f.read()

    def test_staged_package_files(self):
        lines = install.install(binary="/usr/local/bin/openomen", destdir=self.tmp.name, package=True)
        self.assertIn("/usr/local/bin/openomen", lines[0])
        unit = self.staged("usr/lib/systemd/system/openomen-daemon.service")
        self.assertIn("ExecStart=/usr/local/bin/openomen daemon run\n", unit)
        self.assertIn("BusName=" + api.BUS_NAME, unit)
        self.assertIn("StateDirectory=openomen", unit)
        self.assertNotIn("@OPENOMEN@", unit)
        self.assertIn(f'own="{api.BUS_NAME}"',
                      self.staged("usr/share/dbus-1/system.d/io.github.openomen.Daemon.conf"))
        self.assertIn(f'id="{api.ACTION_CHANGE_SETTINGS}"',
                      self.staged("usr/share/polkit-1/actions/io.github.openomen.daemon.policy"))

    def test_local_install_uses_etc(self):
        install.install(binary="/usr/local/bin/openomen", destdir=self.tmp.name)
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, "etc/systemd/system/openomen-daemon.service")))

    def test_binary_path_must_be_plain(self):
        for binary in ("relative/openomen", "/usr/bin/open omen", "/usr/bin/x;rm -rf /"):
            with self.subTest(binary=binary), self.assertRaises(OpenOMENError):
                install.install(binary=binary, destdir=self.tmp.name)

    STAFF_GID = 50

    def check_owner(self, uid, mode, folder_uid=0, folder_mode=0o755, gid=0, folder_gid=0):
        """ _require_root_owned on a fake binary and folder with this owner, group and mode. """
        stats = {"/opt/x/openomen": (uid, gid, mode), "/opt/x": (folder_uid, folder_gid, folder_mode)}

        def fake_stat(path):
            owner, group, perm = stats[path]
            return os.stat_result((stat.S_IFREG | perm, 0, 0, 1, owner, group, 0, 0, 0, 0))
        with mock.patch("os.stat", fake_stat), \
                mock.patch.object(install, "_trusted_gids", lambda: {0, self.STAFF_GID}):
            install._require_root_owned("/opt/x/openomen")

    def test_accepts_a_root_owned_binary(self):
        self.check_owner(0, 0o755)

    def test_accepts_trusted_group_write(self):
        self.check_owner(0, 0o755, folder_mode=0o775)                            # group root
        self.check_owner(0, 0o755, folder_mode=0o2775, folder_gid=self.STAFF_GID)  # Debian's /usr/local/bin

    def test_refuses_a_binary_users_can_change(self):
        cases = {"owned by a user": dict(uid=1000, mode=0o755),
                 "anyone can write": dict(uid=0, mode=0o777),
                 "a user group can write": dict(uid=0, mode=0o775, gid=1000),
                 "folder owned by a user": dict(uid=0, mode=0o755, folder_uid=1000),
                 "anyone can write the folder": dict(uid=0, mode=0o755, folder_mode=0o777),
                 "a user group can write the folder": dict(uid=0, mode=0o755, folder_mode=0o775,
                                                           folder_gid=1000)}
        for name, case in cases.items():
            with self.subTest(name), self.assertRaises(OpenOMENError) as caught:
                self.check_owner(**case)
            self.assertIn("chmod go-w", caught.exception.lines[1])

    def test_trusted_groups_exist_where_they_exist(self):
        self.assertIn(0, install._trusted_gids())

    def test_files_are_bundled(self):
        for name in ("openomen-daemon.service.in", "io.github.openomen.Daemon.conf",
                     "io.github.openomen.daemon.policy"):
            self.assertTrue(os.path.isfile(os.path.join(install.FILES_DIR, name)), name)


if __name__ == "__main__":
    unittest.main()
