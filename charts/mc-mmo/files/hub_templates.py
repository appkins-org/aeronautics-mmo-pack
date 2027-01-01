"""Read the buildings of the Integrated Villages mod, for hub-city.py.

The buildings are All Rights Reserved, so this repository holds none of them: they are
read from the mod's own jar, which the pack installs anyway. Standard library only.

A Piece is a building with everything that belongs to it (foundation, upper half, moored
airship), put together by its jigsaw blocks like the game does it, but always the same way.
"""
import functools
import gzip
import hashlib
import io
import json
import re
import struct
import time
import urllib.request
import zipfile

# Keep in step with mods/integrated-villages.pw.toml: building names may change between versions
JAR_URL = "https://cdn.modrinth.com/data/o1qh5qIF/versions/dEgwYC3Z/integrated_villages-1.4.0%2B1.21.1-neoforge.jar"
JAR_SHA512 = ("f58e5b86b12503b29aa24e2b75ba24fa00343ecbba116b9e2b19137b16d44969"
              "f9602c8ae97c3dc728c1b3fbd612f2db35d127fed7bd462f0c422385ca2fa50a")
MOD = "integrated_villages"


def fetch_jar(path=None):
    """The mod's jar, from a file or from Modrinth, as a ZipFile."""
    if path:
        with open(path, "rb") as f:
            data = f.read()
    else:
        for attempt in range(5):
            try:
                request = urllib.request.Request(JAR_URL, headers={"User-Agent": "hub-city"})
                with urllib.request.urlopen(request, timeout=60) as r:
                    data = r.read()
                break
            except OSError as e:
                print(f"download failed: {e}", flush=True)
                if attempt == 4:
                    raise
                time.sleep(5 * (attempt + 1))
    if hashlib.sha512(data).hexdigest() != JAR_SHA512:
        raise SystemExit("the Integrated Villages jar is not the expected version")
    return zipfile.ZipFile(io.BytesIO(data))


# --- NBT ----------------------------------------------------------------------

class Byte(int):
    pass


class Short(int):
    pass


class Int(int):
    pass


class Long(int):
    pass


class Float(float):
    pass


class Double(float):
    pass


class ByteArray(bytes):
    pass


class IntArray(list):
    pass


NUMBERS = {tag: (struct.Struct(fmt), kind) for tag, fmt, kind in (
    (1, ">b", Byte), (2, ">h", Short), (3, ">i", Int), (4, ">q", Long), (5, ">f", Float), (6, ">d", Double))}


def read_nbt(data):
    """Parse an uncompressed NBT file, keeping the type of every number."""
    at = 0

    def take(fmt):
        nonlocal at
        value = struct.unpack_from(fmt, data, at)[0]
        at += struct.calcsize(fmt)
        return value

    def raw(size):
        nonlocal at
        at += size
        return data[at - size:at]

    def text():
        return raw(take(">H")).decode("utf-8", "replace")

    def value(tag):
        nonlocal at
        if tag in NUMBERS:
            fmt, kind = NUMBERS[tag]
            at += fmt.size
            return kind(fmt.unpack_from(data, at - fmt.size)[0])
        if tag == 7:
            return ByteArray(raw(take(">i")))
        if tag == 8:
            return text()
        if tag == 9:
            inner = take(">b")
            return [value(inner) for _ in range(take(">i"))]
        if tag == 10:
            out = {}
            while True:
                inner = take(">b")
                if inner == 0:
                    return out
                name = text()
                out[name] = value(inner)
        if tag == 11:
            return IntArray(Int(take(">i")) for _ in range(take(">i")))
        if tag == 12:
            return bytes(raw(take(">i") * 8))
        raise ValueError(f"unknown NBT tag {tag}")

    take(">b")
    text()
    return value(10)


# --- turning things -------------------------------------------------------------

COMPASS = ["north", "east", "south", "west"]
RAILS = {frozenset(s.split("_")): s for s in
         ("north_south", "east_west", "south_east", "south_west", "north_west", "north_east")}


def turn_side(side, turns):
    return COMPASS[(COMPASS.index(side) + turns) % 4] if side in COMPASS else side


