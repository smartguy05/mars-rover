"""Geometry of a seated Apollo J-mission astronaut (A7LB suit, PLSS + OPS, LEVA).

build(commander, res, hi) -> (parts, meta). Coordinates relative to the seat point o,
game axes (+Y up, forward -Z, +X right). Pure numpy (see suitlib).
"""
import numpy as np
from suitlib import *

LEAN = 0.26          # torso/PLSS lean back (rad)
FOOTREST = dict(y=0.5, z=-0.54, tilt=0.75, thick=0.012)
O = np.array([0.0, 0.77, 0.1])   # seat point in vehicle coordinates (x added per seat)
HANDLE = np.array([0.0, 0.985, -0.22])  # T-handle crossbar centre (vehicle coords)

def V3(*a): return np.array(a, float)
def rotx(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])

# --- torso section tables (y: half-width, half-depth)
TORSO = [(-0.05, .19, .150), (0.02, .228, .180), (0.12, .222, .176), (0.20, .205, .165), (0.30, .228, .170),
         (0.42, .238, .176), (0.50, .243, .166), (0.56, .205, .135), (0.62, .115, .10)]
SLOPE = 0.266
def tz(y): return 0.03 + SLOPE * (y + 0.05)
def trx(y): return np.interp(y, [t[0] for t in TORSO], [t[1] for t in TORSO])
def try_(y): return np.interp(y, [t[0] for t in TORSO], [t[2] for t in TORSO])

def sphere_pt(H, r, az, el):
    az, el = np.radians(az), np.radians(el)
    return H + V3(np.cos(el) * np.sin(az) * r[0], np.sin(el) * r[1], -np.cos(el) * np.cos(az) * r[2])


# ---------------------------------------------------------------- pose table
def seated_legs(thick=FOOTREST['thick']):
    """Legs of a figure seated on the LRV: hips on the seat pan, overshoes flat on the footrest plate."""
    t = FOOTREST['tilt']
    up_rest = V3(0, np.cos(t), np.sin(t))
    toe_dir = V3(0, np.sin(t), -np.cos(t))
    legs = {}
    for sx in (-1, 1):
        hip = V3(sx * 0.115, 0.05, -0.01)
        knee = V3(sx * 0.145, 0.15, -0.43)
        sole = V3(sx * 0.15, FOOTREST['y'], FOOTREST['z']) - O + up_rest * (thick / 2 + 0.0195) + toe_dir * 0.025
        legs[sx] = (hip, knee, sole, np.stack([V3(1, 0, 0), up_rest, toe_dir], 1))
    return legs

def standing_legs():
    """Neutral standing legs (origin at the hip centre; soles flat on the ground 0.93 m below)."""
    legs = {}
    for sx in (-1, 1):
        hip = V3(sx * 0.105, 0.02, 0.0)
        knee = V3(sx * 0.11, -0.45, -0.03)
        sole = V3(sx * 0.115, -0.93 + 0.0195, 0.0)
        legs[sx] = (hip, knee, sole, np.stack([V3(1, 0, 0), V3(0, 1, 0), V3(0, 0, -1)], 1))
    return legs

_RIGHT_HAND_ON_HANDLE = HANDLE - O + V3(0.33, 0.036, 0.03)   # commander seat, relative to the seat point
POSES = {
    # slope: torso lean (z per metre of height); head_dz: head centre behind (+) / ahead (-) of the neck top
    'cdr': dict(slope=0.266, head_dz=-0.083, legs=seated_legs(),
                S={-1: V3(-0.232, 0.488, 0.115), 1: V3(0.232, 0.488, 0.115)},
                arms={1: dict(E=V3(0.285, 0.285, 0.0), A=nrm(V3(0, -0.12, -1)), Nn=nrm(V3(0, -1, -0.12)), P=_RIGHT_HAND_ON_HANDLE, grip=True),
                      -1: dict(E=V3(-0.315, 0.27, -0.10), A=nrm(V3(-0.04, -0.2, -1)), Nn=nrm(V3(0, -1, -0.2)), P=V3(-0.158, 0.236, -0.335), grip=False)}),
    'lmp': dict(slope=0.266, head_dz=-0.083, legs=seated_legs(),
                S={-1: V3(-0.232, 0.488, 0.115), 1: V3(0.232, 0.488, 0.115)},
                arms={1: dict(E=V3(0.315, 0.27, -0.10), A=nrm(V3(0.04, -0.2, -1)), Nn=nrm(V3(0, -1, -0.2)), P=V3(0.158, 0.236, -0.335), grip=False),
                      -1: dict(E=V3(-0.165, 0.265, -0.085), A=nrm(V3(-0.02, -0.2, -1)), Nn=nrm(V3(0, -1, -0.2)), P=V3(-0.152, 0.238, -0.335), grip=False)}),
    # neutral standing pose (an on-foot mission would add its own entries: walking, kneeling, saluting ...)
    'stand': dict(slope=0.0, head_dz=-0.03, legs=standing_legs(),
                  S={-1: V3(-0.232, 0.488, 0.03), 1: V3(0.232, 0.488, 0.03)},
                  arms={1: dict(E=V3(0.30, 0.25, 0.0), A=nrm(V3(0.05, -0.9, -0.25)), Nn=nrm(V3(-1, 0, 0.0)), P=V3(0.325, -0.01, -0.07), grip=False),
                        -1: dict(E=V3(-0.30, 0.25, 0.0), A=nrm(V3(-0.05, -0.9, -0.25)), Nn=nrm(V3(1, 0, 0.0)), P=V3(-0.325, -0.01, -0.07), grip=False)}),
}

