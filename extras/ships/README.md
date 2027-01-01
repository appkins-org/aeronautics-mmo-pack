# Crewed ships

Four original sailing ships for Create High Seas, each built so its crew can live aboard.
The proportions follow the ships of Integrated Seven Seas: short, full hulls with an overhanging
stern and framed panels, under low sails that overlap. No blocks or files are copied from it.

![The four ships](preview/fleet.png)

| Ship | Crew | Size (length × height × beam) | Guns | Speed in test | Meals aboard |
|---|---|---|---|---|---|
| `saltwife` cutter | 4 | 36 × 36 × 13 | 2 | 2.8 blocks/s | 84 (7 days) |
| `red_carp` junk | 10 | 54 × 55 × 17 | 3 | 3.8 blocks/s | 216 (7 days) |
| `nightjar` corvette | 12 | 58 × 49 × 23 | 6 | 2.9 blocks/s | 260 (7 days) |
| `winter_stag` galleon | 18 | 65 × 56 × 27 | 8 | 3.1 blocks/s | 540 (10 days) |

`preview/` has an outside view, a side section and deck plans of each.

## What every ship must have

`designs.py` refuses a ship that breaks one of these:

- a bunk for each crew member, plus a sickbed
- three meals a day for the voyage, from at least 5 different MineColonies foods, 3 of them
  tier 3: what colonists in a level 5 home expect
- the cures for all three colonist diseases
- mess seats for half the crew at a time
- a walking route from the helm to every bunk, station, gun and garden
- light everywhere the crew can walk, so nothing spawns aboard
- sails High Seas accepts: flat, no holes, square sails pushing forward
- every block joined to the hull, or Sable would split the ship apart

All of them also carry a galley, water, a workshop, a vegetable bed and a hen coop.
The three larger ships have a separate powder store lit by sea lanterns.

The raw iron in the stern is ballast. Wind in the sails pushes the bow down, and the iron keeps
that under 2°. If you take it out, the ship sails nose-down.

## Sailing one

1. Put the `.nbt` files in a datapack under `data/ships/structure/` and run `/reload`.
2. In open, deep water, place the ship with its keel 3 blocks under the surface block:
   `/place template ships:saltwife <x> <y> <z>`. The bow points east.
3. Assemble the whole box: `/sable assemble area <from> <to>`. It sails at once.
4. Click the swivel bearing at the stern with an empty hand to free the rudder, then steer
   with the wheel.
5. Each gun has two levers: the outboard one runs it out, the inboard one fires it.

Never place a ship over one that is already there. Pasting over an engaged rudder bearing
crashed the test server.

## Changing them

```bash
python3 scripts/ships/designs.py extras/ships            # check and rebuild the templates
python3 scripts/ships/render.py extras/ships/preview     # redraw, needs Pillow
```
