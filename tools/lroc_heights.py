#!/usr/bin/env python3
"""Rebuild metric elevation from LROC NAC DTM browse products (8-bit tiles).

The LROC data site serves each DTM's browse pyramids as JPEG tiles only (the
32-bit GeoTIFFs sit behind a PDS host this pipeline cannot reach). Three browse
products together carry enough to rebuild the terrain:

  * the grey DTM browse: elevation stretched linearly to 8 bits (~10 m steps);
  * CLRDISC: the same DTM in discrete colour classes whose boundaries are
    labelled contours (100 m apart in the valley) - calibrates grey -> metres;
  * SHADE: a GDAL-style hillshade of the DTM at full resolution, verified to be
    255 * max(0, n.L) with the light at azimuth 315, elevation 45 and z-factor 1.

Heights are rebuilt by shape-from-shading on the known hillshade: per pixel the
slope toward the light is solved from the hillshade equation, then integrated in
the Fourier domain, with the quantised grey DTM as the prior for wavelengths
longer than LAMBDA_C (the prior's ~10 m steps are smoothed away there) and for
the slope across the light direction, which a single hillshade cannot see.

    lroc_heights.py calibrate <grey.png> <disc.png> <legend.png> <top_m> <bottom_m>
        -> prints {"a": .., "b": ..} with elevation = a + b * grey
    lroc_heights.py rebuild <grey.png> <shade.png> <a> <b> <res_m> <out.npy> [--fill fill.npy]
        -> float32 elevation (m), NaN where the DTM has no data and no fill was given
"""
import argparse
import json
import sys

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

Image.MAX_IMAGE_PIXELS = None

LIGHT_AZ_DEG = 315.0  # SHADE products: fitted 315.4 / 44.7 / z 0.96 on the A17 2 m mosaic
LIGHT_EL_DEG = 45.0
LAMBDA_C = 200.0  # m: longer wavelengths follow the grey DTM, shorter the hillshade
PRIOR_SIGMA_M = 32.0  # smoothing of the quantised grey DTM before it is used as the prior
ALPHA = 1.0  # weight of the prior's slope across the light direction
EPS = 1e-2  # k^4 damping of the Horn operator's null space at Nyquist
TILE = 1024
OVERLAP = 192
ITERS = 5


def load(path: str) -> np.ndarray:
    return np.asarray(Image.open(path))


# ---------------------------------------------------------------- calibration

