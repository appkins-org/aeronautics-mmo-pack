"""Four original crewed ships for Create High Seas. Run: python3 designs.py <output dir>"""
import json
import os
import sys

from shipkit import Ship

MOON = ["..ooo.", ".oo...", "oo....", "oo....", "oo...o", ".ooooo", "..ooo."]
STAG = ["g..g.g..g", "gg.g.g.gg", ".ggg.ggg.", "...ggg...", "..ggggg..", "...ggg...", "....g...."]
STAR = ["..#..", ".###.", "#####", ".###.", "..#.."]


def saltwife():
    """A four-hand lateen cutter. Everyone sleeps, eats and works in one cabin."""
    s = Ship("saltwife", 4, 31, 5, 5, dict(hull="spruce_planks", panel="oak_planks", low="spruce_planks", wale="stripped_dark_oak_wood", keel="dark_oak_planks",
             rib="stripped_spruce_log", edge="dark_oak", lowstair="spruce", lid="spruce", flag="light_blue_wool",
             deck="birch_planks", trim="dark_oak_planks", bulk="oak_planks", mast="stripped_oak_log", wood="spruce"), rake=5, rail=1, bow=.5)
    s.ballast(3, 13)
    s.steering(5)
    s.mast(16, 32)
    # cabin, one floor
    s.bulkhead(11, 1)
    s.bulkhead(21, 1)
    s.room("berth and sickbay", 5, 10, 1)
    s.bunks(1, 6, 1, 4, "light_gray")
    s.sickbay(-1, 6, 1)
    s.line(-1, 9, 1, ["cartography_table"])
    s.room("galley and mess", 12, 20, 1)
    s.galley(-1, 12, 1)
    s.mess(-1, 17, 1)
    s.companion(16, 1, 1, 1, z0=2)
    s.pantry(1, 12, 1, 3)
    s.room("workshop and stores", 22, 26, 1)
    s.line(1, 22, 1, ["crafting_table", ("stonecutter", dict(facing="in"), None)])
    s.line(-1, 22, 1, [("loom", dict(facing="in"), None), [s.barrel(("create_high_seas:white_sail", 32), ("minecraft:string", 32))] * 2])
    # deck
    s.planter(-1, 6, 5, 5, "carrots")
    s.pen(1, 7, 4)
    s.gun(22, 1)
    s.gun(22, -1)
    s.bows("stripped_dark_oak_wood")
    s.bowsprit(7)
    s.deck_lights((4, 13, 20, 26))
    # rig
    s.lateen(16, 1, 17, 8, 23, ["gray", "white", "white", "white", "white", "white"], lead=1, emblem=STAR)
    s.jib(19, 9, 15, "white")
    s.finish()
    return s


def red_carp():
    """A three-masted junk. The crew farms the poop and sells what it does not eat."""
    s = Ship("red_carp", 10, 50, 7, 9, dict(hull="spruce_planks", panel="spruce_planks", low="dark_oak_planks", wale="stripped_dark_oak_wood", keel="dark_oak_planks",
             rib="dark_oak_log", edge="dark_oak", lowstair="dark_oak", lid="dark_oak", flag="red_wool",
             deck="spruce_planks", trim="dark_oak_planks", bulk="stripped_spruce_wood", mast="dark_oak_log", wood="dark_oak"), bow=.5, rake=7, rail=1)
    s.ballast(3, 20)
    s.floor(5)
    s.castle(0, 14)
    s.steering(13)
    s.forecastle(41)
    s.mast(9, 44, base=14)
    s.mast(23, 50, nest=49)
    s.mast(37, 35)
    # hold
    s.bulkhead(13, 1)
    s.bulkhead(29, 1)
    s.room("powder store", 7, 12, 1)
    s.magazine(1, 8, 1, 3)
    s.armoury(-1, 8, 1)
    s.room("cargo hold", 14, 28, 1)
    s.cargo(1, 14, 1, 6, [("minecraft:bamboo", 64), ("minecraft:porkchop", 16)])
    s.cargo(-1, 14, 1, 9, [("minecraft:red_wool", 32), ("minecraft:copper_ingot", 32)])
    s.companion(24, 1, 1, 1, z0=2)
    s.room("dry stores", 30, 38, 1)
    s.pantry(1, 30, 1, 4)
    s.workshop(-1, 30, 1)
    # lower deck
    s.bulkhead(16, 5)
    s.bulkhead(32, 5)
    s.room("crew berths", 5, 15, 5)
    s.bunks(1, 6, 5, 6, "red")
    s.bunks(-1, 6, 5, 3, "red")
    s.room("galley and mess", 17, 31, 5)
    s.galley(-1, 17, 5)
    s.mess(-1, 24, 5)
    s.mess(-1, 28, 5)
    s.companion(17, 5, 1, 1, z0=3)
    s.line(1, 29, 5, [("water_cauldron", {"level": 3}, None), "composter"])
    s.room("sickbay", 33, 44, 5)
    s.sickbay(1, 34, 5)
    # cabin
    s.room("master's cabin", 2, 13, 9)
    s.bunks(1, 4, 9, 1, "black", "bunk", upper=False)
    s.line(-1, 4, 9, ["cartography_table", ["bookshelf", "bookshelf"], ("lectern", dict(facing="in", has_book=False, powered=False), None), s.barrel(("minecraft:emerald", 24), ("minecraft:map", 2))])
    # deck
    s.planter(-1, 3, 13, 5, "potatoes")
    s.planter(1, 3, 13, 5, "carrots")
    s.pen(1, 32, 4)
    for x in (24, 28):
        s.gun(x, -1)
    s.gun(28, 1)
    s.bows("red_terracotta", "acacia_fence")
    s.bowsprit(6, 2)
    s.deck_lights((16, 20, 26, 31, 36, 44))
    # rig: the fans overlap, on alternate sides of their masts
    s.lug(9, 0, 15, 18, 28, 12, ["black", "gray", "red", "gray", "black"], "brown", plane=1)
    s.lug(23, 11, 34, 15, 38, 16, ["black", "black", "gray", "black", "black"], "brown", plane=-1)
    s.lug(37, 31, 47, 14, 22, 9, ["black", "red", "red", "black"], "brown", plane=1, bands=4)
    s.finish(lids=(5,))
    return s


