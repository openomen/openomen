"""
OpenOMEN - CLI tool for controlling fan and RGB behavior on HP OMEN/Victus laptops
audixdev - (C) Copyright 2026 - GPL-3.0 License

The command line front-end: argument parsing, getting root, and turning the
data returned by openomen.core into text (or JSON with --json).

Every hardware action goes through openomen.core; this module only validates
early (so it doesn't ask for a password for a command that would fail anyway),
elevates, and prints. Exit codes are listed in openomen.core.errors and are the
same with and without --json.
"""

import argparse
import json
import logging
import os
import signal
import sys
import time

from . import VERSION
from .core import (EXIT_FAILURE, EXIT_INTERRUPTED, EXIT_NEEDS_ROOT, EXIT_OK, EXIT_UNSUPPORTED,
                   EXIT_USAGE, SCHEMA_VERSION, OpenOMENError, UnsupportedError,
                   cpu, doctor, fans, gpu, power, rgb, system, update)
from .core.runtime import is_frozen, is_root, restore_child_library_path

CLEAR_SCREEN = "\033[2J\033[H"
HIDE_CURSOR = "\033[?25l"
SHOW_CURSOR = "\033[?25h"
WATCH_INTERVAL = 1.5

NO_GPU_ERROR = ("Error: No GPU found (nvidia-smi unavailable, no AMD/Intel hwmon).",)


# ---------------------------------------------------------------- signals, pipes, terminal

class Terminated(KeyboardInterrupt):
    """ Raised from the SIGTERM/SIGHUP handler so cleanup (finally blocks) still runs. """

    def __init__(self, signum):
        super().__init__(signum)
        self.signum = signum


def _raise_terminated(signum, _frame):
    raise Terminated(signum)


_cursor_hidden = False


def hide_cursor():
    global _cursor_hidden
    sys.stdout.write(HIDE_CURSOR)
    _cursor_hidden = True


def restore_cursor():
    """ Show the cursor again if we hid it. Safe to call twice or with a closed stdout. """
    global _cursor_hidden
    if not _cursor_hidden:
        return
    _cursor_hidden = False
    try:
        sys.stdout.write(SHOW_CURSOR)
        sys.stdout.flush()
    except (OSError, ValueError):
        pass


def _silence_stdout():
    """
    After a broken pipe, point stdout at /dev/null so the interpreter's final
    flush doesn't raise again (that is what printed a traceback and exit 120).
    """
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        os.close(devnull)
    except (OSError, ValueError):
        pass


# ---------------------------------------------------------------- helpers

def setup_logging():
    """ Core reports non-fatal problems through the 'openomen' logger; show them on stderr as-is. """
    logger = logging.getLogger("openomen")
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.handlers[:] = [handler]
    logger.setLevel(logging.WARNING)
    logger.propagate = False


def print_error(error):
    for line in error.lines:
        print(line, file=sys.stderr)


def json_document(data, error=None):
    """ Every --json document: schema_version, the command's fields, and error (or null). """
    doc = {"schema_version": SCHEMA_VERSION}
    doc.update(data)
    doc["error"] = error.to_dict() if error is not None else None
    return doc


def print_json(data, error=None, compact=False):
    doc = json_document(data, error)
    if compact:
        print(json.dumps(doc, ensure_ascii=False), flush=True)
    else:
        print(json.dumps(doc, indent=2, ensure_ascii=False))


def ensure_root():
    """ Re-run this exact command through sudo when we're not root (replaces the process). """
    if is_root():
        return
    # PyInstaller sets sys.executable to the actual binary path
    script_path = sys.executable if is_frozen() else os.path.abspath(sys.argv[0])
    args = ['sudo', script_path] + sys.argv[1:]
    try:
        os.execvp('sudo', args)
    except FileNotFoundError:
        print("Error: this command needs root, but 'sudo' was not found.", file=sys.stderr)
        print("Run it as root instead (e.g. 'su -c \"openomen ...\"').", file=sys.stderr)
        sys.exit(EXIT_NEEDS_ROOT)


def connect_daemon():
    """
    A client for the running openomen-daemon, or None. Changes go through
    the daemon when it runs (no sudo needed, and it sees every change);
    without one the CLI writes directly as root, as before.
    """
    from .daemon import client
    return client.connect()


def run_action(action):
    """ Run a write command; print its error and return the matching exit code. """
    try:
        action()
    except OpenOMENError as e:
        print_error(e)
        return e.exit_code
    return EXIT_OK


# ---------------------------------------------------------------- watch / read commands

