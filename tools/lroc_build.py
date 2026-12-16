#!/usr/bin/env python3
"""Build a mission's terrain from LROC NAC DTM products (called by tools/preprocess.sh).

Reads its settings from the environment (tools/missions/<id>.sh, exported by
preprocess.sh) and work/<id>/bbox.json (tools/compute_bbox.mjs). Steps, each
cached under work/<id>/ so a re-run only redoes what changed:

  fetch     browse tiles of the DTM products and orthophotos (tools/lroc_zoomify.py)
  register  the gap-fill products (5 m DTM, 1.2 m ortho mosaic) onto the main DTM's
            pixel grid, by correlating their hillshades
  heights   grey + hillshade -> metres for both DTMs (tools/lroc_heights.py), the
            5 m one filling the main one's holes and strip gaps
  ortho     the main orthophoto mosaic resampled to TEX m/px on the game grid, gaps
            filled from the 1.2 m mosaic, strip seams levelled in the gradient domain
  write     height_full.png / height_mini.png / tex/<cx>_<cy>.webp / backdrop_* /
            meta.json in $TERRAIN

Georeferencing: the browse tiles carry none, so the main DTM grid is tied to the
CRS by one surveyed anchor (ANCHOR_LON/LAT at ANCHOR_PX_X/Y, continuous pixel
coordinates of the main DTM) and its pixel size; the CRS is equirectangular on
the body's sphere (RADIUS_M, LAT_TS_DEG), as in src/world/coords.ts.
"""
import json
import math
import os
import sys

import numpy as np
from PIL import Image
from scipy import fft as sfft
from scipy import ndimage as ndi

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lroc_heights as LH  # noqa: E402
from lroc_zoomify import Pyramid  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
E = os.environ
WORK = E['WORK']
TERRAIN = E['TERRAIN']
os.makedirs(WORK, exist_ok=True)
os.makedirs(f'{TERRAIN}/tex', exist_ok=True)

R = float(E['RADIUS_M'])
LAT_TS = float(E['LAT_TS_DEG'])
KX = math.cos(math.radians(LAT_TS))
DTM_RES = float(E['DTM_RES'])  # m per main-DTM pixel (2)
FILL_RES = float(E['FILL_RES'])  # m per fill-DTM pixel (5)
ORTHO_RES = float(E['ORTHO_RES'])  # m per main-ortho pixel (0.6)
FILL_ORTHO_RES = float(E['FILL_ORTHO_RES'])  # m per fill-ortho pixel (1.2)
TEX = float(E['ORTHO_MPP'])  # output m/px (0.5)
MARGIN = 128  # main-DTM px fetched around the play area (SfS tiles, blending)
bbox = json.load(open(f'{WORK}/bbox.json'))


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def cached(name: str):
    return os.path.exists(f'{WORK}/{name}')


# ------------------------------------------------------------------ geometry

def crs_x(lon):
    return math.radians(lon) * R * KX


def crs_y(lat):
    return math.radians(lat) * R


XA, YA = float(E['ANCHOR_PX_X']), float(E['ANCHOR_PX_Y'])
xA, yA = crs_x(float(E['ANCHOR_LON'])), crs_y(float(E['ANCHOR_LAT']))
W = int(round(bbox['width_m'] / DTM_RES))
H = int(round(bbox['height_m'] / DTM_RES))
# sample i of the heightmap is main-DTM pixel ix0 + i (its centre)
ix0 = int(round(XA + (bbox['ulx'] - xA) / DTM_RES - 0.5))
iy0 = int(round(YA + (yA - bbox['uly']) / DTM_RES - 0.5))
origin_x = xA + (ix0 + 0.5 - XA) * DTM_RES
origin_y = yA - (iy0 + 0.5 - YA) * DTM_RES
wx0, wy0 = ix0 - MARGIN, iy0 - MARGIN  # fetch window (main-DTM px)
WW, WH = W + 2 * MARGIN, H + 2 * MARGIN
log(f'play area: {W}x{H} samples at {DTM_RES} m from main-DTM px ({ix0}, {iy0}); '
    f'origin {origin_x:.1f}, {origin_y:.1f}')


