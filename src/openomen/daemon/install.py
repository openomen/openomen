"""
Install, remove, enable and disable openomen-daemon (`openomen daemon ...`).

The openomen binary carries the three files the daemon needs (files/), so
every way of installing OpenOMEN uses this one code path: install.sh, the
desktop app's installer and the APT package build all run
`openomen daemon install`.

    /etc/systemd/system/openomen-daemon.service      (/usr/lib/systemd/system for packages)
    /usr/share/dbus-1/system.d/io.github.openomen.Daemon.conf
    /usr/share/polkit-1/actions/io.github.openomen.daemon.policy

The service is enabled and started on the first install. Installing again
(an update) only restarts it if it is running, so a daemon the user turned
off with `openomen daemon disable` stays off.
"""

import grp
import os
import re
import shutil
import subprocess
import sys

from ..core.errors import NeedsRootError, OpenOMENError
from ..core.runtime import is_frozen, is_root

UNIT_NAME = "openomen-daemon.service"
LOCAL_UNIT_DIR = "/etc/systemd/system"
PACKAGE_UNIT_DIR = "/usr/lib/systemd/system"
DBUS_CONF = "/usr/share/dbus-1/system.d/io.github.openomen.Daemon.conf"
POLKIT_POLICY = "/usr/share/polkit-1/actions/io.github.openomen.daemon.policy"

FILES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "files")
SYSTEMCTL_TIMEOUT = 60


def _file(name):
    with open(os.path.join(FILES_DIR, name)) as f:
        return f.read()


def default_binary():
    """ The openomen binary the service should run: this one, when it's the release binary. """
    if is_frozen():
        return os.path.realpath(sys.executable)
    return None


def _dpkg_owner(path):
    """ The APT package that owns path, or None. """
    if not shutil.which("dpkg-query"):
        return None
    result = subprocess.run(["dpkg-query", "-S", path], capture_output=True, text=True)
    if result.returncode != 0:
        return None
    return result.stdout.split(":")[0].strip() or None


def _write(path, content, mode=0o644):
    """ Write a file atomically (a running dbus/polkit never sees half of it). """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp-{os.getpid()}"
    with open(tmp, "w") as f:
        f.write(content)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def _systemctl(*args, check=True):
    try:
        result = subprocess.run(["systemctl", *args], capture_output=True, text=True,
                                timeout=SYSTEMCTL_TIMEOUT)
    except FileNotFoundError:
        raise OpenOMENError("Error: systemctl not found; the daemon needs systemd.")
    except subprocess.TimeoutExpired:
        raise OpenOMENError(f"Error: 'systemctl {' '.join(args)}' timed out.")
    if check and result.returncode != 0:
        raise OpenOMENError(f"Error: 'systemctl {' '.join(args)}' failed.",
                            *[line for line in result.stderr.strip().splitlines() if line][:3])
    return result


def _reload_dbus():
    """ Make the bus read the new policy now (dbus-daemon notices by itself, dbus-broker doesn't). """
    if shutil.which("busctl"):
        subprocess.run(["busctl", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus",
                        "org.freedesktop.DBus", "ReloadConfig"], capture_output=True, timeout=30)


def _require_system():
    if not is_root():
        raise NeedsRootError("Error: This needs root. Run it with sudo.")
    if os.path.exists("/etc/NIXOS"):
        raise OpenOMENError("Error: NixOS doesn't read /usr/share; set the daemon up in your "
                            "system configuration instead.")


def unit_path():
    """ The installed unit file, or None. """
    for unit_dir in (LOCAL_UNIT_DIR, PACKAGE_UNIT_DIR, "/lib/systemd/system"):
        path = os.path.join(unit_dir, UNIT_NAME)
        if os.path.exists(path):
            return path
    return None


# Groups that may have write access to the binary or its folder. Their
# members can already change what root runs: root's own group, and on Debian
# "staff", the group that manages /usr/local.
TRUSTED_GROUPS = ("root", "staff")


def _trusted_gids():
    gids = {0}
    for name in TRUSTED_GROUPS:
        try:
            gids.add(grp.getgrnam(name).gr_gid)
        except KeyError:
            pass
    return gids


def _require_root_owned(binary):
    """
    The service runs `binary` as root, so only root (or a trusted group) may
    be able to change it, or swap it out through its folder.
    """
    trusted = _trusted_gids()
    for path in (binary, os.path.dirname(binary)):
        try:
            st = os.stat(path)
        except OSError as e:
            raise OpenOMENError(f"Error: Can't use {path}: {e.strerror}.")
        group_writable = st.st_mode & 0o020 and st.st_gid not in trusted
        if st.st_uid != 0 or st.st_mode & 0o002 or group_writable:
            raise OpenOMENError(f"Error: {path} can be changed by users other than root, "
                                "so the root service can't run openomen from there.",
                                f"To fix it: sudo chown root:root {path} && sudo chmod go-w {path}",
                                "or install openomen to a folder only root can change.")


