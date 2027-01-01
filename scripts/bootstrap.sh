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
cf() { run "$1" "$2" curseforge add -y "https://www.curseforge.com/minecraft/mc-mods/$1"; }
url() { run "$1" "$2" url add --force --meta-name "$1" "$1" "$3"; }
# Dependencies that packwiz installs by itself, declared to pin their side.
dep() { SIDE["$1"]="$2"; }

echo "==> BOTH"
# Create + Aeronautics
for m in create sable create-aeronautics create-steam-n-rails createaddition \
  create-big-cannons slice-and-dice create-enchantment-industry copycats \
  aeronauticswind-tunnel aeronautics-addition create-deep-seas linear-bearing; do
  mr "$m" both
done
# aeronautics-no-horizon is left out on purpose: its author blocks third-party
# downloads on CurseForge, which makes packwiz-installer abort the whole install.

# Worldgen + Dynamic Trees
cf reterraforged-from-the-ashes both
mr architectury-api both # undeclared dependency of gabous-libs
for m in glitchcore terrablender biomes-o-plenty terralith regions-unexplored \
  dynamictrees dynamictreesplus dynamic-trees-ru dynamic-trees-universal-compat \
  moonlight; do
  mr "$m" both
done
# Patched builds of the BoP and Terralith addons; do not add the originals too
cf dynamic-trees-biomes-o-plenty-dead-tree-fix both
cf dynamic-trees-terralith-dead-tree-fix both

# BetterNether and BetterEnd: New Dawn, the native NeoForge ports. They replace the
# Fabric originals, so the pack needs neither Sinytra Connector nor Forgified Fabric API.
for m in worldweaver-neoforge bclib-neoforge wunderlib-neoforge betternether-neoforge \
  betterend-neoforge dynamictrees-betternether dynamictrees-betterend; do
  mr "$m" both
done

# MineColonies
for m in minecolonies structurize domum-ornamentum multi-piston blockui towntalk \
  mapcolonies-minecolonies-addon-for-xaeros-minimap; do
  cf "$m" both
done
# No pathfinding-edition-for-minecolonies: 1.0.6-BETA-1.1 crashes current
# MineColonies (1.1.1457) at startup, in its RecruitmentInteraction mixin.
mr safepaths both

# Cross-mod compatibility
for m in minecolonies-tweaks minecolonies-compatibility create-minecolonies \
  cclogistics create-colony jadecolonies; do
  cf "$m" both
done
# Applied Energistics 2. From CurseForge, under the name its add-ons pull it in as:
# adding Modrinth's "ae2" too would install the mod twice.
for m in applied-energistics-2 create-stock-bridge create-ae-generator \
  ae2colonies-applied-energistics-2-minecolonies; do
  cf "$m" both
done
# Without this, unloading a ship that carries a powered ME network kills the server.
cf ae2-x-aeronautics-fix server
cf entity-culling-x-aeronautics-fix client
# The CurseForge mods above replace the manifests of their dependencies with
# CurseForge's copies, so add the Modrinth ones again. Jade is on both sides because
# JadeColonies and Jade Addons send data from the server.
for m in create sable create-aeronautics guideme jade jade-addons-forge every-compat polymorph almostunified; do
  mr "$m" both
done

# Voice + AI NPCs
mr simple-voice-chat both
# Undeclared dependencies of talking-colonists
mr yacl both
mr gemini_live_lib both
mr talking-colonists-minecolonies-addon both
cf smart-villagers-ai both

# Shared performance
for m in lithium modernfix ferrite-core; do mr "$m" both; done
cf nitro-performance both

echo "==> SERVER"
# No scalablelux: Sable declares it incompatible and the server refuses to start.
for m in servercore alternate-current chunky; do
  mr "$m" server
done

# Must match [versions] in pack.toml. 12.0.3 (NeoForge 21.1.211) is the last stable
# build, but Aeronautics needs NeoForge 21.1.247+ and Sodium and MapColonies 21.1.262+.
SPONGENEO=1.21.1-21.1.265-12.0.4-RC3087
url spongeneo server "https://repo.spongepowered.org/repository/maven-public/org/spongepowered/spongeneo/$SPONGENEO/spongeneo-$SPONGENEO-universal.jar"
# Modrinth has no 1.21.1 Sponge build of either plugin; use the authors' servers.
url luckperms server "https://download.luckperms.net/1693/sponge/loader/LuckPerms-Sponge-5.5.106.jar"
url spark server "https://ci.lucko.me/job/spark/556/artifact/spark-sponge/build/libs/spark-1.10.204-sponge.jar"

echo "==> CLIENT"
for m in sodium iris iris-flw-compat distanthorizons entityculling chloride jei jade-sable-compat \
  xaeros-world-map xaeros-minimap; do
  mr "$m" client
done

# Pulled in automatically
for m in create-dragons-plus gabous-libs kotlin-for-forge ldlib linear-bearings-fix \
  lithostitched rpl zambielib; do
  dep "$m" both
done
dep mezzconfig client # JEI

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
echo "Done. Commit pack.toml, index.toml, mods/ and config/."