def fetch(path: str, name: str, x0, y0, w, h, down=0) -> np.ndarray:
    fn = f'{WORK}/{name}.png'
    if not os.path.exists(fn):
        Image.fromarray(Pyramid(path).window(int(x0), int(y0), int(w), int(h), down, 12)).save(fn)
    return np.asarray(Image.open(fn))


# ------------------------------------------------------------------- fetch

def fetch_full(path, name):
    p = Pyramid(path)
    return fetch(path, name, 0, 0, p.w, p.h)


def fetch_main():
    g = fetch(E['DTM_GREY'], 'dtm_grey', wx0, wy0, WW, WH)
    s = fetch(E['DTM_SHADE'], 'dtm_shade', wx0, wy0, WW, WH)
    d = fetch(E['DTM_DISC'], 'dtm_disc', wx0, wy0, WW, WH)
    leg = fetch_full(E['DTM_LEGEND'], 'dtm_legend')
    return g, s, d, leg


def fill_full():
    p = Pyramid(E['FILL_SHADE'])
    return p.w, p.h


# ---------------------------------------------------------------- register

def register_fill() -> tuple[float, float]:
    """Offsets (cx, cy) with fill px = c + (FILL/DTM ratio)^-1 * main px (pixel indices)."""
    fn = f'{WORK}/fill_register.json'
    if os.path.exists(fn):
        r = json.load(open(fn))
        return r['cx'], r['cy']
    k = DTM_RES / FILL_RES
    s2 = fetch(E['DTM_SHADE'], 'dtm_shade', wx0, wy0, WW, WH).astype(np.float32)
    fw, fh = fill_full()
    guess = json.loads(E['FILL_GUESS'])  # approximate fill px of main px (0,0): [cx, cy]
    big = fetch(E['FILL_SHADE'], 'fill_shade_reg', 0, 0, fw, fh).astype(np.float32)
    res = []
    n = 1600
    for bx, by in [(300, 300), (WW - n - 300, 300), (300, WH - n - 300), (WW - n - 300, WH - n - 300)]:
        blk = s2[by:by + n, bx:bx + n]
        b5 = ndi.zoom(ndi.uniform_filter(blk, 3), k, order=1)
        X2, Y2 = wx0 + bx, wy0 + by
        X5, Y5 = guess[0] + k * X2, guess[1] + k * Y2
        m = 96
        x5i, y5i = int(X5) - m, int(Y5) - m
        N = b5.shape[0]
        ref = big[y5i:y5i + N + 2 * m, x5i:x5i + N + 2 * m]
        A = ref - ref.mean()
        B = np.zeros_like(A)
        B[:N, :N] = b5 - b5.mean()
        c = np.real(np.fft.ifft2(np.fft.fft2(A) * np.conj(np.fft.fft2(B))))[: 2 * m + 1, : 2 * m + 1]
        iy, ix = np.unravel_index(np.argmax(c), c.shape)

        def sub(v, i):
            return 0.5 * (v[i - 1] - v[i + 1]) / (v[i - 1] - 2 * v[i] + v[i + 1]) if 0 < i < len(v) - 1 else 0.0
        peak = c.max() / math.sqrt((A ** 2).sum() * (B ** 2).sum())
        fx, fy = x5i + ix + sub(c[iy], ix), y5i + iy + sub(c[:, ix], iy)
        res.append((float(fx - k * X2), float(fy - k * Y2), float(peak)))
        log(f'  register block {bx},{by}: offset {res[-1][0]:.2f}, {res[-1][1]:.2f} (peak {peak:.2f})')
    good = [r for r in res if r[2] > 0.4]
    if len(good) < 2:
        raise SystemExit('fill registration failed')
    cx = float(np.median([r[0] for r in good]))
    cy = float(np.median([r[1] for r in good]))
    spread = max(np.ptp([r[0] for r in good]), np.ptp([r[1] for r in good]))
    log(f'  fill offset {cx:.2f}, {cy:.2f} fill px (block spread {spread:.2f} px)')
    json.dump({'cx': cx, 'cy': cy, 'spread_px': float(spread), 'blocks': res}, open(fn, 'w'), indent=1)
    return cx, cy


