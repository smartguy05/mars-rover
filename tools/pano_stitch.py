#!/usr/bin/env python3
"""Stage 3 of the panorama bake: stitch the real photos and fill the gaps.

For every waypoint in work/pano/plan.json that has a fill render
(work/pano/render/<rmc>.jpg + _mask.png, from pano_render.mjs):

  1. download its Navcam tiles (cached in work/pano/img/),
  2. reproject each tile onto a 360x180 equirectangular canvas through NASA's
     own CAHVORE camera model for that tile (so placement is the real pointing,
     fisheye distortion included),
  3. white-balance the raw, uncalibrated colour,
  4. colour-match the game's fill render to the photos — a global match per
     sky/ground, then a smooth correction field diffused outward from the photo
     edges, so the fill meets the photos at the same colour everywhere,
  5. composite photos over fill with a short feather and write
     public/missions/jezero/pano/<rmc>_{w,e}.webp plus an entry in
     public/missions/jezero/data/panos.json.

Equirect layout matches src/debug/panoBake.ts: u = compass azimuth / 360 with
north at the left edge, v = (90 - elevation) / 180.

Usage: tools/pano_stitch.py [--only rmc,rmc] [--jobs N] [--preview DIR] [--resume]
  --resume skips waypoints that are already in panos.json with both halves on disk.
"""
import io
import json
import math
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, 'work', 'pano')
MISSION = os.path.join(ROOT, 'public', 'missions', 'jezero')
OUT = os.path.join(MISSION, 'pano')
UA = 'jezero-pano-bake/1.0'

# Raw Navcam colour is straight off the Bayer sensor (green-yellow cast).
# Per-channel gains, applied to display values, that bring it to the natural
# butterscotch-sky / red-brown-ground balance of NASA's calibrated products.
WB = np.array([1.15, 0.90, 1.12], dtype=np.float32)
# Navcam optical centre and frame size in full-sensor pixels
OPT_X, OPT_Y, FULL_W, FULL_H = 2594.0, 1943.0, 5120.0, 3840.0
FEATHER_FULL_PX = 360.0  # cross-fade width between overlapping pointings
OUT_W = 6144  # output equirect width; ~17 px/deg, about native for a 70 deg view on a 1080p screen
EDGE_GAIN = 3.5  # photo->fill transition happens in the outer 1/EDGE_GAIN of that


def download(frame):
    path = os.path.join(WORK, 'img', frame['id'] + '.jpg')
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    for i in range(4):
        try:
            req = urllib.request.Request(frame['url'], headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            Image.open(io.BytesIO(data)).verify()
            with open(path + '.tmp', 'wb') as f:
                f.write(data)
            os.replace(path + '.tmp', path)
            return path
        except Exception:  # noqa: BLE001 - retry any transport/decode error
            time.sleep(2 * (i + 1))
    return None


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def dirs_site(rows, cols, W, H):
    """Unit view directions in the site frame (north, east, down) for equirect pixels."""
    az = (cols.astype(np.float32) + 0.5) / W * (2 * np.pi)
    el = (0.5 - (rows.astype(np.float32) + 0.5) / H) * np.pi
    ce = np.cos(el)[:, None]
    n = ce * np.cos(az)[None, :]
    e = ce * np.sin(az)[None, :]
    d = np.broadcast_to(-np.sin(el)[:, None], n.shape)
    return np.stack([n, e, d], axis=-1)


def project(model, d):
    """CAHV/CAHVOR/CAHVORE 3D->2D for directions (points at infinity). Returns x, y, valid."""
    A = np.asarray(model['A'], np.float32)
    Hv = np.asarray(model['H'], np.float32)
    Vv = np.asarray(model['V'], np.float32)
    if model['type'] == 'CAHV' or 'O' not in model:
        rp = d
    else:
        O = np.asarray(model['O'], np.float32)
        O = O / np.linalg.norm(O)
        R = np.asarray(model['R'], np.float32)
        zeta = d @ O
        lam3 = d - zeta[..., None] * O
        lam = np.linalg.norm(lam3, axis=-1)
        if model['type'] == 'CAHVOR':
            tau = (lam / np.maximum(zeta, 1e-6)) ** 2
            mu = R[0] + R[1] * tau + R[2] * tau * tau
            rp = d + mu[..., None] * lam3
        else:
            theta = np.arctan2(lam, zeta)
            mtype = int(round(model.get('mtype', 2)))
            lin = 1.0 if mtype == 1 else 0.0 if mtype == 2 else float(model.get('mparm', 0.0))
            if lin > 1e-6:
                chi = np.tan(np.minimum(lin * theta, 1.5)) / lin
            elif lin < -1e-6:
                chi = np.sin(lin * theta) / lin
            else:
                chi = theta
            chi = np.maximum(chi, 1e-6)
            chi2 = chi * chi
            mu = R[0] + R[1] * chi2 + R[2] * chi2 * chi2
            rp = (lam / chi)[..., None] * O + (1.0 + mu)[..., None] * lam3
            # on-axis: lam -> 0 and the two terms above vanish together
            rp = np.where((theta < 1e-4)[..., None], d, rp)
    alpha = rp @ A
    ok = alpha > 1e-6
    alpha = np.where(ok, alpha, 1.0)
    return (rp @ Hv) / alpha, (rp @ Vv) / alpha, ok & ((d @ A) > 0.17)


def bilinear(img, x, y):
    h, w = img.shape[:2]
    x = np.clip(x, 0, w - 1.001)
    y = np.clip(y, 0, h - 1.001)
    x0 = x.astype(np.int32)
    y0 = y.astype(np.int32)
    fx = (x - x0)[..., None]
    fy = (y - y0)[..., None]
    a = img[y0, x0]
    b = img[y0, x0 + 1]
    c = img[y0 + 1, x0]
    dd = img[y0 + 1, x0 + 1]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + dd * fx) * fy


