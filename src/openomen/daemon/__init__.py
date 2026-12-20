"""
openomen-daemon: a root service on the system bus that reads status and
changes fans, power mode and keyboard lighting for the CLI and the desktop app.

    openomen.daemon.api      names, API version and errors (no D-Bus library needed)
    openomen.daemon.service  the service itself (`openomen daemon run`, needs jeepney)
    openomen.daemon.client   used by the CLI and the app to make changes through it
    openomen.daemon.install  `openomen daemon install/uninstall/enable/disable`
    files/                   its systemd unit, D-Bus policy and polkit action
"""
