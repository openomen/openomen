""" The daemon's controller: saved settings, restore, power source rules, temperature safety net. """

import json
import os
import tempfile
import unittest

import support  # noqa: F401  (puts src/ on sys.path)
from support import FakeHardware

from openomen.daemon import controller
from openomen.daemon.api import InvalidArgs


class ControllerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state_path = os.path.join(self.tmp.name, "openomen", "state.json")

    def tearDown(self):
        self.tmp.cleanup()

    def controller(self):
        return controller.Controller(self.state_path)

    def saved(self):
        with open(self.state_path) as f:
            return json.load(f)


class SettingsTest(ControllerTest):
    def test_defaults_without_a_file(self):
        c = self.controller()
        self.assertEqual(c.settings, controller.DEFAULT_SETTINGS)
        self.assertIsNone(c.interval())  # nothing to poll while the automations are off

    def test_changes_are_saved(self):
        with FakeHardware() as hw:
            c = self.controller()
            c.set_fan_mode("max")
            c.set_power_profile("quiet")
            c.set_keyboard_colors(["#ff0000", "00ff00", "0000FF", "ffffff"])
            self.assertEqual(hw.take_writes()[:2], [("fan", "max"), ("power", "quiet")])
        saved = self.saved()
        self.assertEqual(saved["fan_mode"], "max")
        self.assertEqual(saved["power_profile"], "quiet")
        self.assertEqual(saved["keyboard"], {"on": True, "colors": ["FF0000", "00FF00", "0000FF", "FFFFFF"]})

    def test_keyboard_off_keeps_the_colors(self):
        with FakeHardware():
            c = self.controller()
            c.set_keyboard_colors(["111111"] * 4)
            c.keyboard_off()
        self.assertEqual(self.saved()["keyboard"], {"on": False, "colors": ["111111"] * 4})

    def test_unreadable_file_falls_back_to_defaults(self):
        os.makedirs(os.path.dirname(self.state_path))
        with open(self.state_path, "w") as f:
            f.write("{not json")
        with self.assertLogs("openomen.daemon", "WARNING"):
            c = self.controller()
        self.assertEqual(c.settings, controller.DEFAULT_SETTINGS)

    def test_old_or_partial_file_is_merged_with_defaults(self):
        os.makedirs(os.path.dirname(self.state_path))
        with open(self.state_path, "w") as f:
            json.dump({"fan_mode": "max", "rules": {"enabled": True}, "unknown": 1}, f)
        c = self.controller()
        self.assertEqual(c.settings["fan_mode"], "max")
        self.assertEqual(c.settings["rules"], {"enabled": True, "battery": "quiet", "ac": "balanced"})
        self.assertNotIn("unknown", c.settings)

    def test_invalid_arguments(self):
        with FakeHardware() as hw:
            c = self.controller()
            with self.assertRaises(InvalidArgs):
                c.set_fan_mode("turbo")
            with self.assertRaises(InvalidArgs):
                c.set_keyboard_colors(["ff0000"])
            with self.assertRaises(InvalidArgs):
                c.set_keyboard_colors(["ff0000", "00ff00", "nope", "000000"])
            with self.assertRaises(InvalidArgs):
                c.set_rules(True, "quiet", "turbo")
            self.assertEqual(hw.writes, [])
        self.assertFalse(os.path.exists(self.state_path))

    def test_failed_write_saves_nothing(self):
        def broken(_mode):
            raise controller.OpenOMENError("Error: Permission denied.")
        with FakeHardware():
            c = self.controller()
            from unittest import mock
            with mock.patch("openomen.core.fans.set_fan_mode", broken):
                with self.assertRaises(controller.OpenOMENError):
                    c.set_fan_mode("max")
        self.assertIsNone(c.settings["fan_mode"])
        self.assertFalse(os.path.exists(self.state_path))


