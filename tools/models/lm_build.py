# blender -b --factory-startup --python lm_build.py -- <full|light>
"""Build the extended (J-mission) LM from NINATOR's Apollo 11 LM (CC BY 4.0): source ascent stage, legs, ladder and porch are
cleaned, rescaled and re-skinned; the descent stage skin, engine bell, bays, MESA and decal are new geometry."""
import bpy, bmesh, sys, os, math, random
sys.path.insert(0, os.path.dirname(__file__))
import lm_clean as C
from mathutils import Vector, Matrix
LOD = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else 'full'
W = '/home/anthony/Code/mars/work/models/lm'
TEX = W + ('/tex' if LOD == 'full' else '/tex_light')
random.seed(5)
bpy.ops.wm.read_factory_settings(use_empty=True)
ms = C.import_source()

A = 2.05            # descent stage apothem
ZB, ZT = 1.0, 3.05  # descent body bottom/top
ZBAND = 2.45        # H-film band starts here
PAD_C, PAD_SRC = 4.23, 3.885
K = (PAD_C - A) / (PAD_SRC - A)

# ---------------------------------------------------------------- 1. clean the source
def in_body(c):
    return ZB - 0.05 < c.z < ZT + 0.01 and abs(c.x) < A + 0.02 and abs(c.y) < A + 0.02 and abs(c.x) + abs(c.y) < A * math.sqrt(2) + 0.02
def in_bell(c):
    return c.z < ZB + 0.01 and math.hypot(c.x, c.y) < 1.1
# join all source meshes in one
bpy.ops.object.select_all(action='DESELECT')
for o in ms: o.select_set(True)
bpy.context.view_layer.objects.active = ms[0]
bpy.ops.object.join()
src = bpy.context.active_object; src.name = 'src'
me = src.data
for m in list(me.materials): pass
me.materials.clear()
isl = C.split_islands(src)
bm = bmesh.new(); bm.from_mesh(me); bm.faces.ensure_lookup_table()
kill = []
for fs in isl:
    vs = set(v for f in fs for v in bm.faces[f].verts)
    pts = [v.co for v in vs]
    mn = Vector([min(p[i] for p in pts) for i in range(3)]); mx = Vector([max(p[i] for p in pts) for i in range(3)])
    diag = (mx - mn).length
    drop = diag < (0.07 if LOD == 'full' else 0.22)
    c = (mn + mx) / 2
    if in_body(c) or in_bell(c): drop = True
    if drop: kill += [bm.faces[f] for f in fs]
# faces (not islands) strictly inside the body prism: tanks etc.
for f in bm.faces:
    if f not in kill and in_body(f.calc_center_median()): kill.append(f)
bmesh.ops.delete(bm, geom=list(set(kill)), context='FACES')
# leg warp: stretch beyond the body to the game's pad centres; pads rigid
for v in bm.verts:
    x, y, z = v.co
    for ax in range(4):
        d = Vector(((1, 0), (-1, 0), (0, 1), (0, -1))[ax]); along = x * d.x + y * d.y; lat = abs(-x * d.y + y * d.x)
        if along > A + 0.05 and lat < 1.45 and along > abs(x * d.y - y * d.x) * 1.3:
            if z < 0.26 and along > 3.3: na = along + (PAD_C - PAD_SRC)
            else: na = A + (along - A) * K
            v.co.x += d.x * (na - along); v.co.y += d.y * (na - along)
            break
bm.to_mesh(me); bm.free()
print('src faces after clean', len(me.polygons))

# ---------------------------------------------------------------- 2. material classes for the source parts
MATS = ['gold', 'hfilm', 'silver', 'alu', 'dark', 'tape', 'dust', 'decal']
def classify_faces():
    isl = C.split_islands(src)
    bm = bmesh.new(); bm.from_mesh(src.data); bm.faces.ensure_lookup_table()
    cls = {}
    for fs in isl:
        vs = set(v for f in fs for v in bm.faces[f].verts); pts = [v.co for v in vs]
        mn = Vector([min(p[i] for p in pts) for i in range(3)]); mx = Vector([max(p[i] for p in pts) for i in range(3)])
        c = (mn + mx) / 2; sz = mx - mn; diag = sz.length; n = len(fs)
        r = math.hypot(c.x, c.y)
        if mx.z < 0.3 and r > 3.2: k = 'dust'                               # footpads
        elif c.z > ZT:                                                     # ascent stage
            if diag > 0.45 and c.z < 5.9: k = 'silver'                     # skin: tan-grey aluminised panels (AS15-88-11866, AS16-113-18331)
            elif diag < 0.7 and c.z < 5.9: k = 'dark'                      # RCS quad blocks, thruster housings: black paint
            else: k = 'alu'                                                # dishes, antennas
            if k == 'silver' and c.z < 3.95: k = 'dark'                  # dark skirt under the crew cabin (AS15-88-11866)
        elif diag > 2.3 and n <= 30 and c.z < 2.0: k = 'gold'                 # primary strut: eight thin slabs per leg, foil-wrapped (AS17-134-20480)
        else:                                                              # descent gear
            if r > A and diag > 0.9 and min(sz.x, sz.y) > 0.11 and c.z > 1.0 and sz.z > 0.8: k = 'gold'   # primary strut foil wrap
            elif c.z < 0.55: k = 'dust'
            else: k = 'alu'
        if os.environ.get('DBG') and mn.x < 0.1 and mx.x > -0.1 and mn.y < 3.3 and mx.y > 3.3 and mn.z < 1.6 and mx.z > 1.6: print('ISL', n, round(diag, 2), [round(x, 2) for x in sz], round(c.z, 2), k)
        for f in fs: cls[f] = k
    bm.free()
    return cls
