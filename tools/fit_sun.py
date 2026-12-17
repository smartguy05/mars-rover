#!/usr/bin/env python3
"""Fit the sun direction baked into an orthophoto, from the terrain's own heights.

    python3 -I tools/fit_sun.py [work/apollo17] [--az 220 320] [--el-max 46]

(defaults: Apollo 17's afternoon sun; Apollo 15's is a high morning sun:
--az 80 180 --el-max 62)

Reads heights.npy (the 2 m play-area heightmap, metres), ortho_tex.png (the
levelled orthophoto on the game grid, TEX m/px), geometry.json and, if present,
seams.json (where the north-south strip seams are), all written by
tools/lroc_build.py.

Method (brightness vs. surface orientation, the regression used for Jezero
extended with cast shadows): for each candidate sun (azimuth, elevation) the
heightmap is shaded with a Lommel-Seeliger law, mu0 / (mu0 + mu) for a nadir
view, which is how the regolith reflects; cells in cast shadow (found by
a running horizon maximum toward the sun) are set to 0. Both that rendering and the
photo, averaged to the grid, are band-passed (~2 cells to 128 m) so albedo
patches and the stretch do not count, and the score is their correlation.
Azimuth is mostly fixed by which slopes are bright, elevation by how dark the
away-facing slopes get and how long the shadows are. A coarse grid at 8 m is
refined by a finer one at 4 m around each region's best cell. Fitted over
the whole area, per strip (the bands between seams) and around the landing
site; results go to <work>/sun_fit.json.
"""
import json
import math
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

Image.MAX_IMAGE_PIXELS = None


def shade(h: np.ndarray, dx: float, az: float, el: float) -> np.ndarray:
    gy, gx = np.gradient(h, dx)  # gy: d/dz (south), gx: d/dx (east)
    # unit normal in (east, north, up); north = -z
    n = np.stack([-gx, gy, np.ones_like(h)])
    n /= np.linalg.norm(n, axis=0)
    a, e = math.radians(az), math.radians(el)
    L = np.array([math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)])
    mu0 = np.maximum(0, np.tensordot(L, n, 1))
    mu = n[2]
    img = mu0 / (mu0 + mu)
    return img * (1 - cast_shadow(h, dx, az, el))


def cast_shadow(h: np.ndarray, dx: float, az: float, el: float) -> np.ndarray:
    """1 where the terrain toward the sun rises above the sun's elevation.

    The grid is rotated so the sun lies straight west (-x); then a cell is in
    shadow when max over cells j west of it of h_j - (i - j) dx tan(el) exceeds
    h_i, a running maximum of h_j + j dx tan(el) along each row.
    """
    t = math.tan(math.radians(el))
    ang = az - 270.0
    pad = np.pad(h, 4, mode='edge')
    r = ndi.rotate(pad, ang, order=1, reshape=True, mode='constant', cval=np.nan)
    rr = np.where(np.isfinite(r), r, -1e9)
    lift = rr + (np.arange(r.shape[1]) * dx * t)[None, :]
    prev = np.maximum.accumulate(lift, axis=1)
    prev = np.concatenate([np.full((r.shape[0], 1), -1e18), prev[:, :-1]], axis=1)
    sh = (prev > lift + 0.05).astype(np.float32)
    back = ndi.rotate(sh, -ang, order=1, reshape=True, mode='constant', cval=0)
    H, W = pad.shape
    y0, x0 = (back.shape[0] - H) // 2, (back.shape[1] - W) // 2
    return (back[y0:y0 + H, x0:x0 + W][4:-4, 4:-4] > 0.5).astype(np.float32)


def band(x: np.ndarray, dx: float) -> np.ndarray:
    """Band-pass: keep features between ~2 dx and 128 m."""
    return ndi.gaussian_filter(x, 1) - ndi.gaussian_filter(x, 128 / dx)


def corr(s: np.ndarray, img_b: np.ndarray, mask: np.ndarray) -> float:
    a, b = s[mask], img_b[mask]
    a = a - a.mean()
    b = b - b.mean()
    return float((a * b).sum() / math.sqrt((a * a).sum() * (b * b).sum()))


def fit(levels: list, masks: dict) -> dict:
    """Best (azimuth, elevation) for every region in `masks`, from one rendering per candidate.

    `levels` is [(h, dx, img_b, masks_at_that_res), ...] coarse first: the coarse
    grid is searched on levels[0], the fine grid around each region's best on levels[-1].
    """
    scores = {k: {} for k in masks}

    def run(level, cands):
        h, dx, img_b, ms = level
        for az, el in cands:
            if (az, el) in scores[next(iter(ms))]:
                continue
            sb = band(shade(h, dx, az, el), dx)
            for k, m in ms.items():
                scores[k][(az, el)] = corr(sb, img_b, m)

    run(levels[0], [(float(az), float(el)) for az in range(AZ_RANGE[0], AZ_RANGE[1] + 1, 10)
                    for el in (6, 10, 14, 18, 24, 30, 38, 46, 54, 62, 70) if el <= EL_MAX])
    coarse = {k: max(v.items(), key=lambda kv: kv[1])[0] for k, v in scores.items()}
    scores = {k: {} for k in masks}
    for k in masks:
        az0, el0 = coarse[k]
        run(levels[-1], [(float(az), float(el)) for az in np.arange(az0 - 6, az0 + 6.1, 2)
                         for el in np.arange(max(2.0, el0 - 4.5), el0 + 4.6, 1.5)])
    out = {}
    for k, m in masks.items():
        (az, el), c = max(scores[k].items(), key=lambda kv: kv[1])
        # half-width of the region where the score is within 0.01 of the peak: a rough precision
        near = [q for q, v in scores[k].items() if v > c - 0.01 and abs(q[0] - az) <= 10 and abs(q[1] - el) <= 8]
        daz = max(1.0, (max(q[0] for q in near) - min(q[0] for q in near)) / 2)
        de = max(0.75, (max(q[1] for q in near) - min(q[1] for q in near)) / 2)
        print(f'{k}: azimuth {az:.0f} +-{daz:.0f} deg, elevation {el:.1f} +-{de:.1f} deg '
              f'(corr {c:.3f}, {int(m.sum())} cells)', flush=True)
        out[k] = {'azimuthDeg': az, 'elevationDeg': el, 'corr': c, 'az_pm': daz, 'el_pm': de, 'cells': int(m.sum())}
    return out


