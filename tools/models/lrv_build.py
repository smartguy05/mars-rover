# blender -b --factory-startup --python lrv_build.py -- <full|light> [--blend out.blend]
"""Builds the Apollo Lunar Roving Vehicle (game axes: forward -Z, +X right, +Y up, origin on the ground
between the wheels) and exports a GLB. Node tree:
  lrv > body (+ opt_* nodes), mount_{FL,FR,RL,RR} > steer_XX (fender, fenderext_XX, drive) > wheel_XX.
Everything in this file is in GAME coordinates; lrv_lib.py maps to Blender and back through the glTF exporter.
"""
import sys, os, math, json
sys.path.insert(0, os.path.dirname(__file__))
import numpy as np
import bpy
import lrv_lib as L
from lrv_lib import *

args = sys.argv[sys.argv.index('--') + 1:]
LOD = args[0]
FULL = LOD == 'full'
OUTDIR = os.path.join(os.path.dirname(__file__), '..', '..', 'work', 'models', 'lrv')
K = 1.0 if FULL else 0.4          # segment scale
def S(n, lo=3):
    return max(lo, int(round(n * K)))

R_W = 0.41; HALF_TRACK = 0.915; HALF_BASE = 1.145; RAIL_X = 0.55
V = lambda *a: np.array(a, float)

bpy.ops.wm.read_factory_settings(use_empty=True)