# ----------------------------------------------------------------- heights

def legend_range(name):
    top, bottom = (float(v) for v in E[name].split())
    return top, bottom


def heights(cx, cy):
    out = f'{WORK}/heights.npy'
    if os.path.exists(out):
        return np.load(out)
    k = DTM_RES / FILL_RES
    g, s, d, leg = fetch_main()
    a, b = LH.calibrate(g, d, LH.parse_legend(leg, *legend_range('DTM_LEGEND_RANGE')))
    # fill DTM over the fetch window (+ a margin for its own SfS tiles)
    fx0 = int(cx + k * wx0) - 64
    fy0 = int(cy + k * wy0) - 64
    fww = int(k * WW) + 128
    fwh = int(k * WH) + 128
    fg = fetch(E['FILL_GREY'], 'fill_grey', fx0, fy0, fww, fwh)
    fs = fetch(E['FILL_SHADE'], 'fill_shade', fx0, fy0, fww, fwh)
    fd = fetch(E['FILL_DISC'], 'fill_disc', fx0, fy0, fww, fwh)
    fl = fetch_full(E['FILL_LEGEND'], 'fill_legend')
    la, lb = LH.calibrate(fg, fd, LH.parse_legend(fl, *legend_range('FILL_LEGEND_RANGE')))
    # The crop holds few contours, so the fill's scale is tied to the main DTM
    # instead: per fill grey level, the median main grey at the same ground
    # point, line-fitted (weighted by count). The legend fit is only a check.
    gs = ndi.gaussian_filter(g.astype(np.float32), 1.25 / k)
    fj, fi = np.mgrid[0:fwh, 0:fww]
    mx = (fx0 + fi - cx) / k - wx0
    my = (fy0 + fj - cy) / k - wy0
    inside = (mx > 8) & (my > 8) & (mx < WW - 8) & (my < WH - 8) & (fg > 0) & (fg < 255)
    gm = ndi.map_coordinates(gs, [my[inside], mx[inside]], order=1)
    fv = fg[inside]
    ok = gm > 0.5
    lv, xs, ys, ws = np.unique(fv[ok]), [], [], []
    for v in lv:
        m = gm[ok][fv[ok] == v]
        if m.size >= 50:
            xs.append(float(v)); ys.append(float(np.median(m))); ws.append(math.sqrt(m.size))
    p1, p0 = np.polyfit(xs, ys, 1, w=ws)
    fa, fb = a + b * p0, b * p1
    log(f'  fill: elevation = {fa:.2f} + {fb:.4f} * grey from the 2 m overlap '
        f'(legend fit on this crop: {la:.2f} + {lb:.4f} * grey)')
    del fj, fi, mx, my, inside, gm, fv
    log('heights: fill DTM')
    hf = LH.rebuild(fg, fs.astype(np.float64), fa, fb, FILL_RES, None).astype(np.float64)
    jj, ii = np.mgrid[0:WH, 0:WW]
    X5 = cx + k * (wx0 + ii) - fx0
    Y5 = cy + k * (wy0 + jj) - fy0
    nan = ~np.isfinite(hf)
    f = ndi.map_coordinates(np.where(nan, 0, hf), [Y5, X5], order=1, mode='nearest')
    fn = ndi.map_coordinates(nan.astype(float), [Y5, X5], order=1, mode='nearest')
    f[fn > 0.01] = np.nan
    del jj, ii, X5, Y5
    log('heights: main DTM')
    h = LH.rebuild(g, s.astype(np.float64), a, b, DTM_RES, f.astype(np.float32))
    h = h[MARGIN:MARGIN + H, MARGIN:MARGIN + W]
    if not np.isfinite(h).all():
        raise SystemExit('holes left in the heightmap')
    np.save(out, h)
    json.dump({'main': [a, b], 'fill': [fa, fb], 'fill_legend_fit': [la, lb]}, open(f'{WORK}/calibration.json', 'w'))
    return h


# ------------------------------------------------------------------- ortho