def monitor_stats_loop(render, interval=WATCH_INTERVAL):
    """ Redraw `render` every `interval` seconds until Ctrl+C. """
    try:
        while True:
            sys.stdout.write(CLEAR_SCREEN)
            hide_cursor()
            sys.stdout.flush()
            print("=== OpenOMEN Monitor Mode (Ctrl+C to exit) ===")
            print()
            render()
            sys.stdout.flush()
            time.sleep(interval)
    except KeyboardInterrupt as e:
        restore_cursor()
        if isinstance(e, Terminated):
            raise
        print("\nExited.")
    finally:
        restore_cursor()
    return EXIT_OK


def json_watch_loop(read, to_json, interval=WATCH_INTERVAL):
    """ --json with --watch: one compact JSON document per line, every `interval` seconds. """
    try:
        while True:
            data, error = read()
            print_json(to_json(data), error, compact=True)
            time.sleep(interval)
    except KeyboardInterrupt as e:
        if isinstance(e, Terminated):
            raise
    return EXIT_OK


def run_read_command(args, read, render, to_json=lambda data: data):
    """
    Shared handling of -w/--watch and --json for the read-only commands.
    read() -> (data, error or None); render(data) prints it as text;
    to_json(data) -> the dict for --json. Without --watch the exit code is the
    error's (3 unsupported, 4 needs root, 1 other), the same in text and JSON.
    """
    watch = getattr(args, "watch", False)
    if watch and args.json:
        return json_watch_loop(read, to_json)
    if watch:
        def draw():
            data, error = read()
            render(data)
            if error is not None:
                print_error(error)
        return monitor_stats_loop(draw)

    data, error = read()
    if args.json:
        print_json(to_json(data), error)
    else:
        render(data)
        if error is not None:
            print_error(error)
    return error.exit_code if error is not None else EXIT_OK


# ---------------------------------------------------------------- fans

def read_fan_status():
    status = fans.get_fan_status()
    if not status["supported"]:
        try:
            fans.require_hwmon()
        except OpenOMENError as e:
            return status, e
    if status["raw"] is None:
        return status, OpenOMENError("Error: Could not read the current fan mode (pwm1_enable).")
    return status, None


def render_fan_status(status):
    label = {"max": "Max (Manual control)", "auto": "Auto (BIOS control)"}.get(status["mode"], "Unknown")
    print(f"Fan Status:       {label}")
    if "fan1" in status["rpm"]:
        print(f"Fan 1 RPM:        {status['rpm']['fan1']} RPM")
    if "fan2" in status["rpm"]:
        print(f"Fan 2 RPM:        {status['rpm']['fan2']} RPM")


def cmd_fan_set(mode):
    def action():
        fans.require_hwmon()
        daemon = connect_daemon()
        if daemon:
            with daemon:
                print(daemon.set_fan_mode(mode))
            return
        # Only ask for root once we know the hardware and mode are valid.
        ensure_root()
        fans.set_fan_mode(mode)
        print(fans.MODE_SET_MESSAGES[mode])
    return run_action(action)


def cmd_fan_toggle():
    try:
        mode = fans.next_toggle_mode()
    except OpenOMENError as e:
        print_error(e)
        return e.exit_code
    return cmd_fan_set(mode)


# ---------------------------------------------------------------- cpu / gpu

def read_cpu_stats():
    """ Two /proc/stat samples 500ms apart, so usage is real. """
    sampler = cpu.CpuSampler()
    try:
        sampler.sample()
        time.sleep(0.5)
        return cpu.get_cpu_stats(sampler), None
    except OSError as e:
        data = {"name": cpu.read_cpu_name(), "temperature_c": None,
                "temperature_sensor": None, "cores": None}
        return data, OpenOMENError(f"Error reading CPU stats: {e}")


def render_cpu_stats(stats):
    print(f"CPU:              {stats['name']}\n")

    if stats["temperature_c"] is not None:
        sensor = stats["temperature_sensor"] or {}
        label = sensor.get("label") + ": " if sensor.get("label") else ""
        print(f"{label}Temperature: {stats['temperature_c']:.1f}°C")

    if stats["cores"]:
        print()  # just an blank line before core table
        for core in stats["cores"]:
            usage = core["usage_pct"]
            freq = f"  {core['freq_mhz']:.0f} MHz" if core["freq_mhz"] is not None else ""
            bar_len = 20
            filled = int(usage / 100 * bar_len)
            bar = "█" * filled + "░" * (bar_len - filled)
            print(f"  Core {core['cpu']:<2}  [{bar}] {usage:5.1f}%{freq}")


