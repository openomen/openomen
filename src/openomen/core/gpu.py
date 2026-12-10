""" GPU stats for NVIDIA (nvidia-smi), AMD and Intel (sysfs/drm). """

import glob
import os
import shutil
import subprocess
import time

from . import log

VENDOR_AMD = "0x1002"
VENDOR_INTEL = "0x8086"
VENDOR_NVIDIA = "0x10de"

PCI_DEVICES = "/sys/bus/pci/devices"


def get_amd_driver_info(card_device_dir):
    """ Detect the active AMD GPU driver (amdgpu, radeon, fglrx/catalyst) """
    driver_link = os.path.join(card_device_dir, "driver")
    if os.path.exists(driver_link):
        try:
            driver_name = os.path.basename(os.readlink(driver_link))
            if driver_name in ["amdgpu", "radeon", "fglrx"]:
                return driver_name
        except OSError:
            pass
    # Fallback module scan
    try:
        with open("/proc/modules", "r") as f:
            # First word of each line: other text there (sizes, "used by" lists) isn't a loaded module.
            modules = {line.split()[0] for line in f if line.strip()}
        for drv in ["amdgpu", "radeon", "fglrx"]:
            if drv in modules:
                return drv
    except IOError:
        pass
    return "AMD Kernel Driver"


def _number(text):
    """ int/float from a sysfs or nvidia-smi field, None for '[N/A]' and friends. """
    try:
        return int(text)
    except (TypeError, ValueError):
        try:
            return float(text)
        except (TypeError, ValueError):
            return None


def _read_first_hwmon_temp(card_dir):
    hwmon_temps = glob.glob(os.path.join(card_dir, "hwmon/hwmon*/temp1_input"))
    if hwmon_temps:
        try:
            with open(hwmon_temps[0], 'r') as tf:
                return int(tf.read().strip()) / 1000.0
        except IOError:
            pass
    return None


def _new_gpu(index, vendor, name):
    return {
        "index": index,
        "vendor": vendor,
        "name": name,
        "driver": None,
        "temperature_c": None,
        "utilization_pct": None,
        "vram_used_mib": None,
        "vram_total_mib": None,
        "power_w": None,
        "frequency_mhz": None,
        # exact text as read, used by the CLI to print values unchanged
        "_raw": {},
    }


def _query_nvidia(start_index):
    gpus = []
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw,clocks.gr,"
                "persistence_mode",
                "--format=csv,noheader,nounits"
            ],
            capture_output=True, text=True, timeout=5
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return gpus
    if result.returncode != 0 or not result.stdout.strip():
        return gpus
    for line in result.stdout.strip().split("\n"):
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            continue
        gpu_name, temp, util, vram_used, vram_total = parts[:5]
        power = parts[5] if len(parts) > 5 else "N/A"
        clock = parts[6] if len(parts) > 6 else "N/A"
        persistence = parts[7] if len(parts) > 7 else ""
        gpu = _new_gpu(start_index + len(gpus) + 1, "NVIDIA", gpu_name)
        # Persistence mode keeps the card powered, so it can never sleep.
        gpu["_persistent"] = persistence.lower() == "enabled"
        gpu.update({
            "temperature_c": _number(temp),
            "utilization_pct": _number(util),
            "vram_used_mib": _number(vram_used),
            "vram_total_mib": _number(vram_total),
            "power_w": _number(power),
            "frequency_mhz": _number(clock),
        })
        gpu["_raw"] = {"temperature": temp, "utilization": util, "vram_used": vram_used,
                       "vram_total": vram_total, "power": power, "frequency": clock}
        gpus.append(gpu)
    return gpus


