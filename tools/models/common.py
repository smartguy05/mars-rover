"""Shared pipeline pieces: LOD generation, atlas layout, UV assignment (numpy only)."""
import json, os, copy
import numpy as np
import astronaut
from suitlib import *

WORK = os.path.join(os.path.dirname(__file__), '..', '..', 'work', 'models', 'astronaut')
LEVELS = {'hi': 3.4, 'full': 0.85, 'light': 0.36}
ATLAS = {'full': 2048, 'light': 1024}

def fold_sets(F):
    coarse, fine = [], []
    for f in F:
        c = copy.copy(f); c.lam = f.lam * 1.75; c.amp = f.amp * 1.5; c.sharp = 0.17; coarse.append(c)
        g = copy.copy(f); g.lam = f.lam * 0.7; g.amp = f.amp * 0.55; g.sharp = 0.15; g.seed = f.seed + 100; g.warp = f.warp * 0.6; fine.append(g)
    return coarse, fine

SEAMS = {  # name prefix -> (u lines, v lines)
    'torso': ((0.0, 0.25, 0.5, 0.75), (0.30, 0.62, 0.86)),
    'arm_': ((0.0, 0.5), (0.22, 0.62, 0.9)),
    'leg_': ((0.0, 0.5), (0.3, 0.7, 0.93)),
    'plss': ((0.0, 0.25, 0.5, 0.75), (0.35, 0.7)),
    'ops': ((0.0, 0.5), (0.5,)),
    'leva': ((0.0, 0.25, 0.5, 0.75), (0.4, 0.62)),
    'collar': ((0.0, 0.25, 0.5, 0.75), (0.5,)),
}
def seam_extra(p):
    base = getattr(p, 'extra', None)
    spec = None
    for k, v in SEAMS.items():
        if p.name.startswith(k) and not p.name.startswith('leva_rim') and not p.name.startswith('opsflap'):
            spec = v
    if base is None and spec is None:
        return None
    def f(V, n):
        d = np.zeros(V.shape[:2])
        if base is not None:
            d += base(V, n)
        if spec is not None:
            nv, nu1 = V.shape[:2]
            fu = np.linspace(0, 1, nu1)[None, :]
            fv = np.linspace(0, 1, nv)[:, None]
            for u in spec[0]:
                d -= 0.0014 * np.exp(-(((fu - u) * 0.5 * (V[:, -1] - V[:, 0]).std() * 0 + (fu - u)) / 0.006) ** 2)
            for v in spec[1]:
                d -= 0.0012 * np.exp(-((fv - v) / 0.008) ** 2)
        return d
    return f

def gen(level, commander, pose):
    res = LEVELS[level]
    P, F, meta = astronaut.build(commander, res, pose=pose)
    coarse, fine = fold_sets(F)
    out = []
    for p in P:
        sim = getattr(p, 'sim', False)
        cf = [copy.copy(f) for f in coarse]
        if sim:
            for f in cf: f.amp *= 0.5
        elif p.name.startswith('leg_'):
            for f in cf: f.amp *= 1.3
        if level == 'light':
            V = p.V.copy()
        elif level == 'full':
            V = displace(p, cf, bulk=0.0028)
        else:
            V = displace(p, cf + fine, bulk=0.0028, fine=0.0009, extra=seam_extra(p))
        q = copy.copy(p); q.V = V; q.base = p.V
        out.append(q)
    return out, meta

def layout(parts_full, size):
    rects, scale = pack(parts_full, size)
    # palette for solid parts
    cols = []
    for p in parts_full:
        if p.solid is not None and tuple(p.solid) not in cols:
            cols.append(tuple(p.solid))
    return rects, cols, scale

def uv_for(p, rects, cols, size):
    """(nv, nu+1, 2) UVs in 0..1 with v up (Blender)."""
    nv, nu1 = p.V.shape[:2]
    if p.solid is not None:
        k = cols.index(tuple(p.solid))
        per = size // 16
        cx = (k % per) * 16 + 8
        cy = size - 40 + (k // per) * 16 + 8
        return np.broadcast_to(np.array([(cx) / size, 1 - cy / size]), (nv, nu1, 2)).copy()
    x, y, w, h = rects[p.name]
    fu = np.linspace(0, 1, nu1)[None, :].repeat(nv, 0)
    fv = np.linspace(0, 1, nv)[:, None].repeat(nu1, 1)
    px = x + fu * w
    py = y + fv * h
    return np.stack([px / size, 1 - py / size], -1)

def save_layout(commander_pose='cdr'):
    P, meta = gen('full', True, 'cdr')
    out = {}
    for size in (2048, 1024):
        rects, cols, scale = layout(P, 2048)  # one layout (fractions) for both atlas sizes
        break
    json.dump({'rects': rects, 'cols': cols, 'scale': scale}, open(os.path.join(WORK, 'layout.json'), 'w'))
    return rects, cols
