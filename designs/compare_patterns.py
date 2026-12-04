"""
Side-by-side comparison of pattern functions at in-game resolution, for trying variations before
adding them: one row per pattern function, one column per colour, each cell one 2 x 2 m outer
corner piece painted exactly like the mod (full-res mask averaged 2 x 2, i.e. 128 px per metre).

    blender --background --factory-startup --python designs/compare_patterns.py -- \
        crosses crosses_bold leather troll redjute wolf

Arguments: pattern function names from make_designs.py, then palette ids. Writes
carpets/preview_compare.png and carpets/preview_compare.txt (row and column labels, for
designs/label_compare.ps1).
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "carpets"))
import make_carpets as mc  # noqa: E402
import make_designs as md  # noqa: E402

KIND, DOWNSCALE, GAP, LEFT, TOP = "outer_corner", 2, 24, 190, 34


def mask_rgba(mask):
    a = np.ones(mask.role.shape + (4,), np.float32)
    a[..., :3] = (mask.code() / 255.0)[..., None]
    return a


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    palettes = {p[0]: p for p in mc.load_palettes()}
    funcs = [a for a in args if a not in palettes]
    cols = [palettes[a] for a in args if a in palettes] or list(palettes.values())[:4]

    cells = []
    for name in funcs:
        field, border, fibre = getattr(md, name)(seed=7)
        code = mc.to_code(mc.compose(mask_rgba(field), mask_rgba(border), KIND))
        row = []
        for _, _, _, colours in cols:
            a = mc.colourise(code, fibre, colours)
            h, w = a.shape[:2]
            row.append(a.reshape(h // DOWNSCALE, DOWNSCALE, w // DOWNSCALE, DOWNSCALE, 4).mean(axis=(1, 3)))
        cells.append(row)

    ch, cw = cells[0][0].shape[:2]
    H = TOP + len(funcs) * (ch + GAP) + GAP
    W = LEFT + len(cols) * (cw + GAP)
    img = np.full((H, W, 4), 0.30, np.float32)
    img[..., 3] = 1.0
    for i, row in enumerate(cells):
        top = TOP + GAP + i * (ch + GAP)
        y0 = H - top - ch                                    # row 0 is the bottom of the image
        for j, a in enumerate(row):
            x0 = LEFT + j * (cw + GAP)
            img[y0:y0 + ch, x0:x0 + cw] = a
    out = os.path.join(mc.HERE, "preview_compare.png")
    mc.save_rgba(img, out)
    with open(os.path.join(mc.HERE, "preview_compare.txt"), "w", encoding="utf-8") as fh:
        fh.write(f"{LEFT} {TOP} {GAP} {cw} {ch}\n")
        fh.write("|".join(funcs) + "\n")
        fh.write("|".join(p[2] for p in cols) + "\n")
    print(f"[compare] {len(funcs)} patterns x {len(cols)} colours -> {out}")


if __name__ == "__main__":
    main()