def query_gpus(nvidia=True):
    """
    List of GPUs (dicts, see _new_gpu) across multi-GPU setups. Empty when none found.
    Keys starting with '_' are display helpers, not data.
    nvidia=False leaves out NVIDIA cards, so nvidia-smi isn't run (see NvidiaSleepGuard).
    """
    gpus = _query_nvidia(0) if nvidia else []

    # AMD & Intel through DRM sysfs
    try:
        for card_dir in sorted(glob.glob("/sys/class/drm/card[0-9]*/device")):
            vendor_file = os.path.join(card_dir, "vendor")
            if not os.path.exists(vendor_file):
                continue
            with open(vendor_file, 'r') as f:
                vendor = f.read().strip().lower()

            if vendor == VENDOR_AMD:
                driver_name = get_amd_driver_info(card_dir)
                gpu = _new_gpu(len(gpus) + 1, "AMD", f"{driver_name.upper()} Architecture")
                gpu["driver"] = driver_name
                gpu["temperature_c"] = _read_first_hwmon_temp(card_dir)
                busy_file = os.path.join(card_dir, "gpu_busy_percent")
                if os.path.exists(busy_file):
                    try:
                        with open(busy_file, 'r') as bf:
                            util = bf.read().strip()
                        gpu["utilization_pct"] = _number(util)
                        gpu["_raw"]["utilization"] = util
                    except IOError:
                        pass
                gpus.append(gpu)

            elif vendor == VENDOR_INTEL:
                gpu = _new_gpu(len(gpus) + 1, "Intel", "Intel Arc / iGPU")
                gpu["temperature_c"] = _read_first_hwmon_temp(card_dir)
                # card_dir is /sys/class/drm/cardN/device, so the i915 freq file
                # lives next to it in cardN/, not under a hardcoded card0.
                freq_file = os.path.join(os.path.dirname(card_dir), "gt_cur_freq_mhz")
                if not os.path.exists(freq_file):
                    found = glob.glob(os.path.join(card_dir, "gt*/freq0/act_freq"))
                    freq_file = found[0] if found else None
                if freq_file and os.path.exists(freq_file):
                    try:
                        with open(freq_file, 'r') as ff:
                            freq = ff.read().strip()
                        gpu["frequency_mhz"] = _number(freq)
                        gpu["_raw"]["frequency"] = freq
                    except IOError:
                        pass
                gpus.append(gpu)
    except IOError as e:
        log.error(f"Error reading sysfs GPU stats: {e}")

    return gpus


def _read_sysfs(path):
    try:
        with open(path, 'r') as f:
            return f.read().strip()
    except OSError:
        return None


def nvidia_pci_devices():
    """ sysfs dirs of the NVIDIA display controllers (PCI class 0x03xxxx). """
    found = []
    for device in sorted(glob.glob(os.path.join(PCI_DEVICES, "*"))):
        if (_read_sysfs(os.path.join(device, "vendor")) or "").lower() != VENDOR_NVIDIA:
            continue
        if (_read_sysfs(os.path.join(device, "class")) or "").startswith("0x03"):
            found.append(device)
    return found


def nvidia_power_state():
    """
    Runtime power state of the NVIDIA card(s), read from sysfs, which does not
    wake a sleeping card (nvidia-smi does):
        {"suspended": bool, "can_sleep": bool}
    suspended: every NVIDIA card is asleep (or on its way there).
    can_sleep: the kernel is allowed to put them to sleep (power/control is 'auto').
    None when there's no NVIDIA card or its power state can't be read.
    """
    devices = nvidia_pci_devices()
    if not devices:
        return None
    statuses = [_read_sysfs(os.path.join(d, "power/runtime_status")) for d in devices]
    controls = [_read_sysfs(os.path.join(d, "power/control")) for d in devices]
    if None in statuses:
        return None
    return {"suspended": all(s in ("suspended", "suspending") for s in statuses),
            "can_sleep": all(c == "auto" for c in controls)}


