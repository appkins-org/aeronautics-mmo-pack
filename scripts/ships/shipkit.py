"""Ship building kit: hulls, rigs, living quarters, checks and NBT export.

Axes: +x is the bow, +y is up, +z is starboard; the centreline is z=0.
"""
import gzip
import math
import struct
from collections import deque

LOGS = ("_log", "_wood")
DIRS6 = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))
# Blocks a crew member can stand inside.
PASS = ("lever", "carpet", "ladder", "_door", "pressure_plate", "wheat", "carrots", "potatoes")
# Blocks that do not stop light and do not wall in the hold.
THIN = PASS + ("fence", "trapdoor", "pane", "lantern", "chain", "_sail", "rod", "wind_vane",
               "steering_wheel", "head", "campfire", "bars", "button", "create:shaft", "anchor",
               "cauldron", "brewing_stand", "lectern", "_slab", "_stairs", "_bed", "rope_", "glass",
               "hand_crank", "cannon", "stonecutter", "grindstone", "anvil", "bell", "flower_pot", "potted", "lever")
LIGHT = {"minecraft:lantern": 15, "minecraft:soul_lantern": 10, "minecraft:sea_lantern": 15,
         "minecraft:campfire": 15, "minecraft:ochre_froglight": 15}

# MineColonies meals: id -> tier. A level 5 home asks for 5 different foods and tier 3 meals.
MEALS = {"hand_pie": 3, "stew_trencher": 3, "fish_dinner": 3, "lamb_stew": 3, "eggplant_dolma": 3,
         "fish_n_chips": 2, "baked_salmon": 2, "pottage": 2, "veggie_soup": 2, "kimchi": 2}
CURES = [("minecraft:carrot", 16), ("minecraft:potato", 16), ("minecraft:honey_bottle", 8),
         ("minecraft:golden_apple", 4), ("minecraft:poppy", 8), ("minecraft:dandelion", 8),
         ("minecraft:kelp", 16)]


def is_any(name, keys):
    return any(k in name for k in keys)


