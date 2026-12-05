# Packaging files

Files that get installed alongside the `openomen-gui` binary. The release
tarball and the APT package put them in these places:

| File | Installed to |
| --- | --- |
| `openomen-gui.desktop` | `share/applications/openomen-gui.desktop` |
| `../src/openomen/gui/icons/openomen-gui.svg` | `share/icons/hicolor/scalable/apps/openomen-gui.svg` |
| `../src/openomen/gui/icons/openomen-gui.png` | `share/icons/hicolor/256x256/apps/openomen-gui.png` |
| `io.github.openomen.gui.policy.in` | `/usr/share/polkit-1/actions/io.github.openomen.gui.policy` (after filling in `@BINDIR@`) |

`share/` is `/usr/share` for the APT package and `/usr/local/share` for the
tarball install.

The polkit policy always goes to `/usr/share/polkit-1/actions`, also for the
tarball install: polkit doesn't read `/usr/local/share`. Fill in the
directory the binary was installed to, for example:

    sed 's|@BINDIR@|/usr/local/bin|' io.github.openomen.gui.policy.in \
        > /usr/share/polkit-1/actions/io.github.openomen.gui.policy

Without the policy the app still works, but the password prompt shows the
raw command instead of "Change OpenOMEN hardware settings", and asks for the
password on every change instead of remembering it for a few minutes.
NixOS doesn't read `/usr/share`; there the policy has to come from the
system configuration.

The desktop file name, the icon name and the app's `setDesktopFileName()`
are all `openomen-gui`; keep them the same so desktops match the window to
its menu entry and icon.

The icon PNG is rendered from the SVG. After editing the SVG, regenerate it
(inside `nix-shell`, or anywhere PySide6 is installed):

    python -c "import sys; from PySide6.QtGui import QGuiApplication, QImage, QPainter, Qt; from PySide6.QtSvg import QSvgRenderer; a = QGuiApplication(['x', '-platform', 'offscreen']); i = QImage(256, 256, QImage.Format_ARGB32); i.fill(Qt.transparent); p = QPainter(i); QSvgRenderer('src/openomen/gui/icons/openomen-gui.svg').render(p); p.end(); i.save('src/openomen/gui/icons/openomen-gui.png')"
