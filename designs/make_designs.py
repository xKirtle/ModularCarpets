"""
Starter carpet designs, painted procedurally: writes designs/<name>/{field,border}.png.

These are a starting point. Any design folder can be replaced by hand-painted images at any
time (see the README); this script only rewrites the designs listed in DESIGNS below, and only
when it is run, which the normal build does not do.

Run (Blender's bundled Python):
    blender --background --factory-startup --python designs/make_designs.py
    blender --background --factory-startup --python designs/make_designs.py -- hearth fjord

Array conventions (same as make_carpets.py): row 0 is the bottom of the image.
  field:  (n, n, 4); x/y in metres, the image repeats every n px (n must divide PX_PER_M)
  border: (PX_PER_M, width, 4); c = px from the carpet's outer edge, a = metres along the edge
Colours are sRGB 0..1. Valheim's look is muted and earthy: keep saturation low.
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "carpets"))
from make_carpets import PX_PER_M, save_rgba  # noqa: E402

N = PX_PER_M


# ---------------------------------------------------------------- helpers
def field_grid(px=N):
    """x, y in metres at pixel centres for a px-square field tile."""
    t = (np.arange(px) + 0.5) / N
    return np.meshgrid(t, t)


def border_grid(width):
    """c: px from the outer edge (pixel centre), a: metres along the edge."""
    return np.meshgrid(np.arange(width) + 0.5, (np.arange(N) + 0.5) / N)


def canvas(h, w, rgb):
    a = np.ones((h, w, 4), np.float32)
    a[..., :3] = rgb
    return a


def put(a, mask, rgb):
    a[mask, :3] = rgb


def cell(t, period):
    """Position inside a repeating cell, -0.5 .. 0.5."""
    return (t / period) % 1.0 - 0.5


def tri(t):
    """Triangle wave 0 -> 1 -> 0 over each unit of t."""
    return 1.0 - np.abs(2.0 * (t % 1.0) - 1.0)


def steps(t, n):
    """Quantise to n steps per unit: gives motifs the stepped edges of woven kilims."""
    return np.floor(t * n) / n


def periodic_noise(rng, h, w, gh, gw):
    """Smooth noise that tiles in both directions (bilinear over a wrapped gh x gw grid)."""
    g = rng.normal(0.0, 1.0, (gh, gw))
    y = (np.arange(h) + 0.5) * gh / h
    x = (np.arange(w) + 0.5) * gw / w
    y0, x0 = np.floor(y).astype(int), np.floor(x).astype(int)
    fy, fx = (y - y0)[:, None], (x - x0)[None, :]
    y0, x0, y1, x1 = y0 % gh, x0 % gw, (y0 + 1) % gh, (x0 + 1) % gw
    top = g[y0][:, x0] * (1 - fx) + g[y0][:, x1] * fx
    bot = g[y1][:, x0] * (1 - fx) + g[y1][:, x1] * fx
    return top * (1 - fy) + bot * fy


def wool(a, seed, amount=0.06):
    """Fibre speckle, soft blotches and a fine 2 px weave, all tileable."""
    rng = np.random.default_rng(seed)
    h, w = a.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    weave = np.where(((yy // 2) + (xx // 2)) % 2 == 0, 1.0, -1.0)
    f = 1.0 + amount * (0.6 * rng.normal(0.0, 1.0, (h, w)) + 0.7 * periodic_noise(rng, h, w, 8, max(1, w // 32)))
    f += 0.02 * weave
    a[..., :3] = np.clip(a[..., :3] * f[..., None], 0.0, 1.0)
    return a


# ---------------------------------------------------------------- designs
def hearth():
    """Madder red kilim: stepped lozenges in ochre, sawtooth border."""
    red, ochre, brown, cream = (0.45, 0.10, 0.07), (0.78, 0.55, 0.22), (0.20, 0.07, 0.05), (0.84, 0.75, 0.57)
    x, y = field_grid()
    f = canvas(N, N, red)
    fu, fv = cell(x, 0.5), cell(y, 0.5)
    d = steps(np.abs(fu), 16) + steps(np.abs(fv), 16)
    put(f, (d >= 0.30) & (d < 0.40), ochre)
    put(f, (d >= 0.14) & (d < 0.21), brown)
    put(f, d < 0.07, ochre)
    d2 = steps(np.abs(cell(x + 0.25, 0.5)), 16) + steps(np.abs(cell(y + 0.25, 0.5)), 16)
    put(f, d2 < 0.08, cream)

    c, a = border_grid(56)
    b = canvas(N, 56, red)
    put(b, c < 4, brown)
    put(b, (c >= 4) & (c < 7), ochre)
    band = (c >= 7) & (c < 31)
    put(b, band, brown)
    rel = (c - 7) / 24
    put(b, band & (rel < steps(tri(a * 8), 12)), ochre)     # 8 teeth per metre
    put(b, (c >= 31) & (c < 34), ochre)
    put(b, (c >= 37) & (c < 39), brown)
    return wool(f, 1), wool(b, 2)


def fjord():
    """Indigo with bone-white crosses; bone border with indigo chevrons."""
    indigo, bone, rust, blue, navy = ((0.12, 0.16, 0.28), (0.82, 0.78, 0.66), (0.60, 0.22, 0.12),
                                      (0.30, 0.40, 0.55), (0.07, 0.09, 0.16))
    x, y = field_grid(128)                                   # 0.5 m repeat
    f = canvas(128, 128, indigo)
    fu, fv = cell(x, 0.5), cell(y, 0.5)
    arm = ((np.abs(fu) < 0.06) & (np.abs(fv) < 0.22)) | ((np.abs(fv) < 0.06) & (np.abs(fu) < 0.22))
    put(f, arm, bone)
    put(f, (np.abs(fu) < 0.03) & (np.abs(fv) < 0.03), rust)
    put(f, np.abs(cell(x + 0.25, 0.5)) + np.abs(cell(y + 0.25, 0.5)) < 0.07, blue)

    c, a = border_grid(60)
    b = canvas(N, 60, indigo)
    put(b, c < 4, navy)
    band = (c >= 4) & (c < 44)
    put(b, band, bone)
    dist = np.abs((c - 4) / 40 - 0.5)
    s = np.abs(cell(a, 1 / 6))                               # chain of lozenges, 6 per metre
    put(b, band & (np.abs(s + dist - 0.42) < 0.09), indigo)
    put(b, band & (s + dist < 0.12), rust)
    put(b, (c >= 44) & (c < 48), rust)
    put(b, (c >= 48) & (c < 51), bone)
    return wool(f, 3), wool(b, 4)


def moss():
    """Forest green goose-eye twill (concentric stepped diamonds); striped rag-rug border."""
    g1, g2, gmid = (0.20, 0.28, 0.13), (0.32, 0.40, 0.20), (0.25, 0.33, 0.16)
    brown, tan, dgreen, cream = (0.18, 0.12, 0.07), (0.62, 0.48, 0.30), (0.14, 0.20, 0.09), (0.80, 0.74, 0.58)
    x, y = field_grid()
    f = canvas(N, N, g1)
    d = steps(np.abs(cell(x, 0.25)), 8) + steps(np.abs(cell(y, 0.25)), 8)
    put(f, (d * 4) % 1.0 < 0.5, g2)

    c, a = border_grid(52)
    b = canvas(N, 52, gmid)
    for lo, hi, rgb in [(0, 4, brown), (4, 14, tan), (14, 18, dgreen), (18, 26, cream),
                        (26, 30, dgreen), (30, 40, tan), (40, 44, brown)]:
        put(b, (c >= lo) & (c < hi), rgb)
    put(b, (c >= 19) & (c < 25) & (np.abs(cell(a, 1 / 16)) < 0.15), tan)   # stitched dashes
    return wool(f, 5), wool(b, 6)


def ashwool():
    """Undyed oatmeal wool with a charcoal tartan; charcoal border with a stitched line."""
    oat, char, dark, grey = (0.70, 0.65, 0.55), (0.30, 0.29, 0.27), (0.19, 0.18, 0.17), (0.50, 0.45, 0.38)
    x, y = field_grid()
    f = canvas(N, N, oat)
    gu, gv = np.abs(cell(x, 0.5)), np.abs(cell(y, 0.5))    # mirrored about every tile axis
    su, sv = (gu > 0.31) & (gu < 0.37), (gv > 0.31) & (gv < 0.37)
    put(f, su | sv, char)
    put(f, su & sv, dark)
    put(f, ((gu < 0.015) | (gv < 0.015)) & ~(su | sv), grey)

    c, a = border_grid(40)
    b = canvas(N, 40, oat)
    put(b, c < 28, char)
    put(b, (c >= 12) & (c < 15) & (np.abs(cell(a, 1 / 8)) < 0.25), oat)    # running stitch
    put(b, (c >= 32) & (c < 35), char)
    return wool(f, 7, 0.05), wool(b, 8, 0.05)


def jarl():
    """Plum-black with gold rosettes; interlocking chain border. For the great hall."""
    plum, gold, dimgold, wine, band = ((0.13, 0.08, 0.12), (0.76, 0.58, 0.26), (0.55, 0.42, 0.20),
                                       (0.45, 0.12, 0.18), (0.22, 0.06, 0.09))
    x, y = field_grid()
    f = canvas(N, N, plum)
    fu, fv = cell(x, 0.5), cell(y, 0.5)
    r, th = np.hypot(fu, fv), np.arctan2(fv, fu)
    put(f, (r > 0.26) & (r < 0.28), dimgold)
    put(f, r < 0.20 * (0.65 + 0.35 * np.cos(8 * th)), gold)
    put(f, r < 0.05, wine)
    put(f, np.abs(cell(x + 0.25, 0.5)) + np.abs(cell(y + 0.25, 0.5)) < 0.06, gold)

    c, a = border_grid(64)
    b = canvas(N, 64, plum)
    put(b, c < 4, dimgold)
    put(b, (c >= 8) & (c < 48), band)
    period = N / 10                                           # 10 links per metre
    along = (a * N) % period - period / 2
    ring = np.zeros(c.shape, bool)
    for k in (-1, 0, 1):                                      # radius 13 px > period / 2: links overlap
        ring |= np.abs(np.hypot(along + k * period, c - 28) - 13) < 2.5
    put(b, ring & (c >= 8) & (c < 48), gold)
    put(b, (c >= 51) & (c < 54), gold)
    return wool(f, 9), wool(b, 10)


DESIGNS = {"hearth": hearth, "fjord": fjord, "moss": moss, "ashwool": ashwool, "jarl": jarl}


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    names = argv or list(DESIGNS)
    for name in names:
        field, border = DESIGNS[name]()
        d = os.path.join(HERE, name)
        os.makedirs(d, exist_ok=True)
        save_rgba(field, os.path.join(d, "field.png"))
        save_rgba(border, os.path.join(d, "border.png"))
        print(f"[designs] {name}: field {field.shape[1]} px, border {border.shape[1]} px")


if __name__ == "__main__":
    main()
