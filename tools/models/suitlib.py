"""Numpy surface-grid toolkit for the Apollo A7LB astronaut models.

Everything is built in game axes (metres, +Y up, forward = -Z, +X = vehicle right),
as structured grids (rows along v, columns around u, last column = first, so UVs
are continuous). Pure numpy: also runs outside Blender.
"""
import numpy as np

# ------------------------------------------------------------------ noise
class Noise:
    def __init__(self, seed=1, n=64):
        r = np.random.RandomState(seed)
        self.g = r.rand(n, n, n).astype(np.float32)
        self.n = n

    def val(self, P, f):
        p = np.asarray(P, np.float64) * f
        i = np.floor(p).astype(int)
        t = p - i
        t = t * t * (3 - 2 * t)
        n = self.n
        x0, y0, z0 = i[..., 0] % n, i[..., 1] % n, i[..., 2] % n
        x1, y1, z1 = (x0 + 1) % n, (y0 + 1) % n, (z0 + 1) % n
        g = self.g
        tx, ty, tz = t[..., 0], t[..., 1], t[..., 2]
        c00 = g[x0, y0, z0] * (1 - tx) + g[x1, y0, z0] * tx
        c10 = g[x0, y1, z0] * (1 - tx) + g[x1, y1, z0] * tx
        c01 = g[x0, y0, z1] * (1 - tx) + g[x1, y0, z1] * tx
        c11 = g[x0, y1, z1] * (1 - tx) + g[x1, y1, z1] * tx
        return (c00 * (1 - ty) + c10 * ty) * (1 - tz) + (c01 * (1 - ty) + c11 * ty) * tz  # 0..1

    def fbm(self, P, f, oct=3):
        a, s, tot = 1.0, 0.0, 0.0
        for k in range(oct):
            s += a * (self.val(P, f * 2 ** k + 0.37 * k) - 0.5)
            tot += a
            a *= 0.5
        return s / tot * 2  # ~ -1..1

NZ = Noise(7)

# ------------------------------------------------------------------ vectors
def nrm(v):
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)

def catmull(pts, n):
    """Sample a Catmull-Rom spline through pts at n arc-length-uniform parameters."""
    pts = np.asarray(pts, float)
    if len(pts) == 2:
        t = np.linspace(0, 1, n)[:, None]
        return pts[0] * (1 - t) + pts[1] * t
    P = np.vstack([2 * pts[0] - pts[1], pts, 2 * pts[-1] - pts[-2]])
    out = []
    m = 40
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for s in np.linspace(0, 1, m, endpoint=False):
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * s + (2 * p0 - 5 * p1 + 4 * p2 - p3) * s * s + (-p0 + 3 * p1 - 3 * p2 + p3) * s ** 3))
    out.append(pts[-1])
    out = np.array(out)
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(out, axis=0), axis=1))]
    u = np.linspace(0, d[-1], n)
    return np.stack([np.interp(u, d, out[:, k]) for k in range(3)], 1)

def prof(spec, t):
    """spec: scalar | list of (t,val) | callable."""
    if callable(spec):
        return spec(t)
    if np.isscalar(spec):
        return np.full_like(t, float(spec))
    a = np.array(spec, float)
    return np.interp(t, a[:, 0], a[:, 1])

# ------------------------------------------------------------------ parts
class Part:
    def __init__(self, name, V, mat='suit', solid=None, mask=None, uvw=1.0, kind='cloth'):
        self.name, self.V, self.mat = name, V, mat
        self.solid = solid      # (r,g,b) 0-255 -> palette swatch instead of atlas area
        self.mask = mask        # quad validity (nv-1, nu-1) or None
        self.uvw = uvw          # relative texel density
        self.kind = kind
        self.folds = True
        self.uvrect = None
        self.hi_extra = None

    def area(self):
        V = self.V
        a = V[1:, 1:] - V[:-1, 1:]
        b = V[1:, 1:] - V[1:, :-1]
        return float(np.linalg.norm(np.cross(a, b), axis=-1).sum())

def frames(C, up):
    T = np.gradient(C, axis=0)
    T = nrm(T)
    up = nrm(np.broadcast_to(np.asarray(up, float), C.shape))
    N = up - (up * T).sum(1, keepdims=True) * T
    bad = np.linalg.norm(N, axis=1) < 1e-4
    if bad.any():
        N[bad] = np.cross(T[bad], [1, 0, 0])
    N = nrm(N)
    B = np.cross(T, N)
    return T, N, B

