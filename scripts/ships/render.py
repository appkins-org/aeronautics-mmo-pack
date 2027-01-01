"""Draw a ship: outside view, side section and labelled deck plans. Run: python3 render.py <output dir>"""
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFont

import designs

COL = [("raw_iron_block", (166, 135, 107)), ("light_gray_sail", (176, 178, 176)), ("yellow_wool", (240, 196, 50)), ("purple_concrete", (100, 32, 156)), ("black_concrete", (20, 22, 28)), ("white_wool", (236, 234, 226)), ("red_wool", (164, 42, 38)), ("purple_wool", (122, 44, 168)), ("light_blue_wool", (110, 176, 214)), ("white_sail", (236, 234, 226)), ("black_sail", (38, 38, 44)), ("gray_sail", (72, 76, 82)), ("light_gray_sail", (160, 162, 160)),
       ("light_blue_sail", (110, 176, 214)), ("red_sail", (164, 42, 38)), ("brown_sail", (104, 66, 40)), ("purple_sail", (122, 44, 168)),
       ("yellow_sail", (240, 196, 50)), ("stripped_dark_oak", (96, 76, 50)), ("dark_oak", (66, 43, 21)), ("stripped_spruce", (116, 90, 54)),
       ("spruce", (114, 84, 48)), ("stripped_oak", (178, 144, 86)), ("oak", (162, 130, 78)), ("birch", (192, 175, 121)), ("bricks", (150, 97, 83)),
       ("red_bed", (176, 46, 38)), ("purple_bed", (122, 42, 172)), ("light_blue_bed", (58, 175, 217)), ("blue_bed", (60, 68, 170)),
       ("white_bed", (233, 236, 236)), ("black_bed", (40, 40, 46)), ("light_gray_bed", (142, 142, 134)), ("sea_lantern", (172, 200, 190)),
       ("lantern", (255, 200, 90)), ("farmland", (90, 60, 36)), ("water_cauldron", (62, 100, 200)), ("water", (62, 100, 200)),
       ("carrots", (96, 160, 50)), ("potatoes", (110, 170, 60)), ("wheat", (214, 190, 90)), ("hay", (196, 164, 30)), ("barrel", (134, 100, 58)),
       ("bookshelf", (150, 80, 60)), ("glass", (180, 214, 226)), ("rudder", (176, 104, 74)), ("chassis", (126, 96, 60)), ("bearing", (150, 150, 140)),
       ("shaft", (140, 140, 135)), ("wheel", (150, 110, 60)), ("cannon", (62, 62, 66)), ("powder", (180, 60, 50)), ("ladder", (150, 118, 70)), ("lever", (120, 95, 60)),
       ("furnace", (120, 120, 120)), ("smoker", (110, 96, 80)), ("anvil", (70, 70, 70)), ("crafting", (150, 100, 60)), ("composter", (120, 76, 40)),
       ("vane", (200, 120, 60)), ("loom", (190, 160, 110)), ("lectern", (170, 136, 80)), ("table", (150, 110, 70)), ("grindstone", (140, 140, 140)),
       ("stonecutter", (130, 125, 120)), ("brewing", (200, 180, 90)), ("anchor", (90, 90, 95)), ("terracotta", (143, 61, 46)), ("blackstone", (42, 36, 41)), ("cobblestone", (118, 118, 116)), ("calcite", (223, 224, 220)), ("acacia", (168, 90, 50)), ("chain", (60, 64, 76))]


def color(n):
    n = n.split(":")[1]
    for k, c in COL:
        if k in n:
            return c
    return (200, 0, 200)


def box(n, p):
    """Rough shape of a block: (x0, y0, z0, x1, y1, z1)."""
    if n.endswith("_sail") or n.endswith("rudder"):
        return (.35, 0, 0, .65, 1, 1) if p["axis"] == "x" else (0, 0, .35, 1, 1, .65)
    if n.endswith("_fence") or n.endswith("chain") or "shaft" in n:
        return (.35, 0, .35, .65, 1, .65) if "encased" not in n else (0, 0, 0, 1, 1, 1)
    if "lantern" in n and "sea" not in n:
        return (.3, .1, .3, .7, .7, .7)
    if n.endswith("_trapdoor"):
        if p.get("open") == "true":
            return {"north": (0, 0, .8, 1, 1, 1), "south": (0, 0, 0, 1, 1, .2), "west": (.8, 0, 0, 1, 1, 1), "east": (0, 0, 0, .2, 1, 1)}[p["facing"]]
        return (0, .8, 0, 1, 1, 1) if p["half"] == "top" else (0, 0, 0, 1, .2, 1)
    if n.endswith("_bed"):
        return (0, 0, 0, 1, .55, 1)
    if n.endswith("_slab"):
        return (0, .5, 0, 1, 1, 1) if p["type"] == "top" else (0, 0, 0, 1, .5, 1)
    if n.endswith("ladder"):
        return (.85, 0, 0, 1, 1, 1)
    if any(k in n for k in ("carrots", "potatoes", "wheat")) and "barrel" not in n:
        return (.1, 0, .1, .9, .7, .9)
    if "cannon_" in n and "carriage" not in n:
        return (.15, .1, 0, .85, .85, 1)
    if "pane" in n:
        return (.1, 0, .4, .9, 1, .6)
    if n.endswith("lever"):
        return (.7, .2, .35, 1, .8, .65)
    if n.endswith("wheel"):
        return (.2, 0, .1, .6, 1, .9)
    if n.endswith("vane"):
        return (.1, 0, .4, .9, .8, .6)
    return (0, 0, 0, 1, 1, 1)


