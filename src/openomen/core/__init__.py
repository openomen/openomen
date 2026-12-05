"""
Hardware access layer shared by the CLI and the GUI.

Rules for everything in this package:
- Never print. Return data (dicts/lists/strings) instead.
- Fatal problems raise OpenOMENError (or UnsupportedError / NeedsRootError,
  which carry their own exit code); its `lines` are the exact messages the
  CLI prints to stderr (the first line is the main message).
- Non-fatal problems (a sensor that can't be read, a broken profile file) are
  reported through the "openomen" logger and the function returns None/[].
- Never ask for root. Callers decide how to get privileges (the CLI re-runs
  itself with sudo, the GUI will go through pkexec).
- Field names are snake_case with the unit as a suffix (temperature_c,
  utilization_pct, freq_mhz, vram_used_mib, power_w). The CLI's --json output
  uses the same dicts, wrapped with SCHEMA_VERSION.
"""

import logging

from .errors import (EXIT_FAILURE, EXIT_INTERRUPTED, EXIT_NEEDS_ROOT, EXIT_OK,
                     EXIT_UNSUPPORTED, EXIT_USAGE, NeedsRootError, OpenOMENError,
                     UnsupportedError)

log = logging.getLogger("openomen")

# Bump when a --json field is renamed or removed (adding fields doesn't need a bump).
SCHEMA_VERSION = 1

__all__ = ["OpenOMENError", "UnsupportedError", "NeedsRootError", "SCHEMA_VERSION", "log",
           "EXIT_OK", "EXIT_FAILURE", "EXIT_USAGE", "EXIT_UNSUPPORTED", "EXIT_NEEDS_ROOT",
           "EXIT_INTERRUPTED"]