# ---------------------------------------------------------------- suit versions
# Per-version details. 'A7LB' (Apollo 15-17) is the verified one. 'A7L' (Apollo 11-14) is a PLACEHOLDER:
# same geometry, differences not yet checked against photographs (no restraint belt visible on the
# front, connector layout swapped, no cuff checklist on 11/12). Stripes are a texture option (stage2).
CONN_A7LB = {-1: [(-0.095, 0.245, (60, 110, 200)), (-0.13, 0.215, (200, 205, 210))], 1: [(0.085, 0.245, (200, 50, 45)), (0.12, 0.215, (200, 205, 210))]}
CONN_A7L = {-1: [(-0.10, 0.25, (200, 50, 45)), (-0.135, 0.215, (200, 205, 210))], 1: [(0.09, 0.25, (60, 110, 200)), (0.125, 0.215, (200, 205, 210))]}
SUITS = {
    'A7LB': dict(connectors=CONN_A7LB, waist_belt=True, checklist=True, pocket=True, plss_straps=True),
    'A7L': dict(connectors=CONN_A7L, waist_belt=False, checklist=False, pocket=True, plss_straps=True),
}

# ---------------------------------------------------------------- cloth-simulated limb sleeves
import os as _os
SIM_DIR = _os.path.join(_os.path.dirname(__file__), '..', '..', 'work', 'models', 'astronaut', 'cloth', 'sim')
_POSE_NAME = ['cdr']
def _smooth_grid(V, it, lam):
    """Laplacian smoothing of a sleeve grid (removes collision shards, keeps the buckles)."""
    U = V[:, :-1].copy()
    for _ in range(it):
        avg = (np.roll(U, 1, 1) + np.roll(U, -1, 1) + np.vstack([U[:1], U[:-1]]) + np.vstack([U[1:], U[-1:]])) / 4
        U = U * (1 - lam) + avg * lam
    return np.concatenate([U, U[:, :1]], 1)

def _sim_or(p, name, nu, nv):
    """If a cloth simulation of this limb is cached, use its grid (resampled) instead of the plain sweep."""
    f = _os.path.join(SIM_DIR, f'{_POSE_NAME[0]}_{name}.npz')
    if not _os.path.exists(f):
        return p
    V = _smooth_grid(np.load(f)['V'], 4, 0.55)
    q = Part(p.name, resample(V, nu, nv), p.mat, p.solid, uvw=p.uvw)
    q.sim = True
    return q

# ---------------------------------------------------------------- rigid assemblies (each a builder function)
def torso(R, P, folds, pose):
    ys = np.linspace(-0.05, 0.62, 12)
    path = [V3(0, y, tz(y)) for y in ys]
    P.append(sweep('torso', path, lambda t: trx(-0.05 + t * 0.67), lambda t: try_(-0.05 + t * 0.67), nu=R(44, 16), nv=R(52, 14), up=(0, 0, -1), power=2.6, r0=0.09, r1=0.0, uvw=1.0))



