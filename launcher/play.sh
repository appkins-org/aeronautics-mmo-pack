#!/usr/bin/env bash
# Starts the pack and returns when the game ends. This is what Steam runs.
# Adapted from Modpack Picker (MIT, see LICENSE.modpack-picker).
set -uo pipefail
# Steam sets these for its own libraries; they can break the system's programs
unset LD_PRELOAD LD_LIBRARY_PATH

HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
source "$HERE/common.sh"

sign_in || { echo "Not signed in to Minecraft." >&2; exit 1; }

# Prism keeps these versions in memory while it runs. If the pack cannot be reached,
# start anyway and let packwiz report it.
prism_running || helper versions || true

exec flatpak run "$APP" --launch "$INSTANCE"
