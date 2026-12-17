#!/usr/bin/env python3
"""Apollo station panoramas, stages 2-4: render plan, orientation, composite.

Runs after tools/apollo_pano_align.py (relative rotations in
work/<mission>/pano/<stop>/align.json; <mission> defaults to apollo17, the
per-stop choices are in tools/missions/<mission>_pano.json). Stages, each its own command:

  plan     write work/<mission>/pano/plan.json for the game's fill renders:
           node tools/pano_render.mjs <url> --mission <mission> \\
                --plan work/<mission>/pano/plan.json --out work/<mission>/pano/render --width 6144
           Rendered where the photographer stood (the orient stage's fitted offset
           from the stop point; run orient first, then plan and render again).
           Two renders per stop, both with the vehicle and the props hidden (the
           photographs show the real hardware where it was): the astronaut's chest
           camera height (1.45 m) for the skyline and the fill, and 3.5 m to patch
           the flat grey bands headless SwiftShader draws under a low eye (CLAUDE.md).
  orient   absolute heading and tilt: the photos' skyline (the black sky's lower
           edge in every frame) is fitted to the skyline of the 1.45 m render by
           one rotation (heading grid search, then a robust 3-parameter fit). A
           cross-check: the sun's direction in the frames that show it against
           the sun's computed direction at the pan's GET (the config's "sun" block:
           Apollo 17's landing-elevation model, or a low-precision ephemeris).
           The config can override heading/tilt per panorama. -> orient.json
  stitch   composite onto a 6144 x 3072 equirectangular canvas (north at u = 0,
           v = (90 - el) / 180, as src/debug/panoBake.ts): per-frame gains and one
           shared radial falloff from the overlaps and a diffused seam levelling
           (both from tools/pano_stitch.py), two-band blending (low frequencies
           feathered wide, detail from the frame that sees a pixel most centrally,
           which hides most of the near-ground parallax of a hand-turned chest
           camera), black sky (the haze and flare of the sky subtracted above the
           horizon, objects standing against the sky kept), gaps and the ground
           under the photographer filled from the render colour-matched to the
           photos (match_fill from tools/pano_stitch.py; grey for black-and-white
           magazines). Writes public/missions/<mission>/pano/<stop>_{e,w}.webp,
           a preview JPG, and the stop's entry in data/panos.json — only for stops
           with "publish": true in the config (looked at and judged good).

Usage: python3 -I tools/apollo_pano_stitch.py [<mission>] plan|orient|stitch [--only stop,stop] [--preview DIR]
Run one stitch at a time (each takes ~3 GB).
"""
import datetime as dt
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import apollo_pano_align as al  # noqa: E402
import pano_stitch as ps  # noqa: E402

ROOT = al.ROOT


def set_mission(mission):
    """Point both modules at a mission: scratch folder, config, public mission folder, sun model."""
    global MISSION_ID, WORK, RENDER, MISSION, OUT, SUN
    al.set_mission(mission)
    MISSION_ID = mission
    WORK = os.path.join(al.WORK, 'pano')
    RENDER = os.path.join(WORK, 'render')
    MISSION = os.path.join(ROOT, 'public', 'missions', mission)
    OUT = os.path.join(MISSION, 'pano')
    SUN = al.load_config()['sun']


EYE_M = 1.45  # the Hasselblad on the chest bracket (src/rover/vehicles.ts bakeEye)
PATCH_EYE_M = 3.5
W, H = 6144, 3072
BAND_SIGMA = 6.0  # px: the split between the low band and the detail
GAIN_STRENGTH = 0.55  # fraction (in log space) of the solved per-frame gain spread applied
LOW_SIGMA = 40.0  # px: how wide the low band is cross-faded at a seam
FEATHER_DEG = 3.0  # photo -> fill cross-fade inside the photos' outline
VEIL_DROP = 0.4  # frames whose darkest 1 % sit this far above black (shot into the sun) are left out
LOW_W, LOW_H = ps.LOW_W, ps.LOW_H

# Sun at the site during the EVAs, for the cross-check; the mission config's "sun" block says how.
# "landing" (Apollo 17): the elevation at touchdown (13.3 deg at GET 110:21:58, ALSJ), the hour
# angle advancing 360 deg per synodic month, the subsolar latitude taken as 0 (it was within ~1.5 deg).
# "ephemeris": the time is launch + GET, and the Sun's direction at the site comes from
# sun_ephemeris() below. On Apollo 17 the two agree within 0.05 deg in elevation and ~0.9 deg
# in azimuth over the EVAs.


def get_hours(s):
    h, m, sec = (int(x) for x in s.split(':'))
    return h + m / 60 + sec / 3600


def sun_at(get):
    """Sun (azimuth, elevation) in degrees at the site for a GET in hours."""
    if SUN['model'] == 'ephemeris':
        t = dt.datetime.fromisoformat(SUN['launch_utc'].replace('Z', '+00:00')) + dt.timedelta(hours=get)
        return sun_ephemeris(t, SUN['lon_deg'], SUN['lat_deg'])
    phi = math.radians(SUN['lat_deg'])
    H0 = -math.degrees(math.acos(math.sin(math.radians(SUN['landing_sun_el_deg'])) / math.cos(phi)))
    Hh = math.radians(H0 + (get - get_hours(SUN['landing_get'])) * 360 / (29.530589 * 24))
    # declination 0: unit vector (east, north, up)
    e = -math.sin(Hh) * 1.0
    n = -math.sin(phi) * math.cos(Hh)
    u = math.cos(phi) * math.cos(Hh)
    return math.degrees(math.atan2(e, n)) % 360, math.degrees(math.asin(u))


def sun_ephemeris(t_utc, lon_deg, lat_deg):
    """Sun (azimuth, elevation) in degrees at a lunar site (east longitude, latitude) at a UTC time.

    The Sun and the Moon from the Astronomical Almanac's low-precision formulae (Sun ~0.01 deg,
    Moon ~0.3 deg, which moves the Moon-Sun direction by ~0.001 deg), precessed to the J2000
    ecliptic, and the Moon's orientation from the IAU (WGCCRE 2009) rotation model. Apollo 15
    at touchdown (1971-07-30 22:16:29 UTC) gives 12.0 deg, Apollo 17 13.35 deg (ALSJ: 13.3).
    """
    j2000 = dt.datetime(2000, 1, 1, 12, tzinfo=dt.timezone.utc)
    d = (t_utc - j2000).total_seconds() / 86400 + 42.2 / 86400  # TT - UTC ~42 s around 1971-72
    T = d / 36525
    s = lambda a: math.sin(math.radians(a))
    c = lambda a: math.cos(math.radians(a))
    # Sun, geocentric ecliptic of date
    L = 280.460 + 0.9856474 * d
    g = 357.528 + 0.9856003 * d
    lam_s = L + 1.915 * s(g) + 0.020 * s(2 * g)
    r_s = (1.00014 - 0.01671 * c(g) - 0.00014 * c(2 * g)) * 149597870.7
    # Moon, geocentric ecliptic of date
    lam_m = (218.32 + 481267.881 * T + 6.29 * s(135.0 + 477198.87 * T) - 1.27 * s(259.3 - 413335.36 * T)
             + 0.66 * s(235.7 + 890534.22 * T) + 0.21 * s(269.9 + 954397.74 * T)
             - 0.19 * s(357.5 + 35999.05 * T) - 0.11 * s(186.5 + 966404.03 * T))
    bet_m = (5.13 * s(93.3 + 483202.02 * T) + 0.28 * s(228.2 + 960400.89 * T)
             - 0.28 * s(318.3 + 6003.15 * T) - 0.17 * s(217.6 - 407332.21 * T))
    par = (0.9508 + 0.0518 * c(135.0 + 477198.87 * T) + 0.0095 * c(259.3 - 413335.36 * T)
           + 0.0078 * c(235.7 + 890534.22 * T) + 0.0028 * c(269.9 + 954397.74 * T))
    r_m = 6378.14 / s(par)
    # of date -> J2000 ecliptic (general precession in longitude)
    prec = 1.396971 * T
    eps = 23.4392911

    def eq(lam, bet, r):
        lam -= prec
        x = r * c(bet) * c(lam)
        y = r * c(bet) * s(lam)
        z = r * s(bet)
        return [x, y * c(eps) - z * s(eps), y * s(eps) + z * c(eps)]
    S = eq(lam_s, 0.0, r_s)
    M = eq(lam_m, bet_m, r_m)
    v = [S[i] - M[i] for i in range(3)]
    # IAU (WGCCRE 2009) lunar orientation
    E = [None, 125.045 - 0.0529921 * d, 250.089 - 0.1059842 * d, 260.008 + 13.0120009 * d,
         176.625 + 13.3407154 * d, 357.529 + 0.9856003 * d, 311.589 + 26.4057084 * d,
         134.963 + 13.0649930 * d, 276.617 + 0.3287146 * d, 34.226 + 1.7484877 * d,
         15.134 - 0.1589763 * d, 119.743 + 0.0036096 * d, 239.961 + 0.1643573 * d, 25.053 + 12.9590088 * d]
    a0 = (269.9949 + 0.0031 * T - 3.8787 * s(E[1]) - 0.1204 * s(E[2]) + 0.0700 * s(E[3]) - 0.0172 * s(E[4])
          + 0.0072 * s(E[6]) - 0.0052 * s(E[10]) + 0.0043 * s(E[13]))
    d0 = (66.5392 + 0.0130 * T + 1.5419 * c(E[1]) + 0.0239 * c(E[2]) - 0.0278 * c(E[3]) + 0.0068 * c(E[4])
          - 0.0029 * c(E[6]) + 0.0009 * c(E[7]) + 0.0008 * c(E[10]) - 0.0009 * c(E[13]))
    W = (38.3213 + 13.17635815 * d - 1.4e-12 * d * d + 3.5610 * s(E[1]) + 0.1208 * s(E[2]) - 0.0642 * s(E[3])
         + 0.0158 * s(E[4]) + 0.0252 * s(E[5]) - 0.0066 * s(E[6]) - 0.0047 * s(E[7]) - 0.0046 * s(E[8])
         + 0.0028 * s(E[9]) + 0.0052 * s(E[10]) + 0.0040 * s(E[11]) + 0.0019 * s(E[12]) - 0.0044 * s(E[13]))
    # body axes in the equatorial frame
    pole = [c(d0) * c(a0), c(d0) * s(a0), s(d0)]
    node = [-s(a0), c(a0), 0.0]  # ascending node of the body equator on the ICRF equator: direction a0 + 90
    q = [pole[1] * node[2] - pole[2] * node[1], pole[2] * node[0] - pole[0] * node[2], pole[0] * node[1] - pole[1] * node[0]]
    xb = [c(W) * node[i] + s(W) * q[i] for i in range(3)]  # prime meridian
    yb = [pole[(i + 1) % 3] * xb[(i + 2) % 3] - pole[(i + 2) % 3] * xb[(i + 1) % 3] for i in range(3)]
    dot = lambda a, b: sum(a[i] * b[i] for i in range(3))
    vb = [dot(v, xb), dot(v, yb), dot(v, pole)]
    n = math.sqrt(dot(vb, vb))
    vb = [x / n for x in vb]
    lo, la = math.radians(lon_deg), math.radians(lat_deg)
    up = [math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)]
    east = [-math.sin(lo), math.cos(lo), 0.0]
    north = [-math.sin(la) * math.cos(lo), -math.sin(la) * math.sin(lo), math.cos(la)]
    return math.degrees(math.atan2(dot(vb, east), dot(vb, north))) % 360, math.degrees(math.asin(dot(vb, up)))


