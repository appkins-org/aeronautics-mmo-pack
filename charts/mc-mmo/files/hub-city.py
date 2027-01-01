#!/usr/bin/env python3
"""Generate the hub: a walled airship-port city on a floating island.

    hub-city.py --world /data/world --shards 12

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
import struct
import sys
import time
import zlib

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
RINGS = ((115, 3), (160, 4), (250, 3), (295, 4), (340, 3), (385, 4), (428, 4))  # radius, half width
CANAL = (201, 209)

VOID, ROAD, WALK, LOT, SQUARE, WATER, PARK, WALL, LEDGE, ALLEY, BUILT = range(11)


# --- blocks -----------------------------------------------------------------

STATES = ["minecraft:air"]
IDS = {"minecraft:air": 0}


def b(name):
    """Id of a block state such as 'oak_door[half=lower]'."""
    if ":" not in name:
        name = "minecraft:" + name
    if name not in IDS:
        if len(STATES) == 256:
            sys.exit("too many block states: sections store one byte per block")
        IDS[name] = len(STATES)
        STATES.append(name)
    return IDS[name]


AIR = 0


class World:
    def __init__(self):
        self.chunks = {}  # (cx, cz) -> {section y: bytearray(4096)}
        self.block_entities = {}  # (cx, cz) -> [nbt compound]

    def section(self, cx, sy, cz):
        chunk = self.chunks.setdefault((cx, cz), {})
        if sy not in chunk:
            chunk[sy] = bytearray(4096)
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
            row = bytes((block,)) * (xe - xs)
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

    def entity(self, x, y, z, kind, **data):
        self.block_entities.setdefault((x >> 4, z >> 4), []).append(
            {"id": "minecraft:" + kind, "x": Int(x), "y": Int(y), "z": Int(z), "keepPacked": Byte(0), **data})

    def sign(self, x, y, z, rotation, lines, wood="dark_oak"):
        self.set(x, y, z, b(f"{wood}_sign[rotation={rotation % 16},waterlogged=false]"))
        text = {"messages": [json.dumps({"text": t}) for t in (list(lines) + [""] * 4)[:4]],
                "color": "orange", "has_glowing_text": Byte(1)}
        self.entity(x, y, z, "sign", front_text=text, back_text=text, is_waxed=Byte(1))


# --- NBT and region files ---------------------------------------------------

class Byte(int):
    pass


class Int(int):
    pass


class Long(int):
    pass


def nbt_payload(v):
    """Return (tag id, payload) of a value."""
    if isinstance(v, Byte):
        return 1, struct.pack(">b", v)
    if isinstance(v, Int):
        return 3, struct.pack(">i", v)
    if isinstance(v, Long):
        return 4, struct.pack(">q", v)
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
        local = bytearray(256)
        for i, u in enumerate(used):
            local[u] = i
        sec = sec.translate(bytes(local))
        per = 64 // bits
        count = (4096 + per - 1) // per
        sec += bytes(per * count - 4096)
        total = 0
        for j in range(per):  # the j-th entry of every long at once
            lane = bytearray(count * 8)
            lane[0::8] = sec[j::per]
            total |= int.from_bytes(lane, "little") << (j * bits)
        longs = array.array("Q", total.to_bytes(count * 8, "little"))
        if sys.byteorder == "little":
            longs.byteswap()
        states["data"] = longs.tobytes()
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


def write_regions(world, folder):
    os.makedirs(folder)
    regions = {}
    for (cx, cz), sections in world.chunks.items():
        if any(any(s) for s in sections.values()):
            regions.setdefault((cx >> 5, cz >> 5), []).append((cx, cz, sections))
    for (rx, rz), chunks in sorted(regions.items()):
        locations, stamps, body = bytearray(4096), bytearray(4096), bytearray()
        for cx, cz, sections in sorted(chunks, key=lambda c: c[:2]):
            raw = zlib.compress(chunk_nbt(cx, cz, sections, world.block_entities.get((cx, cz), [])), 4)
            raw = struct.pack(">ib", len(raw) + 1, 2) + raw
            raw += bytes(-len(raw) % 4096)
            slot = ((cx & 31) + (cz & 31) * 32) * 4
            struct.pack_into(">I", locations, slot, (2 + len(body) // 4096) << 8 | len(raw) // 4096)
            struct.pack_into(">I", stamps, slot, 1)
            body += raw
        with open(os.path.join(folder, f"r.{rx}.{rz}.mca"), "wb") as f:
            f.write(locations + stamps + body)


# --- palette of the city ----------------------------------------------------

LANTERN = b("lantern[hanging=false,waterlogged=false]")
HANGING = b("lantern[hanging=true,waterlogged=false]")
LADDER = b("ladder[facing=south,waterlogged=false]")
CHAIN = b("chain[axis=y,waterlogged=false]")
ROD = b("lightning_rod[facing=up,powered=false,waterlogged=false]")
POST = b("dark_oak_fence")
GLASS = b("create:framed_glass")
BRASS = b("create:brass_casing")
COPPER = b("create:copper_casing")
ANDESITE = b("create:andesite_casing")
IRON = b("create:industrial_iron_block")
WARM = b("ochre_froglight[axis=y]")
SMOKE = b("campfire[facing=north,lit=true,signal_fire=true,waterlogged=false]")

# what the ground is made of, eight choices per zone
SURFACE = {
    ROAD: ["stone_bricks"] * 4 + ["andesite", "polished_andesite", "cobblestone", "stone_bricks"],
    WALK: ["smooth_stone"] * 6 + ["polished_andesite"] * 2,
    LOT: ["grass_block[snowy=false]"] * 8,
    PARK: ["grass_block[snowy=false]"] * 8,
    LEDGE: ["grass_block[snowy=false]"] * 5 + ["coarse_dirt", "stone", "andesite"],
    WALL: ["stone_bricks"] * 8,
    ALLEY: ["cobblestone"] * 4 + ["gravel", "andesite", "cobblestone", "mossy_cobblestone"],
    BUILT: ["stone"] * 8,
}


class Roof:
    def __init__(self, full, stairs):
        self.full = b(full)
        side = lambda facing, shape="straight": b(
            f"{stairs}[facing={facing},half=bottom,shape={shape},waterlogged=false]")
        self.north, self.south = side("south"), side("north")  # the sides, not the facing
        self.west, self.east = side("east"), side("west")
        self.nw, self.ne = side("south", "outer_left"), side("south", "outer_right")
        self.se, self.sw = side("north", "outer_left"), side("north", "outer_right")


SLATE = Roof("deepslate_tiles", "deepslate_tile_stairs")
TILE = Roof("bricks", "brick_stairs")
VERDIGRIS = Roof("waxed_oxidized_cut_copper", "waxed_oxidized_cut_copper_stairs")
BRIGHT = Roof("waxed_cut_copper", "waxed_cut_copper_stairs")
WOOD = Roof("dark_oak_planks", "dark_oak_stairs")

# wall, pillar, band between floors, floor, roofs, door
STYLES = {
    "crown": [
        (b("smooth_quartz"), BRASS, b("waxed_cut_copper"), b("polished_diorite"), (VERDIGRIS, BRIGHT), "dark_oak"),
        (b("deepslate_bricks"), BRASS, b("polished_deepslate"), b("polished_andesite"), (BRIGHT, SLATE), "dark_oak"),
        (b("bricks"), IRON, b("waxed_exposed_cut_copper"), b("spruce_planks"), (VERDIGRIS,), "spruce"),
        (b("light_gray_concrete"), COPPER, b("waxed_cut_copper"), b("polished_andesite"), (VERDIGRIS,), "spruce"),
    ],
    "market": [
        (b("bricks"), b("stone_bricks"), b("smooth_stone"), b("spruce_planks"), (SLATE, VERDIGRIS), "spruce"),
        (b("mud_bricks"), b("stripped_dark_oak_log[axis=y]"), b("dark_oak_planks"), b("oak_planks"), (TILE, SLATE), "dark_oak"),
        (b("smooth_sandstone"), b("bricks"), b("cut_sandstone"), b("oak_planks"), (TILE, VERDIGRIS), "oak"),
        (b("polished_andesite"), ANDESITE, b("bricks"), b("spruce_planks"), (SLATE,), "spruce"),
    ],
    "homes": [
        (b("white_terracotta"), b("stripped_dark_oak_log[axis=y]"), b("dark_oak_planks"), b("oak_planks"), (SLATE, TILE), "dark_oak"),
        (b("calcite"), b("spruce_log[axis=y]"), b("spruce_planks"), b("spruce_planks"), (TILE, WOOD), "spruce"),
        (b("yellow_terracotta"), b("stripped_spruce_log[axis=y]"), b("spruce_planks"), b("oak_planks"), (TILE, SLATE), "oak"),
        (b("bricks"), b("dark_oak_log[axis=y]"), b("stone_bricks"), b("spruce_planks"), (SLATE,), "dark_oak"),
    ],
    "works": [
        (b("bricks"), IRON, b("polished_deepslate"), b("polished_andesite"), (SLATE, VERDIGRIS), "spruce"),
        (b("deepslate_bricks"), ANDESITE, b("bricks"), b("polished_andesite"), (SLATE,), "dark_oak"),
        (b("mud_bricks"), COPPER, b("stone_bricks"), b("polished_andesite"), (BRIGHT, VERDIGRIS), "spruce"),
    ],
}
AWNINGS = [b(c + "_wool") for c in ("red", "blue", "green", "orange", "white")]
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
    def __init__(self, shards, seed):
        self.world = World()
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
        for name in ("plan", "lots", "island", "ground", "buildings", "gardens", "lamps",
                     "spire", "plaza", "wall", "gatehouses", "skyships"):
            started = time.time()
            getattr(self, name)()
            print(f"  {name}: {time.time() - started:.1f}s", flush=True)
        return self.world

    # street plan
    def plan(self):
        step, n = self.step, self.gates
        trig = [(math.cos(i * step / 2), math.sin(i * step / 2)) for i in range(2 * n)]
        half = [7 if self.is_major(i) else 4 for i in range(n)]
        bands = [r for r, _ in RINGS if r >= 160]
        parks = {(s, r) for s in range(2 * n) for r in bands if self.rnd.random() < 0.11}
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
                        if off <= 2.5:
                            zone = ROAD
                        elif off <= 4 and zone not in (ROAD, WATER):
                            zone = WALK
                        elif zone == LOT:
                            band = next((i for i in reversed(bands) if r > i), 0)
                            if (math.floor(turn * 2) % (2 * n), band) in parks:
                                zone = PARK
                row[x + EXTENT] = zone

    # pack buildings into the blocks between the streets
    def lots(self):
        self.plots = []
        rnd = self.rnd
        sizes = {"crown": (14, 22), "market": (9, 17), "homes": (7, 13), "works": (11, 26)}
        for z in range(-430, 430, 2):
            for x in range(-430, 430, 2):
                if self.zone(x, z) != LOT:
                    continue
                r = math.hypot(x, z)
                if r < 160:
                    kind = "crown"
                elif r < 250:
                    kind = "market"
                elif r < 340:
                    kind = "homes"
                else:
                    kind = "works" if rnd.random() < 0.55 else "homes"
                low, high = sizes[kind]
                w, d = rnd.randint(low, high), rnd.randint(low, high)
                while True:
                    want = bytes((LOT,)) * w
                    if all(self.zones[zz + EXTENT][x + EXTENT:x + EXTENT + w] == want for zz in range(z, z + d)):
                        break
                    w, d = w - 2, d - 2
                    if min(w, d) < 7:
                        w = 0
                        break
                if not w:
                    continue
                gap = 1 if kind == "market" else 2
                for zz in range(z - gap, z + d + gap):
                    row = self.zones[zz + EXTENT]
                    for xx in range(x - gap + EXTENT, x + w + gap + EXTENT):
                        if row[xx] == LOT:
                            row[xx] = ALLEY
                for zz in range(z, z + d):
                    self.zones[zz + EXTENT][x + EXTENT:x + EXTENT + w] = bytes((BUILT,)) * w
                self.plots.append((x, z, w, d, kind, self.street_side(x, z, w, d)))

    def street_side(self, x, z, w, d):
        """Side closest to a street, for the front door."""
        best = (99, "south")
        for side, px, pz, dx, dz in (("north", x + w // 2, z - 1, 0, -1), ("south", x + w // 2, z + d, 0, 1),
                                     ("west", x - 1, z + d // 2, -1, 0), ("east", x + w, z + d // 2, 1, 0)):
            for i in range(40):
                zone = self.zone(px + dx * i, pz + dz * i)
                if zone == BUILT:
                    break
                if zone in (ROAD, WALK):
                    best = min(best, (i, side))
                    break
        return best[1]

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
        table = {zone: [b(n) for n in names] for zone, names in SURFACE.items()}
        world, water, bed = self.world, b("water[level=0]"), b("stone_bricks")
        mosaic = [b("polished_andesite"), b("smooth_stone"), b("waxed_cut_copper"), b("polished_deepslate")]
        dirt = b("dirt")
        for z in range(-ISLAND, ISLAND + 1):
            row = self.zones[z + EXTENT]
            dice = self.rnd.randbytes(SIZE)
            for x in range(-ISLAND, ISLAND + 1):
                zone = row[x + EXTENT]
                if zone == VOID:
                    continue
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
                    else:
                        block = mosaic[(x // 3 + z // 3) & 1]
                else:
                    block = table[zone][dice[x] & 7]
                    if zone in (LOT, PARK, LEDGE):
                        world.set(x, GROUND - 1, z, dirt)
                world.set(x, GROUND, z, block)

    # buildings
    def buildings(self):
        rnd = self.rnd
        for x, z, w, d, kind, side in self.plots:
            style = rnd.choice(STYLES[kind])
            if kind == "crown":
                self.tower(x, z, w, d, style, side)
            elif kind == "market":
                self.house(x, z, w, d, rnd.randint(3, 5), style, side, awning=True)
            elif kind == "homes":
                self.house(x, z, w, d, rnd.randint(2, 3), style, side, chimney=rnd.random() < 0.6)
            elif rnd.random() < 0.2 and min(w, d) >= 11:
                self.gasholder(x, z, min(w, d), side)
            else:
                self.factory(x, z, w, d, style, side)

    def storey(self, x, z, w, d, y, height, style):
        """Walls, windows, floor and lights. y is the floor; the ceiling is not included."""
        wall, pillar, band, floor, _, _ = style
        fill = self.world.fill
        x1, z1 = x + w, z + d
        fill(x, y, z, x1, y + 1, z1, band)
        fill(x + 1, y, z + 1, x1 - 1, y + 1, z1 - 1, floor)
        top = y + height
        fill(x, y + 1, z, x1, top, z + 1, wall)
        fill(x, y + 1, z1 - 1, x1, top, z1, wall)
        fill(x, y + 1, z, x + 1, top, z1, wall)
        fill(x1 - 1, y + 1, z, x1, top, z1, wall)
        for length, along_x in ((w, True), (d, False)):
            bays = max(1, round((length - 1) / 4))
            marks = [round(i * (length - 1) / bays) for i in range(bays + 1)]
            for i, m in enumerate(marks):
                for far in (0, 1):
                    if along_x:
                        zz = z1 - 1 if far else z
                        fill(x + m, y + 1, zz, x + m + 1, top, zz + 1, pillar)
                        if i:
                            fill(x + marks[i - 1] + 2, y + 2, zz, x + m - 1, top - 1, zz + 1, GLASS)
                    else:
                        xx = x1 - 1 if far else x
                        fill(xx, y + 1, z + m, xx + 1, top, z + m + 1, pillar)
                        if i:
                            fill(xx, y + 2, z + marks[i - 1] + 2, xx + 1, top - 1, z + m - 1, GLASS)
        # A ladder up a central post; lanterns under the ceiling
        cx, cz = x + w // 2, z + d // 2
        self.world.column(cx, cz, y, top, pillar)
        self.world.column(cx, cz + 1, y if y > GROUND else y + 1, top, LADDER)
        for lx in {x + 2, x1 - 3}:
            for lz in {z + 2, z1 - 3}:
                self.world.set(lx, top - 1, lz, HANGING)

    def door(self, x, z, w, d, side, style):
        cx, cz = x + w // 2, z + d // 2
        px, pz = {"north": (cx, z), "south": (cx, z + d - 1), "west": (x, cz), "east": (x + w - 1, cz)}[side]
        facing = {"north": "south", "south": "north", "west": "east", "east": "west"}[side]
        along = (1, 0) if side in ("north", "south") else (0, 1)
        for off in (-1, 0, 1):
            self.world.column(px + along[0] * off, pz + along[1] * off, GROUND + 1, GROUND + 4, style[1])
        for half in ("lower", "upper"):
            self.world.set(px, GROUND + 1 + (half == "upper"), pz, b(
                f"{style[5]}_door[facing={facing},half={half},hinge=left,open=false,powered=false]"))
        return px, pz

    def gable(self, x, z, w, d, y, roof, wall):
        """Pitched roof above a ceiling at y, ridge along the longer side."""
        fill = self.world.fill
        x1, z1 = x + w, z + d
        if w <= d:
            for i in range(-1, (w + 1) // 2):
                lo, hi, h = x + i, x1 - 1 - i, y + 1 + i
                if i >= 0:
                    for zz in (z, z1 - 1):
                        fill(lo + 1, h, zz, hi, h + 1, zz + 1, wall)
                if lo == hi:
                    fill(lo, h, z - 1, lo + 1, h + 1, z1 + 1, roof.full)
                else:
                    fill(lo, h, z - 1, lo + 1, h + 1, z1 + 1, roof.west)
                    fill(hi, h, z - 1, hi + 1, h + 1, z1 + 1, roof.east)
        else:
            for i in range(-1, (d + 1) // 2):
                lo, hi, h = z + i, z1 - 1 - i, y + 1 + i
                if i >= 0:
                    for xx in (x, x1 - 1):
                        fill(xx, h, lo + 1, xx + 1, h + 1, hi, wall)
                if lo == hi:
                    fill(x - 1, h, lo, x1 + 1, h + 1, lo + 1, roof.full)
                else:
                    fill(x - 1, h, lo, x1 + 1, h + 1, lo + 1, roof.north)
                    fill(x - 1, h, hi, x1 + 1, h + 1, hi + 1, roof.south)

    def hip(self, x, z, w, d, y, roof):
        fill, put = self.world.fill, self.world.set
        for i in range((min(w, d) + 1) // 2):
            x0, x1, z0, z1, h = x + i, x + w - 1 - i, z + i, z + d - 1 - i, y + 1 + i
            if x0 >= x1 or z0 >= z1:
                fill(x0, h, z0, x1 + 1, h + 1, z1 + 1, roof.full)
                break
            fill(x0, h, z0, x1 + 1, h + 1, z0 + 1, roof.north)
            fill(x0, h, z1, x1 + 1, h + 1, z1 + 1, roof.south)
            fill(x0, h, z0, x0 + 1, h + 1, z1 + 1, roof.west)
            fill(x1, h, z0, x1 + 1, h + 1, z1 + 1, roof.east)
            put(x0, h, z0, roof.nw)
            put(x1, h, z0, roof.ne)
            put(x0, h, z1, roof.sw)
            put(x1, h, z1, roof.se)
        return y + 1 + (min(w, d) - 1) // 2

    def house(self, x, z, w, d, floors, style, side, awning=False, chimney=False):
        rnd, y = self.rnd, GROUND
        for i in range(floors):
            height = 5 if i == 0 else 4
            self.storey(x, z, w, d, y, height, style)
            y += height
        self.world.fill(x, y, z, x + w, y + 1, z + d, style[2])
        roof = rnd.choice(style[4])
        if rnd.random() < 0.7:
            self.gable(x, z, w, d, y, roof, style[0])
        else:
            self.hip(x, z, w, d, y, roof)
        if chimney:
            cx, cz = x + 1, z + 1
            self.world.column(cx, cz, y + 1, y + 2 + min(w, d) // 2, b("bricks"))
        px, pz = self.door(x, z, w, d, side, style)
        if awning:
            cloth = rnd.sample(AWNINGS, 2)
            dx, dz = {"north": (0, -1), "south": (0, 1), "west": (-1, 0), "east": (1, 0)}[side]
            along = w if dx == 0 else d
            for i in range(1, along - 1):
                ax, az = (x + i, pz + dz) if dx == 0 else (px + dx, z + i)
                if self.zone(ax, az) != ROAD:
                    self.world.set(ax, GROUND + 4, az, cloth[i // 2 % 2])

    def tower(self, x, z, w, d, style, side):
        rnd, y = self.rnd, GROUND
        floors = rnd.randint(8, 16)
        door = (x, z, w, d)
        while floors > 0 and min(w, d) >= 7:
            tier = max(3, floors // 2) if min(w, d) >= 11 else floors
            for _ in range(min(tier, floors)):
                height = 6 if y == GROUND else 4
                self.storey(x, z, w, d, y, height, style)
                y += height
            floors -= tier
            # terrace with a parapet, lit at the corners
            self.world.fill(x, y, z, x + w, y + 1, z + d, style[2])
            for x0, z0, x1, z1 in ((x, z, x + w, z + 1), (x, z + d - 1, x + w, z + d),
                                   (x, z, x + 1, z + d), (x + w - 1, z, x + w, z + d)):
                self.world.fill(x0, y + 1, z0, x1, y + 2, z1, style[1])
            for cx in (x, x + w - 1):
                for cz in (z, z + d - 1):
                    self.world.set(cx, y + 2, cz, LANTERN)
            if floors > 0 and min(w, d) - 4 >= 7:
                x, z, w, d = x + 2, z + 2, w - 4, d - 4
            else:
                break
        x, z, w, d = x + 1, z + 1, w - 2, d - 2
        roof = rnd.choice(style[4])
        top = self.hip(x, z, w, d, y, roof)
        cx, cz = x + w // 2, z + d // 2
        self.world.column(cx, cz, top, top + 4, roof.full)
        self.world.set(cx, top + 4, cz, ROD)
        self.door(*door, side, style)

    def factory(self, x, z, w, d, style, side):
        rnd, height = self.rnd, self.rnd.randint(7, 10)
        self.storey(x, z, w, d, GROUND, height, style)
        self.world.fill(x, GROUND + height, z, x + w, GROUND + height + 1, z + d, style[2])
        self.gable(x, z, w, d, GROUND + height, rnd.choice(style[4]), style[0])
        # machinery
        for _ in range(w * d // 40):
            mx, mz = rnd.randint(x + 2, x + w - 4), rnd.randint(z + 2, z + d - 4)
            if abs(mx - x - w // 2) > 3 and abs(mz - z - d // 2) > 3:
                self.world.fill(mx, GROUND + 1, mz, mx + 2, GROUND + rnd.randint(2, 4), mz + 2,
                                rnd.choice((ANDESITE, COPPER, BRASS, IRON)))
        if min(w, d) >= 10:
            top = GROUND + height + min(w, d) // 2 + rnd.randint(8, 18)
            brick = b("bricks")
            self.world.fill(x + 1, GROUND + 1, z + 1, x + 4, top, z + 4, brick)
            self.world.fill(x + 1, top - 3, z + 1, x + 4, top - 2, z + 4, b("polished_deepslate"))
            self.world.set(x + 2, top, z + 2, SMOKE)
            self.world.entity(x + 2, top, z + 2, "campfire", Items=[])
        self.door(x, z, w, d, side, style)

    def gasholder(self, x, z, size, side):
        """A round copper gas tank in an iron frame."""
        half = (size - 1) / 2
        height = self.rnd.randint(10, 16)
        skin = [b("waxed_cut_copper"), b("waxed_exposed_cut_copper"), IRON]
        for i in range(size):
            for j in range(size):
                r = math.hypot(i - half, j - half)
                if r <= half - 0.5:
                    top = height + int(3 * (1 - (r / half) ** 2))
                    for y in range(1, top):
                        self.world.set(x + i, GROUND + y, z + j, skin[2] if y % 5 == 0 else skin[y // 5 % 2])
        for i in (0, size - 1):
            for j in (0, size - 1):
                self.world.column(x + i, z + j, GROUND + 1, GROUND + height + 3, b("create:metal_girder"))
                self.world.set(x + i, GROUND + height + 3, z + j, LANTERN)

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
                if zone not in (LOT, PARK, LEDGE):
                    continue
                roll = rnd.random()
                if roll < (0.012 if zone == PARK else 0.02 if zone == LOT else 0.004):
                    clear = all(self.zone(x + i, z + j) == zone for i in (-1, 0, 1) for j in (-1, 0, 1))
                    if clear and all(abs(x - tx) + abs(z - tz) > 5 for tx, tz in trees[-60:]):
                        trees.append((x, z))
                elif roll < 0.16 and self.world.get(x, GROUND + 1, z) == AIR:
                    self.world.set(x, GROUND + 1, z, rnd.choice(FLOWERS))
        for x, z in trees:
            self.tree(x, z, self.zone(x, z) == PARK and rnd.random() < 0.5)

    def lamp(self, x, z):
        if self.zone(x, z) in (WALK, SQUARE, LEDGE) and self.world.get(x, GROUND + 1, z) == AIR:
            self.world.column(x, z, GROUND + 1, GROUND + 5, POST)
            self.world.set(x, GROUND + 5, z, LANTERN)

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
        quartz, trim, glass = b("smooth_quartz"), b("waxed_cut_copper"), GLASS
        tiers = [(GROUND, 128, 20), (128, 156, 15), (156, 190, 10), (190, 212, 6)]
        for bottom, top, radius in tiers:
            for x in range(-radius - 1, radius + 2):
                for z in range(-radius - 1, radius + 2):
                    r = math.hypot(x, z)
                    if r > radius + 1:
                        continue
                    world.set(x, bottom, z, trim if r > radius - 2 else b("polished_deepslate"))
                    world.set(x, top, z, trim if r > radius - 2 else b("polished_deepslate"))
                    if r > radius:  # parapet of the terrace
                        world.set(x, top + 1, z, BRASS)
                    if radius - 1.6 < r <= radius:
                        rib = int((math.atan2(x, -z) / (2 * math.pi) + 1 / 96) * 48) % 3 == 0
                        for y in range(bottom + 1, top):
                            band = (y - bottom) % 7 == 0
                            world.set(x, y, z, BRASS if rib else trim if band else quartz if (y - bottom) % 7 in (1, 6) else glass)
        for y in range(212, 250):  # copper cone
            radius = 7.5 * (1 - (y - 212) / 38)
            for x in range(-8, 9):
                for z in range(-8, 9):
                    if math.hypot(x, z) <= radius:
                        world.set(x, y, z, VERDIGRIS.full)
        world.set(0, 250, 0, ROD)
        # four portals at the foot
        for i in range(-3, 4):
            for j in range(13, 22):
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
                for x, z in ((-i, -16), (i, 16), (16, -i), (-16, i)):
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

    def plaza(self):
        world, n = self.world, self.gates
        for gate in range(n):
            a = gate * self.step
            half = 7 if self.is_major(gate) else 4
            x, z = self.at(a, PLAZA - 2, half + 1)
            world.set(x, GROUND + 1, z, BRASS)
            # rotation 0 reads from the south; turn it to face the spire
            world.sign(x, GROUND + 2, z, round((a * 180 / math.pi) / 22.5), ["", f"Gate {gate + 1}", "straight on"])
            # market stall between two avenues
            sx, sz = self.at(a + self.step / 2, 60)
            cloth = self.rnd.choice(AWNINGS)
            for i in (-2, 2):
                for j in (-2, 2):
                    world.column(sx + i, sz + j, GROUND + 1, GROUND + 4, POST)
            for i in range(-2, 3):
                world.fill(sx + i, GROUND + 4, sz - 2, sx + i + 1, GROUND + 5, sz + 3, cloth if i % 2 == 0 else AWNINGS[4])
            world.fill(sx - 1, GROUND + 1, sz - 1, sx + 2, GROUND + 2, sz, b("spruce_planks"))
            world.set(sx, GROUND + 3, sz, HANGING)
        for i in range(16):
            self.lamp(*self.at(math.pi * (2 * i + 1) / 16, 52))
        # the centre is where players arrive
        x, z = 0, 49
        world.set(x, GROUND + 1, z - 11, BRASS)
        world.sign(x, GROUND + 2, z - 11, 0, ["Aeronautics MMO", "Leave through a", "gate to enter", "the overworld"])

    # edge of the city
    def wall(self):
        world, brick, dark = self.world, b("stone_bricks"), b("polished_deepslate")
        top = GROUND + 16
        for z in range(-WALL_OUT, WALL_OUT + 1):
            for x in range(-WALL_OUT, WALL_OUT + 1):
                if self.zone(x, z) != WALL:
                    continue
                r = math.hypot(x, z)
                world.column(x, z, GROUND + 1, top, brick)
                world.set(x, top, z, dark)
                if r >= WALL_OUT - 1.5:
                    tooth = int((math.atan2(x, -z) + math.pi) * WALL_OUT / 2) & 1
                    world.column(x, z, top + 1, top + 2 + tooth, brick)
                elif r < WALL_IN + 1:
                    world.set(x, top + 1, z, b("stone_brick_slab[type=bottom,waterlogged=false]"))
        # towers between the gates, with a ladder to the battlements
        for i in range(self.gates * 2):
            a = (i + 0.5) * self.step / 2
            mx, mz = self.at(a, 438)
            for x, z, u, v in self.frame(a, 438, 9):
                r = math.hypot(x - mx, z - mz)
                if r > 8.5:
                    continue
                world.set(x, GROUND, z, dark)
                if r > 6.8:
                    world.column(x, z, GROUND + 1, top + 13, brick)
                    world.set(x, top + 13, z, dark)
                    world.column(x, z, top + 14, top + 15 + ((x + z) & 1), brick)
                else:
                    world.column(x, z, GROUND + 1, top + 12, AIR)
                    world.set(x, top, z, dark)
                    world.set(x, top + 12, z, dark)
                if (abs(v) <= 1.5 and u < 438 and r > 6) or (abs(u - 438) <= 1.5 and r > 6):
                    low = GROUND if abs(v) <= 1.5 else top
                    world.column(x, z, low + 1, low + 4, AIR)
            world.column(mx, mz, GROUND + 1, top + 12, dark)
            world.column(mx, mz + 1, GROUND + 1, top + 1, LADDER)
            for y in (GROUND + 15, top + 11):
                world.set(mx + 3, y, mz, HANGING)
                world.set(mx - 3, y, mz, HANGING)

    def gatehouses(self):
        world = self.world
        brick, dark, plank = b("stone_bricks"), b("polished_deepslate"), b("spruce_planks")
        edge = b("dark_oak_slab[type=bottom,waterlogged=false]")
        beam, gold = b("stripped_dark_oak_log[axis=y]"), b("waxed_cut_copper")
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
                world.set(x, GROUND, z, b("polished_andesite"))
                world.column(x, z, GROUND + 1, arch + 1, AIR)
                world.column(x, z, arch + 1, roof, BRASS if 12.5 < abs(v) and shell and (u < front + 1 or u >= back - 1) else brick)
                world.set(x, roof, z, dark)
                if shell:
                    world.set(x, GROUND + 15, z, gold)
                    world.column(x, z, roof + 1, roof + 2 + ((x + z) & 1), brick)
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
                world.set(x, GROUND, z, plank)
                if abs(v) > 4.5:
                    world.set(x, GROUND + 1, z, edge)
                if abs(v) <= 1.5:
                    world.column(x, z, GROUND - 2 - max(0, int((485 - u) / 2)), GROUND, beam)
            for u in range(back + 5, PIER_END, 13):
                for v in (-4, 4):
                    x, z = self.at(a, u, v)
                    world.set(x, GROUND, z, plank)
                    world.column(x, z, GROUND + 1, GROUND + 4, POST)
                    world.set(x, GROUND + 4, z, LANTERN)

    def airship(self, angle, radius, v0, deck, length, girth, colours):
        """An airship pointing away from the city, its deck at the given height."""
        world = self.world
        u0 = radius
        centre = deck + 9 + girth
        hull, rim = b("spruce_planks"), b("stripped_dark_oak_log[axis=y]")
        for x, z, u, v in self.frame(angle, radius, length + math.ceil(abs(v0)) + 4):
            u, v = u - u0, v - v0
            inside = 1 - (u / length) ** 2 - (v / girth) ** 2
            if inside > 0:
                h = int(girth * math.sqrt(inside))
                cloth = colours[int(u + length) // 7 % len(colours)]
                world.column(x, z, centre - h, centre + h + 1, cloth)
            # tail fins
            if -length - 3 <= u <= -length * 0.7:
                if abs(v) <= 0.8:
                    world.column(x, z, centre - girth, centre + girth + 1, colours[0])
                elif abs(v) <= girth:
                    world.set(x, centre, z, colours[0])
            # hull, pointed at the bow
            reach = length * 0.55
            if abs(u) <= reach:
                beam = 4.2 * (1 - max(0, u / reach) ** 3)
                if abs(v) <= beam:
                    depth = int(4 * (1 - (abs(v) / 5) ** 2) * (1 - (u / reach) ** 4))
                    world.column(x, z, deck - depth, deck + 1, hull)
                    if abs(v) > beam - 1 and not (abs(u) < 2):
                        world.set(x, deck + 1, z, rim)
                    if -reach + 3 < u < -2 and abs(v) <= 2.6:  # cabin
                        edge = abs(v) > 1.6 or u < -reach + 4 or u > -3
                        if edge:
                            world.column(x, z, deck + 1, deck + 4, GLASS)
                        world.set(x, deck + 4, z, rim)
        for u in (-length * 0.3, length * 0.3):
            for v in (-2, 2):
                x, z = self.at(angle, u0 + u, v0 + v)
                y = centre
                while y > deck and world.get(x, y, z) != AIR:
                    y -= 1
                world.column(x, z, deck + 2, y + 1, CHAIN)
        x, z = self.at(angle, u0 + length * 0.3, v0)
        world.set(x, deck + 1, z, LANTERN)

    def skyships(self):
        wool = lambda *names: [b(n + "_wool") for n in names]
        liveries = [wool("red", "white"), wool("blue", "white"), wool("green", "yellow"),
                    wool("orange", "white"), wool("cyan", "light_gray"), wool("black", "orange")]
        for gate in range(self.gates):
            self.airship(gate * self.step, 496, 10.5 if gate % 2 else -10.5, GROUND, 24, 8, liveries[gate % 6])
        for i in range(4):
            self.airship(math.pi * (i / 2 + 0.25), 190 + 45 * (i % 2), 0, 190 + 9 * i, 42, 13, liveries[(i * 2 + 1) % 6])


# --- entry point ------------------------------------------------------------

def set_aside(world):
    """Move a world that is not a city out of the way, but leave the pack's datapacks."""
    old = [n for n in os.listdir(world) if n != "datapacks"] if os.path.isdir(world) else []
    old = [n for n in old if n != "region.part"]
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
    args = parser.parse_args()
    if not 1 <= args.shards <= 24:
        parser.error("--shards must be between 1 and 24: the avenues would overlap")

    marker = os.path.join(args.world, "hub-city.json")
    if os.path.exists(marker):
        print("the city exists already")
        return
    started = time.time()
    city = City(args.shards, args.seed)
    print(f"building a city with {city.gates} gates for {args.shards} overworld shards")
    world = city.build()
    set_aside(args.world)
    part = os.path.join(args.world, "region.part")
    if os.path.isdir(part):
        for name in os.listdir(part):
            os.remove(os.path.join(part, name))
        os.rmdir(part)
    write_regions(world, part)
    os.rename(part, os.path.join(args.world, "region"))
    with open(marker + ".part", "w") as f:
        json.dump({"gates": city.gates, "limit": LIMIT, "fallY": FALL_Y, "warn": WALL_IN,
                   "spawn": [0.5, GROUND + 1, 49.5]}, f)
    os.rename(marker + ".part", marker)
    print(f"done in {time.time() - started:.0f}s: {len(city.plots)} buildings, "
          f"{len(world.chunks)} chunks, {len(STATES)} block states")


if __name__ == "__main__":
    main()
