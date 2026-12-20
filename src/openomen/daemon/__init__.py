"""
openomen-daemon: a root service on the system bus that reads status and
changes fans, power mode and keyboard lighting for the CLI and the desktop app.

    openomen.daemon.api      names, API version and errors (no D-Bus library needed)
    openomen.daemon.service  the service itself (needs jeepney)
"""