def cfg():
    return al.load_config()['panoramas']


def stop_xz(stop):
    """World x, z of a stop (src/world/coords.ts lonLatToWorld)."""
    with open(os.path.join(MISSION, 'terrain', 'meta.json')) as f:
        m = json.load(f)
    p = stops()[stop]
    kx = math.cos(math.radians(m['lat_ts_deg']))
    return (math.radians(p['lon']) * m['radius_m'] * kx - m['origin_x'],
            m['origin_y'] - math.radians(p['lat']) * m['radius_m'])


def stops():
    with open(os.path.join(MISSION, 'data', 'waypoints.json')) as f:
        return {ft['properties']['RMC']: ft['properties'] for ft in json.load(f)['features']}


# ---------------------------------------------------------------- plan

def cmd_plan(only):
    st = stops()
    plan = []
    for stop, c in cfg().items():
        if c.get('skip') or (only and stop not in only):
            continue
        # where the photographer stood: the config's override, else the skyline fit (orient), else the stop
        off = c.get('eye_offset_m')
        op = os.path.join(WORK, stop, 'orient.json')
        if off is None and os.path.exists(op):
            with open(op) as f:
                off = [round(v, 1) for v in json.load(f)['offset_m']]
        for eye, tag in ((EYE_M, 'e145'), (PATCH_EYE_M, 'e350')):
            plan.append({'rmc': stop, 'out': f'{stop}_{tag}', 'eye': [0, eye, 0],
                         'offset': off or [0, 0], 'rover': False, 'props': False,
                         'sol': st[stop]['sol']})
    with open(os.path.join(WORK, 'plan.json'), 'w') as f:
        json.dump(plan, f, indent=1)
    print(f'{len(plan)} renders planned -> work/{MISSION_ID}/pano/plan.json')


# ---------------------------------------------------------------- geometry

def eq_dirs(rows, cols, w=W, h=H):
    """Unit (east, north, up) directions of equirect pixel centres; shape (len(rows), len(cols), 3)."""
    az = (np.asarray(cols, np.float32) + 0.5) / w * (2 * np.pi)
    el = (0.5 - (np.asarray(rows, np.float32) + 0.5) / h) * np.pi
    ce = np.cos(el)[:, None]
    return np.stack([ce * np.sin(az)[None, :], ce * np.cos(az)[None, :],
                     np.broadcast_to(np.sin(el)[:, None], (len(rows), len(cols)))], -1)


def az_el(d):
    return (np.degrees(np.arctan2(d[..., 0], d[..., 1])) % 360,
            np.degrees(np.arcsin(np.clip(d[..., 2], -1, 1))))


def correction(p):
    """World rotation from the align frame to true (east, north, up): tilt (rotation vector x, y) then heading."""
    tilt = Rotation.from_rotvec([p[0], p[1], 0.0]).as_matrix()
    h = math.radians(p[2])
    # heading: azimuth increases clockwise seen from above, i.e. about -up
    Rz = Rotation.from_rotvec([0, 0, -h]).as_matrix()
    return Rz @ tilt


def rotation_params(R):
    """Inverse of correction(): [tx, ty, heading] with R == correction(params)."""
    # R = Rz(-h) @ tilt with tilt = rotvec(tx, ty, 0): every rotation splits this way (swing, then twist)
    # solved numerically (a small problem, exact to 1e-12)
    from scipy.optimize import least_squares as _ls

    def f(p):
        return (correction(p) - R).ravel()
    p0 = [0.0, 0.0, math.degrees(math.atan2(-R[0, 1], R[0, 0])) % 360]
    sol = _ls(f, p0, xtol=1e-14, ftol=1e-14, gtol=1e-14)
    return [float(sol.x[0]), float(sol.x[1]), float(sol.x[2] % 360)]


class Pan:
    def __init__(self, stop):
        with open(os.path.join(WORK, stop, 'align.json')) as f:
            self.a = json.load(f)
        self.stop = stop
        self.fids = self.a['frames']
        self.intr = self.a['intrinsics']
        self.fs = self.a['focal_scale']
        self.R = [np.array(r) for r in self.a['R']]
        self.world = False

    def use_orient(self):
        """Switch to the orient stage's refined camera-to-world rotations; returns the correction to apply (identity then)."""
        with open(os.path.join(WORK, self.stop, 'orient.json')) as f:
            o = json.load(f)
        if o.get('R_world'):
            self.R = [np.array(r) for r in o['R_world']]
            self.world = True
            return np.eye(3)
        return correction(o['params'])

    def f(self, k):
        return self.intr[k]['ppmm'] * al.FOCAL_MM * self.fs

    def pix_to_world(self, k, pts, Rc):
        b = al.bearings(np.asarray(pts, np.float64), self.intr[k], self.fs)
        return b @ (Rc @ self.R[k]).T

    def world_to_pix(self, k, d, Rc):
        Q = Rc @ self.R[k]
        b = d @ Q  # camera coordinates (rows of d times Q == Q^T d)
        z = b[..., 2]
        ok = z > 0.05
        zz = np.where(ok, z, 1.0)
        it = self.intr[k]
        x = it['cx'] + self.f(k) * b[..., 0] / zz
        y = it['cy'] + self.f(k) * b[..., 1] / zz
        return x, y, ok


# ---------------------------------------------------------------- terrain skyline model

class Terrain:
    """The game's heights (play area 2 m, backdrop 40 m) for skylines computed here, on a curved Moon."""

    def __init__(self):
        from scipy.ndimage import map_coordinates
        self.mc = map_coordinates
        with open(os.path.join(MISSION, 'terrain', 'meta.json')) as f:
            self.meta = m = json.load(f)
        h = np.asarray(Image.open(os.path.join(MISSION, 'terrain', 'height_full.png')), np.float32)
        self.play = h * ((m['z_max'] - m['z_min']) / 65535)
        self.res = m['height_res_m']
        bd = m['backdrop']
        b = np.asarray(Image.open(os.path.join(MISSION, 'terrain', bd['height'])), np.float32)
        self.bd = bd
        self.back = bd['z_min'] + b / 65535 * (bd['z_max'] - bd['z_min']) - m['z_min']
        self.R = m['radius_m']

    def height(self, x, z):
        m = self.meta
        inside = (x >= 0) & (z >= 0) & (x <= m['width_m']) & (z <= m['height_m'])
        out = np.empty_like(x)
        if inside.any():
            out[inside] = self.mc(self.play, [np.clip(z[inside] / self.res, 0, self.play.shape[0] - 1.001),
                                              np.clip(x[inside] / self.res, 0, self.play.shape[1] - 1.001)], order=1)
        o = ~inside
        if o.any():
            bd = self.bd
            out[o] = self.mc(self.back, [np.clip((z[o] - bd['world_z0']) / bd['res_m'] - 0.5, 0, self.back.shape[0] - 1.001),
                                         np.clip((x[o] - bd['world_x0']) / bd['res_m'] - 0.5, 0, self.back.shape[1] - 1.001)],
                                 order=1)
        return out

    def skyline(self, x, z, eye=EYE_M, n_az=1440, curved=True):
        """Elevation (deg) of the skyline seen from (x, z) at eye height, for azimuths (k + 0.5) * 360 / n_az."""
        az = np.radians((np.arange(n_az) + 0.5) * 360 / n_az)
        r = 4.0 * 1.012 ** np.arange(0, 760)  # 4 m .. ~35 km
        r = r[r < 36000]
        X = x + np.sin(az)[:, None] * r[None, :]
        Z = z - np.cos(az)[:, None] * r[None, :]
        hh = self.height(X.ravel(), Z.ravel()).reshape(X.shape)
        h0 = self.height(np.array([x]), np.array([z]))[0] + eye
        drop = r * r / (2 * self.R) if curved else 0.0
        el = np.degrees(np.arctan2(hh - h0 - drop, r[None, :]))
        return el.max(1)


# ---------------------------------------------------------------- orient

def render_skyline(stop):
    """Elevation (deg) of the render's skyline for each of W columns, from the 1.45 m colour render."""
    img = np.asarray(Image.open(os.path.join(RENDER, f'{stop}_e145.jpg')).convert('L'), np.float32) / 255
    mask = np.asarray(Image.open(os.path.join(RENDER, f'{stop}_e145_mask.png')).convert('L').resize(
        (img.shape[1], img.shape[0]), Image.NEAREST), np.float32) / 255
    terr = (img > 0.03) & (mask > 0.5)
    # topmost terrain row per column, then sub-pixel by the brightness ramp
    top = np.argmax(terr, axis=0)
    hh = img.shape[0]
    el = 90.0 - (top + 0.5) / hh * 180.0
    if img.shape[1] != W:
        el = np.interp((np.arange(W) + 0.5) / W * img.shape[1] - 0.5, np.arange(img.shape[1]), el)
    return el.astype(np.float64)