class RestoreTest(ControllerTest):
    def test_restore_applies_saved_settings(self):
        with FakeHardware() as hw:
            c = self.controller()
            c.set_power_profile("quiet")
            c.set_fan_mode("max")
            c.set_keyboard_colors(["ff0000"] * 4)
            hw.take_writes()

            changed = self.controller().restore("At start")
            self.assertEqual(changed, ["fans", "keyboard", "power"])
            self.assertEqual(hw.take_writes(), [
                ("power", "quiet"), ("fan", "max"),
                ("rgb", {"zones": {"0": "FF0000", "1": "FF0000", "2": "FF0000", "3": "FF0000"}}),
            ])

    def test_restore_turns_lights_off_when_they_were_off(self):
        with FakeHardware() as hw:
            c = self.controller()
            c.keyboard_off()
            hw.take_writes()
            self.controller().restore("At start")
            self.assertEqual(hw.take_writes(), [("rgb", None)])

    def test_restore_with_nothing_saved_writes_nothing(self):
        with FakeHardware() as hw:
            self.assertEqual(self.controller().restore("At start"), [])
            self.assertEqual(hw.writes, [])

    def test_rule_wins_over_saved_profile(self):
        with FakeHardware(source="battery") as hw:
            c = self.controller()
            c.set_power_profile("performance")
            c.set_rules(True, "quiet", "gaming")
            hw.take_writes()
            self.controller().restore("At start")
            self.assertEqual(hw.take_writes(), [("power", "quiet"), ("fan", "auto")])

    def test_one_failure_doesnt_stop_the_rest(self):
        def no_fans(_mode):
            raise controller.OpenOMENError("Error: Could not find hp-wmi hwmon device.")
        with FakeHardware() as hw:
            c = self.controller()
            c.set_power_profile("quiet")
            c.set_fan_mode("max")
            hw.take_writes()
            from unittest import mock
            with mock.patch("openomen.core.fans.set_fan_mode", no_fans), \
                    self.assertLogs("openomen.daemon", "WARNING"):
                changed = self.controller().restore("At start")
            self.assertEqual(changed, ["power"])
            self.assertEqual(hw.take_writes(), [("power", "quiet")])


class RulesTest(ControllerTest):
    def test_turning_rules_on_applies_the_current_source(self):
        with FakeHardware(source="ac") as hw:
            c = self.controller()
            message = c.set_rules(True, "quiet", "gaming")
            self.assertIn("Applied gaming now", message)
            self.assertEqual(hw.take_writes(), [("power", "performance"), ("fan", "max")])
            self.assertEqual(c.interval(), controller.RULES_INTERVAL)

    def test_profile_follows_the_power_source(self):
        with FakeHardware(source="ac") as hw:
            c = self.controller()
            c.set_rules(True, "quiet", "gaming")
            hw.take_writes()

            self.assertEqual(c.tick(), [])          # nothing changed
            hw.source = "battery"
            self.assertEqual(c.tick(), ["power"])
            self.assertEqual(hw.take_writes(), [("power", "quiet"), ("fan", "auto")])
            self.assertEqual(c.tick(), [])          # still on battery: once only
            hw.source = None                        # can't tell: leave things alone
            self.assertEqual(c.tick(), [])
            hw.source = "ac"
            self.assertEqual(c.tick(), ["power"])
            self.assertEqual(hw.take_writes(), [("power", "performance"), ("fan", "max")])

    def test_rules_off_ignore_the_power_source(self):
        with FakeHardware(source="ac") as hw:
            c = self.controller()
            c.set_rules(True, "quiet", "gaming")
            c.set_rules(False, "quiet", "gaming")
            hw.take_writes()
            hw.source = "battery"
            self.assertEqual(c.tick(), [])
            self.assertEqual(hw.writes, [])
            self.assertIsNone(c.interval())


