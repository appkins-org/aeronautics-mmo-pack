#!/usr/bin/env python3
"""Generate the hub: a walled airship-port city on a floating island.

    hub-city.py --world /data/world --shards 12

The houses and airships are those of the Integrated Villages mod, read from its jar by
hub_templates.py; the streets, walls, gates and the spire are generated here to match. The
residents are villagers that MCA Reborn turns into people when they first load.

Runs in an init container on hub pods, so it only uses the standard library. The same
arguments always give the same city. It runs once per world: after that the world
belongs to the game and can be edited there. An existing world without a city is moved
aside, never deleted.

Writes Anvil region files and hub-city.json, which the hub-gates plugin reads. The
server creates level.dat itself and needs a void world type (see the chart).

North is -z. Gate 1 faces north and the numbers run clockwise. Boxes are half-open.
"""
import argparse
import array
import json
import math
import os
import random
import shutil
import struct
import sys
import time
import zlib

import hub_templates
from hub_templates import Byte, ByteArray, Double, Float, Int, IntArray, Long, Short

DATA_VERSION = 3955  # Minecraft 1.21.1
GROUND = 100  # y of the street surface
ISLAND = 456  # radius of the island
WALL_IN, WALL_OUT = 433, 443
LIMIT = 520  # city limits: past this radius a player leaves the hub
PIER_END = 532
FALL_Y = 70  # so does a player below this height
EXTENT = 560
SIZE = EXTENT * 2
PLAZA = 72
RINGS = ((115, 3), (160, 4), (250, 4), (345, 3), (428, 4))  # radius, half width
CANAL = (201, 209)

VOID, ROAD, WALK, LOT, SQUARE, WATER, PARK, WALL, LEDGE, ALLEY, BUILT, PATH = range(12)


# --- blocks -----------------------------------------------------------------

STATES = ["minecraft:air"]
IDS = {"minecraft:air": 0}


def b(name):
    """Id of a block state such as 'oak_door[half=lower]'."""
    if ":" not in name:
        name = "minecraft:" + name
    if name not in IDS:
        IDS[name] = len(STATES)
        STATES.append(name)
    return IDS[name]


AIR = 0


class World:
    def __init__(self):
        self.chunks = {}  # (cx, cz) -> {section y: array of 4096 state ids}
        self.block_entities = {}  # (x, y, z) -> (state id, nbt compound)
        self.entities = {}  # (cx, cz) -> [nbt compound]

    def section(self, cx, sy, cz):
        chunk = self.chunks.setdefault((cx, cz), {})
        if sy not in chunk:
            chunk[sy] = array.array("H", bytes(8192))
        return chunk[sy]

    def set(self, x, y, z, block):
        self.section(x >> 4, y >> 4, z >> 4)[(y & 15) << 8 | (z & 15) << 4 | (x & 15)] = block

    def get(self, x, y, z):
        sec = self.chunks.get((x >> 4, z >> 4), {}).get(y >> 4)
        return sec[(y & 15) << 8 | (z & 15) << 4 | (x & 15)] if sec else AIR

    def fill(self, x0, y0, z0, x1, y1, z1, block):
        if x0 >= x1 or y0 >= y1 or z0 >= z1:
            return
        for cx in range(x0 >> 4, ((x1 - 1) >> 4) + 1):
            xs, xe = max(x0 - cx * 16, 0), min(x1 - cx * 16, 16)
            row = array.array("H", (block,)) * (xe - xs)
            for cz in range(z0 >> 4, ((z1 - 1) >> 4) + 1):
                zs, ze = max(z0 - cz * 16, 0), min(z1 - cz * 16, 16)
                for sy in range(y0 >> 4, ((y1 - 1) >> 4) + 1):
                    sec = self.section(cx, sy, cz)
                    for y in range(max(y0 - sy * 16, 0), min(y1 - sy * 16, 16)):
                        for z in range(zs, ze):
                            i = y << 8 | z << 4
                            sec[i + xs:i + xe] = row

    def column(self, x, z, y0, y1, block):
        for y in range(y0, y1):
            self.set(x, y, z, block)

    def entity(self, x, y, z, nbt):
        """Attach data to the block that is there now. Dropped if that block is replaced."""
        self.block_entities[x, y, z] = self.get(x, y, z), nbt

    def spawn(self, x, y, z, nbt):
        nbt = {**nbt, "Pos": [Double(x), Double(y), Double(z)], "Motion": [Double(0)] * 3,
               "UUID": IntArray(Int(random_int(len(self.entities), x, y, z, i)) for i in range(4))}
        self.entities.setdefault((math.floor(x) >> 4, math.floor(z) >> 4), []).append(nbt)

    def sign(self, x, y, z, rotation, lines, wood="dark_oak"):
        self.set(x, y, z, b(f"{wood}_sign[rotation={rotation % 16},waterlogged=false]"))
        text = {"messages": [json.dumps({"text": t}) for t in (list(lines) + [""] * 4)[:4]],
                "color": "orange", "has_glowing_text": Byte(1)}
        self.entity(x, y, z, {"id": "minecraft:sign", "front_text": text, "back_text": text, "is_waxed": Byte(1)})


# --- NBT and region files ---------------------------------------------------

def random_int(*key):
    return zlib.crc32(repr(key).encode()) - (1 << 31)


