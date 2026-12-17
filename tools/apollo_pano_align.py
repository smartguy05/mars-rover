#!/usr/bin/env python3
"""Apollo station panoramas, stage 1: frame intrinsics and relative rotations.

For every panorama chosen in the mission's tools/missions/<mission>_pano.json
(one per stop), read its frames from the pan manifest
(work/<mission>/pano_frames.json, written by tools/apollo_photos.py; the HR
scans are in work/alsj/hr/) and:

  1. Intrinsics from the réseau. The Hasselblad EL Data Camera has a glass
     réseau plate on the film plane: a 5 x 5 grid of crosses 10 mm apart, the
     central one larger. Each cross is found by a matched line filter and the
     grid fitted as a similarity transform; that gives pixels per millimetre
     (so the focal length in pixels: 60 mm lens) and the principal point (the
     central cross). Where too few crosses show (dark sky, glare), the pan's
     median from the frames that do show them is used, then the nominal 60 mm
     with the image centre.
  2. SIFT features on every frame (réseau crosses, the scan border and the
     sky masked out), matched between every pair of frames; each pair is
     fitted with a rotation-only model (2-point Kabsch inside RANSAC on the
     bearing vectors), so the second rows and the closing of the circle are
     found the same way as neighbours.
  3. A rotation-only bundle adjustment over all accepted pairs (scipy
     least_squares on the angular residuals, soft-L1), with one shared focal
     scale. A frame with no accepted pair is tied to its sequence neighbours
     by the pan's median step (flagged as a fallback).
  4. The pan axis (the normal of the plane the optical axes sweep) gives the
     local vertical; image-up decides its sign. Heading is left to stage 2.

Writes work/<mission>/pano/<stop>/align.json. Matches are cached per pan.

Usage: python3 -I tools/apollo_pano_align.py [<mission>] [--only stop,stop] [--force] [--rematch]
  <mission> defaults to apollo17. --force redoes the solve (matches stay cached),
  --rematch also redoes the feature matching.
"""
import json
import math
import os
import sys
import time

import cv2
import numpy as np
from PIL import Image
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HR = os.path.join(ROOT, 'work', 'alsj', 'hr')
DEFAULT_MISSION = 'apollo17'


def set_mission(mission):
    """Point the module at a mission: its scratch folder and its panorama config."""
    global MISSION_ID, WORK, CONFIG
    MISSION_ID = mission
    WORK = os.path.join(ROOT, 'work', mission)
    CONFIG = os.path.join(ROOT, 'tools', 'missions', f'{mission}_pano.json')
    if not os.path.exists(CONFIG):
        raise SystemExit(f'no panorama config for {mission}: {CONFIG}')


def mission_from_argv(argv, commands=()):
    """The optional leading <mission> argument (anything before the options that is not a command)."""
    if len(argv) > 1 and not argv[1].startswith('-') and argv[1] not in commands:
        return argv[1], argv[:1] + argv[2:]
    return DEFAULT_MISSION, list(argv)


set_mission(DEFAULT_MISSION)

FOCAL_MM = 60.0
RESEAU_MM = 10.0
WORK_SCALE = 0.5  # features at half the HR scan size (~1170 px)
MIN_INLIERS = 30
RANSAC_PX = 3.0  # inlier threshold at work scale (~0.13 deg)
MAX_PTS_PER_LINK = 80
DEFAULT_FOCAL_SCALE = 1.0  # set from the closed pans (see align.json focal_scale)
LINK_MAX_ERR_DEG = 1.0  # rotation-only pruning: gross errors only (parallax can reach ~1 deg)
LINK_MAX_RES_DEG = 0.25  # median point residual of a link under the parallax model
EYE_M = 1.45  # chest camera height above the ground (src/rover/vehicles.ts bakeEye)
FAR_PX = 250.0  # far-field weight falls off this far (HR px, ~5 deg) below the skyline


def load_config():
    with open(CONFIG) as f:
        return json.load(f)


def manifest():
    with open(os.path.join(WORK, 'pano_frames.json')) as f:
        return json.load(f)['pans']


def pan_frames(cfg_pan, pans):
    """Frame ids of the configured pan, in shooting order, minus rejects and exclusions."""
    want = [p for p in pans if p['title'] == cfg_pan['title'] and p['magazine'] == cfg_pan['magazine']]
    if not want:
        raise SystemExit(f"pan not in the manifest: {cfg_pan['title']}")
    p = want[0]
    skip = set(cfg_pan.get('exclude', []))
    out = []
    for fd in p['frame_detail']:
        if fd.get('reject') or fd['id'] in skip:
            continue
        if not os.path.exists(os.path.join(HR, fd['id'] + 'HR.jpg')):
            continue
        out.append(fd['id'])
    return p, out


def load_gray(fid, scale=1.0):
    im = Image.open(os.path.join(HR, fid + 'HR.jpg')).convert('L')
    if scale != 1.0:
        im = im.resize((round(im.width * scale), round(im.height * scale)), Image.BOX)
    return np.asarray(im, np.float32) / 255.0


# ---------------------------------------------------------------- réseau

