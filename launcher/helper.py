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
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PRISM_DATA = Path.home() / ".var/app/org.prismlauncher.PrismLauncher/data/PrismLauncher"
INSTANCE = PRISM_DATA / "instances/aeronautics-mmo"
NAME = "Aeronautics & Colonies MMO"
SERVER = "mc.appkins.io"
JAVA_META = "https://meta.prismlauncher.org/v1/"
BOOTSTRAP = "packwiz-installer-bootstrap.jar"
BOOTSTRAP_URL = ("https://github.com/packwiz/packwiz-installer-bootstrap/releases/"
                 "download/v0.0.3/" + BOOTSTRAP)
BOOTSTRAP_SHA256 = "a8fbb24dc604278e97f4688e82d3d91a318b98efc08d5dbfcbcbcab6443d116c"
# The Steam Deck LCD and OLED, as their firmware names them
DECKS = {"Jupiter", "Galileo"}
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


def cmd_prism(_args):
    """Answer Prism's first-start questions, so that only the sign-in is left."""
    cfg = PRISM_DATA / "prismlauncher.cfg"
    if cfg.exists():
        print("Keeping your Prism settings.")
        return
    PRISM_DATA.mkdir(parents=True, exist_ok=True)
    update_cfg(cfg, {"Language": "en_US", "ApplicationTheme": "system", "IconTheme": "flat_white",
                     "AutomaticJavaSwitch": "true", "AutomaticJavaDownload": "true",
                     "UserAskedAboutAutomaticJavaDownload": "true"})
    print("Prepared Prism's settings.")


def checked(url, sha1):
    """Download with retries: one lost file out of hundreds should not end the setup."""
    for attempt in range(4):
        try:
            data = fetch(url, 60)
            if hashlib.sha1(data).hexdigest() == sha1:
                return data
            error = ValueError(f"{url} does not match its checksum")
        except OSError as e:
            error = e
        time.sleep(2 ** attempt)
    raise error


def cmd_java(_args):
    """Install the Java that Prism would download on the first start, in the same place.
    Prints the path of its java program."""
    pack = json.loads((INSTANCE / "mmc-pack.json").read_text())
    minecraft = next(c["version"] for c in pack["components"] if c["uid"] == "net.minecraft")
    meta = json.loads(fetch(f"{JAVA_META}net.minecraft/{minecraft}.json"))
    name = meta["compatibleJavaName"]
    home = PRISM_DATA / "java" / name
    java = home / "bin/java"
    if not java.exists():
        runtimes = json.loads(fetch(
            f"{JAVA_META}net.minecraft.java/java{meta['compatibleJavaMajors'][0]}.json"))["runtimes"]
        runtime = next(r for r in runtimes if r["runtimeOS"] == "linux-x64" and r["name"] == name
                       and r["downloadType"] == "manifest")
        files = json.loads(checked(runtime["url"], runtime["checksum"]["hash"]))["files"]
        tmp = home.with_name(".installing-" + name)
        shutil.rmtree(tmp, ignore_errors=True)

        def install(item):
            path, entry = tmp / item[0], item[1]
            if ".." in Path(item[0]).parts or Path(item[0]).is_absolute():
                raise ValueError(f"unexpected path in Java: {item[0]}")
            path.parent.mkdir(parents=True, exist_ok=True)
            if entry["type"] == "file":
                raw = entry["downloads"]["raw"]
                path.write_bytes(checked(raw["url"], raw["sha1"]))
                path.chmod(0o755 if entry.get("executable") else 0o644)
            elif entry["type"] == "link":
                path.symlink_to(entry["target"])
            else:
                path.mkdir(exist_ok=True)

        with ThreadPoolExecutor(8) as pool:
            list(pool.map(install, files.items()))
        shutil.rmtree(home, ignore_errors=True)
        tmp.rename(home)
    print(java)


def nbt_string(text):
    data = text.encode()
    return len(data).to_bytes(2, "big") + data


def cmd_defaults(_args):
    """Files that players may change later: only written when they are missing."""
    game = INSTANCE / "minecraft"
    servers = game / "servers.dat"
    if not servers.exists():
        # {servers: [{name: NAME, ip: SERVER}]} in Minecraft's NBT format
        entry = b"".join(b"\x08" + nbt_string(k) + nbt_string(v)
                         for k, v in (("name", NAME), ("ip", SERVER))) + b"\x00"
        write_atomic(servers, b"\x0a" + nbt_string("") + b"\x09" + nbt_string("servers") +
                     b"\x0a" + (1).to_bytes(4, "big") + entry + b"\x00")
        print(f"Added {SERVER} to the multiplayer list.")
    try:
        deck = Path("/sys/class/dmi/id/product_name").read_text().strip() in DECKS
    except OSError:
        deck = False
    layout, emi = Path(__file__).with_name("emi.css"), game / "config/emi.css"
    if deck and layout.exists() and not emi.exists():
        emi.parent.mkdir(exist_ok=True)
        write_atomic(emi, layout.read_bytes())
        print("Set up the recipe viewer for the Steam Deck's screen.")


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
        print("Starting Steam...")
        subprocess.Popen([steam, "-silent"], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        for _ in range(60):
            time.sleep(1)
            if steam_running():
                time.sleep(10)  # its window and link handler come up after the process
                break
        else:
            sys.exit("Steam did not start. " + by_hand)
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
    sub.add_parser("prism").set_defaults(run=cmd_prism)
    sub.add_parser("java").set_defaults(run=cmd_java)
    sub.add_parser("defaults").set_defaults(run=cmd_defaults)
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
