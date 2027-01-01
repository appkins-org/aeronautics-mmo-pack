#!/usr/bin/env bash
# Populate mods/ with packwiz manifests and pin the side of every one of them.
#
# Re-running resolves the latest compatible release of each mod, so treat it as
# "rebuild the pack"; the committed mods/*.pw.toml files are the lockfile.
#
# Override the binary with PACKWIZ=/path/to/packwiz.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

PACKWIZ="${PACKWIZ:-packwiz}"
command -v "$PACKWIZ" >/dev/null || {
  echo "packwiz not found; install: go install github.com/packwiz/packwiz@latest" >&2
  exit 1
}

# manifest name (mods/<name>.pw.toml) -> side. Anything in mods/ that is not
# declared here, such as a dependency packwiz pulled in, fails the run.
declare -A SIDE=()
failed=()

# run <manifest> <side> <packwiz args...>
run() {
  local name="$1" side="$2"
  shift 2
  SIDE["$name"]="$side"
  echo "--> $name ($side)"
  if ! "$PACKWIZ" "$@" </dev/null || [[ ! -f "mods/$name.pw.toml" ]]; then
    failed+=("$name")
  fi
}

# Full URLs stop packwiz falling back to a fuzzy search when a slug is wrong.
mr() { run "$1" "$2" modrinth add -y "https://modrinth.com/mod/$1${3:+/version/$3}"; }
cf() { run "$1" "$2" curseforge add -y "https://www.curseforge.com/minecraft/mc-mods/$1${3:+/files/$3}"; }
url() { run "$1" "$2" url add --force --meta-name "$1" "$1" "$3"; }
# rp <slug>: a Modrinth resource pack, always client-side. Goes to resourcepacks/.
rp() {
  local f="resourcepacks/$1.pw.toml"
  echo "--> $1 (resource pack)"
  if "$PACKWIZ" modrinth add -y "https://modrinth.com/resourcepack/$1" </dev/null && [[ -f "$f" ]]; then
    sed -i.bak 's/^side = .*/side = "client"/' "$f" && rm -f "$f.bak"
  else
    failed+=("$1")
  fi
}
# Dependencies that packwiz installs by itself, declared to pin their side.
dep() { SIDE["$1"]="$2"; }

echo "==> BOTH"
# Create + Aeronautics
for m in create sable create-aeronautics create-steam-n-rails createaddition \
  create-big-cannons slice-and-dice create-enchantment-industry copycats \
  aeronauticswind-tunnel aeronautics-addition create-deep-seas linear-bearing \
  create-grappling-hooks; do
  mr "$m" both
done
# aeronautics-no-horizon is left out on purpose: its author blocks third-party
# downloads on CurseForge, which makes packwiz-installer abort the whole install.

# Worldgen + Dynamic Trees
cf reterraforged-from-the-ashes both
mr architectury-api both # undeclared dependency of gabous-libs
for m in glitchcore terrablender biomes-o-plenty terralith regions-unexplored \
  dynamictrees dynamictreesplus dynamic-trees-ru \
  moonlight; do
  mr "$m" both
done
# Both add trees and biomes, so each needs its Dynamic Trees addon. VanillaBackport's
# biomes only appear in chunks generated after it was added.
for m in quark dynamic-trees-quark vanillabackport dynamictrees-vanillabackport; do
  mr "$m" both
done
# No dynamic-trees-universal-compat: it generates blocks on server and client separately, and
# after a mod change the two differ, which refuses players with "unknown keys".
# Patched builds of the BoP and Terralith addons; do not add the originals too
cf dynamic-trees-biomes-o-plenty-dead-tree-fix both
cf dynamic-trees-terralith-dead-tree-fix both

# BetterNether and BetterEnd: New Dawn, the native NeoForge ports. They replace the
# Fabric originals, so the pack needs neither Sinytra Connector nor Forgified Fabric API.
for m in worldweaver-neoforge bclib-neoforge wunderlib-neoforge betternether-neoforge \
  betterend-neoforge dynamictrees-betternether dynamictrees-betterend; do
  mr "$m" both
done

# MineColonies. Held at 1.1.1448: from 1.1.1451 on, InventoryUtils.getItemCountInItemHandler
# has another name, and ColoniesCreate 1.2.4 crashes the game at startup without it.
# Tweaks and Compatibility need 1.1.1446 or later.
cf minecolonies both 10458000
for m in structurize domum-ornamentum multi-piston blockui towntalk \
  mapcolonies-minecolonies-addon-for-xaeros-minimap; do
  cf "$m" both
done
# No pathfinding-edition-for-minecolonies: 1.0.6-BETA-1.1 starts with the MineColonies held
# above but crashes 1.1.1457, and it rewrites the worker AI that Safe Paths also changes.
mr safepaths both
# Numbers building modules the same on server and client, and stops Safe Paths popping
# rails and torches. Both sides need it.
cf colony-patches-compatibility-fixes-for-minecolonies both

