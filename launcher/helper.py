#!/usr/bin/env python3
"""File handling for the launcher scripts. Standard library only, Python 3.8+.

Instance handling is adapted from Modpack Picker (MIT, see LICENSE.modpack-picker).
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

PRISM_DATA = Path.home() / ".var/app/org.prismlauncher.PrismLauncher/data/PrismLauncher"
INSTANCE = PRISM_DATA / "instances/aeronautics-mmo"
NAME = "Aeronautics & Colonies MMO"
BOOTSTRAP = "packwiz-installer-bootstrap.jar"
BOOTSTRAP_URL = ("https://github.com/packwiz/packwiz-installer-bootstrap/releases/"
                 "download/v0.0.3/" + BOOTSTRAP)
BOOTSTRAP_SHA256 = "a8fbb24dc604278e97f4688e82d3d91a318b98efc08d5dbfcbcbcab6443d116c"
# Steam only accepts steam://addnonsteamgame while this file exists
STEAM_MARKER = Path("/tmp/addnonsteamgamefile")


def fetch(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "aeronautics-mmo-launcher"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def write_atomic(path, data):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data if isinstance(data, bytes) else data.encode())
    tmp.replace(path)


# ------------------------------------------------------------ Prism instance
def pack_versions(url):
    """{component uid: version} from the [versions] table of pack.toml."""
    text = fetch(url).decode()
    table = re.search(r"^\[versions\]\s*$(.*?)(?=^\[|\Z)", text, re.M | re.S)
    found = dict(re.findall(r'^\s*(\w+)\s*=\s*"([^"]+)"', table.group(1) if table else "", re.M))
    if not {"minecraft", "neoforge"} <= found.keys():
        raise ValueError(f"{url} names no Minecraft and NeoForge version")
    return {"net.minecraft": found["minecraft"], "net.neoforged": found["neoforge"]}


def update_cfg(path, updates):
    """Set keys in the [General] section of instance.cfg, keeping everything else."""
    lines = path.read_text().splitlines() if path.exists() else ["[General]"]
    if "[General]" not in lines:
        lines.insert(0, "[General]")
    start = lines.index("[General]") + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("[")), len(lines))
    todo = dict(updates)
    for i in range(start, end):
        key = lines[i].split("=", 1)[0]
        if key in todo:
            lines[i] = f"{key}={todo.pop(key)}"
    lines[start:start] = [f"{k}={v}" for k, v in todo.items()]
    write_atomic(path, "\n".join(lines) + "\n")


def default_memory_gb():
    with open("/proc/meminfo") as f:
        total_gb = int(f.readline().split()[1]) / 1024 ** 2
    return 8 if total_gb >= 12 else 6


def cmd_instance(args):
    cfg = INSTANCE / "instance.cfg"
    new = not cfg.exists()
    if INSTANCE.exists() and (new or BOOTSTRAP not in cfg.read_text()):
        sys.exit(f"{INSTANCE} exists but was not made by this installer; rename it first.")

    versions = pack_versions(args.pack_url)
    jar = fetch(BOOTSTRAP_URL, 60)
    if hashlib.sha256(jar).hexdigest() != BOOTSTRAP_SHA256:
        sys.exit(f"{BOOTSTRAP} does not match its checksum; not installing it.")

    # Build a new instance beside its final place, so a failure leaves nothing half made
    root = INSTANCE.with_name(".installing-aeronautics-mmo") if new else INSTANCE
    if new:
        shutil.rmtree(root, ignore_errors=True)
    (root / "minecraft").mkdir(parents=True, exist_ok=True)
    write_atomic(root / "minecraft" / BOOTSTRAP, jar)

    # Prism runs this in the minecraft folder, after it has downloaded Java
    command = f'\\"$INST_JAVA\\" -jar {BOOTSTRAP} -s client {args.pack_url}'
    settings = {
        "OverrideCommands": "true",
        "PreLaunchCommand": f'"{command}"',
        # Leave Prism when the game ends, so that Steam sees it as stopped
        "OverrideMiscellaneous": "true",
        "CloseAfterLaunch": "true",
        "QuitAfterGameStop": "true",
    }
    if new:
        settings.update(ConfigVersion="1.2", InstanceType="OneSix", name=NAME, iconKey="default")
    if new or args.memory:
        settings.update(OverrideMemory="true", MinMemAlloc="512",
                        MaxMemAlloc=str((args.memory or default_memory_gb()) * 1024))
    update_cfg(root / "instance.cfg", settings)
    if new:
        write_atomic(root / "mmc-pack.json", json.dumps({
            "components": [{"uid": uid, "version": v, "important": uid == "net.minecraft"}
                           for uid, v in versions.items()],
            "formatVersion": 1}, indent=4))
        root.rename(INSTANCE)
    else:
        set_versions(versions)
    print(f"{'Created' if new else 'Updated'} the Prism instance \"{NAME}\" "
          f"(NeoForge {versions['net.neoforged']}).")


def set_versions(versions):
    path = INSTANCE / "mmc-pack.json"
    pack = json.loads(path.read_text())
    changed = False
    for component in pack["components"]:
        version = versions.get(component.get("uid"))
        if version and component.get("version") != version:
            component["version"] = version
            # Prism fills these in again for the new version
            component.pop("cachedVersion", None)
            component.pop("cachedRequires", None)
            changed = True
    if changed:
        write_atomic(path, json.dumps(pack, indent=4))
    return changed


def cmd_versions(args):
    """packwiz also updates these, but only after Prism has loaded the old ones."""
    text = (INSTANCE / "instance.cfg").read_text()
    url = re.search(r"-s client (https?://[^\s\"]+)", text)
    if url and set_versions(pack_versions(url.group(1))):
        print("Updated the Minecraft and NeoForge versions.")


# ------------------------------------------------------------ Microsoft account
def cmd_account(_args):
    """Print the profile name of a Microsoft account, or fail. Tokens are never used."""
    try:
        accounts = json.loads((PRISM_DATA / "accounts.json").read_text())["accounts"]
    except (OSError, ValueError, KeyError):
        sys.exit(1)
    names = [(not a.get("active"), a["profile"]["name"]) for a in accounts
             if a.get("type") == "MSA" and (a.get("profile") or {}).get("name")]
    if not names:
        sys.exit(1)
    print(min(names)[1])


# ------------------------------------------------------------ Steam
def steam_root():
    for p in (Path.home() / ".steam/steam", Path.home() / ".local/share/Steam"):
        if (p / "userdata").is_dir():
            return p
    return None


def in_steam(root, targets):
    needles = [str(t).encode() for t in targets]
    for f in root.glob("userdata/*/config/shortcuts.vdf"):
        data = f.read_bytes()
        if any(n in data for n in needles):
            return True
    return False


def steam_running():
    try:
        pid = int((Path.home() / ".steam/steam.pid").read_text())
        return Path(f"/proc/{pid}/comm").read_text().strip().startswith("steam")
    except (OSError, ValueError):
        return False


def cmd_steam(args):
    root, steam = steam_root(), shutil.which("steam")
    by_hand = ("In Steam's desktop mode, choose Games > Add a Non-Steam Game, "
               f"then \"{NAME}\".")
    if not root or not steam:
        # Flatpak Steam keeps its shortcuts inside a sandbox that cannot start Prism
        sys.exit("No Steam installed outside Flatpak was found. " + by_hand)
    if in_steam(root, [args.desktop, args.program]):
        print("Already in Steam.")
        return
    if not steam_running():
        sys.exit("Steam is not running. Start it and run install.sh again.")
    STEAM_MARKER.touch()
    subprocess.Popen([steam, "steam://addnonsteamgame/" + urllib.parse.quote(args.desktop, safe="")],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    added = False
    for _ in range(20):
        time.sleep(0.5)
        added = in_steam(root, [args.desktop, args.program])
        if added:
            break
    try:
        STEAM_MARKER.unlink()
    except OSError:
        pass  # Steam removes it itself
    if added:
        print("Added to Steam.")
        return
    sys.exit("Asked Steam to add the game, but could not confirm it. "
             "If it is not in your library: " + by_hand)


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("instance")
    s.add_argument("pack_url")
    s.add_argument("--memory", type=int)
    s.set_defaults(run=cmd_instance)
    sub.add_parser("versions").set_defaults(run=cmd_versions)
    sub.add_parser("account").set_defaults(run=cmd_account)
    s = sub.add_parser("steam")
    s.add_argument("desktop")
    s.add_argument("program")
    s.set_defaults(run=cmd_steam)
    args = p.parse_args()
    try:
        args.run(args)
    except (OSError, ValueError) as e:
        sys.exit(f"{args.command}: {e}")


if __name__ == "__main__":
    main()