GPU_HEADER_PADDING = {"NVIDIA": "    ", "AMD": "       ", "Intel": "     "}


def read_gpu_stats():
    """ (gpus with display helpers, error). Use gpus_to_json() for output. """
    gpus = gpu.query_gpus()
    return gpus, (UnsupportedError(*NO_GPU_ERROR) if not gpus else None)


def gpus_to_json(gpus):
    return {"gpus": [gpu.public(g) for g in gpus]}


def render_gpu_stats(gpus, quiet_missing=False):
    """
    quiet_missing: print a plain "No GPU detected" line (used by the stats
    dashboard, where a missing GPU is not a failure).
    """
    for g in gpus:
        raw = g["_raw"]
        print(f"GPU {g['index']} ({g['vendor']}):{GPU_HEADER_PADDING[g['vendor']]}{g['name']}")
        if g["vendor"] == "NVIDIA":
            print(f"  Temperature:    {raw['temperature']}°C")
            print(f"  Utilization:    {raw['utilization']}%")
            print(f"  VRAM:           {raw['vram_used']} / {raw['vram_total']} MiB")
            print(f"  Power Draw:     {raw['power']} W")
            print(f"  Frequency:      {raw['frequency']} MHz\n")
            continue
        if g["temperature_c"] is not None:
            print(f"  Temperature:    {g['temperature_c']:.1f}°C")
        if "utilization" in raw:
            print(f"  Utilization:    {raw['utilization']}%")
        if "frequency" in raw:
            print(f"  Frequency:      {raw['frequency']} MHz")
        print()

    if not gpus and quiet_missing:
        print("No GPU detected.")


# ---------------------------------------------------------------- stats dashboard

def read_all_stats():
    """ Dashboard data. Missing parts show up as unsupported inside it, never as an error. """
    return {
        "fan": fans.get_fan_status(),
        "power": power.get_power_status(),
        "cpu": read_cpu_stats()[0],
        "gpus": gpu.query_gpus(),
    }, None


def all_stats_to_json(stats):
    return dict(stats, gpus=gpus_to_json(stats["gpus"])["gpus"])


def render_all_stats(stats):
    """ Unified dashboard: fan status, power profile, CPU stats and GPU stats. """
    print("─── Fan ──────────────────────────")
    render_fan_status(stats["fan"])
    print()

    print("─── Power ────────────────────────")
    print(f"Power Profile:    {stats['power']['current'] or 'Unknown'}")
    print()

    print("─── CPU ──────────────────────────")
    render_cpu_stats(stats["cpu"])
    print()

    print("─── GPU ──────────────────────────")
    render_gpu_stats(stats["gpus"], quiet_missing=True)


# ---------------------------------------------------------------- info

def render_system_info(info):
    """ System information for debugging and bug reports. """
    print("OpenOMEN System Information")
    print("=" * 50)
    print(f"OpenOMEN Version: {info['version']}")
    print()

    if info["kernel"] is not None:
        print(f"Kernel Version: {info['kernel']}")
    else:
        print("Kernel Version: Unable to read /proc/version")
    print()

    print("CPU Information:")
    cpu_info = info["cpu"]
    if cpu_info["model"] is not None:
        print(f"  Model: {cpu_info['model']}")
    elif cpu_info["model_error"] == "missing":
        print("  Model: Unable to detect")
    else:
        print("  Model: Unable to read /proc/cpuinfo")
    print(f"  Cores: {cpu_info['cores']}" if cpu_info["cores"] is not None else "  Cores: Unable to detect")
    print()

    print("GPU Information:")
    for g in info["gpus"]:
        if g["vendor"] == "NVIDIA":
            driver = f" (Driver: {g['driver']})" if g["driver"] else ""
            print(f"  NVIDIA: {g['name']}{driver}")
        elif g["vendor"] == "AMD":
            print(f"  AMD: GPU detected (Driver: {g['driver']})")
        else:
            print("  Intel: iGPU / Arc Desktop Graphics detected")
    if not info["gpus"]:
        print("  No supported GPU detected")
    print()

    print("hwmon Drivers:")
    if info["hwmon"]["present"]:
        for device in info["hwmon"]["devices"]:
            print(f"  {device['id']}: {device['name']}")
    else:
        print("  No hwmon devices found")
    hp_wmi = info["hp_wmi"]
    if hp_wmi["status"] == "found":
        print(f"  hp-wmi: Found ({hp_wmi['devices']} device(s))")
    elif hp_wmi["status"] == "no_hwmon":
        print("  hp-wmi: Platform found but no hwmon devices")
    else:
        print("  hp-wmi: Not found")
    print()

    pw = info["power"]
    print("Platform Profiles:")
    if pw["interface"] == "class":
        print(f"  Interface: {os.path.dirname(pw['path'])} ({pw['driver'] or 'unknown driver'})")
    else:
        print(f"  Interface: {os.path.dirname(pw['path'])} (legacy ACPI)")
    print({"ok": f"  Available: {', '.join(pw['choices'] or [])}",
           "unreadable": "  Available: Unable to read choices",
           "unsupported": "  Available: Not supported"}[pw["choices_status"]])
    print({"ok": f"  Current: {pw['current']}",
           "unreadable": "  Current: Unable to read",
           "unsupported": "  Current: Not supported"}[pw["current_status"]])
    print()

    print("Fan Control:")
    fan = info["fan"]
    if fan["hwmon_path"]:
        print(f"  hwmon path: {fan['hwmon_path']}")
        if fan["pwm1_status"] == "ok":
            status_map = {"0": "Max (Manual)", "2": "Auto (BIOS)"}
            value = fan["pwm1_enable"]
            print(f"  pwm1_enable: {status_map.get(value, f'Unknown ({value})')}")
        elif fan["pwm1_status"] == "unreadable":
            print("  pwm1_enable: Unable to read")
        else:
            print("  pwm1_enable: Not found")
        if fan["rpm"]:
            for name, rpm in fan["rpm"].items():
                print(f"  {name}_input: {rpm} RPM")
        else:
            print("  fan inputs: Not found")
    else:
        print("  hwmon path: Not found")
        print("  Fan control: hp-wmi hwmon device not available")