def nightjar():
    """A twelve-hand raider corvette: two masts of square canvas, a driver aft and eight guns."""
    s = Ship("nightjar", 12, 49, 7, 9, dict(hull="dark_oak_planks", panel="spruce_planks", low="dark_oak_planks", wale="purple_concrete", keel="dark_oak_planks",
             rib="dark_oak_log", edge="dark_oak", lowstair="dark_oak", lid="dark_oak", flag="purple_wool",
             deck="spruce_planks", trim="dark_oak_planks", bulk="dark_oak_planks", mast="oak_wood", wood="spruce"), bow=.52, rake=7)
    s.ballast(3, 16, 2)
    s.floor(5)
    s.castle(0, 13)
    s.steering(13)
    s.forecastle(40)
    s.mast(19, 45, nest=44)
    s.mast(33, 41, nest=40)
    # hold
    s.bulkhead(13, 1)
    s.bulkhead(27, 1)
    s.room("powder store", 7, 12, 1)
    s.magazine(1, 8, 1, 3)
    s.armoury(-1, 8, 1)
    s.room("plunder hold", 14, 26, 1)
    s.cargo(-1, 14, 1, 10, [("minecraft:gold_ingot", 8), ("minecraft:iron_ingot", 24), ("minecraft:leather", 16)])
    s.cargo(1, 14, 1, 6, [("minecraft:coal", 48), ("minecraft:white_wool", 32)])
    s.companion(22, 1, 1, 1, z0=2)
    s.room("dry stores", 28, 37, 1)
    s.pantry(1, 28, 1, 5)
    s.workshop(-1, 28, 1)
    # lower deck
    s.bulkhead(16, 5)
    s.bulkhead(30, 5)
    s.room("crew berths", 5, 15, 5)
    s.bunks(1, 6, 5, 6, "purple")
    s.bunks(-1, 6, 5, 5, "purple")
    s.room("galley and mess", 17, 29, 5)
    s.galley(-1, 17, 5)
    s.mess(-1, 23, 5)
    s.mess(-1, 26, 5)
    s.companion(17, 5, 1, 1, z0=3)
    s.mess(1, 26, 5)
    s.room("sickbay", 31, 43, 5)
    s.sickbay(1, 32, 5)
    s.line(-1, 32, 5, [("water_cauldron", {"level": 3}, None), "composter"])
    # cabin
    s.room("captain's cabin", 2, 12, 9)
    s.bunks(1, 4, 9, 1, "black", "bunk", upper=False)
    s.line(-1, 4, 9, ["cartography_table", ["bookshelf", "bookshelf"], ("lectern", dict(facing="in", has_book=False, powered=False), None), s.barrel(("minecraft:emerald", 32), ("minecraft:diamond", 2))])
    # deck
    for x in (23, 26, 29):
        for side in (1, -1):
            s.gun(x, side)
    s.planter(1, 3, 13, 5, "carrots")
    s.pen(-1, 34, 4)
    s.bows("blackstone", "dark_oak_fence")
    s.bowsprit(11)
    s.deck_lights((17, 21, 28, 33, 38, 44))
    # rig
    s.square(19, 15, 29, 11, 9, "black", "gray", arch=3, emblem=MOON)
    s.square(19, 31, 41, 9, 6, "purple", "black", arch=2)
    s.square(33, 15, 27, 10, 8, "black", "gray", arch=3)
    s.square(33, 29, 38, 8, 5, "purple", "black", arch=2)
    s.lateen(19, 4, 17, 18, 14, ["gray", "black", "black"], lead=1)
    s.jib(37, 16, 17, "black")
    s.shrouds(19, 44)
    s.shrouds(33, 40)
    s.finish(lids=(5,))
    return s


