"""
Carpet designs, painted procedurally: writes designs/<name>/{field,border}.png.

A design is a motif (how it is drawn) plus a palette (which colours). Palettes are matched to
Valheim's own materials, sampled from the game's textures (raw texture colours, which is what
our carpets are compared against under the same rug shader):

    red jute      0.44 0.15 0.12     blue jute     0.04 0.30 0.41
    wood          0.36 0.27 0.17     core wood     0.46 0.34 0.23
    darkwood      0.28 0.22 0.14     ashwood       0.19 0.16 0.14
    stone         0.49 0.48 0.48     grausten      0.33 grey, roofs ~0.26 0.18 0.15 (terracotta)
    black marble  0.17 - 0.25 neutral near-black

Any design folder can be replaced by hand-painted images at any time (see the README); this
script only rewrites the designs listed in DESIGNS below, and only when it is run, which the
normal build does not do.

Run (Blender's bundled Python):
    blender --background --factory-startup --python designs/make_designs.py
    blender --background --factory-startup --python designs/make_designs.py -- jarl red_jute

Array conventions (same as make_carpets.py): row 0 is the bottom of the image.
  field:  (n, n, 4); x/y in metres, the image repeats every n px (n must divide PX_PER_M)
  border: (PX_PER_M, width, 4); c = px from the carpet's outer edge, a = metres along the edge
Colours are sRGB 0..1. Pieces are rotated and laid either way round, so fields must look the
same mirrored and turned 90 degrees, and borders the same in both directions (the build checks).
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


def symmetrise(n, square):
    """Average noise over the symmetries pieces use (field: mirrors + 90-degree turns; border:
    flipped along its length), so rotated neighbours meet without a brightness step."""
    if square:
        n = (n + n[::-1] + n[:, ::-1] + n[::-1, ::-1]) / 4
        n = (n + n.T) / 2
    else:
        n = (n + n[::-1]) / 2
    return n / (n.std() + 1e-6)


def wool(a, seed, amount=0.06, weave=0.02, weave_px=2):
    """Fibre speckle, soft blotches and a fine checker weave, all tileable and symmetric."""
    rng = np.random.default_rng(seed)
    h, w = a.shape[:2]
    square = h == w
    yy, xx = np.mgrid[0:h, 0:w]
    checker = np.where(((yy // weave_px) + (xx // weave_px)) % 2 == 0, 1.0, -1.0)
    speckle = symmetrise(rng.normal(0.0, 1.0, (h, w)), square)
    # fine mottling (~3 cm): coarse blotches turn into a visible grid once symmetrised
    mottle = symmetrise(periodic_noise(rng, h, w, 32, 32 if square else 2), square)
    f = 1.0 + amount * (0.7 * speckle + 0.5 * mottle)
    f += weave * checker
    a[..., :3] = np.clip(a[..., :3] * f[..., None], 0.0, 1.0)
    return a


def shade(rgb, k):
    return tuple(min(1.0, c * k) for c in rgb)


# ---------------------------------------------------------------- motifs
def jute(p, seed):
    """Plain coarse jute like the vanilla jute carpets, with a striped hem.
    p: base, hem (outer edge), stripe (thin contrasting line)."""
    f = wool(canvas(N, N, p["base"]), seed, amount=0.07, weave=0.05, weave_px=4)

    c, _ = border_grid(36)
    b = canvas(N, 36, p["base"])
    put(b, c < 5, p["hem"])
    put(b, (c >= 5) & (c < 18), shade(p["base"], 0.78))
    put(b, (c >= 18) & (c < 22), p["stripe"])
    put(b, (c >= 22) & (c < 26), shade(p["base"], 0.78))
    return f, wool(b, seed + 1, amount=0.07, weave=0.05, weave_px=4)


def jarl(p, seed):
    """Rosettes in a lattice; a chain of interlocking rings in the border.
    p: ground, motif (rosettes, chain), ring (rosette halo), centre (rosette eye),
       band (chain background), hem (outer edge); optional chain (defaults to motif)."""
    x, y = field_grid()
    f = canvas(N, N, p["ground"])
    fu, fv = cell(x, 0.5), cell(y, 0.5)
    r, th = np.hypot(fu, fv), np.arctan2(fv, fu)
    put(f, (r > 0.26) & (r < 0.28), p["ring"])
    put(f, r < 0.20 * (0.65 + 0.35 * np.cos(8 * th)), p["motif"])
    put(f, r < 0.05, p["centre"])
    put(f, np.abs(cell(x + 0.25, 0.5)) + np.abs(cell(y + 0.25, 0.5)) < 0.06, p["motif"])

    c, a = border_grid(64)
    b = canvas(N, 64, p["ground"])
    put(b, c < 4, p["hem"])
    put(b, (c >= 8) & (c < 48), p["band"])
    period = N / 10                                           # 10 links per metre
    along = (a * N) % period - period / 2
    ring = np.zeros(c.shape, bool)
    for k in (-1, 0, 1):                                      # radius 13 px > period / 2: links overlap
        ring |= np.abs(np.hypot(along + k * period, c - 28) - 13) < 2.5
    put(b, ring & (c >= 8) & (c < 48), p.get("chain", p["motif"]))
    put(b, (c >= 51) & (c < 54), p["motif"])
    return wool(f, seed), wool(b, seed + 1)


# ---------------------------------------------------------------- palettes
RED_JUTE, BLUE_JUTE = (0.44, 0.15, 0.12), (0.04, 0.30, 0.41)
GOLD, OLD_GOLD = (0.76, 0.58, 0.26), (0.55, 0.42, 0.20)
BONE, TERRACOTTA = (0.80, 0.75, 0.64), (0.52, 0.25, 0.18)

DESIGNS = {
    # Plain, vanilla-matching: at home on wood and core wood floors, like the jute carpets.
    "red_jute": (jute, dict(base=RED_JUTE, hem=(0.24, 0.08, 0.06), stripe=BONE)),
    "blue_jute": (jute, dict(base=BLUE_JUTE, hem=(0.02, 0.15, 0.22), stripe=BONE)),
    # Jarl: the hall carpet. Gold on deep grounds for black marble, darkwood and ashwood.
    "jarl": (jarl, dict(ground=(0.13, 0.08, 0.12), motif=GOLD, ring=OLD_GOLD, centre=(0.45, 0.12, 0.18),
                        band=(0.22, 0.06, 0.09), hem=OLD_GOLD)),
    "crimson_jarl": (jarl, dict(ground=RED_JUTE, motif=GOLD, ring=OLD_GOLD, centre=(0.20, 0.06, 0.05),
                                band=(0.27, 0.08, 0.07), hem=OLD_GOLD)),
    "azure_jarl": (jarl, dict(ground=BLUE_JUTE, motif=GOLD, ring=OLD_GOLD, centre=RED_JUTE,
                              band=(0.02, 0.17, 0.25), hem=OLD_GOLD)),
    # Grausten: light ground with the terracotta of grausten roofs.
    "grausten": (jarl, dict(ground=(0.72, 0.68, 0.60), motif=TERRACOTTA, ring=(0.62, 0.42, 0.34),
                            centre=(0.25, 0.24, 0.24), band=TERRACOTTA, chain=BONE, hem=(0.30, 0.18, 0.14))),
}


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    names = argv or list(DESIGNS)
    for name in names:
        motif, palette = DESIGNS[name]
        field, border = motif(palette, seed=10 * list(DESIGNS).index(name) + 1)   # stable per design
        d = os.path.join(HERE, name)
        os.makedirs(d, exist_ok=True)
        save_rgba(field, os.path.join(d, "field.png"))
        save_rgba(border, os.path.join(d, "border.png"))
        print(f"[designs] {name}: {motif.__name__}, field {field.shape[1]} px, border {border.shape[1]} px")


if __name__ == "__main__":
    main()
