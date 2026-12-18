"""ALSEP textures (numpy + PIL): crumpled-foil normal maps (gold Kapton, aluminised Mylar) and the US flag.
usage: python3 -I alsep_tex.py <size> <outdir>"""
import sys, os
import numpy as np
from PIL import Image, ImageDraw
S = int(sys.argv[1]); out = sys.argv[2]; os.makedirs(out, exist_ok=True)
rng = np.random.default_rng(15)

def blur_tile(a, sigma):
    f = np.fft.fft2(a); fy = np.fft.fftfreq(a.shape[0])[:, None]; fx = np.fft.fftfreq(a.shape[1])[None, :]
    return np.real(np.fft.ifft2(f * np.exp(-2 * (np.pi * sigma) ** 2 * (fx ** 2 + fy ** 2))))

def crumple(strength, seed):
    r = np.random.default_rng(seed); h = np.zeros((S, S))
    for sg, w in ((S / 70, 1.0), (S / 150, 0.6), (S / 320, 0.25)):
        n = blur_tile(r.standard_normal((S, S)), sg); n /= n.std()
        h += w * np.clip(1 - np.abs(n), 0, 1) ** 1.5           # creases: ridges where the noise crosses zero
    h = blur_tile(h, 0.8)
    gy, gx = np.gradient(h); k = strength * S / 512
    n = np.dstack([-gx * k, -gy * k, np.ones_like(h)]); n /= np.linalg.norm(n, axis=2, keepdims=True)
    return h, n

def save_n(n, p): Image.fromarray(((n * 0.5 + 0.5) * 255).astype(np.uint8)).save(p)

# ---- gold Kapton: the LM's approach (lm_tex.py): many sharp periodic fold lines with local envelopes, normals from the height field,
# bright amber-gold albedo with slow variation only (no speckle), ORM map (rough ~0.19 rising on the creases, metal 0.9)
def noise(n, cutoff, rng, power=2.0):
    F = np.fft.fft2(rng.standard_normal((n, n))); kx = np.fft.fftfreq(n)[:, None] * n; ky = np.fft.fftfreq(n)[None, :] * n
    F *= 1.0 / (1.0 + (np.hypot(kx, ky) / cutoff) ** power); F[0, 0] = 0; g = np.fft.ifft2(F).real
    return g / (np.abs(g).max() + 1e-9)
def tri(x): return np.abs(((x + 0.5) % 1.0) - 0.5) * 2.0
def folds(n, r, count, kmin, kmax, local=0.7, amp_pow=0.6, sharp=0.35):
    y, x = np.mgrid[0:n, 0:n] / n; h = np.zeros((n, n), np.float32)
    for i in range(count):
        kk = np.exp(r.uniform(np.log(kmin), np.log(kmax))); ang = r.uniform(0, np.pi)
        a_ = int(round(np.cos(ang) * kk)); b_ = int(round(np.sin(ang) * kk))
        if a_ == 0 and b_ == 0: a_ = 1
        w = tri(a_ * x + b_ * y + r.uniform()); w = np.where(w < sharp, w * w / sharp * 0.5, w - sharp * 0.5)
        env = noise(n, 3 + r.uniform(0, 5), r, 2.0); env = np.clip(env * 2.5 * local + (1 - local) * 0.6 + 0.2, 0, 1) ** 2
        h += (w * env / np.hypot(a_, b_) ** amp_pow * r.choice([-1, 1])).astype(np.float32)
    return h
def nrm(h, strength):
    gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5 * S * strength; gy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5 * S * strength
    n = np.stack([-gx, gy, np.ones_like(h)], -1); return n / np.linalg.norm(n, axis=2, keepdims=True), np.hypot(gx, gy)
def save_n(n, p): Image.fromarray(((n * 0.5 + 0.5) * 255).astype(np.uint8)).save(p)
r_ = np.random.default_rng(11)
h = folds(S, r_, 260, 3, 34, 0.75, 0.55, 0.004); h /= np.abs(h).max()
n, g = nrm(h, 0.55); save_n(n, f'{out}/gold_n.png')
lf = np.clip(noise(S, 3, r_) * 0.5 + 0.5, 0, 1)[..., None] * np.clip(0.4 + 0.6 * np.abs(h)[..., None], 0, 1)
c = np.array([226, 178, 96])[None, None] / 255 * (1 - lf) + np.array([196, 104, 48])[None, None] / 255 * lf * 0.8 + 0 * lf
Image.fromarray(np.clip(c * 255, 0, 255).astype(np.uint8)).save(f'{out}/gold_c.png')
rough = np.clip(0.26 + 0.10 * np.clip(g, 0, 1), 0.05, 1)
Image.fromarray((np.stack([np.ones_like(rough), rough, np.full_like(rough, 0.8)], -1) * 255).astype(np.uint8)).save(f'{out}/gold_orm.png')
# aluminised Mylar: softer, larger creases
r_ = np.random.default_rng(3); h = folds(S, r_, 120, 2, 16, 0.8, 0.5, 0.01); h /= np.abs(h).max(); n, g = nrm(h, 0.3); save_n(n, f'{out}/silver_n.png')

# US flag, 3:5 as flown. Hoist at the left. Canton: 7 stripes tall, 2/5 of the length wide, 50 stars in 9 rows (6,5,...).
W = 1024; H = int(W * 3 / 5)
im = Image.new('RGB', (W, H), (244, 244, 240)); d = ImageDraw.Draw(im)
red = (178, 34, 52); blue = (60, 59, 110); sh = H / 13
for i in range(0, 13, 2): d.rectangle([0, int(i * sh), W, int((i + 1) * sh)], fill=red)
cw, ch = int(W * 0.4), int(7 * sh); d.rectangle([0, 0, cw, ch], fill=blue)
import math
def star(cx, cy, r):
    p = []
    for k in range(10):
        a = -math.pi / 2 + k * math.pi / 5; rr = r if k % 2 == 0 else r * 0.382
        p.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(p, fill=(250, 250, 250))
for row in range(9):
    cnt = 6 if row % 2 == 0 else 5
    for k in range(cnt):
        x = cw * (0.05 + (0.9 / 11) * ((2 * k + 1) if row % 2 == 0 else (2 * k + 2)) * 0.5 * 1.0)
        x = cw * ((1 + 2 * k) / 12 + (0 if row % 2 == 0 else 1 / 12)) if row % 2 == 0 else cw * ((2 + 2 * k) / 12)
        y = ch * (row + 1) / 10
        star(x, y, ch * 0.058)
# nylon sheen / folds from storage: slight darkening bands
a = np.asarray(im).astype(float)
yy = np.linspace(0, 1, H)[:, None]; xx = np.linspace(0, 1, W)[None, :]
fold = 1 - 0.06 * (np.sin(xx * 38 + 0.8 * np.sin(yy * 9)) * 0.5 + 0.5)
a = a * fold[..., None]
Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(f'{out}/flag_c.png')
print('textures ok', S)