AZ_RANGE = (220, 320)  # coarse azimuth search (deg); --az a0 a1 changes it
EL_MAX = 46  # highest coarse elevation (deg); --el-max e raises it (54, 62, 70)


def main():
    global AZ_RANGE, EL_MAX
    args = sys.argv[1:]
    if '--az' in args:  # coarse azimuth search range, e.g. --az 80 180 for a morning sun
        i = args.index('--az')
        AZ_RANGE = (int(args[i + 1]), int(args[i + 2]))
        del args[i:i + 3]
    if '--el-max' in args:
        i = args.index('--el-max')
        EL_MAX = float(args[i + 1])
        del args[i:i + 2]
    work = args[0] if args else 'work/apollo17'
    h = np.load(f'{work}/heights.npy').astype(np.float64)
    tex = np.asarray(Image.open(f'{work}/ortho_tex.png')).astype(np.float32)
    geo = json.load(open(f'{work}/geometry.json'))
    dx = geo['dtm_res']
    f = int(round(dx / geo['tex_m_per_px']))
    H, W = h.shape
    img = tex[:H * f, :W * f].reshape(H, f, W, f).mean((1, 3))
    # fine search at 4 m, coarse at 8 m: enough for the shading at these slopes
    def level(n):
        hh = h[:H // n * n, :W // n * n].reshape(H // n, n, W // n, n).mean((1, 3))
        ii = img[:H // n * n, :W // n * n].reshape(H // n, n, W // n, n).mean((1, 3))
        v = (ii > 1) & (ii < 254)
        v = ndi.binary_erosion(v, iterations=2)
        e = max(2, int(160 / (n * dx)))
        v[:e] = v[-e:] = False
        v[:, :e] = v[:, -e:] = False
        return hh, n * dx, band(np.log(np.maximum(ii, 1)), n * dx), v

    lv4, lv8 = level(2), level(4)

    def region_masks(lv):
        hh, d, _, valid = lv
        Hn, Wn = hh.shape
        xm = (np.arange(Wn) + 0.5) * d
        zm = (np.arange(Hn) + 0.5) * d
        return valid, xm, zm

    regions = {'whole area': lambda xm, zm: np.ones((zm.size, xm.size), bool)}
    # per strip: NAC strips run north-south, so they are the bands between the
    # strip edges in seams.json (optional, written by hand: lroc_build.py no
    # longer levels seams); the 1.2 m fill gap is left out
    if os.path.exists(f'{work}/seams.json'):
        sj = json.load(open(f'{work}/seams.json'))
        cuts = sorted(x for x in sj['seams_x_m'] if 0 < x < W * dx)
        edges = [0.0] + cuts + [W * dx]
        gap = sj.get('gap_x_m') or [-1, -1]
        for x0, x1 in zip(edges[:-1], edges[1:]):
            if x1 - x0 < 600:
                continue
            regions[f'x {x0:.0f}..{x1:.0f} m'] = (
                lambda xm, zm, x0=x0, x1=x1: np.broadcast_to(
                    ((xm > x0 + 60) & (xm < x1 - 60) & ~((xm > gap[0] - 60) & (xm < gap[1] + 60)))[None, :],
                    (zm.size, xm.size)))
    # the landing site, where play starts: a 3 km box around the mission's anchor
    meta_fn = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'public', 'missions',
                           os.path.basename(os.path.normpath(work)), 'terrain', 'meta.json')
    if os.path.exists(meta_fn):
        meta = json.load(open(meta_fn))
        R, kx = meta['radius_m'], math.cos(math.radians(meta['lat_ts_deg']))
        ax = math.radians(meta['anchor']['lon']) * R * kx - meta['origin_x']
        az_ = meta['origin_y'] - math.radians(meta['anchor']['lat']) * R
        regions['landing site (3 km box)'] = lambda xm, zm: (
            (np.abs(xm - ax) < 1500)[None, :] & (np.abs(zm - az_) < 1500)[:, None])
    levels = []
    for lv in (lv8, lv4):
        valid, xm, zm = region_masks(lv)
        ms = {k: valid & f(xm, zm) for k, f in regions.items()}
        levels.append((lv[0], lv[1], lv[2], ms))
    out = fit(levels, levels[-1][3])
    json.dump(out, open(f'{work}/sun_fit.json', 'w'), indent=1)


if __name__ == '__main__':
    main()
