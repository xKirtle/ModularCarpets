# Vanilla Valheim stair geometry (patch 1.0.32, Unity 6000.0.85f2)

Measured from the AssetRipper export in `ValheimRipped/` (prefabs plus decoded mesh vertices).
All values are in metres, in the stair prefab's local space:

- **X** = width (left/right)
- **Y** = up; 0 is the bottom of the stair
- **Z** = depth; **+Z is the bottom/front** of the stair and **-Z is the top/back**, so you climb toward -Z

Every stair rises **1.0 m** over **2.0 m** of depth (Z +1 to -1).

## Snap points (all stairs)

| Stair | Bottom snaps (y=0, z=+1) | Top snaps (y=1, z=-1) | Extra |
|---|---|---|---|
| wood_stair | x = ±1 | x = ±1 | — |
| stone_stair, piece_grausten_stonestair, blackmarble_stair | x = ±1 | x = ±1 | "inner" snaps at y=0, z=-1, x=±1 |
| ashwood_stair (1 m wide) | x = -0.5, 0, +0.5 | x = -0.5, 0, +0.5 | — |

A carpet piece that copies these snap points will snap exactly onto the stair.

## Wood stair: `wood_stair` (2 m wide, open plank treads, no risers)

The planks are 0.1 m thick and about 0.5 m deep. The spacing is hand-placed and uneven:

| Tread | Top surface y | Z range (front..back) |
|---|---|---|
| 1 (bottom) | 0.22 | +0.949 .. +0.467 |
| 2 | 0.48 | +0.454 .. -0.028 |
| 3 | 0.80–0.81 | -0.018 .. -0.500 |
| 4 (top) | 1.05 | -0.535 .. -1.017 |

Two diagonal side stringers run along x ≈ ±0.69. The top tread sits 5 cm *above* the 1.0 m snap height.

## Ashwood stair: `ashwood_stair` (1 m wide, x -0.51..0.51, open treads)

Same layout as the wood stair, but 1 m wide and with slightly different heights:

| Tread | Top surface y | Z range |
|---|---|---|
| 1 | ~0.20–0.22 | +0.97 .. +0.43 |
| 2 | ~0.49–0.51 | +0.48 .. -0.06 |
| 3 | ~0.79–0.82 | 0.00 .. -0.54 |
| 4 | ~1.05–1.09 | -0.50 .. -1.05 |

## Stone / grausten / black marble (2 m wide, solid, uniform)

Stone and grausten share the mesh `stonestair2`. Black marble uses its own mesh with the same profile.

- **8 steps**, each with **0.125 m rise** and **0.25 m run**
- Step *n* (1..8): top at y = 0.125·n, from z = 1 - 0.25·(n-1) to z = 1 - 0.25·n
- The stone mesh has a ~1 cm bevel on each step nose. The mesh's x extent is ±1.021 (a slight overhang).

## Notes for the stair-carpet generator

- **Decision: stair carpets are only made for the solid stairs** (stone, grausten, black marble). Wood and ashwood get none, because carpet doesn't suit open plank treads. The wood/ashwood tables above are kept for reference only.
- One generator profile is enough: 8 × (0.125 rise, 0.25 run), 2 m wide. The zig-zag has treads *and* risers.
- Lift the carpet about 0.005–0.01 m above each surface to avoid z-fighting.
- Vanilla has a stair rug prop, `Morkhalla_Rug_stair`, sized for the large Morkhalla stairs (not buildable). It's a useful visual and material reference, but its dimensions don't apply here.