cls = classify_faces()
for k in MATS: src.data.materials.append(bpy.data.materials.new(k))
for p in src.data.polygons: p.material_index = MATS.index(cls[p.index])

# ---------------------------------------------------------------- 3. new descent stage
new_objs = []
def new_part(name, mat, verts, faces, uvmode='box', tilesz=2.0, seed=0, opt=None, uv=None):
    me = bpy.data.meshes.new(name); me.from_pydata(verts, [], faces); me.update()
    o = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(o)
    me.materials.append(bpy.data.materials.new(mat))
    o['mat'] = mat; o['seed'] = seed
    if uv is not None:
        o['custom_uv'] = 1
        ul = me.uv_layers.new(name='UVMap')
        for l in me.loops: ul.data[l.index].uv = uv[l.vertex_index]
    new_objs.append(o)
    return o
def oct_ring(a, z):
    t = a * math.tan(math.pi / 8)
    pts = []
    for k in range(8):   # starting +Y face going clockwise: faces at angles 90 - 45k
        ang = math.radians(90 - 45 * k)
        d = Vector((math.cos(ang), math.sin(ang), 0)); l = Vector((d.y, -d.x, 0))
        pts += [d * a - l * t, d * a + l * t]
    return [Vector((p.x, p.y, z)) for p in pts]   # 16 points, 2 per face
rng = random.Random(9)
import lm_atlas as AT
def panel(o_name, mat, p0, p1, p2, p3, nu, nv, bulge=0.0, wob=0.0, seed=0, cell=None, sag=0.0):
    """grid quad p0-p1 along u (bottom), p3-p2 top: pillow bulge, wobble along the normal, sagging lower edge; per-vertex atlas uv"""
    verts = []; faces = []; uvs_ = []
    nrm = (p1 - p0).cross(p3 - p0).normalized()
    r = random.Random(seed)
    nz = [r.random() for _ in range((nu + 1) * (nv + 1))]
    ins = 0.004
    for j in range(nv + 1):
        for i in range(nu + 1):
            u, v = i / nu, j / nv
            p = (p0.lerp(p1, u)).lerp(p3.lerp(p2, u), v)
            edge = min(u, 1 - u, v, 1 - v) * 2
            n_ = nz[j * (nu + 1) + i]
            off = bulge * math.sin(math.pi * u) * math.sin(math.pi * v) + wob * (n_ - 0.5) * min(1, edge * 3)
            if sag and v < 0.25:
                t = (0.25 - v) / 0.25
                off += sag * t * t * (0.4 + n_)
                p = p + Vector((0, 0, -sag * 1.1 * t * t * n_ * (0.5 + math.sin(u * 9 + seed))))
            verts.append(p + nrm * off)
            if cell:
                x0, y0, w, h = cell
                uvs_.append((x0 + w * (ins + (1 - 2 * ins) * u), 1 - y0 - h * (1 - (ins + (1 - 2 * ins) * v))))
    for j in range(nv):
        for i in range(nu):
            a = j * (nu + 1) + i; faces.append((a, a + 1, a + nu + 2, a + nu + 1))
    return verts, faces, (uvs_ if cell else None)
def merge(parts):
    V = []; F = []; U = []; has = True
    for part in parts:
        v, f = part[0], part[1]; uv = part[2] if len(part) > 2 else None
        b = len(V); V += v; F += [tuple(i + b for i in q) for q in f]
        if uv is None: has = False
        else: U += uv
    return V, F, (U if has else None)
grid = (14, 10) if LOD == 'full' else (4, 3)
gold_parts = []; hf_parts = []
for k in range(8):
    ring = oct_ring(A, 0)
    a0, a1 = ring[2 * k], ring[2 * k + 1]
    # keep the outward normal pointing away: ring order is clockwise seen from above, so go a1->a0 for u
    for zlo, zhi, tgt, bl in ((ZB, ZBAND, gold_parts, 0.05), (ZBAND, ZT, hf_parts, 0.02)):
        p0 = Vector((a1.x, a1.y, zlo)); p1 = Vector((a0.x, a0.y, zlo)); p2 = Vector((a0.x, a0.y, zhi)); p3 = Vector((a1.x, a1.y, zhi))
        cell = AT.gold_cell(k) if tgt is gold_parts else AT.hf_cell(k)
        v, f, uv = panel('p', 'x', p0, p1, p2, p3, grid[0], grid[1] if zhi - zlo > 1 else max(2, grid[1] - 4), bulge=bl, wob=0.02 if tgt is gold_parts else 0.01, seed=k * 7 + int(zlo * 10), cell=cell, sag=0.09 if tgt is gold_parts else 0.0)
        tgt.append((v, f, uv))
