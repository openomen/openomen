#!/usr/bin/env bash
# Removes the OpenOMEN desktop app installed by install.sh from the release tarball.
# install.sh copies this script to PREFIX/share/openomen-desktop/uninstall.sh:
#
#   sudo /usr/local/share/openomen-desktop/uninstall.sh
#
# This also removes the openomen command and its daemon, which the installer
# added. Your keyboard lighting profiles in ~/.config/openomen are left alone.
set -Eeuo pipefail

readonly POLICY="/usr/share/polkit-1/actions/io.github.openomen.desktop.policy"

die() {
    printf 'Error: %s\n' "$*" >&2
    exit 1
}

case "${1:-}" in
    "") ;;
    -h|--help)
        awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"
        exit 0
        ;;
    *) die "Unknown argument: $1 (see --help)" ;;
esac

[[ $EUID -eq 0 ]] || die "Run this uninstaller with sudo."

# This script lives in PREFIX/share/openomen-desktop, so PREFIX is three levels up.
here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
[[ "$here" == */share/openomen-desktop ]] ||
    die "Run the copy installed in PREFIX/share/openomen-desktop/, not the one in the tarball."
prefix="$(dirname -- "$(dirname -- "$here")")"
sharedir="$prefix/share"

printf 'Removing the OpenOMEN desktop app from %s\n' "$prefix"

# The installer also put the openomen command and its daemon here (unless the
# APT package provides them; then they stay).
if [[ -x "$prefix/bin/openomen" ]] &&
   ! { command -v dpkg-query >/dev/null 2>&1 && dpkg-query -S "$prefix/bin/openomen" >/dev/null 2>&1; }; then
    "$prefix/bin/openomen" daemon uninstall || printf 'Warning: could not remove the OpenOMEN daemon.\n' >&2
    rm -f -- "$prefix/bin/openomen"
    printf 'Removed the openomen command too; install.sh puts it back if you want to keep using it.\n'
fi

rm -f -- "$prefix/bin/openomen-desktop" \
         "$sharedir/applications/openomen-desktop.desktop" \
         "$sharedir/icons/hicolor/scalable/apps/openomen-desktop.svg" \
         "$sharedir/icons/hicolor/256x256/apps/openomen-desktop.png"

# The policy is shared with the APT package; only remove the one pointing here.
if [[ -f "$POLICY" ]] && grep -qF ">$prefix/bin/openomen-desktop<" "$POLICY"; then
    rm -f -- "$POLICY"
fi

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q "$sharedir/applications" || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1 && [[ -f "$sharedir/icons/hicolor/index.theme" ]]; then
    gtk-update-icon-cache -q -t "$sharedir/icons/hicolor" || true
fi

rm -f -- "$here/uninstall.sh"
rmdir -- "$here" 2>/dev/null || true
printf 'OpenOMEN desktop app removed.\n'