# Cross-mod compatibility. Colony requests reach AE2 and Create one way only:
# warehouse -> ME Terminal for Colonist (minecolonies-compatibility) -> AE2 ->
# create-stock-bridge -> Create. Do not add ae2colonies, cclogistics or
# create-minecolonies: each answers the same requests again, so items arrive twice.
for m in minecolonies-tweaks minecolonies-compatibility jadecolonies; do
  cf "$m" both
done
# Lets builders place Create blocks. From GitHub, because its author blocks third-party
# downloads on CurseForge. It replaces create-colony, an older copy of the same handlers.
url createcolonies both "https://github.com/MotionlessTrain/CreateColonies/releases/download/v2.0.7/CreateColonies-1.21.1-2.0.7.jar"
# ColoniesCreate: Create farms and factories as colony buildings. Needs NeoForge 21.1.267,
# Quark and Create Deco. Create Deco is held at 2.1.3: 2.2.0 needs NeoForge 21.1.268.
mr create-deco both qrcMVoBD
cf create-colonies both
# Create 6.0.10 saws and drills delete Dynamic Trees without drops; this restores them
cf create-dynamic-trees-fix server
# Applied Energistics 2. From CurseForge, under the name its add-ons pull it in as:
# adding Modrinth's "ae2" too would install the mod twice.
for m in applied-energistics-2 create-stock-bridge create-ae-generator; do
  cf "$m" both
done
# Without this, unloading a ship that carries a powered ME network kills the server.
cf ae2-x-aeronautics-fix server
cf entity-culling-x-aeronautics-fix client
# The CurseForge mods above replace the manifests of their dependencies with
# CurseForge's copies, so add the Modrinth ones again. Jade is on both sides because
# JadeColonies and Jade Addons send data from the server.
for m in create dynamictrees sable create-aeronautics guideme jade jade-addons-forge every-compat polymorph almostunified; do
  mr "$m" both
done

# Recipe viewer. EMI replaces JEI's overlay but still shows the pages of JEI plugins, so
# JEI stays, on the client only. EMI is on the server too because filling a recipe's
# items in from EMI needs it there. Advanced Loot Info adds loot and villager trades; the
# server sends it the loot tables. Do not add emi-loot or emi-trades-reborn as well.
for m in emi advanced-loot-info; do
  mr "$m" both
done

# Claims. MineColonies only protects land, and a ship's blocks are stored far from any
# colony, so ships need AeroClaims, which takes its claims from Open Parties and Claims.
mr open-parties-and-claims both
mr aeroclaims both

# Voice + AI NPCs
mr simple-voice-chat both
# Undeclared dependencies of talking-colonists
mr yacl both
mr gemini_live_lib both
mr talking-colonists-minecolonies-addon both
cf smart-villagers-ai both

# Structures and bosses: the "Integrated ..." series by craisinlord and Aarods21, built from
# blocks this pack has. All from Modrinth. What they need comes first, because several do not
# declare it there. Other "Integrated ..." mods, and libraries only they need, are listed
# under "Left out on purpose" in the README.
for m in supplementaries amendments farmers-delight \
  curios lionfish-api l_enders-cataclysm \
  cloth-config geckolib cerbons-api bosses-of-mass-destruction-forge mowzies-mobs; do
  mr "$m" both
done
for m in integrated-api integrated-patches integrated-bosses-of-mass-destruction \
  integrated-catalcysm integrated-dungeons-arise integrated-seven-seas idas \
  integrated-stronghold integrated-villages integrated-mowzies-mobs; do
  mr "$m" both
done

# Farmer's Delight with the rest of the pack: recipes for colony workers, for Cataclysm's
# drops and for VanillaBackport's items. Slice & Dice, above, is the Create side.
cf farmers-delight-minecolonies-compatibility-patch both
for m in l_enders-cataclysm-delight vb-x-fd-compat; do mr "$m" both; done

# MCA Reborn's people instead of villagers, and the same look for colonists. Its intro
# screens, which can teleport a new player away, are off in config/mca.json. MCA comes
# second because the integration replaces its manifest with CurseForge's copy.
cf mca-x-minecolonies-integration both
mr minecraft-comes-alive-reborn both
# Planned, not added yet: colonies-rivals-for-minecolonies. Its author blocks third-party
# downloads on CurseForge, which aborts packwiz-installer. See "Planned" in the README.

# Shared performance
for m in lithium modernfix ferrite-core; do mr "$m" both; done
cf nitro-performance both
# Stepped levers that look and drag like the throttle lever of Aeronautics
mr lever-drugster both
# Lets idle Create belts, funnels, chutes and depots tick less often, and caches recipes
mr createlazytick both

echo "==> SERVER"
# No scalablelux: Sable declares it incompatible and the server refuses to start.
for m in servercore alternate-current; do
  mr "$m" server
done