# check normal orientation later via bmesh recalc
def finish(o):
    bm = bmesh.new(); bm.from_mesh(o.data); bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    # make normals point away from the axis
    for f in bm.faces:
        c = f.calc_center_median(); n = f.normal
        if (Vector((c.x, c.y, 0)).dot(Vector((n.x, n.y, 0)))) < 0 and abs(n.z) < 0.7: f.normal_flip()
    bm.normal_update(); bm.to_mesh(o.data); bm.free()
v, f, uv = merge(gold_parts); og = new_part('ds_foil', 'gold', v, f, seed=1, uv=uv); finish(og)
v, f, uv = merge(hf_parts); oh = new_part('ds_band', 'hfilm', v, f, seed=2, uv=uv); finish(oh)

# bottom plate (silver mylar) and a flange under the band
def disc_oct(a, z, name, mat, up):
    ring = oct_ring(a, z)
    v = ring + [Vector((0, 0, z))]; f = [(i, (i + 1) % 16, 16) for i in range(16)] if up else [((i + 1) % 16, i, 16) for i in range(16)]
    return new_part(name, mat, v, f)
disc_oct(A - 0.04, ZB, 'ds_bottom', 'silver', False)
# gold tape: vertical at the 8 corners, ring at the band edge
def tape_box(p0, p1, w, t=0.012):
    d = (p1 - p0); 
    up = Vector((0, 0, 1)); side = d.cross(up)
    if side.length < 1e-6: side = Vector((1, 0, 0))
    side = side.normalized() * w / 2
    n = side.cross(d).normalized() * t if False else Vector((0, 0, 0))
    return p0, p1, side
tv = []; tf = []
def add_tape_strip(a, b, w, out, t=0.015):
    # a flat ribbon from a to b of width w, lying on a plane whose outward normal is out
    side = (b - a).cross(out).normalized() * w / 2
    o = out.normalized() * t
    b0 = len(tv); tv.extend([a - side + o, a + side + o, b + side + o, b - side + o]); tf.append((b0, b0 + 1, b0 + 2, b0 + 3))
ring_top = oct_ring(A + 0.012, 0)
for k in range(8):
    ang = math.radians(90 - 45 * k); out = Vector((math.cos(ang), math.sin(ang), 0))
    a0 = oct_ring(A, 0)[2 * k]; a1 = oct_ring(A, 0)[2 * k + 1]
    # horizontal tapes at ZBAND and at the bottom edge
    for z in (ZBAND, ZB + 0.06, ZT - 0.04):
        add_tape_strip(Vector((a1.x, a1.y, z)), Vector((a0.x, a0.y, z)), 0.05, out, 0.03 if z == ZBAND else 0.02)
    # vertical tape at the corner between face k and k+1
    c = oct_ring(A, 0)[2 * k + 1]
    cd = Vector((c.x, c.y, 0)).normalized()
    add_tape_strip(Vector((c.x, c.y, ZB)), Vector((c.x, c.y, ZT)), 0.06, cd, 0.03)
ot = new_part('ds_tape', 'tape', tv, tf); finish(ot)

# decal panel on quad 1 (between +Y ladder face and +X leg face), on the band: face index of the diagonal toward (1,1)
ang = math.radians(45); out = Vector((math.cos(ang), math.sin(ang), 0)); lat = Vector((out.y, -out.x, 0))
c = out * (A + 0.035) + Vector((0, 0, 2.62)); w, h = 0.46, 0.46
dv = [c - lat * w / 2 - Vector((0, 0, h / 2)), c + lat * w / 2 - Vector((0, 0, h / 2)), c + lat * w / 2 + Vector((0, 0, h / 2)), c - lat * w / 2 + Vector((0, 0, h / 2))]
od = new_part('ds_decal', 'decal', dv, [(0, 1, 2, 3)]); finish(od)
od['decal'] = 1
od.data.uv_layers.new(name='UVMap')
for i, uv in enumerate([(0.02, 0.0), (0.98, 0.0), (0.98, 1.0), (0.02, 1.0)]):
    pass

# engine bell: extended nozzle (lathe), exit ring at z 0.47
def lathe(name, mat, prof, seg=24, cx=0, cy=0, seed=0):
    v = []; f = []
    for (r, z) in prof:
        for s in range(seg):
            a = 2 * math.pi * s / seg; v.append(Vector((cx + r * math.cos(a), cy + r * math.sin(a), z)))
    for i in range(len(prof) - 1):
        for s in range(seg):
            a = i * seg + s; b = i * seg + (s + 1) % seg
            f.append((a, b, b + seg, a + seg))
    return new_part(name, mat, v, f, seed=seed)