def cross_score(g, arm):
    """Matched filter for thin dark crosses: min of a horizontal and a vertical line response."""
    def line(axis):
        # darkness of a 1-3 px line against the band either side of it
        k = np.ones(2 * arm + 1, np.float32) / (2 * arm + 1)
        if axis == 0:  # horizontal line: average along x
            along = cv2.filter2D(g, -1, k[None, :], borderType=cv2.BORDER_REFLECT)
            side = (np.roll(along, 4, 0) + np.roll(along, -4, 0)) * 0.5
            core = (np.roll(along, 1, 0) + along + np.roll(along, -1, 0)) / 3
        else:
            along = cv2.filter2D(g, -1, k[:, None], borderType=cv2.BORDER_REFLECT)
            side = (np.roll(along, 4, 1) + np.roll(along, -4, 1)) * 0.5
            core = (np.roll(along, 1, 1) + along + np.roll(along, -1, 1)) / 3
        return side - core
    # arms are offset from the centre: sample the line response on both sides of the centre
    h = line(0)
    v = line(1)
    hl = np.roll(h, arm, 1)
    hr = np.roll(h, -arm, 1)
    vu = np.roll(v, arm, 0)
    vd = np.roll(v, -arm, 0)
    return np.minimum(np.minimum(hl, hr), np.minimum(vu, vd))


