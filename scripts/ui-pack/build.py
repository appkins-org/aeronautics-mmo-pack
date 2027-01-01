#!/usr/bin/env python3
"""Build resourcepacks/aeronautics-mmo-ui.zip: one Create-like look for every mod's screens.

Needs Pillow and numpy. Reads the mods at the versions pinned in mods/, so run it again
after updating one of them, then `packwiz refresh`.

The pack sits on top of Create Style Interface, which covers vanilla, Create, JEI, Curios
and Farmer's Delight; the colours here are the ones of Create's stock keeper, so they match.

Licences decide how a mod is handled. Textures of GPL, MIT and CC BY-NC-SA mods are
recoloured. Supplementaries forbids publishing its assets, so its screens are drawn from
nothing but slot coordinates: never read its textures here. Do not add a mod without
checking its licence, and list it in LICENSES below.
"""
import fnmatch, hashlib, io, json, sys, tomllib, urllib.parse, urllib.request, zipfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / ".cache/ui-pack"
OUT = ROOT / "resourcepacks/aeronautics-mmo-ui.zip"

# ---------------------------------------------------------------- palette
INK, DEEP, SHADE, SLOT, WOOD, LIGHT = "000000", "4a2d31", "5c3a39", "6b453e", "875a4d", "aa786a"
CREAM, CREAM_DK, CARD, TAN = "f8f8ec", "cdbca8", "edd8bb", "b59370"
BRASS, BRASS_LT, BRASS_DK = "e4b763", "ffeb8c", "a8713a"


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# brightness -> colour. Grey screens use 00 border, 37/55 shadow, 8b slot, c6 panel, ff light.
WOODEN = {0x00: INK, 0x37: DEEP, 0x55: SHADE, 0x8b: SLOT, 0xc6: WOOD, 0xff: LIGHT}
AE2_WOOD = {0x00: INK, 0x45: "2b1a16", 0x78: DEEP, 0x9c: SHADE, 0xb2: SLOT, 0xcc: WOOD, 0xf0: LIGHT, 0xff: CREAM}
AE2_ICONS = {**AE2_WOOD, 0xdc: CREAM, 0xf0: CREAM}
PAPER = {0x00: "2b1a16", 0x40: DEEP, 0x80: "a27c60", 0xb0: TAN, 0xd8: CREAM_DK, 0xf0: "f4ecda", 0xff: CREAM}
SEAL = {0x00: "3e2812", 0x40: "553a1f", 0x80: BRASS_DK, 0xc0: BRASS, 0xff: BRASS_LT}
RIBBON = {0x00: "2b1a16", 0x40: DEEP, 0x80: "603d39", 0xff: WOOD}


def ramp(px, stops, normalise=False, gamma=1.0):
    """Recolour by brightness, keeping alpha."""
    out = px.copy()
    lum = px[..., :3] @ np.array([.299, .587, .114])
    if normalise:
        seen = lum[px[..., 3] > 200]
        if seen.size:
            lo, hi = np.percentile(seen, (1, 99))
            lum = np.clip((lum - lo) / max(hi - lo, 1), 0, 1) ** gamma * 255
    keys = sorted(stops)
    for c in range(3):
        out[..., c] = np.interp(lum, keys, [rgb(stops[k])[c] for k in keys])
    return out


def saturation(px):
    c = px[..., :3].astype(int)
    return c.max(-1) - c.min(-1)


def greys(px, stops, limit=14):
    """Recolour only the near-grey pixels, so coloured parts keep their meaning."""
    grey = saturation(px) <= limit
    out = px.copy()
    out[grey] = ramp(px, stops)[grey]
    return out