def ortho_coords(rows: np.ndarray, cols: np.ndarray):
    """Main-DTM continuous px of output texel centres (rows/cols of the TEX m/px grid)."""
    x = (cols + 0.5) * TEX  # world metres
    z = (rows + 0.5) * TEX
    X = ix0 + 0.5 + x / DTM_RES
    Y = iy0 + 0.5 + z / DTM_RES
    return X, Y


def seam_columns(L: np.ndarray, nod: np.ndarray) -> np.ndarray:
    """Columns of the coarse ortho grid that hold a strip seam.

    NAC strips run north-south, so a seam is a brightness step that persists
    along whole columns, while a crater's lit and dark walls step both ways
    within a few rows. Step = mean log brightness 6 cells right minus 6 left;
    its median along 301-row runs (~1.4 km), then over the column, must exceed
    SEAM_STEP, and the per-row step must have that sign in at least
    SEAM_AGREE of the rows (natural columns: 0.52 median, 0.63 at the 99th
    percentile). One column per seam (the strongest within 15). The 1.2 m fill
    gap is its own region, so its edges are excluded here.
    """
    k = 6
    cs = np.cumsum(np.pad(L, ((0, 0), (1, 0))), axis=1)
    step = np.zeros_like(L)
    W_ = L.shape[1]
    step[:, k:W_ - k] = ((cs[:, 2 * k + 1:] - cs[:, k + 1:W_ - k + 1]) - (cs[:, k:W_ - k] - cs[:, :W_ - 2 * k])) / k
    step[ndi.binary_dilation(nod, iterations=2 * k)] = np.nan
    med = ndi.median_filter(np.nan_to_num(step), size=(301, 1))
    med[np.isnan(step)] = np.nan
    with np.errstate(all='ignore'):
        prof = np.nan_to_num(np.nanmedian(med, axis=0))
        agree = np.nan_to_num(np.nanmean(np.sign(step) == np.sign(prof)[None, :], axis=0))
    score = np.where((np.abs(prof) > SEAM_STEP) & (agree >= SEAM_AGREE), np.abs(prof), 0)
    score[:k] = score[-k:] = 0
    cols = (score > 0) & (score >= ndi.maximum_filter1d(score, 31))
    for c in np.where(cols)[0]:
        log(f'  seam at coarse column {c}: brightness step {prof[c]:+.3f} (log), sign agreement {agree[c]:.2f}')
    return cols


SEAM_STEP = 0.04
SEAM_AGREE = 0.62
FEATHER_M = 40.0