def box_blur(a, r, wrap_x=True):
    """Separable box blur of a 2D/3D array; horizontal axis wraps (it is azimuth)."""
    def blur_axis(v, axis, wrap):
        pad = [(0, 0)] * v.ndim
        pad[axis] = (r + 1, r)
        p = np.pad(v, pad, mode='wrap' if wrap else 'edge')
        c = np.cumsum(p, axis=axis, dtype=np.float64)
        n = v.shape[axis]
        hi = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis)
        lo = np.take(c, np.arange(0, n), axis=axis)
        return ((hi - lo) / (2 * r + 1)).astype(np.float32)
    return blur_axis(blur_axis(a, 1, wrap_x), 0, False)


def push_pull(val, wgt, wrap=True):
    """Fill val where wgt == 0 by diffusing from where wgt > 0 (pyramid push-pull)."""
    h, w = wgt.shape
    if h <= 1 or w <= 1 or not (wgt <= 0).any():
        return val
    h2, w2 = (h + 1) // 2, (w + 1) // 2
    vp = np.zeros((h2 * 2, w2 * 2, val.shape[2]), np.float32)
    wp = np.zeros((h2 * 2, w2 * 2), np.float32)
    vp[:h, :w] = val * wgt[..., None]
    wp[:h, :w] = wgt
    ws = wp.reshape(h2, 2, w2, 2).sum((1, 3))
    vs = vp.reshape(h2, 2, w2, 2, -1).sum((1, 3))
    lo = push_pull(vs / np.maximum(ws, 1e-6)[..., None], np.minimum(ws, 1.0), wrap)
    up = np.repeat(np.repeat(lo, 2, 0), 2, 1)[:h, :w]
    up = box_blur(up, 1, wrap)
    k = np.clip(wgt, 0, 1)[..., None]
    return val * k + up * (1 - k)


def group_extent(frames):
    """Union rectangle (full-sensor px) of the tiles shot in one exposure."""
    x0 = min(f['rect'][0] - 1 for f in frames)
    y0 = min(f['rect'][1] - 1 for f in frames)
    x1 = max(f['rect'][0] - 1 + f['rect'][2] for f in frames)
    y1 = max(f['rect'][1] - 1 + f['rect'][3] for f in frames)
    return x0, y0, x1, y1


def select_tiles(frames):
    """Dedupe to one tile per (exposure, sensor rect); attach each exposure's full extent."""
    groups = {}
    for f in frames:
        if 'SAPP' in f['id']:
            continue  # sun-finding shots for attitude updates: a blown-out sun, not scenery
        A = f['model']['A']
        if -A[2] / math.sqrt(sum(a * a for a in A)) > math.sin(math.radians(10)):
            continue  # sky surveys (boresight above the horizon): sun, flare rings, no ground to calibrate on
        # tiles of one exposure share a spacecraft-clock stamp
        groups.setdefault((f['instrument'], f['id'].split('_')[2]), []).append(f)
    tiles = []
    for gi, gframes in enumerate(groups.values()):
        # the same tile is often delivered twice (different compression); keep the sharper
        best = {}
        for f in gframes:
            k = tuple(f['rect'])
            if k not in best or f['scale'] < best[k]['scale']:
                best[k] = f
        ext = group_extent(best.values())
        for f in best.values():
            if os.path.exists(os.path.join(WORK, 'img', f['id'] + '.jpg')):
                tiles.append({**f, 'group': gi, 'extent': ext})
    return tiles