def legs(R, P, folds, pose, sx_list=(-1, 1)):
    foot = {}
    kneeP = {}
    for sx in sx_list:
        hip, knee, sole, M = pose['legs'][sx]   # M: foot frame columns side, up, toe
        ank_local = V3(0, 0.12, -0.065)
        ankle = sole + M @ ank_local
        foot[sx] = (sole, M, ankle)
        kneeP[sx] = knee
        L1 = np.linalg.norm(knee - hip)
        L2 = np.linalg.norm(ankle - knee)
        tk = L1 / (L1 + L2)
        P.append(sweep(f'leg_{sx}', [hip, (hip + knee) / 2 + V3(0, 0.012, 0), knee, (knee + ankle) / 2, ankle + (ankle - knee) * 0.0], 
                       [(0, .118), (tk * .5, .122), (tk, .104), (tk + (1 - tk) * .5, .092), (1, .084)],
                       [(0, .118), (tk * .5, .122), (tk, .106), (tk + (1 - tk) * .5, .094), (1, .086)],
                       nu=R(30, 12), nv=R(64, 12), up=(0, 1, 0), power=2.2, r0=0.09, r1=0.0))   # legs: procedural folds (the cloth sleeve failed the gate, see SOURCES.md)
        a = nrm(hip - knee); b = nrm(ankle - knee)
        bis = nrm(a + b)
        folds.append(Fold(knee + bis * 0.07, nrm(a - b), 0.028, 0.0075, 0.12, side=bis, seed=1 + sx))
        folds.append(Fold(knee - bis * 0.05, nrm(a - b), 0.036, 0.0035, 0.10, side=-bis, seed=3 + sx))
        # hip crease and thigh gather
        d = nrm(knee - hip)
        folds.append(Fold(hip + d * 0.1 + V3(0, 0.06, 0), d, 0.034, 0.0065, 0.13, side=V3(0, 1, 0.3), seed=5 + sx))
        folds.append(Fold((hip + knee) / 2, d, 0.05, 0.0035, 0.2, seed=7 + sx))
        # ankle gather above the overshoe
        dd = nrm(ankle - knee)
        # sewn knee and shin panels (AS17-140-21390)
        out_ = -bis
        side_ = V3(1, 0, 0)
        lim = nrm(a - b)
        P.append(box(f'kneepanel_{sx}', knee + out_ * 0.099, (0.115, 0.012, 0.085), R=np.stack([side_, out_, nrm(np.cross(side_, out_))], 1), rad=0.004, nu=24, nv=6, solid=(150, 148, 141), power=4.0))
        sdir = nrm(np.cross(dd, side_)); sdir = sdir if np.dot(sdir, V3(0, 1, -1)) > 0 else -sdir
        P.append(box(f'shinpanel_{sx}', knee + (ankle - knee) * 0.62 + sdir * 0.082, (0.10, 0.012, 0.12), R=np.stack([side_, sdir, dd], 1), rad=0.004, nu=24, nv=6, solid=(100, 98, 94), power=4.0))
        folds.append(Fold(ankle - dd * 0.07, dd, 0.02, 0.0065, 0.1, seed=9 + sx))
        folds.append(Fold(ankle - dd * 0.02, dd, 0.016, 0.005, 0.08, seed=11 + sx))

    return foot, kneeP


def boots(R, P, foot, kneeP, sx_list=(-1, 1)):
    for sx in sx_list:
        sole, M, ankle = foot[sx]
        def W(p): return sole + M @ np.asarray(p, float)
        # sole slab (in foot frame via box transform)
        so = box(f'sole_{sx}', sole, (0.152, 0.036, 0.26), R=M, rad=0.016, nu=R(20, 10), nv=R(14, 6), power=4.0, solid=None, uvw=0.7)
        so.folds = True
        def _ribs(Vw, n, M=M, sole=sole):
            zl = ((Vw - sole) @ M[:, 2])
            ul = (n @ M[:, 1])
            rib = np.clip(np.sin(zl * 2 * np.pi / 0.026) * 3, 0, 1)
            return -0.0028 * rib * (np.abs(ul) > 0.4)
        so.extra = _ribs
        P.append(so)
        sdl = M.T @ nrm(ankle - kneeP[sx])
        ankl = V3(0, 0.12, -0.065)
        # foot box (toe cap to heel), ankle shaft, flared cuff
        P.append(sweep(f'boot_{sx}', [W((0, 0.078, -0.15)), W((0, 0.084, -0.05)), W((0, 0.078, 0.06)), W((0, 0.066, 0.15))],
                       [(0, .040), (.3, .056), (.7, .052), (1, .034)], [(0, .068), (.4, .079), (.8, .076), (1, .062)],
                       nu=R(26, 12), nv=R(14, 6), up=M[:, 0], power=2.4, r0=0.05, r1=0.07, uvw=1.0))
        P.append(sweep(f'shaft_{sx}', [W(ankl - sdl * 0.17), W(ankl - sdl * 0.03), W((0, 0.08, -0.045))], [(0, .1), (.6, .098), (1, .085)], [(0, .098), (.6, .096), (1, .085)],
                       nu=R(26, 12), nv=R(14, 6), up=M[:, 0], power=2.2, r0=0.03, r1=0.04, uvw=0.9))
        cuff = sweep(f'bootcuff_{sx}', [W(ankl - sdl * 0.135), W(ankl - sdl * 0.16)], 0.1, 0.1, nu=R(26, 12), nv=4, up=M[:, 0], r0=0.006, r1=0.006, solid=(150, 150, 152))
        P.append(cuff)
        # instep strap and buckle
        sp = [W((-0.08, 0.06, 0.045)), W((-0.07, 0.115, 0.05)), W((0, 0.138, 0.052)), W((0.07, 0.115, 0.05)), W((0.08, 0.06, 0.045))]
        P.append(sweep(f'bootstrap_{sx}', sp, 0.004, 0.017, nu=8, nv=R(10, 6), up=M[:, 2], solid=(80, 82, 86)))
        P.append(cyl(f'bootbuckle_{sx}', W((-0.018, 0.14, 0.052)), W((0.018, 0.14, 0.052)), 0.012, nu=8, solid=(190, 190, 195)))