def find_reseau(fid):
    """Returns dict(ok, ppmm, cx, cy, rot, n) in HR pixels, or ok=False."""
    g = load_gray(fid)
    H, W = g.shape
    s = cross_score(g, 18)
    # contrast of a cross is weak in bright regolith, strong on dark sky: normalise by local level
    lvl = cv2.blur(g, (61, 61)) + 0.05
    s = s / lvl
    # central cross near the scan centre
    c0 = s[H // 2 - 220:H // 2 + 220, W // 2 - 220:W // 2 + 220]
    iy, ix = np.unravel_index(np.argmax(c0), c0.shape)
    cy, cx = iy + H // 2 - 220, ix + W // 2 - 220
    noise = np.median(np.abs(s)) + 1e-6
    if c0[iy, ix] < 6 * noise:
        return {'ok': False, 'n': 0}
    best = None
    for sp in np.arange(400, 500, 1.0):
        for rot in (-0.01, -0.005, 0, 0.005, 0.01):
            c, sn = math.cos(rot), math.sin(rot)
            tot = 0.0
            for i in (-2, -1, 1, 2):
                for j in (-2, -1, 0, 1, 2):
                    for a, b in ((i, j), (j, i)):
                        if a == 0 and b == 0:
                            continue
                        x = cx + sp * (a * c - b * sn)
                        y = cy + sp * (a * sn + b * c)
                        xi, yi = int(round(x)), int(round(y))
                        if 4 <= xi < W - 4 and 4 <= yi < H - 4:
                            tot += s[yi - 3:yi + 4, xi - 3:xi + 4].max()
            if best is None or tot > best[0]:
                best = (tot, sp, rot)
    _, sp, rot = best
    # refine: local maxima at the predicted points, keep the strong ones, fit a similarity
    src, dst = [], []
    c, sn = math.cos(rot), math.sin(rot)
    for a in range(-2, 3):
        for b in range(-2, 3):
            x = cx + sp * (a * c - b * sn)
            y = cy + sp * (a * sn + b * c)
            xi, yi = int(round(x)), int(round(y))
            r = 6
            if not (r <= xi < W - r and r <= yi < H - r):
                continue
            win = s[yi - r:yi + r + 1, xi - r:xi + r + 1]
            if win.max() < 4.5 * noise:
                continue
            dy, dx = np.unravel_index(np.argmax(win), win.shape)
            src.append((a * RESEAU_MM, b * RESEAU_MM))
            dst.append((xi - r + dx, yi - r + dy))
    if len(src) < 6:
        return {'ok': False, 'n': len(src)}
    src = np.array(src, np.float64)
    dst = np.array(dst, np.float64)
    # similarity: dst = s R src + t, linear in (p, q, tx, ty) with p = s cos, q = s sin
    A = np.zeros((2 * len(src), 4))
    A[0::2] = np.c_[src[:, 0], -src[:, 1], np.ones(len(src)), np.zeros(len(src))]
    A[1::2] = np.c_[src[:, 1], src[:, 0], np.zeros(len(src)), np.ones(len(src))]
    keep = np.ones(len(src), bool)
    for _ in range(3):
        k2 = np.repeat(keep, 2)
        sol, *_ = np.linalg.lstsq(A[k2], dst.reshape(-1)[k2], rcond=None)
        res = np.hypot(*(A @ sol - dst.reshape(-1)).reshape(-1, 2).T)
        keep = res < max(3.0, 3 * np.median(res))
    p, q, tx, ty = sol
    return {'ok': True, 'ppmm': float(math.hypot(p, q)), 'rot': float(math.atan2(q, p)),
            'cx': float(tx), 'cy': float(ty), 'n': int(keep.sum()), 'rms_px': float(np.sqrt((res[keep] ** 2).mean())),
            'W': W, 'H': H}


# ---------------------------------------------------------------- skyline

def skyline(g, step=4):
    """Row of the sky/ground boundary for every `step`-th column (NaN where the column shows no sky).

    The lunar sky is black; the boundary is the strongest dark-to-bright step
    down a column, accepted only if it is dark above and clearly brighter below.
    """
    H, W = g.shape
    b = cv2.GaussianBlur(g, (0, 0), 1.5)
    d = np.zeros_like(b)
    d[3:-3] = b[6:] - b[:-6]
    cols = np.arange(step // 2, W, step)
    top = int(0.04 * H)
    out = np.full(len(cols), np.nan, np.float32)
    for k, x in enumerate(cols):
        if x < 0.035 * W or x > 0.965 * W:
            continue
        c = d[top:H - top, x]
        y = int(np.argmax(c)) + top
        if c[y - top] < 0.08 or y < top + 14 or y > H - top - 14:
            continue
        above = b[max(top, y - 40):y - 4, x]
        below = b[y + 4:y + 24, x]
        if above.size < 6:
            continue
        if above.mean() < 0.22 and above.max() < 0.35 and below.mean() > 1.8 * above.mean() + 0.06:
            out[k] = y
    return cols, out


# ---------------------------------------------------------------- features

def feature_mask(g, intr):
    """Where features may be taken: not the scan border, not near réseau crosses, not dark sky."""
    H, W = g.shape
    m = np.zeros((H, W), np.uint8)
    b = int(0.035 * W)
    m[b:H - b, b:W - b] = 255
    # réseau crosses: the nominal grid from the frame's intrinsics (at work scale)
    sp = intr['ppmm'] * RESEAU_MM * WORK_SCALE
    cx, cy = intr['cx'] * WORK_SCALE, intr['cy'] * WORK_SCALE
    c, sn = math.cos(intr.get('rot', 0.0)), math.sin(intr.get('rot', 0.0))
    for a in range(-3, 4):
        for bb in range(-3, 4):
            x = cx + sp * (a * c - bb * sn)
            y = cy + sp * (a * sn + bb * c)
            arm = 52 if a == 0 and bb == 0 else 30
            cv2.line(m, (int(x - arm), int(y)), (int(x + arm), int(y)), 0, 9)
            cv2.line(m, (int(x), int(y - arm)), (int(x), int(y + arm)), 0, 9)
    # dark sky and black film edges carry nothing but noise
    m[cv2.blur(g, (15, 15)) < 0.06] = 0
    return m


def features(fid, intr, sift):
    g = load_gray(fid, WORK_SCALE)
    g8 = (np.clip(g, 0, 1) * 255).astype(np.uint8)
    g8 = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(g8)
    kp, des = sift.detectAndCompute(g8, feature_mask(g, intr))
    pts = np.array([k.pt for k in kp], np.float32).reshape(-1, 2)
    # far-field weight: near the horizon parallax is small (the chest camera moves ~0.1 m
    # between frames as the astronaut turns), on the near ground it is not
    cols, sky = skyline(g)
    ok = np.isfinite(sky)
    if ok.sum() > 0.2 * len(cols):
        sy = np.interp(pts[:, 0], cols[ok], sky[ok]) if len(pts) else np.zeros(0)
        below = (pts[:, 1] - sy) / WORK_SCALE  # HR px below the skyline
        wt = np.clip(np.exp(-np.maximum(below, 0) / FAR_PX), 0.002, 1.0)
    else:
        # no sky in the frame (aimed at the ground): the upper rows are the farthest
        wt = (0.3 * np.exp(-4.0 * pts[:, 1] / g.shape[0])).astype(np.float32)
    return pts / WORK_SCALE, des, wt.astype(np.float32)  # HR pixel coordinates


def bearings(pts, intr, fscale=1.0):
    f = intr['ppmm'] * FOCAL_MM * fscale
    x = (pts[:, 0] - intr['cx']) / f
    y = (pts[:, 1] - intr['cy']) / f
    v = np.stack([x, y, np.ones_like(x)], 1)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def kabsch(a, b):
    """R minimising |b - R a| for rows of unit vectors."""
    Hm = a.T @ b
    U, _, Vt = np.linalg.svd(Hm)
    d = np.sign(np.linalg.det(Vt.T @ U.T))
    D = np.diag([1, 1, d])
    return Vt.T @ D @ U.T


def kabsch_w(a, b, w):
    Hm = (a * w[:, None]).T @ b
    U, _, Vt = np.linalg.svd(Hm)
    d = np.sign(np.linalg.det(Vt.T @ U.T))
    return Vt.T @ np.diag([1, 1, d]) @ U.T


def ransac_rotation(b1, b2, thr, rng, w, iters=1500):
    """Rotation-only RANSAC; the consensus is scored by far-field weight, not count."""
    n = len(b1)
    if n < 8:
        return None, np.zeros(n, bool)
    best_in = None
    best_cnt = 0
    for _ in range(iters):
        i, j = rng.choice(n, 2, replace=False)
        if abs(float(b1[i] @ b1[j])) > 0.99995:
            continue
        R = kabsch(b1[[i, j]], b2[[i, j]])
        err = np.arccos(np.clip(np.sum((b1 @ R.T) * b2, 1), -1, 1))
        inl = err < thr
        c = float(w[inl].sum())
        if c > best_cnt and inl.sum() >= 8:
            best_cnt, best_in = c, inl
    if best_in is None:
        return None, np.zeros(n, bool)
    R = kabsch_w(b1[best_in], b2[best_in], w[best_in])
    for _ in range(2):
        err = np.arccos(np.clip(np.sum((b1 @ R.T) * b2, 1), -1, 1))
        inl = err < thr
        R = kabsch_w(b1[inl], b2[inl], w[inl])
    return R, inl


def match_pair(fa, fb, intr_a, intr_b, rng, min_inliers=MIN_INLIERS):
    pa, da, wa = fa
    pb, db, wb = fb
    if da is None or db is None or len(da) < 10 or len(db) < 10:
        return None
    bf = cv2.BFMatcher(cv2.NORM_L2)
    m = bf.knnMatch(da, db, k=2)
    good = [x[0] for x in m if len(x) == 2 and x[0].distance < 0.75 * x[1].distance]
    if len(good) < 12:
        return None
    ia = np.array([g.queryIdx for g in good])
    ib = np.array([g.trainIdx for g in good])
    b1 = bearings(pa[ia], intr_a)
    b2 = bearings(pb[ib], intr_b)
    f = intr_a['ppmm'] * FOCAL_MM
    w = np.minimum(wa[ia], wb[ib])
    R, inl = ransac_rotation(b1, b2, RANSAC_PX / (f * WORK_SCALE), rng, w)
    if R is None or inl.sum() < min_inliers:
        return None
    # one copy of the same feature matched twice, or a few clustered points: insist on spread
    q = pa[ia[inl]]
    if np.ptp(q[:, 0]) < 150 and np.ptp(q[:, 1]) < 150:
        return None
    return {'R': R.tolist(), 'n': int(inl.sum()), 'ratio': float(inl.mean()),
            'pa': pa[ia[inl]].tolist(), 'pb': pb[ib[inl]].tolist(), 'w': w[inl].tolist(),
            'far': float(w[inl].sum())}


# ---------------------------------------------------------------- bundle adjustment

def bundle(n, links, intr, priors, focal=None):
    """Camera-to-world rotations (frame 0 fixed) from pairwise matched points.

    links: list of (i, j, pa, pb); priors: list of (i, j, R_ij, weight) soft relative rotations.
    Each matched point gives the residual between the world directions of its
    two observations. Parameters: rotation vectors of frames 1..n-1 and, when
    `focal` is None, one focal scale (else the scale is fixed at `focal`).
    """
    # initial guess: spanning tree over the strongest links
    init = [None] * n
    init[0] = np.eye(3)
    rel = {}
    for i, j, pa, pb, R, w in links:
        rel[(i, j)] = (sum(w), np.array(R))
    for i, j, R, w in priors:
        rel.setdefault((i, j), (0, np.array(R)))
    changed = True
    while changed:
        changed = False
        best = None
        for (i, j), (cnt, R) in rel.items():
            # R maps bearings of i to bearings of j: b_j = R b_i, so C_j = C_i R^T
            if init[i] is not None and init[j] is None:
                cand = (cnt, j, init[i] @ R.T)
            elif init[j] is not None and init[i] is None:
                cand = (cnt, i, init[j] @ R)
            else:
                continue
            if best is None or cand[0] > best[0]:
                best = cand
        if best is not None:
            init[best[1]] = best[2]
            changed = True
    lost = [k for k in range(n) if init[k] is None]
    for k in lost:
        init[k] = np.eye(3)

    obs = []
    rng = np.random.default_rng(3)
    for i, j, pa, pb, _, w in links:
        pa, pb, w = np.array(pa), np.array(pb), np.array(w)
        if len(pa) > MAX_PTS_PER_LINK:  # plenty to pin a rotation; keeps the solve fast
            # keep the far-field points first
            pick = np.argsort(-w + rng.random(len(w)) * 0.01)[:MAX_PTS_PER_LINK]
            pa, pb, w = pa[pick], pb[pick], w[pick]
        obs.append((i, j, pa, pb, np.sqrt(w)))

    fix_focal = focal is not None

    def unpack(x):
        Rs = [np.eye(3)] + [Rotation.from_rotvec(x[3 * k:3 * k + 3]).as_matrix() for k in range(n - 1)]
        fs = focal if fix_focal else math.exp(x[-1])
        return Rs, fs

    def resid(x):
        Rs, fs = unpack(x)
        out = []
        for i, j, pa, pb, sw in obs:
            da = bearings(pa, intr[i], fs) @ Rs[i].T
            db = bearings(pb, intr[j], fs) @ Rs[j].T
            out.append(((da - db) * sw[:, None]).reshape(-1))
        for i, j, R, w in priors:
            Rij = Rs[j].T @ Rs[i]  # predicted bearing map i -> j
            out.append(w * Rotation.from_matrix(Rij @ np.array(R).T).as_rotvec())
        return np.concatenate(out)

    x0 = np.concatenate([Rotation.from_matrix(init[k]).as_rotvec() for k in range(1, n)] + ([] if fix_focal else [[0.0]]))
    f0 = intr[0]['ppmm'] * FOCAL_MM
    # sparsity: each residual block touches its two frames (and the focal scale)
    from scipy.sparse import lil_matrix
    nres = sum(3 * len(o[2]) for o in obs) + 3 * len(priors)
    S = lil_matrix((nres, len(x0)), dtype=np.int8)
    r0 = 0
    blocks = [(o[0], o[1], 3 * len(o[2])) for o in obs] + [(p[0], p[1], 3) for p in priors]
    for i, j, m in blocks:
        for k in (i, j):
            if k > 0:
                S[r0:r0 + m, 3 * (k - 1):3 * k] = 1
        if not fix_focal:
            S[r0:r0 + m, -1] = 1
        r0 += m
    sol = least_squares(resid, x0, loss='soft_l1', f_scale=2.0 / f0, x_scale='jac', max_nfev=100, jac_sparsity=S)
    Rs, fs = unpack(sol.x)
    r = resid(sol.x)
    npts = sum(len(o[2]) for o in obs)
    sw = np.concatenate([o[4] for o in obs]) if obs else np.zeros(0)
    pr = r[:npts * 3].reshape(-1, 3)
    ang = np.degrees(np.linalg.norm(pr, axis=1) / np.maximum(sw, 1e-3))
    ang = ang[sw > 0.5]  # report the far-field points' residuals
    return Rs, fs, ang, lost


def bundle_parallax(n, links, intr, Rs0, up0, focal, priors=(), fit_focal=False):
    """Refine the rotations with the chest camera's parallax modelled.

    The camera rides ~0.3 m in front of the astronaut's turning axis, so it moves
    between frames, and the ground a few metres away shifts against the far
    field by up to a degree or two. Unmodelled, that biases every link a little
    (mostly in roll), and the errors add up around the circle into a tilted,
    warped horizon. Here every camera sits at R_k (0, 0, tz) from the pivot and
    every matched point is taken to lie on the ground plane EYE_M below the
    pivot (points at or above the horizon come out at infinity): the residual
    is the direction from camera j to that point against what camera j saw.
    Unknowns: the rotations (frame 0 fixed), tz, the ground plane's normal (two
    angles: this is also the vertical) and optionally the focal scale.
    Returns (Rs, up, tz, fs, residual degrees).
    """
    obs = []
    rng = np.random.default_rng(5)
    for i, j, pa, pb, _, w in links:
        pa, pb = np.array(pa), np.array(pb)
        if len(pa) > MAX_PTS_PER_LINK:
            pick = rng.choice(len(pa), MAX_PTS_PER_LINK, replace=False)
            pa, pb = pa[pick], pb[pick]
        obs.append((i, j, pa, pb))
    up0 = up0 / np.linalg.norm(up0)
    e1 = np.cross(up0, [1.0, 0, 0] if abs(up0[0]) < 0.9 else [0, 1.0, 0])
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(up0, e1)
    nr = 3 * (n - 1)

    def unpack(x):
        Rs = [np.eye(3)] + [Rotation.from_rotvec(x[3 * k:3 * k + 3]).as_matrix() for k in range(n - 1)]
        tz = x[nr]
        up = up0 + x[nr + 1] * e1 + x[nr + 2] * e2
        up /= np.linalg.norm(up)
        fs = math.exp(x[nr + 3]) if fit_focal else focal
        return Rs, tz, up, fs

    def resid(x):
        Rs, tz, up, fs = unpack(x)
        cs = [R[:, 2] * tz for R in Rs]
        out = []
        for i, j, pa, pb in obs:
            di = bearings(pa, intr[i], fs) @ Rs[i].T
            dj = bearings(pb, intr[j], fs) @ Rs[j].T
            hi = EYE_M + up @ cs[i]
            q = np.maximum(0.0, -(di @ up)) / hi  # inverse distance along the ray to the ground
            pred = di + q[:, None] * (cs[i] - cs[j])[None, :]
            pred /= np.linalg.norm(pred, axis=1, keepdims=True)
            out.append((pred - dj).reshape(-1))
        for i, j, R, w in priors:
            Rij = Rs[j].T @ Rs[i]
            out.append(w * Rotation.from_matrix(Rij @ np.array(R).T).as_rotvec())
        out.append([0.02 * (tz - 0.3)])  # weak prior on the lever arm
        return np.concatenate(out)

    x0 = np.concatenate([Rotation.from_matrix(Rs0[k]).as_rotvec() for k in range(1, n)] +
                        [[0.3, 0.0, 0.0]] + ([[math.log(focal)]] if fit_focal else []))
    from scipy.sparse import lil_matrix
    nres = sum(3 * len(o[2]) for o in obs) + 3 * len(priors) + 1
    S = lil_matrix((nres, len(x0)), dtype=np.int8)
    r0 = 0
    for i, j, m in [(o[0], o[1], 3 * len(o[2])) for o in obs] + [(p[0], p[1], 3) for p in priors]:
        for k in (i, j):
            if k > 0:
                S[r0:r0 + m, 3 * (k - 1):3 * k] = 1
        S[r0:r0 + m, nr:] = 1
        r0 += m
    S[r0, nr] = 1
    f0 = intr[0]['ppmm'] * FOCAL_MM
    lb = np.full(len(x0), -np.inf)
    ub = np.full(len(x0), np.inf)
    lb[nr], ub[nr] = 0.0, 0.8
    sol = least_squares(resid, x0, loss='soft_l1', f_scale=2.0 / f0, x_scale='jac', max_nfev=60,
                        jac_sparsity=S, bounds=(lb, ub))
    Rs, tz, up, fs = unpack(sol.x)
    r = resid(sol.x)
    npts = sum(len(o[2]) for o in obs)
    ang = np.degrees(np.linalg.norm(r[:npts * 3].reshape(-1, 3), axis=1))
    return Rs, up, float(tz), fs, ang


def parallax_residuals(l, intr, Rs, up, tz, fs):
    """Angular residuals (deg) of one link's points under the parallax model."""
    i, j, pa, pb = l[0], l[1], np.array(l[2]), np.array(l[3])
    ci, cj = Rs[i][:, 2] * tz, Rs[j][:, 2] * tz
    di = bearings(pa, intr[i], fs) @ Rs[i].T
    dj = bearings(pb, intr[j], fs) @ Rs[j].T
    q = np.maximum(0.0, -(di @ up)) / (EYE_M + up @ ci)
    pred = di + q[:, None] * (ci - cj)[None, :]
    pred /= np.linalg.norm(pred, axis=1, keepdims=True)
    return np.degrees(np.arccos(np.clip(np.sum(pred * dj, 1), -1, 1)))


def link_error(l, Rs):
    """Degrees between a link's measured rotation and the one the solved cameras imply."""
    i, j, R = l[0], l[1], np.array(l[4])
    pred = Rs[j].T @ Rs[i]
    return float(np.degrees(np.linalg.norm(Rotation.from_matrix(R @ pred.T).as_rotvec())))


# ---------------------------------------------------------------- per pan

def align(stop, cfg_pan, pans, force=False, rematch=False):
    out_dir = os.path.join(WORK, 'pano', stop)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, 'align.json')
    if os.path.exists(out_path) and not force:
        print(f'{stop}: cached')
        return
    p, fids = pan_frames(cfg_pan, pans)
    n = len(fids)
    print(f'{stop}: {p["title"]} — {n} frames', flush=True)
    t0 = time.time()

    # 1. réseau
    rs = []
    for fid in fids:
        r = find_reseau(fid)
        rs.append(r)
    good = [r for r in rs if r['ok'] and r['n'] >= 10]
    if good:
        med = {k: float(np.median([r[k] for r in good])) for k in ('ppmm', 'cx', 'cy', 'rot')}
    else:
        im = Image.open(os.path.join(HR, fids[0] + 'HR.jpg'))
        med = {'ppmm': 45.6, 'cx': im.width / 2, 'cy': im.height / 2, 'rot': 0.0}
    intr = []
    for r in rs:
        if r['ok'] and r['n'] >= 10 and abs(r['ppmm'] - med['ppmm']) < 0.01 * med['ppmm']:
            intr.append({k: r[k] for k in ('ppmm', 'cx', 'cy', 'rot')} | {'src': 'reseau', 'n': r['n']})
        else:
            intr.append(dict(med) | {'src': 'pan-median' if good else 'nominal', 'n': r.get('n', 0)})
    print(f'  réseau: {sum(i["src"] == "reseau" for i in intr)}/{n} frames, '
          f'{med["ppmm"]:.2f} px/mm -> f = {med["ppmm"] * FOCAL_MM:.0f} px', flush=True)

    # 2. features + pairwise matches (cached)
    cache = os.path.join(out_dir, 'matches.json')
    # a pan whose photographer moved more between frames (large near-ground parallax, so the
    # rotation-only consensus is only the far field) may accept links on fewer inliers
    min_in = cfg_pan.get('min_inliers', load_config().get('min_inliers', MIN_INLIERS))
    key = ','.join(fids) + (f'|min_inliers={min_in}' if min_in != MIN_INLIERS else '')
    links = None
    if os.path.exists(cache) and not rematch:
        with open(cache) as f:
            c = json.load(f)
        if c.get('key') == key:
            links = [tuple(l) for l in c['links']]
    if links is None:
        sift = cv2.SIFT_create(nfeatures=6000, contrastThreshold=0.02)
        feats = [features(fid, it, sift) for fid, it in zip(fids, intr)]
        rng = np.random.default_rng(7)
        links = []
        for i in range(n):
            for j in range(i + 1, n):
                m = match_pair(feats[i], feats[j], intr[i], intr[j], rng, min_in)
                if m:
                    links.append((i, j, m['pa'], m['pb'], m['R'], m['w']))
        with open(cache, 'w') as f:
            json.dump({'key': key, 'links': links}, f)
    print(f'  {len(links)} matched pairs ({time.time() - t0:.0f} s)', flush=True)

    # 2b. drop links the rest of the graph disagrees with (flare patterns, a wrong
    # match on featureless ground, near-ground parallax), worst first, as long as
    # dropping one does not split the graph
    def n_comps(ls):
        cc = list(range(n))

        def rt(a):
            while cc[a] != a:
                cc[a] = cc[cc[a]]
                a = cc[a]
            return a
        for l in ls:
            cc[rt(l[0])] = rt(l[1])
        return len({rt(k) for k in range(n)})
    dropped = []
    for _ in range(6):
        Rp, *_ = bundle(n, links, intr, [], DEFAULT_FOCAL_SCALE)
        errs = [link_error(l, Rp) for l in links]
        lim = max(LINK_MAX_ERR_DEG, 4 * float(np.median(errs)))
        order_bad = sorted((e, k) for k, e in enumerate(errs) if e > lim)[::-1]
        if not order_bad:
            break
        base = n_comps(links)
        removed = set()
        for e, k in order_bad:
            trial = [l for m, l in enumerate(links) if m != k and m not in removed]
            if n_comps(trial) == base:
                removed.add(k)
                dropped.append([fids[links[k][0]], fids[links[k][1]], round(e, 2)])
        if not removed:
            break
        links = [l for m, l in enumerate(links) if m not in removed]
    if dropped:
        print(f'  dropped {len(dropped)} inconsistent links: {dropped}', flush=True)

    # 3. fallbacks for frames without any link: tie to sequence neighbours at the median step
    # (connected components of the match graph; consecutive frames in different
    # components are tied by the median sequential step, which also places lone frames)
    comp = list(range(n))

    def root(a):
        while comp[a] != a:
            comp[a] = comp[comp[a]]
            a = comp[a]
        return a
    for i, j, *_ in links:
        comp[root(i)] = root(j)
    seq_steps = [np.array(l[4]) for l in links if l[1] == l[0] + 1]
    priors = []
    fallback = []
    if seq_steps:
        rv = np.median([Rotation.from_matrix(R).as_rotvec() for R in seq_steps], axis=0)
        step = Rotation.from_rotvec(rv).as_matrix()
        for k in range(n - 1):
            if root(k) != root(k + 1):
                priors.append((k, k + 1, step.tolist(), 0.02))
                fallback.append([fids[k], fids[k + 1]])
                comp[root(k)] = root(k + 1)
    # the closing links: pairs far apart in shooting order (the end of the circle meeting its start)
    wrap = [l for l in links if l[1] - l[0] > n // 2]
    open_links = [l for l in links if l[1] - l[0] <= n // 2]
    # is the open chain (no closing links) still one piece? only then does closing the
    # circle check anything, and only then does the full circle pin the focal length
    comp2 = list(range(n))

    def root2(a):
        while comp2[a] != a:
            comp2[a] = comp2[comp2[a]]
            a = comp2[a]
        return a
    for l in open_links:
        comp2[root2(l[0])] = root2(l[1])
    for pr in priors:
        comp2[root2(pr[0])] = root2(pr[1])
    chain_ok = len({root2(k) for k in range(n)}) == 1
    chain_gaps = [[fids[k], fids[k + 1]] for k in range(n - 1)
            if not any(l[0] <= k and l[1] >= k + 1 for l in open_links)]
    focal = cfg_pan.get('focal_scale')
    if focal is None and not (wrap and chain_ok):
        focal = DEFAULT_FOCAL_SCALE  # an open or broken circle cannot pin the focal length
    Rs, fs, ang, lost = bundle(n, links, intr, priors, focal)
    lost = [fids[k] for k in lost]
    # 4. vertical: the axis the camera turned about. Every step between frames is (nearly)
    # a turn about the vertical, so the world-frame axes of all pairwise turns, weighted
    # by angle, average to it; the plane of the optical axes is a fallback (it tilts
    # when a pan mixes frames aimed at the horizon and at the ground). Sign from image-up.
    z = np.array([R[:, 2] for R in Rs])  # optical axes in the frame-0 world
    up_img = np.array([-R[:, 1] for R in Rs])
    acc = np.zeros(3)
    for l in links:
        i, j = l[0], l[1]
        rv = Rotation.from_matrix(Rs[j] @ Rs[i].T).as_rotvec()  # world-frame turn from i to j
        turn = np.linalg.norm(rv)
        if turn > math.radians(4):
            a = rv / turn
            if acc @ a < 0:
                a = -a
            acc += a * turn
    if np.linalg.norm(acc) > 0:
        axis = acc / np.linalg.norm(acc)
    else:
        w, v = np.linalg.eigh(z.T @ z)
        axis = v[:, 0]
    if axis @ up_img.mean(0) < 0:
        axis = -axis
    rot_only_rms = float(np.sqrt((ang ** 2).mean())) if len(ang) else None

    # 5. parallax: the chest camera's lever arm and the ground plane (whose normal is the vertical)
    Rs, axis, tz, fs, pang = bundle_parallax(n, links, intr, Rs, axis, fs, priors)
    # links still at odds with the model (an astronaut walking through, a wrong match): drop, re-solve
    bad = []
    for l in links:
        r_ = float(np.median(parallax_residuals(l, intr, Rs, axis, tz, fs)))
        if r_ > LINK_MAX_RES_DEG:
            bad.append((r_, l))
    if bad:
        keep = [l for l in links if not any(l is b[1] for b in bad)]
        if n_comps(keep) == n_comps(links):
            links = keep
            dropped += [[fids[l[0]], fids[l[1]], round(r_, 2)] for r_, l in bad]
            print(f'  parallax model: dropped {len(bad)} more links', flush=True)
            Rs, axis, tz, fs, pang = bundle_parallax(n, links, intr, Rs, axis, fs, priors)
    ang = pang
    closure = None
    if wrap and chain_ok:
        wrap = [l for l in links if l[1] - l[0] > n // 2]
        open_links = [l for l in links if l[1] - l[0] <= n // 2]
        if wrap and n_comps(open_links + [(p_[0], p_[1]) for p_ in priors]) == 1:
            Ro, upo, tzo, _, _ = bundle_parallax(n, open_links, intr, Rs, axis, fs, priors)
            closure = float(np.median(np.concatenate(
                [parallax_residuals(l, intr, Ro, upo, tzo, fs) for l in wrap])))
    print(f'  rotation-only rms {rot_only_rms:.3f} deg -> with parallax {np.sqrt((pang ** 2).mean()):.3f} deg, '
          f'lever arm {tz:.2f} m', flush=True)
    # the vertical: the astronaut stands upright and turns about his own axis, while the
    # ground plane's normal leans with the slope he stands on (a crater rim), so the
    # turning axis of the refined frames is the better vertical
    ground_normal = axis
    acc = np.zeros(3)
    for l in links:
        rv = Rotation.from_matrix(Rs[l[1]] @ Rs[l[0]].T).as_rotvec()
        turn = np.linalg.norm(rv)
        if turn > math.radians(4):
            a = rv / turn
            if a @ ground_normal < 0:
                a = -a
            acc += a * turn
    if np.linalg.norm(acc) > 0:
        axis = acc / np.linalg.norm(acc)
    slope_deg = float(np.degrees(np.arccos(np.clip(axis @ ground_normal, -1, 1))))
    print(f'  vertical from the turning axis; the ground plane leans {slope_deg:.1f} deg from it', flush=True)
    # world: x east, y north, z up — put the pan axis on +z, frame 0's view toward +y (north) for now
    z0 = z[0] - axis * (z[0] @ axis)
    yv = z0 / np.linalg.norm(z0)
    xv = np.cross(yv, axis)
    M = np.stack([xv, yv, axis])  # rows: world axes in frame-0 coordinates
    Rw = [M @ R for R in Rs]
    # azimuth order of the frames for the closure measure
    azs = [math.degrees(math.atan2(R[0, 2], R[1, 2])) % 360 for R in Rw]
    els = [math.degrees(math.asin(np.clip(R[2, 2], -1, 1))) for R in Rw]
    order = list(np.argsort(azs))
    # ring: the frames nearest the horizon (the first row) in azimuth order
    row = [k for k in order if abs(els[k] - np.median(els)) < 15]
    ring_links = len(wrap)
    span = 0.0
    if len(row) > 1:
        gaps = np.diff(sorted(azs[k] for k in row) + [sorted(azs[k] for k in row)[0] + 360])
        span = 360.0 - float(gaps.max())
    res = {
        'stop': stop, 'title': p['title'], 'magazine': p['magazine'], 'film': p['film'],
        'photographer': p.get('photographer'), 'get': p.get('get'),
        'frames': fids, 'intrinsics': intr, 'focal_scale': fs,
        'focal_px': med['ppmm'] * FOCAL_MM * fs,
        'R': [R.tolist() for R in Rw],
        'az': azs, 'el': els,
        'pairs': len(links), 'links_used': [[l[0], l[1]] for l in links],
        'priors': [[p_[0], p_[1], np.asarray(p_[2]).tolist(), p_[3]] for p_ in priors],
        'dropped_links': dropped, 'fallback_links': fallback, 'unlinked_frames': lost,
        'bundle_rms_deg': float(np.sqrt((ang ** 2).mean())) if len(ang) else None,
        'bundle_median_deg': float(np.median(ang)) if len(ang) else None,
        'bundle_p95_deg': float(np.percentile(ang, 95)) if len(ang) else None,
        'lever_arm_m': tz, 'ground_slope_deg': slope_deg, 'rotation_only_rms_deg': rot_only_rms,
        'loop_closure_deg': closure, 'closing_links': ring_links, 'focal_free': focal is None,
        'chain_gaps': chain_gaps,
        'azimuth_span_deg': span,
        'reseau_frames': sum(i['src'] == 'reseau' for i in intr),
    }
    with open(out_path, 'w') as f:
        json.dump(res, f, indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else float(o))
    print(f'  bundle rms {res["bundle_rms_deg"]:.3f} deg (p95 {res["bundle_p95_deg"]:.3f}), focal x{fs:.4f}, '
          f'closure {closure if closure is None else round(closure, 3)} deg over {ring_links} closing links, '
          f'span {span:.0f} deg, fallbacks {len(fallback)}, chain gaps {chain_gaps}, unlinked {lost} ({time.time() - t0:.0f} s)', flush=True)


def main():
    mission, argv = mission_from_argv(sys.argv)
    set_mission(mission)
    sys.argv = argv
    opt = lambda n, d=None: sys.argv[sys.argv.index(n) + 1] if n in sys.argv else d  # noqa: E731
    only = opt('--only')
    only = set(only.split(',')) if only else None
    cfg = load_config()
    pans = manifest()
    for stop, c in cfg['panoramas'].items():
        if only and stop not in only:
            continue
        if c.get('skip'):
            continue
        align(stop, c, pans, force='--force' in sys.argv or '--rematch' in sys.argv, rematch='--rematch' in sys.argv)


if __name__ == '__main__':
    main()
