"""
Carpet patterns, painted procedurally as colour-role masks: writes designs/<pattern>/
{field,border,noise}.png. The colours come later, from designs/palettes.txt: the mod paints a
pattern in the player's chosen colour at runtime, and make_carpets.py does the same for previews.

Mask encoding (field.png, border.png; greyscale, value = code / 255):
    code = role * 64 + shade_level
    role:  0 ground, 1 deep, 2 motif, 3 accent        (see palettes.txt)
    shade: shade_level / 32, a brightness multiplier (32 = the palette colour as is)
noise.png: 256 x 256 (1 m) fibre texture, value / 255 + 0.5 = brightness multiplier.

Pieces are rotated and laid either way round, so fields must look the same mirrored and turned
90 degrees, and borders the same in both directions along their length (the build checks).

Run (Blender's bundled Python); the normal build does not run this:
    blender --background --factory-startup --python designs/make_designs.py
    blender --background --factory-startup --python designs/make_designs.py -- jarl kilim

Array conventions (same as make_carpets.py): row 0 is the bottom of the image.
  field:  (n, n); x/y in metres, the image repeats every n px (n must divide PX_PER_M)
  border: (PX_PER_M, width); c = px from the carpet's outer edge, a = metres along the edge
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "carpets"))
from make_carpets import PX_PER_M, save_rgba  # noqa: E402

N = PX_PER_M
G, D, M, A = 0, 1, 2, 3          # colour roles: ground, deep, motif, accent


# ---------------------------------------------------------------- masks
class Mask:
    def __init__(self, h, w, role=G, shade=1.0):
        self.role = np.full((h, w), role, np.int32)
        self.shade = np.full((h, w), shade, np.float32)

    def put(self, sel, role, shade=1.0):
        self.role[sel] = role
        self.shade[sel] = shade

    def code(self):
        level = np.clip(np.round(self.shade * 32), 0, 63).astype(np.int32)
        return self.role * 64 + level


def save_code(code, path):
    a = np.ones(code.shape + (4,), np.float32)
    a[..., :3] = (code / 255.0)[..., None]
    save_rgba(a, path)


def field_grid(px=N):
    """x, y in metres at pixel centres for a px-square field tile."""
    t = (np.arange(px) + 0.5) / N
    return np.meshgrid(t, t)


def border_grid(width):
    """c: px from the outer edge (pixel centre), a: metres along the edge."""
    return np.meshgrid(np.arange(width) + 0.5, (np.arange(N) + 0.5) / N)


def cell(t, period):
    """Position inside a repeating cell, -0.5 .. 0.5."""
    return (t / period) % 1.0 - 0.5


def tri(t):
    """Triangle wave 0 -> 1 -> 0 over each unit of t."""
    return 1.0 - np.abs(2.0 * (t % 1.0) - 1.0)


def steps(t, n):
    """Quantise to n steps per unit: gives motifs the stepped edges of woven kilims."""
    return np.floor(t * n) / n


# ---------------------------------------------------------------- fibre noise
def periodic_noise(rng, n, grid):
    """Smooth noise that tiles in both directions (bilinear over a wrapped grid x grid lattice)."""
    g = rng.normal(0.0, 1.0, (grid, grid))
    t = (np.arange(n) + 0.5) * grid / n
    i0 = np.floor(t).astype(int)
    f = t - i0
    i0, i1 = i0 % grid, (i0 + 1) % grid
    top = g[i0][:, i0] * (1 - f[None, :]) + g[i0][:, i1] * f[None, :]
    bot = g[i1][:, i0] * (1 - f[None, :]) + g[i1][:, i1] * f[None, :]
    return top * (1 - f[:, None]) + bot * f[:, None]


def symmetrise(n):
    """Mirror- and 90-degree-symmetric (like the patterns), unit variance."""
    n = (n + n[::-1] + n[:, ::-1] + n[::-1, ::-1]) / 4
    n = (n + n.T) / 2
    return n / (n.std() + 1e-6)


def noise(seed, amount=0.06, weave=0.02, weave_px=2):
    """Brightness multiplier: fibre speckle, fine mottling and a checker weave."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:N, 0:N]
    ym, xm = np.minimum(yy, N - 1 - yy), np.minimum(xx, N - 1 - xx)   # mirrored, so the weave is symmetric too
    checker = np.where(((ym // weave_px) + (xm // weave_px)) % 2 == 0, 1.0, -1.0)
    f = 1.0 + amount * (0.7 * symmetrise(rng.normal(0.0, 1.0, (N, N))) + 0.5 * symmetrise(periodic_noise(rng, N, 32)))
    return np.clip(f + weave * checker, 0.5, 1.5)


# ---------------------------------------------------------------- patterns
# Each returns (field Mask, border Mask, noise array).

def jute(seed):
    """Plain coarse weave with a striped hem, like the vanilla jute carpets."""
    f = Mask(N, N)
    c, _ = border_grid(36)
    b = Mask(N, 36)
    b.put(c < 5, D)
    b.put((c >= 5) & (c < 18), G, 0.78)
    b.put((c >= 18) & (c < 22), M)
    b.put((c >= 22) & (c < 26), G, 0.78)
    return f, b, noise(seed, amount=0.07, weave=0.05, weave_px=4)


def kilim(seed):
    """Stepped lozenges with dotted corners; sawtooth border."""
    x, y = field_grid()
    f = Mask(N, N)
    d = steps(np.abs(cell(x, 0.5)), 16) + steps(np.abs(cell(y, 0.5)), 16)
    f.put((d >= 0.30) & (d < 0.40), M)
    f.put((d >= 0.14) & (d < 0.21), D)
    f.put(d < 0.07, M)
    d2 = steps(np.abs(cell(x + 0.25, 0.5)), 16) + steps(np.abs(cell(y + 0.25, 0.5)), 16)
    f.put(d2 < 0.08, A)

    c, a = border_grid(56)
    b = Mask(N, 56)
    b.put(c < 4, D)
    b.put((c >= 4) & (c < 7), M)
    band = (c >= 7) & (c < 31)
    b.put(band, D)
    b.put(band & ((c - 7) / 24 < steps(tri(a * 8), 12)), M)    # 8 teeth per metre
    b.put((c >= 31) & (c < 34), M)
    b.put((c >= 37) & (c < 39), D)
    return f, b, noise(seed)


def crosses(seed):
    """Flared crosses (cross pattee) with a deep outline and a round accent eye; a chain of
    lozenges in the border. (Chosen over the variations below; the name stays "crosses" so
    prefab names, and placed pieces, are unaffected.)"""
    return crosses_pattee(seed)


# ---- cross variations, kept for designs/compare_patterns.py
def cross_axes(period=0.5):
    """Cell coordinates as (major, minor): distance along / across the nearest cross arm."""
    x, y = field_grid(int(N * period))
    au, av = np.abs(cell(x, period)), np.abs(cell(y, period))
    return x, y, np.maximum(au, av), np.minimum(au, av), np.hypot(au, av)


def crosses_plain(seed):
    """The original: small Greek crosses with dotted gaps (looked too low-res in game)."""
    x, y = field_grid(128)                                   # 0.5 m repeat
    f = Mask(128, 128)
    fu, fv = cell(x, 0.5), cell(y, 0.5)
    arm = ((np.abs(fu) < 0.06) & (np.abs(fv) < 0.22)) | ((np.abs(fv) < 0.06) & (np.abs(fu) < 0.22))
    f.put(arm, M)
    f.put((np.abs(fu) < 0.03) & (np.abs(fv) < 0.03), A)
    f.put(np.abs(cell(x + 0.25, 0.5)) + np.abs(cell(y + 0.25, 0.5)) < 0.07, G, 1.6)
    return f, crosses_border(), noise(seed)


def crosses_bold(seed):
    """Larger Greek crosses with a deep outline and an accent centre."""
    x, y, major, minor, _ = cross_axes()
    f = Mask(128, 128)
    f.put((major < 0.33) & (minor < 0.10), D)
    f.put((major < 0.30) & (minor < 0.07), M)
    f.put((major < 0.045), A)
    f.put(np.abs(cell(x + 0.25, 0.5)) + np.abs(cell(y + 0.25, 0.5)) < 0.06, G, 1.5)
    return f, crosses_border(), noise(seed)


def pattee(major, minor, reach, waist, flare):
    """Cross pattee: arms that widen toward their ends."""
    return (major < reach) & (minor < waist + flare * major)


def crosses_pattee(seed):
    """Flared crosses (cross pattee) with a deep outline and a round accent eye."""
    x, y, major, minor, r = cross_axes()
    f = Mask(128, 128)
    f.put(pattee(major, minor, 0.36, 0.055, 0.42), D)
    f.put(pattee(major, minor, 0.33, 0.035, 0.40), M)
    f.put(r < 0.05, A)
    f.put(np.abs(cell(x + 0.25, 0.5)) + np.abs(cell(y + 0.25, 0.5)) < 0.06, G, 1.5)
    return f, crosses_border(), noise(seed)


def crosses_ringed(seed):
    """Flared crosses set in a ring, like carved cross stones."""
    x, y, major, minor, r = cross_axes()
    f = Mask(128, 128)
    f.put(pattee(major, minor, 0.36, 0.05, 0.38), M)
    f.put(np.abs(r - 0.22) < 0.035, M)
    f.put(np.abs(r - 0.22) < 0.012, D)
    f.put(r < 0.05, A)
    return f, crosses_border(), noise(seed)


def crosses_lattice(seed):
    """Small flared crosses in a fine lattice, accent diamonds where the lines meet."""
    x, y, major, minor, r = cross_axes()
    f = Mask(128, 128)
    f.put(major > 0.485, M, 0.7)                             # lattice lines on the cell borders
    f.put(np.abs(cell(x + 0.25, 0.5)) + np.abs(cell(y + 0.25, 0.5)) < 0.08, A)
    f.put(pattee(major, minor, 0.25, 0.03, 0.45), M)
    f.put(r < 0.035, A)
    return f, crosses_border(), noise(seed)



def crosses_border():
    """A chain of lozenges on a light band."""
    c, a = border_grid(60)
    b = Mask(N, 60)
    b.put(c < 4, D)
    band = (c >= 4) & (c < 44)
    b.put(band, M)
    dist = np.abs((c - 4) / 40 - 0.5)
    s = np.abs(cell(a, 1 / 6))                               # 6 lozenges per metre
    b.put(band & (np.abs(s + dist - 0.42) < 0.09), G)
    b.put(band & (s + dist < 0.12), A)
    b.put((c >= 44) & (c < 48), A)
    b.put((c >= 48) & (c < 51), M)
    return b


def twill(seed):
    """Goose-eye twill: concentric stepped diamonds in two tones; striped rag-rug border."""
    x, y = field_grid()
    f = Mask(N, N)
    d = steps(np.abs(cell(x, 0.25)), 8) + steps(np.abs(cell(y, 0.25)), 8)
    f.put((d * 4) % 1.0 < 0.5, G, 1.28)

    c, a = border_grid(52)
    b = Mask(N, 52, G, 1.14)
    for lo, hi, role, shade in [(0, 4, D, 1.0), (4, 14, M, 0.75), (14, 18, D, 1.3), (18, 26, M, 1.0),
                                (26, 30, D, 1.3), (30, 40, M, 0.75), (40, 44, D, 1.0)]:
        b.put((c >= lo) & (c < hi), role, shade)
    b.put((c >= 19) & (c < 25) & (np.abs(cell(a, 1 / 16)) < 0.15), M, 0.75)   # stitched dashes
    return f, b, noise(seed)


def tartan(seed):
    """A simple check of deep stripes with fine lines; stitched border."""
    x, y = field_grid()
    f = Mask(N, N)
    gu, gv = np.abs(cell(x, 0.5)), np.abs(cell(y, 0.5))
    su, sv = (gu > 0.31) & (gu < 0.37), (gv > 0.31) & (gv < 0.37)
    f.put(((gu < 0.015) | (gv < 0.015)), G, 0.72)
    f.put(su | sv, D)
    f.put(su & sv, D, 0.65)

    c, a = border_grid(40)
    b = Mask(N, 40)
    b.put(c < 28, D)
    b.put((c >= 12) & (c < 15) & (np.abs(cell(a, 1 / 8)) < 0.25), G)   # running stitch
    b.put((c >= 32) & (c < 35), D)
    return f, b, noise(seed, amount=0.05)


def jarl(seed):
    """Rosettes in a lattice; a chain of interlocking rings in the border."""
    x, y = field_grid()
    f = Mask(N, N)
    fu, fv = cell(x, 0.5), cell(y, 0.5)
    r, th = np.hypot(fu, fv), np.arctan2(fv, fu)
    f.put((r > 0.26) & (r < 0.28), M, 0.72)
    f.put(r < 0.20 * (0.65 + 0.35 * np.cos(8 * th)), M)
    f.put(r < 0.05, A)
    f.put(np.abs(cell(x + 0.25, 0.5)) + np.abs(cell(y + 0.25, 0.5)) < 0.06, M)

    c, a = border_grid(64)
    b = Mask(N, 64)
    b.put(c < 4, M, 0.72)
    band = (c >= 8) & (c < 48)
    b.put(band, D)
    period = N / 10                                           # 10 links per metre
    along = (a * N) % period - period / 2
    ring = np.zeros(c.shape, bool)
    for k in (-1, 0, 1):                                      # radius 13 px > period / 2: links overlap
        ring |= np.abs(np.hypot(along + k * period, c - 28) - 13) < 2.5
    b.put(ring & band, M)
    b.put((c >= 51) & (c < 54), M)
    return f, b, noise(seed)


# ---- added after 0.1.0
def octagram(u, v, reach, waist):
    """Eight-pointed star of four rhombi (two straight, two diagonal); u, v >= 0."""
    p, q = (u + v) / np.sqrt(2), np.abs(u - v) / np.sqrt(2)
    rhomb = lambda a, b: a / reach + b / waist < 1
    return rhomb(u, v) | rhomb(v, u) | rhomb(p, q) | rhomb(q, p)


def selbu(seed):
    """Eight-pointed stars, after Norwegian knitting but with straight edges (the knitted steps
    looked pixelated in game); sawtooth and dotted border."""
    x, y = field_grid()
    f = Mask(N, N)
    u, v = np.abs(cell(x, 0.5)), np.abs(cell(y, 0.5))
    r = np.hypot(u, v)
    f.put(octagram(u, v, 0.42, 0.19), D)
    f.put(octagram(u, v, 0.395, 0.165), M)
    f.put(octagram(u, v, 0.15, 0.075), D)
    f.put(r < 0.05, G)
    f.put(r < 0.025, A)
    cr = np.hypot(np.abs(cell(x + 0.25, 0.5)), np.abs(cell(y + 0.25, 0.5)))
    f.put(cr < 0.06, M, 0.8)                                                  # round dots between the stars
    f.put(cr < 0.025, A)

    c, a = border_grid(56)
    b = Mask(N, 56)
    b.put(c < 5, D)
    band = (c >= 8) & (c < 30)
    b.put(band, D)
    b.put(band & ((c - 8) / 22 < steps(tri(a * 10), 8)), M)                  # 10 teeth per metre
    b.put((c >= 34) & (c < 40) & (np.abs(cell(a, 1 / 20)) < 0.2), M)        # dotted row
    b.put((c >= 44) & (c < 46), D)
    return f, b, noise(seed)


def trellis(seed):
    """Sketch, not in the mod (reads too close to kilim): a diagonal trellis of double lines,
    accent studs where they cross; zigzag border."""
    x, y = field_grid()
    f = Mask(N, N)
    p = 0.25
    s1, s2 = np.abs(cell(x + y, p)), np.abs(cell(x - y, p))               # 0 mid-diamond, 0.5 on a line
    f.put((s1 > 0.40) | (s2 > 0.40), M)
    f.put((s1 > 0.46) | (s2 > 0.46), D)
    f.put(np.maximum(np.abs(0.5 - s1), np.abs(0.5 - s2)) < 0.12, A)          # studs at the crossings
    f.put((s1 < 0.10) & (s2 < 0.10), M, 0.8)                                  # a seed in each diamond

    c, a = border_grid(48)
    b = Mask(N, 48)
    b.put(c < 4, D)
    b.put((c >= 6) & (c < 8), M)
    zig = 10 + 18 * tri(a * 12)                                               # 12 zigs per metre
    b.put((c >= 8) & (c < 32) & (np.abs(c - zig) < 2.5), D)
    b.put((c >= 32) & (c < 34), M)
    b.put((c >= 38) & (c < 40), D)
    return f, b, noise(seed)


def medallion(seed):
    """One big ringed medallion per metre with eight spokes; a beaded border."""
    x, y = field_grid()
    f = Mask(N, N)
    u, v = cell(x, 1.0), cell(y, 1.0)
    r, th = np.hypot(u, v), np.arctan2(v, u)
    f.put((r > 0.33) & (r < 0.37), D)
    f.put((r > 0.345) & (r < 0.355), M)
    spoke = np.abs(((th / (np.pi / 4)) + 0.5) % 1.0 - 0.5) * (np.pi / 4) * r  # distance to nearest spoke
    f.put((spoke < 0.012) & (r > 0.08) & (r < 0.29), M)
    f.put((np.abs(r - 0.27) + spoke < 0.035), A)                                # diamond tips
    f.put(r < 0.07, M)
    f.put(r < 0.035, A)
    rc = np.hypot(0.5 - np.abs(u), 0.5 - np.abs(v))                           # quarter rings at the corners
    f.put((rc > 0.11) & (rc < 0.13), M, 0.8)

    c, a = border_grid(60)
    b = Mask(N, 60)
    b.put(c < 44, D)
    b.put((c >= 3) & (c < 5), M, 0.8)
    b.put((c >= 39) & (c < 41), M, 0.8)
    ab = np.abs(cell(a, 1 / 12)) * N / 12                                     # px from the nearest bead
    b.put(np.hypot(ab, c - 22) < 8, M)
    b.put(np.hypot(ab, c - 22) < 3, A)
    b.put(np.hypot(np.abs(cell(a + 1 / 24, 1 / 12)) * N / 12, c - 22) < 2.5, M, 0.8)
    return f, b, noise(seed)


def peel(seed):
    """Orange peel: overlapping circles leave pointed lenses; a scalloped border."""
    x, y = field_grid()
    f = Mask(N, N)
    p = 0.5
    R = p / np.sqrt(2)
    u, v = np.abs(cell(x + p / 2, p)) * p, np.abs(cell(y + p / 2, p)) * p   # metres from a lattice point
    inside = np.zeros(x.shape, np.int32)
    ring = np.full(x.shape, np.inf)
    for dx in (0, p):
        for dy in (0, p):
            d = np.hypot(u - dx, v - dy)
            inside += d < R
            ring = np.minimum(ring, np.abs(d - R))
    f.put(inside >= 2, M)
    f.put(ring < 0.008, D)
    f.put(np.hypot(u, v) < 0.035, A)                                           # stud on each lattice point
    f.put(np.hypot(p / 2 - u, p / 2 - v) < 0.025, D)                          # and between them

    c, a = border_grid(52)
    b = Mask(N, 52)
    b.put(c < 6, D)
    s = np.abs(cell(a, 1 / 8)) * N / 8                                        # px from a scallop centre
    arc = np.hypot(s, c - 6)
    b.put((c >= 6) & (arc < 22), M)
    b.put((c >= 6) & (np.abs(arc - 22) < 2), D)
    b.put((c >= 6) & (arc < 6), A)
    b.put((c >= 36) & (c < 38), D)
    return f, b, noise(seed)


def cabin(seed):
    """Log cabin: nested squares stepping out from a bright hearth; checker border."""
    x, y = field_grid()
    f = Mask(N, N)
    d = np.maximum(np.abs(cell(x, 0.5)), np.abs(cell(y, 0.5)))                # 0 centre .. 0.5 edge
    for lo, hi, role, shade in [(0.00, 0.06, A, 1.0), (0.06, 0.12, D, 1.0), (0.12, 0.20, M, 1.0),
                                (0.20, 0.26, G, 0.72), (0.26, 0.34, M, 0.82), (0.43, 0.50, D, 0.85)]:
        f.put((d >= lo) & (d < hi), role, shade)

    c, a = border_grid(48)
    b = Mask(N, 48)
    b.put(c < 4, D)
    band = (c >= 8) & (c < 24)
    b.put(band, M)
    chk = (np.abs(cell(a, 1 / 16)) < 0.25) ^ (c >= 16)
    b.put(band & chk, D)
    b.put((c >= 28) & (c < 31), A)
    return f, b, noise(seed)


def hail(seed):
    """Quiet: a scatter of small diamonds and pin dots, two weights; thin twin-line border."""
    x, y = field_grid()
    f = Mask(N, N)
    d1 = steps(np.abs(cell(x, 0.25)), 16) + steps(np.abs(cell(y, 0.25)), 16)
    d2 = steps(np.abs(cell(x + 0.125, 0.25)), 16) + steps(np.abs(cell(y + 0.125, 0.25)), 16)
    f.put(d1 < 0.13, M)
    f.put(d1 < 0.04, A)
    f.put(d2 < 0.06, D, 0.9)

    c, a = border_grid(40)
    b = Mask(N, 40)
    b.put(c < 3, D)
    b.put((c >= 6) & (c < 8), M)
    b.put((c >= 12) & (c < 20) & (np.abs(cell(a, 1 / 16)) / 0.35 + np.abs(c - 16) / 4 < 1), M)
    b.put((c >= 24) & (c < 26), M)
    return f, b, noise(seed, amount=0.05)


PATTERNS = {"jute": jute, "kilim": kilim, "crosses": crosses, "twill": twill, "tartan": tartan, "jarl": jarl,
            "selbu": selbu, "peel": peel, "medallion": medallion, "cabin": cabin, "hail": hail}
# (append new patterns: a pattern's fibre-noise seed comes from its position here)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    for name in argv or list(PATTERNS):
        field, border, fibre = PATTERNS[name](seed=10 * list(PATTERNS).index(name) + 1)   # stable per pattern
        d = os.path.join(HERE, name)
        os.makedirs(d, exist_ok=True)
        save_code(field.code(), os.path.join(d, "field.png"))
        save_code(border.code(), os.path.join(d, "border.png"))
        save_code(np.round((fibre - 0.5) * 255).astype(np.int32), os.path.join(d, "noise.png"))
        print(f"[designs] {name}: field {field.role.shape[1]} px, border {border.role.shape[1]} px")


if __name__ == "__main__":
    main()