bell = lathe('bell', 'dark', [(0.78, 0.47), (0.76, 0.5), (0.70, 0.62), (0.58, 0.82), (0.46, 1.0), (0.40, 1.05)], 24 if LOD == 'full' else 12)
finish(bell)
# inner side of bell
binner = lathe('bell_in', 'dark', [(0.40, 1.05), (0.34, 1.0), (0.50, 0.8), (0.70, 0.55), (0.74, 0.47)], 24 if LOD == 'full' else 12)
# silver mylar skirt hanging under the stage around the bell (11842: blue-silver foil)
skirt = lathe('ds_skirt', 'silver', [(1.15, 1.0), (1.30, 0.80), (1.20, 0.72)], 16 if LOD == 'full' else 8)

# ---- quad bays: recess + hardware.  face directions in Blender axes: +Y = ladder, quad 1 = (+X,+Y) LRV, quad 4 = (-X,+Y) MESA, quad 2 = (+X,-Y) SEQ, quad 3 = (-X,-Y)
def quad_frame(qx, qy):
    out = Vector((qx, qy, 0)).normalized(); lat = Vector((out.y, -out.x, 0)); return out, lat
def frame_boxes(c, lat, out, hw, hh, bw=0.04):
    res = []
    z = Vector((0, 0, 1))
    for sx in (-1, 1): res.append(box_v(c + lat * sx * (hw + bw / 2), lat * bw / 2, out * 0.02, z * (hh + bw)))
    for sz in (-1, 1): res.append(box_v(c + z * sz * (hh + bw / 2), lat * (hw + bw), out * 0.02, z * bw / 2))
    return res
def box_v(c, ex, ey, ez):
    sx = [-1, 1]; v = [c + ex * a + ey * b + ez * d for d in sx for b in sx for a in sx]
    f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return v, f
tape2 = []; dark_parts = []; alu_parts = []; silver_parts = []; gold2 = []; hf2 = []
def blob(c, rx, ry, rz, seed, sub=2, amp=0.35):
    r = random.Random(seed)
    bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=sub if LOD == 'full' else 1, radius=1.0)
    for v in bm.verts:
        k = 1 + amp * (r.random() - 0.5) * 2
        v.co = Vector((v.co.x * rx * k, v.co.y * ry * k, v.co.z * rz * k)) + c
    V = [v.co.copy() for v in bm.verts]; bm.verts.ensure_lookup_table()
    F = [tuple(v.index for v in f.verts) for f in bm.faces]; bm.free()
    return V, F
def sheet(a, b, length, out, seed, wob=0.05, droop=0.5):
    """a hanging/lying foil sheet attached along a-b, hanging `length` outward/down"""
    r = random.Random(seed); nu = 5; nv = 3
    V = []; F = []
    d = (b - a)
    for j in range(nv + 1):
        for i in range(nu + 1):
            u, v = i / nu, j / nv
            p = a + d * u + out * length * v * (1 - droop) + Vector((0, 0, -length * v * droop)) * (1.0 + 0.4 * (r.random() - 0.5))
            p += Vector((0, 0, 0)) + out * wob * (r.random() - 0.5) + d.normalized().cross(Vector((0, 0, 1))) * wob * (r.random() - 0.5)
            V.append(p)
    for j in range(nv):
        for i in range(nu):
            q = j * (nu + 1) + i; F.append((q, q + 1, q + nu + 2, q + nu + 1))
    return V, F
def add_box_between(a, b, w, lst):
    d = (b - a); dn = d.normalized()
    e1 = dn.cross(Vector((0, 0, 1)))
    if e1.length < 1e-4: e1 = Vector((1, 0, 0))
    e1 = e1.normalized() * w; e2 = dn.cross(e1).normalized() * w
    v = [a + e1 + e2, a - e1 + e2, a - e1 - e2, a + e1 - e2, b + e1 + e2, b - e1 + e2, b - e1 - e2, b + e1 - e2]
    lst.append((v, [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]))
# -- Quad 1: the LRV bay, emptied (AS15-88-11866, AS15-88-11882, AS17-134-20480): dark open bay frame, crumpled white-silver blanket remains
#    spilling out, hinge/deployment arms with a reel, tapes hanging
out, lat = quad_frame(1, 1)
cb = out * (A + 0.02) + Vector((0, 0, 1.75))
dark_parts.append(box_v(cb + out * 0.015, lat * 0.5, out * 0.02, Vector((0, 0, 0.5))))
tape2 += frame_boxes(cb + out * 0.015, lat, out, 0.5, 0.5)
for s_ in (-1, 1):
    top = out * (A + 0.05) + lat * s_ * 0.42 + Vector((0, 0, 1.2))
    mid = top + out * 0.40 + Vector((0, 0, -0.30)); end = mid + out * 0.22 + Vector((0, 0, -0.12))
    add_box_between(top, mid, 0.03, alu_parts); add_box_between(mid, end, 0.035, alu_parts)
    v, f = blob(end + Vector((0, 0, 0)), 0.06, 0.09, 0.06, 11 + int(s_), 1); alu_parts.append((v, f))
