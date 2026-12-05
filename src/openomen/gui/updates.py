"""
Updates for the desktop app. No Qt here: the root helper uses self_update().

- check_for_update()  (window, as the user)   is there a newer release?
- install_kind()                              how this copy was installed,
                                              which decides how it can update
- self_update()       (helper, as root)       download, verify and install the
                                              latest release over this copy

self_update() takes nothing from the caller: it looks up the release itself,
checks the download against GitHub's published SHA-256 and the new binary's
version, and only then runs that release's own install.sh.
"""

import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile

from .. import VERSION
from ..core import log
from ..core.errors import OpenOMENError
from ..core.runtime import is_frozen, real_user_home
from ..core.update import (DESKTOP_ASSET_NAME, UpdateError, download_file, fetch_expected_sha256,
                           find_latest_release, format_version, is_dpkg_managed, make_ssl_context,
                           parse_version)

PACKAGE_DIR = "openomen-desktop"      # top folder inside the release tarball
UNINSTALLER = os.path.join("share", "openomen-desktop", "uninstall.sh")  # marks a tarball install
INSTALL_TIMEOUT = 300                 # seconds for the release's install.sh


# ---- how this copy was installed -------------------------------------------

def installed_binary():
    """ Real path of the running release binary, or None when running from source. """
    return os.path.realpath(sys.executable) if is_frozen() else None


def install_kind():
    """
    "tarball"  installed by install.sh / the release tarball: can update itself
    "apt"      owned by the openomen-desktop package: update through APT
    "source"   running from a checkout
    "unknown"  a release binary copied somewhere by hand
    """
    binary = installed_binary()
    if binary is None:
        return "source"
    try:
        if is_dpkg_managed(binary):
            return "apt"
    except OSError:
        pass
    prefix = os.path.dirname(os.path.dirname(binary))
    if os.path.isfile(os.path.join(prefix, UNINSTALLER)):
        return "tarball"
    return "unknown"


# ---- checking (as the user) --------------------------------------------------

def check_for_update():
    """
    The newest release if it is newer than this app, else None:
        {"version": (x, y, z), "label": "0.6.0", "page": release page URL or None}
    Raises UpdateError / OSError / ValueError when GitHub can't be reached or read.
    """
    release = find_latest_release(make_ssl_context(), DESKTOP_ASSET_NAME)
    current = parse_version(VERSION)
    if current is not None and release["version"] <= current:
        return None
    return {"version": release["version"], "label": ".".join(map(str, release["version"])),
            "page": release.get("page")}


# ---- remembering "Later" -----------------------------------------------------

def _settings_path():
    return os.path.join(real_user_home(), ".config", "openomen", "desktop.json")


def _load_settings():
    try:
        with open(_settings_path(), "r") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def skipped_version():
    """ The version the user said "Later" to; its popup isn't shown again. """
    return _load_settings().get("skipped_update")


def skip_version(label):
    settings = _load_settings()
    settings["skipped_update"] = label
    path = _settings_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump(settings, f, indent=4)
    except OSError as e:
        log.warning(f"Warning: could not save update settings: {e}")


# ---- installing (as root, from the helper) -----------------------------------

def _binary_version(path):
    """ Version reported by `path --version`, or None. Never starts the window. """
    # A fresh start for the child bootloader instead of reusing our unpacked bundle.
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    try:
        result = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=30, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return parse_version(result.stdout)


def self_update():
    """ Install the latest release over this copy. Needs root. Returns a message. """
    kind = install_kind()
    if kind == "apt":
        raise OpenOMENError("Error: OpenOMEN was installed with APT.",
                            "Update it with: sudo apt update && sudo apt upgrade")
    if kind != "tarball":
        raise OpenOMENError("Error: This copy of OpenOMEN can't update itself.",
                            "Download the new version from the release page instead.")
    prefix = os.path.dirname(os.path.dirname(installed_binary()))

    try:
        ssl_context = make_ssl_context()
        release = find_latest_release(ssl_context, DESKTOP_ASSET_NAME)
        current = parse_version(VERSION)
        if current is not None and release["version"] <= current:
            return f"OpenOMEN is already up to date ({format_version(current)})."
        expected_sha = fetch_expected_sha256(release["digest"], release["checksum_url"], ssl_context)
        if not expected_sha:
            raise OpenOMENError("Error: This release publishes no SHA-256 checksum, so it wasn't installed.")

        workdir = tempfile.mkdtemp(prefix="openomen-desktop-update-")
        try:
            archive = os.path.join(workdir, DESKTOP_ASSET_NAME)
            if download_file(release["url"], archive, ssl_context) != expected_sha:
                raise OpenOMENError("Error: The download doesn't match the release's SHA-256 checksum, "
                                    "so it wasn't installed.")
            with tarfile.open(archive, "r:gz") as tar:
                # "data" refuses absolute paths, links out of the folder and device files.
                tar.extractall(workdir, filter="data")
            package = os.path.join(workdir, PACKAGE_DIR)
            binary = os.path.join(package, "openomen-desktop")
            installer = os.path.join(package, "install.sh")
            if not (os.path.isfile(binary) and os.path.isfile(installer)):
                raise OpenOMENError("Error: The download doesn't contain the expected files.")

            found = _binary_version(binary)
            if found != release["version"]:
                raise OpenOMENError(f"Error: The downloaded app reports {format_version(found)}, "
                                    f"expected {format_version(release['version'])}.")

            result = subprocess.run(["bash", installer], env=dict(os.environ, PREFIX=prefix),
                                    capture_output=True, text=True, timeout=INSTALL_TIMEOUT)
            if result.returncode != 0:
                output = (result.stderr.strip() or result.stdout.strip()).splitlines()
                raise OpenOMENError("Error: The installer failed.", *output[-3:])
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
    except UpdateError as e:
        raise OpenOMENError(f"Error: {e}")
    except (OSError, ValueError, tarfile.TarError, subprocess.TimeoutExpired) as e:
        raise OpenOMENError(f"Error: Update failed: {e}")
    return f"Updated to {format_version(release['version'])}."