def photo_skyline_points(pan):
    """(frame, HR x, HR y) of the sky/ground boundary in every frame that shows sky."""
    pts = []
    for k, fid in enumerate(pan.fids):
        g = al.load_gray(fid, al.WORK_SCALE)
        cols, sky = al.skyline(g, step=6)
        ok = np.isfinite(sky)
        for x, y in zip(cols[ok], sky[ok]):
            pts.append((k, x / al.WORK_SCALE, y / al.WORK_SCALE))
    return pts


def sun_points(pan):
    """Per frame, the centroid (HR px) of the largest saturated blob above the skyline, if any."""
    out = []
    for k, fid in enumerate(pan.fids):
        g = al.load_gray(fid, al.WORK_SCALE)
        hh, ww = g.shape
        cols, sky = al.skyline(g, step=6)
        b = cv2.GaussianBlur(g, (0, 0), 2)
        sat = (b > min(0.95, b.max() - 0.01)).astype(np.uint8)
        n, lab, stats, cent = cv2.connectedComponentsWithStats(sat)
        best = None
        for i in range(1, n):
            area = stats[i, cv2.CC_STAT_AREA]
            x, y = cent[i]
            if area < 150:
                continue
            # the disc and its brightest ghosts: the sun is the large round one in the sky part
            bw, bh = stats[i, cv2.CC_STAT_WIDTH], stats[i, cv2.CC_STAT_HEIGHT]
            bx, by = stats[i, cv2.CC_STAT_LEFT], stats[i, cv2.CC_STAT_TOP]
            if max(bw, bh) > 2.2 * min(bw, bh):
                continue
            if bx <= 0.04 * ww or by <= 0.04 * hh or bx + bw >= 0.96 * ww or by + bh >= 0.96 * hh:
                continue  # cut by the frame edge: its centroid is not the sun's
            ok = np.isfinite(sky)
            if ok.any():
                sy = np.interp(x, cols[ok], sky[ok])
                if y > sy - 10:
                    continue
            if best is None or area > best[0]:
                best = (area, x / al.WORK_SCALE, y / al.WORK_SCALE)
        if best:
            out.append((k, best[1], best[2], best[0]))
    # ghosts and partial glare are smaller than the disc's own glare
    if out:
        amax = max(o[3] for o in out)
        out = [o for o in out if o[3] >= 0.25 * amax]
    return out


def cmd_orient(only):
    terrain = None
    for stop, c in cfg().items():
        if c.get('skip') or (only and stop not in only):
            continue
        if not os.path.exists(os.path.join(WORK, stop, 'align.json')):
            print(f'{stop}: needs align.json')
            continue
        terrain = terrain or Terrain()
        orient(stop, c, terrain)


SEARCH_M = 600.0  # how far from the stop point the photographer's position is searched
SEARCH_STEP_M = 50.0
N_AZ = 1440
FRAME_SKY_MAX_DEG = 0.8  # a frame whose skyline is further off than this after the joint fit is misplaced
FRAME_MOVE_MAX_DEG = 12.0  # moved this far by the joint fit: the bundle had it badly wrong, do not trust it
FRAME_LINK_MAX_DEG = 0.25
# a frame whose matched neighbours hold it tightly is kept with its skyline up to this far off the
# terrain's: near rims and the 2 m DTM differ by a degree or two, and a gap filled from the render
# looks worse than a photo that sits a little off the game's skyline
FRAME_LINK_KEEP_DEG = 0.12
FRAME_SKY_LINKED_MAX_DEG = 2.5
REFINE_SKY_WEIGHT = 0.5  # one skyline point against one matched feature point


def orient(stop, c, terrain):
    """Heading, tilt and the photographer's position from the skyline.

    The photos' skyline points (in the bundle's frame, whose vertical is the
    ground plane's normal) are compared with skylines computed from the game's
    terrain (play area and backdrop, on the curved Moon) over a grid of
    positions around the stop point; for each position the best heading comes
    from a 1-degree grid. The best few are refined (x, z, heading, two tilt
    angles) by a robust least-squares fit. The stop points are known to tens
    of metres at best, and from a few hundred metres off a nearby crater rim
    or the massifs' shape no longer line up.
    """
    t0 = time.time()
    pan = Pan(stop)
    x0, z0 = stop_xz(stop)
    pts = photo_skyline_points(pan)
    ks = np.array([p[0] for p in pts])
    xy = np.array([[p[1], p[2]] for p in pts])
    d0 = np.zeros((len(pts), 3))
    for k in set(ks.tolist()):
        sel = ks == k
        d0[sel] = pan.pix_to_world(k, xy[sel], np.eye(3))
    az0, el0 = az_el(d0)
    rng = np.random.default_rng(11)
    sub = rng.choice(len(pts), min(800, len(pts)), replace=False)
    bins = (np.arange(N_AZ) + 0.5) * 360 / N_AZ

    def cost_grid(sky):
        # all headings at once: residual of every (subsampled) point for every whole-degree heading
        hs = np.arange(0, 360, 1.0)
        idx = (((az0[sub][None, :] + hs[:, None]) % 360) / 360 * N_AZ).astype(int) % N_AZ
        r = el0[sub][None, :] - sky[idx]  # noqa: F821 (az0/el0 are rebound after the tilt search)
        free = np.minimum(np.abs(r), 2.0).mean(1)
        cst = np.where(allowed, free, np.inf)
        k = int(np.argmin(cst))
        return float(cst[k]), float(hs[k]), free  # the cost at every heading, prior or not

    # 1. tilt and heading at the stop point: the bundle's vertical is the local ground's
    # normal, which leans with the slope the photographer stood on, so tilts up to
    # 5 deg are searched along with the heading
    sky0 = terrain.skyline(x0, z0, n_az=N_AZ)
    # optional heading prior (the photographer's shadow or the sun in a frame, read off the photos):
    # the grid searches only headings within heading_window_deg of it
    hs_all = np.arange(0, 360, 1.0)
    if 'heading_prior_deg' in c:
        dh = np.abs((hs_all - c['heading_prior_deg'] + 180) % 360 - 180)
        allowed = dh <= c.get('heading_window_deg', 20.0)
    else:
        allowed = np.ones(len(hs_all), bool)
    tmax = c.get('tilt_search_deg', 5)
    best_t = None
    for tx in np.radians(np.arange(-tmax, tmax + 0.01, 1.0)):
        for ty in np.radians(np.arange(-tmax, tmax + 0.01, 1.0)):
            d = d0 @ correction([tx, ty, 0]).T
            a_, e_ = az_el(d)
            az0_, el0_ = a_, e_
            hs = np.arange(0, 360, 1.0)
            idx = (((az0_[sub][None, :] + hs[:, None]) % 360) / 360 * N_AZ).astype(int) % N_AZ
            cst = np.minimum(np.abs(el0_[sub][None, :] - sky0[idx]), 2.0).mean(1)
            cst = np.where(allowed, cst, np.inf)
            k = int(np.argmin(cst))
            if best_t is None or cst[k] < best_t[0]:
                best_t = (float(cst[k]), float(tx), float(ty), float(hs[k]))
    _, tx0, ty0, h_t = best_t
    d0 = d0 @ correction([tx0, ty0, 0]).T  # from here on the tilt is a small correction to this one
    az0, el0 = az_el(d0)
    # 2. position: a grid around the stop, each with its best heading
    if 'position_m' in c:
        cand = [(0, c['position_m'][0], c['position_m'][1])]
    else:
        rad = c.get('search_m', SEARCH_M)
        step = min(SEARCH_STEP_M, rad / 4)
        g = np.arange(-rad, rad + 1, step)
        cand = [(0, ox, oz) for ox in g for oz in g if math.hypot(ox, oz) <= rad]
    scored = []
    for _, oe, on in cand:
        sky = terrain.skyline(x0 + oe, z0 - on, n_az=N_AZ)
        cst, h, _ = cost_grid(sky)
        scored.append((cst + 0.02 * math.hypot(oe, on) / 100, h, oe, on))
    scored.sort()

    def resid(p):
        oe, on, h, tx, ty = p
        sky = terrain.skyline(x0 + oe, z0 - on, n_az=N_AZ)
        d = d0 @ correction([tx, ty, h]).T
        az, el = az_el(d)
        r = el - np.interp(az, bins, sky, period=360)
        return np.r_[r, 0.02 * math.hypot(oe, on) / 100]  # same weak pull toward the stop

    best = None
    for cst, h, oe, on in scored[:4]:
        lim = c.get('search_m', SEARCH_M) * 1.1
        sol = least_squares(resid, [oe, on, h, 0, 0], loss='soft_l1', f_scale=0.25,
                            x_scale=[20, 20, 0.5, 0.005, 0.005], diff_step=[1e-3, 1e-3, 1e-4, 1e-3, 1e-3],
                            bounds=([-lim, -lim, -np.inf, -0.1, -0.1], [lim, lim, np.inf, 0.1, 0.1]), max_nfev=60)
        val = float(np.mean(np.minimum(np.abs(sol.fun[:-1]), 2.0)))
        if best is None or val < best[0]:
            best = (val, sol.x)
    oe, on, h, tx, ty = best[1].tolist()
    src = 'skyline'
    if 'heading_deg' in c:
        h = c['heading_deg']
        src = 'override'
    if 'tilt' in c:
        tx, ty = c['tilt']
        tx0 = ty0 = 0.0
    r = resid([oe, on, h, tx, ty])[:-1]
    # compose: correction(h, fine tilt) after the coarse tilt -> one rotation; store it as a rotation vector + heading
    Rfull = correction([tx, ty, h]) @ correction([tx0, ty0, 0])
    p = rotation_params(Rfull)
    inl = np.abs(r) < 1.0
    # how distinct the heading is: the best cost at the chosen position more than 10 deg away
    sky = terrain.skyline(x0 + oe, z0 - on, n_az=N_AZ)
    _, _, cst_all = cost_grid(sky)
    hs = np.arange(0, 360, 1.0)
    far = np.minimum(np.abs(hs - h) % 360, 360 - np.abs(hs - h) % 360) > 10
    Rc = correction(p)
    assert np.allclose(Rc, Rfull, atol=1e-6)
    comp = None
    if c.get('component_heading', al.load_config().get('component_heading', False)) and pan.a.get('priors'):
        comp = component_headings(pan, Rc, sky, pts)
    # sun cross-check
    sun = None
    sp = sun_points(pan)
    if sp and pan.a.get('get'):
        ds = np.array([pan.pix_to_world(k, [[x, y]], Rc)[0] * a for k, x, y, a in sp])
        m = ds.sum(0)
        saz, sel_ = az_el(m / np.linalg.norm(m))
        eaz, eel = sun_at(get_hours(pan.a['get']))
        sun = {'frames': [pan.fids[k] for k, *_ in sp], 'photo_az': round(float(saz), 2),
               'photo_el': round(float(sel_), 2), 'expected_az': round(eaz, 2), 'expected_el': round(eel, 2),
               'az_diff': round(float((saz - eaz + 180) % 360 - 180), 2), 'el_diff': round(float(sel_ - eel), 2)}
    tilt_deg = math.degrees(math.hypot(p[0], p[1]))
    ref = None
    Qw = None
    if c.get('refine', True) and pan.a.get('links_used'):
        Qw, ref = refine(pan, Rc, sky, pts,
                         relative=c.get('move_relative_to_part', al.load_config().get('move_relative_to_part', False)))
        # the sun again, from the refined frames
        if sp and pan.a.get('get'):
            ds = np.array([(Qw[k] @ al.bearings(np.array([[x, y]]), pan.intr[k], pan.fs)[0]) * a for k, x, y, a in sp])
            m = ds.sum(0)
            saz, sel_ = az_el(m / np.linalg.norm(m))
            sun.update({'refined_az_diff': round(float((saz - sun['expected_az'] + 180) % 360 - 180), 2),
                        'refined_el_diff': round(float(sel_ - sun['expected_el']), 2)})
    res = {'stop': stop, 'params': p, 'source': src, 'tilt_deg': tilt_deg, 'refine': ref,
           'R_world': [q.tolist() for q in Qw] if Qw is not None else None,
           'offset_m': [oe, on], 'offset_dist_m': math.hypot(oe, on),
           'skyline_points': len(pts), 'inliers': int(inl.sum()),
           'residual_rms_deg': float(np.sqrt((r[inl] ** 2).mean())) if inl.any() else None,
           'residual_median_abs_deg': float(np.median(np.abs(r))),
           'heading_cost': float(cst_all[int(round(h)) % 360]), 'heading_cost_next': float(cst_all[far].min()),
           'heading_next_deg': float(hs[far][np.argmin(cst_all[far])]),
           'sun': sun}
    if comp is not None:
        res['component_heading'] = comp
    with open(os.path.join(WORK, stop, 'orient.json'), 'w') as f:
        json.dump(res, f, indent=1)
    print(f'{stop}: heading {h:.2f} ({src}), tilt {tilt_deg:.2f} deg, position {oe:+.0f} m E {on:+.0f} m N of the stop, '
          f'skyline {inl.sum()}/{len(pts)} pts within 1 deg, rms {res["residual_rms_deg"] or float("nan"):.3f} deg, '
          f'median |r| {res["residual_median_abs_deg"]:.3f}; heading cost {res["heading_cost"]:.3f} vs '
          f'{res["heading_cost_next"]:.3f} at {res["heading_next_deg"]:.0f}; '
          f'sun {sun and (sun["az_diff"], sun["el_diff"])} ({time.time() - t0:.0f} s)', flush=True)
    if comp:
        print(f'  components re-headed on the skyline: {comp}', flush=True)
    if ref:
        print(f'  refined: links median {ref["link_median_deg"]:.3f} deg, skyline median |r| {ref["sky_median_abs_deg"]:.3f} deg, '
              f'{ref["sky_within_1deg"] * 100:.0f}% within 1 deg, largest frame change {max(ref["frame_change_deg"]):.2f} deg, '
              f'rejected {len(ref["rejected"])}: {ref["rejected"]}; '
              f'{"parts turned " + str(ref["part_turn_deg"]) + "; " if ref.get("part_turn_deg") else ""}'
              f'sun {sun and (sun.get("refined_az_diff"), sun.get("refined_el_diff"))}', flush=True)


