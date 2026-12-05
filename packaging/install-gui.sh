#!/usr/bin/env bash
# Installs the OpenOMEN GUI from an unpacked release tarball
# (openomen-gui-linux-x86_64.tar.gz). Ships in the tarball as install.sh:
#
#   tar xf openomen-gui-linux-x86_64.tar.gz
#   sudo ./openomen-gui/install.sh
#
# Installs (PREFIX defaults to /usr/local):
#   PREFIX/bin/openomen-gui
#   PREFIX/share/applications/openomen-gui.desktop
#   PREFIX/share/icons/hicolor/{scalable,256x256}/apps/openomen-gui.{svg,png}
#   PREFIX/share/openomen-gui/uninstall.sh
#   /usr/share/polkit-1/actions/io.github.openomen.gui.policy
#     (always /usr/share: polkit doesn't read /usr/local)
#
# For building packages, DESTDIR puts everything under a staging directory and
# skips the root check, the binary check and the desktop cache refresh:
#   DESTDIR=pkg PREFIX=/usr ./install.sh
set -Eeuo pipefail

readonly PREFIX="${PREFIX:-/usr/local}"
readonly DESTDIR="${DESTDIR:-}"
readonly POLICY_NAME="io.github.openomen.gui.policy"
readonly POLKIT_DIR="/usr/share/polkit-1/actions"

die() {
    printf 'Error: %s\n' "$*" >&2
    exit 1
}

case "${1:-}" in
    "") ;;
    -h|--help)
        # Print the comment block at the top of this file.
        awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"
        exit 0
        ;;
    *) die "Unknown argument: $1 (see --help)" ;;
esac

# The prefix ends up in the desktop file and the polkit policy, so keep it a
# plain absolute path.
[[ "$PREFIX" =~ ^/[A-Za-z0-9._/-]*$ ]] || die "PREFIX must be a plain absolute path, got '$PREFIX'."

src="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
for f in openomen-gui openomen-gui.desktop openomen-gui.svg openomen-gui.png \
         "$POLICY_NAME.in" uninstall.sh; do
    [[ -f "$src/$f" ]] || die "Missing '$f' next to this script. Run it from the unpacked release tarball."
done

bindir="$PREFIX/bin"
sharedir="$PREFIX/share"

if [[ -z "$DESTDIR" ]]; then
    [[ $EUID -eq 0 ]] || die "Run this installer with sudo."
    if [[ -e /etc/NIXOS ]]; then
        die "NixOS can't run this prebuilt binary or read /usr/share. Run the GUI from a checkout with 'nix-shell --run ./openomen-gui' instead."
    fi
    # Don't fight the APT package over the shared polkit file.
    if command -v dpkg-query >/dev/null 2>&1 &&
       dpkg-query -S "$POLKIT_DIR/$POLICY_NAME" >/dev/null 2>&1; then
        die "The OpenOMEN GUI is installed through APT. Update it with 'sudo apt update && sudo apt upgrade', or remove that package first."
    fi
    printf 'Checking that the app runs on this system...\n'
    if ! version_output="$("$src/openomen-gui" --version 2>&1)"; then
        die "The app doesn't run on this system: ${version_output}"
    fi
    printf 'Found: %s\n' "$version_output"
fi

printf 'Installing OpenOMEN GUI to %s%s\n' "$DESTDIR" "$PREFIX"

install -Dm755 "$src/openomen-gui" "$DESTDIR$bindir/openomen-gui"

# Absolute Exec path, so the menu entry works even when PREFIX/bin isn't on PATH.
sed "s|^Exec=openomen-gui|Exec=$bindir/openomen-gui|" "$src/openomen-gui.desktop" \
    | install -Dm644 /dev/stdin "$DESTDIR$sharedir/applications/openomen-gui.desktop"

install -Dm644 "$src/openomen-gui.svg" "$DESTDIR$sharedir/icons/hicolor/scalable/apps/openomen-gui.svg"
install -Dm644 "$src/openomen-gui.png" "$DESTDIR$sharedir/icons/hicolor/256x256/apps/openomen-gui.png"

# pkexec only shows the OpenOMEN prompt for exactly this path.
sed "s|@BINDIR@|$bindir|" "$src/$POLICY_NAME.in" \
    | install -Dm644 /dev/stdin "$DESTDIR$POLKIT_DIR/$POLICY_NAME"

install -Dm755 "$src/uninstall.sh" "$DESTDIR$sharedir/openomen-gui/uninstall.sh"

if [[ -z "$DESTDIR" ]]; then
    # Let menus and icon themes notice the new files right away.
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database -q "$sharedir/applications" || true
    fi
    if command -v gtk-update-icon-cache >/dev/null 2>&1 && [[ -f "$sharedir/icons/hicolor/index.theme" ]]; then
        gtk-update-icon-cache -q -t "$sharedir/icons/hicolor" || true
    fi
    if ! command -v pkexec >/dev/null 2>&1; then
        printf '\nNote: pkexec was not found. The app can show your laptop'"'"'s state, but it needs\n'
        printf 'pkexec (from your distribution'"'"'s polkit package) to change settings.\n'
    fi
    printf '\nOpenOMEN GUI installed. Find "OpenOMEN" in your app menu, or run: openomen-gui\n'
    printf 'To remove it later: sudo %s/openomen-gui/uninstall.sh\n' "$sharedir"
fi