# ------------------------------------------------------------------ materials
def make_mat(name, metal, rough, tex=None, alpha=False, scale=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Metallic'].default_value = metal
    b.inputs['Roughness'].default_value = rough
    col = nt.nodes.new('ShaderNodeVertexColor'); col.layer_name = 'Col'
    last = col.outputs['Color']
    if tex:
        t = nt.nodes.new('ShaderNodeTexImage')
        t.image = bpy.data.images.load(os.path.join(OUTDIR, 'tex', tex)); t.image.name = tex
        t.image.colorspace_settings.name = 'sRGB'
        t.extension = 'REPEAT'
        mix = nt.nodes.new('ShaderNodeMix'); mix.data_type = 'RGBA'; mix.blend_type = 'MULTIPLY'
        mix.inputs['Factor'].default_value = 1.0
        nt.links.new(col.outputs['Color'], mix.inputs['A'])
        nt.links.new(t.outputs['Color'], mix.inputs['B'])
        last = mix.outputs['Result']
        if alpha:
            nt.links.new(t.outputs['Alpha'], b.inputs['Alpha'])
    nt.links.new(last, b.inputs['Base Color'])
    m.use_backface_culling = False
    return m

MATS = {
    'frame': make_mat('frame', 0.25, 0.55),
    'cloth': make_mat('cloth', 0.0, 0.92),
    'fender': make_mat('fender', 0.0, 0.45),
    'foil': make_mat('foil', 0.75, 0.32),
    'mesh': make_mat('mesh', 0.05, 0.55, 'weave.png', alpha=True),
    'panel': make_mat('panel', 0.15, 0.5, 'panels.png'),
}

# ------------------------------------------------------------------ colours (linear)
C_AL = lin((178, 180, 182)); C_AL_D = lin((120, 122, 125)); C_BLK = lin((38, 38, 40))
C_CLOTH = lin((214, 212, 206)); C_BAG = lin((200, 192, 170)); C_WEB = lin((220, 214, 196)); C_BELT = lin((178, 138, 78))
C_FEND = lin((198, 96, 62)); C_GOLD = lin((198, 138, 66)); C_TI = lin((118, 122, 128)); C_WIRE = lin((196, 198, 200))
C_CABLE = lin((225, 224, 218)); C_PAPER = lin((236, 232, 222)); C_TAPE = lin((150, 148, 146)); C_HUB = lin((200, 200, 196))

# ------------------------------------------------------------------ helpers
def pillow(center, size, e=0.32, nu=24, nv=14, seed=1, wrinkle=0.0, wscale=0.12, R=None):
    a, b, c = [s / 2 for s in size]
    nu = S(nu, 8); nv = S(nv, 6)
    def f(x): return np.sign(x) * abs(x) ** e
    def fn(u, v):
        th = 2 * math.pi * u; ph = math.pi * (v - 0.5) * 0.9999
        return (a * f(math.cos(ph) * math.cos(th)), b * f(math.sin(ph)), c * f(math.cos(ph) * math.sin(th)))
    m = grid_surface(fn, nu, nv, closed_u=True, smooth=True)
    if wrinkle > 0: noise_displace(m, wrinkle, wscale, seed)
    return m.xf(R, center)

def strap(pts, w, thick=0.004, up=(0, 1, 0)):
    """Flat webbing strap along a polyline; width w across `up`-ish direction."""
    P = np.asarray(pts, float); n = len(P); Vv = []
    for i in range(n):
        t = P[min(i + 1, n - 1)] - P[max(i - 1, 0)]; t /= np.linalg.norm(t)
        side = np.cross(t, np.asarray(up, float)); side /= np.linalg.norm(side)
        nrm = np.cross(side, t)
        for s_, k_ in ((-1, 1), (1, 1), (1, -1), (-1, -1)):
            Vv.append(P[i] + side * w / 2 * s_ + nrm * thick / 2 * k_)
    F = []
    for i in range(n - 1):
        for j in range(4):
            j2 = (j + 1) % 4
            F.append((i * 4 + j, i * 4 + j2, (i + 1) * 4 + j2, (i + 1) * 4 + j))
    F.append((0, 3, 2, 1)); F.append(((n - 1) * 4, (n - 1) * 4 + 1, (n - 1) * 4 + 2, (n - 1) * 4 + 3))
    return Mesh(Vv, F, False)

def corrugated(x0, x1, z0, z1, y, n, h, thick=0.0):
    """Ribbed floor panel: sawtooth section in X extruded along Z."""
    xs = np.linspace(x0, x1, 2 * n + 1)
    rows = [(x, y + (h if i % 2 else 0)) for i, x in enumerate(xs)]
    Vv = []; F = []
    for (x, yy) in rows: Vv.append((x, yy, z0)); Vv.append((x, yy, z1))
    for i in range(len(rows) - 1):
        a = 2 * i; F.append((a, a + 1, a + 3, a + 2))
    return Mesh(Vv, F, False)

def arc_strip(R_, a0, a1, prof, seg, x_off=0.0, dz=0.0):
    """Surface around the X axis: angle from top (0), + toward rear; cross-section prof = [(x, dr)]."""
    prof = list(prof)
    def fn(u, v):
        a = a0 + (a1 - a0) * u
        x, dr = prof[min(int(round(v * (len(prof) - 1))), len(prof) - 1)]
        r = R_ + dr
        return (x + x_off, r * math.cos(a), r * math.sin(a) + dz)
    return grid_surface(fn, seg + 1, len(prof), closed_u=False, smooth=True)

def cable(pts, r=0.006, seg=5):
    return polytube(pts, r, S(seg, 3))

# ------------------------------------------------------------------ nodes
lrv = node('lrv', (0, 0, 0))
body = node('body', (0, 0, 0), lrv)
B = Batch(body, 'body')
GEOM_LOG = []

# ====================================================================== CHASSIS
def chassis():
    # side rails: aluminium box beams with lightening holes read as pale/dark squares (vertex tint)
    for sx in (-RAIL_X, RAIL_X):
        B.add('frame', box(V(sx, 0.40, 0), V(0.05, 0.075, 2.90)), C_AL, 'rail', dust=0.55)
        B.add('frame', tube(V(sx, 0.56, -0.05), V(sx, 0.56, 0.62), 0.018, S(8)), C_AL, 'rail_upper', dust=0.4)
        for z in (0.0, 0.62):
            B.add('frame', tube(V(sx, 0.40, z), V(sx, 0.56, z), 0.016, S(6)), C_AL, 'post', dust=0.4)
        if FULL:  # diamond lightening holes along the beam's outer face, drawn as dark squares
            for k in range(14):
                z = -1.28 + k * 0.2
                if abs(z + 0.6) < 0.08 or abs(z - 0.62) < 0.08: continue
                B.add('frame', box(V(sx + math.copysign(0.0255, sx), 0.40, z), V(0.004, 0.04, 0.07)), C_BLK, 'hole', dust=0.2)
    # cross members, hinges between forward / centre / aft sections (z = -0.6, 0.62)
    for z in (-1.45, 1.45):
        B.add('frame', tube(V(-RAIL_X, 0.40, z), V(RAIL_X, 0.40, z), 0.02, S(8)), C_AL, 'cross', dust=0.5)
    for z in (-0.6, 0.62):
        B.add('frame', tube(V(-RAIL_X - 0.03, 0.40, z), V(RAIL_X + 0.03, 0.40, z), 0.024, S(10)), C_AL_D, 'hinge', dust=0.5)
        for sx in (-1, 1):
            B.add('frame', rbox(V(sx * (RAIL_X + 0.0), 0.43, z), V(0.07, 0.06, 0.09), 0.01), C_AL_D, 'hinge_bracket', dust=0.5)
    # floors: ribbed plates
    B.add('frame', corrugated(-0.54, 0.54, -0.55, 0.60, 0.425, S(14, 6), 0.012), C_AL, 'floor_centre', dust=0.7)
    B.add('frame', corrugated(-0.54, 0.54, 0.66, 1.44, 0.455, S(14, 6), 0.012), C_AL, 'floor_aft', dust=0.7)
    B.add('frame', corrugated(-0.54, 0.54, -1.44, -0.65, 0.40, S(14, 6), 0.012), C_AL, 'floor_fwd', dust=0.7)
    B.add('frame', box(V(0, 0.419, 0.03), V(1.06, 0.01, 1.16)), C_AL_D, 'floor_base', dust=0.8)
    # footrest: plate tilted toward the seats (kept: y .5, z -.54, tilt .75), frame, toe straps
    ft = rotx(0.75)
    B.add('frame', box(V(0, 0.5, -0.54), V(1.22, 0.012, 0.22), ft), C_AL, 'footrest', dust=0.6)
    for sx in (-0.62, 0.62):
        B.add('frame', box(V(sx, 0.5, -0.54), V(0.03, 0.03, 0.24), ft), C_AL_D, 'footrest_edge', dust=0.6)
        B.add('frame', tube(V(sx, 0.40, -0.64), V(sx, 0.58, -0.64), 0.013, S(6)), C_AL, 'footrest_leg', dust=0.6)
    B.add('frame', tube(V(-0.62, 0.41, -0.66), V(0.62, 0.41, -0.66), 0.014, S(8)), C_AL, 'footrest_top', dust=0.6)
    for sx in (-0.33, 0.33):  # toe holds: webbing loops in front of the toes
        for dx in (-0.07, 0.07): B.add('cloth', box(V(sx + dx, 0.49, -0.69), V(0.006, 0.14, 0.04)), C_BELT, 'toehold', dust=0.3)
        B.add('cloth', box(V(sx, 0.56, -0.69), V(0.146, 0.006, 0.04)), C_BELT, 'toehold', dust=0.3)
    # outboard handholds beside each seat
    for sx in (-0.60, 0.60):
        pts = [V(sx, 0.42, -0.32), V(sx, 0.7, -0.22), V(sx, 0.78, -0.17), V(sx, 0.785, -0.10), V(sx, 0.785, 0.1), V(sx, 0.78, 0.17), V(sx, 0.7, 0.24), V(sx, 0.42, 0.30)]
        B.add('frame', polytube(pts, 0.014, S(8)), np.minimum(C_AL * 1.3, 1.0), 'handhold', dust=0.12)
    # steering motor / actuator boxes at the front and rear rail ends, tie-rod anchors
    for sx in (-1, 1):
        for sz in (-1, 1):
            B.add('frame', rbox(V(sx * 0.50, 0.50, sz * 1.26), V(0.14, 0.12, 0.16), 0.015), C_AL_D, 'steer_motor', dust=0.55)
    # forward and rear bulkhead brackets
    B.add('frame', box(V(0, 0.46, -1.455), V(1.06, 0.06, 0.04)), C_AL_D, 'front_bumper', dust=0.6)

# ====================================================================== FORWARD: batteries, mirrors, LCRU, antennas, TV
def forward():
    # two battery bays under beta-cloth dust covers, a smaller signal-processing bay between them
    cz = -1.03
    for sx, wid in ((-0.255, 0.50), (0.255, 0.50)):
        B.add('frame', box(V(sx, 0.485, cz), V(wid - 0.02, 0.09, 0.74)), C_AL_D, 'battery_box', dust=0.8)
        B.add('cloth', pillow(V(sx, 0.585, cz), V(wid, 0.2, 0.76), 0.22, seed=int(sx * 10) + 5, wrinkle=0.012), C_CLOTH, 'dust_cover', dust=0.85, dust_top=1.0, seed=7)
        # radiator mirror panel on top: pale frame with the dark mirror grid
        yt = 0.685
        B.add('frame', box(V(sx, yt, cz + 0.02), V(0.42, 0.006, 0.60), rotx(0.035)), C_AL, 'mirror_frame', dust=0.7)
        B.add('panel', plane(V(sx, yt + 0.0045, cz + 0.02), V(1, 0, 0), V(0, math.sin(0.035), math.cos(0.035)), 0.40, 0.58, (0.5, 0.5, 1.0, 1.0)), (1, 1, 1), 'mirror', dust=0.45, dust_top=1.2)
        # hinge and front latch
        B.add('frame', tube(V(sx - 0.2, 0.675, cz + 0.37), V(sx + 0.2, 0.675, cz + 0.37), 0.008, S(5)), C_AL, 'cover_hinge', dust=0.5)
        B.add('frame', rbox(V(sx, 0.62, cz - 0.39), V(0.05, 0.04, 0.02), 0.006), C_AL_D, 'latch', dust=0.5)
    B.add('cloth', pillow(V(0, 0.56, cz), V(0.2, 0.17, 0.7), 0.25, seed=2, wrinkle=0.008), C_CLOTH, 'dust_cover_mid', dust=0.85, dust_top=1.0, seed=9)
    # LCRU: foil-wrapped box at the front with its radiator lid (closed, tilted up toward the front)
    lc = V(0, 0.66, -1.53)
    B.add('frame', box(lc + V(0, -0.115, 0.0), V(0.54, 0.05, 0.38)), C_AL_D, 'lcru_base', dust=0.6)
    B.add('cloth', pillow(lc, V(0.56, 0.20, 0.40), 0.18, seed=3, wrinkle=0.006, wscale=0.05), lin((226, 224, 216)), 'lcru_cloth', dust=0.45, dust_top=1.0, seed=2)
    B.add('frame', box(lc + V(0, 0.101, 0), V(0.50, 0.006, 0.34)), C_AL, 'lcru_lid_frame', dust=0.4)
    B.add('panel', plane(lc + V(0, 0.106, 0), V(1, 0, 0), V(0, 0, 1), 0.46, 0.30, (0.52, 0.52, 0.98, 0.98)), (1, 1, 1), 'lcru_mirror', dust=0.25)
    B.add('frame', tube(lc + V(-0.24, 0.1, 0.2), lc + V(0.24, 0.1, 0.2), 0.008, S(5)), C_AL, 'lcru_hinge')
    for sx in (-0.2, 0.2):
        B.add('frame', tube(V(sx, 0.45, -1.4), V(sx, 0.56, -1.5), 0.016, S(6)), C_AL, 'lcru_strut', dust=0.55)
    # --- high-gain umbrella antenna: mast, gimbal, ribbed gold mesh dish, feed
    hx = -0.31
    B.add('frame', tube(V(hx, 0.47, -1.46), V(hx, 1.58, -1.46), 0.018, S(8)), C_AL, 'hga_mast', dust=0.55, dust_top=1.5)
    for y0 in (0.9, 1.25):
        B.add('frame', rbox(V(hx, y0, -1.46), V(0.05, 0.035, 0.05), 0.008), C_AL_D, 'hga_clamp', dust=0.4)
    B.add('frame', tube(V(hx - 0.04, 1.00, -1.46), V(hx + 0.12, 1.00, -1.46), 0.011, S(5)), C_AL, 'hga_brace')
    hub = V(hx, 1.62, -1.46)
    B.add('frame', rbox(hub, V(0.07, 0.07, 0.07), 0.012), C_AL_D, 'hga_gimbal', dust=0.2)
    axis = V(-0.30, 0.68, -0.67); axis /= np.linalg.norm(axis)    # boresight: up, forward-left (guess)
    Rq = rot_to(axis)
    rd = 0.405; f_ = 0.28
    nr = S(10, 5); nth = S(24, 12)
    def dish(u, v):
        th = 2 * math.pi * u; r = rd * v
        return (r * math.cos(th), r * r / (4 * f_), r * math.sin(th))
    d = grid_surface(dish, nth, nr, closed_u=True, smooth=True, uvscale=(rd * 2 * math.pi / 0.03, rd / 0.03))
    d.xf(Rq, hub + axis * 0.07)
    B.add('mesh', d, lin((226, 200, 150)), 'hga_dish')
    for k in range(S(12, 6)):
        a = 2 * math.pi * k / S(12, 6)
        pts = []
        for i in range(S(6, 3) + 1):
            r = rd * i / S(6, 3)
            pts.append(V(r * math.cos(a), r * r / (4 * f_) + 0.004, r * math.sin(a)))
        B.add('frame', polytube(np.array(pts) @ Rq.T + hub + axis * 0.07, 0.0042, 4, caps=False), C_AL, 'hga_rib', dust=0.1)
    B.add('frame', tube(hub + axis * 0.07, hub + axis * (0.07 + f_), 0.007, S(5)), C_AL, 'hga_feed_boom')
    B.add('frame', sphere(hub + axis * (0.07 + f_), 0.022, S(8)), C_AL_D, 'hga_feed')
    rim = []
    for i in range(S(24, 12)):
        a = 2 * math.pi * i / S(24, 12)
        rim.append(V(rd * math.cos(a), rd * rd / (4 * f_), rd * math.sin(a)) @ Rq.T + hub + axis * 0.07)
    B.add('frame', polytube(rim, 0.0045, 4, closed=True), C_AL, 'hga_rim', dust=0.1)
    # --- low-gain antenna: thin mast with helix
    lx = 0.31
    B.add('frame', tube(V(lx, 0.47, -1.46), V(lx, 1.55, -1.46), 0.011, S(6)), C_AL, 'lga_mast', dust=0.5, dust_top=1.5)
    B.add('frame', helix(V(lx, 1.12, -1.46), (0, 1, 0), 0.03, 0.45, 9, 0.0035, 4, S(8, 5)), C_AL, 'lga_helix')
    B.add('frame', tube(V(lx, 1.55, -1.46), V(lx, 1.62, -1.46), 0.006, S(4)), C_AL, 'lga_tip')
    # --- TV camera (GCTA): pedestal, pan/tilt head, camera in gold blanket, lens and sunshade
    tc = V(0, 1.27, -1.33)
    B.add('foil', tube(V(0, 0.69, -1.30), V(0, 1.12, -1.32), 0.026, S(10)), C_GOLD, 'tv_mast', dust=0.1)
    B.add('frame', tube(V(0, 0.45, -1.28), V(0, 0.7, -1.30), 0.03, S(8)), C_AL_D, 'tv_base', dust=0.5)
    B.add('frame', rbox(V(0, 1.14, -1.32), V(0.13, 0.08, 0.13), 0.015), C_AL_D, 'tv_head', dust=0.15)
    B.add('foil', pillow(tc, V(0.19, 0.16, 0.34), 0.18, seed=5, wrinkle=0.006, wscale=0.04), C_GOLD, 'tv_body', dust=0.1)
    B.add('frame', tube(V(0, 1.27, -1.50), V(0, 1.27, -1.60), 0.05, S(14), 0.056), C_BLK, 'tv_lens')
    # --- cables
    B.add('frame', cable([V(hx, 0.9, -1.44), V(-0.2, 0.95, -1.3), V(-0.1, 1.05, -1.25), V(0.0, 1.12, -1.31)], 0.006), C_CABLE, 'cable_hga', dust=0.1)
    B.add('frame', cable([V(0.31, 0.6, -1.43), V(0.2, 0.75, -1.3), V(0.1, 1.1, -1.28)], 0.006), C_CABLE, 'cable_lga', dust=0.1)
    B.add('frame', cable([V(0.05, 0.95, -1.4), V(0.2, 0.9, -1.2), V(0.4, 0.8, -1.0), V(0.5, 0.62, -0.75)], 0.007), C_CABLE, 'cable_side', dust=0.15)

# ====================================================================== CENTRE: console, hand controller, seats
def centre():
    # console: post, tilted face with the painted gauges, hood
    c = V(0, 1.0, -0.66); Rc = rotx(-0.55)
    B.add('frame', tube(V(0, 0.43, -0.62), V(0, 0.9, -0.64), 0.03, S(8)), C_AL, 'console_post', dust=0.5)
    B.add('cloth', rbox(c, V(0.46, 0.32, 0.08), 0.02, Rc, smooth=True), C_CLOTH, 'console_body', dust=0.2)
    B.add('panel', plane(c + Rc @ V(0, 0, 0.0415), Rc @ V(1, 0, 0), Rc @ V(0, 1, 0), 0.41, 0.265, (0.0, 0.676, 0.5, 1.0)), (1, 1, 1), 'console_face', dust=0.15, dust_top=1.3)
    B.add('frame', box(c + Rc @ V(0, 0.185, 0.02), V(0.46, 0.012, 0.11), Rc), C_AL, 'console_hood', dust=0.2)
    B.add('frame', tube(c + Rc @ V(0.17, 0.19, 0.03), c + Rc @ V(0.17, 0.25, 0.04), 0.004, 4), C_AL, 'sun_compass')
    B.add('frame', sphere(c + Rc @ V(0.17, 0.255, 0.04), 0.012, 6), C_AL_D, 'sun_compass_ball')
    # hand controller (T-handle) on its post: boot, housing, grip, crossbar
    hx, hz = 0.0, -0.22
    B.add('frame', tube(V(hx, 0.43, hz), V(hx, 0.80, hz), 0.024, S(8)), C_AL_D, 'ctl_post', dust=0.3)
    boot = lathe([(0.03, 0.0), (0.04, 0.015), (0.03, 0.03), (0.04, 0.045), (0.03, 0.06), (0.04, 0.075), (0.025, 0.09)], S(12, 6), (0, 1, 0), V(hx, 0.76, hz))
    B.add('cloth', boot, C_BLK * 1.5, 'ctl_boot')
    B.add('frame', rbox(V(hx, 0.88, hz), V(0.08, 0.07, 0.09), 0.012), C_AL_D, 'ctl_head', dust=0.15)
    B.add('frame', tube(V(hx, 0.9, hz), V(hx, 0.975, hz), 0.016, S(8)), lin((84, 84, 86)), 'ctl_grip', dust=0.1)
    B.add('frame', tube(V(hx - 0.06, 0.985, hz), V(hx + 0.06, 0.985, hz), 0.014, S(8)), lin((84, 84, 86)), 'ctl_t', dust=0.1)
    for s_ in (-1, 1): B.add('frame', sphere(V(hx + s_ * 0.062, 0.985, hz), 0.016, S(8)), C_BLK, 'ctl_tcap')
    B.add('frame', box(V(hx, 0.875, hz - 0.065), V(0.02, 0.03, 0.045)), C_AL, 'ctl_brake')
    # armrest between the seats
    B.add('frame', tube(V(0, 0.43, 0.30), V(0, 0.82, 0.22), 0.016, S(6)), C_AL, 'arm_post', dust=0.4)
    B.add('cloth', pillow(V(0, 0.855, 0.05), V(0.08, 0.05, 0.42), 0.3, seed=8), C_CLOTH, 'armrest', dust=0.3)
    # seats
    for sx in (-0.33, 0.33):
        y = 0.71; z0 = -0.12; z1 = 0.39; w = 0.24
        cs = [V(sx - w, y, z0), V(sx + w, y, z0), V(sx + w, y, z1), V(sx - w, y, z1)]
        for i in range(4): B.add('frame', tube(cs[i], cs[(i + 1) % 4], 0.0135, S(7)), C_AL, 'seat_frame', dust=0.45)
        for p in cs: B.add('frame', tube(p, V(p[0], 0.43, p[2]), 0.012, S(6)), C_AL, 'seat_leg', dust=0.5)
        # back: uprights leaning back, top and mid rails
        up0 = [V(sx - w, y, z1), V(sx + w, y, z1)]
        up1 = [V(sx - w, 0.88, z1 + 0.06), V(sx + w, 0.88, z1 + 0.06)]
        for a_, b_ in zip(up0, up1): B.add('frame', tube(a_, b_, 0.0135, S(7)), C_AL, 'seat_back_up', dust=0.45)
        B.add('frame', tube(up1[0], up1[1], 0.0135, S(7)), C_AL, 'seat_back_top', dust=0.45)
        # strut from the back's top to the seat frame side (folding back stay)
        for sd in (-1, 1): B.add('frame', tube(V(sx + sd * w, 0.88, z1 + 0.06), V(sx + sd * w, 0.52, z1 + 0.12), 0.01, S(5)), C_AL, 'seat_stay', dust=0.5)
        # webbing: pan = strips across x; back = three horizontal bands + two vertical
        npn = 6
        for k in range(npn):
            zz = z0 + 0.03 + k * (z1 - z0 - 0.06) / (npn - 1)
            B.add('cloth', box(V(sx, y - 0.007 - 0.016 * max(0.0, zz), zz), V(2 * w - 0.012, 0.003, 0.068)), C_WEB, 'web_pan', dust=0.35)
        for k in range(3):
            t = 0.15 + 0.35 * k
            P0 = (up0[0] * (1 - t) + up1[0] * t + up0[1] * (1 - t) * 0 ) if False else None
            yy = y + (0.88 - y) * t; zz = z1 + 0.06 * t
            B.add('cloth', box(V(sx, yy, zz + 0.002), V(2 * w - 0.012, 0.05, 0.004), rotx(0.37)), C_WEB, 'web_back', dust=0.35)
        for dx in (-0.12, 0.12):
            B.add('cloth', box(V(sx + dx, (y + 0.88) / 2, z1 + 0.032), V(0.05, 0.17, 0.004), rotx(0.37)), C_WEB, 'web_back_v', dust=0.35)
        # lap belt over the thighs (crew thigh top at y~1.03 at z=-0.2): strap with a buckle, tan
        yb = 1.05
        B.add('cloth', strap([V(sx - 0.2, yb - 0.004, -0.32), V(sx - 0.1, yb, -0.32), V(sx - 0.02, yb + 0.002, -0.32)], 0.04, 0.006), C_BELT, 'belt_l', dust=0.3)
        B.add('cloth', strap([V(sx + 0.2, yb - 0.004, -0.32), V(sx + 0.1, yb, -0.32), V(sx + 0.02, yb + 0.002, -0.32)], 0.04, 0.006), C_BELT, 'belt_r', dust=0.3)
        B.add('frame', rbox(V(sx, yb + 0.008, -0.32), V(0.05, 0.012, 0.05), 0.004), C_AL, 'buckle')
    # stowage bags under the seats
    B.add('cloth', pillow(V(0, 0.54, 0.12), V(0.92, 0.17, 0.34), 0.2, seed=6, wrinkle=0.01), C_BAG, 'seat_bag', dust=0.7, seed=4)

# ====================================================================== AFT: tool carrier (gate), pallet
def aft():
    zc = 1.5
    # tubular tool carrier frame with perforated plates
    fx = 0.43
    for sx in (-fx, fx):
        B.add('frame', tube(V(sx, 0.47, zc), V(sx, 1.12, zc), 0.016, S(6)), C_AL, 'gate_up', dust=0.5)
    B.add('frame', tube(V(-fx, 1.12, zc), V(fx, 1.12, zc), 0.016, S(6)), C_AL, 'gate_top', dust=0.5)
    B.add('frame', tube(V(-fx, 0.80, zc), V(fx, 0.80, zc), 0.012, S(6)), C_AL, 'gate_mid', dust=0.5)
    B.add('frame', tube(V(-fx, 0.50, zc), V(fx, 0.50, zc), 0.014, S(6)), C_AL, 'gate_low', dust=0.6)
    for sx in (-fx, fx):  # side braces
        B.add('frame', tube(V(sx, 0.5, zc), V(sx, 0.85, zc - 0.42), 0.011, S(5)), C_AL, 'gate_brace', dust=0.5)
    # perforated plates (alpha grating) and the aft deck
    B.add('mesh', plane(V(0, 0.64, zc + 0.012), V(1, 0, 0), V(0, 1, 0), 0.80, 0.26, (0, 0, 14, 5)), C_AL * 1.2, 'gate_plate', dust=0.5)
    B.add('frame', box(V(0, 0.47, zc - 0.1), V(0.84, 0.012, 0.2)), C_AL, 'gate_deck', dust=0.7)
    # core tubes in a rack
    for k in range(4):
        x = -0.34 + k * 0.045
        B.add('frame', tube(V(x, 0.52, zc - 0.07), V(x, 1.02, zc - 0.07), 0.018, S(8)), C_AL, 'core_tube', dust=0.4)
        B.add('frame', tube(V(x, 1.02, zc - 0.07), V(x, 1.045, zc - 0.07), 0.012, S(6)), C_AL_D, 'core_cap')
    B.add('frame', box(V(-0.26, 0.98, zc - 0.07), V(0.2, 0.02, 0.04)), C_AL_D, 'core_rack')
    # tools standing up behind the gate: rake, rake, tongs, scoop, hammer, gnomon
    tl = [(-0.27, 1.43, 'rake'), (-0.11, 1.46, 'rake'), (0.05, 1.30, 'tongs'), (0.19, 1.40, 'scoop'), (0.31, 1.24, 'hammer')]
    for x, top, kind in tl:
        B.add('frame', tube(V(x, 0.52, zc + 0.045), V(x, top, zc + 0.055), 0.012, S(6)), C_AL, f'tool_{kind}', dust=0.35)
        if kind == 'rake':
            for k in range(S(7, 4)):
                a = (k / (S(7, 4) - 1) - 0.5) * 1.1
                B.add('frame', tube(V(x, top, zc + 0.055), V(x + math.sin(a) * 0.13, top + math.cos(a) * 0.13, zc + 0.055), 0.0035, 4), C_AL, 'tine')
        elif kind == 'scoop':
            B.add('frame', box(V(x, top + 0.04, zc + 0.065), V(0.09, 0.08, 0.025), rotx(0.3)), C_AL, 'scoop_bowl', dust=0.4)
        elif kind == 'tongs':
            for s_ in (-1, 1): B.add('frame', tube(V(x, top, zc + 0.055), V(x + s_ * 0.025, top + 0.09, zc + 0.055), 0.006, 4), C_AL, 'tong')
        else:
            B.add('frame', box(V(x, top + 0.02, zc + 0.055), V(0.11, 0.045, 0.045)), C_AL_D, 'hammer_head', dust=0.3)
    # gnomon: staff with ball on the left side
    B.add('frame', tube(V(-0.40, 0.5, zc + 0.08), V(-0.40, 1.3, zc + 0.08), 0.009, S(6)), C_AL, 'gnomon', dust=0.3)
    B.add('frame', sphere(V(-0.40, 1.32, zc + 0.08), 0.022, S(8)), C_AL_D, 'gnomon_ball')
    # sample collection bags hanging on the back, bag dispenser boxes
    B.add('cloth', pillow(V(-0.2, 0.92, zc + 0.085), V(0.18, 0.22, 0.08), 0.25, seed=11, wrinkle=0.01), C_BAG, 'sample_bag', dust=0.5, seed=5)
    B.add('cloth', pillow(V(0.2, 0.92, zc + 0.085), V(0.18, 0.22, 0.08), 0.25, seed=12, wrinkle=0.01), C_BAG, 'sample_bag', dust=0.5, seed=6)
    B.add('cloth', pillow(V(0.0, 0.68, zc + 0.085), V(0.26, 0.13, 0.08), 0.25, seed=13, wrinkle=0.01), C_BAG, 'sample_bag', dust=0.6, seed=7)
    # aft rail electronics: a drive controller box on the deck's left side, cables
    B.add('frame', rbox(V(-0.28, 0.54, 1.02), V(0.30, 0.14, 0.26), 0.015), C_AL_D, 'aft_box', dust=0.6)
    B.add('frame', cable([V(-0.28, 0.60, 1.14), V(-0.1, 0.6, 1.3), V(0.1, 0.55, 1.44)], 0.006), C_CABLE, 'cable_aft', dust=0.5)

# ====================================================================== options (separate named nodes)
def opt_nodes():
    # TV camera sunshade: on in AS16-116-18718, gone in AS16-116-18719 (a few frames later)
    n = node('opt_tv_sunshade', (0, 0, 0), body)
    ob = Batch(n, 'opt_tv_sunshade')
    ob.add('frame', box(V(0, 1.375, -1.45), V(0.23, 0.008, 0.30), rotx(0.12)), C_BLK, 'tv_sunshade', dust=0.1)
    ob.add('frame', box(V(0, 1.375, -1.45), V(0.04, 0.03, 0.12)), C_AL_D, 'tv_shade_post')
    ob.build(MATS)
    # Apollo 17: SEP receiver (aft right) with loop antennas; traverse gravimeter (aft left)
    n = node('opt_sep', (0, 0, 0), body)
    ob = Batch(n, 'opt_sep')
    ob.add('cloth', pillow(V(0.30, 0.575, 1.08), V(0.36, 0.20, 0.30), 0.22, seed=21, wrinkle=0.008), C_CLOTH, 'sep_box', dust=0.7)
    ob.add('panel', plane(V(0.30, 0.68, 1.08), V(1, 0, 0), V(0, 0, 1), 0.30, 0.26, (0.5, 0.5, 1, 1)), (1, 1, 1), 'sep_mirror', dust=0.5)
    ob.add('frame', tube(V(0.30, 0.67, 1.08), V(0.30, 0.95, 1.08), 0.01, S(5)), C_AL, 'sep_mast', dust=0.3)
    for ang in (0.6, -0.45):
        pts = [V(0.30 + 0.2 * math.cos(t) * math.cos(ang), 1.15 + 0.2 * math.sin(t), 1.08 + 0.2 * math.cos(t) * math.sin(ang)) for t in np.linspace(0, 2 * math.pi, S(28, 12), endpoint=False)]
        ob.add('frame', polytube(pts, 0.007, 4, closed=True), C_BLK * 1.4, 'sep_loop')
    ob.build(MATS)
    n = node('opt_gravimeter', (0, 0, 0), body)
    ob = Batch(n, 'opt_gravimeter')
    ob.add('cloth', pillow(V(-0.30, 0.64, 1.06), V(0.32, 0.30, 0.32), 0.2, seed=22, wrinkle=0.008), C_CLOTH, 'grav_box', dust=0.7)
    ob.add('panel', plane(V(-0.30, 0.795, 1.06), V(1, 0, 0), V(0, 0, 1), 0.27, 0.27, (0.5, 0.5, 1, 1)), (1, 1, 1), 'grav_mirror', dust=0.5)
    ob.build(MATS)

# ====================================================================== corners
def fender_main(seg):
    prof = [(-0.205, -0.095), (-0.2, -0.055), (-0.185, -0.02), (-0.15, -0.002), (-0.07, 0.004), (0, 0.006), (0.07, 0.004), (0.15, -0.002), (0.185, -0.02), (0.2, -0.055), (0.205, -0.095)]
    return arc_strip(0.468, -1.22, 0.95, prof, seg)

def fender_ext(seg):
    prof = [(-0.175, -0.075), (-0.17, -0.04), (-0.155, -0.012), (-0.1, 0.0), (0, 0.003), (0.1, 0.0), (0.155, -0.012), (0.17, -0.04), (0.175, -0.075)]
    return arc_strip(0.478, 0.9, 1.88, prof, seg)

def corner(name, sx, sz):
    hub = V(sx * HALF_TRACK, R_W, sz * HALF_BASE)
    mount = node(f'mount_{name}', hub, lrv)
    steer = node(f'steer_{name}', hub, mount)
    wheel = node(f'wheel_{name}', hub, steer)
    s = sx   # outboard direction along x
    # ---------------- wheel (local, hub at origin)
    W = Batch(wheel, f'wheel_{name}')
    half = 0.115
    prof = [(0.215, 0.098), (0.235, 0.106), (0.265, 0.112), (0.285, 0.115), (0.32, 0.118), (0.355, 0.116), (0.385, 0.106), (0.402, 0.086), (0.409, 0.05), (0.41, 0.0)]
    full_prof = [(r, -h) for r, h in prof] + [(r, h) for r, h in reversed(prof[:-1])]
    full_prof = sorted(full_prof, key=lambda p: p[1])
    if not FULL: full_prof = full_prof[::2] + ([full_prof[-1]] if len(full_prof) % 2 == 0 else [])
    nseg = S(64, 40)
    t = lathe([(r, h) for r, h in full_prof], nseg, (1, 0, 0), (0, 0, 0))
    # UVs: u around (tile 0.024 m), v along profile arc
    pr = np.array(full_prof); arc = np.concatenate([[0], np.cumsum(np.hypot(np.diff(pr[:, 0]), np.diff(pr[:, 1])))])
    nv = len(full_prof); uvs = []
    for i in range(nv):
        for j in range(nseg):
            uvs.append((j / nseg * (2 * math.pi * 0.41 / 0.024), arc[i] / 0.024))
    t.UV = np.array(uvs)
    W.add('mesh', t, lin((214, 222, 234)), 'tyre', dust=0.25, dust_top=0.85, patchy=0.35)
    # chevrons: titanium V-strips on the tread, ~50 % coverage; pitch 2pi/n, arms from centre line to the shoulders
    n_ch = S(32, 12)
    def rad_at(h):
        return float(np.interp(h, pr[:, 1], pr[:, 0])) + 0.0035
    for k in range(n_ch):
        phi0 = 2 * math.pi * k / n_ch
        for sd in (-1, 1):
            pts_c = []; pts_e = []
            nsx = S(5, 2)
            for i in range(nsx + 1):
                hh = sd * (0.004 + 0.104 * i / nsx)
                ph = phi0 + 0.30 * i / nsx * (2 * math.pi / n_ch) * 1.2
                for (pl, lst) in ((-0.5, pts_c), (0.5, pts_e)):
                    p2 = ph + pl * 0.048
                    r = rad_at(abs(hh)) if True else R_W
                    lst.append(V(hh, r * math.cos(p2), r * math.sin(p2)))
            Vv = pts_c + pts_e; n1 = nsx + 1
            Fv = [(i, i + 1, n1 + i + 1, n1 + i) for i in range(nsx)]
            W.add('frame', Mesh(Vv, Fv, True), C_TI, 'chevron', dust=0.35, dust_top=0.9)
    # inner bump-stop frame seen through the mesh: hoop plus side rings and spokes
    def ring(x, r, rt, nn=S(40, 16)):
        return polytube([V(x, r * math.cos(a), r * math.sin(a)) for a in np.linspace(0, 2 * math.pi, nn, endpoint=False)], rt, 4 if not FULL else 5, closed=True)
    W.add('frame', ring(0.0, 0.31, 0.009), C_TI, 'bump_hoop', dust=0.4)
    for x in ((-0.085, 0.085) if FULL else ()): W.add('frame', ring(x, 0.285, 0.007), C_TI, 'bump_ring', dust=0.4)
    for k in range(S(12, 6)):
        a = 2 * math.pi * k / S(12, 6)
        W.add('frame', polytube([V(0, 0.26 * math.cos(a), 0.26 * math.sin(a)), V(0, 0.31 * math.cos(a), 0.31 * math.sin(a))], 0.006, 4, caps=False), C_TI, 'bump_strut', dust=0.4)
    # hub: spun aluminium bowls, outboard boss, rim rivets, inboard disc
    outb = lathe([(0.215, 0.096), (0.205, 0.106), (0.19, 0.106), (0.185, 0.092), (0.15, 0.082), (0.14, 0.088), (0.12, 0.088), (0.11, 0.07), (0.08, 0.06)], S(36, 16), (1, 0, 0), V(0, 0, 0), closed_ends=True)
    outb.xf(None, None, (s, 1, 1)); W.add('frame', outb, C_HUB, 'hub_out', dust=0.35, dust_top=1.0, patchy=0.5)
    inb = lathe([(0.215, -0.096), (0.2, -0.104), (0.15, -0.088), (0.1, -0.07)], S(32, 14), (1, 0, 0), V(0, 0, 0), closed_ends=True)
    inb.xf(None, None, (s, 1, 1)); W.add('frame', inb, C_HUB, 'hub_in', dust=0.55, dust_top=1.0)
    for sd in (-1, 1): W.add('frame', ring(sd * 0.1, 0.218, 0.008, S(36, 14)), C_HUB, 'rim_bead', dust=0.4)
    W.add('frame', lathe([(0.07, 0.0), (0.07, 0.04), (0.055, 0.05), (0.03, 0.055)], S(20, 10), (s, 0, 0), V(s * 0.052, 0, 0), closed_ends=True), C_AL, 'hub_boss', dust=0.45)
    if FULL:
        for k in range(12):
            a = 2 * math.pi * k / 12
            W.add('frame', sphere(V(s * 0.108, 0.198 * math.cos(a), 0.198 * math.sin(a)), 0.008, 5), C_AL_D, 'rivet')
        for k in range(6):
            a = 2 * math.pi * (k + 0.5) / 6
            W.add('frame', sphere(V(s * 0.07, 0.115 * math.cos(a), 0.115 * math.sin(a)), 0.01, 5), C_AL_D, 'bolt', dust=0.3)
    W.build(MATS)

    # ---------------- steer group: fender, drive housing, steering arm
    St = Batch(steer, f'steer_{name}')
    fseg = S(24, 12)
    fm = fender_main(fseg)
    def fcol(m, lip_x):
        ax = np.abs(m.V[:, 0] - 0.0)
        k = np.clip((ax - lip_x) / 0.03, 0, 1)[:, None]
        return C_FEND * (1 - 0.65 * k) + DUST[None, :] * 0.65 * k
    St.add('fender', fm, fcol(fm, 0.16), 'fender', dust=0.35, dust_top=1.0, patchy=0.5)
    # raised reinforcing bands across the fender (as in the photos)
    for a in (-0.5, 0.32):
        band = arc_strip(0.472, a - 0.045, a + 0.045, [(-0.205, -0.095), (-0.185, -0.02), (-0.15, 0.0), (0, 0.006), (0.15, 0.0), (0.185, -0.02), (0.205, -0.095)], 8)
        St.add('fender', band, C_FEND * 0.85, 'fender_band', dust=0.4)
    # fender stays down to the drive housing (inboard)
    inn = -s
    for z in (-0.16, 0.16):
        St.add('frame', tube(V(inn * 0.15, 0.06, z * 0.4), V(inn * 0.16, 0.435, z * 1.5), 0.012, S(5)), C_AL_D, 'fender_stay', dust=0.5)
    # traction drive: ribbed harmonic-drive housing and motor on the inboard side of the hub
    drive = lathe([(0.10, 0.0), (0.11, 0.01), (0.10, 0.025), (0.11, 0.04), (0.10, 0.055), (0.11, 0.07), (0.1, 0.085), (0.085, 0.1), (0.07, 0.115), (0.07, 0.19), (0.075, 0.2), (0.0, 0.2)], S(24, 12), (inn, 0, 0), V(inn * 0.115, 0, 0))
    St.add('frame', drive, C_AL_D, 'drive_housing', dust=0.65, dust_top=1.2)
    St.add('frame', tube(V(inn * 0.2, -0.04, 0.0), V(inn * 0.2, -0.04, -sz * 0.19), 0.014, S(6)), C_AL, 'steer_arm', dust=0.5)
    St.add('frame', rbox(V(inn * 0.2, 0.0, 0.0), V(0.09, 0.2, 0.12), 0.015), C_AL_D, 'steer_knuckle', dust=0.6)
    St.add('frame', cable([V(inn * 0.22, 0.05, 0.0), V(inn * 0.3, 0.2, 0.1), V(inn * 0.4, 0.3, 0.12)], 0.006), C_CABLE, 'drive_cable', dust=0.5)
    for y_ in (0.92, 1.3, 1.7):
        St.add('frame', rbox(V(s * 0.14, 0.48 * math.cos(y_), 0.48 * math.sin(y_)), V(0.025, 0.03, 0.03), 0.004), C_AL_D, 'ext_hinge', dust=0.4)
    St.build(MATS)

    ex = node(f'fenderext_{name}', hub, steer)
    Eb = Batch(ex, f'fenderext_{name}')
    fe = fender_ext(S(14, 8)); Eb.add('fender', fe, fcol(fe, 0.14), 'fenderext', dust=0.4, dust_top=1.0, patchy=0.5)
    Eb.build(MATS)

    # ---------------- mount group: upper/lower wishbones with torsion bars, damper, tie rod
    M = Batch(mount, f'mount_{name}')
    inX = -s * (HALF_TRACK - RAIL_X)   # chassis side, relative to hub
    dX = -s * 0.2
    for (yin, yout, rr) in ((0.15, 0.09, 0.015), (-0.03, -0.075, 0.016)):
        for zz in (-0.2, 0.2):
            M.add('frame', tube(V(inX, yin, zz), V(dX, yout, 0.0), rr, S(6)), C_AL_D, 'wishbone', dust=0.6)
        M.add('frame', tube(V(inX, yin, -0.24), V(inX, yin, 0.24), rr + 0.007, S(8)), C_AL, 'torsion_bar', dust=0.6)
        M.add('frame', sphere(V(dX, yout, 0.0), 0.02, S(8)), C_AL_D, 'ball_joint', dust=0.5)
    M.add('frame', tube(V(inX * 0.95, 0.26, -sz * 0.08), V(dX * 0.9, -0.03, -sz * 0.03), 0.021, S(8)), C_AL, 'damper', dust=0.5)
    M.add('frame', tube(V(inX * 0.95, 0.26, -sz * 0.08), V(inX * 0.95 + (dX - inX) * 0.45, 0.115, -sz * 0.06), 0.03, S(8)), C_AL_D, 'damper_cyl', dust=0.5)
    # steering tie rod from the chassis steering motor to the knuckle arm
    M.add('frame', tube(V(inX + s * 0.0, 0.09, sz * (1.26 - HALF_BASE) * -1), V(dX, -0.04, -sz * 0.19), 0.009, S(5)), C_AL, 'tie_rod', dust=0.5)
    M.build(MATS)
    return mount, steer, wheel

def mended_fender():
    # Apollo 17 replacement extension at the right-rear wheel (AS17-137-20979): maps taped into a flared apron
    # hanging off the fender's rear end, held by two clamps. The stock extension node is hidden with it.
    steer = bpy.data.objects['steer_RR']
    hub = NODE_ORIGIN['steer_RR']
    n = node('opt_fender_mended_RR', hub, steer)
    Ob = Batch(n, 'opt_fender_mended_RR')
    def sheet(a0, a1, hw, r0, r1, off=0.0):
        def fn(u, v):
            a = a0 + (a1 - a0) * u
            r = r0 + (r1 - r0) * u
            x = (v - 0.5) * 2 * hw
            r = r - 0.035 * (abs(v - 0.5) * 2) ** 3
            return (x, r * math.cos(a), r * math.sin(a))
        return grid_surface(fn, S(14, 6), S(7, 4), closed_u=False, smooth=True)
    Ob.add('cloth', sheet(0.78, 2.05, 0.175, 0.484, 0.60), C_PAPER, 'maps', dust=0.4)
    for u in (0.3, 0.62):
        a0 = 0.78 + (2.05 - 0.78) * u; rr = 0.484 + (0.60 - 0.484) * u
        Ob.add('cloth', sheet(a0 - 0.05, a0 + 0.05, 0.18, rr + 0.003, rr + 0.003), C_TAPE, 'tape', dust=0.3)
    for u in (0.22, 0.75):
        a = 0.78 + (2.05 - 0.78) * u; rr = 0.484 + (0.60 - 0.484) * u + 0.01
        Ob.add('cloth', rbox(V(0.18, rr * math.cos(a), rr * math.sin(a)), V(0.05, 0.05, 0.05), 0.006), C_TAPE, 'clamp', dust=0.5)
    Ob.build(MATS)

# ====================================================================== build
chassis(); forward(); centre(); aft()
B.build(MATS)
opt_nodes()
corners = {}
for name, sx, sz in (('FL', -1, -1), ('FR', 1, -1), ('RL', -1, 1), ('RR', 1, 1)):
    corners[name] = corner(name, sx, sz)
mended_fender()

# ------------------------------------------------------------------ stats and export
tris = 0; meshes = 0
for o in bpy.data.objects:
    if o.type == 'MESH':
        meshes += 1
        tris += sum(len(p.vertices) - 2 for p in o.data.polygons)
print(f'LRV {LOD}: meshes={meshes} tris={tris}')

bpy.ops.object.select_all(action='SELECT')
suffix = '' if FULL else '_light'
out = os.path.join(OUTDIR, 'out', f'lrv{suffix}.glb')
kw = dict(filepath=out, export_format='GLB', use_selection=False, export_yup=True, export_apply=False,
          export_draco_mesh_compression_enable=True, export_draco_mesh_compression_level=6,
          export_draco_position_quantization=14, export_draco_normal_quantization=10, export_draco_texcoord_quantization=12,
          export_image_format='WEBP', export_image_quality=80, export_materials='EXPORT', export_cameras=False, export_lights=False,
          export_vertex_color='ACTIVE')
try:
    bpy.ops.export_scene.gltf(**kw)
except Exception as e:
    print('EXPORT ERR', e)
    kw.pop('export_vertex_color', None)
    bpy.ops.export_scene.gltf(**kw)
print('wrote', out, os.path.getsize(out))
if FULL:
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUTDIR, 'lrv.blend'))