def leva(R, P, H):
    """LEVA: fabric hood over the bubble helmet. The gold visor fills almost the whole front (tall oval, bulging
    forward) inside a thin rim; peak and side shades follow its edge; a skirt drapes over the shoulders."""
    AZW, ELC, ELH = 47.0, -1.0, 39.0            # opening: half width (deg), centre elevation, half height
    SR = V3(0.178, 0.182, 0.196)
    SC = H + V3(0, 0.012, 0.012)
    def win(A, E, k=1.0):
        return ((A / np.radians(AZW * k)) ** 2 + ((E - np.radians(ELC)) / np.radians(ELH * k)) ** 2) < 1.0
    sh = ellipsoid('leva', SC, SR, nu=R(60, 24), nv=R(36, 14), el=(-78, 90), az=(-180, 180), uvw=1.3)
    A, E = sh.az, sh.el
    sh.mask = ~win((A[1:, 1:] + A[:-1, :-1]) / 2, (E[1:, 1:] + E[:-1, :-1]) / 2, 0.97)
    P.append(sh)
    # gold visor: a bulging ellipsoid patch that fills the opening and sits just inside the rim
    vis = ellipsoid('visor', H + V3(0, 0.004, 0.0), V3(0.168, 0.172, 0.192), nu=R(40, 16), nv=R(28, 10), el=(-42, 44), az=(-54, 54), mat='visor', solid=(210, 160, 70))
    vis.folds = False
    P.append(vis)
    # thin rim following the opening
    rim = []
    for ph in np.linspace(0, 2 * np.pi, 41):
        q = sphere_pt(SC, SR, AZW * np.cos(ph), ELC + ELH * np.sin(ph))
        rim.append(q + nrm(q - SC) * 0.002)
    P.append(sweep('leva_rim', rim, 0.009, 0.0055, nu=R(10, 6), nv=R(56, 24), up=nrm(SC - H + V3(0, 0, -1)), power=2.0, uvw=0.5))
    # peak (top-centre shade) with the side shades following the edge down both sides
    arc = []
    for ph in np.linspace(-0.3, np.pi + 0.3, 17):
        q = sphere_pt(SC, SR, (AZW + 7) * np.cos(ph), ELC + (ELH + 6) * np.sin(ph))
        arc.append(q + nrm(q - SC) * 0.012)
    P.append(sweep('brim', arc, [(0, .010), (.25, .018), (.5, .03), (.75, .018), (1, .010)], 0.0045, nu=R(10, 6), nv=R(40, 14), up=(0, 0, -1), power=2.5, r0=0.01, r1=0.01, uvw=0.9))
    for sgn in (-1, 1):   # lateral flaps behind the opening, bulging slightly (side shades)
        a0, a1 = (58, 112) if sgn > 0 else (-112, -58)
        def rf(A, E, a0=a0, a1=a1):
            s_ = np.clip((np.degrees(A) - a0) / (a1 - a0), 0, 1)
            q = np.clip((np.degrees(E) + 20) / 56, 0, 1)
            return 1.0 + 0.045 * np.sin(np.pi * s_) ** 0.6 * np.sin(np.pi * q) ** 0.6
        P.append(ellipsoid(f'sideshade_{sgn}', SC, SR, nu=R(14, 6), nv=R(12, 6), el=(-20, 36), az=(a0, a1), rfun=rf, uvw=0.6))
    # neck ring (hidden under the skirt) and the hood skirt draped over the shoulders
    P.append(cyl('neckring', V3(0, 0.583, tz(0.583) - 0.012), V3(0, 0.62, tz(0.62) - 0.016), 0.108, nu=R(30, 12), nv=3, r0=0.004, r1=0.004, solid=(185, 185, 190)))
    top = H + V3(0, -0.12, -0.005)
    P.append(sweep('collar', [top, V3(0, 0.60, tz(0.60) - 0.012), V3(0, 0.545, tz(0.545) - 0.02)],
                   [(0, .165), (.45, .185), (1, .255)], [(0, .17), (.45, .165), (1, .20)], nu=R(44, 16), nv=R(14, 6), up=(0, 0, -1), power=2.3, r0=0.0, r1=0.02, uvw=0.9))