def ortho(cx5, cy5):
    out = f'{WORK}/ortho_tex.png'
    if os.path.exists(out):
        return np.asarray(Image.open(out))
    r = DTM_RES / ORTHO_RES  # ortho px per main-DTM px
    ox0, oy0 = int(wx0 * r) // 8 * 8, int(wy0 * r) // 8 * 8  # whole d3 pixels
    ow, oh = int(WW * r) + 4, int(WH * r) + 4
    mos = fetch(E['ORTHO'], 'ortho_main', ox0, oy0, ow, oh)
    mos_d3 = fetch(E['ORTHO'], 'ortho_main_d3', ox0, oy0, ow, oh, down=3)
    # the 1.2 m fill mosaic shares the 5 m DTM's grid corner: its px = fill-DTM px * 5/1.2
    rf = FILL_RES / FILL_ORTHO_RES
    k = DTM_RES / FILL_RES
    fx0 = int((cx5 + k * wx0) * rf) - 16
    fy0 = int((cy5 + k * wy0) * rf) - 16
    fw = int(k * WW * rf) + 32
    fh = int(k * WH * rf) + 32
    fo = fetch(E['FILL_ORTHO'], 'ortho_fill', fx0, fy0, fw, fh).astype(np.float32)

    # nodata in the mosaic: zero runs touching the DTM's own gaps (shadows are 0 too)
    g = fetch(E['DTM_GREY'], 'dtm_grey', wx0, wy0, WW, WH)
    gap = ndi.binary_dilation(g == 0, iterations=3)

    n_out_w = int(round(bbox['width_m'] / TEX))
    n_out_h = int(round(bbox['height_m'] / TEX))
    # --- seam levelling on a coarse grid (8 ortho px ~ 4.8 m)
    lo = mos_d3.astype(np.float32)
    gap_d3 = ndi.zoom(gap.astype(np.float32), (lo.shape[0] / gap.shape[0], lo.shape[1] / gap.shape[1]), order=0) > 0.5
    nod = (lo <= 2) & gap_d3
    # fill-ortho on the same coarse grid
    jj, ii = np.mgrid[0:lo.shape[0], 0:lo.shape[1]]
    Xm = (ox0 + (ii + 0.5) * 8) / r  # main-DTM continuous px
    Ym = (oy0 + (jj + 0.5) * 8) / r
    Xf = (cx5 + k * (Xm - 0.5) + 0.5) * rf - fx0 - 0.5
    Yf = (cy5 + k * (Ym - 0.5) + 0.5) * rf - fy0 - 0.5
    fo_s = ndi.uniform_filter(fo, 7)
    flo = ndi.map_coordinates(fo_s, [Yf, Xf], order=1)
    comb = np.where(nod, flo, lo)
    L = np.log(np.maximum(ndi.gaussian_filter(np.maximum(comb, 1), 3), 1))
    gx = np.zeros_like(L)
    gy = np.zeros_like(L)
    gx[:, :-1] = L[:, 1:] - L[:, :-1]
    gy[:-1] = L[1:] - L[:-1]
    # no brightness change may come from a seam: drop gradients across the
    # fill region's edges and across the detected strip-seam columns
    edge = np.zeros(L.shape, bool)
    edge[:, :-1] |= nod[:, 1:] != nod[:, :-1]
    edge[:-1] |= nod[1:] != nod[:-1]
    seams = seam_columns(np.log(np.maximum(ndi.gaussian_filter(np.maximum(lo, 1), 1.5), 1)), nod)
    edge[:, seams] = True
    edge = ndi.binary_dilation(edge, iterations=6)
    # seam / gap positions in play-area metres, for tools/fit_sun.py
    to_m = lambda c: float(((ox0 + (c + 0.5) * 8) / r - ix0 - 0.5) * DTM_RES)  # noqa: E731
    gap_cols = np.where(nod.mean(0) > 0.3)[0]
    json.dump({'seams_x_m': [to_m(c) for c in np.where(seams)[0]],
               'gap_x_m': [to_m(gap_cols.min()), to_m(gap_cols.max())] if gap_cols.size else []},
              open(f'{WORK}/seams.json', 'w'), indent=1)
    gx[edge] = 0
    gy[edge] = 0
    # Poisson: div(grad L') = div(g), Neumann borders, via DCT
    div = gx.copy()
    div[:, 1:] -= gx[:, :-1]
    div += gy
    div[1:] -= gy[:-1]
    M, N = L.shape
    d = sfft.dctn(div, type=2, norm='ortho')
    wy_ = 2 * np.cos(np.pi * np.arange(M) / M) - 2
    wx_ = 2 * np.cos(np.pi * np.arange(N) / N) - 2
    den = wy_[:, None] + wx_[None, :]
    den[0, 0] = 1
    d /= den
    d[0, 0] = 0
    Lp = sfft.idctn(d, type=2, norm='ortho')
    corr = Lp - L
    # inside the zeroed bands Lp is a smooth bridge, so Lp - L there holds the
    # image's own detail negated: take the correction from outside the bands
    keep = (~edge).astype(np.float64)
    for sig in (4, 12):
        num = ndi.gaussian_filter(corr * keep, sig)
        den = ndi.gaussian_filter(keep, sig)
        corr = np.where(keep > 0, corr, num / np.maximum(den, 1e-6))
        keep = np.maximum(keep, (den > 1e-3).astype(np.float64))
    corr -= np.median(corr[~nod])
    corr = ndi.gaussian_filter(corr, 2)
    log(f'  seam levelling: correction range {np.percentile(corr, 1):.2f} .. {np.percentile(corr, 99):.2f} (log)')
    np.save(f'{WORK}/ortho_corr.npy', corr)
    # the 1.2 m fill fades into the main mosaic over FEATHER_M outside the gap,
    # so its softer look does not end on a hard line
    w_main = np.clip(ndi.distance_transform_edt(~nod) * 8 * ORTHO_RES / FEATHER_M, 0, 1)
    # stretch from the levelled image's percentiles
    lev = comb * np.exp(corr)
    p_lo, p_hi = np.percentile(lev[lev > 2], [0.5, 99.7])
    log(f'  levelled brightness p0.5={p_lo:.1f} p99.7={p_hi:.1f}')

    # --- resample to TEX m/px in row bands
    out_img = np.zeros((n_out_h, n_out_w), np.uint8)
    mosf = mos.astype(np.float32)
    nod_full_src = (mos <= 2)
    band = 512
    for r0 in range(0, n_out_h, band):
        rows = np.arange(r0, min(r0 + band, n_out_h))
        RR, CC = np.meshgrid(rows, np.arange(n_out_w), indexing='ij')
        X, Y = ortho_coords(RR, CC)
        # main ortho px index coords
        xo = X * r - ox0 - 0.5
        yo = Y * r - oy0 - 0.5
        v = ndi.map_coordinates(mosf, [yo, xo], order=1)
        bad = ndi.map_coordinates(nod_full_src.astype(np.float32), [yo, xo], order=1) > 0.5
        g_at = ndi.map_coordinates(gap.astype(np.float32), [Y - wy0 - 0.5, X - wx0 - 0.5], order=0) > 0.5
        bad &= g_at
        xf = (cx5 + k * (X - 0.5) + 0.5) * rf - fx0 - 0.5
        yf = (cy5 + k * (Y - 0.5) + 0.5) * rf - fy0 - 0.5
        vf = ndi.map_coordinates(fo, [yf, xf], order=3)
        # coarse grid index coords (correction field, feather weight)
        xc = (X * r - ox0) / 8 - 0.5
        yc = (Y * r - oy0) / 8 - 0.5
        wm = ndi.map_coordinates(w_main, [yc, xc], order=1, mode='nearest')
        wm[bad] = 0
        v = wm * v + (1 - wm) * vf
        c = ndi.map_coordinates(corr, [yc, xc], order=1, mode='nearest')
        v = v * np.exp(c)
        t = np.clip((v - p_lo) / (p_hi - p_lo), 0, 1)
        out_img[rows] = np.round(t * 255).astype(np.uint8)
        log(f'  ortho rows {rows[-1] + 1}/{n_out_h}')
    Image.fromarray(out_img).save(out)
    return out_img