# ---------------------------------------------------------------- power

def cmd_power_set(profile):
    def action():
        name = power.validate_power_profile(profile)
        daemon = connect_daemon()
        if daemon:
            with daemon:
                daemon.set_power_profile(name)
            print(f"Power profile set to: {name}")
            return
        # Only ask for root once the profile name is known to be valid.
        ensure_root()
        print(f"Power profile set to: {power.set_power_profile(name)}")
    return run_action(action)


def cmd_power_apply(name):
    """ Apply a combined profile (power mode + fan setting) through core. """
    def action():
        # Validate everything before asking for root or touching hardware.
        resolved, platform_profile, fan_mode = power.resolve_combined_profile(name)
        daemon = connect_daemon()
        if daemon:
            print(f"Applying '{resolved}' profile...")
            with daemon:
                daemon.apply_profile(resolved)
            result = {"name": resolved, "platform_profile": platform_profile, "fan_mode": fan_mode}
        else:
            ensure_root()
            print(f"Applying '{resolved}' profile...")
            result = power.apply_combined_profile(resolved)
        print(f"Power profile set to: {result['platform_profile']}")
        print(fans.MODE_SET_MESSAGES[result["fan_mode"]])
        print(f"Profile '{result['name']}' applied successfully.")
    return run_action(action)


def read_power_list():
    status = power.get_power_status()
    data = {"choices": status["choices"], "combined": status["combined"], "current": status["current"]}
    try:
        power.require_choices()
    except OpenOMENError as e:
        return data, e
    return data, None


def render_power_list(data):
    if data["choices"] is None:
        return
    print("Platform profiles: " + ", ".join(data["choices"]))
    print("Combined profiles: " + ", ".join(data["combined"]))


def read_power_status():
    status = power.get_power_status()
    if not status["supported"]:
        try:
            power.require_choices()
        except OpenOMENError as e:
            return status, e
    return status, None


def render_power_status(status):
    if not status["supported"]:
        return
    print(f"Power Profile:     {status['current'] or 'Unknown'}")
    choices = status["choices"]
    print(f"Platform profiles: {', '.join(choices) if choices else 'Unable to read'}")
    print(f"Combined profiles: {', '.join(status['combined'])}")


# ---------------------------------------------------------------- rgb

def read_rgb_status():
    status = rgb.get_rgb_status()
    if status["hardware"] is None:
        return status, UnsupportedError(*rgb.NO_HARDWARE_ERROR)
    return status, None


def render_rgb_status(status):
    print(f"Keyboard Lights: {'On' if status['enabled'] else 'Off'}")
    print(f"Current Profile: {status['active_name']}" if status["active_name"] else "Current Profile: None set")
    names = ', '.join(p.get('name', pid) for pid, p in status["profiles"].items())
    print(f"Available Profiles: {names or 'None'}")


