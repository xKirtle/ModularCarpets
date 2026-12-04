# Modular Carpets (Valheim)

A BepInEx + Jötunn mod that adds modular carpets to the hammer's Furniture tab:

- **Flat 2×2 carpet tile**: snaps edge to edge.
- **Stair runner**: follows the zig-zag of the stone, grausten and black marble stairs and snaps
  directly onto them. Open wood/ashwood stairs are intentionally not supported.

Each carpet is a clone of the vanilla straw rug with its model swapped out, so health, comfort,
burning, sounds and effects behave like a vanilla rug.

## Layout

| Path | What |
|---|---|
| `carpets/make_carpets.py` | Blender script that generates the meshes (run headless) |
| `CarpetsUnity/` | Unity 6000.0.85f2 project (Valheim 1.0.32's Unity version). Builds the prefabs and `carpets` AssetBundle |
| `CarpetsUnity/Assets/Carpets/Textures/` | Carpet designs: `carpet_<design>.png`, optional `carpet_<design>_normal.png` |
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

## Adding a design

Drop `carpet_<design>.png` into `CarpetsUnity/Assets/Carpets/Textures/` and run
`.\build.ps1 -SkipBlender`. Every design automatically gets a floor tile and a stair runner.

Texture rules:
- U runs across the carpet's width and is clamped, so side borders belong at the left and right edges.
- V runs along its length and repeats. A floor tile covers 1.0 V and a stair runner 1.5 V, so for
  seamless joins the pattern must repeat every 0.5 V (1 m).

## Legal

Never commit Valheim's own assets. The AssetRipper export (`ValheimRipped/`) is reference material
only and is git-ignored.
