"""
Run a change as root: start `openomen-desktop --helper ...` through pkexec.

pkexec shows the system password prompt (through the desktop's polkit agent),
then runs the helper as root. The window itself never runs as root.
"""

import json
import os
import shutil
import subprocess
import sys

from ..core.runtime import is_frozen
from .poller import run_in_background

# pkexec's own exit codes (the helper never uses these)
PKEXEC_DISMISSED = 126   # the user closed the password prompt, or polkit said no
PKEXEC_AUTH_FAILED = 127  # authentication failed, or pkexec itself couldn't run

HELPER_TIMEOUT = 120  # seconds, including the time spent typing the password
# Actions that need longer: self-update downloads and installs a ~45 MB release.
ACTION_TIMEOUTS = {"self-update": 900}


class Cancelled(Exception):
    """ The user closed the password prompt. Not worth an error message. """


class PrivilegedError(Exception):
    """ The change failed; str() is a message for the user, `hints` has more. """

    def __init__(self, message, hints=()):
        super().__init__(message)
        self.hints = list(hints)


def helper_command():
    """
    The program pkexec should run, as an absolute path (pkexec requires one):
    the release binary itself, or Python plus the openomen-desktop entry script
    when running from a checkout.

    For the release binary this must be its real path: the polkit policy
    (packaging/io.github.openomen.desktop.policy.in) names the installed file, and
    pkexec only applies it, with the OpenOMEN prompt, when the paths match.
    From a checkout no policy matches and pkexec shows its generic prompt.
    """
    if is_frozen():
        return [os.path.realpath(sys.executable)]
    script = os.path.realpath(sys.argv[0])
    if not os.path.isfile(script):
        raise PrivilegedError("Can't find the openomen-desktop script to run as root.")
    return [os.path.realpath(sys.executable), script]


def _run(action, value):
    pkexec = shutil.which("pkexec")
    if not pkexec:
        raise PrivilegedError("pkexec isn't installed, so the app can't ask for permission.",
                              ["Install your distribution's polkit package."])
    cmd = [pkexec] + helper_command() + ["--helper", action, value]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True,
                                timeout=ACTION_TIMEOUTS.get(action, HELPER_TIMEOUT))
    except subprocess.TimeoutExpired:
        raise PrivilegedError("Timed out waiting for permission.")

    reply = None
    for line in reversed(result.stdout.strip().splitlines()):
        try:
            reply = json.loads(line)
            break
        except json.JSONDecodeError:
            continue

    if reply is None:
        if result.returncode == PKEXEC_DISMISSED:
            raise Cancelled()
        if result.returncode == PKEXEC_AUTH_FAILED:
            raise PrivilegedError("Couldn't get permission to change this.",
                                  [line for line in result.stderr.strip().splitlines() if line][:3])
        raise PrivilegedError(f"The helper stopped unexpectedly (exit code {result.returncode}).",
                              [line for line in result.stderr.strip().splitlines() if line][-3:])
    if not reply.get("ok"):
        error = reply.get("error") or {}
        raise PrivilegedError(error.get("message") or "The change failed.", error.get("hints") or [])
    return reply.get("message", "")


def run_privileged(action, value, callback):
    """
    Run a helper action as root in the background, then call
    callback(message, error) on the GUI thread. error is None on success,
    a Cancelled when the user closed the prompt, or a PrivilegedError.
    """
    run_in_background(lambda: _run(action, value), callback)
