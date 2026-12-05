"""
OpenOMEN GUI (PySide6).

Reads hardware state straight from openomen.core on a background thread.
Changes run as root through pkexec: the window starts `openomen-desktop
--helper ...` (helper.py, via privileged.py) and never runs as root itself.
"""