for k_, (dx, dy, rz, sd) in enumerate(((0.0, 0.0, 0.22, 21), (0.42, 0.18, 0.15, 22), (-0.38, 0.28, 0.13, 23), (0.1, 0.4, 0.10, 24))):
    c_ = out * (A + 0.35 + dy) + lat * dx + Vector((0, 0, 0.45 + rz))
    v, f = blob(c_, 0.38, 0.30, rz, sd, 2, 0.45); silver_parts.append((v, f))
for k_, dx in enumerate((-0.3, 0.1, 0.45)):    # loose tapes and sheets hanging from the bay sill
    a_ = out * (A + 0.03) + lat * dx + Vector((0, 0, 1.2)); b_ = a_ + lat * 0.18
    silver_parts.append(sheet(a_, b_, 0.55, out, 30 + k_, 0.06, 0.8))
# -- Quad 4: the MESA lowered (AS16-113-18331, AS15-88-11866): table hinged at the bottom edge hanging open, equipment box and stowed tools on it, blanket flaps over the edges
out, lat = quad_frame(-1, 1)
cb = out * (A + 0.02) + Vector((0, 0, 1.95))
hf2.append(box_v(cb + out * 0.02, lat * 0.5, out * 0.03, Vector((0, 0, 0.5)))); tape2 += frame_boxes(cb + out * 0.02, lat, out, 0.5, 0.5)
hinge = out * (A + 0.04) + Vector((0, 0, 1.3))
tl = 1.0; ang = math.radians(25)
p_out = out * math.cos(ang) + Vector((0, 0, -math.sin(ang)))
mesa = [hinge - lat * 0.62, hinge + lat * 0.62, hinge + lat * 0.62 + p_out * tl, hinge - lat * 0.62 + p_out * tl]
tab_v = mesa + [p + Vector((0, 0, 0.03)) for p in mesa]
alu_parts.append((tab_v, [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]))
alu_parts.append(box_v(hinge + p_out * 0.5 + Vector((0, 0, 0.14)) + lat * 0.15, lat * 0.3, p_out * 0.22, Vector((0, 0, 0.1))))
alu_parts.append(box_v(hinge + p_out * 0.62 + Vector((0, 0, 0.09)) - lat * 0.3, lat * 0.12, p_out * 0.14, Vector((0, 0, 0.06))))
for s_ in (-1, 1): add_box_between(hinge + lat * s_ * 0.62, hinge + lat * s_ * 0.62 + p_out * tl * 0.9 + Vector((0, 0, -0.45)), 0.015, alu_parts)   # support cables as thin rods
for k_ in range(3):   # blankets hanging off the table's front edge and the bay sill
    a_ = mesa[3] + (mesa[2] - mesa[3]) * (0.08 + 0.3 * k_); b_ = a_ + (mesa[2] - mesa[3]) * 0.22
    gold2.append(sheet(a_, b_, 0.32, p_out, 40 + k_, 0.04, 0.9))
a_ = out * (A + 0.03) + lat * -0.5 + Vector((0, 0, 1.45)); gold2.append(sheet(a_, a_ + lat * 1.0, 0.28, out, 48, 0.05, 0.8))
# -- Quad 2: SEQ bay door hanging open (AS15-87-11841)
out, lat = quad_frame(1, -1)
cb = out * (A + 0.02) + Vector((0, 0, 1.85))
hf2.append(box_v(cb + out * 0.02, lat * 0.5, out * 0.03, Vector((0, 0, 0.5)))); tape2 += frame_boxes(cb + out * 0.02, lat, out, 0.5, 0.5)
hinge = out * (A + 0.03) + Vector((0, 0, 1.22)); ang = math.radians(40)
p_out = out * math.cos(ang) + Vector((0, 0, -math.sin(ang)))
dr = [hinge - lat * 0.62, hinge + lat * 0.62, hinge + lat * 0.62 + p_out * 0.8, hinge - lat * 0.62 + p_out * 0.8]
hf2.append(([*dr, *[p + out * 0.02 + Vector((0, 0, 0.02)) for p in dr]], [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]))
# -- Quad 3 plain, with loose foil flaps
out, lat = quad_frame(-1, -1)
a_ = out * (A + 0.04) + lat * -0.5 + Vector((0, 0, 1.3)); gold2.append(sheet(a_, a_ + lat * 0.7, 0.3, out, 55, 0.05, 0.8))
# -- loose foil flaps hanging from the lower edge of the other faces (drape in the silhouette)
for k in range(8):
    ang_ = math.radians(90 - 45 * k); o_ = Vector((math.cos(ang_), math.sin(ang_), 0)); l_ = Vector((o_.y, -o_.x, 0))
    if k in (7, 1, 5, 3): pass
    for q_ in range(2):
        a_ = o_ * (A + 0.02) + l_ * (-0.6 + 0.7 * q_ + 0.15 * (k % 3)) + Vector((0, 0, ZB + 0.12)); gold2.append(sheet(a_, a_ + l_ * (0.28 + 0.1 * q_), 0.26 + 0.08 * (k % 2), o_, 60 + k * 3 + q_, 0.05, 0.7))