def read_rgb_list():
    return {"profiles": rgb.list_rgb_profiles()}, None


def render_rgb_list(data):
    profiles = data["profiles"]
    if not profiles:
        print("No RGB profiles found.")
        return
    print("Available Profiles:")
    for profile_id, profile in profiles.items():
        name = profile.get("name", profile_id)
        desc = profile.get("description", "")
        print(f" - {name}: {desc}" if desc else f" - {name}")


def cmd_rgb_set(name):
    """ Select a profile and show it on the keyboard (this also turns the lights on). """
    def action():
        # Validate before asking for root.
        rgb.resolve_profile(name)
        rgb.require_rgb_hardware()
        daemon = connect_daemon()
        if daemon:
            with daemon:
                result = daemon.set_rgb_profile(name)
        else:
            ensure_root()
            result = rgb.set_profile(name)
        print(result["written"])
        print(f"RGB Profile set to {result['name']} (keyboard lights on)")
    return run_action(action)


def cmd_rgb_power(on):
    def action():
        # Validate before asking for root.
        rgb.require_rgb_hardware()
        if on:
            rgb.active_profile_for_power_on()
        daemon = connect_daemon()
        if daemon:
            with daemon:
                result = daemon.set_rgb_power(on)
        else:
            ensure_root()
            result = rgb.set_power(on)
        print(result["written"])
        print(f"Keyboard lights on (profile: {result['name']})" if on else "Keyboard lights off")
    return run_action(action)


# ---------------------------------------------------------------- doctor

DOCTOR_EXIT_CODES = {"ok": EXIT_OK, "partial": EXIT_FAILURE, "unsupported": EXIT_UNSUPPORTED}

# Number of trailing '─' after each doctor section title (kept from the original output).
SECTION_RULE_WIDTH = {
    "kernel": 17,
    "fan": 22,
    "thermal": 18,
    "power": 19,
    "gpu": 24,
    "battery": 26,
    "rgb": 22,
    "daemon": 27,
}


def read_doctor():
    result = doctor.run_checks()
    error = None
    if result["status"] == "unsupported":
        error = UnsupportedError("Error: neither fan control nor platform profiles are available "
                                 "on this machine.")
    elif result["status"] == "partial":
        failed = ", ".join(c["message"] for c in result["checks"] if c["essential"] and not c["ok"])
        error = OpenOMENError(f"Error: some essential checks failed: {failed}")
    return result, error


def render_doctor(result):
    print(f"OpenOMEN {VERSION} — Hardware Compatibility Check\n")
    titles = dict(doctor.SECTIONS)
    current = None
    for check in result["checks"]:
        if check["section"] != current:
            title = titles[check["section"]]
            prefix = "" if current is None else "\n"
            # Section rules are padded to a fixed width, like "─── Fan Control ─────..."
            print(f"{prefix}─── {title} {'─' * (SECTION_RULE_WIDTH[check['section']])}")
            current = check["section"]
        print(f"[{'✓' if check['ok'] else '✗'}] {check['message']}")
    print(f"\nDoctor complete: {result['passed']} passed, {result['failed']} failed.")


def cmd_doctor(args):
    if args.json:
        result, error = read_doctor()
        print_json(result, error)
        return DOCTOR_EXIT_CODES[result["status"]]
    # Doctor only reads state, so it runs unprivileged; some checks may be less complete.
    if not is_root():
        print("Note: running without root; some checks may be incomplete (try sudo).\n")
    result, _error = read_doctor()
    render_doctor(result)
    return DOCTOR_EXIT_CODES[result["status"]]


# ---------------------------------------------------------------- rules

def require_daemon():
    """ The running daemon, or raise: rules live in the daemon, there's nothing to fall back to. """
    daemon = connect_daemon()
    if daemon is None:
        raise OpenOMENError("Error: Rules need the OpenOMEN daemon, and it isn't running.",
                            "Start it with: sudo openomen daemon enable",
                            "(Not installed? sudo openomen daemon install)")
    return daemon


def read_rules():
    try:
        with require_daemon() as daemon:
            return daemon.get_settings(), None
    except OpenOMENError as e:
        return None, e