def sweep(name, path, rx, ry, nu=24, nv=30, up=(0, 1, 0), power=2.0, r0=0.0, r1=0.0, mat='suit', solid=None, twist=0.0, **kw):
    """Swept elliptic tube. rx along B, ry along N. r0/r1: rounded end length (m) at the path ends."""
    C = catmull(path, nv)
    L = np.r_[0, np.cumsum(np.linalg.norm(np.diff(C, axis=0), axis=1))]
    t = L / L[-1]
    T, N, B = frames(C, up)
    X, Y = prof(rx, t), prof(ry, t)
    k = np.ones(nv)
    if r0 > 0:
        s = np.clip(L / r0, 0, 1)
        k *= np.sqrt(np.clip(1 - (1 - s) ** 2, 0, 1)) * 0.97 + 0.03 * s
    if r1 > 0:
        s = np.clip((L[-1] - L) / r1, 0, 1)
        k *= np.sqrt(np.clip(1 - (1 - s) ** 2, 0, 1)) * 0.97 + 0.03 * s
    th = np.linspace(0, 2 * np.pi, nu + 1)[None, :] + twist * t[:, None]
    c, s_ = np.cos(th), np.sin(th)
    if power != 2.0:
        c = np.sign(c) * np.abs(c) ** (2 / power)
        s_ = np.sign(s_) * np.abs(s_) ** (2 / power)
    V = C[:, None, :] + (B[:, None, :] * (X * k)[:, None, None] * c[..., None] + N[:, None, :] * (Y * k)[:, None, None] * s_[..., None])
    return Part(name, V, mat, solid, **kw)

def ellipsoid(name, c, r, nu=40, nv=24, el=(-90, 90), az=(-180, 180), axis_up=(0, 1, 0), mat='suit', solid=None, rfun=None, **kw):
    """Lat-long ellipsoid. az 0 = forward (-Z), +az toward +X. rfun(az,el) -> radius multiplier."""
    a = np.radians(np.linspace(az[0], az[1], nu + 1))[None, :]
    e = np.radians(np.linspace(el[0], el[1], nv))[:, None]
    A, E = np.broadcast_arrays(a, e)
    m = rfun(A, E) if rfun else 1.0
    x = np.cos(E) * np.sin(A)
    y = np.sin(E)
    z = -np.cos(E) * np.cos(A)
    V = np.stack([x * r[0], y * r[1], z * r[2]], -1) * (m[..., None] if rfun else 1.0) + np.asarray(c, float)
    p = Part(name, V, mat, solid, **kw)
    p.az, p.el = A, E
    return p

HW = {'nu': 16, 'nv': 6}
def box(name, c, size, R=None, rad=0.01, nu=None, nv=None, power=6.0, mat='suit', solid=None, **kw):
    """Rounded box: superellipse sweep along its local Z axis (size = (w,h,d)); R = 3x3 columns (x,y,z axes)."""
    nu = nu or HW['nu']; nv = nv or HW['nv']
    w, h, d = size
    R = np.eye(3) if R is None else np.asarray(R, float)
    z = R[:, 2]
    path = [np.asarray(c) - z * d / 2, np.asarray(c) + z * d / 2]
    p = sweep(name, path, w / 2, h / 2, nu=nu, nv=max(nv, 4), up=R[:, 1], power=power, r0=rad, r1=rad, mat=mat, solid=solid, **kw)
    p.folds = False
    return p

def cyl(name, a, b, r, nu=12, nv=3, mat='metal', solid=(200, 200, 205), r0=0.0, r1=0.0, **kw):
    r0 = r0 or r * 0.9; r1 = r1 or r * 0.9
    p = sweep(name, [a, b], r, r, nu=nu, nv=nv, r0=r0, r1=r1, up=(0, 1, 0.01), mat=mat, solid=solid, **kw)
    p.folds = False
    return p

# ------------------------------------------------------------------ folds
class Fold:
    """A world-space ridge field: ridges perpendicular to `dir` with wavelength lam,
    gaussian falloff radius around c, active on the side of the surface facing `side` (optional)."""
    def __init__(self, c, d, lam, amp, rad, side=None, sharp=0.22, warp=0.012, tilt=0.0, seed=0, power=1.0):
        self.c, self.d = np.asarray(c, float), nrm(d)
        self.lam, self.amp, self.rad = lam, amp, rad
        self.side = None if side is None else nrm(side)
        self.sharp, self.warp, self.tilt, self.seed, self.power = sharp, warp, tilt, seed, power