FULL = ("planks", "_log", "_wood", "barrel", "bricks", "bookshelf", "hay")


def cloth(s, fill=.8):
    """Sail corners the way High Seas bends them: panel -> four displaced points per block."""
    left = {c: v for c, v in s.b.items() if v[0].endswith("_sail")}
    out = {}
    while left:
        c0, v0 = next(iter(left.items()))
        ax, comp, q = v0[1]["axis"], [], [c0]
        del left[c0]
        while q:
            c = q.pop()
            comp.append(c)
            for i in range(3):
                for e in (1, -1):
                    n = tuple(v + (e if j == i else 0) for j, v in enumerate(c))
                    if n in left and left[n][1]["axis"] == ax:
                        del left[n]
                        q.append(n)
        i, k = (2, 0) if ax == "x" else (0, 2)
        lo, hi = [min(c[j] for c in comp) for j in range(3)], [max(c[j] for c in comp) + 1 for j in range(3)]
        side = 0
        for c in comp:
            for e in (1, -1):
                n = tuple(v + (e if j == k else 0) for j, v in enumerate(c))
                side += e * (n in s.b and not s.b[n][0].endswith("_sail"))
        push = -1 if side > 0 else 1
        kinds = {s.b[c][1].get("corner", "none") for c in comp} - {"none"}
        sloped = [c for c in comp if s.b[c][1].get("corner", "none") in kinds]
        right = kinds == {"upper_positive"}
        reach = lambda u, y: (u - lo[i] if right else hi[i] - u) + y - lo[1]
        edge = sum(reach(c[i] + .5, c[1] + .5) for c in sloped) / len(sloped) if len(kinds) == 1 else None
        depth = fill * min(2.6, .26 * min(hi[1] - lo[1], hi[i] - lo[i])) * push
        for c in comp:
            pts = []
            for a, b in ((0, 0), (1, 0), (1, 1), (0, 1)):
                u, v = (c[i] + a - lo[i]) / (hi[i] - lo[i]), (c[1] + b - lo[1]) / (hi[1] - lo[1])
                p = [0, c[1] + b, 0]
                p[i] = c[i] + a
                full = (abs(math.sin(u * math.pi)) * abs(math.sin(v * math.pi))) ** .5
                if edge:   # a sloping edge is laced to its stay
                    full *= math.sin(max(0, min(1, (edge - reach(c[i] + a, c[1] + b)) / (edge / 2))) * math.pi / 2) ** .5
                p[k] = c[k] + .5 - push * .375 + depth * full
                pts.append(tuple(p))
            cut = s.b[c][1].get("corner", "none")
            if cut != "none":
                pts.pop({"upper_positive": 2, "upper_negative": 3, "lower_positive": 1, "lower_negative": 0}[cut])
            out[c] = pts
    return out


