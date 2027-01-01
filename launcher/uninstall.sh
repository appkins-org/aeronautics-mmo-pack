#!/usr/bin/env bash
# Removes the launcher. The Prism instance with its worlds and settings stays, unless
# --delete-instance is given. Prism Launcher and its accounts are never touched.
set -euo pipefail

INSTANCE_DIR="$HOME/.var/app/org.prismlauncher.PrismLauncher/data/PrismLauncher/instances/aeronautics-mmo"

case "${1:-}" in
    "") ;;
    --delete-instance)
        if [[ -d "$INSTANCE_DIR" ]]; then
            echo "This deletes $INSTANCE_DIR"
            echo "with its settings, screenshots and these worlds:"
            ls -1 "$INSTANCE_DIR/minecraft/saves" 2>/dev/null | sed 's/^/  /' || true
            read -rp "Type 'delete' to continue: " answer
            [[ "$answer" == delete ]] || { echo "Nothing was removed."; exit 1; }
            rm -rf -- "$INSTANCE_DIR"
        fi ;;
    *) echo "Usage: uninstall.sh [--delete-instance]" >&2; exit 2 ;;
esac

rm -f -- "$HOME/.local/share/applications/aeronautics-mmo.desktop"
rm -rf -- "$HOME/.local/share/aeronautics-mmo"
echo "Removed. If the game is in Steam, remove it there: right-click it > Manage."
[[ ! -d "$INSTANCE_DIR" ]] || echo "Your worlds and settings are still in $INSTANCE_DIR"