def footprint(t, W, H, coarse_dirs, CO):
    """Rows/cols of the equirect canvas a tile can touch (cols may wrap past north)."""
    dw, dh = t['dim']
    x, y, ok = project(t['model'], coarse_dirs)
    ok &= (x >= -8) & (x <= dw + 8) & (y >= -8) & (y <= dh + 8)
    if not ok.any():
        return None
    rr = np.where(ok.any(1))[0]
    rows = np.arange(max(0, rr[0] * CO - CO), min(H, rr[-1] * CO + 2 * CO))
    cc = ok.any(0)
    if cc.all():
        cols = np.arange(W)
    else:
        idx = np.where(cc)[0]
        gaps = np.diff(np.concatenate([idx, [idx[0] + len(cc)]]))
        start = idx[(np.argmax(gaps) + 1) % len(idx)]
        n = len(cc) - gaps.max() + 1
        cols = (np.arange(start * CO - CO, (start + n) * CO + CO)) % W
    return rows, cols


def sample_tile(t, img, W, H, coarse_dirs, CO):
    """Reproject one tile: returns rows, cols, rgb, valid, and full-sensor coords X, Y."""
    fp = footprint(t, W, H, coarse_dirs, CO)
    if fp is None:
        return None
    rows, cols = fp
    dw, dh = t['dim']
    x, y, ok = project(t['model'], dirs_site(rows, cols, W, H))
    ok &= (x >= 0) & (x <= dw - 1) & (y >= 0) & (y <= dh - 1)
    if not ok.any():
        return None
    ih, iw = img.shape[:2]
    rgb = bilinear(img, x * (iw / dw), y * (ih / dh))
    sc = t['rect'][2] / dw  # full-sensor px per delivered px
    return rows, cols, rgb, ok, x, y, t['rect'][0] - 1 + x * sc, t['rect'][1] - 1 + y * sc


def radius2(X, Y):
    return ((X - OPT_X) ** 2 + (Y - OPT_Y) ** 2) / (OPT_X ** 2 + OPT_Y ** 2)


LOW_W, LOW_H, LOW_CO = 1536, 768, 4


