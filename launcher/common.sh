# shellcheck shell=bash
# Shared by install.sh and play.sh. Sourced, not run.
# Adapted from Modpack Picker (MIT, see LICENSE.modpack-picker).

APP=org.prismlauncher.PrismLauncher
# shellcheck disable=SC2034 # used by play.sh
INSTANCE=aeronautics-mmo
# shellcheck disable=SC2034 # used by install.sh
INSTANCE_DIR="$HOME/.var/app/$APP/data/PrismLauncher/instances/$INSTANCE"

helper() { python3 -I "$HERE/helper.py" "$@"; }

prism_running() { flatpak ps --columns=application 2>/dev/null | grep -qx "$APP"; }

# Without an account, Prism opens its own Microsoft sign-in page. Wait until the player
# has signed in or closed Prism. Fails if there is still no account.
sign_in() {
    helper account >/dev/null && return 0
    flatpak run "$APP" >/dev/null 2>&1 &
    local prism=$!
    while ! helper account >/dev/null; do
        kill -0 "$prism" 2>/dev/null || prism_running || break
        sleep 2
    done
    helper account >/dev/null
}
