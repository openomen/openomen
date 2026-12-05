#!/usr/bin/env bash
# Removes the OpenOMEN GUI installed by install.sh from the release tarball.
# install.sh copies this script to PREFIX/share/openomen-gui/uninstall.sh:
#
#   sudo /usr/local/share/openomen-gui/uninstall.sh
#
# Your keyboard lighting profiles in ~/.config/openomen are left alone.
set -Eeuo pipefail

readonly POLICY="/usr/share/polkit-1/actions/io.github.openomen.gui.policy"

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

# This script lives in PREFIX/share/openomen-gui, so PREFIX is three levels up.
here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
[[ "$here" == */share/openomen-gui ]] ||
    die "Run the copy installed in PREFIX/share/openomen-gui/, not the one in the tarball."
prefix="$(dirname -- "$(dirname -- "$here")")"
sharedir="$prefix/share"

printf 'Removing OpenOMEN GUI from %s\n' "$prefix"
rm -f -- "$prefix/bin/openomen-gui" \
         "$sharedir/applications/openomen-gui.desktop" \
         "$sharedir/icons/hicolor/scalable/apps/openomen-gui.svg" \
         "$sharedir/icons/hicolor/256x256/apps/openomen-gui.png"

# The policy is shared with the APT package; only remove the one pointing here.
if [[ -f "$POLICY" ]] && grep -qF ">$prefix/bin/openomen-gui<" "$POLICY"; then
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
printf 'OpenOMEN GUI removed.\n'
