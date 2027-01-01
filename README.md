# aeronautics-mmo-pack

Aeronautics MMO modpack: Create: Aeronautics and MineColonies on Minecraft 1.21.1
(NeoForge 21.1.265 + SpongeNeo), managed with [packwiz](https://packwiz.infra.link),
plus a Helm chart that runs it as a multi-shard cluster behind Velocity.

| Path | Contents |
|---|---|
| `pack.toml`, `index.toml` | Pack definition and hashed file index |
| `mods/` | One manifest per mod, with pinned version, hash and `side` |
| `config/` | Configs synced to servers and clients |
| `world/datapacks/` | Server datapacks: ReTerraForged preset, colony-protection exceptions, colony blocks that contraptions cannot move, wider AE2 meteorite spacing |
| `scripts/bootstrap.sh` | Regenerates `mods/` and enforces every mod's side |
| `charts/mc-mmo/` | Helm chart: Velocity proxy and SpongeNeo shards |

## Working on the pack

```bash
go install github.com/packwiz/packwiz@latest

packwiz refresh          # after editing anything under config/ or world/
packwiz update <mod>     # bump one mod
scripts/bootstrap.sh     # rebuild: moves every unpinned mod to its latest release
```

To add or remove a mod, edit `scripts/bootstrap.sh`. It fails if `mods/` contains
anything without a declared side, including dependencies packwiz pulled in.

When changing the NeoForge version, update `pack.toml`, `SPONGENEO` in
`scripts/bootstrap.sh`, and `global.neoforgeVersion` in the chart together.

### Left out on purpose

| Mod | Reason |
|---|---|
| ScalableLux | Sable declares it incompatible; the server will not start |
| Pathfinding Edition for MineColonies | 1.0.6-BETA-1.1 crashes current MineColonies at startup |
| Aeronautics: No Horizon | Blocks third-party downloads, which aborts packwiz-installer |
| Sinytra Connector, Fabric API, Proxy Compatible Forge | Not needed: every mod is native NeoForge, and SpongeNeo handles Velocity forwarding |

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
- **Voice chat** needs TCP 25565 and UDP 24454 on the same address. If your load
  balancer gives each Service its own IP, set its IP-sharing annotation in
  `velocity.service.annotations`.
- **Talking Colonists** stays disabled until a Gemini API key is set in
  `config/mc_talking-common.toml` on the server. Do not commit the key: everything in
  `config/` is public to anyone who can download the pack.
- **ReTerraForged** only shapes worlds created with its preset in place. Existing
  worlds are not converted.
