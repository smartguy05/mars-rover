"""LRV modelling library: numpy primitives in GAME coordinates (x right, y up, -z forward),
a per-material Batch that writes merged Blender meshes with vertex colours, node helpers.

Game (x, y, z) -> Blender (x, -z, y); the glTF exporter (+Y up) maps that back to game axes.
"""
import math, os
import numpy as np
import bpy, bmesh
from mathutils import Vector

# ------------------------------------------------------------------ transforms

def rotx(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
def roty(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
def rotz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
def rot_to(d, up=(0, 1, 0)):
    """Rotation taking +Y to direction d (any roll)."""
    d = np.asarray(d, float); d = d / np.linalg.norm(d)
    y = np.array([0, 1.0, 0])
    v = np.cross(y, d); c = float(np.dot(y, d))
    if np.linalg.norm(v) < 1e-9:
        return np.eye(3) if c > 0 else rotx(math.pi)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1 + c)

def basis_from(d, up=(0, 1, 0)):
    """Orthonormal (right, up, fwd) with fwd = d."""
    d = np.asarray(d, float); d = d / np.linalg.norm(d)
    up = np.asarray(up, float)
    if abs(np.dot(up, d)) > 0.99: up = np.array([1.0, 0, 0])
    r = np.cross(up, d); r /= np.linalg.norm(r)
    u = np.cross(d, r)
    return r, u, d

class Mesh:
    """V (n,3), F list of int tuples, optional UV (n,2), smooth flag."""
    def __init__(self, V, F, smooth=True, UV=None, name=''):
        self.V = np.asarray(V, float); self.F = [tuple(f) for f in F]; self.smooth = smooth
        self.UV = None if UV is None else np.asarray(UV, float); self.name = name
    def xf(self, R=None, t=None, s=None):
        V = self.V
        if s is not None: V = V * np.asarray(s, float)
        if R is not None: V = V @ np.asarray(R).T
        if t is not None: V = V + np.asarray(t, float)
        self.V = V
        return self
    def copy(self):
        return Mesh(self.V.copy(), list(self.F), self.smooth, None if self.UV is None else self.UV.copy(), self.name)

def merge(meshes):
    V = []; F = []; UV = []; off = 0; haveuv = any(m.UV is not None for m in meshes)
    for m in meshes:
        V.append(m.V); F += [tuple(i + off for i in f) for f in m.F]
        UV.append(m.UV if m.UV is not None else np.zeros((len(m.V), 2)))
        off += len(m.V)
    return Mesh(np.vstack(V), F, meshes[0].smooth, np.vstack(UV) if haveuv else None)

# ------------------------------------------------------------------ primitives

def _ring_faces(nu, nv, closed_u=True):
    """Quads for a (nv rows) x (nu cols) grid, vertex index r*nu + c."""
    F = []
    for r in range(nv - 1):
        for c in range(nu if closed_u else nu - 1):
            c2 = (c + 1) % nu
            F.append((r * nu + c, r * nu + c2, (r + 1) * nu + c2, (r + 1) * nu + c))
    return F

def polytube(pts, r, seg=8, closed=False, caps=True, up=(0, 1, 0)):
    """Tube along a polyline; r scalar or per-point list. Smooth."""
    P = np.asarray(pts, float); n = len(P)
    rr = np.full(n, r, float) if np.isscalar(r) else np.asarray(r, float)
    T = np.zeros_like(P)
    for i in range(n):
        a = P[(i - 1) % n] if closed else P[max(i - 1, 0)]
        b = P[(i + 1) % n] if closed else P[min(i + 1, n - 1)]
        d = b - a
        T[i] = d / (np.linalg.norm(d) + 1e-12)
    # rotation minimising frame
    N = np.zeros_like(P); upv = np.asarray(up, float)
    n0 = np.cross(T[0], upv)
    if np.linalg.norm(n0) < 1e-6: n0 = np.cross(T[0], np.array([1.0, 0, 0]))
    N[0] = n0 / np.linalg.norm(n0)
    for i in range(1, n):
        v = N[i - 1] - np.dot(N[i - 1], T[i]) * T[i]
        if np.linalg.norm(v) < 1e-6: v = np.cross(T[i], np.array([0, 0, 1.0]))
        N[i] = v / np.linalg.norm(v)
    B = np.cross(T, N)
    ang = np.linspace(0, 2 * math.pi, seg, endpoint=False)
    V = []
    for i in range(n):
        for a in ang:
            V.append(P[i] + rr[i] * (math.cos(a) * N[i] + math.sin(a) * B[i]))
    F = _ring_faces(seg, n, True)
    if closed:
        F += [((n - 1) * seg + c, (n - 1) * seg + (c + 1) % seg, (c + 1) % seg, c) for c in range(seg)]
    elif caps:
        V.append(P[0]); V.append(P[-1])
        a0 = len(V) - 2; a1 = len(V) - 1
        for c in range(seg):
            c2 = (c + 1) % seg
            F.append((a0, c2, c, c)[:3] if False else (c2, c, a0))
            F.append((( n - 1) * seg + c, (n - 1) * seg + c2, a1))
    return Mesh(V, F, True)

def tube(a, b, r, seg=8, r2=None, caps=True):
    a = np.asarray(a, float); b = np.asarray(b, float)
    return polytube([a, b], [r, r if r2 is None else r2], seg, False, caps)

def box_(size, smooth=False):
    sx, sy, sz = [s / 2 for s in size]
    V = []; F = []
    faces = [((1, 0, 0), (0, 1, 0), (0, 0, 1)), ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
             ((0, 1, 0), (0, 0, 1), (1, 0, 0)), ((0, -1, 0), (1, 0, 0), (0, 0, 1)),
             ((0, 0, 1), (1, 0, 0), (0, 1, 0)), ((0, 0, -1), (0, 1, 0), (1, 0, 0))]
    sz3 = np.array([sx, sy, sz])
    for n, u, v in faces:
        n = np.array(n); u = np.array(u); v = np.array(v)
        base = len(V)
        for (cu, cv) in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            V.append((n + cu * u + cv * v) * sz3)
        F.append((base, base + 1, base + 2, base + 3))
    # make winding outward: check
    m = Mesh(V, F, False)
    return fix_winding(m)

def fix_winding(m):
    c = m.V.mean(0); F = []
    for f in m.F:
        p = m.V[list(f)]
        n = np.cross(p[1] - p[0], p[2] - p[0])
        F.append(f if np.dot(n, p.mean(0) - c) >= 0 else f[::-1])
    m.F = F
    return m

def box(center, size, R=None, smooth=False):
    m = box_(size)
    return m.xf(R, center)

def rbox(center, size, bevel=0.01, R=None, seg=2, smooth=False):
    """Bevelled box built with bmesh."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts: v.co = (v.co.x * size[0], v.co.y * size[1], v.co.z * size[2])
    b = min(bevel, min(size) * 0.45)
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=b, segments=seg, affect='EDGES')
    V = np.array([tuple(v.co) for v in bm.verts]); idx = {v: i for i, v in enumerate(bm.verts)}
    F = [tuple(idx[v] for v in f.verts) for f in bm.faces]
    bm.free()
    return Mesh(V, F, smooth).xf(R, center)

def lathe(profile, seg=24, axis=(0, 1, 0), center=(0, 0, 0), smooth=True, closed_ends=False, a0=0.0, a1=2 * math.pi):
    """profile: list of (radius, height) -> surface of revolution about +Y then rotated so +Y -> axis."""
    prof = np.asarray(profile, float); n = len(prof)
    full = abs((a1 - a0) - 2 * math.pi) < 1e-6
    ns = seg if full else seg + 1
    ang = np.linspace(a0, a1, seg, endpoint=False) if full else np.linspace(a0, a1, seg + 1)
    V = []; UV = []
    for i, (r, h) in enumerate(prof):
        for j, a in enumerate(ang):
            V.append((r * math.cos(a), h, r * math.sin(a)))
            UV.append((j / seg, i / (n - 1)))
    F = [f[::-1] for f in _ring_faces(ns, n, full)]
    m = Mesh(V, F, smooth, UV)
    if closed_ends:
        for end, ri in ((0, 0), (1, n - 1)):
            r, h = prof[ri]
            if r > 1e-5:
                V2 = list(m.V); V2.append((0, h, 0)); c = len(V2) - 1
                m.V = np.array(V2)
                rows = ri * ns
                for j in range(ns if full else ns - 1):
                    j2 = (j + 1) % ns
                    m.F.append((rows + j2, rows + j, c) if end == 0 else (rows + j, rows + j2, c))
                if m.UV is not None: m.UV = np.vstack([m.UV, [0.5, 0.5]])
    return m.xf(rot_to(axis), center)

def grid_surface(fn, nu, nv, closed_u=False, smooth=True, uvscale=(1, 1)):
    """fn(u,v) -> (x,y,z) with u,v in [0,1]."""
    V = []; UV = []
    for j in range(nv):
        for i in range(nu):
            u = i / (nu if closed_u else nu - 1); v = j / (nv - 1)
            V.append(fn(u, v)); UV.append((u * uvscale[0], v * uvscale[1]))
    return Mesh(V, _ring_faces(nu, nv, closed_u), smooth, UV)

def disc(center, normal, r, seg=20, r0=0.0):
    prof = [(r0, 0), (r, 0)] if r0 > 0 else [(1e-6, 0), (r, 0)]
    return lathe(prof, seg, normal, center, smooth=False)

def torus(center, axis, R_, r_, seg=24, tseg=6):
    pts = []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        pts.append((R_ * math.cos(a), 0, R_ * math.sin(a)))
    m = polytube(pts, r_, tseg, closed=True, up=(0, 1, 0))
    return m.xf(rot_to(axis), center)

def sphere(center, r, seg=12, sc=(1, 1, 1)):
    prof = [(r * math.sin(t), r * math.cos(t)) for t in np.linspace(0, math.pi, max(5, seg // 2 + 1))]
    prof[0] = (1e-6, prof[0][1]); prof[-1] = (1e-6, prof[-1][1])
    m = lathe(prof, seg)
    return m.xf(None, center, sc)

def plane(center, u, v, su, sv, uvrect=(0, 0, 1, 1)):
    """Flat quad centred at `center`, spanned by unit vectors u,v with half-extents su/2, sv/2."""
    u = np.asarray(u, float); v = np.asarray(v, float); c = np.asarray(center, float)
    V = [c - u * su / 2 - v * sv / 2, c + u * su / 2 - v * sv / 2, c + u * su / 2 + v * sv / 2, c - u * su / 2 + v * sv / 2]
    x0, y0, x1, y1 = uvrect
    return Mesh(V, [(0, 1, 2, 3)], False, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])

def noise_displace(m, amp, scale, seed=1, normal_axis=None):
    """Crinkle: displace each vertex along (approx) normal using value noise on position."""
    rng = np.random.RandomState(seed)
    ph = rng.rand(3, 3) * 6.28; fr = np.array([[1.0, 1.7, 2.3], [2.1, 1.1, 1.9], [1.5, 2.6, 1.2]]) / scale
    n = vertex_normals(m)
    d = sum(np.sin(m.V @ fr[i] + ph[i, 0]) * np.cos(m.V @ fr[(i + 1) % 3] * 1.3 + ph[i, 1]) for i in range(3)) / 3
    m.V = m.V + n * (d * amp)[:, None]
    return m

def vertex_normals(m):
    n = np.zeros_like(m.V)
    for f in m.F:
        p = m.V[list(f)]
        fn = np.cross(p[1] - p[0], p[2] - p[0])
        if len(f) == 4: fn = fn + np.cross(p[2] - p[0], p[3] - p[0])
        for i in f: n[i] += fn
    L = np.linalg.norm(n, axis=1)[:, None]
    return n / np.maximum(L, 1e-12)

def helix(center, axis, radius, length, turns, r, seg=6, per_turn=10):
    n = int(turns * per_turn) + 1
    pts = []
    for i in range(n):
        t = i / (n - 1); a = 2 * math.pi * turns * t
        pts.append((radius * math.cos(a), length * t, radius * math.sin(a)))
    m = polytube(pts, r, seg)
    return m.xf(rot_to(axis), center)

# ------------------------------------------------------------------ colours

def lin(c):
    """sRGB 0..255 triple -> linear 0..1."""
    c = np.asarray(c, float) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)

DUST = lin((158, 153, 148))
DUSTK = 1.5

def dust_tint(base, V, origin_y=0.0, amount=0.5, top=1.0, seed=3, patchy=0.25):
    """Vertex colours: base colour mixed toward regolith grey, strongest low on the vehicle.
    V in node-local coordinates, origin_y = the node's world height."""
    y = V[:, 1] + origin_y
    f = np.clip((top - y) / top, 0, 1) ** 0.8 * amount
    rng = np.random.RandomState(seed)
    ph = rng.rand(3) * 6.28
    patch = 0.5 + 0.5 * np.sin(V[:, 0] * 23 + ph[0]) * np.sin(V[:, 2] * 19 + ph[1]) * np.sin(V[:, 1] * 31 + ph[2])
    f = np.clip(f * (1 - patchy + patchy * 2 * patch) + 0.06 * amount, 0, 0.95)
    base = np.asarray(base, float)
    if base.ndim == 1: base = np.broadcast_to(base, (len(V), 3))
    return base * (1 - f[:, None]) + DUST[None, :] * f[:, None]

# ------------------------------------------------------------------ Blender scene nodes

def G(x, y, z):
    return Vector((x, -z, y))

NODE_ORIGIN = {}

def node(name, world, parent=None, coll=None):
    """Empty at game-space world position `world`; local location relative to parent."""
    o = bpy.data.objects.new(name, None)
    o.empty_display_type = 'PLAIN_AXES'; o.empty_display_size = 0.05
    (coll or bpy.context.scene.collection).objects.link(o)
    if parent is not None:
        o.parent = parent
        po = NODE_ORIGIN[parent.name]
        o.location = G(*(np.asarray(world) - po))
    else:
        o.location = G(*world)
    NODE_ORIGIN[name] = np.asarray(world, float)
    return o

class Batch:
    """Collects Meshes per material for one node, then writes one Blender mesh object per material."""
    def __init__(self, nodeobj, tag):
        self.node = nodeobj; self.tag = tag; self.items = {}; self.parts = {}
    def add(self, mat, mesh, color=None, name='', dust=0.0, dust_top=1.0, seed=3, patchy=0.25):
        oy = NODE_ORIGIN[self.node.name][1]
        if color is None: color = (1, 1, 1)
        col = np.asarray(color, float)
        dust = min(0.95, dust * DUSTK) if dust > 0 else 0
        if dust > 0: col = dust_tint(col, mesh.V, oy, dust, dust_top, seed, patchy)
        elif col.ndim == 1: col = np.broadcast_to(col, (len(mesh.V), 3))
        self.items.setdefault(mat, []).append((mesh, col, name))
    def build(self, materials, lod_stats=None):
        out = []
        for mat, lst in self.items.items():
            Vs = []; Fs = []; Cs = []; UVs = []; Ss = []; off = 0; parts = []
            for mesh, col, name in lst:
                Vs.append(mesh.V); Cs.append(col)
                UVs.append(mesh.UV if mesh.UV is not None else np.zeros((len(mesh.V), 2)))
                f0 = len(Fs)
                for f in mesh.F:
                    Fs.append(tuple(i + off for i in f)); Ss.append(mesh.smooth)
                parts.append((name, f0, len(Fs)))
                off += len(mesh.V)
            V = np.vstack(Vs)
            me = bpy.data.meshes.new(f'{self.tag}_{mat}')
            vb = [(x, -z, y) for x, y, z in V]
            me.from_pydata(vb, [], Fs)
            me.polygons.foreach_set('use_smooth', Ss)
            uv = me.uv_layers.new(name='UVMap')
            UV = np.vstack(UVs)
            for poly in me.polygons:
                for li in poly.loop_indices:
                    vi = me.loops[li].vertex_index
                    uv.data[li].uv = (UV[vi, 0], UV[vi, 1])
            ca = me.color_attributes.new('Col', 'FLOAT_COLOR', 'POINT')
            C = np.vstack(Cs)
            ca.data.foreach_set('color', np.hstack([C, np.ones((len(C), 1))]).ravel())
            me.materials.append(materials[mat])
            me.update(); me.validate()
            o = bpy.data.objects.new(f'{self.tag}_{mat}', me)
            bpy.context.scene.collection.objects.link(o)
            o.parent = self.node
            o['parts'] = repr(parts)
            out.append(o)
        self.items = {}
        return out