# -- loose foil debris on the ground near the base (z = 0.02 - 0.05): crumpled scraps
for k_ in range(7):
    ang_ = random.Random(70 + k_).uniform(0, 6.28); rr = random.Random(80 + k_).uniform(2.2, 3.4)
    c_ = Vector((math.cos(ang_) * rr, math.sin(ang_) * rr, 0.04))
    v, f = blob(c_, 0.22, 0.17, 0.04, 90 + k_, 1, 0.5); (gold2 if k_ % 2 else silver_parts).append((v, f))
for name, mat, ps in (('ds_bays_dark', 'dark', dark_parts), ('ds_hw', 'alu', alu_parts), ('ds_bays_silver', 'silver', silver_parts), ('ds_flaps', 'gold', gold2), ('ds_door', 'hfilm', hf2), ('ds_tape2', 'tape', tape2)):
    if ps:
        v, f, uv = merge(ps); o = new_part(name, mat, v, f); finish(o)
# ladder-leg plaque (stainless steel) on the front strut, near the top: small slab
plq = Vector((0, 2.6, 2.1)); plq_v, plq_f = box_v(plq, Vector((0.12, 0, 0)), Vector((0, 0.01, 0)), Vector((0, 0, 0.09)))
new_part('plaque', 'alu', plq_v, plq_f)
# ---- optional: Apollo 15's crushed bell (AS15-88-11882, AS15-87-11842): flattened one side, own node
bd = lathe('opt_bell_dented', 'dark', [(0.78, 0.47), (0.76, 0.5), (0.70, 0.62), (0.58, 0.82), (0.46, 1.0), (0.40, 1.05)], 24 if LOD == 'full' else 12)
for v in bd.data.vertices:
    if v.co.z < 0.9 and v.co.x > 0.1:
        t = (0.9 - v.co.z) / 0.43
        v.co.x -= 0.28 * t * max(0, 1 - abs(v.co.y) / 0.7) ; v.co.z += 0.08 * t * max(0, 1 - abs(v.co.y) / 0.7)
bd.data.polygons.foreach_set('use_smooth', [True] * len(bd.data.polygons))

# ---------------------------------------------------------------- 4. split source by material, name nodes
def split_src():
    out = []
    bpy.ops.object.select_all(action='DESELECT'); src.select_set(True); bpy.context.view_layer.objects.active = src
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT'); bpy.ops.mesh.separate(type='MATERIAL'); bpy.ops.object.mode_set(mode='OBJECT')
    return [o for o in bpy.data.objects if o.name.startswith('src')]
parts = split_src()
asc = []; desc = []
for o in parts:
    mat = o.data.materials[0].name if o.data.materials else 'alu'
    o['mat'] = mat
    # split at the descent stage top: ascent faces above ZT
    bm = bmesh.new(); bm.from_mesh(o.data)
    up = [f for f in bm.faces if f.calc_center_median().z > ZT]
    dn = [f for f in bm.faces if f.calc_center_median().z <= ZT]
    for grp, lst, nm in ((up, asc, 'ascent_'), (dn, desc, 'descent_')):
        if not grp: continue
        b2 = bm.copy()
        keep = set(f.index for f in grp); b2.faces.ensure_lookup_table()
        rm = [f for f in b2.faces if f.index not in keep]
        bmesh.ops.delete(b2, geom=rm, context='FACES')
        m2 = bpy.data.meshes.new(nm + mat); b2.to_mesh(m2); b2.free()
        o2 = bpy.data.objects.new(nm + mat, m2); bpy.context.scene.collection.objects.link(o2); o2['mat'] = mat
        lst.append(o2)
    bm.free(); bpy.data.objects.remove(o)
for o in new_objs:
    if o.name.startswith('opt_'): continue
    desc.append(o)
# unify: each object gets one material slot named by o['mat']
def smart_shade(o, angle=35):
    me = o.data
    for p in me.polygons: p.use_smooth = True
    try:
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.shade_smooth(keep_sharp_edges=False)
    except Exception: pass