COMP_SEARCH_DEG = 40.0  # how far a component joined only by a nominal step may turn about the vertical
COMP_MIN_POINTS = 30


def component_headings(pan, Rc, sky, pts):
    """Turn each part of the pan that only a nominal step joins to the rest about the vertical, onto the skyline.

    Where no pair of neighbouring frames matched, the bundle bridges the gap with the pan's
    median step, which can be ten or twenty degrees off where the photographer turned further
    (or less). The joint refinement (refine()) only corrects small errors, so each connected
    part other than the largest is given its own heading offset by a grid search of its
    frames' skyline points against the terrain's skyline at the fitted position, accepted only
    where it fits clearly better than the nominal step. pan.R is updated in place (the
    refinement and the stitch then start from it). Opt-in per mission or pan
    ("component_heading": true). Returns {first frame of the part: [offset deg, cost before, after]}.
    """
    n = len(pan.fids)
    root = list(range(n))

    def rt(a):
        while root[a] != a:
            root[a] = root[root[a]]
            a = root[a]
        return a
    for i, j in pan.a.get('links_used', []):
        root[rt(i)] = rt(j)
    parts = {}
    for k in range(n):
        parts.setdefault(rt(k), []).append(k)
    parts = sorted(parts.values(), key=len, reverse=True)
    bins = (np.arange(len(sky)) + 0.5) * 360 / len(sky)
    ks = np.array([p_[0] for p_ in pts])
    xy = np.array([[p_[1], p_[2]] for p_ in pts])
    out = {}
    for part in parts[1:]:
        sel = np.isin(ks, part)
        if sel.sum() < COMP_MIN_POINTS:
            continue
        d = np.concatenate([pan.pix_to_world(k, xy[sel & (ks == k)], Rc) for k in part if (sel & (ks == k)).any()])
        offs = np.arange(-COMP_SEARCH_DEG, COMP_SEARCH_DEG + 0.01, 0.25)
        cost = []
        for o in offs:
            Rz = Rotation.from_rotvec([0, 0, -math.radians(o)]).as_matrix()
            az, el = az_el(d @ Rz.T)
            cost.append(float(np.minimum(np.abs(el - np.interp(az, bins, sky, period=360)), 2.0).mean()))
        cost = np.array(cost)
        k0 = int(np.argmin(np.abs(offs)))
        kb = int(np.argmin(cost))
        if cost[kb] < 0.7 * cost[k0] and cost[kb] < 0.6:
            o = float(offs[kb])
            Rz = Rotation.from_rotvec([0, 0, -math.radians(o)]).as_matrix()
            for k in part:
                pan.R[k] = Rc.T @ Rz @ Rc @ pan.R[k]
            out[pan.fids[part[0]]] = [round(o, 2), round(float(cost[k0]), 3), round(float(cost[kb]), 3)]
        else:
            out[pan.fids[part[0]]] = [0.0, round(float(cost[k0]), 3), round(float(cost[kb]), 3)]
    return out