def pack(R, P, folds, lean, sx_list=(-1, 1)):
    Tl = V3(0, np.cos(lean), np.sin(lean))
    Bp = V3(0, 0.115, 0.375)
    Pf = lambda s: Bp + Tl * s
    P.append(sweep('plss', [Pf(0), Pf(0.33), Pf(0.66)], 0.255, [(0, .125), (.5, .136), (1, .13)], nu=R(40, 16), nv=R(34, 10), up=(0, 0, -1), power=7.0, r0=0.025, r1=0.025, uvw=1.3))
    P.append(sweep('ops', [Pf(0.655), Pf(0.76), Pf(0.86)], [(0, .205), (1, .19)], [(0, .108), (1, .1)], nu=R(32, 14), nv=R(14, 6), up=(0, 0, -1), power=7.0, r0=0.02, r1=0.03, uvw=1.0))
    # OPS flap
    P.append(sweep('opsflap', [Pf(0.84) + V3(0, 0, -0.065), Pf(0.855) + V3(0, 0, 0.05)], 0.17, 0.006, nu=R(14, 6), nv=R(8, 4), up=(0, 1, 0), power=4, r0=0.004, r1=0.004, uvw=0.6, kind='flap'))
    # whip antenna
    atop = Pf(0.86) + V3(-0.07, 0, 0.0)
    P.append(sweep('antenna', [atop, atop + V3(0, 0.30, 0.04)], 0.0028, 0.0011, nu=6, nv=4, up=(0, 0, 1), mat='metal', solid=(190, 192, 196)))
    # beta-cloth cover details: a hinged rear flap with snaps, a side strap band, hose exits at the lower front corners
    P.append(box('plssflap', Pf(0.42) + V3(0, 0, 0.138), (0.34, 0.30, 0.012), R=np.stack([V3(1, 0, 0), Tl, np.cross(V3(1, 0, 0), Tl)], 1), rad=0.004, power=8.0, uvw=0.7, kind='flap'))
    for sxx in (-0.11, 0.0, 0.11):
        P.append(cyl(f'plsssnap_{int(sxx * 100)}', Pf(0.30) + V3(sxx, 0, 0.14), Pf(0.30) + V3(sxx, 0, 0.152), 0.008, nu=8, solid=(188, 188, 192)))
    P.append(sweep('plssband', [Pf(0.22), Pf(0.26)], 0.262, 0.139, nu=R(40, 16), nv=3, up=(0, 0, -1), power=8.0, r0=0.003, r1=0.003, solid=(214, 211, 203)))
    for sxx in sx_list:
        P.append(cyl(f'plssexit_{sxx}', Pf(0.07) + V3(sxx * 0.2, 0, -0.128), Pf(0.07) + V3(sxx * 0.2, 0, -0.152), 0.024, nu=12, solid=(176, 176, 182), r0=0.003, r1=0.003))
    # PLSS folds / puckering
    for k, (yy, xx) in enumerate([(0.1, 0.2), (0.1, -0.2), (0.7, 0.18), (0.7, -0.18), (0.4, 0.25), (0.4, -0.25)]):
        folds.append(Fold(Pf(yy) + V3(xx, 0, -0.1), V3(xx, 0.0, 0) + V3(0, 0.4, 0), 0.03, 0.0045, 0.11, seed=20 + k))

    return Pf