def lowres_samples(tiles, images):
    """Every tile reprojected onto a small equirect canvas (for the photometric solves)."""
    coarse = dirs_site(np.arange(LOW_CO // 2, LOW_H, LOW_CO), np.arange(LOW_CO // 2, LOW_W, LOW_CO), LOW_W, LOW_H)
    out = []
    for t, img in zip(tiles, images):
        small = np.asarray(Image.fromarray((img * 255).astype(np.uint8)).resize(
            (img.shape[1] // 3, img.shape[0] // 3), Image.BOX), np.float32) / 255
        r = sample_tile(t, small, LOW_W, LOW_H, coarse, LOW_CO)
        if r is None:
            out.append(None)
            continue
        rows, cols, rgb, ok, x, y, X, Y = r
        out.append({'rows': rows, 'cols': cols, 'rgb': rgb, 'ok': ok, 'r2': radius2(X, Y)})
    return out


def solve_gains(low):
    """Per-tile gain + one shared radial vignette, from every overlap between tiles.

    NASA's browse JPEGs are contrast-stretched tile by tile, and the Navcam
    lens darkens toward its edges; both show as steps and bands in a mosaic.
    In log space each overlapping sample gives one linear equation
        c_i - v(r_i) + log x_i = c_j - v(r_j) + log x_j,   v(r) = k1 r^2 + k2 r^4.
    Returns (c per tile, (k1, k2)).
    """
    samp = []
    for s in low:
        if s is None:
            samp.append(None)
            continue
        lum = s['rgb'] @ np.array([0.3, 0.6, 0.1], np.float32)
        ok = s['ok'] & (lum > 0.05) & (lum < 0.96) & (s['r2'] < 0.80)
        flat = (s['rows'][:, None] * LOW_W + s['cols'][None, :])[ok]
        order = np.argsort(flat)
        samp.append((flat[order], np.log(lum[ok])[order], s['r2'][ok][order]))
    n = len(low)
    rows_a, rhs = [], []
    rng = np.random.default_rng(1)
    for i in range(n):
        for j in range(i + 1, n):
            if samp[i] is None or samp[j] is None:
                continue
            _, ia, ja = np.intersect1d(samp[i][0], samp[j][0], assume_unique=True, return_indices=True)
            if len(ia) < 40:
                continue
            if len(ia) > 500:
                pick = rng.choice(len(ia), 500, replace=False)
                ia, ja = ia[pick], ja[pick]
            a = np.zeros((len(ia), n + 2), np.float32)
            a[:, i] = 1
            a[:, j] = -1
            ri, rj = samp[i][2][ia], samp[j][2][ja]
            a[:, n] = -(ri - rj)
            a[:, n + 1] = -(ri * ri - rj * rj)
            rows_a.append(a)
            rhs.append(samp[j][1][ja] - samp[i][1][ia])
    if not rows_a:
        return np.zeros(n, np.float32), (0.0, 0.0)
    A = np.concatenate(rows_a)
    b = np.concatenate(rhs)
    prior = np.eye(n + 2, dtype=np.float32) * 0.3  # gauge: gains near 1, vignette no stronger than the data asks
    prior[n, n] = prior[n + 1, n + 1] = 0.6
    sol = None
    keep = np.ones(len(b), bool)
    for _ in range(3):  # trim outliers (parallax on the rover deck, moving shadows)
        sol, *_ = np.linalg.lstsq(np.concatenate([A[keep], prior]), np.concatenate([b[keep], np.zeros(n + 2, np.float32)]), rcond=None)
        res = A @ sol - b
        keep = np.abs(res) < 2.0 * max(res[keep].std(), 0.02)
    c = sol[:n] - np.median(sol[:n])
    return c.astype(np.float32), (float(sol[n]), float(sol[n + 1]))


def level_seams(low, gains, k1, k2):
    """Per-tile smooth additive correction that makes every tile agree with its neighbours.

    The gain solve leaves small steps (each tile's stretch also has an offset).
    Wherever tiles overlap, take the difference between the tile and the
    average of everything there, keep its low frequencies, and diffuse it
    across the rest of the tile. Returns one low-res correction image per tile.
    """
    total = np.zeros((LOW_H, LOW_W, 3), np.float32)
    count = np.zeros((LOW_H, LOW_W), np.float32)
    fixed = []
    for s, c in zip(low, gains):
        if s is None:
            fixed.append(None)
            continue
        rgb = s['rgb'] * np.minimum(np.exp(c - (k1 * s['r2'] + k2 * s['r2'] ** 2)), 4.0)[..., None]
        ok = (s['ok'] & (s['r2'] < 0.84)).astype(np.float32)
        fixed.append((rgb, ok))
        ix = np.ix_(s['rows'], s['cols'])
        total[ix] += rgb * ok[..., None]
        count[ix] += ok
    cons = total / np.maximum(count, 1)[..., None]
    out = []
    for s, f in zip(low, fixed):
        if s is None:
            out.append(None)
            continue
        rgb, ok = f
        ix = np.ix_(s['rows'], s['cols'])
        m = ok * (count[ix] >= 2)
        if m.sum() < 12:
            out.append(np.zeros_like(rgb))
            continue
        d = (cons[ix] - rgb) * m[..., None]
        mb = box_blur(m, 3, False)
        d = box_blur(d, 3, False) / np.maximum(mb, 1e-3)[..., None]
        w = (mb > 0.02).astype(np.float32)
        out.append(box_blur(push_pull(d * w[..., None], w, False), 2, False))
    return out


def soft_knee(rgb, knee=0.72):
    """Roll highlights off toward 1.0 instead of clipping, keeping hue."""
    m = rgb.max(-1)
    over = np.maximum(m - knee, 0.0)
    m2 = np.where(m > knee, knee + (1 - knee) * (1 - np.exp(-over / (1 - knee))), m)
    return rgb * (m2 / np.maximum(m, 1e-4))[..., None]


SKY_KEEP_DEG = 4.0  # photo sky kept this far above the rendered horizon


def stitch_photos(frames, W, H, ground):
    tiles = select_tiles(frames)
    images = [np.asarray(Image.open(os.path.join(WORK, 'img', t['id'] + '.jpg')).convert('RGB'), np.float32) / 255.0
              for t in tiles]
    acc = np.zeros((H, W, 3), np.float32)
    wsum = np.zeros((H, W), np.float32)
    clip_acc = np.zeros((H, W), np.float32)  # how much of each pixel came from clipped source data
    if not tiles:
        return acc, wsum, clip_acc, 0
    # Photos are trusted up to a few degrees above the render's horizon (distant rims the
    # game terrain does not reach); higher up, Navcam sky is flare, sun and clipped haze,
    # so the reconstructed sky takes over.
    horizon = np.argmax(ground > 0.5, axis=0).astype(np.float32)  # top-most non-sky row per column
    above = (horizon[None, :] - np.arange(H, dtype=np.float32)[:, None]) * (180.0 / H)
    sky_w = 1.0 - smoothstep(SKY_KEEP_DEG, SKY_KEEP_DEG + 5.0, above)
    low = lowres_samples(tiles, images)
    gains, (k1, k2) = solve_gains(low)
    levels = level_seams(low, gains, k1, k2)
    S = W / LOW_W
    CO = 8  # coarse step for finding each tile's footprint
    coarse = dirs_site(np.arange(CO // 2, H, CO), np.arange(CO // 2, W, CO), W, H)
    used = 0
    for t, img, c, lo, lev in zip(tiles, images, gains, low, levels):
        r = sample_tile(t, img, W, H, coarse, CO)
        if r is None or lo is None:
            continue
        rows, cols, rgb, ok, x, y, X, Y = r
        dw, dh = t['dim']
        r2 = radius2(X, Y)
        raw = rgb
        rgb = rgb * np.minimum(np.exp(c - (k1 * r2 + k2 * r2 * r2)), 4.0)[..., None]
        # seam-levelling correction, upsampled from its low-res footprint
        ly = np.clip((rows + 0.5) / S - 0.5 - lo['rows'][0], 0, len(lo['rows']) - 1)
        lx = np.clip(((cols + 0.5) / S - 0.5 - lo['cols'][0]) % LOW_W, 0, len(lo['cols']) - 1)
        rgb = rgb + bilinear(lev, np.broadcast_to(lx[None, :], x.shape), np.broadcast_to(ly[:, None], x.shape))
        # hard-ish weight at the tile's own edge (tiles of one exposure abut)
        wt = np.clip(np.minimum(np.minimum(x, dw - 1 - x), np.minimum(y, dh - 1 - y)) / 5.0, 0, 1)
        # soft weight toward the edge of the whole exposure + the dark lens corners
        ex0, ey0, ex1, ey1 = t['extent']
        edge = np.minimum(np.minimum(X - ex0, ex1 - X), np.minimum(Y - ey0, ey1 - Y))
        wg = smoothstep(0.0, FEATHER_FULL_PX, edge) * (1.0 - smoothstep(0.62, 0.84, r2))
        # blown-out sky carries no colour: let the fill show there instead (only
        # where the render agrees it is sky — sunlit rover hardware is also white)
        clipped = smoothstep(0.93, 0.99, raw.max(-1))
        w = np.where(ok, wt * wg * sky_w[np.ix_(rows, cols)]
                     * (1.0 - clipped * (1.0 - ground[np.ix_(rows, cols)])), 0.0).astype(np.float32)
        clip_acc[np.ix_(rows, cols)] += clipped * w
        acc[np.ix_(rows, cols)] += rgb * w[..., None]
        wsum[np.ix_(rows, cols)] += w
        used += 1
    photo = acc / np.maximum(wsum, 1e-4)[..., None]
    cover = np.clip(wsum * EDGE_GAIN, 0, 1)
    return photo, cover, clip_acc / np.maximum(wsum, 1e-4), used


def white_balance(photo, cover, fill, ground):
    """Bring the mosaic to the game's exposure and colour balance.

    Raw Navcam colour is straight off the Bayer sensor (green-yellow cast) and
    its brightness is whatever the per-tile stretch left. Per-channel gains
    that map the photos' median ground colour onto the render's median ground
    colour fix both at once; the fixed WB is only a fallback.
    """
    H = cover.shape[0]
    el = (0.5 - (np.arange(H) + 0.5) / H) * 180.0
    sel = (cover > 0.98) & (ground > 0.99) & ((el > -30.0) & (el < -4.0))[:, None]
    if sel.sum() < 4000:
        return np.clip(soft_knee(photo * WB), 0, 1)
    g = np.median(fill[sel], 0) / np.maximum(np.median(photo[sel], 0), 1e-3)
    return np.clip(soft_knee(photo * np.clip(g, 0.3, 3.5)), 0, 1)


def match_fill(fill, ground, photo, cover):
    """Colour-match the game render to the photos so the fill meets them without a step.

    Ground: a global mean/contrast match, then the remaining low-frequency
    difference is diffused outward from the photo edges into the gaps.
    Sky: photos only ever show a sliver of sky above the horizon, so the
    render's own sky gradient is kept: its colour is matched globally, and a
    diffused correction that fades out a few degrees up blends it into them.
    """
    H, W = cover.shape
    el = (0.5 - (np.arange(H) + 0.5) / H) * 180.0
    gb = box_blur(ground, max(2, W // 240), True)  # +-1.5 deg around the render's horizon is "unsure"
    sure = cover > 0.98
    is_ground = gb[..., None]

    # --- ground
    g_fill = fill
    sel = sure & (gb > 0.995) & (el > -35.0)[:, None]  # below -35 deg is mostly rover deck
    if sel.sum() >= 4000:
        p, r = photo[sel], fill[sel]
        gain = np.clip(p.std(0) / np.maximum(r.std(0), 1e-3), 0.6, 1.7)
        g_fill = (fill - r.mean(0)) * gain + p.mean(0)
    S = 16
    hs, ws = H // S, W // S
    m = (sure & (gb > 0.995)).astype(np.float32)
    wlo = m[:hs * S, :ws * S].reshape(hs, S, ws, S).mean((1, 3))
    vlo = ((photo - g_fill) * m[..., None])[:hs * S, :ws * S].reshape(hs, S, ws, S, 3).mean((1, 3))
    vlo = vlo / np.maximum(wlo, 1e-6)[..., None]
    wlo = (wlo > 0.25).astype(np.float32)
    if wlo.sum() > 0:
        f = box_blur(push_pull(vlo * wlo[..., None], wlo), 2)
        g_fill = g_fill + np.asarray(
            [np.asarray(Image.fromarray(f[..., c]).resize((W, H), Image.BICUBIC)) for c in range(3)]
        ).transpose(1, 2, 0)

    # --- sky: match colour globally, then pull toward the photos near the horizon only
    s_fill = fill
    sel = sure & (gb < 0.005)
    if sel.sum() >= 1500:
        s_fill = fill * np.clip(photo[sel].mean(0) / np.maximum(fill[sel].mean(0), 1e-3), 0.7, 1.5)
        m = sel.astype(np.float32)
        wlo = m[:hs * S, :ws * S].reshape(hs, S, ws, S).mean((1, 3))
        vlo = ((photo - s_fill) * m[..., None])[:hs * S, :ws * S].reshape(hs, S, ws, S, 3).mean((1, 3))
        vlo = vlo / np.maximum(wlo, 1e-6)[..., None]
        wlo = (wlo > 0.2).astype(np.float32)
        if wlo.sum() > 0:
            f = box_blur(push_pull(vlo * wlo[..., None], wlo), 3)
            up = np.asarray(
                [np.asarray(Image.fromarray(f[..., c]).resize((W, H), Image.BICUBIC)) for c in range(3)]
            ).transpose(1, 2, 0)
            # the diffused correction is only trustworthy close to where it was measured
            s_fill = s_fill + up * np.exp(-np.maximum(el - 4.0, 0.0) / 9.0)[:, None, None]
    return np.clip(g_fill * is_ground + s_fill * (1 - is_ground), 0, 1)


def bake(wp, preview=None):
    rmc = wp['rmc']
    rpath = os.path.join(WORK, 'render', f'{rmc}.jpg')
    if not os.path.exists(rpath):
        return None
    W, H = OUT_W, OUT_W // 2
    # the fill is rendered smaller than the output: it only supplies sky and gaps
    fill = np.asarray(Image.open(rpath).convert('RGB').resize((W, H), Image.BICUBIC), np.float32) / 255.0
    ground = np.asarray(Image.open(rpath.replace('.jpg', '_mask.png')).convert('L').resize((W, H), Image.BILINEAR), np.float32) / 255.0
    photo, cover, clipped, used = stitch_photos(wp['frames'], W, H, ground)
    if used == 0:
        return None
    photo = white_balance(photo, cover, fill, ground)
    # clipped highlights have no real colour; white balance would tint them pink
    photo = photo + (photo.max(-1, keepdims=True) - photo) * clipped[..., None]
    fill = match_fill(fill, ground, photo, cover)
    k = cover[..., None]
    out = photo * k + fill * (1 - k)
    # a trace of grain keeps the smooth rendered fill from looking airbrushed next to sensor noise
    rng = np.random.default_rng(abs(hash(rmc)) % (2 ** 32))
    out += rng.normal(0, 0.006, out.shape[:2]).astype(np.float32)[..., None] * (1 - k)
    img = Image.fromarray((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8))
    if preview:
        img.resize((2048, 1024), Image.LANCZOS).save(os.path.join(preview, f'{rmc}.jpg'), quality=88)
        Image.fromarray((np.clip(photo * k, 0, 1) * 255).astype(np.uint8)).resize((2048, 1024)).save(
            os.path.join(preview, f'{rmc}_photos.jpg'), quality=85)
    os.makedirs(OUT, exist_ok=True)
    img.crop((0, 0, W // 2, H)).save(os.path.join(OUT, f'{rmc}_e.webp'), quality=80, method=4)
    img.crop((W // 2, 0, W, H)).save(os.path.join(OUT, f'{rmc}_w.webp'), quality=80, method=4)
    # where the photos are: mean direction of covered pixels (for the opening view)
    az = (np.arange(W) + 0.5) / W * 2 * np.pi
    el = (0.5 - (np.arange(H) + 0.5) / H) * np.pi
    wgt = cover * np.cos(el)[:, None]
    look_az = math.degrees(math.atan2((wgt * np.sin(az)[None]).sum(), (wgt * np.cos(az)[None]).sum())) % 360
    lmst = sorted(f['lmst'] for f in wp['frames'])[0]
    return rmc, {
        'sol': wp['sol'], 'frames': used, 'coverage': round(float(wgt.sum() / np.cos(el).sum() / W), 3),
        'lookAz': round(look_az, 1), 'yaw': wp.get('yaw'), 'lmst': lmst.split('M')[-1][:5] if 'M' in lmst else '',
    }


def _bake_job(args):
    try:
        return bake(*args)
    except Exception as e:  # noqa: BLE001 - one bad waypoint must not sink the batch
        print(f'  ! {args[0]["rmc"]}: {type(e).__name__}: {e}', flush=True)
        return None


def main():
    opt = lambda n, d=None: sys.argv[sys.argv.index(n) + 1] if n in sys.argv else d  # noqa: E731
    only = opt('--only')
    jobs = int(opt('--jobs', '2'))
    preview = opt('--preview')
    plan = json.load(open(os.path.join(WORK, 'plan.json')))
    if only:
        plan = [w for w in plan if w['rmc'] in only.split(',')]
    plan = [w for w in plan if os.path.exists(os.path.join(WORK, 'render', f"{w['rmc']}.jpg"))]
    os.makedirs(os.path.join(WORK, 'img'), exist_ok=True)
    if preview:
        os.makedirs(preview, exist_ok=True)

    index_path = os.path.join(MISSION, 'data', 'panos.json')
    index = json.load(open(index_path)) if os.path.exists(index_path) else {}
    if '--resume' in sys.argv:
        plan = [w for w in plan if not (w['rmc'] in index and all(
            os.path.exists(os.path.join(OUT, f"{w['rmc']}_{h}.webp")) for h in 'ew'))]
    frames = [f for w in plan for f in w['frames']]
    print(f'{len(plan)} waypoints, {len(frames)} tiles to fetch', flush=True)
    with ThreadPoolExecutor(6) as ex:
        got = list(ex.map(download, frames))
    print(f'{sum(1 for g in got if g)} tiles on disk', flush=True)

    with Pool(jobs) as pool:
        for i, res in enumerate(pool.imap_unordered(_bake_job, [(w, preview) for w in plan])):
            if res:
                index[res[0]] = res[1]
                print(f'{i + 1}/{len(plan)} baked {res[0]} ({res[1]["frames"]} tiles, {res[1]["coverage"]:.0%} photo)', flush=True)
            if (i + 1) % 10 == 0:
                json.dump(index, open(index_path, 'w'), separators=(',', ':'))
    json.dump(dict(sorted(index.items())), open(index_path, 'w'), separators=(',', ':'))
    print(f'{len(index)} panoramas indexed')


if __name__ == '__main__':
    main()
