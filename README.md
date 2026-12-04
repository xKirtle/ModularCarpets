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

Every design gets all of these in the hammer's **Carpets** tab:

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

## Adding a design

Create `designs/<design>/` with two images and run `.\build.ps1`:

- `field.png`: the tileable middle pattern at 256 px per metre. Its size must divide 256 px, so the
  pattern repeats every 1 m, ½ m or ¼ m; that keeps stairs and floors aligned. Pieces rotate
  around a corner of the image, so the pattern must look the same mirrored and turned 90° about
  that corner (motifs centred on the corners or the middle of the image work).
- `border.png`: the ribbon's cross-section. Column 0 is the carpet's outer edge; the width is the
  ribbon width (48 px ≈ 19 cm). The height must be 256 px (repeats every 1 m), and it must read the
  same top-to-bottom as bottom-to-top, since pieces can be laid either way round. Keep the last
  columns the field's background colour so the ribbon blends in.

The build warns when a design breaks either symmetry rule. It also writes
`carpets/preview_designs.png`, a top-down swatch of every design as a room rug and a runner.

`designs/make_designs.py` paints the designs procedurally as a motif plus a palette. The palettes
are matched to colours sampled from Valheim's own materials (listed at the top of the script):

| Design | Motif | Suits |
|---|---|---|
| red_jute, blue_jute | plain jute weave, striped hem | wood, core wood; matches the vanilla jute carpets |
| jarl | rosettes + ring chain, gold on plum-black | black marble, darkwood, ashwood |
| crimson_jarl, azure_jarl | the same on red / blue jute grounds | black marble, stone, wood |
| grausten | the same in roof terracotta on bone | grausten, stone |

The build doesn't run it; run it only to regenerate those designs, and replace any of them with
hand-painted images whenever you like:

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --factory-startup --python designs/make_designs.py
```

`carpets/make_carpets.py` composes one texture per piece kind (`carpet_<design>__<kind>.png`).
Each kind is described by the outline of the whole carpet around the tile (`KINDS`), and the
ribbon is drawn within ribbon width of that outline: mitred where it closes, wrapped where it
turns inward. A new piece shape is a new outline entry plus a line in the mod's `Variants` table. The previews it renders
(`carpets/preview_*.png`) show a sample layout of every piece.

## Legal

Never commit Valheim's own assets. The AssetRipper export (`ValheimRipped/`) is reference material
only and is git-ignored.
