"""
Errors raised by openomen.core, and the process exit codes they map to.

Exit codes (shared by text and --json output, so scripts and the GUI can
tell "this laptop can't do that" apart from "it went wrong"):

    0    success
    1    failure (a read or write went wrong, invalid input)
    2    bad command line (argparse)
    3    unsupported: the hardware/driver/kernel interface is missing
    4    needs root: permission denied, run with sudo / pkexec
    130  interrupted (Ctrl+C); 143 when stopped with SIGTERM
"""

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_USAGE = 2
EXIT_UNSUPPORTED = 3
EXIT_NEEDS_ROOT = 4
EXIT_INTERRUPTED = 130


class OpenOMENError(Exception):
    """
    A failure with a message meant for the user.

    `lines` holds the full message as the CLI prints it (first line is the
    error itself, following lines are hints). `str(error)` is the first line.
    """

    exit_code = EXIT_FAILURE
    kind = "failed"

    def __init__(self, *lines):
        super().__init__(lines[0] if lines else "")
        self.lines = list(lines)

    @property
    def message(self):
        """ First line without a leading 'Error: ' prefix, for UIs that style errors themselves. """
        first = self.lines[0] if self.lines else ""
        return first[len("Error: "):] if first.startswith("Error: ") else first

    @property
    def hints(self):
        return self.lines[1:]

    def with_hint(self, *extra):
        """ The same kind of error with extra lines appended. """
        return type(self)(*self.lines, *extra)

    def to_dict(self):
        """ {"kind", "exit_code", "message", "hints"} for JSON output. """
        return {"kind": self.kind, "exit_code": self.exit_code,
                "message": self.message, "hints": self.hints}


class UnsupportedError(OpenOMENError):
    """ The hardware, driver or kernel interface needed for this isn't there. """
    exit_code = EXIT_UNSUPPORTED
    kind = "unsupported"


class NeedsRootError(OpenOMENError):
    """ Permission denied; the operation has to run as root. """
    exit_code = EXIT_NEEDS_ROOT
    kind = "needs_root"