class Ship:
    def __init__(self, name, crew, length, half, deck, pal, xt=3, bow=0.42, rake=3, days=7, rail=2, ribs=5):
        self.name, self.crew, self.length, self.half, self.deck = name, crew, length, half, deck
        self.pal, self.xt, self.bow, self.rake, self.days = pal, xt, bow, rake, days
        self.rail, self.ribs, self.fore = rail, ribs, None
        self.castle_end = -1
        self.b = {}
        self.rooms = []
        self.beds = []       # (foot cell, label)
        self.stations = []   # (cell, label) that crew must reach
        self.meals = {}
        self.cures = False
        self.seats = 0
        self.guns = []
        self.helm = None
        self._hull()

    # ---- primitives
    def set(self, x, y, z, name, nbt=None, **props):
        if ":" not in name:
            name = "minecraft:" + name
        self.b[(x, y, z)] = (name, {k: str(v).lower() for k, v in props.items()}, nbt)

    def clear(self, x, y, z):
        self.b.pop((x, y, z), None)

    def get(self, x, y, z):
        return self.b.get((x, y, z), ("minecraft:air", {}, None))[0]

    # ---- hull
    def hb(self, x, y):
        """Half beam at a station, or -1 outside the hull.

        Rounded bilge, raked stem, a narrow run aft under water and a counter that
        overhangs the rudder.
        """
        d = self.deck
        y = min(y, d)
        up = y / d
        end = self.length - 1 - self.rake * (1 - up) ** 1.3
        if x < 0 or x > end or (x < self.xt and y < d - 1):
            return -1
        section = (0.34, 0.68, 0.9) if d < 8 else (0.3, 0.6, 0.8, 0.93)
        f = section[y] if y < len(section) else 1.0
        start = self.xt + (end - self.xt) * (1 - self.bow)
        if x > start:
            u = (x - start) / (end - start + 0.6)
            f *= up * math.sqrt(1 - u * u) + (1 - up) * (1 - u ** 1.7)
        high = 0.74 + 0.26 * min(1, x / 8)
        low = 0.34 + 0.66 * math.sin(max(0, min(1, (x - self.xt) / 9)) * math.pi / 2)
        k = min(1, y / max(1, d - 3))
        return int(round(self.half * min(f, low + (high - low) * k)))

    def solid(self, x, y, z):
        return 0 <= y <= self.deck and abs(z) <= self.hb(x, y)

    def _hull(self):
        p = self.pal
        for x in range(self.length + 1):
            for y in range(self.deck + 1):
                for z in range(-self.half, self.half + 1):
                    if not self.solid(x, y, z):
                        continue
                    shell = y <= 1 or any(not self.solid(x + a, y, z + c)
                                          for a in (-1, 0, 1) for c in (-1, 0, 1)) or not self.solid(x, y - 1, z)
                    if y == self.deck and not shell:
                        self.set(x, y, z, p["deck"])
                    elif y == self.deck:
                        self.set(x, y, z, p["trim"])
                    elif shell:
                        n = p["keel"] if y <= 1 else p["low"] if y <= 3 else p["wale"] if y == self.deck - 2 else p["hull"]
                        self.set(x, y, z, n)
        for x in range(self.length + 1):   # bulwark
            h = self.hb(x, self.deck)
            for z in range(-h, h + 1):
                if h >= 0 and any(not self.solid(x + a, self.deck, z + c) for a in (-1, 0, 1) for c in (-1, 0, 1)):
                    for k in range(self.rail):
                        self.set(x, self.deck + 1 + k, z, p["hull"])

    def ballast(self, x0, x1, layers=1):
        """Raw iron low in the stern: wind in the sails pushes the bow down."""
        for c in [c for c in self.b if c[1] < layers and x0 <= c[0] <= x1 and self.hb(c[0], c[1]) >= abs(c[2])]:
            self.set(*c, "raw_iron_block")

    def floor(self, y):
        """Lay a deck inside the hull at height y."""
        for x in range(self.xt + 1, self.length):
            for z in range(-self.half, self.half + 1):
                if self.solid(x, y, z) and (x, y, z) not in self.b:
                    self.set(x, y, z, self.pal["deck"])

    def w(self, x, f):
        """Free half width of the room with its floor at f."""
        w = -1
        while all(self.solid(x, f + k, w + 1) and not (self.get(x, f + k, w + 1) in
                  ["minecraft:" + self.pal[q] for q in ("hull", "low", "wale", "trim", "keel")]) for k in (1, 2, 3)) or \
                (f >= self.deck and w + 1 < self.hb(x, self.deck)):
            w += 1
            if w > self.half:
                break
        return w

    def bulkhead(self, x, f, door=(0,)):
        for z in range(-self.half, self.half + 1):
            for k in (1, 2, 3):
                inside = abs(z) < self.hb(x, self.deck) if f >= self.deck else self.solid(x, f + k, z)
                if inside and (x, f + k, z) not in self.b and not (z in door and k < 3):
                    self.set(x, f + k, z, self.pal["bulk"])

    def room(self, name, x0, x1, f):
        self.rooms.append((name, x0, x1, f))
        for x in range(x0 + 1, x1 + 1, 4):
            if (x, f + 3, 0) not in self.b and (x, f + 4, 0) in self.b:
                self.set(x, f + 3, 0, "lantern", hanging=True, waterlogged=False)

    # ---- furniture
    def line(self, side, x0, f, items, depth=0):
        """Stand columns of blocks along a side; each item is a block or a stack of blocks."""
        for i, stack in enumerate(items):
            x = x0 + i
            w = self.w(x, f) - depth
            if stack is None:
                continue
            if w < 2:
                raise ValueError(f"{self.name}: no room at x={x} floor={f} for {stack}")
            for k, it in enumerate(stack if isinstance(stack, list) else [stack]):
                if it is None:
                    continue
                name, props, nbt = it if isinstance(it, tuple) else (it, {}, None)
                if props.get("facing") == "in":
                    props = dict(props, facing="north" if side > 0 else "south")
                self.set(x, f + 1 + k, side * w, name, nbt, **props)
            self.stations.append(((x, f + 1, side * w), str(name)))

    def barrel(self, *items):
        nbt = {"id": "minecraft:barrel", "Items": [
            {"Slot": ("b", i), "id": n, "count": c} for i, (n, c) in enumerate(items)]}
        return ("barrel", {"facing": "up", "open": False}, nbt)

    def pantry(self, side, x0, f, n):
        """n columns of food barrels; stocks crew x 3 meals x days across the whole ship once."""
        need = self.crew * 3 * self.days
        menu = list(MEALS)[:max(6, min(10, n * 2))]
        each = math.ceil(need / len(menu))
        for m in menu:
            self.meals[m] = self.meals.get(m, 0) + each
        cols = []
        for i in range(n):
            mine = menu[i::n]
            cols.append([self.barrel(*[("minecolonies:" + m, each) for m in mine][:27]),
                         self.barrel(("minecraft:dried_kelp", 32), ("minecraft:salmon", 16), ("minecraft:wheat", 32))])
        self.line(side, x0, f, cols)

    def bunks(self, side, x0, f, n, color, label="bunk", upper=True):
        """Berths with a sea chest each: two sleepers in two blocks of ship."""
        x, left = x0, n
        while left > 0:
            w = self.w(x, f)
            if w < 3:
                raise ValueError(f"{self.name}: no room for bunks at x={x} floor={f}")
            face = "south" if side > 0 else "north"
            for k in ((1, 3) if upper and left > 1 else (1,)):
                self.set(x, f + k, side * (w - 1), color + "_bed", facing=face, part="foot", occupied=False)
                self.set(x, f + k, side * w, color + "_bed", facing=face, part="head", occupied=False)
                self.beds.append(((x, f + 1, side * (w - 1)), label))
                left -= 1
            chest = self.barrel(("minecraft:leather_boots", 1), ("minecraft:bread", 4))
            self.line(side, x + 1, f, [[chest, chest, ("lantern", dict(hanging=False, waterlogged=False), None)]])
            x += 2
        return x

    def mess(self, side, x0, f):
        """A table with benches both sides, three blocks long."""
        w = min(self.w(x, f) for x in (x0, x0 + 1, x0 + 2))
        for z in range(2, w + 1):
            self.set(x0, f + 1, side * z, self.pal["wood"] + "_stairs", facing="west", half="bottom", shape="straight", waterlogged=False)
            self.set(x0 + 1, f + 1, side * z, self.pal["wood"] + "_slab", type="top", waterlogged=False)
            self.set(x0 + 2, f + 1, side * z, self.pal["wood"] + "_stairs", facing="east", half="bottom", shape="straight", waterlogged=False)
            self.seats += 2
        self.stations.append(((x0 + 1, f + 1, side * 2), "mess table"))

    def companion(self, x0, f, side, direction=1, z0=2):
        """Two-wide stairs from floor f to the deck four above, with an open hatch."""
        for k in range(4):
            x = x0 + k * direction
            for z in (z0, z0 + 1):
                for y in range(f + 1, f + 8):
                    if y > f + 1 + k and (y <= f + 4):
                        self.clear(x, y, side * z)
                for y in range(f + 1, f + 1 + k):
                    self.set(x, y, side * z, self.pal["bulk"])
                self.set(x, f + 1 + k, side * z, self.pal["wood"] + "_stairs",
                         facing="east" if direction > 0 else "west", half="bottom", shape="straight", waterlogged=False)

    def castle(self, x0, x1, doors=(2, -2), window="glass_pane"):
        """Raised cabin on deck from the stern to x1, with a walkable railed roof and stairs."""
        d, p = self.deck, self.pal
        self.castle_end = x1
        for x in range(x0, x1 + 1):
            h = self.hb(x, d)
            for z in range(-h, h + 1):
                edge = abs(z) == h or x in (x0, x1) or (abs(z) > self.hb(x - 1, d) if x else False)
                for k in (1, 2, 3):
                    if edge:
                        self.set(x, d + k, z, p["hull"])
                self.set(x, d + 4, z, p["trim"] if edge else p["deck"])
                if x == x0:
                    self.set(x, d + 5, z, p["trim"])
                    if abs(z) <= 2:
                        self.set(x, d + 6, z, p["trim"])
                elif edge and (x != x1 or abs(z) < h - 2):
                    self.set(x, d + 5, z, p["wood"] + "_fence")
                    if x % 4 == 0 and abs(z) == h:
                        self.set(x, d + 6, z, "lantern", hanging=False, waterlogged=False)
            if x % 3 == 0 and x not in (x0, x1):
                for s in (1, -1):
                    self.set(x, d + 2, s * h, window)
        h = self.hb(x0, d)
        for z in range(-h + 1, h):
            if z % 2:
                self.set(x0, d + 2, z, window)
        for z in doors:
            for k in (1, 2):
                self.clear(x1, d + k, z)
        h = self.hb(x1, d)
        for s in (1, -1):
            for k in range(4):
                for z in (h - 2, h - 1):
                    self.set(x1 + 4 - k, d + 1 + k, s * z, p["wood"] + "_stairs", facing="west", half="bottom", shape="straight", waterlogged=False)
                    for j in range(1, k + 1):
                        self.set(x1 + 4 - k, d + j, s * z, p["bulk"])

    def steering(self, roof):
        """Wheel, rudder post and rudder. The post runs down through the counter, outside the hold."""
        d = self.deck
        self.set(1, roof + 1, 0, "simulated:steering_wheel", facing="east", on_floor=True, waterlogged=False)
        for y in range(4, roof + 1):
            if y < d - 1:
                self.set(1, y, 0, "create:shaft", axis="y", waterlogged=False)
            else:
                self.set(1, y, 0, "create:andesite_encased_shaft", axis="y")
        self.set(1, 3, 0, "simulated:swivel_bearing", facing="down", assembled=False, powered=False)
        for y in range(0, 3):
            self.set(0, y, 0, "create_high_seas:rudder", axis="z", waterlogged=False)
            # The chassis grips the blade, so the rudder turns as one piece without super glue.
            self.set(1, y, 0, "create:radial_chassis", {"id": "create:chassis", "ScrollValue": 1}, axis="y",
                     sticky_west=True, sticky_east=False, sticky_north=False, sticky_south=False)
        self.helm = (2, roof + 1, 0)
        self.stations.append(((1, roof + 1, 0), "helm"))

    def forecastle(self, x0):
        """Fore deck one step up, with a broad stair across it."""
        d, p = self.deck, self.pal
        self.fore = x0
        for x in range(x0, self.length + 1):
            h = self.hb(x, d)
            for z in range(-h, h + 1):
                if (x, d + 1, z) not in self.b:
                    if x == x0:
                        self.set(x, d + 1, z, p["wood"] + "_stairs", facing="east", half="bottom", shape="straight", waterlogged=False)
                    else:
                        self.set(x, d + 1, z, p["deck"])
                elif x > x0 and self.get(x, d + 1, z) == "minecraft:" + p["hull"]:
                    self.set(x, d + 1 + self.rail, z, p["hull"])

    # ---- rig
    def mast(self, x, top, nest=None, base=2):
        log = self.pal["mast"]
        for y in range(base, top + 1):
            self.set(x, y, 0, log, axis="y")
        for y in (top + 1, top + 2):
            self.set(x, y, 0, self.pal["wood"] + "_fence")
        self.set(x, top + 3, 0, "create_high_seas:wind_vane")
        for a, c in ((1, 2), (2, 2), (2, 1), (3, 1), (4, 1)):   # pennant
            self.set(x - a, top + c, 0, self.pal["flag"])
        start = self.deck + 1
        while self.get(x - 1, start, 0) != "minecraft:air" or self.get(x - 1, start + 3, 0) == "minecraft:" + self.pal["deck"]:
            start += 1
        if nest:
            for y in range(start, nest + 1):
                self.set(x - 1, y, 0, "ladder", facing="west", waterlogged=False)
            for a in range(-2, 3):
                for c in range(-2, 3):
                    if (a, c) in ((0, 0), (-1, 0)) or abs(a) == abs(c) == 2:
                        continue
                    if max(abs(a), abs(c)) == 2:
                        face = ("west" if a > 0 else "east") if abs(a) == 2 else ("north" if c > 0 else "south")
                        self.set(x + a, nest, c, self.pal["wood"] + "_stairs", facing=face, half="top", shape="straight", waterlogged=False)
                    else:
                        self.set(x + a, nest, c, self.pal["deck"])
                    if max(abs(a), abs(c)) == 2:
                        self.set(x + a, nest + 1, c, self.pal["wood"] + "_fence")
            self.set(x + 1, nest + 1, 1, "lantern", hanging=False, waterlogged=False)
            self.stations.append(((x + 1, nest + 1, 0), "crow's nest"))

    def square(self, xm, y0, y1, w0, w1, color, foot=None, arch=2, emblem=None):
        """Square sail carried forward of the mast, hung from one yard. The foot is cut in an arch.

        One flat panel: High Seas draws it as cloth bellying out by up to 2.6 blocks.
        """
        cells = {}
        for y in range(y0, y1 + 1):
            w = int(round(w0 + (w1 - w0) * ((y - y0) / (y1 - y0)) ** 1.3))
            for z in range(-w, w + 1):
                if y < y0 + round(arch * (1 - (z / (w0 + 0.01)) ** 2)):
                    continue
                c = foot if foot and y < y0 + arch + 2 else color
                if emblem:
                    r, q = (y0 + y1 + arch) // 2 + len(emblem) // 2 - y, z + len(emblem[0]) // 2
                    if 0 <= r < len(emblem) and 0 <= q < len(emblem[0]) and emblem[r][q] != ".":
                        c = {"#": "black", "o": "white", "g": "yellow", "r": "red", "p": "purple"}[emblem[r][q]]
                cells[(y, z)] = c
        for (y, z), c in cells.items():
            corner = "none"
            if (y + 1, z) not in cells and y < y1 and ((y, z + 1) not in cells) != ((y, z - 1) not in cells):
                corner = "upper_positive" if z > 0 else "upper_negative"
            self.sail(xm + 1, y, z, c, "x", corner)
        for z in range(-w1 - 1, w1 + 2):
            if z:
                self.set(xm, y1, z, self.pal["mast"], axis="z")

    def shrouds(self, xm, nest):
        """Rigging from the rail up to the crow's nest, on both sides, clear of the sails."""
        for s in (1, -1):
            for x in (xm - 1, xm - 2):
                h, y = self.hb(x, self.deck), self.deck + self.rail + 1
                n = h - 1
                for i, z in enumerate(range(h, 1, -1)):
                    top = y + round((nest - 1 - y) * (i + 1) / n)
                    for v in range(y + round((nest - 1 - y) * i / n), top + 1):
                        if (x, v, s * z) not in self.b:
                            self.set(x, v, s * z, self.pal["wood"] + "_fence")

    def sail(self, x, y, z, color, axis, corner="none"):
        if (x, y, z) in self.b:
            raise ValueError(f"{self.name}: sail hits {self.b[(x, y, z)][0]} at {(x, y, z)}")
        self.set(x, y, z, f"create_high_seas:{color}_sail", axis=axis, corner=corner)

    def lug(self, xm, x0, x1, y0, h_aft, h_fore, colors, batten, plane=1, bands=5):
        """Junk sail beside the mast: a fan of battened panels with its peak aft and a spar along the head.

        Neighbouring masts carry theirs on opposite sides, so the sails can overlap.
        """
        n = x1 - x0
        prev = None
        for x in range(x0, x1 + 1):
            t = (x - x0) / n
            top = round(h_fore + (h_aft - h_fore) * (1 - t) ** 1.5)
            for y in range(0, top + 1):
                band = y * bands // (top + 1)
                edge = y == 0 or (y + 1) * bands // (top + 1) != band
                self.sail(x, y0 + y, plane, batten if edge else colors[band % len(colors)], "z")
            for y in range(top + 1, max(top, prev if prev is not None else top) + 2):   # unbroken spar
                self.set(x, y0 + y, plane, self.pal["mast"], axis="x")
            prev = top
            if x not in (xm, xm - 1) and (x, y0, 0) not in self.b:
                self.set(x, y0, 0, self.pal["mast"], axis="x")

    def lateen(self, xm, x0, x1, y0, height, colors, lead=1, emblem=None):
        """Triangular fore-and-aft sail beside the mast; the long edge slopes down towards the bow or stern."""
        n = x1 - x0
        for x in range(x0, x1 + 1):
            t = (x - x0) / n if lead > 0 else (x1 - x) / n
            top = int(round(height * t))
            for y in range(0, top + 1):
                c = colors[y // 4 % len(colors)]
                if emblem:
                    ex, ey = (x1 - 2 - len(emblem[0]) if lead > 0 else x0 + 2), 4
                    q, r = x - ex, len(emblem) - 1 - (y - ey)
                    if 0 <= r < len(emblem) and 0 <= q < len(emblem[0]) and emblem[r][q] != ".":
                        c = {"#": "black", "o": "white", "g": "yellow", "r": "red"}[emblem[r][q]]
                step = height / n
                corner = "none"
                if y == top and abs(step - 1) < 0.01:
                    corner = "upper_negative" if lead > 0 else "upper_positive"
                self.sail(x, y0 + y, 1, c, "z", corner)
            far = x + (1 if lead > 0 else -1)
            nt = (far - x0) / n if lead > 0 else (x1 - far) / n
            for y in range(top + 1, int(round(height * min(1, nt))) + 2):
                self.set(x, y0 + y, 1, self.pal["mast"], axis="x")
            if x not in (xm, xm - 1):
                self.set(x, y0, 0, self.pal["mast"], axis="x")

    def jib(self, x0, y0, n, color):
        """Headsail on the centreline: n wide and n high, sloping down to the bowsprit."""
        for i in range(n):
            for y in range(0, n - i):
                self.sail(x0 + i, y0 + y, 0, color, "z", "upper_positive" if y == n - 1 - i else "none")
            self.set(x0 + i, y0 + n - i, 0, self.pal["wood"] + "_fence")   # the stay it is laced to
            if i:
                self.set(x0 + i, y0 + n - i + 1, 0, self.pal["wood"] + "_fence")
        for x in (x0, x0 + n - 1):   # sheet and tack: without them the sail drifts off on its own
            y = y0 - 1
            while (x, y, 0) not in self.b:
                self.set(x, y, 0, "chain", axis="y", waterlogged=False)
                y -= 1
                if y < self.deck:
                    raise ValueError(f"{self.name}: jib corner at x={x} has nothing below it")

    def bowsprit(self, n, rise=3):
        x, y = self.length - 2, self.deck + (3 if self.fore else 2)
        for i in range(n):
            self.set(x + i, y + i // rise, 0, self.pal["mast"], axis="x")
            if i and i % rise == 0:
                self.set(x + i, y + i // rise - 1, 0, self.pal["mast"], axis="x")
        self.set(x + n - 1, y + (n - 1) // rise - 1, 0, "lantern", hanging=True, waterlogged=False)
        return x + n - 1, y + (n - 1) // rise

    def bows(self, block, horns=None):
        """Figurehead under the bowsprit."""
        d = self.deck
        x = max(x for x in range(self.length + 1) if self.hb(x, d - 1) >= 0)
        for c in ((1, -2), (1, -1), (2, -1), (2, 0), (3, 0)):
            self.set(x + c[0], d + c[1], 0, block)
        if horns:
            for z in (-1, 1):
                self.set(x + 2, d, z, horns)
                self.set(x + 2, d + 1, z, horns)

    # ---- deck gear
    def gun(self, x, side, f=None, length=4):
        f = self.deck if f is None else f
        h = self.hb(x, f if f < self.deck else self.deck)
        face = "south" if side > 0 else "north"
        parts = ["cast_iron_cannon_end", "cast_iron_cannon_chamber"] + ["cast_iron_cannon_barrel"] * (length - 2)
        off = 1
        back = {"south": "north", "north": "south"}[face]
        for i, part in enumerate(parts):
            z = h - length + 1 + i + off
            joints = ([back] if i else []) + ([face] if i < length - 1 else [])
            self.set(x, f + 2, side * z, "createbigcannons:" + part, facing=face,
                     nbt={"id": "createbigcannons:cannon", "Connections": joints, "Welds": [], "Facing": face})
        z = side * (h - length + 1 + off)   # fixed mount: a carriage would roll about on a moving deck
        self.set(x, f + 1, z, "createbigcannons:fixed_cannon_mount", facing="up", rotation=face, assembly_powered=False, fire_powered=False)
        out = 1 if side > 0 else -1
        self.set(x, f + 1, z + out, "lever", face="wall", facing=face, powered=False)   # outboard: run out the gun
        self.set(x, f + 1, z - out, "lever", face="wall", facing=back, powered=False)   # inboard: fire
        self.set(x, f + 3, side * (h + 1), self.pal["wood"] + "_trapdoor", facing=face, half="top", open=False, powered=False, waterlogged=False)
        self.guns.append((x, side, f))
        self.stations.append(((x, f + 1, side * (h - length + 1)), "gun"))

    def planter(self, side, x0, y, n, crop):
        """Raised bed along the rail; one covered water block keeps it wet and cannot leak."""
        mid = x0 + n // 2
        z = min(self.hb(x, self.deck) for x in range(x0 - 1, x0 + n + 1)) - 1
        for x in range(x0, x0 + n):
            if x == mid:
                self.set(x, y + 1, side * z, "water", level=0)
                self.set(x, y + 2, side * z, self.pal["wood"] + "_slab", type="bottom", waterlogged=False)
            else:
                self.set(x, y + 1, side * z, "farmland", moisture=7)
                self.set(x, y + 2, side * z, crop, age=7)
            self.set(x, y + 1, side * (z - 1), self.pal["bulk"])
            for o in range(z + 1, self.hb(x, self.deck) + 1):
                self.set(x, y + 1, side * o, self.pal["hull"])
        for x in (x0 - 1, x0 + n):
            self.set(x, y + 1, side * z, self.pal["bulk"])
        self.stations.append(((mid, y + 1, side * (z - 1)), "garden"))

    def pen(self, side, x0, n):
        """Hen coop against the bulwark."""
        d, fence = self.deck, self.pal["wood"] + "_fence"
        h = min(self.hb(x, d) for x in range(x0, x0 + n + 1))
        for x in range(x0, x0 + n + 1):
            for z in range(h - 3, h):
                if x in (x0, x0 + n) or z == h - 3:
                    self.set(x, d + 1, side * z, fence)
        self.set(x0 + 1, d + 1, side * (h - 3), self.pal["wood"] + "_fence_gate", facing="south", open=False, powered=False, in_wall=False)
        self.set(x0 + n - 1, d + 1, side * (h - 1), "hay_block", axis="y")
        self.stations.append(((x0 + 1, d + 1, side * (h - 3)), "hen coop"))

    def galley(self, side, x0, f):
        fuel = self.barrel(("minecraft:charcoal", 64), ("minecraft:bowl", 32))
        lit = dict(facing="in", lit=False)
        self.line(side, x0, f, [("smoker", lit, None), ("furnace", lit, None), "crafting_table",
                                ("water_cauldron", {"level": 3}, None), [fuel, fuel]])
        for x in range(x0, x0 + 5):
            for z in range(1, self.w(x, f) + 2):
                if self.get(x, f, side * z) == "minecraft:" + self.pal["deck"] or f == 1:
                    self.set(x, f, side * z, "bricks")

    def sickbay(self, side, x0, f):
        self.bunks(side, x0, f, 1, "white", "sick bed", upper=False)
        cures = self.barrel(*CURES)
        w = self.w(x0 + 1, f)
        self.set(x0 + 1, f + 1, side * w, *[cures[0], cures[2]], **cures[1])
        self.cures = True
        self.line(side, x0 + 2, f, [("water_cauldron", {"level": 3}, None)])

    def workshop(self, side, x0, f):
        spares = self.barrel(("minecraft:spruce_planks", 64), ("minecraft:iron_ingot", 16), ("create_high_seas:white_sail", 32), ("minecraft:string", 32))
        self.line(side, x0, f, ["crafting_table", ("stonecutter", dict(facing="in"), None),
                                ("loom", dict(facing="in"), None), [spares, spares]])

    def armoury(self, side, x0, f):
        arms = self.barrel(("minecraft:iron_sword", 1), ("minecraft:shield", 1), ("minecraft:bow", 1), ("minecraft:arrow", 64))
        self.line(side, x0, f, [("grindstone", dict(face="floor", facing="in"), None), [arms, arms], "fletching_table"])

    def magazine(self, side, x0, f, n=3):
        """Powder store: sealed light, no flame."""
        self.line(side, x0, f, [[("createbigcannons:powder_charge", dict(axis="x", damp=False), None)] * 2 for _ in range(n)])
        self.line(side, x0 + n, f, [["sea_lantern", self.barrel(("createbigcannons:solid_shot", 16))]])

    def cargo(self, side, x0, f, n, goods):
        self.line(side, x0, f, [[self.barrel(*goods), self.barrel(*goods)] for _ in range(n)])
        self.line(side, x0, f, [self.barrel(*goods) for _ in range(n)], depth=1)

    def deck_lights(self, xs):
        for x in xs:
            h = self.hb(x, self.deck)
            for s in (1, -1):
                y = self.deck + 2
                while (x, y, s * h) in self.b:
                    y += 1
                self.set(x, y, s * h, "lantern", hanging=False, waterlogged=False)

    def finish(self, lids=()):
        """Ribs, panels, port lids, mouldings and faired edges. Call last: it only fills gaps."""
        d, p = self.deck, self.pal
        mc = lambda k: "minecraft:" + p[k]
        skin = {mc("hull"), mc("low"), mc("wale")}
        full = lambda c: c in self.b and (self.b[c][0] in skin | {mc("trim"), mc("keel"), mc("panel"), mc("rib"), mc("deck"), "minecraft:raw_iron_block"})
        for (x, y, z), (n, _, _) in list(self.b.items()):
            if n not in skin or y < 4 or x < 0:
                continue
            side = abs(z) >= self.hb(x, y) and self.hb(x, y) >= 0
            if (side or x == 0) and (x % self.ribs == 2 if side else z % 3 == 0):
                self.set(x, y, z, p["rib"], axis="y")
            elif n == mc("hull") and y not in (d, d + 1):
                self.set(x, y, z, p["panel"])
        rows = [(d, True), (d - 4, d > 8)] + ([(d + 4, True)] if self.helm[1] > d + 2 else [])
        for y, on in rows:   # mouldings standing proud of the side
            for x in range(0, self.length + 2):
                for z in range(-self.half - 1, self.half + 2):
                    c = (x, y, z)
                    if on and c not in self.b and any(full((x + a, y, z + e)) and not (y > d and x + a > self.castle_end) for a, e in ((1, 0), (-1, 0), (0, 1), (0, -1))) \
                            and abs(z) > self.hb(x, y):
                        self.set(*c, p["edge"] + "_slab", type="top", waterlogged=False)
        for f in lids:   # closed gun ports between the ribs
            for x in range(self.xt + 3, int(self.length * 0.82)):
                for s in (1, -1):
                    h = self.hb(x, f + 2)
                    c = (x, f + 2, s * (h + 1))
                    if x % self.ribs in (0, 4) and h == self.hb(x - 1, f + 2) == self.hb(x + 1, f + 2) and c not in self.b and (x, f + 3, c[2]) not in self.b:
                        self.set(*c, p["lid"] + "_trapdoor", facing="south" if s > 0 else "north", half="bottom", open=True, powered=False, waterlogged=False)
        for x in range(0, self.length + 1):   # cap rail
            h = self.hb(x, d)
            for z in range(-h, h + 1):
                for y in (d + self.rail + 1, d + self.rail + 2):
                    if (x, y, z) not in self.b and full((x, y - 1, z)) and x > self.castle_end:
                        self.set(x, y, z, p["edge"] + "_slab", type="bottom", waterlogged=False)
                        break
        under = {}
        for x in range(-1, self.length + 2):   # upside-down stairs under every step of the hull
            for y in range(0, d):
                for z in range(-self.half - 1, self.half + 2):
                    c = (x, y, z)
                    if c in self.b or (x < self.xt and abs(z) <= 1 and y < d - 2) or not full((x, y + 1, z)):
                        continue
                    for a, e, face in ((0, -1, "north"), (0, 1, "south"), (-1, 0, "west"), (1, 0, "east")):
                        if full((x + a, y, z + e)) and abs(z) > self.hb(x, y):
                            under[c] = (face, "low" if y <= 2 else "panel")
                            break
        for c, (face, k) in under.items():
            self.set(*c, (p["lowstair"] if k == "low" else p["panel"].replace("_planks", "")) + "_stairs", facing=face, half="top", shape="straight", waterlogged=False)

    # ---- checks
    def _pass(self, c):
        n = self.b.get(c)
        return n is None or is_any(n[0], PASS) or (is_any(n[0], ("trapdoor", "fence_gate")))

    def _stand(self, c):
        x, y, z = c
        under = self.b.get((x, y - 1, z))
        if self.b.get(c, ("",))[0].endswith("ladder"):
            return True
        if under and y > self.deck + 8 and is_any(under[0], LOGS):
            return False   # spars are not walkways
        return bool(under) and not is_any(under[0], PASS + ("_sail", "fence", "lantern", "pane")) and self._pass(c) and self._pass((x, y + 1, z))

    def reach(self):
        seen, q = set(), deque([self.helm])
        while q:
            c = q.popleft()
            if c in seen or not self._stand(c):
                continue
            seen.add(c)
            x, y, z = c
            for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                for dy in (1, 0, -1, -2, -3):
                    n = (x + a, y + dy, z + b)
                    if not self._stand(n):
                        continue
                    if dy == 1 and not self._pass((x, y + 2, z)):
                        continue
                    if dy < 0 and not all(self._pass((n[0], y + k, n[2])) for k in range(dy, 2)):
                        continue
                    q.append(n)
            for dy in (1, -1):
                if self._stand((x, y + dy, z)) and (self.get(x, y, z).endswith("ladder") or self.get(x, y + dy, z).endswith("ladder")):
                    q.append((x, y + dy, z))
        return seen

    def light(self):
        lv, q = {}, deque()
        for c, (n, p, _) in self.b.items():
            if n in LIGHT:
                lv[c] = LIGHT[n]
                q.append(c)
        while q:
            c = q.popleft()
            if lv[c] <= 1:
                continue
            for d in DIRS6:
                n = tuple(i + j for i, j in zip(c, d))
                if n in self.b and not is_any(self.b[n][0], THIN + ("water",)):
                    continue
                if lv.get(n, 0) < lv[c] - 1:
                    lv[n] = lv[c] - 1
                    q.append(n)
        return lv

    def bounds(self):
        return [(min(c[i] for c in self.b), max(c[i] for c in self.b)) for i in range(3)]

    def sails(self):
        s = {c: v[1]["axis"] for c, v in self.b.items() if v[0].startswith("create_high_seas:") and v[0].endswith("_sail")}
        out, seen = [], set()
        for start, ax in s.items():
            if start in seen:
                continue
            comp, q = [], [start]
            seen.add(start)
            while q:
                c = q.pop()
                comp.append(c)
                for d in DIRS6:
                    n = tuple(i + j for i, j in zip(c, d))
                    if n not in seen and s.get(n) == ax:
                        seen.add(n)
                        q.append(n)
            i = 2 if ax == "x" else 0
            flat = {(c[i], c[1]) for c in comp}
            us, vs = [u for u, _ in flat], [v for _, v in flat]
            lo, hi = (min(us) - 1, min(vs) - 1), (max(us) + 1, max(vs) + 1)
            out_, q2 = {lo}, [lo]
            while q2:
                u, v = q2.pop()
                for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    n = (u + a, v + b)
                    if lo[0] <= n[0] <= hi[0] and lo[1] <= n[1] <= hi[1] and n not in out_ and n not in flat:
                        out_.add(n)
                        q2.append(n)
            hole = (hi[0] - lo[0] + 1) * (hi[1] - lo[1] + 1) != len(out_) + len(flat)
            k = 0 if ax == "x" else 2
            sup = [0, 0]
            for c in comp:
                for j, e in enumerate((1, -1)):
                    n = list(c)
                    n[k] += e
                    if tuple(n) in self.b and not self.b[tuple(n)][0].endswith("_sail"):
                        sup[j] += 1
            out.append(dict(axis=ax, area=len(comp), hole=hole, planes=len({c[k] for c in comp}),
                            push=(sup[1] > sup[0]) - (sup[0] > sup[1])))
        return out

    def check(self):
        bad = []
        seen = self.reach()
        near = lambda c: any((c[0] + a, c[1] + dy, c[2] + b) in seen for dy in (-1, 0, 1, -2)
                             for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1), (0, 0)))
        sleepers = [b for b in self.beds if b[1] != "sick bed"]
        if len(sleepers) != self.crew:
            bad.append(f"{len(sleepers)} beds for {self.crew} crew")
        for c, l in self.beds + self.stations:
            if not near(c):
                bad.append(f"cannot reach {l} at {c}")
        lv = self.light()
        dark = [c for c in seen if lv.get(c, 0) < 1 and not self.get(*c).endswith("ladder")]
        if dark:
            bad.append(f"{len(dark)} dark cells, e.g. {sorted(dark)[:3]}")
        if len(self.meals) < 5 or sum(MEALS[m] == 3 for m in self.meals) < 3:
            bad.append("menu below level 5 home standard")
        if sum(self.meals.values()) < self.crew * 3 * self.days:
            bad.append("not enough meals")
        if not self.cures:
            bad.append("no cures")
        if self.seats * 2 < self.crew:
            bad.append("mess cannot seat half the crew")
        groups = self.sails()
        for g in groups:
            if g["hole"] or g["planes"] != 1 or (g["axis"] == "x" and g["push"] != 1):
                bad.append(f"bad sail {g}")
        left = set(self.b)
        q = [left.pop()]
        while q:
            c = q.pop()
            for d in DIRS6:
                n = tuple(i + j for i, j in zip(c, d))
                if n in left:
                    left.remove(n)
                    q.append(n)
        if left:
            bad.append(f"{len(left)} blocks not joined to the rest, e.g. {sorted(left)[:3]}")
        b = self.bounds()
        vol = math.prod(h - l + 1 for l, h in b)
        if vol > 500000:
            bad.append("too large for sail detection")
        if len(groups) > 8:
            bad.append("High Seas draws only 8 sails as cloth")
        return bad, dict(size=[h - l + 1 for l, h in b], volume=vol, blocks=len(self.b), crew=self.crew, beds=len(self.beds),
                         seats=self.seats, meals=sum(self.meals.values()), foods=len(self.meals), guns=len(self.guns),
                         sails=[g["area"] for g in groups], reachable=len(seen))

    # ---- export
    def save(self, path):
        b = self.bounds()
        o = [l for l, _ in b]
        pal, idx, blocks = [], {}, []
        cells = dict(self.b)   # air inside the hull and cabin keeps the sea out when placed in water
        for x in range(self.length + 1):
            for y in range(self.deck + 5):
                for z in range(-self.hb(x, y), self.hb(x, y) + 1):
                    cells.setdefault((x, y, z), ("minecraft:air", {}, None))
        for c in sorted(cells, key=lambda c: (c[1], c[0], c[2])):
            n, p, nbt = cells[c]
            k = (n, tuple(sorted(p.items())))
            if k not in idx:
                idx[k] = len(pal)
                pal.append({"Name": n, **({"Properties": p} if p else {})})
            e = {"pos": [c[i] - o[i] for i in range(3)], "state": idx[k]}
            if nbt:
                e["nbt"] = nbt
            blocks.append(e)
        root = {"DataVersion": 3955, "size": [h - l + 1 for l, h in b], "palette": pal, "blocks": blocks, "entities": []}
        with open(path, "wb") as f:
            f.write(gzip.compress(b"\x0a\x00\x00" + _payload(root), mtime=0))
        return o


def _tag(v):
    if isinstance(v, tuple):
        return 1
    return {int: 3, float: 6, str: 8, list: 9, dict: 10}[type(v)]


def _payload(v):
    if isinstance(v, tuple):
        return struct.pack(">b", v[1])
    if isinstance(v, int):
        return struct.pack(">i", v)
    if isinstance(v, float):
        return struct.pack(">d", v)
    if isinstance(v, str):
        e = v.encode()
        return struct.pack(">H", len(e)) + e
    if isinstance(v, list):
        return struct.pack(">bi", _tag(v[0]) if v else 0, len(v)) + b"".join(map(_payload, v))
    return b"".join(struct.pack(">bH", _tag(x), len(k.encode())) + k.encode() + _payload(x) for k, x in v.items()) + b"\x00"