def install(binary=None, destdir="", package=False, start=True):
    """
    Install the daemon's files for `binary`. Returns lines to print.

    destdir: stage the files under this directory (for building packages);
             nothing is started then and root isn't needed.
    package: use the package locations (/usr/lib/systemd/system).
    start:   enable and start the service on a first install.
    """
    binary = binary or default_binary()
    if not binary:
        raise OpenOMENError("Error: Can't tell which openomen binary the service should run.",
                            "Run this from the release binary, or pass --binary /path/to/openomen.")
    if not re.fullmatch(r"/[A-Za-z0-9._/-]+", binary):
        raise OpenOMENError(f"Error: The binary path must be a plain absolute path, got {binary!r}.")

    unit_dir = PACKAGE_UNIT_DIR if package else LOCAL_UNIT_DIR
    if not destdir:
        _require_system()
        _require_root_owned(binary)
        owner = _dpkg_owner(os.path.join(PACKAGE_UNIT_DIR, UNIT_NAME))
        if owner and not package:
            return [f"The daemon comes with the '{owner}' APT package; it's updated with the package."]
        first_install = unit_path() is None

    _write(destdir + os.path.join(unit_dir, UNIT_NAME),
           _file("openomen-daemon.service.in").replace("@OPENOMEN@", binary))
    _write(destdir + DBUS_CONF, _file("io.github.openomen.Daemon.conf"))
    _write(destdir + POLKIT_POLICY, _file("io.github.openomen.daemon.policy"))
    lines = [f"Installed the OpenOMEN daemon ({UNIT_NAME}, running {binary})."]
    if destdir:
        return lines

    _reload_dbus()
    _systemctl("daemon-reload")
    if first_install and start:
        _systemctl("enable", "--now", UNIT_NAME)
        lines.append("Started it; it also starts at boot. Turn it off with: sudo openomen daemon disable")
    else:
        # An update: pick up the new binary, but leave a stopped daemon stopped.
        _systemctl("try-restart", UNIT_NAME)
        if _systemctl("is-active", "--quiet", UNIT_NAME, check=False).returncode == 0:
            lines.append("Restarted it.")
        else:
            lines.append("It isn't running. Start it with: sudo openomen daemon enable")
    return lines


def uninstall():
    """ Stop the daemon and remove its files. Returns lines to print. """
    _require_system()
    owner = _dpkg_owner(os.path.join(PACKAGE_UNIT_DIR, UNIT_NAME))
    if owner:
        raise OpenOMENError(f"Error: The daemon comes with the '{owner}' APT package.",
                            f"Remove it with: sudo apt remove {owner}")
    path = os.path.join(LOCAL_UNIT_DIR, UNIT_NAME)
    if os.path.exists(path):
        _systemctl("disable", "--now", UNIT_NAME, check=False)
    for f in (path, DBUS_CONF, POLKIT_POLICY):
        try:
            os.remove(f)
        except FileNotFoundError:
            pass
    _systemctl("daemon-reload", check=False)
    _reload_dbus()
    return ["Removed the OpenOMEN daemon."]


def enable():
    _require_system()
    if not unit_path():
        raise OpenOMENError("Error: The daemon isn't installed.", "Install it with: sudo openomen daemon install")
    _systemctl("enable", "--now", UNIT_NAME)
    return ["The OpenOMEN daemon is running and starts at boot."]


def disable():
    _require_system()
    if not unit_path():
        raise OpenOMENError("Error: The daemon isn't installed.")
    _systemctl("disable", "--now", UNIT_NAME)
    return ["The OpenOMEN daemon is stopped and won't start at boot.",
            "openomen will write settings directly (with sudo) until you enable it again."]


def service_state():
    """ {"installed": bool, "enabled": str|None, "active": str|None} from systemd. """
    if not unit_path():
        return {"installed": False, "enabled": None, "active": None}
    try:
        enabled = _systemctl("is-enabled", UNIT_NAME, check=False).stdout.strip() or None
        active = _systemctl("is-active", UNIT_NAME, check=False).stdout.strip() or None
    except OpenOMENError:
        enabled = active = None
    return {"installed": True, "enabled": enabled, "active": active}