def iso(s, keep=lambda c, n: True, k=9, water=None):
    """Seen from ahead and to starboard, above. Painter's order: far to near."""
    cells = {c: v for c, v in s.b.items() if keep(c, v[0])}
    full = {c for c, v in cells.items() if any(f in v[0] for f in FULL)}
    pr = lambda x, y, z: ((x - z) * k * .87, (x + z) * k * .42 - y * k * .98)
    pts = [pr(x + a, y + b, z + c) for x, y, z in cells for a in (0, 1) for b in (0, 1) for c in (0, 1)]
    x0, y0 = min(p[0] for p in pts) - 30, min(p[1] for p in pts) - 20
    im = Image.new("RGB", (int(max(p[0] for p in pts) - x0 + 40), int(max(p[1] for p in pts) - y0 + 20)), (150, 190, 226))
    d = ImageDraw.Draw(im, "RGBA")
    q = lambda *p: (pr(*p)[0] - x0, pr(*p)[1] - y0)
    sails = cloth(s)
    half = {"east": (.5, 0, 0, 1, 1, 1), "west": (0, 0, 0, .5, 1, 1), "south": (0, 0, .5, 1, 1, 1), "north": (0, 0, 0, 1, 1, .5)}
    at = lambda c: tuple(sum(v[j] for v in sails[c]) / len(sails[c]) for j in range(3)) if c in sails else tuple(v + .5 for v in c)
    for (x, y, z) in sorted(cells, key=lambda c: (sum(at(c)), c[1])):
        n, p, _ = cells[(x, y, z)]
        if all(t in full for t in ((x + 1, y, z), (x, y + 1, z), (x, y, z + 1))):
            continue
        base = color(n)
        if (x, y, z) in sails:
            f = sails[(x, y, z)]
            a, b = [[f[i][j] - f[0][j] for j in range(3)] for i in (1, 2)]
            m = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
            m = [v * (1 if m[0] + m[1] + m[2] > 0 else -1) / (math.hypot(*m) or 1) for v in m]
            g = max(.5, min(1.08, .62 + .2 * m[0] + .42 * m[1] + .28 * m[2]))
            d.polygon([q(*v) for v in f], fill=tuple(min(255, int(v * g)) for v in base))
            continue
        if (x * 7 + y * 13 + z * 5) % 3 == 0:
            base = tuple(int(v * .95) for v in base)
        if n.endswith("_stairs"):
            h = half[p["facing"]]
            top = p.get("half") == "top"
            boxes = sorted([(0, .5, 0, 1, 1, 1) if top else (0, 0, 0, 1, .5, 1), (h[0], 0, h[2], h[3], .5, h[5]) if top else (h[0], .5, h[2], h[3], 1, h[5])], key=lambda b: b[1])
        else:
            boxes = (box(n, p),)
        for a in boxes:
            X0, Y0, Z0, X1, Y1, Z1 = (x + a[0], y + a[1], z + a[2], x + a[3], y + a[4], z + a[5])
            for shade, face in ((1.0, ((X0, Y1, Z0), (X1, Y1, Z0), (X1, Y1, Z1), (X0, Y1, Z1))),
                                (.84, ((X0, Y0, Z1), (X1, Y0, Z1), (X1, Y1, Z1), (X0, Y1, Z1))),
                                (.68, ((X1, Y0, Z0), (X1, Y0, Z1), (X1, Y1, Z1), (X1, Y1, Z0)))):
                c = tuple(int(v * shade) for v in base)
                if water is not None and y < water:
                    c = tuple(int(v * .6 + w * .4) for v, w in zip(c, (40, 90, 150)))
                d.polygon([q(*f) for f in face], fill=c)
    return im


def plan(s, f, k=22):
    """One deck from above, with what stands on it."""
    font = ImageFont.load_default(13)
    L, H = s.length + 2, s.half + 1
    im = Image.new("RGB", (L * k + 20, (2 * H + 1) * k + 70), (246, 243, 236))
    d = ImageDraw.Draw(im)
    for x in range(L):
        for z in range(-H, H + 1):
            r = (10 + x * k, 40 + (z + H) * k, 10 + x * k + k - 1, 40 + (z + H) * k + k - 1)
            under = s.b.get((x, f, z))
            if under:
                d.rectangle(r, fill=tuple(int(v * .5 + 120) for v in color(under[0])))
            for y in (f + 1, f + 2):
                v = s.b.get((x, y, z))
                if v and "lantern" not in v[0] and not v[0].endswith("_sail"):
                    d.rectangle(r if y == f + 1 else tuple(a + b for a, b in zip(r, (5, 5, -5, -5))), fill=color(v[0]))
    for name, x0, x1, g in s.rooms:
        if g == f:
            d.text((10 + x0 * k, 20), name, fill=(30, 30, 30), font=font)
            d.line((10 + x0 * k, 37, 10 + (x1 + 1) * k - 4, 37), fill=(120, 60, 30), width=2)
    return im


def section(s, k=18):
    """Cut along the centreline, looking at the port side. Farther blocks are paler."""
    top = s.deck + 9
    im = Image.new("RGB", ((s.length + 8) * k, (top + 2) * k), (206, 224, 238))
    d = ImageDraw.Draw(im)
    for x in range(s.length + 8):
        for y in range(-1, top + 1):
            hits = []
            for z in range(-1, -s.half - 1, -1):
                v = s.b.get((x, y, z))
                if v and not v[0].endswith("_sail"):
                    hits.append((z, v))
                    b = box(v[0], v[1])
                    if b == (0, 0, 0, 1, 1, 1) and not v[0].endswith("_stairs"):
                        break
            for z, (n, p, _) in reversed(hits):
                b = (0, 0, 0, 1, .5, 1) if n.endswith("_stairs") else box(n, p)
                f = min(.5, (-z - 1) * .06)
                c = tuple(int(v * (1 - f) + 235 * f) for v in color(n))
                d.rectangle(((x + b[0]) * k, (top - y - b[4] + 1) * k, (x + b[3]) * k - 1, (top - y - b[1] + 1) * k - 1), fill=c)
    return im


if __name__ == "__main__":
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    for make in designs.ALL:
        s = make()
        a = iso(s, k=12, water=4)
        a.save(f"{out}/{s.name}.png")
        section(s).save(f"{out}/{s.name}_section.png")
        floors = sorted({r[3] for r in s.rooms} | {s.deck} | ({s.deck + 4} if s.helm[1] > s.deck + 2 else set()), reverse=True)
        ps = [plan(s, f) for f in floors]
        im = Image.new("RGB", (max(p.width for p in ps), sum(p.height for p in ps)), (246, 243, 236))
        y = 0
        for f, p in zip(floors, ps):
            im.paste(p, (0, y))
            y += p.height
        im.save(f"{out}/{s.name}_decks.png")