# ---------------------------------------------------------------- 5. UVs (planar by dominant normal, metres / tile) and vertex colours (dust)
TILE = {'gold': 2.0, 'hfilm': 2.0, 'silver': 2.0, 'dust': 1.0, 'alu': 1.0, 'dark': 1.0, 'tape': 1.0, 'decal': 1.0}
def uvs(o):
    me = o.data; mat = o['mat']; t = TILE[mat]
    if o.get('custom_uv'): return
    for l in list(me.uv_layers): me.uv_layers.remove(l)
    uv = me.uv_layers.new(name='UVMap')
    r = random.Random(hash(o.name) & 0xffff); ox, oy = r.random(), r.random()
    for p in me.polygons:
        n = p.normal
        ax = max(range(3), key=lambda i: abs(n[i]))
        for li in p.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            if mat == 'decal': uv.data[li].uv = (0.0, 0.0); continue
            if ax == 2: u, v = co.x, co.y
            elif ax == 0: u, v = co.y, co.z
            else: u, v = co.x, co.z
            if mat in ('gold', 'hfilm'):
                bx, by, bw, bh = AT.GOLD_BLOCK if mat == 'gold' else AT.HF_BLOCK
                ss = min(1, max(0, (u + 4.8) / 9.6)); tt = min(1, max(0, (v + 4.8) / 9.6))
                uv.data[li].uv = (bx + bw * (0.003 + 0.994 * ss), 1 - (by + bh * (0.003 + 0.994 * (1 - tt))))
            else:
                uv.data[li].uv = (u / t + ox, v / t + oy)
for o in parts: pass
for o in asc + desc: uvs(o)
# decal uv explicit: project on (right, up) as seen from outside
for o in desc:
    if o['mat'] == 'decal':
        me = o.data; uv = me.uv_layers[0]
        ang = math.radians(45); outv = Vector((math.cos(ang), math.sin(ang), 0)); right = -(outv.cross(Vector((0, 0, 1))))
        cc = outv * (A + 0.035) + Vector((0, 0, 2.62))
        for p in me.polygons:
            for li in p.loop_indices:
                co = me.vertices[me.loops[li].vertex_index].co - cc
                uv.data[li].uv = (co.dot(right) / 0.46 + 0.5, co.z / 0.46 + 0.5)
# dust: vertex colour tint by height (ground bounce dust thrown on the lower hardware) , plus overall tint
def tint(o):
    me = o.data; ca = me.color_attributes.new('Col', 'BYTE_COLOR', 'CORNER')
    mat = o['mat']
    for p in me.polygons:
        for li in p.loop_indices:
            z = me.vertices[me.loops[li].vertex_index].co.z
            dust = max(0.0, min(1.0, (0.9 - z) / 0.8)) * (0.6 if mat in ('gold', 'hfilm') else 0.85)
            if mat == 'dust': dust = max(dust, 0.0)
            base = {'alu': (0.82, 0.82, 0.82), 'dark': (1.0, 1.0, 1.0), 'tape': (0.95, 0.78, 0.38), 'dust': (1, 1, 1)}.get(mat, (1, 1, 1))
            reg = (0.56, 0.55, 0.53)
            c = [base[i] * (1 - dust) + reg[i] * dust for i in range(3)]
            ca.data[li].color = (*c, 1)
for o in asc + desc: tint(o)

# ---------------------------------------------------------------- 6. materials
def mk_mat(name, metal, rough, col=(1, 1, 1), cimg=None, nimg=None, oimg=None, tn=1.0):
    m = bpy.data.materials.new('M_' + name); m.use_nodes = True; nt = m.node_tree
    b = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Metallic'].default_value = metal; b.inputs['Roughness'].default_value = rough
    vc = nt.nodes.new('ShaderNodeVertexColor'); vc.layer_name = 'Col'
    if cimg:
        t = nt.nodes.new('ShaderNodeTexImage'); t.image = bpy.data.images.load(f'{TEX}/{cimg}.png'); t.image.colorspace_settings.name = 'sRGB'
        mix = nt.nodes.new('ShaderNodeMix'); mix.data_type = 'RGBA'; mix.blend_type = 'MULTIPLY'; mix.inputs[0].default_value = 1.0
        nt.links.new(t.outputs['Color'], mix.inputs[6]); nt.links.new(vc.outputs['Color'], mix.inputs[7])
        nt.links.new(mix.outputs[2], b.inputs['Base Color'])
    else:
        b.inputs['Base Color'].default_value = (*col, 1)
        mix = nt.nodes.new('ShaderNodeMix'); mix.data_type = 'RGBA'; mix.blend_type = 'MULTIPLY'; mix.inputs[0].default_value = 1.0
        mix.inputs[6].default_value = (*col, 1); nt.links.new(vc.outputs['Color'], mix.inputs[7]); nt.links.new(mix.outputs[2], b.inputs['Base Color'])
    if nimg:
        t = nt.nodes.new('ShaderNodeTexImage'); t.image = bpy.data.images.load(f'{TEX}/{nimg}.png'); t.image.colorspace_settings.name = 'Non-Color'
        nm = nt.nodes.new('ShaderNodeNormalMap'); nm.inputs['Strength'].default_value = tn
        nt.links.new(t.outputs['Color'], nm.inputs['Color']); nt.links.new(nm.outputs['Normal'], b.inputs['Normal'])
    if oimg:
        t = nt.nodes.new('ShaderNodeTexImage'); t.image = bpy.data.images.load(f'{TEX}/{oimg}.png'); t.image.colorspace_settings.name = 'Non-Color'
        sp = nt.nodes.new('ShaderNodeSeparateColor'); nt.links.new(t.outputs['Color'], sp.inputs['Color'])
        nt.links.new(sp.outputs['Green'], b.inputs['Roughness']); nt.links.new(sp.outputs['Blue'], b.inputs['Metallic'])
    return m