def winter_stag():
    """An eighteen-hand galleon with three decks, a full sickbay and a winter's stores."""
    s = Ship("winter_stag", 18, 56, 8, 13, dict(hull="dark_oak_planks", panel="birch_planks", low="spruce_planks", wale="dark_oak_planks", keel="dark_oak_planks",
             rib="dark_oak_log", edge="dark_oak", lowstair="spruce", lid="dark_oak", flag="yellow_wool",
             deck="oak_planks", trim="dark_oak_planks", bulk="spruce_planks", mast="oak_wood", wood="spruce"), bow=.48, rake=8, days=10)
    s.ballast(3, 18, 2)
    s.floor(5)
    s.floor(9)
    s.castle(0, 15)
    s.steering(17)
    s.forecastle(46)
    s.mast(9, 42, base=18)
    s.mast(25, 52, nest=51)
    s.mast(39, 46, nest=45)
    # hold
    s.bulkhead(14, 1)
    s.bulkhead(31, 1)
    s.room("powder store", 7, 13, 1)
    s.magazine(1, 8, 1, 4)
    s.armoury(-1, 8, 1)
    s.room("cargo hold", 15, 30, 1)
    s.cargo(-1, 15, 1, 14, [("minecraft:iron_ingot", 32), ("minecraft:white_wool", 32), ("minecraft:lapis_lazuli", 16)])
    s.cargo(1, 15, 1, 9, [("minecraft:wheat", 64), ("minecraft:coal", 48)])
    s.companion(26, 1, 1, 1, z0=2)
    s.room("dry stores", 32, 43, 1)
    s.pantry(1, 32, 1, 5)
    s.line(-1, 32, 1, [[s.barrel(("minecraft:cooked_cod", 64))] * 2 for _ in range(4)])
    # berth deck
    s.bulkhead(18, 5)
    s.bulkhead(33, 5)
    s.room("crew berths", 5, 17, 5)
    s.bunks(1, 6, 5, 10, "blue")
    s.bunks(-1, 6, 5, 7, "blue")
    s.room("galley and mess", 19, 32, 5)
    s.galley(-1, 19, 5)
    s.mess(-1, 26, 5)
    s.mess(-1, 29, 5)
    s.companion(19, 5, 1, 1, z0=3)
    s.mess(1, 29, 5)
    s.room("sickbay", 34, 47, 5)
    s.sickbay(1, 35, 5)
    s.bunks(1, 39, 5, 1, "white", "sick bed", upper=False)
    s.line(-1, 35, 5, [("water_cauldron", {"level": 3}, None), "composter"])
    # gun deck
    s.bulkhead(16, 9)
    s.room("workshop", 5, 15, 9)
    s.workshop(1, 6, 9)
    s.line(1, 11, 9, [("anvil", dict(facing="east"), None), ("blast_furnace", dict(facing="in", lit=False), None)])
    s.line(-1, 6, 9, [s.barrel(("minecraft:spruce_log", 64)), s.barrel(("minecraft:iron_ingot", 32))])
    s.room("gun deck", 17, 48, 9)
    s.companion(27, 9, 1, 1, z0=3)
    for x in (20, 24, 33, 36):
        s.gun(x, 1, f=9)
        s.gun(x, -1, f=9)
    # cabin
    s.room("captain's cabin", 2, 14, 13)
    s.bunks(1, 4, 13, 1, "light_blue", "bunk", upper=False)
    s.line(-1, 4, 13, ["cartography_table", ["bookshelf", "bookshelf"], ["bookshelf", "bookshelf"], ("lectern", dict(facing="in", has_book=False, powered=False), None), s.barrel(("minecraft:emerald", 48), ("minecraft:diamond", 4))])
    # deck
    s.planter(1, 3, 17, 5, "wheat")
    s.planter(-1, 3, 17, 5, "carrots")
    s.planter(-1, 27, 13, 7, "potatoes")
    s.pen(1, 34, 5)
    s.bows("calcite", "birch_fence")
    s.bowsprit(11)
    s.deck_lights((18, 22, 26, 33, 42, 50))
    # rig
    s.square(25, 19, 35, 13, 10, "white", "light_gray", arch=4, emblem=STAG)
    s.square(25, 37, 48, 10, 6, "white", "light_blue", arch=2)
    s.square(39, 19, 31, 12, 9, "white", "light_gray", arch=3)
    s.square(39, 33, 43, 9, 5, "white", "light_blue", arch=2)
    s.lateen(9, 1, 19, 22, 20, ["light_gray", "white", "white", "white"], lead=1)
    s.jib(43, 20, 18, "white")
    s.shrouds(25, 51)
    s.shrouds(39, 45)
    s.finish(lids=(5, 9))
    return s


ALL = [saltwife, red_carp, nightjar, winter_stag]

if __name__ == "__main__":
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    failed = False
    for make in ALL:
        s = make()
        bad, info = s.check()
        s.save(os.path.join(out, s.name + ".nbt"))
        print(s.name, json.dumps(info))
        for b in bad[:12]:
            failed = True
            print("   FAIL", b)
    sys.exit(failed)
