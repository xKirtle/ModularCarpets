# Modular Carpets (Valheim)

A BepInEx + Jötunn mod that adds modular carpets to the hammer's own **Carpets** tab: floor tiles
with ends, corners and junctions, and stair runners that follow the zig-zag of the stone, grausten
and black marble stairs and snap directly onto them. Open wood/ashwood stairs are intentionally not
supported.

Each carpet is a clone of the vanilla straw rug with its model swapped out, so health, comfort,
burning, sounds and effects behave like a vanilla rug.

## Layout

| Path | What |
|---|---|
| `designs/<design>/` | Carpet designs: `field.png` + `border.png` |
| `carpets/make_carpets.py` | Blender script (run headless) that generates the meshes and composes the piece textures |
| `CarpetsUnity/` | Unity 6000.0.85f2 project (Valheim 1.0.32's Unity version). Builds the prefabs and `carpets` AssetBundle |
| `CarpetsMod/` | The BepInEx plugin (C#, .NET Framework 4.7.1, bundle embedded) |
| `build.ps1` | Full build: Blender → Unity → MSBuild (`-Deploy` copies the DLL to the mod profile) |
| `stair_dimensions.md` | Measured vanilla stair geometry and snap points |

## Building

Requirements: Blender 5.3, Unity 6000.0.85f2, Visual Studio 2022 (MSBuild), and a BepInEx profile
with Jötunn installed. All paths are parameters of `build.ps1`.

```powershell
.\build.ps1            # build everything
.\build.ps1 -Deploy    # build and copy into the "Carpets Test" r2modman profile
```

The "Carpets Test" profile holds only BepInEx and Jötunn. In r2modman, select it and click
**Start modded**.

## Pieces

Every pattern (jute, twill, tartan, crosses, kilim, jarl) gets all of these in the hammer's
**Carpets** tab:

| Piece | Mesh | Ribbon (border) |
|---|---|---|
| Carpet | 2×2 | both sides |
| Carpet end | 2×2 | both sides + one end |
| Carpet corner | 2×2 | two adjacent sides, turning around the outside |
| Carpet T-junction | 2×2 | one side; inner corners toward the branches |
| Carpet crossing | 2×2 | inner corners only |
| Carpet edge | 2×2 | one side |
| Carpet outer corner | 2×2 | two adjacent sides, without the inner-corner square |
| Carpet edge, inner corner left / right | 2×2 | one side + an inner-corner square at the far edge |
| Carpet fill | 2×2 | none |
| Wide-to-narrow reducer | 4×2 | 4 m wide carpet narrows to a centred regular carpet |
| Stair runner | stone stair | both sides |
| Stair runner, left / right edge | stone stair | one side (left/right walking up) |
| Stair runner, fill | stone stair | none |

The edge, outer corner, inner-corner and fill pieces combine into carpets of any width or shape:
two edges side by side make a 4 m carpet, a field of fills bordered by edges and outer corners
makes a room rug, and the inner-corner pieces join a wide carpet to a branch. Stair runners can't
be mirrored by rotating, so their edge comes in a left and a right version.

The reducer has snap points every metre along its long edges, so carpets attach centred or flush
with either side.

## Colours

Colour is chosen while building, not per piece: with a carpet selected in the hammer, press
**G** (configurable) to cycle through the colours you have unlocked. The ghost, the piece's
description and its recipe follow the choice. A placed carpet keeps its colour in the world save,
synced to every player.

Each colour belongs to a crafting material, in progression order (`designs/palettes.txt`):
leather, deer hide, troll hide, Bjørn hide, wolf pelt, linen, red jute, carapace, blue jute and
asksvin hide. Leather is always available; the others unlock once you have picked up their
material, and add a little of it to the recipe (1 for 2×2 pieces, 2 for the reducer and stair
runners), which deconstructing refunds. With the no-cost cheat every colour is available.

The ground colours are sampled from the materials' own game textures; each palette fills four
roles: `ground`, `deep` (hems, bands), `motif` and `accent`. A new colour is one line in
`palettes.txt`.

## Adding a pattern

Patterns are colour-role masks, not pictures: the mod paints them in the chosen colour at runtime
(`CarpetsMod/CarpetPainter.cs`), so the bundle holds each pattern once rather than once per colour.
`designs/make_designs.py` paints them procedurally; a new pattern is a function there. Run it, then
`.\build.ps1`:

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --factory-startup --python designs/make_designs.py
```

Each `designs/<pattern>/` holds greyscale masks (value = code / 255, code = role × 64 + shade,
where shade 32 is the palette colour as is) and a fibre texture:

- `field.png`: the tileable middle pattern at 256 px per metre. Its size must divide 256 px, so the
  pattern repeats every 1 m, ½ m or ¼ m; that keeps stairs and floors aligned. Pieces rotate
  around a corner of the image, so the pattern must look the same mirrored and turned 90° about
  that corner (motifs centred on the corners or the middle of the image work).
- `border.png`: the ribbon's cross-section. Column 0 is the carpet's outer edge; the width is the
  ribbon width. The height must be 256 px (repeats every 1 m), and it must read the same
  top-to-bottom as bottom-to-top, since pieces can be laid either way round. Keep the last
  columns ground so the ribbon blends in.
- `noise.png`: 256 × 256 fibre brightness (value / 255 + 0.5), symmetric like the field.

The build warns when a pattern breaks either symmetry rule. It also writes
`carpets/preview_designs.png`: every pattern (rows) in every colour (columns) as a room rug.

`carpets/make_carpets.py` composes one mask per piece kind (`carpet_<pattern>__<kind>.png`).
Each kind is described by the outline of the whole carpet around the tile (`KINDS`), and the
ribbon is drawn within ribbon width of that outline: mitred where it closes, wrapped where it
turns inward. A new piece shape is a new outline entry plus a line in the mod's `Variants` table.
The 3D previews it renders (`carpets/preview_*.png`) show a sample layout of every piece.

## Legal

Never commit Valheim's own assets. The AssetRipper export (`ValheimRipped/`) is reference material
only and is git-ignored.