def white_icons(px, floor=0xf0):
    """White ticks and symbols, as opposed to the white edges of slots and panels."""
    white = (px[..., :3].min(-1) >= floor) & (px[..., 3] > 0)
    icons = np.zeros(white.shape, bool)
    seen = np.zeros(white.shape, bool)
    for start in zip(*np.where(white)):
        if seen[start]:
            continue
        stack, part = [start], []
        seen[start] = True
        while stack:
            y, x = stack.pop()
            part.append((y, x))
            for ny in range(max(y - 1, 0), min(y + 2, len(px))):
                for nx in range(max(x - 1, 0), min(x + 2, px.shape[1])):
                    if white[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
        ys, xs = np.array(part).T
        edge = (ys == ys.min()) | (ys == ys.max()) | (xs == xs.min()) | (xs == xs.max())
        if len(ys) >= 8 and np.ptp(ys) < 16 and np.ptp(xs) < 48 and not edge.all():
            icons[ys, xs] = True
    return icons


def symbols(px, stops, limit=2):
    """greys(), but white symbols turn cream instead of fading into the panel."""
    # Create's ticks have the grey of its panels, but a panel is far bigger
    out, icons = greys(px, stops, limit), white_icons(px) | white_icons(px, 0xc0)
    out[icons, :3] = rgb(CREAM)
    return out


# ---------------------------------------------------------------- drawing
def fill(px, x, y, w, h, colour, alpha=255):
    px[y:y + h, x:x + w] = (*rgb(colour), alpha)


def plate(px, x, y, w, h=12):
    """Paper name plate with a brass clip, so the games' dark labels stay readable."""
    fill(px, x, y, w, h, DEEP)
    fill(px, x + 1, y + 1, w - 2, h - 2, CREAM)
    fill(px, x + 1, y + h - 2, w - 2, 1, CREAM_DK)
    fill(px, x, y, 2, h, BRASS)
    fill(px, x, y, 2, 1, BRASS_LT)
    fill(px, x, y + h - 1, 2, 1, BRASS_DK)


def slot(px, x, y, w=18, h=18):
    fill(px, x, y, w, h, LIGHT)
    fill(px, x, y, w - 1, h - 1, DEEP)
    fill(px, x + 1, y + 1, w - 2, h - 2, SLOT)


def panel(px, x, y, w, h):
    fill(px, x, y, w, h, INK)
    fill(px, x + 1, y + 1, w - 2, h - 2, DEEP)
    fill(px, x + 1, y + 1, w - 3, h - 3, LIGHT)
    fill(px, x + 2, y + 2, w - 4, h - 4, WOOD)
    fill(px, x + 1, y + 1, w - 2, 2, BRASS)
    fill(px, x + 1, y + 1, w - 2, 1, BRASS_LT)
    for cx, cy in ((x, y), (x + w - 1, y), (x, y + h - 1), (x + w - 1, y + h - 1)):
        px[cy, cx] = 0


def button(px, state="normal"):
    """Redraw a parchment button inside the outline it had, keeping any icon on it."""
    solid = px[..., 3] > 200
    ys, xs = np.where(solid)
    if not len(ys):
        return px
    x, y, w, h = xs.min(), ys.min(), xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
    lum = px[..., :3] @ np.array([.299, .587, .114])
    c = px[..., :3].astype(int)
    inner = np.zeros(solid.shape, bool)
    inner[y + 3:y + h - 3, x + 3:x + w - 3] = True
    # Parchment is always red >= green >= blue and bright; anything else is an icon
    icon = inner & solid & ((c[..., 1] > c[..., 0] + 25) | (c[..., 0] > c[..., 1] + 90) |
                            ((lum < 115) & (state == "normal")))
    out = np.zeros_like(px)
    face, top, low = {"normal": (CARD, CREAM, TAN), "disabled": (TAN, CREAM_DK, "926651"),
                      "green": ("cfe0a8", "eef5d8", "8fa860"), "blue": ("b9c8f0", "e2eaff", "7c8fd0"),
                      "grey": ("bdb3a6", "d8d0c5", "8c8073")}[state]
    fill(out, x, y, w, h, DEEP)
    fill(out, x + 1, y + 1, w - 2, h - 2, face)
    fill(out, x + 1, y + 1, w - 2, 1, top)
    fill(out, x + 1, y + h - 2, w - 2, 1, low)
    if w > 30:  # brass end caps
        for ex in (x + 1, x + w - 3):
            fill(out, ex, y + 1, 2, h - 2, BRASS)
            fill(out, ex, y + h - 2, 2, 1, BRASS_DK)
    out[icon] = px[icon]
    return out


def paper(px):
    """Put a sheet on a wooden clipboard with a brass edge. Drawings on it stay."""
    solid = px[..., 3] > 200
    ys, xs = np.where(solid)
    x, y, w, h = xs.min(), ys.min(), xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
    sheet = ramp(px, PAPER)
    out = np.zeros_like(px)
    fill(out, x, y, w, h, INK)
    fill(out, x + 1, y + 1, w - 2, h - 2, WOOD)
    fill(out, x + 1, y + 1, w - 2, 1, LIGHT)
    fill(out, x + 1, y + h - 2, w - 2, 1, DEEP)
    fill(out, x + 3, y + 3, w - 6, h - 6, BRASS_DK)
    fill(out, x + 3, y + 3, w - 6, 1, BRASS)
    i = 4
    fill(out, x + i, y + i, w - 2 * i, h - 2 * i, CREAM)
    e = 14  # the torn edge of the old sheet ends about here
    box = (slice(y + e, y + h - e), slice(x + e, x + w - e))
    keep = np.zeros(solid.shape, bool)
    lum = px[..., :3] @ np.array([.299, .587, .114])
    keep[box] = (solid & (lum < 0xe8))[box]  # the drawing, not the sheet's own shading
    out[keep] = sheet[keep]
    for cx, cy in ((x, y), (x + w - 1, y), (x, y + h - 1), (x + w - 1, y + h - 1)):
        out[cy, cx] = 0
    return out


def runs(mask):
    """[start, length] of each run of True."""
    d = np.flatnonzero(np.diff(np.concatenate(([0], mask.astype(int), [0]))))
    return list(zip(d[::2], d[1::2] - d[::2]))


def container(px, stops=WOODEN, title=(5, 4)):
    """A grey slot screen: wood, plus name plates where there is room for the labels.

    title is where the plate of the title goes: 3 left of and 2 above the text, or None.
    """
    out = greys(px, stops)
    body = (np.abs(px[..., :3].astype(int) - 0xc6).max(-1) <= 2) & (px[..., 3] > 0)
    grid = (np.abs(px[..., :3].astype(int) - 0x8b).max(-1) <= 2) & (px[..., 3] > 0)

    def label(x, y):
        if y < 3 or y + 12 > len(px):
            return
        free = [r for r in runs(body[y:y + 12].all(0)) if r[0] <= x + 4 and r[0] + r[1] - x >= 44]
        if free:
            x0, n = free[-1]
            x = max(x0, x)
            plate(out, x, y, min(x0 + n - x - 2, 160))

    if title:
        label(*title)
    # The hotbar is the last row of slots; "Inventory" is written 12 above the main three rows
    rows = [r for r in runs(grid[:, 7:170].sum(1) >= 100) if r[1] >= 14]
    if rows:
        last = rows[-1]
        above = [r for r in rows if r[0] < last[0]]
        if above:
            first = above[-1]
            for r in reversed(above[:-1]):  # three rows, separated by 2 px of slot edge
                if first[0] - (r[0] + r[1]) <= 3 and last[0] - r[0] <= 60:
                    first = r
            label(5, first[0] - 14)
    return out


# ---------------------------------------------------------------- sources
def jar(name):
    """The pinned jar of a mod, downloaded once."""
    meta = tomllib.loads((ROOT / f"mods/{name}.pw.toml").read_text())
    dl = meta["download"]
    path = CACHE / meta["filename"]
    if not path.exists():
        url = dl.get("url")
        if not url:
            i = meta["update"]["curseforge"]["file-id"]
            url = f"https://mediafilez.forgecdn.net/files/{i // 1000}/{i % 1000}/{meta['filename']}"
        print("downloading", meta["filename"])
        request = urllib.request.Request(urllib.parse.quote(url, safe=":/%+"), headers={"User-Agent": "packwiz"})
        data = urllib.request.urlopen(request, timeout=60).read()
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    data = path.read_bytes()
    if hashlib.new(dl["hash-format"], data).hexdigest() != dl["hash"]:
        sys.exit(f"{path} does not match mods/{name}.pw.toml; delete it")
    return zipfile.ZipFile(io.BytesIO(data))


files = {}


def put(path, px):
    buf = io.BytesIO()
    Image.fromarray(px.astype(np.uint8), "RGBA").save(buf, "PNG", optimize=True)
    files[path] = buf.getvalue()


def each(z, base, rules):
    """Apply the first rule whose pattern matches each texture under base. None skips it."""
    used = set()
    for path in sorted(z.namelist()):
        if not (path.startswith(base) and path.endswith(".png")):
            continue
        rel = path[len(base):-4]
        for pattern, action in rules:
            if fnmatch.fnmatchcase(rel, pattern):
                used.add(pattern)
                if action:
                    try:
                        image = Image.open(io.BytesIO(z.read(path)))
                    except OSError:
                        break  # MineColonies ships an empty placeholder
                    put(path, action(np.array(image.convert("RGBA"))))
                    if path + ".mcmeta" in z.namelist():
                        files[path + ".mcmeta"] = z.read(path + ".mcmeta")
                break
    for pattern, _ in rules:
        if pattern not in used:
            sys.exit(f"{base}{pattern} matches nothing: the mod changed its textures")


def colonies():
    buttons = [("*button*disabled*", lambda p: button(p, "disabled")),
               ("*button*light_green*", lambda p: button(p, "green")),
               ("*button*blue*", lambda p: button(p, "blue")),
               ("*button*light_gray*", lambda p: button(p, "grey"))]
    plain = lambda p: ramp(p, PAPER)
    each(jar("minecolonies"), "assets/minecolonies/textures/gui/", [
        ("builderhut/builder_button_modular_*", plain),  # three parts of one button
        ("citizen/colonist_request_button*", plain),     # envelopes
        ("citizen/colonist_inventory_button", plain),
        *buttons,
        ("builderhut/builder_button*", button), ("citizen/colonist_button*", button),
        ("research/research_button*", button), ("citizen/detail_button", plain),
        ("button_x", button), ("chest", plain), ("scepterpermission", plain),
        ("builderhut/builder_paper*", paper), ("citizen/colonist_paper", paper),
        ("citizen/colonist_card", plain), ("clipboard", plain), ("dialog", plain),
        ("townhall_book", plain),
        ("citizen/*wax*", lambda p: ramp(p, SEAL, True, .55)),
        ("*wax*", lambda p: ramp(p, SEAL, True)),
        ("*ribbon*", lambda p: ramp(p, RIBBON, True)),
        ("builderhut/turn_page_*", lambda p: ramp(p, SEAL, True)),
        ("modules/tab_*", plain),
        ("gui[0-9]*", container), ("generic_108", container), ("furnace", lambda p: container(p, title=None)),
        ("crafting*", lambda p: container(p, title=(94, 6))), ("citizen_container", lambda p: container(p, title=(77, 7))),
    ])
    # Its animation file claims 64x32 for a 32x32 image, so the game shows the hut as missing.
    # A copy without that file works.
    hut = "assets/minecolonies/textures/block/cartographer_hutblock.png"
    files[hut] = jar("minecolonies").read(hut)
    each(jar("structurize"), "assets/structurize/textures/gui/", [
        ("buildtool/button_medium_disabled", lambda p: button(p, "disabled")),
        ("buildtool/button_medium", button), ("buildtool/back_medium", button),
        ("builderhut/builder_button_modular_*", plain),
        ("builderhut/builder_button*", button), ("builderhut/button_x", button),
        ("builderhut/builder_papper*", paper),  # sic
        ("builderhut/turn_page_*", lambda p: ramp(p, SEAL, True)),
    ])
    each(jar("blockui"), "assets/blockui/textures/gui/blockui_sprites/", [
        ("button", None),  # a test image
        ("button*disabled", lambda p: button(p, "disabled")), ("button*", button)])


def create():
    """The screens that Create Style Interface leaves partly bright grey."""
    def schedule(px):
        out = symbols(px, WOODEN)
        # Its title is dark grey and centred on a grey bar: make that bar paper
        bar = [r for r in runs((saturation(px) == 0)[:20, 20:150].all(1) & (px[:20, 60, 0] == 0xc6)) if r[1] >= 6]
        if not bar:
            sys.exit("create schedule_2: title bar not found")
        plate(out, 39, bar[0][0], 177, bar[0][1])
        return out
    each(jar("create"), "assets/create/textures/gui/", [
        ("filters", lambda p: symbols(p, WOODEN)), ("display_link", lambda p: symbols(p, WOODEN)),
        ("schedule_2", schedule)])


def ae2():
    each(jar("applied-energistics-2"), "assets/ae2/textures/guis/", [
        ("jei", None), ("skychest", None), ("interfacefluid", container),
        ("states", lambda p: brass_selection(greys(p, AE2_ICONS, 32))),
        ("*", lambda p: brass_selection(greys(p, AE2_WOOD, 32)))])
    files["assets/ae2/screens/common/palette.json"] = json.dumps({
        "$schema": "../schema.json",
        "palette": {"DEFAULT_TEXT_COLOR": "#" + CREAM, "MUTED_TEXT_COLOR": "#" + CREAM_DK,
                    "SELECTION_COLOR": "#" + BRASS, "TEXTFIELD_PLACEHOLDER": "#" + CREAM_DK,
                    "TEXTFIELD_SELECTION": "#FF" + BRASS_DK, "TEXTFIELD_ERROR": "#FF8A70",
                    "TEXTFIELD_TEXT": "#" + CREAM, "ERROR": "#FF8A70"}}, indent=2).encode()


def brass_selection(px):
    """AE2 marks what is selected in sky blue; use brass."""
    c = px[..., :3].astype(int)
    blue = (c[..., 2] > 200) & (c[..., 2] - c[..., 0] > 20) & (c[..., 1] > 150) & (px[..., 3] > 0)
    out = px.copy()
    out[blue] = ramp(px, {0: BRASS_DK, 0xa0: BRASS, 0xff: BRASS_LT})[blue]
    return out


def emi():
    each(jar("emi"), "assets/emi/textures/gui/", [
        ("background", lambda p: greys(p, WOODEN)), ("buttons", lambda p: greys(p, WOODEN))])


def supplementaries():
    """Drawn here in full; the mod's own textures are not used."""
    def screen(slots=(), plates=((5, 4, 166),)):
        px = np.zeros((256, 256, 4), int)
        panel(px, 0, 0, 176, 166)
        for p in plates:
            plate(px, *p)
        plate(px, 5, 70, 76)
        for row, y in enumerate((83, 101, 119, 141)):
            for col in range(9):
                slot(px, 7 + 18 * col, y)
        for s in slots:
            slot(px, *s)
        return px

    def frame(px, x, y, w, h, face):
        fill(px, x, y, w, h, DEEP)
        fill(px, x + 1, y + 1, w - 2, h - 2, BRASS)
        fill(px, x + 2, y + 2, w - 4, h - 4, face)

    gui = "assets/supplementaries/textures/gui/"
    put(gui + "sack_gui.png", screen())
    put(gui + "lunch_basket_gui.png", screen())
    px = screen()
    frame(px, 74, 34, 26, 26, WOOD)
    slot(px, 78, 38)
    put(gui + "pulley_block_gui.png", px)
    px = screen([(34, 32)], [(5, 4, 72)])
    frame(px, 84, 10, 56, 62, "51493a")
    put(gui + "notice_board_gui.png", px)
    one = np.zeros((18, 18, 4), int)
    slot(one, 0, 0)
    put(gui + "sprites/slot.png", one)


LICENSES = """Aeronautics & Colonies MMO UI

Made by scripts/ui-pack/build.py. Each folder under assets/ keeps the licence of the mod
it changes. Everything has been recoloured or redrawn, except MineColonies'
cartographer_hutblock.png, which is unchanged.

minecolonies, structurize, blockui   GPL-3.0, LDT Team
create                               MIT, Copyright (c) 2019 simibubi
emi                                  MIT, Emily Rose Ploszaj
ae2                                  CC BY-NC-SA 3.0, TeamAppliedEnergistics: no commercial use
supplementaries                      original drawings; contains nothing from the mod

Colours after Create's stock keeper. Full texts: https://spdx.org/licenses/
"""


def icon():
    px = np.zeros((64, 64, 4), int)
    panel(px, 0, 0, 64, 64)
    plate(px, 6, 7, 52)
    for y in (23, 41):
        for x in (5, 23, 41):
            slot(px, x, y)
    return np.kron(px, np.ones((2, 2, 1), int))


def main():
    for step in (create, colonies, ae2, emi, supplementaries):
        before = len(files)
        step()
        print(f"{step.__name__:16}{len(files) - before:4} files")
    put("pack.png", icon())
    files["pack.mcmeta"] = json.dumps({"pack": {
        "pack_format": 34, "description": "Wood, brass and paper for every screen"}}, indent=2).encode()
    files["LICENSES.txt"] = LICENSES.encode()
    OUT.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(files):  # fixed dates: the same input gives the same file
            z.writestr(zipfile.ZipInfo(path, (2027, 1, 1, 0, 0, 0)), files[path], zipfile.ZIP_DEFLATED)
    print(f"{OUT.relative_to(ROOT)}: {len(files)} files, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