class NvidiaSleepGuard:
    """
    GPU reads for a long-running monitor that let a hybrid laptop's NVIDIA card sleep.

    Each nvidia-smi call wakes the card, and the card only goes back to sleep
    after it has been idle for a few seconds, so reading it every poll would
    keep it awake forever. The guard:
      - never runs nvidia-smi while the card sleeps; it shows as 'sleeping';
      - while the card is awake, reads it in live windows, each followed by a
        quiet gap with no reads. If the card is still awake after the gap,
        something else is using it, so the next live window starts (longer each
        time, up to LIVE_MAX_S). If it fell asleep, it stays 'sleeping';
      - wake() reads a sleeping card for WAKE_S seconds on request, then the gap
        follows, shown as 'settling' so the card gets its chance to sleep.
    Machines where the card can't sleep (no runtime power management, power/control
    'on', persistence mode) are read every poll, as before.

    Adds two keys to each NVIDIA GPU dict:
        power_state: 'active' | 'sleeping' | 'settling'
        wake_seconds_left: seconds left in a wake() window, else None
    """

    WAKE_S = 30
    LIVE_MIN_S = 30
    LIVE_MAX_S = 120
    SETTLE_S = 10

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._phase = None          # 'live' | 'settle' | 'sleeping'
        self._until = 0.0
        self._woken = False         # the current live window came from wake()
        self._live_s = self.LIVE_MIN_S
        self._cache = []            # last NVIDIA readings, shown during gaps

    def wake(self):
        """ Read the card for WAKE_S seconds, even if it sleeps. """
        self._start_live(self.WAKE_S, woken=True)

    def reset(self):
        """ Start over, e.g. after polling was paused: an awake card is read right away. """
        self._phase = None
        self._woken = False

    def _start_live(self, seconds, woken=False):
        self._phase = "live"
        self._until = self._clock() + seconds
        self._woken = woken

    def _sleep(self):
        self._phase = "sleeping"
        self._woken = False
        self._live_s = self.LIVE_MIN_S

    def _step(self, state):
        """ Advance the phase; True when nvidia-smi may run this poll. """
        now = self._clock()
        if self._phase is None:
            if state["suspended"]:
                self._sleep()
            else:
                self._start_live(self._live_s)
        elif self._phase == "live" and now >= self._until:
            self._phase = "settle"
            self._until = now + self.SETTLE_S
        elif self._phase == "settle" and (state["suspended"] or now >= self._until):
            if state["suspended"]:
                self._sleep()
            else:
                # Still awake without our reads: in use by something else.
                if not self._woken:
                    self._live_s = min(self._live_s * 2, self.LIVE_MAX_S)
                self._start_live(self._live_s)
        elif self._phase == "sleeping" and not state["suspended"]:
            self._start_live(self._live_s)  # something else woke it

        if self._phase == "live" and state["suspended"] and not self._woken:
            self._sleep()
        return self._phase == "live"

    def query(self):
        """ Like query_gpus(), but without keeping the NVIDIA card awake. """
        state = nvidia_power_state()
        if state is None or not state["can_sleep"] or not shutil.which("nvidia-smi"):
            return query_gpus()
        if any(g.get("_persistent") for g in self._cache):
            return self._tag(query_gpus(), "active")

        if self._step(state):
            nvidia = _query_nvidia(0)
            if nvidia:
                self._cache = nvidia
            nvidia = self._tag(nvidia, "active")
        elif self._phase == "sleeping" or (self._phase == "settle" and self._woken):
            nvidia = self._placeholders("sleeping" if self._phase == "sleeping" else "settling")
        else:
            # A gap while something else uses the card: keep the last readings.
            nvidia = self._tag([dict(g) for g in self._cache], "active")

        gpus = nvidia + query_gpus(nvidia=False)
        for index, g in enumerate(gpus, 1):
            g["index"] = index
        return gpus

    def _tag(self, gpus, power_state):
        left = None
        if self._woken and self._phase == "live":
            left = max(0, round(self._until - self._clock()))
        for g in gpus:
            if g["vendor"] == "NVIDIA":
                g["power_state"] = power_state
                g["wake_seconds_left"] = left
        return gpus

    def _placeholders(self, power_state):
        """ NVIDIA entries without readings: the last known names, or one generic entry. """
        names = [g["name"] for g in self._cache] or ["NVIDIA graphics"]
        return self._tag([_new_gpu(0, "NVIDIA", name) for name in names], power_state)


def public(gpu):
    """ A GPU dict without the display helpers, for JSON output. """
    return {k: v for k, v in gpu.items() if not k.startswith("_")}
