#!/usr/bin/env bash
# What the double-click installer runs in its terminal window: install.sh, with a window
# that stays open until the player has read the result.
set -uo pipefail
cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" || exit 1

echo "Aeronautics & Colonies MMO: setup"
echo "This takes 5 to 20 minutes. Keep this window open."

log="$HOME/.cache/aeronautics-mmo-setup.log"
./install.sh "$@" 2>&1 | tee "$log"
status=${PIPESTATUS[0]}

echo
if ((status == 0)); then
    read -rp "Press Enter to close this window. "
else
    echo "Setup did not finish. The reason is above, and in $log"
    echo "It is safe to open the installer again."
    read -rp "Press Enter to close this window. "
fi
exit "$status"
