# Packaging files

Files that get installed alongside the `openomen-desktop` binary.

Each release has `openomen-desktop-linux-x86_64.tar.gz` (built by
`.github/workflows/release.yml`), an `openomen-desktop/` folder with the binary,
these files, and `install-desktop.sh` / `uninstall-desktop.sh` renamed to
`install.sh` / `uninstall.sh`. Users install it with
`curl -fsSL .../install.sh | sudo bash -s -- --desktop` (the top-level
install.sh downloads the tarball and runs its install.sh), or by unpacking
it and running `sudo ./openomen-desktop/install.sh`. `install-desktop.sh` also
takes `DESTDIR` and `PREFIX` for building packages, so the APT package
installs exactly the same files.

The installers put them in these places:

| File | Installed to |
| --- | --- |
| `openomen-desktop.desktop` | `share/applications/openomen-desktop.desktop` |
| `../src/openomen/gui/icons/openomen-desktop.svg` | `share/icons/hicolor/scalable/apps/openomen-desktop.svg` |
| `../src/openomen/gui/icons/openomen-desktop.png` | `share/icons/hicolor/256x256/apps/openomen-desktop.png` |
| `io.github.openomen.desktop.policy.in` | `/usr/share/polkit-1/actions/io.github.openomen.desktop.policy` (after filling in `@BINDIR@`) |

For the daemon (`openomen daemon`, not installed by the installers yet):

| File | Installed to |
| --- | --- |
| `io.github.openomen.Daemon.conf` | `/usr/share/dbus-1/system.d/io.github.openomen.Daemon.conf` |
| `io.github.openomen.daemon.policy` | `/usr/share/polkit-1/actions/io.github.openomen.daemon.policy` |

`share/` is `/usr/share` for the APT package and `/usr/local/share` for the
tarball install.

The polkit policy always goes to `/usr/share/polkit-1/actions`, also for the
tarball install: polkit doesn't read `/usr/local/share`. Fill in the
directory the binary was installed to, for example:

    sed 's|@BINDIR@|/usr/local/bin|' io.github.openomen.desktop.policy.in \
        > /usr/share/polkit-1/actions/io.github.openomen.desktop.policy

Without the policy the app still works, but the password prompt shows the
raw command instead of "Change OpenOMEN hardware settings", and asks for the
password on every change instead of remembering it for a few minutes.
NixOS doesn't read `/usr/share`; there the policy has to come from the
system configuration.

The desktop file name, the icon name and the app's `setDesktopFileName()`
are all `openomen-desktop`; keep them the same so desktops match the window to
its menu entry and icon.

The icon PNG is rendered from the SVG. After editing the SVG, regenerate it
(inside `nix-shell`, or anywhere PySide6 is installed):

    python -c "import sys; from PySide6.QtGui import QGuiApplication, QImage, QPainter, Qt; from PySide6.QtSvg import QSvgRenderer; a = QGuiApplication(['x', '-platform', 'offscreen']); i = QImage(256, 256, QImage.Format_ARGB32); i.fill(Qt.transparent); p = QPainter(i); QSvgRenderer('src/openomen/gui/icons/openomen-desktop.svg').render(p); p.end(); i.save('src/openomen/gui/icons/openomen-desktop.png')"
