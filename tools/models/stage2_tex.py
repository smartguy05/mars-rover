"""Compose the colour atlas (system python: numpy + PIL). Usage: stage2_tex.py cdr|lmp"""
import sys, os, json
sys.path.insert(0, os.path.dirname(__file__))
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import common, astronaut
from suitlib import *

W = common.WORK
fig = sys.argv[1]
cmd = fig == 'cdr'
lay = json.load(open(W + '/layout.json'))
rects = {k: tuple(v) for k, v in lay['rects'].items()}
cols = [tuple(c) for c in lay['cols']]
SIZE = 2048
parts, meta = common.gen('full', cmd, fig)
nz = Noise(11)

def smooth(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)

def sample_grid(V, fu, fv):
    nv, nu1 = V.shape[:2]
    x = fu * (nu1 - 1); y = fv * (nv - 1)
    x0 = np.clip(np.floor(x).astype(int), 0, nu1 - 2); y0 = np.clip(np.floor(y).astype(int), 0, nv - 2)
    tx = (x - x0)[..., None]; ty = (y - y0)[..., None]
    a = V[y0, x0]; b = V[y0, x0 + 1]; c = V[y0 + 1, x0]; d = V[y0 + 1, x0 + 1]
    return (a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty

def hexs(h): return np.array([(h >> 16) & 255, (h >> 8) & 255, h & 255], float)

WHITE = np.array([228, 224, 212.0])
DUST = np.array([124, 115, 104.0])
RED = np.array([176, 48, 48.0])

# ---- emblem images (drawn once)
def emblem_nasa(n=128):
    im = Image.new('RGBA', (n, n), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.ellipse((2, 20, n - 2, n - 20), fill=(24, 60, 150, 255), outline=(235, 235, 235, 255), width=3)
    try: f = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 30)
    except Exception: f = None
    d.text((n // 2, n // 2), 'NASA', fill=(255, 255, 255, 255), font=f, anchor='mm')
    d.arc((14, 34, n - 14, n - 30), 200, 330, fill=(230, 50, 40, 255), width=3)
    return np.asarray(im, float)

def emblem_flag(w=160, h=96):
    im = Image.new('RGBA', (w, h), (240, 240, 240, 255)); d = ImageDraw.Draw(im)
    for i in range(13):
        if i % 2 == 0:
            d.rectangle((0, i * h / 13, w, (i + 1) * h / 13), fill=(180, 40, 50, 255))
    d.rectangle((0, 0, w * 0.4, h * 7 / 13), fill=(40, 60, 140, 255))
    for r in range(4):
        for c in range(5):
            d.ellipse((6 + c * 11, 6 + r * 11, 10 + c * 11, 10 + r * 11), fill=(240, 240, 240, 255))
    d.rectangle((0, 0, w - 1, h - 1), outline=(205, 205, 205, 255), width=3)
    return np.asarray(im, float)
NASA, FLAG = emblem_nasa(), emblem_flag()

def project_decal(img, c, e1, e2, w, h, pos, nrm_, base, depth=0.07, facing=None):
    """Paint img onto texels whose 3D position lies within the w x h patch around c (frame e1, e2)."""
    n = nrm(np.cross(e1, e2))
    rel = pos - c
    s = (rel * e1).sum(-1) / w + 0.5
    t = (rel * e2).sum(-1) / h + 0.5
    dn = (rel * n).sum(-1)
    ok = (s >= 0) & (s < 1) & (t >= 0) & (t < 1) & (np.abs(dn) < depth) & ((nrm_ * n).sum(-1) > 0.25)
    if not ok.any(): return base
    ih, iw = img.shape[:2]
    px = np.clip((s * iw).astype(int), 0, iw - 1); py = np.clip(((1 - t) * ih).astype(int), 0, ih - 1)
    pix = img[py, px]
    a = (pix[..., 3:4] / 255.0) * ok[..., None]
    return base * (1 - a) + pix[..., :3] * a

# ---- rasterise positions
pos = np.zeros((SIZE, SIZE, 3), np.float32); nor = np.zeros((SIZE, SIZE, 3), np.float32)
col = np.zeros((SIZE, SIZE, 3), np.float32) + WHITE
pid = np.full((SIZE, SIZE), -1, int)
E = 5
fuv = np.zeros((SIZE, SIZE, 2), np.float32)
for k, p in enumerate(parts):
    if p.solid is not None: continue
    x, y, w, h = rects[p.name]
    V = p.V
    N = grid_normals(V)
    periodic = np.allclose(V[:, 0], V[:, -1], atol=1e-5)
    xs = (np.arange(-E, w + E) + 0.5) / w
    ys = (np.arange(-E, h + E) + 0.5) / h
    xs = (xs % 1.0) if periodic else np.clip(xs, 0, 1)
    ys = np.clip(ys, 0, 1)
    FU, FV = np.meshgrid(xs, ys)
    P_ = sample_grid(V, FU, FV); N_ = nrm(sample_grid(N, FU, FV))
    x0, y0 = x - E, y - E
    sl = (slice(y0, y0 + h + 2 * E), slice(x0, x0 + w + 2 * E))
    pos[sl] = P_; nor[sl] = N_; pid[sl] = k
    fuv[sl] = np.stack([FU, FV], -1)

names = [p.name for p in parts]
idx = {n: i for i, n in enumerate(names)}
def mask_of(prefix):
    ids = [i for i, n in enumerate(names) if n.startswith(prefix)]
    return np.isin(pid, ids)

y = pos[..., 1]
fu, fv = fuv[..., 0], fuv[..., 1]
valid = pid >= 0

# base colours by part family
def setc(prefix, rgb, m=None):
    mm = mask_of(prefix)
    col[mm] = rgb
setc('boot_', (186, 186, 184)); setc('shaft_', (186, 186, 184))
setc('sole_', (66, 70, 78))
setc('gauntlet', (166, 169, 174))
setc('palm', (196, 196, 198))
setc('finger', (198, 198, 200))
setc('thumb', (198, 198, 200))
setc('hose', (228, 228, 225))
setc('collar', (222, 220, 214))
setc('leva_rim', (226, 226, 224))
setc('opsflap', (225, 222, 214))
setc('plssstrap', (224, 221, 214))
setc('pocket', (226, 223, 215))
# woven Chromel-R look on gauntlets, palms and fingers
xx, yy = np.meshgrid(np.arange(SIZE), np.arange(SIZE))
weave = 0.5 + 0.5 * np.sin(xx * 2 * np.pi / 5.0) * np.sin(yy * 2 * np.pi / 5.0)
for pre, amp in (('gauntlet', 0.16), ('palm', 0.08), ('finger', 0.08), ('thumb', 0.08)):
    mm = mask_of(pre)
    col[mm] = col[mm] * (1 - amp + amp * weave[mm])[:, None]
# overshoe: light ribbed toe cap
mm = mask_of('boot_')
cap = mm & (fv > 0.62)
col[cap] = (200, 200, 197)
rib = cap & (np.sin(fv * 90.0) > 0.55)
col[rib] = (160, 160, 158)
# fingertips (silicone)
for pre in ('finger', 'thumb'):
    mm = mask_of(pre) & (fv > 0.72)
    col[mm] = (112, 126, 142)
# gauntlet cuff end darker
mm = mask_of('gauntlet'); col[mm] = col[mm] * (0.78 + 0.22 * smooth(fv[mm], 0.0, 0.5))[:, None]
# sole tread lighter grooves
mm = mask_of('sole_')
tread = (np.sin(pos[..., 2] * 2 * np.pi / 0.022 + pos[..., 0] * 3) > 0.2)
col[mm & tread] = (84, 88, 96)

# red stripes (commander)
if cmd:
    for sx in (-1, 1):
        mm = mask_of(f'arm_{sx}')
        b = mm & ((fv > 0.215) & (fv < 0.30))
        col[b] = RED
        mm = mask_of(f'leg_{sx}')
        b = mm & (fv > 0.66) & (fv < 0.73)
        col[b] = RED
    mm = mask_of('leva')
    ang = np.degrees(np.arctan2(pos[..., 0] - 0.0, -(pos[..., 2] - 0.137)))
    el = np.degrees(np.arcsin(np.clip((pos[..., 1] - 0.757) / 0.19, -1, 1)))
    stripe = mm & (el > 24) & ((np.abs(ang) < 8) | (np.abs(ang) > 172))
    col[stripe] = RED

# decals by 3D projection
Hs = meta['S']
sL = Hs[-1]
col = project_decal(FLAG, sL + np.array([-0.075, 0.062, -0.0]), nrm(np.array([0.0, 0.0, 1.0])), np.array([0, 1.0, 0]), 0.105, 0.066, pos, nor, col, 0.06)
sR = Hs[1]
nasa_c = np.array([0.17, 0.545, astronaut.tz(0.545) - astronaut.try_(0.545) * 0.80])
col = project_decal(NASA, nasa_c, np.array([1.0, 0, 0.1]), np.array([0, 1.0, 0.12]), 0.082, 0.082, pos, nor, col, 0.06)

ao_path = f'{W}/bake/{fig}_ao_full.png'
ao = np.ones((SIZE, SIZE))
if os.path.exists(ao_path):
    from PIL import ImageFilter
    ao = np.asarray(Image.open(ao_path).convert('L').filter(ImageFilter.GaussianBlur(2.2)), float) / 255.0
# dust (colour pass): grey-brown regolith, heaviest on overshoes, gloves, shins, knees; streaks follow the fold valleys
streak = nz.fbm(np.stack([fu * 46.0, fv * 4.0, np.full_like(fu, 3.0)], -1) + pid[..., None] * 0.37, 1.0, 3) * 0.5 + nz.fbm(pos, 11.0, 3) * 0.35
valley = np.clip(1 - ao, 0, 1)
D = np.zeros_like(y)
def put(prefix, val):
    global D
    D = np.where(mask_of(prefix), val, D)
put('leg_', 0.95 * smooth(fv, 0.38, 0.78) + 0.0 * fv)             # thigh clean, knee and shin dirty
put('arm_', 0.55 * smooth(fv, 0.72, 1.0) + 0.18 * np.exp(-((fv - 0.5) / 0.07) ** 2))   # forearm fades out, elbow smudge
put('shoulder_', 0.03)
for pre in ('palm', 'finger', 'thumb'): put(pre, 0.85)
put('gauntlet', 0.6)
for pre in ('boot_', 'shaft_', 'sole_'): put(pre, 0.95)
put('torso', 0.04 + 0.4 * smooth(0.14 - fv, 0.0, 0.14))             # trace; light smudge on the seat of the suit
put('plss', 0.03 + 0.4 * smooth(0.2 - fv, 0.0, 0.2))                # light smudge along the bottom edge
for pre in ('ops', 'leva', 'collar', 'brim', 'sideshade'): put(pre, 0.02)
put('pocket', 0.5); put('kneepanel', 0.8); put('shinpanel', 0.8)
D = D * (0.45 + 1.1 * valley ** 0.7) * (0.7 + 0.6 * np.clip(0.5 + streak, 0, 1))
D = np.clip(D, 0, 1)
D = smooth(D, 0.04, 0.9)
dustc = DUST * (0.85 + 0.3 * (nz.fbm(pos, 15.0, 2) + 1) * 0.5)[..., None]
col = col * (1 - D[..., None] * 0.9) + dustc * (D[..., None] * 0.9)
# fabric variation
col *= (0.985 + 0.03 * (nz.fbm(pos, 3.0, 2))[..., None])
# seam lines on cloth parts
for pre in ('torso', 'arm_', 'leg_', 'plss', 'ops'):
    mm = mask_of(pre)
    for s in (0.0, 0.5, 1.0):
        d = np.abs(fu - s)
        col[mm & (d < 0.004)] *= 0.9
col[~valid] = col[~valid]  # padding untouched

col *= (0.5 + 0.5 * ao)[..., None]
img = np.clip(col, 0, 255)
# palette cells
per = SIZE // 16
for k, c in enumerate(cols):
    cx = (k % per) * 16; cy = SIZE - 40 + (k // per) * 16
    img[cy:cy + 16, cx:cx + 16] = tuple(v * 0.86 for v in c) if min(c) > 195 else c
# dilate padding: fill invalid texels from nearest valid via iterative max-blur
inv = ~valid
inv[SIZE - 40:] = False
for _ in range(6):
    m = (~inv).astype(np.float32)[..., None]
    acc = img * m
    s = np.zeros_like(acc); c = np.zeros_like(m)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            s += np.roll(np.roll(acc, dy, 0), dx, 1); c += np.roll(np.roll(m, dy, 0), dx, 1)
    fill = inv & (c[..., 0] > 0)
    img[fill] = (s / np.maximum(c, 1))[fill]
    inv = inv & ~fill
out = Image.fromarray(img.astype(np.uint8))
out.save(f'{W}/{fig}_color_2048.png')
out.resize((1024, 1024), Image.LANCZOS).save(f'{W}/{fig}_color_1024.png')
print('colour atlas written', fig)