def refine(pan, Rc, sky, pts, w_sky=REFINE_SKY_WEIGHT, relative=False):
    """Joint refinement of every frame's rotation in the true frame: feature links and skyline.

    The bundle only knows the frames relative to each other; a link lost to
    glare or featureless ground leaves part of the circle on a nominal step,
    and small errors add up along a chain. Here each frame that shows the sky
    is also held to the terrain's skyline at the fitted position, with the
    links (parallax model, vertical now known) tying the rest. Returns the
    refined camera-to-world rotations and residual summaries.
    """
    with open(os.path.join(WORK, pan.stop, 'matches.json')) as f:
        allm = {(l[0], l[1]): l for l in json.load(f)['links']}
    links = [allm[(i, j)] for i, j in pan.a.get('links_used', [])]
    priors = pan.a.get('priors', [])
    tz = pan.a.get('lever_arm_m', 0.3)
    n = len(pan.fids)
    Q0 = [Rc @ R for R in pan.R]
    rng = np.random.default_rng(13)
    obs = []
    for i, j, pa, pb, _, _ in links:
        pa, pb = np.array(pa), np.array(pb)
        if len(pa) > 60:
            pick = rng.choice(len(pa), 60, replace=False)
            pa, pb = pa[pick], pb[pick]
        obs.append((i, j, al.bearings(pa, pan.intr[i], pan.fs), al.bearings(pb, pan.intr[j], pan.fs)))
    sk = {}
    for k, x, y in pts:
        sk.setdefault(k, []).append((x, y))
    sk = {k: al.bearings(np.array(v), pan.intr[k], pan.fs) for k, v in sk.items()}
    bins = (np.arange(len(sky)) + 0.5) * 360 / len(sky)
    up = np.array([0, 0, 1.0])
    f0 = pan.f(0)
    hold = 3 * (2.0 / f0) / math.radians(1.5)  # a 1.5 deg change costs as much as three points 2 px off

    def rots(x):
        return [Rotation.from_rotvec(x[3 * k:3 * k + 3]).as_matrix() @ Q0[k] for k in range(n)]

    def resid(x):
        Q = rots(x)
        cs = [q[:, 2] * tz for q in Q]
        out = []
        for i, j, bi, bj in obs:
            di = bi @ Q[i].T
            dj = bj @ Q[j].T
            q = np.maximum(0.0, -(di @ up)) / (al.EYE_M + up @ cs[i])
            pred = di + q[:, None] * (cs[i] - cs[j])[None, :]
            pred /= np.linalg.norm(pred, axis=1, keepdims=True)
            out.append((pred - dj).reshape(-1))
        for k, b in sk.items():
            d = b @ Q[k].T
            az, el = az_el(d)
            out.append(w_sky * np.radians(el - np.interp(az, bins, sky, period=360)))
        for i, j, R, w in priors:
            Rij = Q[j].T @ Q[i]
            out.append(w * Rotation.from_matrix(Rij @ np.array(R).T).as_rotvec())
        # keep every frame near its bundle pose unless the data insist (a frame that only
        # shows a little junk skyline must not run off)
        out.append(x * hold)
        return np.concatenate(out)

    from scipy.sparse import lil_matrix
    nres = sum(3 * len(o[2]) for o in obs) + sum(len(b) for b in sk.values()) + 3 * len(priors) + 3 * n
    S = lil_matrix((nres, 3 * n), dtype=np.int8)
    r0 = 0
    for i, j, bi, _ in obs:
        m = 3 * len(bi)
        S[r0:r0 + m, 3 * i:3 * i + 3] = 1
        S[r0:r0 + m, 3 * j:3 * j + 3] = 1
        r0 += m
    for k, b in sk.items():
        S[r0:r0 + len(b), 3 * k:3 * k + 3] = 1
        r0 += len(b)
    for i, j, _, _ in priors:
        S[r0:r0 + 3, 3 * i:3 * i + 3] = 1
        S[r0:r0 + 3, 3 * j:3 * j + 3] = 1
        r0 += 3
    for k in range(n):
        S[r0 + 3 * k:r0 + 3 * k + 3, 3 * k:3 * k + 3] = 1
    sol = least_squares(resid, np.zeros(3 * n), loss='soft_l1', f_scale=2.0 / f0, x_scale='jac',
                        jac_sparsity=S, max_nfev=60)
    Q = rots(sol.x)
    r = resid(sol.x)
    npts = sum(len(o[2]) for o in obs)
    link_deg = np.degrees(np.linalg.norm(r[:3 * npts].reshape(-1, 3), axis=1)) if npts else np.zeros(0)
    sky_deg = np.degrees(r[3 * npts:3 * npts + sum(len(b) for b in sk.values())]) / w_sky
    moved = [float(np.degrees(np.linalg.norm(sol.x[3 * k:3 * k + 3]))) for k in range(n)]
    part_turn = None
    if relative:
        # opt-in ("move_relative_to_part"): a frame's move is measured against the common rotation of
        # its connected part (frames tied by matched links), so a part that the heading fit or a
        # nominal step left a few tens of degrees off, and that the skyline turns into place as a
        # block, is not taken for a bundle error; a frame that moved on its own still is
        root = list(range(n))

        def rt_(a):
            while root[a] != a:
                root[a] = root[root[a]]
                a = root[a]
            return a
        for l in obs:
            root[rt_(l[0])] = rt_(l[1])
        part_turn = {}
        for r_ in set(rt_(k) for k in range(n)):
            ks_ = [k for k in range(n) if rt_(k) == r_]
            G = Rotation.from_matrix([Q[k] @ Q0[k].T for k in ks_]).mean()
            for k in ks_:
                moved[k] = float(np.degrees(np.linalg.norm((G.inv() * Rotation.from_matrix(Q[k] @ Q0[k].T)).as_rotvec())))
            part_turn[pan.fids[ks_[0]]] = round(float(np.degrees(np.linalg.norm(G.as_rotvec()))), 2)
    # per frame: how well its own skyline sits on the terrain's, and how many links hold it
    per_sky = {}
    o_ = 0
    for k, b in sk.items():
        per_sky[k] = (len(b), float(np.median(np.abs(sky_deg[o_:o_ + len(b)]))))
        o_ += len(b)
    nlinks = [sum(1 for l in obs if k in (l[0], l[1])) for k in range(n)]
    # per frame: median residual of the matched points that tie it to its neighbours
    per_link = [[] for _ in range(n)]
    o_ = 0
    for i, j, bi, _ in obs:
        rr = link_deg[o_:o_ + len(bi)]
        per_link[i].append(rr)
        per_link[j].append(rr)
        o_ += len(bi)
    link_med = [float(np.median(np.concatenate(v))) if v else None for v in per_link]
    # frames whose place comes from a nominal step (no matched neighbour across that gap):
    # every frame of the smaller side of each such gap, unless its own skyline vouches for it
    nominal = set()
    for i, j, _, _ in priors:
        comp = list(range(n))

        def rt(a):
            while comp[a] != a:
                comp[a] = comp[comp[a]]
                a = comp[a]
            return a
        for l in obs:
            comp[rt(l[0])] = rt(l[1])
        for a, b, _, _ in priors:
            if (a, b) != (i, j):
                comp[rt(a)] = rt(b)
        side_i = [k for k in range(n) if rt(k) == rt(i)]
        side_j = [k for k in range(n) if rt(k) == rt(j)]
        if rt(i) != rt(j):
            nominal.update(side_i if len(side_i) <= len(side_j) else side_j)
    reject = {}
    for k in range(n):
        cnt, med = per_sky.get(k, (0, None))
        well_linked = nlinks[k] >= 1 and link_med[k] is not None and link_med[k] <= FRAME_LINK_KEEP_DEG
        if cnt >= 30 and med > FRAME_SKY_MAX_DEG and not (well_linked and med <= FRAME_SKY_LINKED_MAX_DEG):
            reject[pan.fids[k]] = f'its skyline sits {med:.1f} deg off the terrain'
        elif moved[k] > FRAME_MOVE_MAX_DEG:
            reject[pan.fids[k]] = f'the joint fit moved it {moved[k]:.1f} deg from the bundle'
        elif cnt < 30 and link_med[k] is not None and link_med[k] > FRAME_LINK_MAX_DEG:
            reject[pan.fids[k]] = f'no skyline to check it and its links disagree ({link_med[k]:.2f} deg)'
        elif cnt < 30 and nlinks[k] == 0:
            reject[pan.fids[k]] = 'neither skyline nor matched neighbours'
        elif cnt < 30 and k in nominal:
            reject[pan.fids[k]] = 'placed only by the nominal step between frames, and no skyline to check it'
    return Q, {'link_rms_deg': float(np.sqrt((link_deg ** 2).mean())) if npts else None,
               'link_median_deg': float(np.median(link_deg)) if npts else None,
               'sky_median_abs_deg': float(np.median(np.abs(sky_deg))) if len(sky_deg) else None,
               'sky_within_1deg': float((np.abs(sky_deg) < 1).mean()) if len(sky_deg) else None,
               'frame_change_deg': [round(m, 3) for m in moved],
               **({'part_turn_deg': part_turn} if part_turn is not None else {}),
               'frame_sky': {pan.fids[k]: [v[0], round(v[1], 3)] for k, v in per_sky.items()},
               'frame_link_median_deg': {pan.fids[k]: (None if v is None else round(v, 3)) for k, v in enumerate(link_med)},
               'rejected': reject}


# ---------------------------------------------------------------- stitch