def chest(R, P, Pf, slope, opts, sx_list=(-1, 1)):
    ycu = 0.43
    fr = lambda y: tz(y) - try_(y) * 0.985
    a = np.arctan(slope)
    Rt = np.stack([V3(1, 0, 0), V3(0, np.cos(a), np.sin(a)), V3(0, -np.sin(a), np.cos(a))], 1)
    fvec = -Rt[:, 2]   # chest-forward
    rcu_c = V3(0, ycu, fr(ycu)) + fvec * 0.02
    P.append(box('rcu', rcu_c, (0.19, 0.13, 0.07), R=Rt, rad=0.016, solid=(222, 220, 214), uvw=0.5))
    face = rcu_c + fvec * 0.0385
    P.append(box('rcu_display', face + V3(0.0, 0.03, 0) , (0.026, 0.07, 0.006), R=Rt, rad=0.002, solid=(205, 170, 80)))
    P.append(box('rcu_plate', face + Rt[:, 1] * -0.045 + V3(0.02, 0, 0), (0.11, 0.03, 0.006), R=Rt, rad=0.002, solid=(70, 72, 76)))
    P.append(cyl('rcu_gauge', face + Rt[:, 0] * -0.07 + Rt[:, 1] * 0.02, face + Rt[:, 0] * -0.07 + Rt[:, 1] * 0.02 + fvec * 0.01, 0.015, nu=12, solid=(30, 30, 34)))
    for i, xx in enumerate((-0.07, -0.03, 0.045, 0.075)):
        base = face + Rt[:, 0] * xx + Rt[:, 1] * -0.048
        P.append(cyl(f'rcu_sw{i}', base, base + fvec * 0.016 + Rt[:, 1] * 0.002, 0.0045, nu=6, solid=(40, 40, 44) if i % 2 else (170, 170, 175)))
    # camera bracket + Hasselblad
    cb = V3(0, 0.335, fr(0.335)) + fvec * 0.03
    P.append(box('cambracket', cb, (0.10, 0.04, 0.035), R=Rt, rad=0.007, solid=(70, 72, 76)))
    cam_c = cb + fvec * 0.058
    P.append(box('camera', cam_c, (0.082, 0.072, 0.095), R=Rt, rad=0.007, solid=(168, 168, 172)))
    P.append(box('camfront', cam_c + fvec * 0.02, (0.084, 0.074, 0.06), R=Rt, rad=0.007, solid=(28, 28, 30)))
    P.append(box('cammag', cam_c + Rt[:, 1] * 0.056 + Rt[:, 2] * 0.02, (0.08, 0.04, 0.07), R=Rt, rad=0.005, solid=(60, 60, 64)))
    P.append(cyl('camlens', cam_c + fvec * 0.05, cam_c + fvec * 0.09, 0.024, nu=16, solid=(150, 150, 155), r0=0.003, r1=0.003))
    P.append(cyl('camlens2', cam_c + fvec * 0.088, cam_c + fvec * 0.096, 0.019, nu=14, solid=(20, 20, 24)))
    # chest straps and the connector panel under the RCU
    for sxx in sx_list:
        yy = np.linspace(0.56, 0.2, 6)
        pts = [V3(sxx * (0.13 + 0.04 * k / 5.0), y, fr(y) - 0.006) for k, y in enumerate(yy)]
        P.append(sweep(f'cheststrap_{sxx}', pts, 0.004, 0.016, nu=8, nv=R(16, 6), up=(0, 0, -1), solid=(212, 209, 200)))
    P.append(box('connpanel', V3(0, 0.255, fr(0.255)) + fvec * 0.008, (0.30, 0.05, 0.016), R=Rt, rad=0.006, solid=(210, 207, 198)))
    # waist restraint belt with buckle
    yb = 0.185
    if opts['waist_belt']:
      P.append(box('buckle', V3(0, yb, fr(yb) - 0.006), (0.06, 0.045, 0.012), rad=0.003, solid=(196, 196, 200)))
    if opts['waist_belt']: P.append(sweep('belt', [V3(0, yb - 0.024, tz(yb - 0.024)), V3(0, yb + 0.024, tz(yb + 0.024))], lambda t: trx(yb) + 0.004, lambda t: try_(yb) + 0.004, nu=R(44, 16), nv=3, up=(0, 0, -1), power=2.6, r0=0.004, r1=0.004, solid=(66, 68, 70)))
    # hoses (PLSS to the torso connectors) and connectors
    conn = opts['connectors']
    for sx in sx_list:
        for k, (cx, cy, col) in enumerate(conn[sx]):
            cpt = V3(cx, cy, fr(cy) - 0.012)
            P.append(cyl(f'conn_{sx}_{k}', cpt + V3(0, 0, 0.02), cpt + V3(0, 0, -0.012), 0.019, nu=14, solid=col, r0=0.003, r1=0.003))
            y0 = 0.14 + 0.02 * k
            hp = [Pf(0.07) + V3(sx * 0.2, 0, -0.16), Pf(0.07) + V3(sx * 0.23, 0, -0.06), V3(sx * (0.255 + 0.01 * k), y0 + 0.01, 0.20), V3(sx * (0.255 + 0.01 * k), y0 + 0.035, 0.03),
                  V3(sx * (0.2 + 0.02 * k), y0 + 0.07 + 0.01 * k, -0.095), cpt + V3(0, 0, 0.0)]
            P.append(sweep(f'hose_{sx}_{k}', hp, 0.0135, 0.0135, nu=R(10, 6), nv=R(34, 12), up=(0, 1, 0), uvw=0.6, kind='hose'))

    return fr, Rt