MT = {
 'gold': mk_mat('gold', 0.9, 0.22, cimg='gold_c', nimg='gold_n', oimg='gold_orm'),
 'hfilm': mk_mat('hfilm', 0.8, 0.5, cimg='hfilm_c', nimg='hfilm_n', oimg='hfilm_orm'),
 'silver': mk_mat('silver', 0.6, 0.35, cimg='silver_c', nimg='silver_n', oimg='silver_orm'),
 'alu': mk_mat('alu', 0.85, 0.42, col=(0.80, 0.80, 0.80)),
 'dark': mk_mat('dark', 0.2, 0.5, col=(0.065, 0.065, 0.068)),
 'tape': mk_mat('tape', 0.9, 0.3, col=(0.95, 0.78, 0.38)),
 'dust': mk_mat('dust', 0.0, 0.95, cimg='dust_c', nimg='dust_n', tn=1.0),
 'decal': mk_mat('decal', 0.0, 0.6, cimg='decal_c'),
}
for o in asc + desc + [bd]:
    o.data.materials.clear()
for m in list(bpy.data.materials):
    if not m.name.startswith('M_'): bpy.data.materials.remove(m)
for m in MT.values(): m.name = m.name[2:]
for o in asc + desc + [bd]:
    o.data.materials.clear(); o.data.materials.append(MT[o['mat'] if 'mat' in o.keys() else 'dark'])
# shading: smooth where source is smooth; flat panels keep their normals via auto smooth by angle
def shade(o):
    for p in o.data.polygons: p.use_smooth = True
for o in asc + desc + [bd]:
    shade(o)
    if hasattr(o.data, 'use_auto_smooth'): o.data.use_auto_smooth = False

# ---------------------------------------------------------------- 7. hierarchy
root = bpy.data.objects.new('lm', None); bpy.context.scene.collection.objects.link(root)
dnode = bpy.data.objects.new('descent', None); anode = bpy.data.objects.new('ascent', None)
for n in (dnode, anode): bpy.context.scene.collection.objects.link(n); n.parent = root
for o in desc: o.parent = dnode
for o in asc: o.parent = anode
bd.parent = dnode; bd.name = 'opt_bell_dented'
# merge same-name slots (one object per material per node)
def merge_group(lst, node, prefix):
    by = {}
    for o in lst: by.setdefault(o['mat'], []).append(o)
    for mat, os_ in by.items():
        bpy.ops.object.select_all(action='DESELECT')
        for o in os_: o.select_set(True)
        bpy.context.view_layer.objects.active = os_[0]
        if len(os_) > 1: bpy.ops.object.join()
        j = bpy.context.active_object; j.name = f'{prefix}_{mat}'; j.parent = node; j['mat'] = mat
merge_group(desc, dnode, 'descent')
merge_group(asc, anode, 'ascent')
# decimation pass (light)
if LOD == 'light':
    for o in bpy.data.objects:
        if o.type == 'MESH' and not o.name.startswith('opt_'):
            md = o.modifiers.new('d', 'DECIMATE'); md.ratio = float(os.environ.get('LIGHT_RATIO', '0.35'))
else:
    for o in bpy.data.objects:
        if o.type == 'MESH' and not o.name.startswith('opt_'):
            md = o.modifiers.new('d', 'DECIMATE'); md.ratio = float(os.environ.get('FULL_RATIO', '0.55')); md.use_collapse_triangulate = True
if 'NODEC' in os.environ:
    for o in bpy.data.objects:
        if o.type == 'MESH':
            for m in list(o.modifiers): o.modifiers.remove(m)
tris = 0
dg = bpy.context.evaluated_depsgraph_get()
for o in bpy.data.objects:
    if o.type == 'MESH' and not o.name.startswith('opt_'):
        e = o.evaluated_get(dg); me = e.to_mesh(); tris += sum(len(p.vertices) - 2 for p in me.polygons); e.to_mesh_clear()
print('LM tris', tris, 'objects', len([o for o in bpy.data.objects if o.type == 'MESH']))
out = W + ('/lm.blend' if LOD == 'full' else '/lm_light.blend')
bpy.ops.wm.save_as_mainfile(filepath=out)
if os.environ.get('DBG'):
    for o in bpy.data.objects:
        pass