def render_rules(settings):
    if settings is None:
        return
    rules, thermal = settings["rules"], settings["thermal"]
    source = {"ac": "plugged in", "battery": "on battery"}.get(settings["power_source"], "unknown")
    if rules["enabled"]:
        print(f"Power source rules: on ({rules['battery']} on battery, {rules['ac']} when plugged in)")
    else:
        print("Power source rules: off")
    print(f"Power source:       {source}")
    if thermal["enabled"]:
        print(f"Temperature safety: on (fans to max at {thermal['above_c']}°C, "
              f"back at {thermal['below_c']}°C)")
        if settings["temperature_c"] is not None:
            held = ", fans held at max" if settings["thermal_active"] else ""
            print(f"CPU temperature:    {settings['temperature_c']:.0f}°C{held}")
    else:
        print("Temperature safety: off")


def cmd_rules(args):
    if args.rules_command in (None, 'status'):
        if not hasattr(args, 'json'):  # bare `openomen rules`
            args.json = False
        return run_read_command(args, read_rules, render_rules)

    def action():
        with require_daemon() as daemon:
            current = daemon.get_settings()
            if args.rules_command == 'power':
                rules = current["rules"]
                if args.state == 'off':
                    print(daemon.set_rules(False, rules["battery"], rules["ac"]))
                else:
                    print(daemon.set_rules(True, args.battery or rules["battery"], args.ac or rules["ac"]))
            elif args.rules_command == 'thermal':
                thermal = current["thermal"]
                if args.state == 'off':
                    print(daemon.set_thermal(False, thermal["above_c"], thermal["below_c"]))
                else:
                    above = args.above if args.above is not None else thermal["above_c"]
                    # Keep the old gap when only --above is given.
                    below = (args.below if args.below is not None
                             else above - (thermal["above_c"] - thermal["below_c"]))
                    print(daemon.set_thermal(True, above, below))
    return run_action(action)


# ---------------------------------------------------------------- daemon

DAEMON_STATES = {
    "running": "running",
    "outdated": "running, but too old for this openomen (restart or update it)",
    "not_running": "not running",
    "no_bus": "can't reach the D-Bus system bus",
    "no_library": "can't check (the jeepney package isn't installed)",
}


def read_daemon_status():
    from .daemon import client, install
    data = client.state()
    data["service"] = install.service_state()
    return data, None


def render_daemon_status(data):
    service = data["service"]
    print(f"Daemon:    {DAEMON_STATES.get(data['state'], data['state'])}")
    if data["version"]:
        print(f"Version:   {data['version']} (this openomen: {data['client_version']})")
    if service["installed"]:
        print(f"Service:   {service['active'] or 'unknown'}, {service['enabled'] or 'unknown'} at boot")
    else:
        print("Service:   not installed (sudo openomen daemon install)")


def cmd_daemon(args, daemon_parser):
    if args.daemon_command == 'status':
        return run_read_command(args, read_daemon_status, render_daemon_status)
    if args.daemon_command == 'run':
        # Imported here: nothing else in the CLI needs the server side.
        try:
            from .daemon import service
        except ImportError as e:
            print(f"Error: The daemon needs the jeepney package ({e}).", file=sys.stderr)
            return EXIT_FAILURE
        return service.main(session_bus=args.session)

    from .daemon import install
    actions = {
        'install': lambda: install.install(binary=args.binary, destdir=args.destdir,
                                           package=args.package, start=args.start),
        'uninstall': install.uninstall,
        'enable': install.enable,
        'disable': install.disable,
    }
    if args.daemon_command not in actions:
        daemon_parser.print_help()
        return EXIT_USAGE

    def action():
        if args.daemon_command != 'install' or not args.destdir:
            ensure_root()
        for line in actions[args.daemon_command]():
            print(line)
    return run_action(action)


# ---------------------------------------------------------------- argument parsing