def arms(R, P, folds, res, pose, meta, sx_list=(-1, 1)):
    S = pose['S']
    arm = {sx: dict(v) for sx, v in pose['arms'].items()}
    cm = 0
    for sx in sx_list:
        d = arm[sx]
        Wr = d['P'] - d['A'] * 0.085
        d['W'] = Wr
        E = d['E']
        P.append(ellipsoid(f'shoulder_{sx}', S[sx] + V3(sx * 0.005, 0.0, 0.0), (0.102, 0.098, 0.1), nu=R(20, 10), nv=R(14, 6), uvw=0.8))
        P.append(_sim_or(sweep(f'arm_{sx}', [S[sx] + V3(-sx * 0.03, 0.01, 0), (S[sx] + E) / 2 + V3(sx * 0.012, 0, 0), E, (E + Wr) / 2, Wr - d['A'] * 0.02],
                       [(0, .1), (.22, .093), (.5, .082), (.72, .071), (1, .064)], [(0, .1), (.22, .092), (.5, .084), (.72, .072), (1, .064)],
                       nu=R(26, 12), nv=R(46, 12), up=(0, 1, 0), power=2.2, r0=0.0, r1=0.0, uvw=1.0), f'arm_{sx}', R(26, 12), R(62, 14)))
        # gauntlet (Chromel-R) + wrist ring
        A, Nn = d['A'], d['Nn']
        P.append(sweep(f'gauntlet_{sx}', [Wr - A * 0.085, Wr + A * 0.018], [(0, .075), (.45, .072), (.85, .067), (1, .062)], [(0, .072), (.45, .07), (.85, .064), (1, .058)], nu=R(24, 12), nv=R(8, 4), up=Nn, r0=0.03, r1=0.012, uvw=0.7))
        P.append(cyl(f'wristring_{sx}', Wr + A * 0.004, Wr + A * 0.02, 0.064, nu=R(24, 12), solid=(188, 188, 192), r0=0.003, r1=0.003))
        # elbow / shoulder folds
        a_ = nrm(S[sx] - E); b_ = nrm(Wr - E)
        bis = nrm(a_ + b_)
        folds.append(Fold(E + bis * 0.06, nrm(a_ - b_), 0.026, 0.0072, 0.11, side=bis, seed=30 + sx))
        folds.append(Fold(E - bis * 0.04, nrm(a_ - b_), 0.034, 0.003, 0.09, side=-bis, seed=32 + sx))
        folds.append(Fold(S[sx] + V3(-sx * 0.06, -0.06, 0.0), nrm(E - S[sx]), 0.034, 0.0065, 0.12, side=V3(-sx, -0.6, 0), seed=34 + sx))
        folds.append(Fold(S[sx] + V3(0, 0.07, 0.0), V3(sx, 0.2, 0), 0.04, 0.004, 0.10, side=V3(0, 1, 0), seed=36 + sx))
        folds.append(Fold(Wr - A * 0.1, A, 0.024, 0.0035, 0.09, seed=38 + sx))
        # hand
        P += hand(sx, d, res, fingers_grip=d['grip'])
        meta[f'wrist_{sx}'] = Wr
    return S, arm


def extras(R, P, pose, arm, opts):
    """Cuff checklist (left forearm) and the left thigh pocket; both are suit-version options."""
    if opts['checklist']:
        dL = arm[-1]
        fa = dL['W'] + (dL['E'] - dL['W']) * 0.32
        ax = nrm(dL['W'] - dL['E'])
        upn = nrm(V3(0, 1, 0.0) - ax * np.dot(V3(0, 1, 0), ax))
        side = np.cross(ax, upn)
        P.append(box('checklist', fa + upn * 0.07, (0.085, 0.012, 0.15), R=np.stack([side, upn, ax], 1), rad=0.004, solid=(230, 228, 222)))
        P.append(box('checklist_strap', fa + upn * 0.062, (0.09, 0.012, 0.03), R=np.stack([side, upn, ax], 1), rad=0.003, solid=(60, 62, 66)))
    if opts['pocket']:
        hip, knee = pose['legs'][-1][0], pose['legs'][-1][1]
        dth = nrm(knee - hip)
        pc = hip + (knee - hip) * 0.50 + V3(-0.058, 0.098, 0.0)
        sd = nrm(np.cross(dth, V3(0, 1, 0)))
        nn = nrm(np.cross(sd, dth))
        P.append(box('pocket', pc, (0.12, 0.035, 0.15), R=np.stack([sd, nn, dth], 1), rad=0.01, kind='pocket', uvw=0.6))


def build(commander=True, res=1.0, hi=False, pose='cdr', suit='A7LB'):
    """pose: a key of POSES ('cdr' right hand on the T-handle, 'lmp' hands on knees, 'stand'); suit: key of SUITS."""
    global LEAN, SLOPE
    pd = POSES[pose]
    _POSE_NAME[0] = pose
    opts = SUITS[suit]
    SLOPE = pd['slope']; LEAN = np.arctan(SLOPE)
    import suitlib
    suitlib.HW['nu'], suitlib.HW['nv'] = (16, 6) if res >= 0.6 else (10, 4)
    def R(n, lo=4):
        return max(max(3, int(lo * min(1.0, res * 1.5))), int(round(n * res)))
    P, folds, meta = [], [], {}
    torso(R, P, folds, pd)
    foot, kneeP = legs(R, P, folds, pd)
    boots(R, P, foot, kneeP)
    H = V3(0, 0.745, tz(0.62) + pd['head_dz'])
    leva(R, P, H)
    Pf = pack(R, P, folds, LEAN)
    fr, Rt = chest(R, P, Pf, SLOPE, opts)
    for sxx in (-1, 1):   # chest and waist gathers
        folds.append(Fold(V3(sxx * 0.12, 0.40, fr(0.40)), nrm(V3(sxx * 0.7, 1, 0)), 0.045, 0.007, 0.15, side=V3(0, 0.2, -1), seed=60 + sxx))
        folds.append(Fold(V3(sxx * 0.15, 0.28, fr(0.28)), V3(0, 1, 0), 0.04, 0.006, 0.14, side=V3(0, 0, -1), seed=62 + sxx))
    folds.append(Fold(V3(0, 0.22, 0.0), V3(0, 1, 0), 0.036, 0.007, 0.25, seed=64))
    S, arm = arms(R, P, folds, res, pd, meta)
    extras(R, P, pd, arm, opts)
    meta['torso_front'] = fr; meta['H'] = H; meta['S'] = S; meta['arm'] = arm
    meta['foot'] = foot; meta['Pf'] = Pf; meta['Rt'] = Rt
    return P, folds, meta

