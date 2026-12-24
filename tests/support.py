"""
OpenOMEN tests. Run from the repository root:

    python -m unittest discover -s tests -v

The D-Bus test (test_daemon_dbus.py) needs jeepney and a session bus; run
the suite under `dbus-run-session` to get one:

    dbus-run-session -- python -m unittest discover -s tests -v

Nothing here touches real hardware: core's sysfs writes are replaced with
fakes, and sysfs reads come from temporary folders.

This module puts src/ on sys.path (import it first) and has the fake hardware
for the daemon's controller, which records writes instead of touching sysfs.
"""

import contextlib
import os
import sys
from unittest import mock

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from openomen.core import power  # noqa: E402
from openomen.core.errors import OpenOMENError  # noqa: E402

PLATFORM_PROFILES = {"gaming": "performance", "balanced": "balanced", "quiet": "quiet"}


class FakeHardware:
    """
    Patches every hardware write and read the controller uses.

    writes:        [("fan", "max"), ("power", "quiet"), ("rgb", {...} or None), ...]
    temperatures:  the CPU temperatures read_cpu_temperature() returns, in order
    source:        what power_source() reports ("ac", "battery" or None)
    """

    def __init__(self, temperatures=(), source="ac"):
        self.writes = []
        self.temperatures = list(temperatures)
        self.source = source
        self._stack = contextlib.ExitStack()

    def _fan(self, mode):
        self.writes.append(("fan", mode))

    def _power(self, profile):
        self.writes.append(("power", profile))
        return profile

    def _resolve(self, name):
        if name not in PLATFORM_PROFILES:
            raise OpenOMENError(f"Error: Unknown profile '{name}'.")
        return name, PLATFORM_PROFILES[name], power.COMBINED_PROFILES[name][1]

    def _apply(self, name):
        _name, platform_profile, fan_mode = self._resolve(name)
        self.writes.append(("power", platform_profile))
        self.writes.append(("fan", fan_mode))
        return {"name": name, "platform_profile": platform_profile, "fan_mode": fan_mode}

    def _rgb(self, profile):
        self.writes.append(("rgb", profile))
        return "written"

    def _temperature(self):
        return self.temperatures.pop(0) if self.temperatures else None

    def __enter__(self):
        patches = [
            mock.patch("openomen.core.fans.set_fan_mode", self._fan),
            mock.patch("openomen.core.power.set_power_profile", self._power),
            mock.patch("openomen.core.power.resolve_combined_profile", self._resolve),
            mock.patch("openomen.core.power.apply_combined_profile", self._apply),
            mock.patch("openomen.core.power.power_source", lambda: self.source),
            mock.patch("openomen.core.rgb.apply_rgb_hardware", self._rgb),
            mock.patch("openomen.daemon.controller.read_cpu_temperature", self._temperature),
        ]
        for patch in patches:
            self._stack.enter_context(patch)
        return self

    def __exit__(self, *exc):
        self._stack.close()

    def take_writes(self):
        writes, self.writes = self.writes, []
        return writes
