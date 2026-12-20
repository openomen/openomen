#!/usr/bin/env bash
# Installs the OpenOMEN desktop app from an unpacked release tarball
# (openomen-desktop-linux-x86_64.tar.gz). Ships in the tarball as install.sh:
#
#   tar xf openomen-desktop-linux-x86_64.tar.gz
#   sudo ./openomen-desktop/install.sh
#
# Installs (PREFIX defaults to /usr/local):
#   PREFIX/bin/openomen-desktop
#   PREFIX/share/applications/openomen-desktop.desktop
#   PREFIX/share/icons/hicolor/{scalable,256x256}/apps/openomen-desktop.{svg,png}
#   PREFIX/share/openomen-desktop/uninstall.sh
#   /usr/share/polkit-1/actions/io.github.openomen.desktop.policy
#     (always /usr/share: polkit doesn't read /usr/local)
#   PREFIX/bin/openomen, the command line tool, which also runs the daemon;
#     `openomen daemon install` sets up openomen-daemon.service with its
#     D-Bus and polkit files, and starts it
#
# For building packages, DESTDIR puts everything under a staging directory and
# skips the root check, the binary check and the desktop cache refresh. It
# also leaves out openomen and the daemon: the APT package gets those from
# the openomen package.
#   DESTDIR=pkg PREFIX=/usr ./install.sh
set -Eeuo pipefail

readonly PREFIX="${PREFIX:-/usr/local}"
readonly DESTDIR="${DESTDIR:-}"
readonly POLICY_NAME="io.github.openomen.desktop.policy"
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
for f in openomen-desktop openomen openomen-desktop.desktop openomen-desktop.svg openomen-desktop.png \
         "$POLICY_NAME.in" uninstall.sh; do
    [[ -f "$src/$f" ]] || die "Missing '$f' next to this script. Run it from the unpacked release tarball."
done

bindir="$PREFIX/bin"
sharedir="$PREFIX/share"

if [[ -z "$DESTDIR" ]]; then
    [[ $EUID -eq 0 ]] || die "Run this installer with sudo."
    if [[ -e /etc/NIXOS ]]; then
        die "NixOS can't run this prebuilt binary or read /usr/share. Run the GUI from a checkout with 'nix-shell --run ./openomen-desktop' instead."
    fi
    # Don't fight the APT package over the shared polkit file.
    if command -v dpkg-query >/dev/null 2>&1 &&
       dpkg-query -S "$POLKIT_DIR/$POLICY_NAME" >/dev/null 2>&1; then
        die "The OpenOMEN desktop app is installed through APT. Update it with 'sudo apt update && sudo apt upgrade', or remove that package first."
    fi
    printf 'Checking that the app runs on this system...\n'
    if ! version_output="$("$src/openomen-desktop" --version 2>&1)"; then
        die "The app doesn't run on this system: ${version_output}"
    fi
    printf 'Found: %s\n' "$version_output"
fi

printf 'Installing the OpenOMEN desktop app to %s%s\n' "$DESTDIR" "$PREFIX"

install -Dm755 "$src/openomen-desktop" "$DESTDIR$bindir/openomen-desktop"

# Absolute Exec path, so the menu entry works even when PREFIX/bin isn't on PATH.
sed "s|^Exec=openomen-desktop|Exec=$bindir/openomen-desktop|" "$src/openomen-desktop.desktop" \
    | install -Dm644 /dev/stdin "$DESTDIR$sharedir/applications/openomen-desktop.desktop"

install -Dm644 "$src/openomen-desktop.svg" "$DESTDIR$sharedir/icons/hicolor/scalable/apps/openomen-desktop.svg"
install -Dm644 "$src/openomen-desktop.png" "$DESTDIR$sharedir/icons/hicolor/256x256/apps/openomen-desktop.png"

# pkexec only shows the OpenOMEN prompt for exactly this path.
sed "s|@BINDIR@|$bindir|" "$src/$POLICY_NAME.in" \
    | install -Dm644 /dev/stdin "$DESTDIR$POLKIT_DIR/$POLICY_NAME"

install -Dm755 "$src/uninstall.sh" "$DESTDIR$sharedir/openomen-desktop/uninstall.sh"

if [[ -z "$DESTDIR" ]]; then
    # The command line tool and the daemon the app makes its changes through.
    # When the openomen APT package provides them, leave them to APT.
    if command -v dpkg-query >/dev/null 2>&1 &&
       dpkg-query -S "$bindir/openomen" >/dev/null 2>&1; then
        printf 'Keeping the openomen command and daemon from the APT package.\n'
    else
        install -Dm755 "$src/openomen" "$bindir/openomen"
        if [[ -d /run/systemd/system ]]; then
            if ! "$bindir/openomen" daemon install; then
                printf 'Warning: the OpenOMEN daemon could not be set up; the app will ask for your password for changes.\n' >&2
            fi
        else
            printf 'Note: systemd is not running, so the OpenOMEN daemon was not set up; the app will ask for your password for changes.\n'
        fi
    fi
fi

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
    printf '\nOpenOMEN desktop app installed. Find "OpenOMEN" in your app menu, or run: openomen-desktop\n'
    printf 'To remove it later: sudo %s/openomen-desktop/uninstall.sh\n' "$sharedir"
fi