def rot_local(a):
    return np.eye(3)

def hand(sx, d, res, fingers_grip):
    """A gloved hand from wrist frame d: P palm centre, A (wrist->fingers), Nn palm normal."""
    out = []
    def R(n, lo=4): return max(max(3, int(lo * min(1.0, res * 1.5))), int(round(n * res)))
    A, Nn, Pc, W = d['A'], d['Nn'], d['P'], d['W']
    TS = nrm(np.cross(Nn, A)) * (-sx)   # toward the thumb (palm down: thumb to the body's centre)
    # palm
    out.append(sweep(f'palm_{sx}', [W + A * 0.0, W + A * 0.1], [(0, .045), (.8, .049), (1, .046)], [(0, .026), (.7, .028), (1, .022)], nu=R(16, 8), nv=R(8, 4), up=Nn, power=2.8, r0=0.0, r1=0.012, uvw=0.9))
    kn = W + A * 0.1
    out.append(cyl(f'gauntlet_strap_{sx}', W - A * 0.05, W - A * 0.032, 0.071, nu=16, nv=3, solid=(92, 94, 98), r0=0.002, r1=0.002))
    lens = [(0.068, 0.040, 0.034), (0.075, 0.045, 0.035), (0.068, 0.042, 0.033), (0.052, 0.032, 0.029)]
    offs = [0.033, 0.011, -0.011, -0.031]
    if fingers_grip:
        flex = [(0.8, 0.95, 0.9), (0.85, 1.0, 0.9), (0.9, 1.0, 0.9), (0.95, 1.05, 0.9)]
    else:
        flex = [(0.20, 0.38, 0.28), (0.24, 0.42, 0.30), (0.30, 0.48, 0.32), (0.36, 0.55, 0.36)]
    for i in range(4):
        p = kn + TS * offs[i] - Nn * 0.002
        pts = [p]
        ph = 0.0
        for k in range(3):
            ph += flex[i][k]
            dirv = A * np.cos(ph) + Nn * np.sin(ph)
            p = p + dirv * lens[i][k]
            pts.append(p)
        rr = [(0, .0118), (.5, .0112), (1, .0100)]
        out.append(sweep(f'finger_{sx}_{i}', pts, rr, rr, nu=R(10, 6), nv=R(10, 5), up=TS, r0=0.0, r1=0.010, uvw=0.5, kind='finger'))
    # thumb
    a0 = np.radians(40)
    base = W + A * 0.03 + TS * 0.036 - Nn * 0.004
    pts = [base]
    p = base
    ph = 0.0
    tfl = (0.30, 0.45, 0.4) if not fingers_grip else (0.4, 0.9, 0.8)
    for k, L in enumerate((0.042, 0.04, 0.034)):
        ph += tfl[k]
        dirv = (TS * np.cos(a0) + A * np.sin(a0)) * np.cos(ph) + Nn * np.sin(ph)
        p = p + nrm(dirv) * L
        pts.append(p)
    rr = [(0, .0145), (.5, .0128), (1, .0112)]
    out.append(sweep(f'thumb_{sx}', pts, rr, rr, nu=R(10, 6), nv=R(10, 5), up=Nn, r0=0.0, r1=0.011, uvw=0.5, kind='finger'))
    return out


def decal_patch(cx, cy, w, h, lift=0.008, nu=6, nv=4):
    """Curved quad on the torso's front surface (superellipse section), centre (cx, cy), size w x h."""
    xs = cx + (np.linspace(0, 1, nu) - 0.5) * w
    ys = cy + (np.linspace(0, 1, nv) - 0.5) * h
    X, Y = np.meshgrid(xs, ys)
    rx, ry = trx(Y), try_(Y)
    zf = ry * np.clip(1 - np.abs(X / rx) ** 2.6, 0, 1) ** (1 / 2.6)
    Z = tz(Y) - zf - lift
    return np.stack([X, Y, Z], -1)
