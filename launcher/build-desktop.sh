#!/usr/bin/env bash
# Packs the launcher into one .desktop file that sets everything up when double-clicked.
# The same sources always give the same file.
#
#   launcher/build-desktop.sh [output file]
set -euo pipefail

HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
OUT="${1:-$HERE/dist/aeronautics-mmo-installer.desktop}"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
install -m755 "$HERE"/{setup,install,play,uninstall}.sh "$tmp/"
install -m644 "$HERE"/{common.sh,helper.py,LICENSE.modpack-picker} "$HERE/../extras/steam-deck/emi.css" "$tmp/"
payload="$(tar -C "$tmp" --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0 -c . |
    gzip -9n | base64 -w0)"
# Linux refuses a single argument of 128 KiB or more
((${#payload} < 120000)) || { echo "The launcher is too big for a .desktop file." >&2; exit 1; }

# No $, `, \ or % in Exec: desktops disagree on how to escape them
# shellcheck disable=SC2088 # expanded by the bash in Exec
dir="~/.cache/aeronautics-mmo-setup"
run="rm -rf $dir && mkdir -p $dir && cd $dir && echo $payload | base64 -d | tar -xz && exec ./setup.sh"
mkdir -p "$(dirname "$OUT")"
cat > "$OUT" <<EOF
[Desktop Entry]
Type=Application
Name=Install Aeronautics & Colonies MMO
Comment=Sets up the modpack, Prism Launcher and the Steam entry
Exec=bash -c "$run"
Icon=applications-games
Terminal=true
Categories=Game;
EOF
chmod +x "$OUT"
echo "$OUT ($(stat -c %s "$OUT") bytes)"