# ------------------------------------------------------------------- write

SHADOW = np.array([float(v) for v in E['TINT_SHADOW'].split()], np.float32)
HIGHLIGHT = np.array([float(v) for v in E['TINT_HIGHLIGHT'].split()], np.float32)


def tint(gray: np.ndarray, rng) -> np.ndarray:
    t = gray.astype(np.float32) / 255
    rgb = SHADOW + t[..., None] * (HIGHLIGHT - SHADOW)
    rgb += rng.normal(0.0, 1.2, size=rgb.shape).astype(np.float32)  # breaks 8-bit banding
    return np.clip(rgb, 0, 255).astype(np.uint8)


def write_tiles(img: np.ndarray):
    px = int(E['TEX_TILE_PX'])
    rng = np.random.default_rng(20261216)
    for f in os.listdir(f'{TERRAIN}/tex'):
        if f.endswith('.webp'):
            os.remove(f'{TERRAIN}/tex/{f}')
    for cy in range(bbox['chunks_y']):
        for cx in range(bbox['chunks_x']):
            tile = img[cy * px:(cy + 1) * px, cx * px:(cx + 1) * px]
            Image.fromarray(tint(tile, rng)).save(f'{TERRAIN}/tex/{cx}_{cy}.webp', quality=82, method=6)
    log(f'  wrote {bbox["chunks_x"] * bbox["chunks_y"]} tiles')