class ThermalTest(ControllerTest):
    def run_ticks(self, c, count):
        return [c.tick() for _ in range(count)]

    def test_validation(self):
        c = self.controller()
        for above, below in ((90, 90), (80, 90), (90, 88), (110, 80), (60, 40)):
            with self.subTest(above=above, below=below), self.assertRaises(InvalidArgs):
                c.set_thermal(True, above, below)
        self.assertFalse(c.settings["thermal"]["enabled"])

    def test_one_hot_reading_doesnt_trip(self):
        with FakeHardware(temperatures=[95, 70, 95, 70]) as hw:
            c = self.controller()
            c.set_thermal(True, 90, 80)
            self.assertEqual(c.interval(), controller.THERMAL_INTERVAL)
            self.run_ticks(c, 4)
            self.assertFalse(c.tripped)
            self.assertEqual(hw.writes, [])

    def test_trips_after_hot_readings_and_releases_after_cool_ones(self):
        cool = [78] * controller.RELEASE_READINGS
        with FakeHardware(temperatures=[95, 96, 85, 79, 82, *cool]) as hw:
            c = self.controller()
            c.set_fan_mode("auto")
            c.set_thermal(True, 90, 80)
            hw.take_writes()

            with self.assertLogs("openomen.daemon", "WARNING"):
                self.assertEqual(self.run_ticks(c, 2), [[], ["fans"]])
            self.assertTrue(c.tripped)
            self.assertEqual(hw.take_writes(), [("fan", "max")])

            # 85 is between the two temperatures, and 82 breaks the run of cool readings.
            self.run_ticks(c, 3)
            self.assertTrue(c.tripped)

            results = self.run_ticks(c, controller.RELEASE_READINGS)
            self.assertEqual(results[-1], ["fans"])
            self.assertFalse(c.tripped)
            self.assertEqual(hw.take_writes(), [("fan", "auto")])

    def test_fan_changes_wait_while_held(self):
        with FakeHardware(temperatures=[95, 95, *[70] * controller.RELEASE_READINGS]) as hw:
            c = self.controller()
            c.set_fan_mode("max")
            c.set_thermal(True, 90, 80)
            with self.assertLogs("openomen.daemon", "WARNING"):
                self.run_ticks(c, 2)
            hw.take_writes()

            message = c.set_fan_mode("auto")
            self.assertIn("stay at max", message)
            self.assertEqual(hw.take_writes(), [])        # held at max
            self.assertEqual(self.saved()["fan_mode"], "auto")

            message = c.apply_profile("quiet")
            self.assertIn("stay at max", message)
            self.assertEqual(hw.take_writes(), [("power", "quiet")])  # power changes, fans don't

            self.run_ticks(c, controller.RELEASE_READINGS)
            self.assertEqual(hw.take_writes(), [("fan", "auto")])     # the mode chosen while held

    def test_turning_it_off_while_held_releases(self):
        with FakeHardware(temperatures=[95, 95]) as hw:
            c = self.controller()
            c.set_thermal(True, 90, 80)
            with self.assertLogs("openomen.daemon", "WARNING"):
                self.run_ticks(c, 2)
            hw.take_writes()
            c.set_thermal(False, 90, 80)
            self.assertFalse(c.tripped)
            self.assertEqual(hw.take_writes(), [("fan", "auto")])  # nothing saved: auto

    def test_no_sensor_does_nothing(self):
        with FakeHardware(temperatures=[]) as hw:
            c = self.controller()
            c.set_thermal(True, 90, 80)
            self.run_ticks(c, 5)
            self.assertIsNone(c.temperature_c)
            self.assertEqual(hw.writes, [])

    def test_settings_report(self):
        with FakeHardware(temperatures=[95, 95]) as hw:
            c = self.controller()
            c.set_thermal(True, 90, 80)
            with self.assertLogs("openomen.daemon", "WARNING"):
                self.run_ticks(c, 2)
            report = c.get_settings()
            self.assertTrue(report["thermal_active"])
            self.assertEqual(report["temperature_c"], 95)
            self.assertEqual(report["thermal"], {"enabled": True, "above_c": 90, "below_c": 80})
            self.assertEqual(report["power_source"], hw.source)
            json.dumps(report)  # GetSettings sends it as JSON


if __name__ == "__main__":
    unittest.main()