def ridge(P, N, f):
    rel = P - f.c
    r2 = (rel ** 2).sum(-1)
    fall = np.exp(-r2 / f.rad ** 2)
    along = (rel * f.d).sum(-1)
    perp = np.cross(f.d, [0.3, 1.0, 0.2])
    perp = perp / np.linalg.norm(perp)
    w = f.warp * NZ.fbm(P + f.seed * 3.1, 9.0, 2) + f.tilt * (rel * perp).sum(-1)
    s = (along + w) / f.lam
    fr = (s % 1.0) - 0.5
    ridge_ = np.exp(-(fr / f.sharp) ** 2) - f.sharp * 1.9
    if f.side is not None:
        sw = np.clip((N * f.side).sum(-1) * 1.4 + 0.25, 0, 1)
    else:
        sw = 1.0
    return f.amp * fall * sw * ridge_

def grid_normals(V):
    nv, nu1, _ = V.shape
    du = np.roll(V, -1, 1) - np.roll(V, 1, 1)
    du[:, 0] = V[:, 1] - V[:, -2]
    du[:, -1] = du[:, 0]
    dv = np.zeros_like(V)
    dv[1:-1] = V[2:] - V[:-2]
    dv[0] = V[1] - V[0]
    dv[-1] = V[-1] - V[-2]
    n = nrm(np.cross(dv, du))
    cen = V[:, :-1].mean(1, keepdims=True)
    if ((V - cen) * n).sum(-1).mean() < 0:
        n = -n
    return n

def displace(part, folds, fine=0.0, bulk=0.0, extra=None, lod=1.0):
    """Return the part's grid displaced along its normals."""
    V = part.V
    if not part.folds:
        return V.copy()
    n = grid_normals(V)
    d = np.zeros(V.shape[:2])
    for f in folds:
        d += ridge(V, n, f) * lod
    if bulk:
        d += bulk * NZ.fbm(V + 11, 4.0, 3)
    if fine:
        d += fine * NZ.fbm(V + 5.0, 38.0, 3)
    if extra is not None:
        d += extra(V, n)
    return V + n * d[..., None]

def resample(V, nu, nv):
    """Resample a grid with linear interpolation to (nv, nu+1)."""
    nv0, nu0, _ = V.shape
    ys = np.linspace(0, nv0 - 1, nv)
    xs = np.linspace(0, nu0 - 1, nu + 1)
    y0 = np.floor(ys).astype(int).clip(0, nv0 - 2)
    x0 = np.floor(xs).astype(int).clip(0, nu0 - 2)
    fy = (ys - y0)[:, None, None]
    fx = (xs - x0)[None, :, None]
    a = V[y0][:, x0]
    b = V[y0][:, x0 + 1]
    c = V[y0 + 1][:, x0]
    d = V[y0 + 1][:, x0 + 1]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy

# ------------------------------------------------------------------ atlas
def pack(parts, size, pad=6, swatch=(0, 0, 0)):
    """Shelf-pack part rectangles (px) in a size x size atlas; solid parts share swatch cells.
    Returns dict name -> (x,y,w,h) in pixels, scale used (px per metre of grid edge)."""
    items = [p for p in parts if p.solid is None]
    areas = [(p, p.area() * p.uvw) for p in items]
    # aspect: width = around perimeter, height = length
    def dims(p, s):
        V = p.V
        around = np.linalg.norm(np.diff(V[len(V) // 2], axis=0), axis=1).sum()
        a2 = np.linalg.norm(np.diff(V[len(V) // 4], axis=0), axis=1).sum()
        a3 = np.linalg.norm(np.diff(V[3 * len(V) // 4], axis=0), axis=1).sum()
        around = max(around, a2, a3)
        along = np.linalg.norm(np.diff(V[:, 0], axis=0), axis=1).sum()
        return around * s * p.uvw ** .5, max(along, 1e-3) * s * p.uvw ** .5
    lo, hi = 100.0, 8000.0
    best = None
    for _ in range(26):
        s = (lo + hi) / 2
        rects, ok = place(items, dims, s, size, pad)
        if ok:
            lo, best = s, rects
        else:
            hi = s
    return best, lo

def place(items, dims, s, size, pad):
    order = sorted(items, key=lambda p: -dims(p, s)[1])
    x = y = rowh = 0
    rects = {}
    reserve_h = 40  # palette strip at the bottom
    for p in order:
        w, h = dims(p, s)
        w, h = int(np.ceil(w)), int(np.ceil(h))
        if w + 2 * pad > size:
            return None, False
        if x + w + 2 * pad > size:
            x, y, rowh = 0, y + rowh, 0
        if y + h + 2 * pad > size - reserve_h:
            return None, False
        rects[p.name] = (x + pad, y + pad, w, h)
        x += w + 2 * pad
        rowh = max(rowh, h + 2 * pad)
    return rects, True
