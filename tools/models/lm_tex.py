"""Procedural textures for the LM (numpy + PIL only; run with python3 -I).
Foil height fields are built from many local, sharp, periodic folds (a displaced high-detail surface); the normal maps are baked from them.
usage: lm_tex.py [size] [outdir]"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image, ImageDraw, ImageFont
OUT = sys.argv[2] if len(sys.argv) > 2 else '/home/anthony/Code/mars/work/models/lm/tex'
N = int(sys.argv[1]) if len(sys.argv) > 1 else 1024
NN = N
os.makedirs(OUT, exist_ok=True)

def noise(n, cutoff, rng, power=2.0):
    """periodic band-limited gaussian noise in [-1,1]"""
    f = rng.standard_normal((n, n)); F = np.fft.fft2(f)
    kx = np.fft.fftfreq(n)[:, None] * n; ky = np.fft.fftfreq(n)[None, :] * n
    k = np.hypot(kx, ky)
    F *= 1.0 / (1.0 + (k / cutoff) ** power)
    F[0, 0] = 0
    g = np.fft.ifft2(F).real
    return g / (np.abs(g).max() + 1e-9)

def tri(x):
    return np.abs(((x + 0.5) % 1.0) - 0.5) * 2.0  # 0..1 triangle wave

def folds(n, rng, count, kmin, kmax, local=0.7, amp_pow=0.6, sharp=0.35):
    """crumpled-foil height: sum of periodic triangle-wave folds with random wave vectors, each masked by a local envelope"""
    y, x = np.mgrid[0:n, 0:n] / n
    h = np.zeros((n, n), np.float32)
    for i in range(count):
        kk = np.exp(rng.uniform(np.log(kmin), np.log(kmax)))
        ang = rng.uniform(0, np.pi)
        a = int(round(np.cos(ang) * kk)); b = int(round(np.sin(ang) * kk))
        if a == 0 and b == 0: a = 1
        ph = rng.uniform()
        w = tri(a * x + b * y + ph)
        # soften the crest a little: sharp creases at fold lines, flat-ish between
        w = np.where(w < sharp, w * w / sharp * 0.5 + 0.0, w - sharp * 0.5)
        env = noise(n, 3 + rng.uniform(0, 5), rng, 2.0)
        env = np.clip(env * 2.5 * local + (1 - local) * 0.6 + 0.2, 0, 1) ** 2
        amp = 1.0 / np.hypot(a, b) ** amp_pow
        h += (w * env * amp * rng.choice([-1, 1])).astype(np.float32)
    return h

def to_normal(h, strength):
    gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5 * N * strength
    gy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5 * N * strength
    nx, ny, nz = -gx, gy, np.ones_like(h)   # glTF/OpenGL: +Y up in tangent space (v up) ; image rows run down so gy sign flipped
    l = np.sqrt(nx * nx + ny * ny + nz * nz)
    return np.stack([nx / l, ny / l, nz / l], -1)

def save_normal(nrm, name):
    Image.fromarray(((nrm * 0.5 + 0.5) * 255).astype(np.uint8)).save(f'{OUT}/{name}.png')
def save_rgb(a, name):
    Image.fromarray(np.clip(a * 255, 0, 255).astype(np.uint8)).save(f'{OUT}/{name}.png')

def lerp(a, b, t): return a + (b - a) * t[..., None]

def srgb(c): return np.array(c, np.float32) / 255.0
# ---------------------------------------------------------------- crumpled-foil facets
def voronoi(n, G, rng):
    """periodic jittered-grid Voronoi: returns (cell id array, F1 dist, F2 dist) in units of the cell size"""
    pts = (np.stack(np.meshgrid(np.arange(G), np.arange(G), indexing='ij'), -1) + rng.uniform(0.1, 0.9, (G, G, 2))) / G  # (gy,gx) order: [...,0]=y
    y, x = (np.mgrid[0:n, 0:n] + 0.5) / n
    best = np.full((n, n), 9.0, np.float32); second = np.full((n, n), 9.0, np.float32); idx = np.zeros((n, n), np.int32)
    gi = (y * G).astype(int); gj = (x * G).astype(int)
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            ci = (gi + di) % G; cj = (gj + dj) % G
            py = pts[ci, cj, 0] + (gi + di - ci) / G; px = pts[ci, cj, 1] + (gj + dj - cj) / G
            d = np.hypot(py - y, px - x) * G
            id_ = ci * G + cj
            m1 = d < best
            second = np.where(m1, best, np.minimum(second, d))
            idx = np.where(m1, id_, idx); best = np.where(m1, d, best)
    return idx, best, second

def facet_slopes(n, rng, scales, tilts, warp=0.0):
    """sum over scales of per-cell constant slopes (a piecewise-planar crumpled surface); returns tx, ty, crease (0..1 near fold lines), cell id of coarsest"""
    tx = np.zeros((n, n), np.float32); ty = np.zeros((n, n), np.float32); crease = np.zeros((n, n), np.float32); first = None
    for G, t in zip(scales, tilts):
        idx, d1, d2 = voronoi(n, G, rng)
        ax = rng.normal(0, 1, G * G).astype(np.float32); ay = rng.normal(0, 1, G * G).astype(np.float32)
        tx += ax[idx] * t; ty += ay[idx] * t
        crease = np.maximum(crease, np.clip(1.0 - (d2 - d1) * 5.0 / (1 + 0.0 * G), 0, 1) * (t / max(tilts)))
        if first is None: first = idx
    return tx, ty, crease, first

def blur(a, k):
    F = np.fft.fft2(a); n = a.shape[0]
    kx = np.fft.fftfreq(n)[:, None]; ky = np.fft.fftfreq(n)[None, :]
    return np.fft.ifft2(F * np.exp(-(kx * kx + ky * ky) * (k * 6.28) ** 2 / 2)).real.astype(np.float32)

def normals_from_slopes(tx, ty):
    nx, ny, nz = -tx, ty, np.ones_like(tx)
    l = np.sqrt(nx * nx + ny * ny + nz * nz)
    return np.stack([nx / l, ny / l, nz / l], -1)

import lm_atlas as AT
def fold_field(w, h, size_m, rng, nfold, amp, pillow, edge_m=0.03, sharp=0.004, amp_pow=0.55, kscale=1.0):
    """height (metres) of a blanket panel: sum of random fold lines  a_i*|n_i.p - d_i|  with decreasing amplitudes, plus a soft pillow"""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    x = (x + 0.5) / w * size_m[0]; y = (y + 0.5) / h * size_m[1]
    hh = np.zeros((h, w), np.float32)
    for i in range(nfold):
        ang = rng.uniform(0, np.pi); n = (np.cos(ang), np.sin(ang))
        cx, cy = rng.uniform(0, size_m[0]), rng.uniform(0, size_m[1])
        rl = rng.uniform(0.08, 0.5) * kscale; wd = rng.uniform(0.012, 0.075)
        a = amp / (1 + i / 90.0) ** amp_pow * rng.choice([-1, 1]) * rng.uniform(0.5, 1.2)
        along = (x - cx) * (-n[1]) + (y - cy) * n[0]; across = (x - cx) * n[0] + (y - cy) * n[1]
        # crease ridge: a tent a*(wd-|across|) (a sharp fold line), a finite length with soft ends
        sm = np.sqrt(across * across + sharp * sharp)
        tent = np.maximum(0, wd - sm)
        endw = np.clip(1 - (np.abs(along) / rl) ** 2, 0, 1)
        hh += a * tent * endw
    # edges stay flat so panels meet their tape seams
    ex = np.minimum(x, size_m[0] - x); ey = np.minimum(y, size_m[1] - y)
    env = np.clip(np.minimum(ex, ey) / edge_m, 0, 1); env = env * env * (3 - 2 * env)
    hh = hh * env
    pill = np.sin(np.pi * x / size_m[0]) * np.sin(np.pi * y / size_m[1])
    return hh + pillow * pill

def normal_metric(hh, size_m):
    h, w = hh.shape
    gx = (np.roll(hh, -1, 1) - np.roll(hh, 1, 1)) * 0.5 / (size_m[0] / w)
    gy = (np.roll(hh, -1, 0) - np.roll(hh, 1, 0)) * 0.5 / (size_m[1] / h)
    return gx, gy

def make_blanket_atlas(prefix, cells, block, cellsize_m, base_srgb, alt_srgb, rough0, rough_var, metal, nfold, amp, pillow, seed, sharp, amp_pow, blockfold):
    """RGB / normal / ORM atlases N x N; each panel its own unique height field"""
    rng = np.random.default_rng(seed)
    C = np.zeros((N, N, 3), np.float32); NR = np.zeros((N, N, 3), np.float32); NR[..., 2] = 1; O = np.zeros((N, N, 3), np.float32)
    def place(box, size_m, nf, am, pil, edge):
        x0, y0, w, h = box
        px0, py0, pw, ph = int(round(x0 * N)), int(round(y0 * N)), int(round(w * N)), int(round(h * N))
        hh = fold_field(pw, ph, size_m, rng, nf, am, pil, edge_m=edge, sharp=sharp, amp_pow=amp_pow)
        gx, gy = normal_metric(hh, size_m)
        nx, ny, nz = -gx, gy, np.ones_like(gx); l = np.sqrt(nx * nx + ny * ny + nz * nz)
        NR[py0:py0 + ph, px0:px0 + pw] = np.stack([nx / l, ny / l, nz / l], -1)
        # slow colour variation only
        lf = noise(max(pw, ph), 3, rng)[:ph, :pw] * 0.5 + 0.5
        col = lerp(np.broadcast_to(base_srgb, (ph, pw, 3)).copy(), np.broadcast_to(alt_srgb, (ph, pw, 3)).copy(), np.clip(lf * 1.3 - 0.45, 0, 0.45))
        col *= (1 + 0.05 * noise(max(pw, ph), 2, rng)[:ph, :pw])[..., None]
        C[py0:py0 + ph, px0:px0 + pw] = col
        r = rough0 + rough_var * (np.abs(gx) + np.abs(gy)).clip(0, 1) + 0.03 * noise(max(pw, ph), 20, rng)[:ph, :pw]
        O[py0:py0 + ph, px0:px0 + pw] = np.stack([np.ones_like(r), np.clip(r, 0.05, 1), np.full_like(r, metal)], -1)
    for k, box in enumerate(cells): place(box, cellsize_m, nfold, amp, pillow, 0.03)
    # generic block: planar world projection (struts, flaps, bay panels...)
    bx = block
    place(bx, (AT.BLOCK_M, AT.BLOCK_M), int(nfold * 1.2), amp * 0.9, 0.0, 0.02)
    save_rgb(C, prefix + '_c'); save_normal(NR, prefix + '_n'); save_rgb(O, prefix + '_orm')

def make_gold():
    cells = [AT.gold_cell(k) for k in range(8)]
    make_blanket_atlas('gold', cells, AT.GOLD_BLOCK, AT.GOLD_PANEL_M, srgb((226, 178, 96)), srgb((196, 104, 48)), 0.19, 0.08, 0.9, 900, 0.9, 0.03, 11, 0.003, 0.45, True)

def make_hfilm():
    cells = [AT.hf_cell(k) for k in range(8)]
    make_blanket_atlas('hfilm', cells, AT.HF_BLOCK, AT.HF_PANEL_M, srgb((78, 82, 92)), srgb((52, 54, 62)), 0.50, 0.10, 0.8, 500, 0.5, 0.012, 21, 0.002, 0.4, True)

def make_silver():
    """ascent-stage skin: flat panels of uniform warm beige-silver (linear ~0.57), thin darker taped seams, a barely visible wrinkle"""
    N = min(NN, 1024)
    rng = np.random.default_rng(31)
    y, x = np.mgrid[0:N, 0:N] / N
    ph = (x * 2) % 1.0; pv = (y * 4) % 1.0
    dx = np.minimum(ph, 1 - ph); dy = np.minimum(pv, 1 - pv)
    seam = (dx < 0.005) | (dy < 0.007)
    wr = noise(N, 12, rng) * 0.004
    tx = (np.roll(wr, -1, 1) - np.roll(wr, 1, 1)) * N * 0.5; ty = (np.roll(wr, -1, 0) - np.roll(wr, 1, 0)) * N * 0.5
    save_normal(normals_from_slopes(tx, ty), 'silver_n')
    col = np.broadcast_to(srgb((201, 191, 170)), (N, N, 3)).copy() * (1 + 0.015 * noise(N, 3, rng))[..., None]
    col = np.where(seam[..., None], srgb((142, 120, 84)), col)
    save_rgb(col, 'silver_c')
    save_rgb(np.stack([np.ones((N, N)), np.where(seam, 0.5, 0.35), np.full((N, N), 0.6)], -1), 'silver_orm')

def make_dust():
    n_ = 512
    rng = np.random.default_rng(41)
    n1 = noise(n_, 60, rng); n2 = noise(n_, 200, rng)
    h = n1 * 0.5 + n2 * 0.5
    save_normal(to_normal(h * 0.02, 1.0), 'dust_n')
    base = srgb((150, 146, 140))
    col = base * (1 + 0.12 * n1 + 0.08 * n2)[..., None]
    save_rgb(col, 'dust_c')

# ---------------------------------------------------------------- decal sheet: flag + UNITED STATES label (opaque, black H-film backing), 1024 x 1024 ; plus small plaque
def make_decal():
    S = 1024
    im = Image.new('RGB', (S, S), (22, 23, 27))
    d = ImageDraw.Draw(im)
    # flag 3:2 in the upper area
    fw, fh = 560, 373
    fx, fy = (S - fw) // 2, 60
    red = (178, 34, 52); white = (240, 240, 240); blue = (60, 59, 110)
    sh = fh / 13
    for i in range(13):
        d.rectangle([fx, fy + i * sh, fx + fw, fy + (i + 1) * sh], fill=red if i % 2 == 0 else white)
    d.rectangle([fx, fy, fx + fw * 0.4, fy + sh * 7], fill=blue)
    for r in range(9):
        cnt = 6 if r % 2 == 0 else 5
        for c in range(cnt):
            cx = fx + fw * 0.4 * ((c + (0.5 if r % 2 == 0 else 1.0)) / 6.0 - 0.0) - (0 if r % 2 else 0)
            cx = fx + (0.4 * fw) * ((c * 2 + (1 if r % 2 == 0 else 2)) / 12.0)
            cy = fy + sh * 7 * ((r + 0.5) / 9)
            d.ellipse([cx - 4.5, cy - 4.5, cx + 4.5, cy + 4.5], fill=white)
    # white label with black letters
    lx0, ly0, lx1, ly1 = 150, 480, 874, 940
    d.rounded_rectangle([lx0, ly0, lx1, ly1], radius=30, fill=(238, 236, 228))
    f = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 190)
    for i, w in enumerate(['UNITED', 'STATES']):
        bb = d.textbbox((0, 0), w, font=f)
        d.text(((S - (bb[2] - bb[0])) // 2 - bb[0], ly0 + 30 + i * 215 - bb[1] + 0), w, font=f, fill=(20, 20, 20))
    im.save(f'{OUT}/decal_c.png')

if __name__ == '__main__':
    make_gold(); make_hfilm(); make_silver(); make_dust(); make_decal()
    print('textures in', OUT)