def build_parser():
    parser = argparse.ArgumentParser(
        description=f"CLI tool for controlling fans, power and RGB on HP OMEN/Victus laptops - V{VERSION} - audixdev",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Commands: fan, cpu, gpu, stats, info, power, rgb, rules, doctor, update, daemon
Run 'openomen <command> --help' for details.
Run 'openomen <command> -w' to watch in real-time.

Exit codes: 0 ok, 1 failed, 2 bad usage, 3 unsupported on this machine,
4 needs root, 130 interrupted.
"""
    )

    def add_watch(p):
        p.add_argument('-w', '--watch', action='store_true', help='Refresh every 1.5 seconds (exit with Ctrl+C)')

    def add_json(p):
        p.add_argument('--json', action='store_true', help='Print machine-readable JSON')

    subparsers = parser.add_subparsers(dest='command', help='Available commands')
    fan_parser = subparsers.add_parser('fan', help='Control fan behavior')
    fan_subparsers = fan_parser.add_subparsers(dest='fan_command', help='Fan commands')
    fan_subparsers.add_parser('max', help='Fans at maximum RPM')
    fan_subparsers.add_parser('auto', help='Auto/BIOS control')
    fan_subparsers.add_parser('toggle', help='Toggle fan max on/off')
    fan_status_parser = fan_subparsers.add_parser('status', help='Show current fan status')
    add_watch(fan_status_parser)
    add_json(fan_status_parser)
    cpu_parser = subparsers.add_parser('cpu', help='Read current CPU stats')
    add_watch(cpu_parser)
    add_json(cpu_parser)
    gpu_parser = subparsers.add_parser('gpu', help='Read current GPU stats')
    add_watch(gpu_parser)
    add_json(gpu_parser)
    stats_parser = subparsers.add_parser('stats', help='Print snapshot of all systems')
    add_watch(stats_parser)
    add_json(stats_parser)
    info_parser = subparsers.add_parser('info', help='Display diagnostic layout parameters')
    add_json(info_parser)
    power_parser = subparsers.add_parser('power', help='Manage power configurations')
    power_subparsers = power_parser.add_subparsers(dest='power_command', help='Power commands')
    set_parser = power_subparsers.add_parser('set', help='Set active platform power profile')
    set_parser.add_argument('profile', help='Power profile name (e.g. performance, balanced, quiet)')
    apply_parser = power_subparsers.add_parser('apply', help='Apply predefined profile templates')
    apply_parser.add_argument('profile', help='Combined profile name')
    power_list_parser = power_subparsers.add_parser('list', help='List available profiles')
    add_json(power_list_parser)
    power_status_parser = power_subparsers.add_parser('status', help='Show the current power profile')
    add_json(power_status_parser)

    # RGB command
    rgb_parser = subparsers.add_parser('rgb', help='Control keyboard RGB lighting')
    rgb_subparsers = rgb_parser.add_subparsers(dest='rgb_command', help='RGB commands')
    rgb_status_parser = rgb_subparsers.add_parser('status', help='Show current state and active profile')
    add_json(rgb_status_parser)
    rgb_list_parser = rgb_subparsers.add_parser('list', help='List available RGB profiles')
    add_json(rgb_list_parser)
    rgb_set_parser = rgb_subparsers.add_parser('set', help='Set the active RGB profile')
    rgb_set_parser.add_argument('profile', help='Profile name (e.g. rainbow, white, gaming)')
    rgb_subparsers.add_parser('on', help='Turn keyboard lights on')
    rgb_subparsers.add_parser('off', help='Turn keyboard lights off')

    doctor_parser = subparsers.add_parser('doctor', help='Check hardware compatibility and driver status')
    add_json(doctor_parser)

    # Update command with force and verification toggle arguments
    update_parser = subparsers.add_parser('update', help='Update OpenOMEN to the latest version')
    update_parser.add_argument('-f', '--force', action='store_true', help='Force direct update download from releases/latest/download')
    update_parser.add_argument('--no-verify', action='store_false', dest='verify', help='Disable post-download version execution verification')

    rules_parser = subparsers.add_parser(
        'rules', help='Automatic changes: profile by power source, max fans when hot (needs the daemon)')
    rules_subparsers = rules_parser.add_subparsers(dest='rules_command', help='Rules commands')
    rules_status_parser = rules_subparsers.add_parser('status', help='Show the rules')
    add_json(rules_status_parser)
    rules_power_parser = rules_subparsers.add_parser(
        'power', help='Switch profile when you plug in or unplug',
        description='Example: openomen rules power on --battery quiet --ac gaming')
    rules_power_parser.add_argument('state', choices=['on', 'off'])
    profile_names = list(power.COMBINED_PROFILES)
    rules_power_parser.add_argument('--battery', choices=profile_names, help='Profile on battery')
    rules_power_parser.add_argument('--ac', choices=profile_names, help='Profile when plugged in')
    rules_thermal_parser = rules_subparsers.add_parser(
        'thermal', help='Run the fans at max while the CPU is hot',
        description='Example: openomen rules thermal on --above 90 --below 80')

    def celsius(text):
        value = int(text)
        if not 0 < value < 150:
            raise argparse.ArgumentTypeError(f"{text} isn't a CPU temperature in °C")
        return value

    rules_thermal_parser.add_argument('state', choices=['on', 'off'])
    rules_thermal_parser.add_argument('--above', type=celsius, help='Fans to max at this temperature (°C)')
    rules_thermal_parser.add_argument('--below', type=celsius,
                                      help='Fans back to normal at this temperature (°C)')

    daemon_parser = subparsers.add_parser('daemon', help='Manage the OpenOMEN background service')
    daemon_subparsers = daemon_parser.add_subparsers(dest='daemon_command', help='Daemon commands')
    daemon_status_parser = daemon_subparsers.add_parser('status', help='Show whether the daemon is installed and running')
    add_json(daemon_status_parser)
    daemon_subparsers.add_parser('enable', help='Start the daemon now and at boot')
    daemon_subparsers.add_parser('disable', help='Stop the daemon and keep it off')
    install_parser = daemon_subparsers.add_parser('install', help='Install the daemon for this openomen binary')
    install_parser.add_argument('--binary', help='The openomen binary the service runs (default: this one)')
    install_parser.add_argument('--destdir', default='', help='Stage the files here instead (for packages)')
    install_parser.add_argument('--package', action='store_true', help='Use package locations (/usr/lib/systemd)')
    install_parser.add_argument('--no-start', action='store_false', dest='start',
                                help="Don't enable and start the daemon")
    daemon_subparsers.add_parser('uninstall', help='Stop the daemon and remove its files')
    run_parser = daemon_subparsers.add_parser('run', help='Run the daemon in the foreground (systemd does this)')
    run_parser.add_argument('--session', action='store_true',
                            help='Serve on the session bus instead of the system bus (for development)')

    parser.add_argument('-v', '--version', action='version', version=f'%(prog)s {VERSION}')
    return parser, {"fan": fan_parser, "power": power_parser, "rgb": rgb_parser, "daemon": daemon_parser}


def run(argv=None):
    parser, sub = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return EXIT_USAGE

    if args.command == 'fan':
        if args.fan_command in ('max', 'auto'):
            return cmd_fan_set(args.fan_command)
        if args.fan_command == 'toggle':
            return cmd_fan_toggle()
        if args.fan_command == 'status':
            return run_read_command(args, read_fan_status, render_fan_status)
        sub["fan"].print_help()
        return EXIT_USAGE

    if args.command == 'cpu':
        return run_read_command(args, read_cpu_stats, render_cpu_stats)

    if args.command == 'gpu':
        return run_read_command(args, read_gpu_stats, render_gpu_stats, gpus_to_json)

    if args.command == 'stats':
        return run_read_command(args, read_all_stats, render_all_stats, all_stats_to_json)

    if args.command == 'info':
        return run_read_command(args, lambda: (system.get_system_info(), None), render_system_info)

    if args.command == 'power':
        if args.power_command == 'set':
            return cmd_power_set(args.profile)
        if args.power_command == 'apply':
            return cmd_power_apply(args.profile)
        if args.power_command == 'list':
            return run_read_command(args, read_power_list, render_power_list)
        if args.power_command == 'status':
            return run_read_command(args, read_power_status, render_power_status)
        sub["power"].print_help()
        return EXIT_USAGE

    if args.command == 'rgb':
        if args.rgb_command == 'status':
            return run_read_command(args, read_rgb_status, render_rgb_status)
        if args.rgb_command == 'list':
            return run_read_command(args, read_rgb_list, render_rgb_list)
        if args.rgb_command == 'set':
            return cmd_rgb_set(args.profile)
        if args.rgb_command in ('on', 'off'):
            return cmd_rgb_power(args.rgb_command == 'on')
        sub["rgb"].print_help()
        return EXIT_USAGE

    if args.command == 'doctor':
        return cmd_doctor(args)

    if args.command == 'update':
        return EXIT_OK if update.update_openomen(force=args.force, verify=args.verify) else EXIT_FAILURE

    if args.command == 'rules':
        return cmd_rules(args)

    if args.command == 'daemon':
        return cmd_daemon(args, sub["daemon"])

    return EXIT_OK


def main(argv=None):
    """
    Entry point. Turns Ctrl+C, SIGTERM/SIGHUP and a closed output pipe into a
    clean exit (no traceback, cursor restored) instead of a crash.
    """
    restore_child_library_path()
    setup_logging()
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, _raise_terminated)
    try:
        code = run(argv)
        sys.stdout.flush()  # surface a broken pipe here, not during interpreter shutdown
        return code
    except BrokenPipeError:
        # The reader went away (e.g. `| head -1`); that's a normal way to stop.
        _silence_stdout()
        return EXIT_OK
    except Terminated as e:
        return 128 + e.signum
    except KeyboardInterrupt:
        try:
            if sys.stderr.isatty():
                print(file=sys.stderr)
        except (OSError, ValueError):
            pass
        return EXIT_INTERRUPTED
    finally:
        restore_cursor()
