#!/usr/bin/env bash
# Installs the pack for the current user: Prism Launcher, a Prism instance that packwiz
# keeps up to date, the Microsoft sign-in, and a Steam entry. No root needed. Run it
# again to repair or update; worlds and settings stay.
#
# build-desktop.sh packs this into the double-click installer that players download.
#
#   launcher/install.sh [options]
#     --memory GB      memory for the game (default 8, or 6 on PCs with under 12 GB)
#     --pack-url URL   use another pack.toml, such as a tag's
#     --no-login       do not open Prism to sign in
#     --no-steam       do not add the game to Steam
#     --with-picker    also install Modpack Picker, a controller menu for other packs
set -euo pipefail

HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
source "$HERE/common.sh"

PACK_URL="https://raw.githubusercontent.com/appkins-org/aeronautics-mmo-pack/main/pack.toml"
DEST="$HOME/.local/share/aeronautics-mmo"
DESKTOP="$HOME/.local/share/applications/aeronautics-mmo.desktop"
SERVER=mc.appkins.io # as in helper.py
# Modpack Picker, pinned to a commit that was read before it was added here
PICKER_COMMIT=0528b7857a8849ec2bbbdfc96fd81fed005fa479
memory=() login=1 steam=1 picker=0

die() { echo "$*" >&2; exit 1; }
step() { printf '\n==> %s\n' "$*"; }
usage() { sed -n '2,/^set /{/^set /d;s/^# \{0,1\}//;p}' "${BASH_SOURCE[0]}"; }

while (($#)); do
    case "$1" in
        --memory)
            [[ "${2:-}" =~ ^[0-9]+$ ]] && ((10#$2 >= 4 && 10#$2 <= 32)) || die "--memory takes 4 to 32 (GB)"
            memory=(--memory "$((10#$2))"); shift ;;
        --pack-url)
            [[ "${2:-}" =~ ^https?://[A-Za-z0-9._~:/%+@-]+$ ]] || die "--pack-url takes an http(s) address"
            PACK_URL="$2"; shift ;;
        --no-login) login=0 ;;
        --no-steam) steam=0 ;;
        --with-picker) picker=1 ;;
        -h | --help) usage; exit 0 ;;
        *) usage >&2; die "Unknown option: $1" ;;
    esac
    shift
done

((EUID != 0)) || die "Run this as your normal user, not as root."
for c in flatpak python3; do
    command -v "$c" >/dev/null || die "Missing: $c. Install it with your system's package manager."
done

# Uses a system-wide copy if there is one; otherwise installs for this user
flatpak_app() {
    flatpak info "$1" >/dev/null 2>&1 && { echo "$1 is already installed."; return; }
    flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
    flatpak install --user -y --noninteractive flathub "$1"
}

step "Prism Launcher"
flatpak_app "$APP"
prism_running && die "Close Prism Launcher, then run this again."

step "Game instance"
helper prism
helper instance "$PACK_URL" "${memory[@]}"

todo=()
step "Java and mods (about 900 MB the first time)"
java="$(helper java)"
# The same command that Prism runs before every start. In Prism's sandbox, so that it
# does not depend on this system's libraries.
if flatpak run --cwd="$INSTANCE_DIR/minecraft" --command="$java" "$APP" \
    -jar packwiz-installer-bootstrap.jar -g -s client "$PACK_URL"; then
    echo "Mods are up to date."
else
    todo+=("Some mods did not download (see above). The first start tries again.")
fi
helper defaults

step "Launcher"
mkdir -p "$DEST" "$(dirname "$DESKTOP")"
install -m755 "$HERE/play.sh" "$HERE/uninstall.sh" "$DEST/"
install -m644 "$HERE/common.sh" "$HERE/helper.py" "$HERE/LICENSE.modpack-picker" "$DEST/"
if [[ -f "$HERE/emi.css" ]]; then install -m644 "$HERE/emi.css" "$DEST/"; fi
cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=Aeronautics & Colonies MMO
Comment=Create: Aeronautics and MineColonies
Exec="$DEST/play.sh"
Icon=$APP
Categories=Game;
EOF
echo "Added to your app menu."

if ((picker)); then
    step "Modpack Picker"
    command -v curl >/dev/null || die "Missing: curl"
    found=0
    for c in chromium chromium-browser google-chrome google-chrome-stable brave-browser; do
        command -v "$c" >/dev/null && found=1
    done
    for a in org.chromium.Chromium com.google.Chrome com.brave.Browser; do
        flatpak info "$a" >/dev/null 2>&1 && found=1
    done
    ((found)) || flatpak_app org.chromium.Chromium
    tmp="$(mktemp -d)"
    trap 'rm -rf "$tmp"' EXIT
    curl -fsSL "https://codeload.github.com/taynotfound/modpack-picker/tar.gz/$PICKER_COMMIT" |
        tar -xz -C "$tmp" --strip-components=1
    bash "$tmp/install.sh"
fi

if ((login)); then
    step "Microsoft account"
    if name="$(helper account)"; then
        echo "Signed in as $name."
    elif [[ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
        todo+=("Sign in: no desktop is available here, so Prism will ask on the first start.")
    else
        echo "Prism is opening, which can take a minute. Sign in there with the Microsoft account"
        echo "that owns Minecraft: Java Edition. Setup goes on by itself after that."
        if sign_in; then
            echo "Signed in as $(helper account)."
        else
            todo+=("Sign in: Prism will ask again on the first start.")
        fi
    fi
fi

if ((steam)); then
    step "Steam"
    helper steam "$DESKTOP" "$DEST/play.sh" || todo+=("Add the game to Steam, as described above.")
fi

step "Done"
echo "Start the game from Steam or the app menu. The first start also downloads Minecraft."
echo "It then asks for a restart to finish setting up the trees: choose Quit Minecraft and"
echo "start the game again. $SERVER is already in the multiplayer list."
if ((${#todo[@]})); then
    echo "Still to do:"
    printf '  - %s\n' "${todo[@]}"
fi