def footprint(pan, k, Rc, step=8):
    """Row range and (possibly wrapping) column range of a frame on the canvas."""
    rows = np.arange(step // 2, H, step)
    cols = np.arange(step // 2, W, step)
    d = eq_dirs(rows, cols)
    x, y, ok = pan.world_to_pix(k, d, Rc)
    it = pan.intr[k]
    hw = 2 * it['cx']
    hh = 2 * it['cy']
    inside = ok & (x >= -step * 4) & (x < hw + step * 4) & (y >= -step * 4) & (y < hh + step * 4)
    if not inside.any():
        return None
    r = np.where(inside.any(1))[0]
    r0, r1 = max(0, rows[r[0]] - step), min(H, rows[r[-1]] + step + 1)
    cset = np.where(inside.any(0))[0]
    # circular: the largest gap of unused columns is outside
    cc = np.sort(cols[cset])
    gaps = np.diff(np.r_[cc, cc[0] + W])
    g = int(np.argmax(gaps))
    c0 = cc[(g + 1) % len(cc)] - step
    c1 = cc[g] + step + 1
    if c1 <= c0:
        c1 += W
    return r0, r1, c0, c1


def frame_image(fid):
    im = Image.open(os.path.join(al.HR, fid + 'HR.jpg'))
    return np.asarray(im.convert('RGB'), np.float32) / 255.0


def project(pan, k, img, Rc, fp, out_w=W, out_h=H, scale=1.0):
    """Frame k resampled onto canvas rows r0:r1, columns c0:c1 (mod out_w). Returns rgb, valid, x, y (HR px)."""
    r0, r1, c0, c1 = fp
    rows = np.arange(r0, r1)
    cols = np.arange(c0, c1) % out_w
    d = eq_dirs(rows, cols, out_w, out_h).astype(np.float64)
    x, y, ok = pan.world_to_pix(k, d, Rc)
    hh, ww = img.shape[:2]
    mx = (x * scale).astype(np.float32)
    my = (y * scale).astype(np.float32)
    rgb = cv2.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    b = 0.035 * ww
    valid = ok & (mx >= b) & (mx < ww - b) & (my >= b) & (my < hh - b)
    return rgb, valid, x, y


def frame_weight(pan, k, x, y, valid):
    it = pan.intr[k]
    ww, hh = 2 * it['cx'], 2 * it['cy']
    b = 0.035 * ww
    edge = np.minimum(np.minimum(x - b, ww - b - x), np.minimum(y - b, hh - b - y))
    r2 = ((x - it['cx']) ** 2 + (y - it['cy']) ** 2) / (it['cx'] ** 2 + it['cy'] ** 2)
    w = ps.smoothstep(0.0, 260.0, edge) * (1.0 - 0.6 * ps.smoothstep(0.5, 1.0, r2))
    return np.where(valid, w, 0.0).astype(np.float32), r2.astype(np.float32)


def frame_priority(pan, k, x, y, valid):
    """Which frame wins a pixel: the one that sees it farthest from its own edges (no plateau, no ties)."""
    it = pan.intr[k]
    ww, hh = 2 * it['cx'], 2 * it['cy']
    b = 0.035 * ww
    edge = np.minimum(np.minimum(x - b, ww - b - x), np.minimum(y - b, hh - b - y)) / (0.5 * ww - b)
    r2 = ((x - it['cx']) ** 2 + (y - it['cy']) ** 2) / (it['cx'] ** 2 + it['cy'] ** 2)
    return np.where(valid, np.clip(edge, 0, 1) * (1.0 - 0.3 * r2) + 1e-3, 0.0).astype(np.float32)


def flat_bands(img):
    """Where the headless render left flat grey patches (no texture at all; CLAUDE.md, headless near-plane note)."""
    g = img.mean(-1)
    lap = np.abs(cv2.Laplacian(cv2.GaussianBlur(g * 255, (0, 0), 1.0), cv2.CV_32F))
    e = cv2.blur(lap, (15, 15))
    flat = (e < 1.2) & (g > 0.06)
    # the bands are in the lower half of the cube's side faces; near the horizon distant smooth
    # ground is just as featureless, and patching it from the higher eye ghosts it
    el = 90.0 - (np.arange(g.shape[0]) + 0.5) / g.shape[0] * 180.0
    flat &= (el < -10.0)[:, None]
    flat = cv2.morphologyEx(flat.astype(np.uint8), cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    return cv2.dilate(flat, np.ones((21, 21), np.uint8)).astype(np.float32)


def load_fill(stop, bw):
    img = np.asarray(Image.open(os.path.join(RENDER, f'{stop}_e145.jpg')).convert('RGB').resize((W, H), Image.BICUBIC),
                     np.float32) / 255
    hi = np.asarray(Image.open(os.path.join(RENDER, f'{stop}_e350.jpg')).convert('RGB').resize((W, H), Image.BICUBIC),
                    np.float32) / 255
    mask = np.asarray(Image.open(os.path.join(RENDER, f'{stop}_e145_mask.png')).convert('L').resize((W, H), Image.BILINEAR),
                      np.float32) / 255
    fl = flat_bands(img)
    fl = cv2.GaussianBlur(fl, (0, 0), 6)[..., None]
    fill = img * (1 - fl) + hi * fl
    if bw:
        fill = np.repeat(fill.mean(-1, keepdims=True), 3, -1)
    return fill, mask, float(fl.mean())


RESID_MAX = 0.12  # largest local brightness correction carried from the photos into the fill
RESID_FADE_DEG = 5.0  # it fades out this far from the photos


def match_fill_ground(fill, ground, photo, cover, resid_max=RESID_MAX, resid_fade_deg=RESID_FADE_DEG):
    """The render matched to the photos (the ground part of tools/pano_stitch.py match_fill; the sky is black).

    A global mean/contrast match over the ground both show, then the remaining low-frequency
    difference carried a little way into the gaps. Unlike the Mars version the carried
    difference is smoothed wide, clamped and faded out with distance from the photos: next to a
    long shadowed rim in the photos it otherwise drew dark streaks across the whole gap.
    resid_max / resid_fade_deg (per pan, default RESID_MAX / RESID_FADE_DEG): a larger clamp on
    brightening and a longer fade carry the photos' bright down-sun ground (the opposition surge, which the render
    does not have) further into the render below them instead of ending it at a hard edge.
    """
    Hh, Ww = cover.shape
    el = (0.5 - (np.arange(Hh) + 0.5) / Hh) * 180.0
    gb = ps.box_blur(ground, max(2, Ww // 240), True)
    sure = cover > 0.98
    g_fill = fill
    sel = sure & (gb > 0.995) & (el > -35.0)[:, None]
    if sel.sum() >= 4000:
        p_, r_ = photo[sel], fill[sel]
        gain = np.clip(p_.std(0) / np.maximum(r_.std(0), 1e-3), 0.6, 1.7)
        g_fill = (fill - r_.mean(0)) * gain + p_.mean(0)
    S = 16
    hs, ws = Hh // S, Ww // S
    m = (sure & (gb > 0.995)).astype(np.float32)
    wlo = m[:hs * S, :ws * S].reshape(hs, S, ws, S).mean((1, 3))
    vlo = ((photo - g_fill) * m[..., None])[:hs * S, :ws * S].reshape(hs, S, ws, S, 3).mean((1, 3))
    vlo = vlo / np.maximum(wlo, 1e-6)[..., None]
    wlo = (wlo > 0.25).astype(np.float32)
    if wlo.sum() > 0:
        f = ps.box_blur(ps.push_pull(vlo * wlo[..., None], wlo), 4)
        f = np.clip(f, -RESID_MAX, resid_max)  # a larger clamp only brightens: dark rover shadows must not spread
        d = cv2.distanceTransform((wlo < 0.5).astype(np.uint8), cv2.DIST_L2, 5)  # blocks from the photos
        f = f * np.exp(-d / (resid_fade_deg * hs / 180.0))[..., None]
        g_fill = g_fill + np.asarray(
            [np.asarray(Image.fromarray(f[..., k].astype(np.float32)).resize((Ww, Hh), Image.BICUBIC)) for k in range(3)]
        ).transpose(1, 2, 0)
    return np.clip(g_fill, 0, 1)


PHOTO_SKY_MAX_RAISE_DEG = 3.0
PHOTO_SKY_MAX_LOWER_DEG = 0.0  # lowering it cut black notches into shaded massif slopes
PHOTO_SKY_MAX_GAP = 150  # columns: a longer stretch without a photo skyline keeps the render's (per pan: sky_max_gap_cols)


def photo_skyline(lum, cover, sky_r, el_rows, hz, max_gap=PHOTO_SKY_MAX_GAP):
    """Per canvas column, the elevation where the stitched photos' ground meets their black sky.

    Searched from PHOTO_SKY_MAX_RAISE_DEG above the render's skyline (or the top of the photos,
    if lower) down to PHOTO_SKY_MAX_LOWER_DEG below it: the topmost row from which the blurred brightness stays above halfway
    between the sky's glare level `hz` and the ground just below the window. A gap of
    up to `max_gap` columns between found columns is interpolated; other columns keep the render's
    skyline (returned as -90).
    """
    Hh, Ww = lum.shape
    b = cv2.GaussianBlur(lum, (0, 0), 2.0)
    px_deg = Hh / 180.0
    out = np.full(Ww, -90.0)
    r_sky = np.clip(((90.0 - sky_r) * px_deg).astype(int), 0, Hh - 1)
    top = np.clip(r_sky - int(PHOTO_SKY_MAX_RAISE_DEG * px_deg), 0, Hh - 1)
    for c_ in range(Ww):
        r1 = min(Hh - 1, r_sky[c_] + int(PHOTO_SKY_MAX_LOWER_DEG * px_deg))
        r0 = top[c_]
        g = b[r1 + int(0.8 * px_deg):r1 + int(3 * px_deg), c_]
        if cover[r1, c_] < 0.5 or g.size == 0:
            continue
        cov = np.nonzero(cover[r0:r1 + 1, c_] >= 0.5)[0]
        r0 = r0 + int(cov[0])  # the window starts where the photos do (a frame's top edge)
        # halfway between the sky's glare level and the ground just below
        haze = float(hz[r0, c_])
        ground = float(np.median(g))
        if ground - haze < 0.08:
            continue
        thr = haze + 0.5 * (ground - haze)
        col = b[r0:r1 + 1, c_] > thr
        # topmost row from which the rest of the window down to the render skyline is ground
        run = np.flip(np.cumprod(np.flip(col)))
        idx = np.argmax(run > 0) if run.any() else None
        if idx is None or not run[idx] or idx < 0.5 * px_deg:
            continue  # bright up to the top of the window: glare, not a skyline
        out[c_] = el_rows[r0 + idx]
    # a column where no boundary was found between two that have one (glare, a frame edge)
    # takes their interpolation rather than dropping back to the game's skyline
    okc = out > -89.0
    if okc.any() and not okc.all():
        idx = np.nonzero(okc)[0]
        xs = np.r_[idx - Ww, idx, idx + Ww]
        ys = np.r_[out[idx], out[idx], out[idx]]
        interp = np.interp(np.arange(Ww), xs, ys)
        # distance to the nearest found column, circularly
        pos = np.sort(xs)
        cols_ = np.arange(Ww)
        j = np.clip(np.searchsorted(pos, cols_), 1, len(pos) - 1)
        near = np.minimum(np.abs(cols_ - pos[j - 1]), np.abs(pos[j] - cols_))
        fillable = (~okc) & (near <= max_gap)
        out[fillable] = interp[fillable]
    # one noisy column must not punch a spike into the sky
    from scipy.ndimage import median_filter
    out = median_filter(out, size=15, mode='wrap')
    return out, int((out > sky_r + 0.3).sum()), int(((out < sky_r - 0.3) & (out > -89)).sum())


def stitch(stop, c, preview=None):
    t0 = time.time()
    pan = Pan(stop)
    Rc = pan.use_orient()
    bw = pan.a['film'] != 'colour'
    fill, ground, band_frac = load_fill(stop, bw)
    # the skyline where the photographer stood (the orient fit), one value per canvas column
    with open(os.path.join(WORK, stop, 'orient.json')) as f:
        off = json.load(f)['offset_m']
    x0, z0 = stop_xz(stop)
    sky_r = Terrain().skyline(x0 + off[0], z0 - off[1], n_az=W)

    # 1. project every frame (full canvas resolution, kept in memory) + low-res samples for the photometric solves
    frames = []
    low = []
    veils = []
    lrows_all = np.arange(LOW_H)
    with open(os.path.join(WORK, stop, 'orient.json')) as f:
        ori = json.load(f)
    skip = set(c.get('exclude', [])) | set((ori.get('refine') or {}).get('rejected', {}))
    dropped_glare = []
    for k, fid in enumerate(pan.fids):
        fp = None if fid in skip else footprint(pan, k, Rc)
        if fp is None:
            low.append(None)
            frames.append(None)
            continue
        img = frame_image(fid)
        # veiling glare (up-sun frames): the darkest parts of the frame are lifted off black.
        # Take the lift off, and let such a frame give way wherever another one covers
        hh_, ww_ = img.shape[:2]
        core = img[int(0.05 * hh_):int(0.95 * hh_):4, int(0.05 * ww_):int(0.95 * ww_):4].reshape(-1, 3)
        # per channel: the glare of an up-sun frame is tinted (blue on the colour magazines)
        veil_c = np.percentile(core, 1.0, axis=0).astype(np.float32)
        veil = float(veil_c.mean())
        if veil > 0.03:
            img = np.clip((img - veil_c) / (1 - veil_c), 0, 1)
        trust = float(np.clip(1.0 - (veil - 0.04) / 0.12, 0.05, 1.0))
        veils.append(round(veil, 3))
        if veil > float(c.get('veil_drop', VEIL_DROP)):
            # shot into the sun: a grey wash with the ground barely showing through, and in a
            # flat block above the true skyline; the fill (the game's own view) reads better
            dropped_glare.append(fid)
            low.append(None)
            frames.append(None)
            continue
        rgb, valid, x, y = project(pan, k, img, Rc, fp)
        w, r2 = frame_weight(pan, k, x, y, valid)
        frames.append({'fp': fp, 'rgb': rgb, 'w': w, 'pri': frame_priority(pan, k, x, y, valid) * trust, 'veil': veil})
        # low-res: the same projection on the LOW canvas from a reduced image
        r0, r1, c0, c1 = fp
        lfp = (r0 * LOW_H // H, min(LOW_H, r1 * LOW_H // H + 1), c0 * LOW_W // W, c1 * LOW_W // W + 1)
        small = cv2.resize(img, (img.shape[1] // 4, img.shape[0] // 4), interpolation=cv2.INTER_AREA)
        lrgb, lvalid, lx, ly = project(pan, k, small, Rc, lfp, LOW_W, LOW_H, scale=0.25)
        lw, lr2 = frame_weight(pan, k, lx, ly, lvalid)
        low.append({'rows': lrows_all[lfp[0]:lfp[1]], 'cols': np.arange(lfp[2], lfp[3]) % LOW_W,
                    'rgb': lrgb, 'ok': lvalid & (lw > 0.05), 'r2': lr2})
    used = sum(f is not None for f in frames)
    # colour cast per scan: every scan was colour-balanced on its own, and up-sun frames carry a
    # tinted glare. The regolith is a near-neutral grey everywhere, so each frame's median
    # chromaticity over its ground is brought to the pan's median
    casts = []
    if not bw:
        chroma = []
        for lo in low:
            if lo is None:
                chroma.append(None)
                continue
            px = lo['rgb'][lo['ok']]
            lum = px.mean(-1)
            px = px[(lum > 0.08) & (lum < 0.9)]
            chroma.append(np.median(px / np.maximum(px.mean(-1, keepdims=True), 1e-3), 0) if len(px) > 200 else None)
        ok_c = [c_ for c_ in chroma if c_ is not None]
        if ok_c:
            target = np.median(ok_c, 0)
            for k, c_ in enumerate(chroma):
                if c_ is None:
                    continue
                m = np.clip(target / c_, 0.8, 1.25).astype(np.float32)
                casts.append(np.round(m, 3).tolist())
                frames[k]['rgb'] = frames[k]['rgb'] * m
                low[k]['rgb'] = low[k]['rgb'] * m
            # what heavy glare leaves after the veil is taken off is a colour wash, not the
            # scene's colour: those frames take the pan's median colour on their own brightness
            for k, fr in enumerate(frames):
                if fr is None:
                    continue
                t = float(ps.smoothstep(0.04, 0.15, fr['veil']))
                if pan.fids[k] in c.get('grey_frames', []):
                    t = 1.0  # a scan with a colour gradient across it (fogged film edge, flare)
                if t > 0:
                    for arr in (fr['rgb'], low[k]['rgb']):
                        grey = arr.mean(-1, keepdims=True) * target.astype(np.float32)
                        arr *= (1 - t)
                        arr += t * grey
    gains, (k1, k2) = ps.solve_gains(low)
    # The scans were each levelled on their own, and the overlaps bring back the scene's real
    # range: down-sun ground (the opposition surge) comes out 2-3x brighter than up-sun ground,
    # more than a display shows. Apply part of the gain spread and let the seam levelling and
    # the wide low-band cross-fade absorb the rest as gentle gradients.
    gains = gains * float(c.get('gain_strength', os.environ.get('PANO_GAIN', GAIN_STRENGTH)))
    # gauge: keep the mosaic as bright as the scans themselves are on average (the solve's
    # own gauge, median gain 1, can push the down-sun frames well past white)
    raw_l, cor_l = [], []
    for lo, c_ in zip(low, gains):
        if lo is None:
            continue
        l_ = lo['rgb'].mean(-1)[lo['ok']]
        r2_ = lo['r2'][lo['ok']]
        raw_l.append(l_)
        cor_l.append(l_ * np.minimum(np.exp(c_ - (k1 * r2_ + k2 * r2_ ** 2)), 4.0))
    if raw_l:
        gains = gains + math.log(np.median(np.concatenate(raw_l)) / max(np.median(np.concatenate(cor_l)), 1e-3))
    levels = ps.level_seams(low, gains, k1, k2)
    print(f'  veiling glare per frame: {veils}; dropped for glare: {dropped_glare}', flush=True)
    print(f'  {used} frames projected, gains {np.round(np.exp(gains), 2).tolist()}, vignette k1 {k1:.3f} k2 {k2:.3f} '
          f'({time.time() - t0:.0f} s)', flush=True)

    # 2. photometric correction per frame, then two-band blend
    wmax = np.zeros((H, W), np.float32)
    for k, fr in enumerate(frames):
        if fr is None:
            continue
        r0, r1, c0, c1 = fr['fp']
        cols = np.arange(c0, c1) % W
        lo = low[k]
        # r2 at full res for the vignette: recompute from the projection
        rows = np.arange(r0, r1)
        d = eq_dirs(rows, cols).astype(np.float64)
        x, y, ok = pan.world_to_pix(k, d, Rc)
        it = pan.intr[k]
        r2 = ((x - it['cx']) ** 2 + (y - it['cy']) ** 2) / (it['cx'] ** 2 + it['cy'] ** 2)
        g = np.minimum(np.exp(gains[k] - (k1 * r2 + k2 * r2 * r2)), 4.0).astype(np.float32)
        rgb = fr['rgb'] * g[..., None]
        lev = cv2.resize(levels[k], (c1 - c0, r1 - r0), interpolation=cv2.INTER_LINEAR)
        rgb = rgb + lev
        fr['rgb'] = rgb
        sub = wmax[np.ix_(np.arange(r0, r1), cols)]
        wmax[np.ix_(np.arange(r0, r1), cols)] = np.maximum(sub, fr['pri'])
    # classic two-band blend: each pixel's detail comes from the frame that sees it most
    # centrally (a sharp winner mask), the low frequencies from the same masks blurred wide,
    # so a moving astronaut or the near-ground parallax ghosts only close to a seam
    # where overlapping frames disagree (someone moved between them), the low band too is taken
    # from one frame only, so a walking astronaut is not drawn twice, half transparent
    s1 = np.zeros((H, W), np.float32)
    s2 = np.zeros((H, W), np.float32)
    cnt = np.zeros((H, W), np.float32)
    for fr in frames:
        if fr is None:
            continue
        r0, r1, c0, c1 = fr['fp']
        ix = np.ix_(np.arange(r0, r1), np.arange(c0, c1) % W)
        valid = (fr['w'] > 0.02).astype(np.float32)
        den = cv2.GaussianBlur(valid, (0, 0), BAND_SIGMA) + 1e-6
        fr['lo'] = cv2.GaussianBlur(fr['rgb'] * valid[..., None], (0, 0), BAND_SIGMA) / den[..., None]
        l_ = fr['lo'].mean(-1)
        s1[ix] += l_ * valid
        s2[ix] += l_ * l_ * valid
        cnt[ix] += valid
    mean = s1 / np.maximum(cnt, 1)
    var = np.maximum(s2 / np.maximum(cnt, 1) - mean * mean, 0)
    moved = (np.sqrt(var) > 0.035 + 0.04 * mean) & (cnt >= 2)
    moved = cv2.morphologyEx(moved.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    moved = cv2.dilate(moved, np.ones((2 * int(LOW_SIGMA * 2) + 1,) * 2, np.uint8)).astype(np.float32)
    moved = cv2.GaussianBlur(moved, (0, 0), 8)
    del s1, s2, cnt, mean, var
    acc_lo = np.zeros((H, W, 3), np.float32)
    acc_hi = np.zeros((H, W, 3), np.float32)
    w_lo = np.zeros((H, W), np.float32)
    w_hi = np.zeros((H, W), np.float32)
    w_all = np.zeros((H, W), np.float32)
    for fr in frames:
        if fr is None:
            continue
        r0, r1, c0, c1 = fr['fp']
        ix = np.ix_(np.arange(r0, r1), np.arange(c0, c1) % W)
        w = fr['w']
        rgb = fr['rgb']
        valid = (w > 0).astype(np.float32)
        win = ((fr['pri'] >= wmax[ix]) & (w > 0)).astype(np.float32)
        wh = cv2.GaussianBlur(win, (0, 0), 1.5) * valid
        wl = cv2.GaussianBlur(win, (0, 0), LOW_SIGMA) * valid * np.minimum(w * 8, 1)
        mv = moved[ix]
        wl = wl * (1 - mv) + wh * mv
        lo = fr['lo']
        hi = rgb - lo
        acc_lo[ix] += lo * wl[..., None]
        w_lo[ix] += wl
        acc_hi[ix] += hi * wh[..., None]
        w_hi[ix] += wh
        w_all[ix] += w
        fr['rgb'] = fr['lo'] = None
    photo = acc_lo / np.maximum(w_lo, 1e-6)[..., None] + acc_hi / np.maximum(w_hi, 1e-6)[..., None]
    cover = np.clip(w_all * 3.0, 0, 1)
    # photo -> fill: fade over FEATHER_DEG inside the photos' outline, so a frame that differs from
    # the render (the bright halo round the photographer's shadow, a sunlit slope) does not end
    # in a hard-edged rectangle
    inside = (w_all > 0.02).astype(np.uint8)
    dist = cv2.distanceTransform(cv2.copyMakeBorder(inside, 0, 0, W // 8, W // 8, cv2.BORDER_WRAP), cv2.DIST_L2, 5)
    dist = dist[:, W // 8:W // 8 + W]
    cover = cover * ps.smoothstep(0.0, FEATHER_DEG * H / 180.0, dist).astype(np.float32)
    del inside, dist
    if os.environ.get('PANO_DEBUG'):
        dbg = os.path.join(WORK, stop, 'debug')
        os.makedirs(dbg, exist_ok=True)
        Image.fromarray((np.clip(photo, 0, 1) * 255).astype(np.uint8)).save(os.path.join(dbg, 'blend.jpg'), quality=90)
        Image.fromarray((moved * 255).astype(np.uint8)).save(os.path.join(dbg, 'moved.png'))
        Image.fromarray((np.clip(wmax, 0, 1) * 255).astype(np.uint8)).save(os.path.join(dbg, 'wmax.png'))
    del acc_lo, acc_hi, frames
    print(f'  blended ({time.time() - t0:.0f} s)', flush=True)

    # 3. black sky: above the render's horizon subtract the sky's haze/flare level;
    # what stands against the sky (astronaut, rover, LM) is brighter than it and stays
    el_rows = 90.0 - (np.arange(H) + 0.5) / H * 180.0
    lum = photo.mean(-1)
    # where the photos show the skyline higher or lower than the game's terrain does (a nearby
    # rim or a massif a degree or two off in the DTM), the black-sky cut follows the photos' own
    # sky boundary (photo_skyline, below, once the sky's glare level is known)
    above = el_rows[:, None] - sky_r[None, :]  # deg above the render's horizon
    skyish = (above > 0.6) & (cover > 0.5)
    S = 8
    hs, wsz = H // S, W // S
    lum_s = cv2.resize(lum, (wsz, hs), interpolation=cv2.INTER_AREA)
    sk_s = cv2.resize(skyish.astype(np.float32), (wsz, hs), interpolation=cv2.INTER_AREA) > 0.99
    # haze: a low local quantile of the sky (erosion), smoothed and diffused into the rest
    haze = cv2.erode(lum_s, np.ones((9, 9), np.uint8))
    hz = ps.push_pull(np.where(sk_s, haze, 0)[..., None].astype(np.float32), sk_s.astype(np.float32))[..., 0]
    hz = ps.box_blur(hz, 6)
    hz = cv2.resize(hz, (W, H), interpolation=cv2.INTER_LINEAR)
    sky_p, raised, lowered = photo_skyline(lum, cover, sky_r, el_rows, hz,
                                           int(c.get('sky_max_gap_cols', PHOTO_SKY_MAX_GAP)))
    found_sky = sky_p > -89.0
    sky_r = np.where(found_sky, sky_p, sky_r)
    print(f"  photo skyline above the terrain's in {raised}, below it in {lowered} of {W} columns", flush=True)
    above = el_rows[:, None] - sky_r[None, :]
    ramp = ps.smoothstep(0.2, 1.2, above)
    obj = np.clip((lum - hz) / np.maximum(1 - hz, 0.2), 0, 1)
    # objects: clearly brighter than the haze and connected to the ground below (full resolution)
    seed = ((lum - hz > 0.45) & (cover > 0.3)).astype(np.uint8)  # glow and flare around bright suits stay below this
    n, lab = cv2.connectedComponents(seed, connectivity=8)
    touch = np.unique(lab[(above < 0.3) & (seed > 0)])
    keep = np.isin(lab, touch[touch > 0]).astype(np.uint8)
    del lab
    keep = cv2.GaussianBlur(cv2.dilate(keep, np.ones((3, 3), np.uint8)).astype(np.float32), (0, 0), 1.2)
    keep = np.clip(keep, 0, 1)
    sky_val = photo * (obj / np.maximum(lum, 1e-3))[..., None] * keep[..., None]
    photo = photo * (1 - ramp[..., None]) + sky_val * ramp[..., None]
    # the photo's cover above the horizon: only where an object is (the rest becomes the black sky)
    sky_cover = cover * (1 - ramp * (1 - keep))
    print(f'  sky ({time.time() - t0:.0f} s)', flush=True)

    # 4. colour: B&W stays grey; the fill matched to the photos
    if bw:
        photo = np.repeat(photo.mean(-1, keepdims=True), 3, -1)
    photo = np.clip(ps.soft_knee(np.clip(photo, 0, None), 0.85), 0, 1)
    # match_fill wants the render's ground mask; the black sky is not matched (it is black)
    gmask = (ground > 0.5).astype(np.float32)
    # where the photos put the skyline below the game's, the render's ground above it is sky too
    gmask *= 1.0 - ps.smoothstep(0.1, 0.6, above).astype(np.float32) * found_sky[None, :]
    fill_m = match_fill_ground(fill, gmask, photo, np.clip(cover * (above < 0.6), 0, 1),
                               float(c.get('resid_max', RESID_MAX)), float(c.get('resid_fade_deg', RESID_FADE_DEG)))
    fill_m = fill_m * gmask[..., None]  # sky: black
    if os.environ.get("PANO_DEBUG"):
        Image.fromarray((np.clip(fill_m, 0, 1) * 255).astype(np.uint8)).save(os.path.join(WORK, stop, "debug", "fill_m.jpg"), quality=90)
        Image.fromarray((np.clip(fill, 0, 1) * 255).astype(np.uint8)).save(os.path.join(WORK, stop, "debug", "fill.jpg"), quality=90)
    if bw:
        fill_m = np.repeat(fill_m.mean(-1, keepdims=True), 3, -1)
    k = sky_cover[..., None]
    out = photo * k + fill_m * (1 - k)
    rng = np.random.default_rng(abs(hash(stop)) % (2 ** 32))
    out += rng.normal(0, 0.006, out.shape[:2]).astype(np.float32)[..., None] * (1 - k) * gmask[..., None]
    img = Image.fromarray((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8))
    if bw:
        img = img.convert('L').convert('RGB')
    os.makedirs(os.path.join(WORK, stop), exist_ok=True)
    img.resize((2048, 1024), Image.LANCZOS).save(os.path.join(WORK, stop, 'preview.jpg'), quality=88)
    Image.fromarray((np.clip(photo * k, 0, 1) * 255).astype(np.uint8)).resize((2048, 1024), Image.LANCZOS).save(
        os.path.join(WORK, stop, 'preview_photos.jpg'), quality=85)
    img.save(os.path.join(WORK, stop, 'full.jpg'), quality=92)
    if preview:
        os.makedirs(preview, exist_ok=True)
        img.resize((2048, 1024), Image.LANCZOS).save(os.path.join(preview, f'{stop}.jpg'), quality=88)
    # coverage and the opening view: the photos' mean direction
    az = (np.arange(W) + 0.5) / W * 2 * np.pi
    elr = np.radians(el_rows)
    wgt = cover * np.cos(elr)[:, None]
    look_az = math.degrees(math.atan2((wgt * np.sin(az)[None]).sum(), (wgt * np.cos(az)[None]).sum())) % 360
    info = {'frames': used, 'dropped_for_glare': dropped_glare, 'coverage': round(float(wgt.sum() / np.cos(elr).sum() / W), 3),
            'lookAz': round(look_az, 1), 'band_patch_frac': round(band_frac, 4)}
    with open(os.path.join(WORK, stop, 'stitch.json'), 'w') as f:
        json.dump(info, f, indent=1)
    print(f'  {stop}: coverage {info["coverage"]}, preview work/{MISSION_ID}/pano/{stop}/preview.jpg ({time.time() - t0:.0f} s)',
          flush=True)
    return img, info


def publish(stop, c, img, info, pan):
    os.makedirs(OUT, exist_ok=True)
    img.crop((0, 0, W // 2, H)).save(os.path.join(OUT, f'{stop}_e.webp'), quality=80, method=4)
    img.crop((W // 2, 0, W, H)).save(os.path.join(OUT, f'{stop}_w.webp'), quality=80, method=4)
    idx_path = os.path.join(MISSION, 'data', 'panos.json')
    with open(idx_path) as f:
        idx = json.load(f)
    st = stops()[stop]
    who = pan.a.get('photographer')
    film = 'colour' if pan.a['film'] == 'colour' else 'black-and-white'
    title = c.get('caption') or (f"{who.split()[-1] if who else 'Crew'}'s {film} panorama, "
                                 f"{info['frames']} frames on magazine {pan.a['magazine']}")
    idx[stop] = {'sol': st['sol'], 'frames': info['frames'], 'coverage': info['coverage'],
                 'lookAz': c.get('look_az', info['lookAz']), 'yaw': None, 'lmst': '',
                 'title': title}
    with open(idx_path, 'w') as f:
        json.dump(dict(sorted(idx.items())), f, separators=(',', ':'))


def cmd_stitch(only, preview):
    for stop, c in cfg().items():
        if c.get('skip') or (only and stop not in only):
            continue
        if not os.path.exists(os.path.join(WORK, stop, 'orient.json')):
            print(f'{stop}: run orient first')
            continue
        print(f'{stop}:', flush=True)
        img, info = stitch(stop, c, preview)
        if c.get('publish'):
            publish(stop, c, img, info, Pan(stop))
            print(f'  published {stop}', flush=True)


def main():
    mission, argv = al.mission_from_argv(sys.argv, ('plan', 'orient', 'stitch'))
    set_mission(mission)
    sys.argv = argv
    if len(sys.argv) < 2 or sys.argv[1] not in ('plan', 'orient', 'stitch'):
        print(__doc__)
        sys.exit(1)
    opt = lambda n, d=None: sys.argv[sys.argv.index(n) + 1] if n in sys.argv else d  # noqa: E731
    only = opt('--only')
    only = set(only.split(',')) if only else None
    cmd = sys.argv[1]
    if cmd == 'plan':
        cmd_plan(only)
    elif cmd == 'orient':
        cmd_orient(only)
    else:
        cmd_stitch(only, opt('--preview'))


set_mission(al.DEFAULT_MISSION)

if __name__ == '__main__':
    main()
