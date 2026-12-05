# Packaging files

Files that get installed alongside the `openomen-gui` binary. The release
tarball and the APT package put them in these places:

| File | Installed to |
| --- | --- |
| `openomen-gui.desktop` | `share/applications/openomen-gui.desktop` |
| `../src/openomen/gui/icons/openomen-gui.svg` | `share/icons/hicolor/scalable/apps/openomen-gui.svg` |
| `../src/openomen/gui/icons/openomen-gui.png` | `share/icons/hicolor/256x256/apps/openomen-gui.png` |

`share/` is `/usr/share` for the APT package and `/usr/local/share` for the
tarball install.

The desktop file name, the icon name and the app's `setDesktopFileName()`
are all `openomen-gui`; keep them the same so desktops match the window to
its menu entry and icon.

The icon PNG is rendered from the SVG. After editing the SVG, regenerate it
(inside `nix-shell`, or anywhere PySide6 is installed):

    python -c "import sys; from PySide6.QtGui import QGuiApplication, QImage, QPainter, Qt; from PySide6.QtSvg import QSvgRenderer; a = QGuiApplication(['x', '-platform', 'offscreen']); i = QImage(256, 256, QImage.Format_ARGB32); i.fill(Qt.transparent); p = QPainter(i); QSvgRenderer('src/openomen/gui/icons/openomen-gui.svg').render(p); p.end(); i.save('src/openomen/gui/icons/openomen-gui.png')"