# Built for NeoForge 21.1.265, but accepts later 21.1.x; the pack runs 21.1.267. 12.0.3 (NeoForge 21.1.211) is the last stable
# build, but Aeronautics needs NeoForge 21.1.247+ and Sodium and MapColonies 21.1.262+.
SPONGENEO=1.21.1-21.1.265-12.0.4-RC3087
url spongeneo server "https://repo.spongepowered.org/repository/maven-public/org/spongepowered/spongeneo/$SPONGENEO/spongeneo-$SPONGENEO-universal.jar"
# Wraps command argument types that Velocity cannot parse. Without it, operators are
# disconnected as they join, because VanillaBackport adds such types to /team and /waypoint.
# Only that part is on; forwarding stays with SpongeNeo (config/proxy-compatible-forge.toml).
url proxy-compatible-forge server "https://cdn.modrinth.com/data/vDyrHl8l/versions/qiZ49HIW/proxy-compatible-forge-1.3.1.jar"
# Modrinth has no 1.21.1 Sponge build of either plugin; use the authors' servers.
url luckperms server "https://download.luckperms.net/1693/sponge/loader/LuckPerms-Sponge-5.5.106.jar"
url spark server "https://ci.lucko.me/job/spark/556/artifact/spark-sponge/build/libs/spark-1.10.204-sponge.jar"
# Chunky's Sponge build: under SpongeNeo, every command of the NeoForge build only prints
# the help page. Later Sponge builds need Java 25; the shards run Java 21.
url chunky server "https://cdn.modrinth.com/data/fALzjamp/versions/qTMApsws/Chunky-Sponge-1.4.40.jar"

echo "==> CLIENT"
for m in sodium iris iris-flw-compat distanthorizons entityculling chloride \
  immediatelyfast badoptimizations ixeris particle-core dynamic-fps \
  controlify searchables controlling \
  konkrete melody fancymenu drippy-loading-screen \
  bridging-mod paperdoll raised \
  jei jade-sable-compat \
  xaeros-world-map xaeros-minimap; do
  mr "$m" client
done
# The client optimizations of the Drill modpack (github.com/skywardmc/drill) that this
# pack lacked; fzzy-config is a library of particle-core. Not taken from Drill:
# sodium-extra, reeses-sodium-options and cubes-without-borders, because Chloride covers
# them and refuses to start beside them; sodiumleafculling, because Chloride culls
# leaves too; ebe, fastquit, language-reload and krypton, which are Fabric-only.
for m in immediatelyfast ixeris dynamic-fps fast-ip-ping quick-pack fzzy-config \
  particle-core; do
  mr "$m" client
done

# The pack's look: Create's wood, brass and paper on every screen. Resource Pack Overrides
# switches these on, in the order of config/resourcepackoverrides.json, for players who have
# no resource packs selected yet. Our own pack on top is built by scripts/ui-pack/build.py.
# Link to these packs, never copy from them: Create Style Interface and Minecolonies
# Refreshed are All Rights Reserved.
mr minecraft-cursor client # Cursors Extended, for the brass cursors
mr resource-pack-overrides client
mr dark-loading-screen-neoforge client # colours in config/dark_loading_screen.json
for p in create-style-interface create-brass-style-cursors minecolonies-refreshed \
  minecolonies-refreshed-plus; do
  rp "$p"
done

# Bedrock-style menus. Players switch it on themselves under Options > Resource Packs.
rp bedrock-ore-ui

# Pulled in automatically
for m in create-dragons-plus gabous-libs kotlin-for-forge ldlib linear-bearings-fix \
  lithostitched rpl zambielib; do
  dep "$m" both
done
dep mezzconfig client # JEI
dep advanced-core-info both # Advanced Loot Info
dep zeta both               # Quark
dep platform both           # VanillaBackport

# Keep `packwiz update --all` from moving the versions held above
for m in minecolonies create-deco; do "$PACKWIZ" pin "$m" || failed+=("$m"); done

echo "==> Pinning sides"
undeclared=()
for f in mods/*.pw.toml; do
  name="$(basename "$f" .pw.toml)"
  side="${SIDE[$name]:-}"
  if [[ -z "$side" ]]; then
    undeclared+=("$name")
  elif grep -q '^side = ' "$f"; then
    sed -i.bak "s/^side = .*/side = \"$side\"/" "$f" && rm -f "$f.bak"
  else
    # Must sit above the first [table], or TOML nests it inside that table.
    sed -i.bak "s/^filename = .*/&\\
side = \"$side\"/" "$f" && rm -f "$f.bak"
  fi
done

# A dedicated server only gets ReTerraForged terrain in worlds created with this
# preset datapack. Keep its version equal to the mod's.
"$PACKWIZ" url add --force --meta-folder world/datapacks \
  --meta-name reterraforged-preset reterraforged-preset \
  "https://github.com/Vladeezyy/reterraforged/releases/download/v0.0.48-1.21.1/reterraforged-preset-1.21.1.zip" || failed+=(reterraforged-preset)
sed -i.bak 's/^side = .*/side = "server"/' world/datapacks/reterraforged-preset.pw.toml
rm -f world/datapacks/reterraforged-preset.pw.toml.bak

"$PACKWIZ" refresh

if ((${#failed[@]})); then echo "FAILED to add: ${failed[*]}" >&2; fi
if ((${#undeclared[@]})); then
  echo "UNDECLARED side (add a dep line or remove the manifest): ${undeclared[*]}" >&2
fi
((${#failed[@]} + ${#undeclared[@]} == 0)) || exit 1
echo "Done. Commit pack.toml, index.toml, mods/, resourcepacks/ and config/."