def nbt_payload(v):
    """Return (tag id, payload) of a value."""
    if isinstance(v, Byte):
        return 1, struct.pack(">b", v)
    if isinstance(v, Int):
        return 3, struct.pack(">i", v)
    if isinstance(v, Long):
        return 4, struct.pack(">q", v)
    if isinstance(v, Short):
        return 2, struct.pack(">h", v)
    if isinstance(v, Float):
        return 5, struct.pack(">f", v)
    if isinstance(v, Double):
        return 6, struct.pack(">d", v)
    if isinstance(v, ByteArray):
        return 7, struct.pack(">i", len(v)) + v
    if isinstance(v, IntArray):
        return 11, struct.pack(f">i{len(v)}i", len(v), *v)
    if isinstance(v, str):
        raw = v.encode()
        return 8, struct.pack(">H", len(raw)) + raw
    if isinstance(v, (bytes, bytearray)):  # big-endian long array
        return 12, struct.pack(">i", len(v) // 8) + v
    if isinstance(v, list):
        items = [nbt_payload(i) for i in v]
        return 9, struct.pack(">bi", items[0][0] if items else 0, len(items)) + b"".join(p for _, p in items)
    if isinstance(v, dict):
        out = []
        for key, item in v.items():
            tag, payload = nbt_payload(item)
            out.append(struct.pack(">bH", tag, len(key)) + key.encode() + payload)
        return 10, b"".join(out) + b"\0"
    raise TypeError(type(v))


def state_nbt(state):
    name, _, props = state.partition("[")
    nbt = {"Name": name}
    if props:
        nbt["Properties"] = dict(p.split("=") for p in props[:-1].split(","))
    return nbt


def pack_section(sec):
    """Palette and packed indices of a section. Entries never cross a long."""
    used = sorted(set(sec))
    states = {"palette": [state_nbt(STATES[i]) for i in used]}
    if len(used) > 1:
        bits = max(4, (len(used) - 1).bit_length())
        local = {u: i for i, u in enumerate(used)}
        sec = [local[i] for i in sec]
        per = 64 // bits
        count = (4096 + per - 1) // per
        sec += [0] * (per * count - 4096)
        if bits <= 8:
            sec = bytes(sec)
            total = 0
            for j in range(per):  # the j-th entry of every long at once
                lane = bytearray(count * 8)
                lane[0::8] = sec[j::per]
                total |= int.from_bytes(lane, "little") << (j * bits)
            longs = array.array("Q", total.to_bytes(count * 8, "little"))
            if sys.byteorder == "little":
                longs.byteswap()
            states["data"] = longs.tobytes()
        else:
            states["data"] = b"".join(
                struct.pack(">Q", sum(sec[i * per + j] << (j * bits) for j in range(per))) for i in range(count))
    return states


def chunk_nbt(cx, cz, sections, block_entities):
    root = {
        "DataVersion": Int(DATA_VERSION), "xPos": Int(cx), "yPos": Int(-4), "zPos": Int(cz),
        "Status": "minecraft:full", "LastUpdate": Long(0), "InhabitedTime": Long(0),
        "isLightOn": Byte(0),  # the server lights the chunk when it first loads
        "sections": [{"Y": Byte(sy), "block_states": pack_section(sec),
                      "biomes": {"palette": ["minecraft:the_void"]}}
                     for sy, sec in sorted(sections.items()) if any(sec)],
        "block_entities": block_entities,
        "structures": {"starts": {}, "References": {}},
    }
    return b"\x0a\0\0" + nbt_payload(root)[1]


def write_region_files(folder, chunks):
    """chunks: {(cx, cz): uncompressed nbt}"""
    os.makedirs(folder)
    regions = {}
    for cx, cz in sorted(chunks):
        regions.setdefault((cx >> 5, cz >> 5), []).append((cx, cz))
    for (rx, rz), members in sorted(regions.items()):
        locations, stamps, body = bytearray(4096), bytearray(4096), bytearray()
        for cx, cz in members:
            raw = zlib.compress(chunks[cx, cz](), 4)
            raw = struct.pack(">ib", len(raw) + 1, 2) + raw
            raw += bytes(-len(raw) % 4096)
            slot = ((cx & 31) + (cz & 31) * 32) * 4
            struct.pack_into(">I", locations, slot, (2 + len(body) // 4096) << 8 | len(raw) // 4096)
            struct.pack_into(">I", stamps, slot, 1)
            body += raw
        with open(os.path.join(folder, f"r.{rx}.{rz}.mca"), "wb") as f:
            f.write(locations + stamps + body)


def write_world(world, folder):
    """Write the folders region and entities."""
    attached = {}
    for (x, y, z), (block, nbt) in world.block_entities.items():
        if world.get(x, y, z) == block:
            attached.setdefault((x >> 4, z >> 4), []).append(
                {**nbt, "x": Int(x), "y": Int(y), "z": Int(z), "keepPacked": Byte(0)})
    write_region_files(os.path.join(folder, "region"), {
        (cx, cz): lambda cx=cx, cz=cz, sections=sections: chunk_nbt(cx, cz, sections, attached.get((cx, cz), []))
        for (cx, cz), sections in world.chunks.items() if any(any(s) for s in sections.values())})
    write_region_files(os.path.join(folder, "entities"), {
        (cx, cz): lambda cx=cx, cz=cz, members=members: b"\x0a\0\0" + nbt_payload({
            "DataVersion": Int(DATA_VERSION), "Position": IntArray((Int(cx), Int(cz))), "Entities": members})[1]
        for (cx, cz), members in world.entities.items()})


# --- palette of the city ----------------------------------------------------

LANTERN = b("lantern[hanging=false,waterlogged=false]")
HANGING = b("lantern[hanging=true,waterlogged=false]")
LADDER = b("ladder[facing=south,waterlogged=false]")
ROD = b("lightning_rod[facing=up,powered=false,waterlogged=false]")
POST = b("spruce_fence")
GLASS = b("create:framed_glass")
BRASS = b("create:brass_casing")
WARM = b("ochre_froglight[axis=y]")
TIMBER = b("stripped_dark_oak_log[axis=y]")
BEAM = b("dark_oak_planks")


def mix(names):
    """A weathered surface: the same position always gets the same one of eight blocks."""
    ids = [b(n) for n in names.split()]
    assert len(ids) == 8

    def pick(x, y, z):
        h = (x * 73856093 ^ y * 19349663 ^ z * 83492791) & 0xFFFFFF
        return ids[(h ^ h >> 7 ^ h >> 13) & 7]
    return pick


MASONRY = mix("stone_bricks stone_bricks stone_bricks cracked_stone_bricks andesite tuff_bricks stone mossy_stone_bricks")
FOOTING = mix("cobblestone mossy_cobblestone tuff cobbled_deepslate cobblestone stone andesite deepslate_bricks")
DAUB = mix("mud_bricks mud_bricks packed_mud packed_mud packed_mud mud_bricks mud_bricks packed_mud")
COPPER = mix("waxed_weathered_cut_copper waxed_weathered_cut_copper waxed_oxidized_cut_copper waxed_weathered_copper "
             "waxed_exposed_cut_copper waxed_weathered_cut_copper waxed_oxidized_cut_copper waxed_weathered_cut_copper")
SHINGLE = mix("dark_oak_planks dark_oak_planks spruce_planks dark_oak_planks create:cut_scoria dark_oak_planks spruce_planks dark_oak_planks")
DECKING = mix("spruce_planks spruce_planks spruce_planks spruce_planks stripped_spruce_log[axis=x] spruce_planks spruce_planks stripped_spruce_wood[axis=x]")


def rampart(x, y, z):
    """Masonry that gets rougher towards the ground."""
    worn = (x * 31 + z * 17 + y * 7) % 5
    return (FOOTING if y - GROUND < 3 + worn else MASONRY)(x, y, z)


# Streets use the materials of each village's own paths, eight choices each
STREETS = {
    "clockwork_village": "stone_bricks tuff_bricks andesite polished_andesite stone stone_bricks cobblestone tuff",
    "mediterranean_village": "gravel gravel mossy_cobblestone andesite gravel cobblestone andesite mossy_cobblestone",
    "marketstead_village": "packed_mud coarse_dirt mud_bricks packed_mud rooted_dirt coarse_dirt mud_bricks packed_mud",
    "tavern_village": "create:scoria create:scoria create:cut_scoria coarse_dirt create:scoria create:cut_scoria tuff create:scoria",
    "minka_village": "dirt_path coarse_dirt dirt_path rooted_dirt gravel dirt_path coarse_dirt dirt_path",
    "pirate_village": "cobbled_deepslate create:cut_deepslate deepslate[axis=y] coarse_dirt cobbled_deepslate gravel basalt[axis=y] tuff",
    "mossy_mounds": "packed_mud dirt_path mud_bricks dirt_path rooted_dirt packed_mud moss_block mossy_cobblestone",
}
WALKS = {
    "clockwork_village": "polished_tuff polished_andesite stone_bricks polished_tuff",
    "mediterranean_village": "andesite cobblestone mud_bricks andesite",
    "marketstead_village": "mud_bricks mud_bricks andesite packed_mud",
    "tavern_village": "create:cut_scoria create:cut_tuff mud_bricks create:cut_scoria",
    "minka_village": "andesite stone cobblestone andesite",
    "pirate_village": "create:cut_deepslate mangrove_planks cobbled_deepslate create:cut_deepslate",
    "mossy_mounds": "mossy_cobblestone moss_block mud_bricks mossy_cobblestone",
}
# Most copies of a building in the city; 14 for those not listed
LANDMARKS = {"clock": 1, "cathedral": 1, "tavern": 2, "manor": 3, "armorer": 2, "engineer": 3, "observatory": 3,
             "library": 3, "cleric": 3, "greenhouse": 5, "airship_house1": 5, "farmhouse": 4, "party_tree": 1,
             "pond": 3, "torii": 2, "fountain": 3, "bell": 3, "well": 4, "windmill": 5, "waystone": 1}
# What stands along the streets besides houses, and what fills the gardens
STALLS = {
    "mediterranean_village": "market/market_stall{1-8}", "tavern_village": "market/market_stall{1-7}",
    "pirate_village": "market/market_stall{1-7}", "marketstead_village": "deco/market{1-3}",
}
YARDS = {
    "clockwork_village": "path/fountain path/bell path/well path/tree_large deco/wagon deco/windmill deco/tank deco/tree_small deco/hay",
    "mediterranean_village": "house/cathedral well/well",
    "marketstead_village": "house/cathedral path/intersection3 deco/farm{1-3} deco/pen{1-3}",
    "tavern_village": "well/well1 well/well2",
    "minka_village": "path/pond path/torii path/fountain path/gates1 deco/azalea deco/cherry1 deco/cherry2 deco/bonsai deco/light1",
    "pirate_village": "",
    "mossy_mounds": "party_tree/party_tree path/pond path/wagon path/tree path/farm{1-4} path/campfire path/table1 path/table2",
}
NOT_ALONE = {"airship_house2", "cartographer2", "leatherworker2", "leatherworker3", "bakery_lets_do"}
SHIPS = ["mason", "cleric", "leatherworker", "library", "fletcher", "cartographer", "farmhouse", "cargo"]

PROFESSIONS = {"cleric": "cleric", "cathedral": "cleric", "library": "librarian", "observatory": "cartographer",
               "cartographer": "cartographer", "blacksmith": "weaponsmith", "armorer": "armorer", "toolsmith": "toolsmith",
               "engineer": "toolsmith", "mechanic": "toolsmith", "butcher": "butcher", "bakery": "farmer", "farm": "farmer",
               "botanist": "farmer", "greenhouse": "farmer", "windmill": "farmer", "fletcher": "fletcher", "mason": "mason",
               "shepard": "shepherd", "beastery": "leatherworker", "stable": "leatherworker", "fisherman": "fisherman",
               "leatherworker": "leatherworker", "clock": "toolsmith"}
# Decides how MCA dresses them
LOOKS = {"clockwork_village": "plains", "mediterranean_village": "savanna", "marketstead_village": "plains",
         "tavern_village": "taiga", "minka_village": "plains", "pirate_village": "swamp", "mossy_mounds": "taiga",
         "airship_village": "snow"}
RESIDENTS = 240  # people in the houses; each costs server and client time when near a player


def expand(pattern):
    """'a{1-3} b' -> a1 a2 a3 b"""
    out = []
    for word in pattern.split():
        head, _, rest = word.partition("{")
        if rest:
            low, high = rest.rstrip("}").split("-")
            out += [f"{head}{i}" for i in range(int(low), int(high) + 1)]
        else:
            out.append(word)
    return out


LEAVES = [b(f"{w}_leaves[distance=1,persistent=true,waterlogged=false]") for w in ("oak", "cherry", "azalea")]
TRUNKS = [b(f"{w}_log[axis=y]") for w in ("oak", "cherry", "oak")]
FLOWERS = [b(f) for f in ("short_grass", "poppy", "cornflower", "oxeye_daisy", "short_grass", "fern")]

DIGITS = {c: [int(r) for r in rows] for c, rows in {
    "0": "75557", "1": "26227", "2": "71747", "3": "71717", "4": "55711",
    "5": "74717", "6": "74757", "7": "71122", "8": "75757", "9": "75717"}.items()}


def digit_at(text, col, row):
    """Is this pixel lit? Glyphs are 3x5 with a gap of one; row 0 is the top."""
    glyph, px = divmod(col, 4)
    return 0 <= glyph < len(text) and 0 <= row < 5 and px < 3 and DIGITS[text[glyph]][row] >> (2 - px) & 1


# --- the city ---------------------------------------------------------------

class City:
    def __init__(self, shards, seed, library):
        self.world = World()
        self.library = library
        self.boxes = {}
        self.residents = []
        self.rnd = random.Random(seed)
        # Small clusters get several gates per shard, so the city still has avenues
        self.gates = shards
        while self.gates < 8:
            self.gates += shards
        self.step = 2 * math.pi / self.gates
        self.zones = [bytearray(SIZE) for _ in range(SIZE)]  # [z + EXTENT][x + EXTENT]

    def at(self, angle, radius, v=0.0):
        """Column at a distance from the centre, v blocks to the right of that line."""
        s, c = math.sin(angle), math.cos(angle)
        return math.floor(s * radius + c * v + 0.5), math.floor(-c * radius + s * v + 0.5)

    def frame(self, angle, centre, reach):
        """Columns near a point as (x, z, u, v): u points outwards, v to the right."""
        s, c = math.sin(angle), math.cos(angle)
        mx, mz = self.at(angle, centre)
        for z in range(mz - reach, mz + reach + 1):
            for x in range(mx - reach, mx + reach + 1):
                yield x, z, s * x - c * z, c * x + s * z

    def zone(self, x, z):
        return self.zones[z + EXTENT][x + EXTENT]

    def is_major(self, gate):
        return self.gates % 4 == 0 and gate % (self.gates // 4) == 0

    def build(self):
        for name in ("plan", "lots", "island", "ground", "buildings", "gardens", "spire", "plaza", "lamps",
                     "wall", "gatehouses", "skyships", "people"):
            started = time.time()
            getattr(self, name)()
            print(f"  {name}: {time.time() - started:.1f}s", flush=True)
        return self.world

    def theme(self, x, z):
        """Which village this part of the city belongs to."""
        r = math.hypot(x, z)
        if r < 160:
            return "clockwork_village"
        if r < 250:
            return "mediterranean_village" if x + z > 0 else "marketstead_village"
        if r < 345:
            return "tavern_village" if z < 0 else "minka_village"
        return "pirate_village" if x < 0 else "mossy_mounds"

    # street plan
    def plan(self):
        step, n = self.step, self.gates
        trig = [(math.cos(i * step / 2), math.sin(i * step / 2)) for i in range(2 * n)]
        half = [7 if self.is_major(i) else 4 for i in range(n)]
        bands = [160]
        parks = {(s, r) for s in range(2 * n) for r in bands if self.rnd.random() < 0.05}
        rings = [VOID] * (ISLAND + 2)
        for r in range(ISLAND + 2):
            rings[r] = LOT
            for radius, width in RINGS:
                off = abs(r - radius)
                if off <= width:
                    rings[r] = ROAD
                elif off <= width + 2 and rings[r] == LOT:
                    rings[r] = WALK
            if CANAL[0] <= r < CANAL[1]:
                rings[r] = WATER
            elif CANAL[0] - 3 <= r < CANAL[1] + 3:
                rings[r] = WALK
            if r >= WALL_IN:
                rings[r] = WALL if r < WALL_OUT else LEDGE
            if r < PLAZA:
                rings[r] = SQUARE
        for z in range(-ISLAND, ISLAND + 1):
            row = self.zones[z + EXTENT]
            for x in range(-ISLAND, ISLAND + 1):
                d2 = x * x + z * z
                if d2 > ISLAND * ISLAND:
                    continue
                r = math.sqrt(d2)
                zone = rings[int(r)]
                if PLAZA <= r < WALL_IN:
                    turn = math.atan2(x, -z) / step
                    gate = round(turn) % n
                    c, s = trig[2 * gate]
                    off = abs(x * c + z * s)
                    if off <= half[gate] + 0.5:
                        zone = ROAD
                    elif off <= half[gate] + 3.5:
                        zone = WALK if zone != ROAD else ROAD
                    elif r > 165:
                        sector = math.floor(turn) % n
                        c, s = trig[2 * sector + 1]
                        off = abs(x * c + z * s)
                        # side streets skip every other block, which leaves room for the big buildings
                        open_block = r >= 253 and (n > 16 or (sector + (r >= 347)) % 2)
                        if open_block:
                            pass
                        elif off <= 2.5:
                            zone = ROAD
                        elif off <= 4 and zone not in (ROAD, WATER):
                            zone = WALK
                        if zone == LOT:
                            band = 160 if r < 250 else 0
                            if (math.floor(turn * 2) % (2 * n), band) in parks:
                                zone = PARK
                row[x + EXTENT] = zone

    # put the villages' buildings into the blocks between the streets
    def box(self, name, turns):
        """Ground a turned building covers, around its door: (x0, z0, x1, z1), half-open."""
        key = (name, turns)
        if key not in self.boxes:
            spots = {(block[0], block[2]) for block in self.library.piece(name).blocks}
            xs, zs = zip(*(hub_templates.turn_cell(x, z, turns) for x, z in spots))
            self.boxes[key] = min(xs), min(zs), max(xs) + 1, max(zs) + 1
        return self.boxes[key]

    def turned_blocks(self, name, turns):
        states = hub_templates.Turned(turns)
        for x, y, z, state, nbt in self.library.piece(name).blocks:
            x, z = hub_templates.turn_cell(x, z, turns)
            yield x, y, z, b(states[state]), nbt

    def full_name(self, theme, short):
        folder, leaf = short.split("/")
        return f"{theme}/{folder}/{theme}_{leaf}"

    def lots(self):
        rnd, self.sites = self.rnd, []
        fronts = {theme: [] for theme in STREETS}
        spots = {theme: [] for theme in STREETS}
        steps = ((0, -1), (1, 0), (0, 1), (-1, 0))  # north, east, south, west
        for z in range(-430, 430):
            row = self.zones[z + EXTENT]
            for x in range(-430, 430):
                if row[x + EXTENT] != LOT:
                    continue
                for side, (dx, dz) in enumerate(steps):
                    if self.zone(x + dx, z + dz) in (WALK, ROAD):
                        fronts[self.theme(x, z)].append((x, z, side))
                if not (x % 3 or z % 3):
                    spots[self.theme(x, z)].append((x, z, rnd.randrange(4)))
        for theme in STREETS:
            houses = [n for n in self.library.names if n.startswith(f"{theme}/house/") and not n.endswith("_bottom")
                      and n.split(f"/{theme}_")[1] not in NOT_ALONE and self.library.piece(n).door]
            stalls = [self.full_name(theme, n) for n in expand(STALLS.get(theme, ""))]
            yards = [self.full_name(theme, n) for n in expand(YARDS[theme])]
            rnd.shuffle(fronts[theme])
            rnd.shuffle(spots[theme])
            # a landmark without a street door goes first, or it finds no room
            self.settle([n for n in yards if "/house/" in n or "party_tree" in n], spots[theme], False)
            self.settle(houses, fronts[theme], True)
            self.settle(stalls, fronts[theme], True)
            self.settle(yards, spots[theme], False)

    def settle(self, names, places, doors):
        """Place buildings in turns, the largest first, until none fits or each has enough copies."""
        def area(name):
            x0, z0, x1, z1 = self.box(name, 0)
            return (x1 - x0) * (z1 - z0)

        waiting = [(n, self.openings(n, places, doors)) for n in sorted(names, key=area, reverse=True)]
        copies = dict.fromkeys(names, 0)
        while waiting:
            left = []
            for name, openings in waiting:
                found = next(openings, None)
                if found is None:
                    continue
                x, z, turns = found
                self.claim(name, x, z, turns, doors)
                copies[name] += 1
                if copies[name] < LANDMARKS.get(name.split("_village_")[-1].split("mossy_mounds_")[-1], 14 if doors else 7):
                    left.append((name, openings))
            waiting = left

    def openings(self, name, places, doors):
        """Where a building fits. Land only fills up, so every place is tried once."""
        side = hub_templates.COMPASS.index(self.library.piece(name).door) if doors else 0
        want = {}
        for x, z, facing in places:
            turns = (facing - side) % 4
            x0, z0, x1, z1 = self.box(name, turns)
            row = want.setdefault(x1 - x0, bytes((LOT,)) * (x1 - x0))
            dx, dz = ((0, -1), (1, 0), (0, 1), (-1, 0))[facing]
            for back in (1, 3, 5, 8, 12, 18, 26) if doors else (0,):
                px, pz = x - dx * back, z - dz * back
                if (self.zone(px + x0, pz + z0) == LOT and self.zone(px + x1 - 1, pz + z1 - 1) == LOT
                        and self.zone(px + x0, pz + z1 - 1) == LOT and self.zone(px + x1 - 1, pz + z0) == LOT
                        and all(self.zones[zz + EXTENT][px + x0 + EXTENT:px + x1 + EXTENT] == row
                                for zz in range(pz + z0, pz + z1))
                        and all(self.zone(x - dx * i, z - dz * i) in (LOT, ALLEY, PATH) for i in range(back))):
                    yield px, pz, turns
                    break

    def claim(self, name, x, z, turns, doors):
        x0, z0, x1, z1 = self.box(name, turns)
        for zz in range(z + z0 - 1, z + z1 + 1):
            row = self.zones[zz + EXTENT]
            for xx in range(x + x0 - 1 + EXTENT, x + x1 + 1 + EXTENT):
                if row[xx] == LOT:
                    row[xx] = ALLEY
        for zz in range(z + z0, z + z1):
            self.zones[zz + EXTENT][x + x0 + EXTENT:x + x1 + EXTENT] = bytes((BUILT,)) * (x1 - x0)
        if doors:  # a path from the door to the street
            side = hub_templates.turn_side(self.library.piece(name).door, turns)
            dx, dz = {"north": (0, -1), "south": (0, 1), "west": (-1, 0), "east": (1, 0)}[side]
            for i in range(1, 30):
                if self.zone(x + dx * i, z + dz * i) in (ROAD, WALK):
                    break
                for j in (-1, 0, 1):
                    px, pz = x + dx * i + dz * j, z + dz * i + dx * j
                    if self.zone(px, pz) in (LOT, ALLEY):
                        self.zones[pz + EXTENT][px + EXTENT] = PATH
        self.sites.append((name, x, z, turns))

    def erect(self, name, x, y, z, turns, guests=2):
        """Build one building with its door at x, z and its ground floor above y."""
        world = self.world
        for bx, by, bz, block, nbt in self.turned_blocks(name, turns):
            world.set(x + bx, y + by, z + bz, block)
            if nbt:
                world.entity(x + bx, y + by, z + bz, nbt)
        piece = self.library.piece(name)
        for (px, py, pz), (ax, ay, az), turned, nbt in piece.entities:
            px, pz = hub_templates.turn_point(px, pz, turns)
            ax, az = hub_templates.turn_cell(ax, az, turns)
            world.spawn(x + px, y + py, z + pz, {
                **hub_templates.turned_entity(nbt, turned + turns),
                "TileX": Int(x + ax), "TileY": Int(y + ay), "TileZ": Int(z + az)})
        spots = []
        for px, py, pz, guard in piece.people:
            px, pz = hub_templates.turn_cell(px, pz, turns)
            spots.append((x + px + 0.5, y + py, z + pz + 0.5, "mca:guard" if guard else None))
        theme, leaf = name.split("/")[0], name.split("/")[-1]
        job = next((j for key, j in PROFESSIONS.items() if key in leaf.replace(theme, "")), "none")
        for spot in self.rnd.sample(spots, min(guests, len(spots))):
            self.residents.append((*spot[:3], spot[3] or job, LOOKS[theme], "market" in name.split("/")[1]))

    # rock, thick in the middle and ragged at the rim
    def island(self):
        rnd, cell = random.Random(7), 4
        noise = {}

        def smooth(x, z, scale):
            fx, fz = x / scale, z / scale
            ix, iz = math.floor(fx), math.floor(fz)
            fx, fz = fx - ix, fz - iz
            fx, fz = fx * fx * (3 - 2 * fx), fz * fz * (3 - 2 * fz)
            v = [noise.setdefault((scale, ix + i, iz + j), rnd.random()) for j in (0, 1) for i in (0, 1)]
            return (v[0] * (1 - fx) + v[1] * fx) * (1 - fz) + (v[2] * (1 - fx) + v[3] * fx) * fz

        rock = [b("stone"), b("andesite"), b("stone"), b("deepslate[axis=y]"), b("tuff"), b("stone")]
        for z in range(-ISLAND, ISLAND + 1, cell):
            depths = []
            for x in range(-ISLAND, ISLAND + 1, cell):
                r = math.hypot(x + 2, z + 2) / ISLAND
                depth = 0
                if r < 1:
                    depth = 8 + 40 * (1 - r ** 3) + 22 * smooth(x, z, 48) * (1.2 - r) + 9 * smooth(x, z, 12)
                depths.append(depth)
            for layer in range(1, int(max(depths)) + 1):
                block = rock[layer // 7 % len(rock)]
                start = None
                for i, depth in enumerate(depths + [0]):
                    if depth >= layer and start is None:
                        start = i
                    elif depth < layer and start is not None:
                        self.world.fill(start * cell - ISLAND, GROUND - layer, z,
                                        i * cell - ISLAND, GROUND - layer + 1, z + cell, block)
                        start = None

    def ground(self):
        streets = {t: [b(n) for n in names.split()] for t, names in STREETS.items()}
        walks = {t: [b(n) for n in names.split()] * 2 for t, names in WALKS.items()}
        grass = [b("grass_block[snowy=false]")] * 8
        ledge = grass[:5] + [b("coarse_dirt"), b("stone"), b("andesite")]
        alley = grass[:5] + [b("coarse_dirt"), b("moss_block"), b("rooted_dirt")]
        world, water, bed = self.world, b("water[level=0]"), b("mossy_stone_bricks")
        mosaic = [b("polished_tuff"), b("stone_bricks"), b("waxed_weathered_cut_copper"), b("create:cut_deepslate")]
        dirt = b("dirt")
        for z in range(-ISLAND, ISLAND + 1):
            row = self.zones[z + EXTENT]
            dice = self.rnd.randbytes(SIZE)
            for x in range(-ISLAND, ISLAND + 1):
                zone = row[x + EXTENT]
                if zone == VOID:
                    continue
                roll = dice[x]
                if zone == WATER:
                    world.column(x, z, GROUND - 4, GROUND - 3, bed)
                    world.column(x, z, GROUND - 3, GROUND, water)
                    continue
                if zone == SQUARE:
                    # a cogwheel around the spire
                    r, a = math.hypot(x, z), math.atan2(x, -z)
                    teeth = 48 if math.sin(a * 16) > 0 else 44
                    if 38 <= r < teeth or 26 <= r < 29:
                        block = mosaic[2]
                    elif 29 <= r < 38 and abs(math.sin(a * 4)) < 0.16:
                        block = mosaic[2]
                    elif r >= 69 or teeth <= r < teeth + 1.2:
                        block = mosaic[3]
                    elif (x // 3 + z // 3) & 1:
                        block = streets["clockwork_village"][roll & 7]
                    else:
                        block = mosaic[0]
                elif zone in (ROAD, PATH, WALK):
                    # districts fade into each other
                    theme = self.theme(x + (roll >> 4) - 8, z + (roll >> 3 & 15) - 8)
                    block = (walks if zone == WALK else streets)[theme][roll & 7]
                elif zone == WALL:
                    block = rampart(x, GROUND, z)
                else:
                    block = (ledge if zone == LEDGE else alley if zone == ALLEY else grass)[roll & 7]
                    world.set(x, GROUND - 1, z, dirt)
                world.set(x, GROUND, z, block)

    def buildings(self):
        for name, x, z, turns in self.sites:
            self.erect(name, x, GROUND, z, turns, 1 if "market" in name.split("/")[1] else 3)

    # planting
    def tree(self, x, z, large=False):
        kind = self.rnd.randrange(3)
        height = self.rnd.randint(7, 9) if large else self.rnd.randint(4, 6)
        reach = 4 if large else 2
        cy = GROUND + height
        for dx in range(-reach, reach + 1):
            for dy in range(-reach + 1, reach):
                for dz in range(-reach, reach + 1):
                    if dx * dx + 1.6 * dy * dy + dz * dz <= (reach + 0.4) ** 2 and self.rnd.random() < 0.93:
                        if self.world.get(x + dx, cy + dy, z + dz) == AIR:
                            self.world.set(x + dx, cy + dy, z + dz, LEAVES[kind])
        self.world.column(x, z, GROUND + 1, cy + 1, TRUNKS[kind])

    def gardens(self):
        rnd = self.rnd
        trees = []
        for z in range(-ISLAND, ISLAND + 1):
            row = self.zones[z + EXTENT]
            for x in range(-ISLAND, ISLAND + 1):
                zone = row[x + EXTENT]
                if zone not in (LOT, PARK, LEDGE, ALLEY):
                    continue
                roll = rnd.random()
                if roll < (0.012 if zone == PARK else 0.03 if zone == LOT else 0.004):
                    clear = all(self.zone(x + i, z + j) == zone for i in (-1, 0, 1) for j in (-1, 0, 1))
                    if clear and all(abs(x - tx) + abs(z - tz) > 5 for tx, tz in trees[-60:]):
                        trees.append((x, z))
                elif roll < 0.16 and self.world.get(x, GROUND + 1, z) == AIR:
                    self.world.set(x, GROUND + 1, z, rnd.choice(FLOWERS))
        for x, z in trees:
            self.tree(x, z, self.zone(x, z) == PARK and rnd.random() < 0.5)

    def lamp(self, x, z):
        """A post with two hanging lanterns."""
        world = self.world
        if self.zone(x, z) not in (WALK, SQUARE, LEDGE):
            return
        if any(world.get(x + i, y, z) != AIR for i in (-1, 0, 1) for y in range(GROUND + 1, GROUND + 6)):
            return
        world.set(x, GROUND + 1, z, b("mud_bricks"))
        world.column(x, z, GROUND + 2, GROUND + 5, POST)
        world.set(x, GROUND + 5, z, b("spruce_fence[east=true,west=true]"))
        for i, side in ((-1, "east"), (1, "west")):
            world.set(x + i, GROUND + 5, z, b(f"spruce_fence[{side}=true]"))
            world.set(x + i, GROUND + 4, z, HANGING)

    def lamps(self):
        for gate in range(self.gates):
            side = (7 if self.is_major(gate) else 4) + 2
            for r in range(PLAZA + 6, WALL_IN - 4, 14):
                for v in (-side, side):
                    self.lamp(*self.at(gate * self.step, r, v))
        for radius, width in RINGS[:-1]:
            for r in (radius - width - 1.5, radius + width + 1.5):
                count = int(2 * math.pi * r / 16)
                for i in range(count):
                    self.lamp(*self.at(2 * math.pi * i / count, r))

    # landmarks
    def spire(self):
        """The clock tower the city is built around. Its ladder leads to a viewing deck."""
        world = self.world
        tiers = [(GROUND, 128, 20), (128, 156, 15), (156, 190, 10), (190, 212, 6)]
        for level, (bottom, top, radius) in enumerate(tiers):
            wall = (rampart, MASONRY, DAUB, DAUB)[level]
            for x in range(-radius - 3, radius + 4):
                for z in range(-radius - 3, radius + 4):
                    r = math.hypot(x, z)
                    if r > radius + 2.5:
                        continue
                    step = int((math.atan2(x, -z) / (2 * math.pi) + 1 / 96) * 48) % 3
                    if r <= radius + 1:
                        world.set(x, bottom, z, BEAM if r > radius - 2 else DECKING(x, bottom, z))
                    # the terrace overhangs, on brackets
                    world.set(x, top, z, BEAM if r > radius - 2 else DECKING(x, top, z))
                    if r > radius + 1.5:
                        world.set(x, top + 1, z, b("stripped_spruce_log[axis=y]") if step == 0 else b("spruce_trapdoor[half=bottom]"))
                        if step == 0 and (x + z) % 2:
                            world.set(x, top + 2, z, LANTERN)
                    elif radius < r <= radius + 1:
                        if step == 0:  # ribs stand out from the wall
                            world.column(x, z, bottom + 1, top, TIMBER if level else b("stone_bricks"))
                        else:
                            world.set(x, top - 1, z, BEAM)
                    if radius - 1.6 < r <= radius:
                        for y in range(bottom + 1, top):
                            band = (y - bottom) % 7
                            if band == 0:
                                block = BEAM
                            elif step == 1 and band in (2, 3, 4):
                                block = GLASS
                            else:
                                block = wall(x, y, z)
                            world.set(x, y, z, block)
        for y in range(212, 250):  # copper cone, flared at the eaves
            radius = 7.5 * (1 - (y - 212) / 38) + max(0, 2 - (y - 212) * 0.7)
            for x in range(-10, 11):
                for z in range(-10, 11):
                    if math.hypot(x, z) <= radius:
                        world.set(x, y, z, COPPER(x, y, z))
        world.set(0, 250, 0, ROD)
        # four portals at the foot
        for i in range(-3, 4):
            for j in range(13, 24):
                for y in range(GROUND + 1, GROUND + 10 - abs(i) // 2):
                    for x, z in ((i, j), (i, -j), (j, i), (-j, i)):
                        world.set(x, y, z, AIR)
        # clocks, facing the four main directions
        for i in range(-7, 8):
            for j in range(-7, 8):
                r = math.hypot(i, j)
                if r > 7.3:
                    continue
                hand = (i == 0 and 0 <= j <= 5) or (j == 0 and 0 <= i <= 3)
                block = BRASS if r > 6 else b("black_concrete") if hand else WARM
                for x, z in ((-i, -17), (i, 17), (17, -i), (-17, i)):
                    world.set(x, 142 + j, z, block)
        # ladder to the deck, and light inside
        for y in range(GROUND + 1, 157):
            world.set(0, y, 0, b("polished_deepslate"))
            world.set(0, y, 1, LADDER)
        world.column(0, 0, 157, 190, b("polished_deepslate"))
        for y in range(108, 210, 8):
            for x, z in ((2, 0), (-2, 0), (0, -2), (0, 3)):
                world.set(x, y, z, WARM)
        # doorways from the top of the ladder onto the deck
        for i in range(7, 11):
            for y in (157, 158, 159):
                for x, z in ((i, 0), (-i, 0), (0, i), (0, -i)):
                    world.set(x, y, z, AIR)

    def avenue_distance(self, x, z):
        a = round(math.atan2(x, -z) / self.step) * self.step
        return abs(x * math.cos(a) + z * math.sin(a))

    def plaza(self):
        world, n = self.world, self.gates
        for gate in range(n):
            a = gate * self.step
            half = 7 if self.is_major(gate) else 4
            x, z = self.at(a, PLAZA - 2, half + 1)
            world.set(x, GROUND + 1, z, BRASS)
            # rotation 0 reads from the south; turn it to face the spire
            world.sign(x, GROUND + 2, z, round((a * 180 / math.pi) / 22.5), ["", f"Gate {gate + 1}", "straight on"])
        # market stalls around the square, facing the spire
        stalls = [self.full_name("mediterranean_village", n) for n in expand(STALLS["mediterranean_village"])]
        for i in range(n):
            a = (i + 0.5) * self.step
            x, z = self.at(a, 54)
            side = hub_templates.COMPASS.index(self.library.piece(stalls[i % 8]).door)
            turns = (round(a / (math.pi / 2)) + 2 - side) % 4
            x0, z0, x1, z1 = self.box(stalls[i % 8], turns)
            box = [(x + xx, z + zz) for xx in range(x0 - 1, x1 + 1) for zz in range(z0 - 1, z1 + 1)]
            clear = all(self.zone(*p) == SQUARE and world.get(p[0], GROUND + 1, p[1]) == AIR for p in box)
            # keep the avenues and the arrival point open
            if clear and all(self.avenue_distance(*p) > 5 and abs(p[0]) > 5 for p in box):
                self.erect(stalls[i % 8], x, GROUND, z, turns, 1)
        for i in range(16):
            self.lamp(*self.at(math.pi * (2 * i + 1) / 16, 52))
        # the centre is where players arrive
        x, z = 0, 49
        world.set(x, GROUND + 1, z - 11, BRASS)
        world.sign(x, GROUND + 2, z - 11, 0, ["Aeronautics MMO", "Leave through a", "gate to enter", "the overworld"])

    # edge of the city
    def wall(self):
        world, dark = self.world, b("polished_deepslate")
        top = GROUND + 16
        for z in range(-WALL_OUT, WALL_OUT + 1):
            for x in range(-WALL_OUT, WALL_OUT + 1):
                if self.zone(x, z) != WALL:
                    continue
                r = math.hypot(x, z)
                turn = int((math.atan2(x, -z) + math.pi) * WALL_OUT / 2)
                for y in range(GROUND + 1, top):
                    world.set(x, y, z, rampart(x, y, z))
                world.set(x, top, z, DECKING(x, top, z))
                if r >= WALL_OUT - 1.5:
                    world.column(x, z, top + 1, top + 2 + (turn & 1), MASONRY(x, top, z))
                elif r < WALL_IN + 1:
                    world.set(x, top + 1, z, POST)
        # buttresses outside, half-timbered bays inside
        for z in range(-WALL_OUT - 3, WALL_OUT + 4):
            for x in range(-WALL_OUT - 3, WALL_OUT + 4):
                r2 = x * x + z * z
                if not (WALL_OUT ** 2 < r2 <= (WALL_OUT + 2.5) ** 2 or (WALL_IN - 1) ** 2 <= r2 < WALL_IN ** 2):
                    continue
                turn = int((math.atan2(x, -z) + math.pi) * WALL_OUT / 2) % 6
                if r2 > WALL_OUT ** 2:
                    if turn == 0:
                        height = 12 if r2 <= (WALL_OUT + 1.3) ** 2 else 8
                        for y in range(GROUND + 1, GROUND + height):
                            world.set(x, y, z, rampart(x, y, z))
                elif self.zone(x, z) != ROAD:
                    for y in range(top - 5, top + 1):
                        world.set(x, y, z, BEAM if y in (top - 5, top) else TIMBER if turn == 0 else DAUB(x, y, z))
        # towers between the gates, with a ladder to the battlements
        for i in range(self.gates * 2):
            a = (i + 0.5) * self.step / 2
            mx, mz = self.at(a, 438)
            for x, z, u, v in self.frame(a, 438, 12):
                r = math.hypot(x - mx, z - mz)
                if r > 10.5:
                    continue
                # a timber storey and a pointed roof on top of the stone
                for y in range(top + 8, top + 14):
                    if 8.5 < r <= 9.5:
                        post = int((math.atan2(x - mx, z - mz) + math.pi) * 4) % 3 == 0
                        world.set(x, y, z, BEAM if y in (top + 8, top + 13) else TIMBER if post
                                  else GLASS if y in (top + 10, top + 11) else DAUB(x, y, z))
                for y in range(top + 14, top + 31):
                    if r <= 10.5 * (1 - (y - top - 14) / 17):
                        world.set(x, y, z, COPPER(x, y, z) if i % 2 else SHINGLE(x, y, z))
                if r > 8.5:
                    continue
                world.set(x, GROUND, z, dark)
                if r > 6.8:
                    for y in range(GROUND + 1, top + 9):
                        world.set(x, y, z, rampart(x, y, z))
                else:
                    world.column(x, z, GROUND + 1, top + 13, AIR)
                    world.set(x, top, z, DECKING(x, top, z))
                if r <= 8.5:
                    world.set(x, top + 8, z, DECKING(x, 0, z))
                if (abs(v) <= 1.5 and u < 438 and r > 6) or (abs(u - 438) <= 1.5 and r > 6):
                    low = GROUND if abs(v) <= 1.5 else top
                    world.column(x, z, low + 1, low + 4, AIR)
            world.column(mx, mz, GROUND + 1, top + 14, TIMBER)
            world.column(mx, mz + 1, GROUND + 1, top + 9, LADDER)
            for y in (GROUND + 15, top + 7, top + 13):
                world.set(mx + 3, y, mz, HANGING)
                world.set(mx - 3, y, mz, HANGING)

    def gatehouses(self):
        world = self.world
        edge = b("dark_oak_slab[type=bottom,waterlogged=false]")
        front, back = 427, 449
        for gate in range(self.gates):
            a = gate * self.step
            label = str(gate + 1)
            width = len(label) * 4 - 1
            for x, z, u, v in self.frame(a, 438, 20):
                if not (front <= u < back and abs(v) <= 13.5):
                    continue
                roof = GROUND + 30
                arch = GROUND + 11 - int(max(0, abs(v) - 2) * 0.9) if abs(v) <= 5.5 else GROUND
                shell = u < front + 1 or u >= back - 1 or abs(v) > 12.5
                face = u < front + 1 or u >= back - 1
                world.set(x, GROUND, z, MASONRY(x, 0, z))
                world.column(x, z, GROUND + 1, arch + 1, AIR)
                for y in range(arch + 1, roof):
                    if shell and (abs(v) > 12.5 and face or y in (GROUND + 15, roof - 1)):
                        block = BEAM if y in (GROUND + 15, roof - 1) else TIMBER if y > GROUND + 15 else b("stone_bricks")
                    elif y <= GROUND + 15:
                        block = rampart(x, y, z)
                    else:  # a timber-framed hall above the arch
                        block = TIMBER if shell and not face and int(u - front) % 5 == 0 else DAUB(x, y, z)
                    world.set(x, y, z, block)
                # gabled copper roof, its ridge above the road
                height = int((13.5 - abs(v)) * 0.95)
                for y in range(roof, roof + height + 2):
                    world.set(x, y, z, COPPER(x, y, z) if y >= roof + height else DAUB(x, y, z) if face else BEAM)
                if u < front + 1 or u >= back - 1:
                    # the gate's number, two blocks to a pixel, readable from both sides
                    across = v if u < front + 1 else -v
                    col = math.floor((across + width) / 2)
                    for y in range(GROUND + 17, GROUND + 29):
                        row = (GROUND + 27 - y) // 2
                        if digit_at(label, col, row):
                            world.set(x, y, z, WARM)
                        elif abs(v) < width + 2:
                            world.set(x, y, z, b("black_concrete"))
                # the battlements pass through the gatehouse
                if abs(u - 438) <= 1.5:
                    world.column(x, z, GROUND + 17, GROUND + 20, AIR)
            # the pier
            for x, z, u, v in self.frame(a, 490, 48):
                if not (back <= u <= PIER_END and abs(v) <= 5.5):
                    continue
                world.set(x, GROUND, z, DECKING(x, GROUND, z))
                if abs(v) > 4.5:
                    world.set(x, GROUND + 1, z, edge)
                if abs(v) <= 1.5:
                    world.column(x, z, GROUND - 2 - max(0, int((485 - u) / 2)), GROUND, TIMBER)
            for u in range(back + 5, PIER_END, 13):
                for v in (-4, 4):
                    x, z = self.at(a, u, v)
                    world.set(x, GROUND, z, BEAM)
                    world.column(x, z, GROUND + 1, GROUND + 4, POST)
                    world.set(x, GROUND + 4, z, LANTERN)

    def skyships(self):
        """The ships of the airship village: one moored at every pier, four above the city."""
        world = self.world
        names = [f"airship_village/ship/airship_village_{n}" for n in SHIPS]
        for gate in range(self.gates):
            a, name = gate * self.step, names[gate % len(names)]
            door = hub_templates.COMPASS.index(self.library.piece(name).door)
            towards_pier = round((a - math.pi / 2) / (math.pi / 2)) % 4
            turns = (towards_pier - door) % 4
            dx, dz = ((0, -1), (1, 0), (0, 1), (-1, 0))[towards_pier]
            # the outline of the ship is enough to test a berth
            rows = {}
            for x, _, z, block, _ in self.turned_blocks(name, turns):
                if block != AIR:
                    low, high = rows.get(z, (x, x))
                    rows[z] = min(low, x), max(high, x)
            outline = [(x, z) for z, pair in rows.items() for x in pair]
            best = None
            for u in (486, 478, 494, 470, 502, 462, 510):
                for v in range(8, 90, 2):
                    x, z = self.at(a, u, v)
                    radii = [math.hypot(x + i, z + j) for i, j in outline]
                    if min(radii) < ISLAND + 3 or min(self.avenue_distance(x + i, z + j) for i, j in outline) < 7:
                        continue
                    cost = v + 3 * max(0, max(radii) - LIMIT + 1)
                    if best is None or cost < best[0]:
                        best = cost, x, z
                    break
            if best is None:
                continue
            _, x, z = best
            # the door is one block above the gangway, which continues the pier
            self.erect(name, x, GROUND - 1, z, turns, 3)
            for i in range(1, 60):
                gx, gz = x + dx * i, z + dz * i
                if self.avenue_distance(gx, gz) < 5:
                    break
                for j in (-1, 0, 1):
                    world.set(gx + dz * j, GROUND, gz + dx * j, DECKING(gx, GROUND, gz + j))
        for i, name in enumerate(("cargo", "library", "mason", "cleric")):
            name = f"airship_village/ship/airship_village_{name}"
            turns = (i + 1) % 4
            x0, z0, x1, z1 = self.box(name, turns)
            x, z = self.at(math.pi * (i / 2 + 0.25), 205 + 45 * (i % 2))
            keel = min(block[1] for block in self.library.piece(name).blocks)
            self.erect(name, x - (x0 + x1) // 2, 180 + 9 * i - keel, z - (z0 + z1) // 2, turns, 0)

    def people(self):
        """Villagers, marked the way MCA Reborn marks the ones it will turn into people."""
        rnd = self.rnd
        homes = [p for p in self.residents if p[3] != "mca:guard"]
        guards = [p for p in self.residents if p[3] == "mca:guard"]
        chosen = rnd.sample(homes, min(len(homes), RESIDENTS - 40)) + rnd.sample(guards, min(len(guards), 40))
        for gate in range(self.gates):  # a guard on either side of every gate
            for v in (-4, 4):
                x, z = self.at(gate * self.step, 424, v)
                chosen.append((x + 0.5, GROUND + 1, z + 0.5, "mca:guard", "plains", True))
        for i in range(16):  # and visitors on the square
            x, z = self.at(2 * math.pi * (i + rnd.random()) / 16, rnd.randint(31, 46))
            if self.world.get(x, GROUND + 1, z) == AIR:
                chosen.append((x + 0.5, GROUND + 1, z + 0.5, "none", rnd.choice(sorted(set(LOOKS.values()))), False))
        for x, y, z, job, look, posted in chosen:
            # Stallholders and gate guards stay at their post. Without AI they do not fall
            # either, so stand them on the ground; finding paths is most of what people cost.
            while posted and y > GROUND + 1 and self.world.get(math.floor(x), y - 1, math.floor(z)) == AIR:
                y -= 1
            self.world.spawn(x, y, z, {
                "id": "minecraft:villager", "Rotation": [Float(rnd.randrange(360)), Float(0)],
                "VillagerData": {"type": "minecraft:" + look, "level": Int(2),
                                 "profession": job if ":" in job else "minecraft:" + job},
                "Xp": Int(10),  # or they lose a job they have no workstation for
                "NoAI": Byte(posted), "PersistenceRequired": Byte(1), "Invulnerable": Byte(1),
                "mca:conversion": {"reason": "STRUCTURE", "explicit": Byte(1)}})
        self.population = len(chosen)


# --- entry point ------------------------------------------------------------

def set_aside(world):
    """Move a world that is not a city out of the way, but leave the pack's datapacks."""
    old = [n for n in os.listdir(world) if n != "datapacks"] if os.path.isdir(world) else []
    old = [n for n in old if n != "city.part"]
    if old:
        backup = f"{world}.before-city-{time.strftime('%Y%m%d-%H%M%S')}"
        os.makedirs(backup)
        for name in old:
            os.rename(os.path.join(world, name), os.path.join(backup, name))
        print(f"moved the previous world to {backup}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--world", required=True, help="world folder, e.g. /data/world")
    parser.add_argument("--shards", type=int, default=12, help="number of overworld shards")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--jar", help="the Integrated Villages jar; downloaded if not given")
    args = parser.parse_args()
    if not 1 <= args.shards <= 24:
        parser.error("--shards must be between 1 and 24: the avenues would overlap")

    marker = os.path.join(args.world, "hub-city.json")
    if os.path.exists(marker):
        print("the city exists already")
        return
    started = time.time()
    city = City(args.shards, args.seed, hub_templates.Library(hub_templates.fetch_jar(args.jar)))
    print(f"building a city with {city.gates} gates for {args.shards} overworld shards")
    world = city.build()
    set_aside(args.world)
    part = os.path.join(args.world, "city.part")
    shutil.rmtree(part, ignore_errors=True)
    write_world(world, part)
    for name in ("entities", "region"):
        os.rename(os.path.join(part, name), os.path.join(args.world, name))
    os.rmdir(part)
    with open(marker + ".part", "w") as f:
        json.dump({"gates": city.gates, "limit": LIMIT, "fallY": FALL_Y, "warn": WALL_IN,
                   "spawn": [0.5, GROUND + 1, 49.5]}, f)
    os.rename(marker + ".part", marker)
    print(f"done in {time.time() - started:.0f}s: {len(city.sites)} buildings, {city.population} residents, "
          f"{len(world.chunks)} chunks, {len(STATES)} block states")


if __name__ == "__main__":
    main()