def write_heights(h: np.ndarray):
    zmin, zmax = float(h.min()), float(h.max())
    q = np.round((h - zmin) / (zmax - zmin) * 65535).astype(np.uint16)
    Image.fromarray(q).save(f'{TERRAIN}/height_full.png', optimize=True)
    mini = Image.fromarray(np.round((h - zmin) / (zmax - zmin) * 255).astype(np.uint8))
    mini = mini.resize((bbox['width_m'] // 8, bbox['height_m'] // 8), Image.BOX)
    mini.save(f'{TERRAIN}/height_mini.png', optimize=True)
    return zmin, zmax


def backdrop(cx5, cy5, a5b5):
    """Coarse heightmap + texture of a wider region, for a backdrop mesh of the distant mountains."""
    res = float(E['BACKDROP_RES'])
    tres = float(E['BACKDROP_TEX_RES'])
    pad = float(E['BACKDROP_PAD_M'])
    k = DTM_RES / FILL_RES
    p = Pyramid(E['FILL_GREY'])
    # backdrop corners in CRS, then in fill-DTM px
    bx0 = origin_x - pad
    by0 = origin_y + pad
    bw = bbox['width_m'] + 2 * pad
    bh = bbox['height_m'] + 2 * pad

    def to_fill(xc, yc):
        X = XA + (xc - xA) / DTM_RES  # main continuous
        Y = YA + (yA - yc) / DTM_RES
        return cx5 + k * (X - 0.5) + 0.5, cy5 + k * (Y - 0.5) + 0.5

    fx_a, fy_a = to_fill(bx0, by0)
    fx_b, fy_b = to_fill(bx0 + bw, by0 - bh)
    fx_a, fy_a = max(0.0, fx_a), max(0.0, fy_a)
    fx_b, fy_b = min(float(p.w), fx_b), min(float(p.h), fy_b)
    # clip the backdrop to what the fill DTM covers
    a, b = a5b5
    grey = fetch(E['FILL_GREY'], 'backdrop_grey', 0, 0, p.w, p.h, down=1).astype(np.float64)  # 10 m
    valid = grey > 0
    hgt = a + b * grey
    w = valid.astype(float)
    hz = np.where(valid, hgt, 0)
    for sig in (2, 8, 32):
        num = ndi.gaussian_filter(hz * w, sig)
        den = ndi.gaussian_filter(w, sig)
        hz = np.where(w > 0, hz, num / np.maximum(den, 1e-9))
        w = np.maximum(w, (den > 1e-4).astype(float))
    # whatever the passes did not reach takes the nearest filled value
    idx = ndi.distance_transform_edt(w == 0, return_distances=False, return_indices=True)
    hz = hz[tuple(idx)]
    hz = ndi.gaussian_filter(hz, 1.5)  # the 10 m grey steps
    nx = int((fx_b - fx_a) * FILL_RES // res)
    ny = int((fy_b - fy_a) * FILL_RES // res)
    jj, ii = np.mgrid[0:ny, 0:nx]
    # sample centres in fill px, then in the down-1 grid
    sx = fx_a + (ii + 0.5) * res / FILL_RES
    sy = fy_a + (jj + 0.5) * res / FILL_RES
    bh_ = ndi.map_coordinates(hz, [sy / 2 - 0.5, sx / 2 - 0.5], order=1, mode='nearest')
    bmask = ndi.map_coordinates(valid.astype(float), [sy / 2 - 0.5, sx / 2 - 0.5], order=1) > 0.5
    bzmin, bzmax = float(bh_.min()), float(bh_.max())
    q = np.round((bh_ - bzmin) / (bzmax - bzmin) * 65535).astype(np.uint16)
    Image.fromarray(q).save(f'{TERRAIN}/backdrop_height.png', optimize=True)
    # texture from the 1.2 m fill mosaic, read at ~19 m (4 levels down)
    po = Pyramid(E['FILL_ORTHO'])
    rf = FILL_RES / FILL_ORTHO_RES
    down = max(0, int(math.floor(math.log2(tres / FILL_ORTHO_RES))))
    tex = fetch(E['FILL_ORTHO'], 'backdrop_ortho', 0, 0, po.w, po.h, down=down).astype(np.float32)
    s = 2 ** down
    tnx = int(nx * res / tres)
    tny = int(ny * res / tres)
    jj, ii = np.mgrid[0:tny, 0:tnx]
    ox = (fx_a + (ii + 0.5) * tres / FILL_RES) * rf / s - 0.5
    oy = (fy_a + (jj + 0.5) * tres / FILL_RES) * rf / s - 0.5
    t = ndi.map_coordinates(tex, [oy, ox], order=1)
    lo, hi = np.percentile(t[t > 2], [0.5, 99.7])
    t = np.clip((t - lo) / (hi - lo), 0, 1) * 255
    Image.fromarray(tint(t, np.random.default_rng(7))).save(f'{TERRAIN}/backdrop_tex.webp', quality=80, method=6)
    # georeferencing: CRS of the first sample's centre (fill px -> main px -> CRS)
    X0 = (fx_a - 0.5 - cx5) / k + 0.5
    Y0 = (fy_a - 0.5 - cy5) / k + 0.5
    bxc = xA + (X0 - XA) * DTM_RES
    byc = yA - (Y0 - YA) * DTM_RES
    return {
        'height': 'backdrop_height.png',
        'texture': 'backdrop_tex.webp',
        'note': 'coarse surroundings for a backdrop mesh; heights are a 10 m grey-DTM browse, '
                'so only good for distant views. Sample (i, j) sits at world '
                'x = world_x0 + (i + 0.5) * res_m, z = world_z0 + (j + 0.5) * res_m, '
                'y = z_min + v * (z_max - z_min) - meta.z_min; the texture spans the same rectangle.',
        'world_x0': bxc - origin_x,
        'world_z0': origin_y - byc,
        'width_m': nx * res,
        'height_m': ny * res,
        'res_m': res,
        'samples': [nx, ny],
        'z_min': bzmin,
        'z_max': bzmax,
        'tex_m_per_px': tres,
        'tex_px': [tnx, tny],
        'coverage': float(bmask.mean()),
    }


def main():
    r = DTM_RES / ORTHO_RES
    json.dump({'ix0': ix0, 'iy0': iy0, 'wx0': wx0, 'wy0': wy0, 'W': W, 'H': H, 'dtm_res': DTM_RES,
               'ortho_per_dtm_px': r, 'label_ox0': int(wx0 * r) // 8 * 8, 'label_oy0': int(wy0 * r) // 8 * 8,
               'label_step_ortho_px': 8, 'tex_m_per_px': TEX},
              open(f'{WORK}/geometry.json', 'w'), indent=1)
    cx5, cy5 = register_fill()
    h = heights(cx5, cy5)
    img = ortho(cx5, cy5)
    log('write: heights')
    zmin, zmax = write_heights(h)
    log('write: tiles')
    write_tiles(img)
    cal = json.load(open(f'{WORK}/calibration.json'))
    log('write: backdrop')
    bd = backdrop(cx5, cy5, cal['fill'])
    meta = {
        'crs': E['CRS_LABEL'],
        'origin_x': origin_x,
        'origin_y': origin_y,
        'width_m': bbox['width_m'],
        'height_m': bbox['height_m'],
        'chunk_m': bbox['chunk_m'],
        'chunks_x': bbox['chunks_x'],
        'chunks_y': bbox['chunks_y'],
        'z_min': zmin,
        'z_max': zmax,
        'height_res_m': DTM_RES,
        'tex_tile_px': int(E['TEX_TILE_PX']),
        'tex_m_per_px': TEX,
        'source': E['SOURCE_LABEL'],
        'sol_range': [int(v) for v in E['TIME_RANGE'].split()],
        'radius_m': R,
        'lat_ts_deg': LAT_TS,
        'anchor': {'lon': float(E['ANCHOR_LON']), 'lat': float(E['ANCHOR_LAT']), 'note': E['ANCHOR_NOTE']},
        'elevation_calibration': cal,
        'backdrop': bd,
    }
    with open(f'{TERRAIN}/meta.json', 'w') as f:
        json.dump(meta, f, indent=2)
    log(json.dumps({k: v for k, v in meta.items() if k != 'backdrop'}, indent=1))


if __name__ == '__main__':
    main()