def turn_state(state, turns):
    """A block state after clockwise quarter turns."""
    name, _, props = state.partition("[")
    if not props or not turns:
        return state
    out = {}
    for prop in props[:-1].split(","):
        key, value = prop.split("=")
        if key == "rotation" and value.isdigit():
            value = str((int(value) + 4 * turns) % 16)
        elif key == "axis" and turns % 2:
            value = {"x": "z", "z": "x"}.get(value, value)
        elif value in COMPASS:
            value = turn_side(value, turns)
        elif key == "shape" and frozenset(value.split("_")) in RAILS:
            value = RAILS[frozenset(turn_side(s, turns) for s in value.split("_"))]
        elif key == "shape" and value.startswith("ascending_"):
            value = "ascending_" + turn_side(value[10:], turns)
        if turns % 2 and key in ("x", "z"):  # metal girders
            key = {"x": "z", "z": "x"}[key]
        out[turn_side(key, turns)] = value
    return f"{name}[{','.join(f'{k}={out[k]}' for k in sorted(out))}]"


class Turned(dict):
    """state -> turned state, each worked out once"""

    def __init__(self, turns):
        super().__init__()
        self.turns = turns

    def __missing__(self, state):
        self[state] = turn_state(state, self.turns)
        return self[state]


def turn_cell(x, z, turns):
    """A block position turned clockwise around the origin."""
    for _ in range(turns % 4):
        x, z = -z, x
    return x, z


def turn_point(x, z, turns):
    """Like turn_cell, for a point inside the block grid."""
    for _ in range(turns % 4):
        x, z = 1 - z, x
    return x, z


# --- what may go into the city --------------------------------------------------

# Mods of the pack whose blocks the buildings use. Anything else becomes air.
INSTALLED = {"minecraft", "create", "quark", "supplementaries", "amendments", "farmersdelight",
             "biomesoplenty", "regions_unexplored"}
# The mod puts these in for other mods, or takes them out
REPLACE = {
    "waystones:waystone": "minecraft:chiseled_stone_bricks",
    "minecraft:jigsaw": "minecraft:air",
    "minecraft:spawner": "minecraft:air",
    "minecraft:trial_spawner": "minecraft:air",
    "minecraft:structure_block": "minecraft:air",
    "minecraft:command_block": "minecraft:air",
    "minecraft:tnt": "minecraft:red_wool",
    "supplementaries:sign_post_wall": "minecraft:air",
    "quark:potted_grass": "minecraft:potted_fern",
    "minecraft:lava": "minecraft:magma_block",
}
# Job sites are marked with glazed terracotta
WORKSTATIONS = {
    "generic": "crafting_table", "librarian": "lectern[facing={f}]", "cleric": "brewing_stand",
    "mason": "stonecutter[facing={f}]", "blacksmith": "blast_furnace[facing={f}]",
    "cartographer": "cartography_table", "butcher": "smoker[facing={f}]",
    "leatherworker": "water_cauldron[level=3]", "fletcher": "fletching_table",
    "engineer": "smithing_table", "farmer": "composter", "shepherd": "loom[facing={f}]",
    "fisherman": "barrel[facing=up]", "toolsmith": "smithing_table",
    "weaponsmith": "grindstone[face=floor,facing={f}]",
}
# No supplementaries:hat_stand: Sponge throws an exception whenever one ticks
# Loot would refill a lobby's chests; the rest are positions and links from the author's world
DROP_TAGS = ("LootTable", "LootTableSeed", "loot_table", "loot_table_seed", "Network", "Source", "Speed",
             "Controller", "LastKnownPos", "x", "y", "z")
DECORATIONS = {"minecraft:item_frame", "minecraft:glow_item_frame", "quark:glass_frame", "minecraft:painting",
               "minecraft:armor_stand"}
# Halves of one building that the mod joins through a pool of their own
HALVES = {"airship_house2", "cartographer2", "leatherworker2", "fletcher2", "bonsai_top"}


def state_name(entry):
    props = entry.get("Properties")
    if not props:
        return entry["Name"]
    return f"{entry['Name']}[{','.join(f'{k}={props[k]}' for k in sorted(props))}]"