def parse_legend(legend: np.ndarray, top_m: float, bottom_m: float) -> list[tuple[tuple, float, float]]:
    """Colour classes of a CLRDISC legend bar: [(rgb, lo_m, hi_m)], top (highest) first."""
    col = legend[:, legend.shape[1] * 3 // 10].astype(int)  # a column through the bar
    runs = []
    start = 0
    for y in range(1, len(col) + 1):
        if y == len(col) or np.abs(col[y] - col[start]).max() > 12:
            if y - start >= 10 and col[start].max() - col[start].min() > 25:  # coloured, not grey/black/white
                runs.append((start, y, tuple(int(v) for v in col[(start + y) // 2])))
            start = y
    if len(runs) < 3:
        raise SystemExit('could not find the legend bar')
    ytop, ybot = runs[0][0], runs[-1][1]
    elev = lambda y: top_m + (y - ytop) / (ybot - ytop) * (bottom_m - top_m)  # noqa: E731
    classes = []
    for i, (y0, y1, rgb) in enumerate(runs):
        hi = top_m if i == 0 else round(elev(y0) / 100) * 100
        lo = bottom_m if i == len(runs) - 1 else round(elev(y1) / 100) * 100
        classes.append((rgb, lo, hi))
    return classes


def calibrate(grey: np.ndarray, disc: np.ndarray, classes) -> tuple[float, float]:
    """Fit elevation = a + b * grey from the grey levels found along CLRDISC class boundaries."""
    g = grey.astype(np.float32)
    d = disc.astype(np.float32)
    ds = np.stack([ndi.uniform_filter(d[..., i], 5) for i in range(3)], -1)  # beat JPEG chroma noise
    n = np.linalg.norm(ds, axis=2) + 1e-6
    dn = ds / n[..., None]
    c = np.array([k[0] for k in classes], np.float32)
    cn = c / np.linalg.norm(c, axis=1, keepdims=True)
    dist = np.stack([((dn - cn[i]) ** 2).sum(-1) for i in range(len(classes))], -1)
    order = np.sort(dist, -1)
    cls = dist.argmin(-1)
    conf = (order[..., 0] < 0.0008) & (order[..., 1] > 3 * order[..., 0]) & (n > 80) & (g > 0) & (g < 255)
    lab = np.where(conf, cls, -1)
    xs, ys = [], []
    for i in range(len(classes) - 1):
        a = ndi.binary_erosion(lab == i, iterations=2)
        b = ndi.binary_erosion(lab == i + 1, iterations=2)
        if a.sum() < 1000 or b.sum() < 1000:
            continue
        da = ndi.distance_transform_edt(~a)
        db = ndi.distance_transform_edt(~b)
        band = (da < 5) & (db < 5) & (np.abs(da - db) < 1.5)
        if band.sum() < 200:
            continue
        xs.append(float(np.median(g[band])))
        ys.append(classes[i][1])  # the boundary is the upper class's lower edge
        print(f'  contour {classes[i][1]:7.0f} m -> grey {xs[-1]:5.1f} ({band.sum()} px)', file=sys.stderr)
    if len(xs) < 3:
        raise SystemExit('too few contours to calibrate')
    # Theil-Sen: robust to the odd boundary between two similar blues being misread
    x, y = np.array(xs), np.array(ys, float)
    slopes = [(y[j] - y[i]) / (x[j] - x[i]) for i in range(len(x)) for j in range(i + 1, len(x)) if x[j] != x[i]]
    b = float(np.median(slopes))
    a = float(np.median(y - b * x))
    resid = y - (a + b * x)
    print(f'  elevation = {a:.2f} + {b:.4f} * grey  (contour residuals median |r| {np.median(np.abs(resid)):.1f} m, '
          f'max {np.abs(resid).max():.1f} m)', file=sys.stderr)
    return float(a), float(b)


# ---------------------------------------------------------- shape from shading

def horn(h: np.ndarray, dx: float):
    """Horn's 3x3 gradient (what GDAL's hillshade uses): p = dh/d(east), q = dh/d(north)."""
    hp = np.pad(h, 1, mode='edge')
    A, B, C = hp[:-2, :-2], hp[:-2, 1:-1], hp[:-2, 2:]
    D, F = hp[1:-1, :-2], hp[1:-1, 2:]
    G, H, I = hp[2:, :-2], hp[2:, 1:-1], hp[2:, 2:]
    p = ((C + 2 * F + I) - (A + 2 * D + G)) / (8 * dx)
    q = ((A + 2 * B + C) - (G + 2 * H + I)) / (8 * dx)  # rows run south
    return p, q


def hillshade(h: np.ndarray, dx: float, az_deg=LIGHT_AZ_DEG, el_deg=LIGHT_EL_DEG) -> np.ndarray:
    az, el = np.radians(az_deg), np.radians(el_deg)
    p, q = horn(h, dx)
    lx, ly, lz = np.sin(az) * np.cos(el), np.cos(az) * np.cos(el), np.sin(el)
    return 255 * np.maximum(0, (-p * lx - q * ly + lz) / np.sqrt(1 + p * p + q * q))


class Solver:
    """Fourier solve on a mirrored tile: data on the slope toward the light, prior elsewhere."""

    def __init__(self, n: int, dx: float):
        m = 2 * n
        k = np.fft.fftfreq(m) * 2 * np.pi
        kx, ky = np.meshgrid(k, k)
        sp = 1j * np.sin(kx) * (1 + np.cos(ky)) / 2 / dx  # Horn p symbol
        sq = -1j * np.sin(ky) * (1 + np.cos(kx)) / 2 / dx  # Horn q symbol (north = -rows)
        az = np.radians(LIGHT_AZ_DEG)
        self.su, self.cu = np.sin(az), np.cos(az)
        self.SU = sp * self.su + sq * self.cu  # slope toward the light's azimuth
        self.SV = sp * self.cu - sq * self.su  # slope across it
        kk = np.hypot(kx, ky) / dx
        kc = 2 * np.pi / LAMBDA_C
        self.MU = 1e2 / LAMBDA_C ** 2 / (1 + (kk / kc) ** 4)
        self.den = np.abs(self.SU) ** 2 + ALPHA * np.abs(self.SV) ** 2 + self.MU + EPS * kk ** 4
        self.den[0, 0] = self.MU[0, 0]
        self.n = n

    @staticmethod
    def mirror(a):
        return np.block([[a, a[:, ::-1]], [a[::-1], a[::-1, ::-1]]])

    def solve(self, prior: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
        p = u * self.su + v * self.cu
        q = u * self.cu - v * self.su
        P = np.block([[p, -p[:, ::-1]], [p[::-1], -p[::-1, ::-1]]])  # mirrored slopes change sign
        Q = np.block([[q, q[:, ::-1]], [-q[::-1], -q[::-1, ::-1]]])
        Um = P * self.su + Q * self.cu
        Vm = P * self.cu - Q * self.su
        num = (np.conj(self.SU) * np.fft.fft2(Um) + ALPHA * np.conj(self.SV) * np.fft.fft2(Vm)
               + self.MU * np.fft.fft2(self.mirror(prior)))
        return np.real(np.fft.ifft2(num / self.den))[: self.n, : self.n]


def sfs_tile(prior: np.ndarray, shade: np.ndarray, ok: np.ndarray, solver: Solver, dx: float) -> np.ndarray:
    az, el = np.radians(LIGHT_AZ_DEG), np.radians(LIGHT_EL_DEG)
    c, lz = np.cos(el), np.sin(el)
    su, cu = np.sin(az), np.cos(az)
    pp, qp = horn(prior, dx)
    vprior = pp * cu - qp * su
    s = shade / 255.0
    h = prior.copy()
    for _ in range(ITERS):
        p, q = horn(h, dx)
        u = p * su + q * cu
        v = p * cu - q * su
        # hillshade = (lz - c*u) / sqrt(1 + u^2 + v^2): a quadratic in u given v
        A = c * c - s * s
        B = -2 * lz * c
        C = lz * lz - s * s * (1 + v * v)
        disc = np.sqrt(np.maximum(B * B - 4 * A * C, 0))
        with np.errstate(divide='ignore', invalid='ignore'):
            r1 = (-B - disc) / (2 * A)
            r2 = (-B + disc) / (2 * A)
        # F(u) rises up to u* = -(1 + v^2) (the face turned straight at the light) and
        # falls after it; real slopes are on the falling branch, so take that root
        ustar = -(1 + v * v)
        cand = np.where(np.isfinite(r2) & (r2 >= ustar), r2, r1)
        ut = np.where(np.isfinite(cand) & (cand >= ustar) & (lz - c * cand >= 0), cand, u)
        ut = np.clip(np.clip(ut, u - 0.25, u + 0.25), -1.2, 1.2)
        ut = np.where(ok, ut, u)
        h = solver.solve(prior, ut, vprior)
    return h


def rebuild(grey: np.ndarray, shade: np.ndarray, a: float, b: float, dx: float,
            fill: np.ndarray | None) -> np.ndarray:
    nodata = grey == 0  # also where the DTM dipped below the stretch, but there SHADE is 0 too
    valid = ndi.binary_erosion(~nodata, iterations=3)
    h0 = (a + b * grey.astype(np.float64))
    if fill is not None:
        # move the fill onto the grey DTM's datum around each hole, then use it inside
        known = valid & np.isfinite(fill)
        diff = np.where(known, h0 - fill, 0.0)
        w = known.astype(float)
        off = ndi.gaussian_filter(diff, 64) / np.maximum(ndi.gaussian_filter(w, 64), 1e-6)
        h0 = np.where(valid, h0, np.where(np.isfinite(fill), fill + off, np.nan))
    else:
        h0 = np.where(valid, h0, np.nan)
    # remaining holes: normalised-convolution fill (only used as a prior; they stay NaN on output)
    have = np.isfinite(h0)
    hf = np.where(have, h0, 0.0)
    w = have.astype(float)
    for sig in (4, 16, 64, 256):
        num = ndi.gaussian_filter(hf * w, sig)
        den = ndi.gaussian_filter(w, sig)
        hf = np.where(w > 0, hf, num / np.maximum(den, 1e-9))
        w = np.maximum(w, (den > 1e-4).astype(float))
    prior = ndi.gaussian_filter(hf, PRIOR_SIGMA_M / dx)
    # the shading is trusted only away from holes and the image edge, and not where clipped
    ok = ndi.binary_erosion(valid, iterations=10) & (shade > 2) & (shade < 253)

    H, W = grey.shape
    out = np.zeros((H, W))
    wsum = np.zeros((H, W))
    step = TILE - OVERLAP
    solver = Solver(TILE, dx)
    ramp = np.minimum(np.arange(TILE) + 1, np.arange(TILE)[::-1] + 1).astype(float)
    ramp = np.minimum(ramp / (OVERLAP / 2), 1.0)
    wt = np.outer(ramp, ramp)
    ys = list(range(0, max(H - TILE, 0) + 1, step))
    xs = list(range(0, max(W - TILE, 0) + 1, step))
    if ys[-1] + TILE < H:
        ys.append(H - TILE)
    if xs[-1] + TILE < W:
        xs.append(W - TILE)
    for i, y in enumerate(ys):
        for x in xs:
            sl = (slice(y, y + TILE), slice(x, x + TILE))
            pr = prior[sl]
            if pr.shape != (TILE, TILE):
                raise SystemExit(f'window must be at least {TILE} px on each side')
            h = sfs_tile(pr, shade[sl].astype(np.float64), ok[sl], solver, dx)
            out[sl] += h * wt
            wsum[sl] += wt
        print(f'  rows {i + 1}/{len(ys)}', file=sys.stderr)
    h = out / wsum
    # inside holes: the fill's own detail, offset to meet the rebuilt heights at the rim
    hole = ~valid
    if fill is not None and hole.any():
        ring = valid & (ndi.distance_transform_edt(valid) < 12) & np.isfinite(fill)
        diff = np.where(ring, h - fill, 0.0)
        w = ring.astype(float)
        # one smooth offset field: a 32 px normalised convolution, with a weak 128 px
        # one mixed in so pixels far from any rim still get a value (no coverage steps)
        num = ndi.gaussian_filter(diff, 32) + 0.05 * ndi.gaussian_filter(diff, 128)
        den = ndi.gaussian_filter(w, 32) + 0.05 * ndi.gaussian_filter(w, 128)
        off = num / np.maximum(den, 1e-12)
        # the 5 m fill is lightly smoothed: its own mosaic seams show as 1 px steps
        fs = ndi.gaussian_filter(np.where(np.isfinite(fill), fill, h), 3)
        fh = np.where(np.isfinite(fill), fs + off, h)
        t = np.clip(ndi.distance_transform_edt(valid) / 24, 0, 1)  # 0 in holes, 1 from 24 px in
        h = t * h + (1 - t) * fh
    elif fill is None:
        h = np.where(valid, h, np.nan)
    rms = np.sqrt(np.mean((hillshade(np.nan_to_num(h, nan=0), dx) - shade)[ok] ** 2))
    print(f'  hillshade rms of the rebuilt heights: {rms:.1f} grey levels '
          f'(the grey DTM alone: {np.sqrt(np.mean((hillshade(prior, dx) - shade)[ok] ** 2)):.1f})',
          file=sys.stderr)
    return h.astype(np.float32)


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('calibrate')
    c.add_argument('grey')
    c.add_argument('disc')
    c.add_argument('legend')
    c.add_argument('top_m', type=float)
    c.add_argument('bottom_m', type=float)
    r = sub.add_parser('rebuild')
    r.add_argument('grey')
    r.add_argument('shade')
    r.add_argument('a', type=float)
    r.add_argument('b', type=float)
    r.add_argument('res_m', type=float)
    r.add_argument('out')
    r.add_argument('--fill')
    args = ap.parse_args()
    if args.cmd == 'calibrate':
        classes = parse_legend(load(args.legend), args.top_m, args.bottom_m)
        a, b = calibrate(load(args.grey), load(args.disc), classes)
        print(json.dumps({'a': a, 'b': b}))
    else:
        fill = np.load(args.fill) if args.fill else None
        h = rebuild(load(args.grey), load(args.shade).astype(np.float64), args.a, args.b, args.res_m, fill)
        np.save(args.out, h)


if __name__ == '__main__':
    main()
