# aeronautics-mmo-pack

Aeronautics MMO modpack: Create: Aeronautics and MineColonies on Minecraft 1.21.1
(NeoForge 21.1.267 + SpongeNeo), managed with [packwiz](https://packwiz.infra.link),
plus a Helm chart that runs it as a multi-shard cluster behind Velocity.

| Path | Contents |
|---|---|
| `pack.toml`, `index.toml` | Pack definition and hashed file index |
| `mods/` | One manifest per mod, with pinned version, hash and `side` |
| `config/` | Configs synced to servers and clients |
| `world/datapacks/` | Server datapacks: ReTerraForged preset, colony-protection exceptions, colony blocks that contraptions cannot move, wider AE2 meteorite spacing, AE2 Spatial IO and Spatial Anchor recipes removed |
| `extras/steam-deck/emi.css` | EMI layout for the Steam Deck; the launcher's installer sets it up on a new instance |
| `scripts/bootstrap.sh` | Regenerates `mods/` and enforces every mod's side |
| `scripts/ui-pack/build.py` | Builds `resourcepacks/aeronautics-mmo-ui.zip`, the pack's own look |
| `scripts/pregen.sh` | Pre-generates a shard's terrain with Chunky, a few pods at a time |
| `launcher/` | One-file installer for players on Linux, Steam Deck and Steam Machine |
| `charts/mc-mmo/` | Helm chart: Velocity proxy and SpongeNeo shards, with the generator of the hub city |
| `plugins/hub-gates/` | Sponge plugin that sends players who leave the hub to an overworld shard |

## Playing on Linux or Steam Deck

1. On a Steam Deck or Steam Machine, switch to Desktop Mode.
2. Download [aeronautics-mmo-installer.desktop](https://github.com/appkins-org/aeronautics-mmo-pack/releases/latest/download/aeronautics-mmo-installer.desktop),
   put it on the desktop and double-click it. If the
   system asks, allow it to run. If the browser added `.download` to the name, remove that.
3. Sign in with the Microsoft account that owns Minecraft when Prism Launcher asks.
4. Start the game from Steam.

The installer needs no root. It installs Prism Launcher from Flathub for your user, Java
and the mods, lists `mc.appkins.io` under Multiplayer, and adds the game to Steam. Every
start brings the mods up to date first. Run it again to repair the setup.

`launcher/build-desktop.sh` builds the file into `launcher/dist/`. It contains the scripts
in `launcher/`, so build it again after changing them. From a clone, `launcher/install.sh`
does the same in a terminal; `--help` lists its options.

- Steam installed from Flathub cannot start Prism from its sandbox. Use the app menu entry.
- `--with-picker` adds [Modpack Picker](https://github.com/taynotfound/modpack-picker) for
  other packs. Do not change this pack's mods in it: packwiz manages them.
- `~/.local/share/aeronautics-mmo/uninstall.sh` removes it and keeps your worlds.

## Working on the pack

```bash
go install github.com/packwiz/packwiz@latest

packwiz refresh          # after editing anything under config/ or world/
packwiz update <mod>     # bump one mod
scripts/bootstrap.sh     # rebuild: moves every unpinned mod to its latest release
```

To add or remove a mod, edit `scripts/bootstrap.sh`. It fails if `mods/` contains
anything without a declared side, including dependencies packwiz pulled in.

When changing the NeoForge version, update `pack.toml` and `global.neoforgeVersion` in
the chart together. `SPONGENEO` in `scripts/bootstrap.sh` must be a build for that
version or an older 21.1.x: builds name their minimum NeoForge version.

### Held versions

| Mod | Version | Until |
|---|---|---|
| MineColonies | 1.1.1448 | ColoniesCreate supports later builds; 1.2.4 crashes at startup from 1.1.1451 on |
| Create Deco | 2.1.3 | The pack moves to NeoForge 21.1.268 or later, which 2.2.0 needs |

### The look

Every screen uses the wood, brass and paper of Create's stock keeper. Packs, bottom to top:

| Resource pack | Covers |
|---|---|
| Minecolonies Refreshed, Minecolonies Plus | Colony huts, blocks and items |
| Create Style Interface | Vanilla, Create, JEI, Curios and Farmer's Delight screens |
| Create Brass Cursors | Mouse cursors, through Cursors Extended |
| `aeronautics-mmo-ui.zip` (ours) | MineColonies, Structurize, AE2, EMI, part of Supplementaries, and Create screens the others leave grey |

- **Switching it on:** automatic on a new install (`config/resourcepackoverrides.json`).
  Existing players open Options > Resource Packs and hold T to restore the defaults.
- **Loading screen:** Dark Loading Screen, coloured by `config/dark_loading_screen.json`.
- **Changing it:** edit `scripts/ui-pack/build.py`, run it (needs Pillow and numpy), then
  `packwiz refresh`. Run it again after updating a mod it covers; it stops if textures moved.
- **Updating a linked pack:** its file name is also in `config/resourcepackoverrides.json`.
- **Licences:** this repository is public. Create Style Interface and Minecolonies Refreshed
  are All Rights Reserved, and Supplementaries forbids publishing its assets. Link to them;
  never copy their textures into ours. The AE2 textures are for non-commercial use only.
- **Not used:** Default Dark Create and Create Darkmode, whose grey clashes with the brown.

### Left out on purpose

| Mod | Reason |
|---|---|
| ScalableLux | Sable declares it incompatible; the server will not start |
| Pathfinding Edition for MineColonies | Beta that rewrites the worker AI Safe Paths also changes; it starts with MineColonies 1.1.1448 but crashes 1.1.1457 |
| MineColonies Create Deco Pathing Compat | Every build is tied to one other MineColonies version. Use normal stairs in colonies: colonists cannot climb Create Deco catwalk stairs |
| Delightful Creators | Slice & Dice already automates Farmer's Delight with Create |
| AE2Colonies, Create: Colony Logistics, Create: MineColonies Link | Each answers the same colony requests as MineColonies Compatibility, so items could be delivered twice |
| EMI Loot, EMI Trades Reborn | Advanced Loot Info covers both loot tables and villager trades |
| Create: Colony | CreateColonies has the same block handlers and more; the two overlap |
| Dynamic Trees: Universal Compat | Generates blocks on server and client separately. After a mod change the lists differ and players are refused with "unknown keys". Each tree mod here has its own addon |
| Dynamic Trees Create Compat | Minecraft 1.20.1 only; Create × Dynamic Trees Fix does its job |
| EverCrops and its Dynamic Trees addon | Grows crops and trees in unloaded chunks, which rewards unused land |
| Aeronautics: No Horizon | Blocks third-party downloads, which aborts packwiz-installer |
| Integrated Dynamics, Tunnels, Terminals, Crafting, Scripting, REST, NBT, Mekanism | AE2 and Create already do storage, logistics and automation |
| Integrated Aether, Cobblemon, Simply Swords | Each needs a large content mod this pack does not use |
| Integrated Inventory Pets, Integrated Superheroes | Same, and Modrinth lacks the versions they need |
| Integrated Mining | Does nothing without mods this pack lacks, and breaks vanilla tags, so pickaxes stop working |
| Integrated Mending, Integrated Circuit | Unrelated to the series; Circuit is Fabric only |
| Libraries: Cyclops Core, Common Capabilities, Blueprint, owo-lib, RCT API, Simply Tooltips, Anthology | Only the mods above need them |
| Sinytra Connector, Fabric API, Proxy Compatible Forge | Not needed: every mod is native NeoForge, and SpongeNeo handles Velocity forwarding |

### Planned

**[Colonies Rivals](https://www.curseforge.com/minecraft/mc-mods/colonies-rivals-for-minecolonies)**:
AI towns that grow, trade with and raid player colonies. Version 0.9.0 (beta) ran with this
pack in a test. Before adding it:

- **Get a download that works.** Its author blocks third-party downloads on CurseForge, which
  aborts packwiz-installer. Ask the author to allow them. The licence is GPL-3.0-or-later, so
  hosting the jar ourselves, with its source, is the fallback.
- **Move to NeoForge 21.1.268 or later.** 21.1.269 worked in the test.
- **Ship `config/rivalcolonies-server.toml`** with `keepLoaded = false`, `perPlayerColony = 1`
  and `maxPerDimension = 3`. The defaults froze the test server for over a minute.
- **Fix or accept the freeze when a town is founded.** Even with those settings, the server
  stopped for about 6 and then 17 seconds on real terrain.
- **Test raids** and towns that appear by themselves near a player colony. Neither was tested.

### People

MCA Reborn replaces every villager, and its MineColonies integration gives colonists the same
look. `config/mca.json` turns off MCA's intro screens, which can teleport a new player away;
keep them off, because each shard would show them again. Settings it does not list keep
MCA's defaults.

### Linking colonies, AE2 and Create

Colony requests take one route:
warehouse → ME Terminal for Colonist → AE2 → AE Stock Bridge → Create stock network.

- Link one ME Terminal for Colonist to the warehouse. It serves items from ME storage
  and starts AE2 crafting jobs, so the ME network needs a crafting CPU.
- The AE Stock Bridge shows Create's stock to AE2 as craftable items.
- Do not also link a Stock Keeper for Colonist to that warehouse: it orders from the
  same Create stock a second way.

### Create machinery in colonies

ColoniesCreate adds Create farms, factories and power plants that builders construct.
CreateColonies lets builders place Create blocks in any blueprint.

- Scan contraptions unassembled. Disassemble them before a builder repairs or upgrades
  the building, or the builder may place the missing blocks again.
- The tree farm needs a supply of vanilla saplings: Dynamic Trees drop seeds. A dirt
  bucket turns a seed into a sapling.
- ColoniesCreate's warehouse market can also fill colony requests, paying in emeralds.
  Turn it off with `marketEnabled = false` in its config.

## The hub

Players arrive in a walled city on a floating island, about 900 blocks across, and come
back to its central plaza on every login. They are in adventure mode and cannot change it.

- **Leaving:** each numbered gate leads to one overworld shard, gate 1 to `overworld-0`.
  Passing the city limits at the end of a pier, or falling off the island, moves the player
  to the shard of the nearest gate. If that shard is down, they stay at the gate.
- **Coming back:** `/server hub-0`. Inventories are separate on every shard.
- **Editing the city:** switch to creative mode on the hub; the limits do not apply there.
  Each hub replica has its own copy of the world.
- **The buildings:** houses, stalls and airships come from Integrated Villages, one village to
  a district. That mod is All Rights Reserved, so none of it is in this repository: the
  generator downloads the jar from Modrinth and reads it. After updating the mod, update the
  link and hash in `charts/mc-mmo/files/hub_templates.py` too.
- **The people:** about 280 villagers, which MCA Reborn turns into people when they first
  load. They cannot be hurt. Stallholders and gate guards stay at their posts.
- **Building it:** `charts/mc-mmo/files/hub-city.py` makes the city on the first start, in
  a minute or two. A world from before the city is moved to `/data/world.before-city-<date>`.
- **Scaling:** the number of gates is fixed when the city is built. After adding overworld
  shards, delete `/data/world/hub-city.json` on the hub and restart it to get a new city.
  Edits stay behind in the world that is moved aside.
- **The plugin:** after changing it, run `gradle deploy` in `plugins/hub-gates` with JDK 21
  or later and commit the jar. The chart delivers it to hub pods only, not the pack.

`shards.hub.city.enabled=false` turns all of this off.

## Deploying

```bash
helm upgrade --install mc-mmo charts/mc-mmo \
  --namespace mc-mmo --create-namespace -f my-values.yaml
```

Set at least `velocity.voiceHost`, and check `shards`: the defaults are 18 shards
requesting 4 CPUs and 16 GiB each. The chart sets `EULA=TRUE`, which accepts the
[Minecraft EULA](https://aka.ms/MinecraftEULA).

- **Pack updates** apply when a shard pod restarts. `global.packwizUrl` follows `main`
  by default; point it at a tag to control rollouts.
- **GitOps:** create the forwarding secret yourself and set
  `global.forwardingSecret.existingSecret`. The generated one changes on every render
  when Helm cannot read the cluster.
- **View distance:** ServerCore adjusts it at runtime between the `min` and `max` in
  `config/servercore/config.yml`, which all shards share. An `end` shard starts at 12,
  but once overloaded it only recovers to the shared maximum of 10.
- **Portals:** every shard still has its own Nether and End. Sending players to the
  `nether` and `end` shards needs a Sponge plugin that intercepts the dimension change;
  this repo does not include one.
- **Network policy:** only Velocity can reach the shards. Allow RCON clients with
  `networkPolicy.rconAllowedPodSelector`. It has no effect on CNIs that do not enforce
  NetworkPolicy.
- **Pre-generation:** `scripts/pregen.sh` runs Chunky on every overworld pod, 4 at a time,
  out to 5000 blocks. Expect many hours per shard. It is safe to stop and run again. With
  `BORDER=1` it also sets the world border to the generated area; ships still work, because
  Sable exempts the place where it stores them. It uses `kubectl exec`, so RCON stays closed.
- **Voice chat** needs TCP 25565 and UDP 24454 on the same address. If your load
  balancer gives each Service its own IP, set its IP-sharing annotation in
  `velocity.service.annotations`.
- **Talking Colonists** stays disabled until a Gemini API key is set in
  `config/mc_talking-common.toml` on the server. Do not commit the key: everything in
  `config/` is public to anyone who can download the pack.
- **ReTerraForged** only shapes worlds created with its preset in place. Existing
  worlds are not converted.