class Piece:
    """blocks: (x, y, z, state, block entity); y 0 is street level, the door is at the origin."""

    def __init__(self):
        self.blocks, self.entities, self.people = [], [], []
        self.door = None  # side of the front door


class Library:
    def __init__(self, jar):
        self.jar = jar
        self.names = [n[:-4].split("/structure/")[1] for n in sorted(jar.namelist())
                      if n.startswith(f"data/{MOD}/structure/") and n.endswith(".nbt")]
        self.jigsaws, self.rules, self.pieces = {}, {}, {}

    def json(self, path):
        return json.loads(self.jar.read(f"data/{MOD}/worldgen/{path}.json"))

    def theme_rules(self, theme):
        """What the mod itself swaps when it places a building: {block: (chance, new, otherwise)}."""
        if theme not in self.rules:
            rules = {}
            for p in self.json(f"processor_list/{theme}_processor")["processors"]:
                kind, block = p["processor_type"].split(":")[1], p.get("input_block")
                if kind == "integrated_block_replace_processor":
                    if p["required_mod"] in INSTALLED:
                        rules[block] = (p["probability"], p["output_block"], None)
                    elif "otherwise_block" in p:
                        rules[block] = (0, None, p["otherwise_block"])
                elif kind == "workstation_processor":
                    rules[block] = (1, "minecraft:" + WORKSTATIONS[p["workstation_type"]], None)
            self.rules[theme] = rules
        return self.rules[theme]

    @functools.lru_cache(maxsize=3)  # parsed files are large: a city needs over 100 of them
    def load(self, name):
        return read_nbt(gzip.decompress(self.jar.read(f"data/{MOD}/structure/{name}.nbt")))

    def joints(self, name):
        """Jigsaw blocks as (position, side, top, name, target, pool, final state)."""
        if name in self.jigsaws:
            return self.jigsaws[name]
        t = self.load(name)
        out = self.jigsaws[name] = []
        for block in t["blocks"]:
            entry = t["palette"][block["state"]]
            if entry["Name"] == "minecraft:jigsaw":
                side, top = entry["Properties"]["orientation"].split("_")
                j = block["nbt"]
                out.append((tuple(block["pos"]), side, top, j["name"], j["target"], j["pool"], j["final_state"]))
        return out

    def piece(self, name, door=None):
        """The whole building. door: name of the jigsaw to use as the entrance."""
        key = (name, door)
        if key not in self.pieces:
            self.pieces[key] = self.assemble(name, door)
        return self.pieces[key]

    def assemble(self, name, door):
        entrance = [j for j in self.joints(name) if j[1] in COMPASS and
                    (j[3].split(":")[1] == door if door else j[5] == "minecraft:empty")]
        piece = Piece()
        origin = (0, 0, 0)
        if entrance:
            (x, y, z), piece.door = entrance[0][:2]
            origin = (-x, (0 if door else 1) - y, -z)
        else:
            w, _, d = self.load(name)["size"]
            origin = (-(w // 2), 1, -(d // 2))
        self.add(piece, name, origin, 0, 0)
        return piece

    def add(self, piece, name, origin, turns, depth):
        t, rules = self.load(name), self.theme_rules(name.split("/")[0])
        finals = {j[0]: j[6] for j in self.joints(name)}
        ox, oy, oz = origin
        names = [state_name(e) for e in t["palette"]]
        turned = Turned(turns)
        for block in t["blocks"]:
            pos = tuple(block["pos"])
            state = finals.get(pos) if pos in finals else names[block["state"]]
            base = state.partition("[")[0]
            nbt = None if pos in finals else block.get("nbt")
            if base in rules:
                chance, new, otherwise = rules[base]
                # the same building always looks the same
                roll = (pos[0] * 7919 + pos[1] * 104729 + pos[2] * 1299709) % 1000 / 1000
                if new and roll < chance:
                    facing = re.search(r"facing=(\w+)", state)
                    state, nbt = new.replace("{f}", facing[1] if facing else "north"), None
                elif otherwise:
                    state, nbt = otherwise, None
                base = state.partition("[")[0]
            if base in REPLACE:
                lower = "half=upper" not in state
                state, nbt = REPLACE[base] if lower else "minecraft:air", None
                base = state.partition("[")[0]
            if base == "minecraft:structure_void":
                continue
            if base.split(":")[0] not in INSTALLED:
                state, nbt = "minecraft:air", None
            if state == "minecraft:air" and pos[1] + oy > 0:
                continue  # everything above the street is clear already
            x, z = turn_cell(pos[0], pos[2], turns)
            piece.blocks.append((x + ox, pos[1] + oy, z + oz, turned[state], self.clean(nbt)))
        for e in t.get("entities", []):
            if e["nbt"].get("id") in DECORATIONS:
                x, z = turn_point(e["pos"][0], e["pos"][2], turns)
                bx, bz = turn_cell(e["blockPos"][0], e["blockPos"][2], turns)
                piece.entities.append(((x + ox, e["pos"][1] + oy, z + oz),
                                       (bx + ox, e["blockPos"][1] + oy, bz + oz), turns, e["nbt"]))
        for pos, side, top, _, target, pool, _ in self.joints(name):
            x, z = turn_cell(pos[0], pos[2], turns)
            here = (x + ox, pos[1] + oy, z + oz)
            leaf = pool.split("/")[-1]
            if "villager" in leaf:
                piece.people.append((here[0], here[1] + 1, here[2], "guard" in leaf))
            elif (leaf.endswith("_bottom") or leaf in HALVES) and depth < 4:
                self.attach(piece, here, turn_side(side, turns), turn_side(top, turns), target, pool, depth)

    def attach(self, piece, here, side, top, target, pool, depth):
        try:
            elements = self.json(f"template_pool/{pool.split(':')[1]}")["elements"]
        except KeyError:  # a few pools the mod names do not exist
            return
        child = next((e["element"]["location"].split(":")[1] for e in elements if "location" in e["element"]), None)
        if child is None:
            return
        step = {"down": (0, -1, 0), "up": (0, 1, 0), "north": (0, 0, -1), "south": (0, 0, 1),
                "west": (-1, 0, 0), "east": (1, 0, 0)}[side]
        opposite = {"down": "up", "up": "down"}.get(side) or turn_side(side, 2)
        for pos, child_side, child_top, name, *_ in self.joints(child):
            if name != target:
                continue
            for turns in range(4):
                if turn_side(child_side, turns) == opposite and turn_side(child_top, turns) == top:
                    x, z = turn_cell(pos[0], pos[2], turns)
                    origin = (here[0] + step[0] - x, here[1] + step[1] - pos[1], here[2] + step[2] - z)
                    return self.add(piece, child, origin, turns, depth + 1)

    @staticmethod
    def clean(nbt):
        if not nbt:
            return None
        if nbt.get("id") == "create:fluid_tank":  # finds its neighbours again
            return {"id": nbt["id"], "Uninitialized": Byte(1)}
        return {k: v for k, v in nbt.items() if k not in DROP_TAGS}


def turned_entity(nbt, turns):
    """An entity's own data after clockwise quarter turns. Position is the caller's business."""
    out = {k: v for k, v in nbt.items() if k not in ("UUID", "Pos", "TileX", "TileY", "TileZ", "block_pos")}
    rotation = nbt.get("Rotation", [0.0, 0.0])
    out["Rotation"] = [Float((rotation[0] + 90 * turns) % 360), Float(rotation[1])]
    if "Facing" in nbt:  # item frames: down, up, north, south, west, east
        sides = ["down", "up", "north", "south", "west", "east"]
        out["Facing"] = Byte(sides.index(turn_side(sides[nbt["Facing"] % 6], turns)))
    if "facing" in nbt:  # paintings: south, west, north, east
        out["facing"] = Byte((nbt["facing"] + turns) % 4)
    # visitors cannot empty or topple them
    out["Invulnerable"] = Byte(1)
    if nbt["id"] == "minecraft:armor_stand":
        out["DisabledSlots"] = Int(4144959)
    elif "frame" in nbt["id"]:
        out["Fixed"] = Byte(1)
    return out
