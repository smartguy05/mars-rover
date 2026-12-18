# blender -b --factory-startup --python alsep_build.py -- <full|light>
# Builds the Apollo 15-17 surface-hardware library (flag + ALSEP experiments + Apollo 16 extras) at true size.
# Blender axes while building: X east, Y north, Z up (glTF export turns that into the game's +Y up, -Z north, +X east).
# Each top-level Empty is one item, origin on the ground at its placement point; pivots (aim_*) point along local +Z here
# (= +Y in the game) at rest.  Sources for every dimension: work/models/alsep/SOURCES.md
import bpy, bmesh, math, sys, os, random
from mathutils import Vector, Matrix, Euler

LOD = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else 'full'
LIGHT = LOD == 'light'
W = '/home/anthony/Code/mars/work/models/alsep'
TEX = W + ('/tex_light' if LIGHT else '/tex')
def N(full, light): return light if LIGHT else full

bpy.ops.wm.read_factory_settings(use_empty=True)

# ------------------------------------------------------------------ materials (shared by name across all items)
def load_img(name, colour=False):
    im = bpy.data.images.load(f'{TEX}/{name}'); im.colorspace_settings.name = 'sRGB' if colour else 'Non-Color'; return im

def make_mat(name, rgb, rough, metal, cimg=None, nimg=None, nstr=1.0, double=False, oimg=None):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; b = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Base Color'].default_value = (*rgb, 1); b.inputs['Roughness'].default_value = rough; b.inputs['Metallic'].default_value = metal
    if cimg:
        t = nt.nodes.new('ShaderNodeTexImage'); t.image = load_img(cimg, True); nt.links.new(t.outputs['Color'], b.inputs['Base Color'])
    if nimg:
        t = nt.nodes.new('ShaderNodeTexImage'); t.image = load_img(nimg); nm = nt.nodes.new('ShaderNodeNormalMap'); nm.inputs['Strength'].default_value = nstr
        nt.links.new(t.outputs['Color'], nm.inputs['Color']); nt.links.new(nm.outputs['Normal'], b.inputs['Normal'])
    if oimg:   # glTF ORM: G roughness, B metallic (as the LM's foil)
        t = nt.nodes.new('ShaderNodeTexImage'); t.image = load_img(oimg); sp = nt.nodes.new('ShaderNodeSeparateColor'); nt.links.new(t.outputs['Color'], sp.inputs['Color'])
        nt.links.new(sp.outputs['Green'], b.inputs['Roughness']); nt.links.new(sp.outputs['Blue'], b.inputs['Metallic'])
    m.use_backface_culling = not double
    return m

# metal values follow the LM (lm_build.py MT): gold 0.9 / 0.22, silver foil 0.6 / 0.35, alu 0.85 / 0.42
MAT = {
    'gold_kapton':   make_mat('gold_kapton', (0.9, 0.7, 0.35), 0.22, 0.9, 'gold_c.png', 'gold_n.png', 1.0, True, 'gold_orm.png'),
    'silver_mylar':  make_mat('silver_mylar', (0.80, 0.80, 0.82), 0.30, 0.8, None, 'silver_n.png', 0.45, True),
    'white_paint':   make_mat('white_paint', (0.62, 0.62, 0.60), 0.55, 0.0),
    'black_rtg':     make_mat('black_rtg', (0.035, 0.035, 0.04), 0.55, 0.35),
    'anodised_alu':  make_mat('anodised_alu', (0.80, 0.80, 0.80), 0.42, 0.85),
    'gold_anodised': make_mat('gold_anodised', (0.78, 0.60, 0.26), 0.38, 0.8),
    'copper_ribbon': make_mat('copper_ribbon', (0.62, 0.26, 0.10), 0.35, 0.7),
    'dark_steel':    make_mat('dark_steel', (0.09, 0.09, 0.10), 0.35, 0.5),
    'flag_cloth':    make_mat('flag_cloth', (0.8, 0.8, 0.8), 0.85, 0.0, 'flag_c.png', None, 1.0, True),
}

# ------------------------------------------------------------------ geometry builder
ALL = []
class Item:
    """One Empty (an item or a pivot) collecting geometry per material; build() turns each bmesh into a mesh object."""
    def __init__(self, name, parent=None, loc=(0, 0, 0)):
        self.empty = bpy.data.objects.new(name, None); bpy.context.scene.collection.objects.link(self.empty)
        self.empty.empty_display_type = 'PLAIN_AXES'
        if parent: self.empty.parent = parent.empty
        self.empty.location = loc
        self.bms = {}; self.name = name; ALL.append(self)
    def bm(self, mat):
        if mat not in self.bms: self.bms[mat] = bmesh.new()
        return self.bms[mat]
    def child(self, name, loc=(0, 0, 0)): return Item(name, self, loc)
    # --- primitives (centre/endpoints in the item's frame)
    def box(self, mat, size, c, rot=(0, 0, 0)):
        M = Matrix.Translation(c) @ Euler(rot).to_matrix().to_4x4() @ Matrix.Diagonal((*size, 1))
        bmesh.ops.create_cube(self.bm(mat), size=1.0, matrix=M)
    def cyl(self, mat, r0, r1, a, b, seg=12, cap=True):
        a, b = Vector(a), Vector(b); d = b - a
        if d.length < 1e-6: return
        q = d.to_track_quat('Z', 'Y'); M = Matrix.Translation((a + b) / 2) @ q.to_matrix().to_4x4()
        bmesh.ops.create_cone(self.bm(mat), cap_ends=cap, cap_tris=False, segments=seg, radius1=r0, radius2=r1, depth=d.length, matrix=M)
    def tube(self, mat, a, b, r, seg=6): self.cyl(mat, r, r, a, b, seg)
    def sphere(self, mat, r, c, seg=10, sc=(1, 1, 1)):
        M = Matrix.Translation(c) @ Matrix.Diagonal((*sc, 1))
        bmesh.ops.create_uvsphere(self.bm(mat), u_segments=seg, v_segments=max(4, seg // 2), radius=r, matrix=M)
    def blob(self, mat, c, d, r, elong=1.5, seg=10):
        d = Vector(d).normalized(); q = d.to_track_quat('Z', 'Y')
        M = Matrix.Translation(c) @ q.to_matrix().to_4x4() @ Matrix.Diagonal((r, r, r * elong, 1))
        bmesh.ops.create_uvsphere(self.bm(mat), u_segments=seg, v_segments=max(4, seg // 2), radius=1.0, matrix=M)
    def mesh(self, mat, verts, faces):
        bm = self.bm(mat); vs = [bm.verts.new(v) for v in verts]
        for f in faces:
            try: bm.faces.new([vs[i] for i in f])
            except ValueError: pass
    def lathe(self, mat, prof, seg=16, c=(0, 0, 0)):
        """prof: [(r, z), ...] revolved about the local Z axis."""
        bm = self.bm(mat); rings = []
        for r, z in prof:
            rings.append([bm.verts.new((c[0] + r * math.cos(2 * math.pi * k / seg), c[1] + r * math.sin(2 * math.pi * k / seg), c[2] + z)) for k in range(seg)])
        for i in range(len(rings) - 1):
            for k in range(seg):
                a, b = rings[i][k], rings[i][(k + 1) % seg]; c2, d = rings[i + 1][(k + 1) % seg], rings[i + 1][k]
                try: bm.faces.new([a, b, c2, d] if prof[i][0] > 0 or prof[i + 1][0] > 0 else [a, b, c2])
                except ValueError: pass
        for ring, (r, z) in ((rings[0], prof[0]), (rings[-1], prof[-1])):
            if r > 1e-6:
                try: bm.faces.new(ring)
                except ValueError: pass
    def finish(self):
        for k in self.empty.children: pass
        for mname, bm in self.bms.items():
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            uvl = bm.loops.layers.uv.verify() if mname != 'flag_cloth' else (bm.loops.layers.uv.active or bm.loops.layers.uv.verify())
            if mname != 'flag_cloth':
                sc = 1.4
                for f in bm.faces:
                    n = f.normal; ax = max(range(3), key=lambda i: abs(n[i])); u, v = [(1, 2), (0, 2), (0, 1)][ax]
                    for l in f.loops: l[uvl].uv = (l.vert.co[u] * sc, l.vert.co[v] * sc)
            me = bpy.data.meshes.new(f'{self.name}_{mname}'); bm.to_mesh(me); bm.free()
            for p in me.polygons: p.use_smooth = mname == 'flag_cloth' or mname.endswith('#smooth')
            me.materials.append(MAT[mname.split('#')[0]])
            o = bpy.data.objects.new(f'{self.name}__{mname}', me); bpy.context.scene.collection.objects.link(o); o.parent = self.empty
        self.bms = {}
        for c in list(self.empty.children):
            pass

ITEMS = []
def item(name): it = Item(name); ITEMS.append(it); return it
def pivots(it): return [c for c in bpy.data.objects if c.parent == it.empty and c.type == 'EMPTY']

# ------------------------------------------------------------------ the flag (Lunar Flag Assembly)
def tri(x): return abs(((x + 0.5) % 1.0) - 0.5) * 2.0
def build_flag_nodes():
    it = item('flag')
    r = 0.0111; top = 2.05                                    # pole 0.876 in dia (ALSJ a16FlagStillAloft); anodised aluminium (silver-white in AS16-113-18343, AS17-134-20380)
    it.cyl('anodised_alu', r, r, (0, 0, -0.35), (0, 0, 0.52), N(12, 8))
    it.cyl('dark_steel', r * 1.3, r * 1.3, (0, 0, 0.52), (0, 0, 0.64), N(12, 8))      # grey coupling sleeve between the two staff sections
    it.cyl('anodised_alu', r, r, (0, 0, 0.64), (0, 0, top + 0.02), N(12, 8))
    it.sphere('anodised_alu', r * 1.4, (0, 0, top + 0.03), N(8, 6))
    zr = top - 0.03; L = 1.52                                  # horizontal rod through the top hem, hinged on the pole
    it.box('anodised_alu', (0.05, 0.035, 0.05), (0.0, 0.0, zr))                          # hinge block
    it.cyl('anodised_alu', 0.0085, 0.0085, (0.02, 0, zr), (L + 0.05, 0, zr), N(10, 6))
    it.sphere('anodised_alu', 0.012, (L + 0.055, 0, zr), 6)
    for k, (x0, x1) in enumerate(((0.07, 0.5), (0.56, 1.0), (1.06, 1.48))):         # the hem sleeve in three runs, rod bare between
        it.cyl('white_paint', 0.0125, 0.0125, (x0, 0, zr), (x1, 0, zr), N(10, 6))
    def cloth(c, w, h, seed):
        nx, ny = N(72, 24), N(16, 6); rnd = random.Random(seed)
        pleats = [(rnd.uniform(0.04, 0.96), rnd.uniform(0.012, 0.03) * (1 if rnd.random() < 0.5 else -1), rnd.uniform(0.02, 0.06)) for _ in range(9)]
        diag = [(rnd.uniform(-0.4, 1.4), rnd.uniform(-0.5, 0.5), rnd.uniform(0.006, 0.016) * (1 if rnd.random() < 0.5 else -1)) for _ in range(6)]
        edge = [rnd.uniform(0, 6.28) for _ in range(3)]
        bm = c.bm('flag_cloth'); uvl = bm.loops.layers.uv.verify(); vs = []
        for j in range(ny + 1):
            for i in range(nx + 1):
                u = i / nx; v = j / ny
                y = 0.0
                for (pu, amp, wd) in pleats:                     # long stowage pleats, deeper toward the free edge, tent-shaped creases
                    d = (u - pu) / wd; y += amp * (0.25 + 0.9 * v) * max(0.0, 1 - abs(d)) * (1 if d >= 0 else 1)
                for (a_, b_, amp) in diag:                       # diagonal creases
                    d = (u * 1.0 + b_ * v - a_ * 0.35) / 0.05; y += amp * max(0.0, 1 - abs(((d + 1) % 2) - 1) * 1.0) * (0.3 + v)
                y += 0.006 * math.sin(u * 40 + v * 7 + edge[0]) * v
                x = u * w - 0.012 * abs(y) / 0.03 * (0.5 + v) + 0.04
                z = top - 0.03 - 0.012 - v * h * (1 - 0.012 * abs(y) / 0.03)
                z -= (0.012 * math.sin(u * 21 + edge[1]) + 0.008 * math.sin(u * 55 + edge[2])) * (v ** 3) * 1.0   # rippled lower edge
                vs.append(bm.verts.new((x, y, z)))
        for j in range(ny):
            for i in range(nx):
                a = j * (nx + 1) + i; f = bm.faces.new([vs[a], vs[a + 1], vs[a + nx + 2], vs[a + nx + 1]])
                for l in f.loops:
                    idx = vs.index(l.vert); l[uvl].uv = ((idx % (nx + 1)) / nx, 1 - (idx // (nx + 1)) / ny)
    c1 = it.child('cloth'); cloth(c1, 1.50, 0.91, 7)                 # 3 x 5 ft: Apollo 15, 16 (ALSJ a15FlagDeployment)
    c2 = it.child('opt_cloth_large'); cloth(c2, 1.80, 1.09, 11)      # Apollo 17: ~20 % larger each way (same source)
    return it

# ------------------------------------------------------------------ central station + antenna
def build_station():
    it = item('station')
    bw, bd, z0, z1 = 0.44, 0.38, 0.06, 0.52
    it.box('white_paint', (0.54, 0.47, 0.035), (0, 0, 0.0425))                                # primary structure tray (white in AS17-134-20491)
    for sx in (-1, 1):
        for sy in (-1, 1): it.box('anodised_alu', (0.05, 0.05, 0.025), (sx * 0.25, sy * 0.21, 0.0125))
    it.box('gold_kapton', (bw, bd, z1 - z0), (0, 0, (z0 + z1) / 2))                           # thermal bag, gold on every side
    for sx in (-1, 1): it.box('gold_kapton', (0.012, bd + 0.04, z1 - z0 + 0.03), (sx * (bw / 2 + 0.012), 0, (z0 + z1) / 2 + 0.01), (0, 0, 0.04 * sx))
    for sy in (-1, 1): it.box('gold_kapton', (bw + 0.04, 0.012, z1 - z0 + 0.03), (0, sy * (bd / 2 + 0.012), (z0 + z1) / 2 + 0.01), (0.03 * sy, 0, 0))
    for sx in (-1, 1):                                                                         # white retainer corner posts raising the sunshield
        for sy in (-1, 1): it.cyl('white_paint', 0.009, 0.009, (sx * 0.26, sy * 0.225, z0), (sx * 0.26, sy * 0.225, 0.6), N(8, 5))
    zd = 0.6                                                                                   # sunshield deck: raised on the posts, white, with a lip
    it.box('white_paint', (0.60, 0.52, 0.016), (0, 0, zd))
    for sy in (-1, 1): it.box('anodised_alu', (0.60, 0.012, 0.03), (0, sy * 0.266, zd + 0.01))
    for sx in (-1, 1): it.box('anodised_alu', (0.012, 0.52, 0.03), (sx * 0.306, 0, zd + 0.01))
    rnd = random.Random(3)
    for k in range(N(8, 5)):                                                                   # white brackets, as on AS15-86-11592 / AS17-134-20491
        x, y = rnd.uniform(-0.24, 0.16), rnd.uniform(-0.2, 0.2); h = rnd.uniform(0.04, 0.11)
        it.box('white_paint', (rnd.uniform(0.02, 0.08), rnd.uniform(0.012, 0.08), h), (x, y, zd + 0.008 + h / 2), (0, 0, rnd.uniform(-0.5, 0.5)))
        if k % 3 == 0: it.sphere('copper_ribbon', 0.011, (x, y, zd + 0.008 + h + 0.01), 6)    # red knob caps
    it.box('copper_ribbon', (0.12, 0.03, 0.02), (0.05, -0.1, zd + 0.02), (0, 0, 0.2))        # curved reflector trays seen on top of the deck
    it.box('gold_kapton', (0.1, 0.07, 0.04), (-0.12, 0.12, zd + 0.03))
    # mast beside the box on +X/+Y: a silver pole to the gimbal, the aiming mechanism (stacked white blocks with red knobs), then the antenna
    gx, gy, gz = 0.33, 0.13, 1.12
    it.cyl('anodised_alu', 0.011, 0.011, (gx, gy, 0.0), (gx, gy, gz - 0.14), N(10, 6))
    it.box('white_paint', (0.05, 0.05, 0.012), (gx, gy, 0.012))
    for k, zz in enumerate((gz - 0.14, gz - 0.08, gz - 0.03)):
        it.box('white_paint', (0.07 - 0.01 * k, 0.05, 0.05), (gx, gy, zz + 0.025), (0, 0, 0.3 * k))
        it.sphere('copper_ribbon', 0.011, (gx + 0.045, gy, zz + 0.03), 6); it.sphere('copper_ribbon', 0.011, (gx - 0.045, gy + 0.01, zz + 0.02), 6)
    it.cyl('anodised_alu', 0.03, 0.03, (gx - 0.05, gy, gz), (gx + 0.05, gy, gz), N(12, 8))
    p = it.child('aim_antenna', (gx, gy, gz))
    p.cyl('white_paint', 0.02, 0.02, (0, 0, -0.1), (0, 0, 0.50), N(14, 8))                   # helix 3.8 cm dia, 58 cm long (RP-1036)
    p.cyl('white_paint', 0.02, 0.008, (0, 0, 0.50), (0, 0, 0.58), N(14, 8))
    p.cyl('anodised_alu', 0.032, 0.032, (0, 0, -0.12), (0, 0, -0.085), N(12, 8))
    return it

# ------------------------------------------------------------------ RTG
def build_rtg():
    it = item('rtg')
    it.box('anodised_alu', (0.50, 0.40, 0.03), (0, 0, 0.045)); it.box('anodised_alu', (0.54, 0.05, 0.03), (0, -0.2, 0.015)); it.box('anodised_alu', (0.54, 0.05, 0.03), (0, 0.2, 0.015))
    z0, z1 = 0.06, 0.52                                                                         # 40.6 cm over the fins, 46 cm tall (RP-1036)
    it.cyl('black_rtg', 0.085, 0.085, (0, 0, z0), (0, 0, z1), N(16, 10))
    it.cyl('black_rtg', 0.10, 0.10, (0, 0, z0), (0, 0, z0 + 0.03), N(16, 10)); it.cyl('black_rtg', 0.10, 0.10, (0, 0, z1 - 0.03), (0, 0, z1), N(16, 10))
    nf = 8
    for k in range(nf):
        a = 2 * math.pi * k / nf
        it.box('black_rtg', (0.118, 0.004, z1 - z0 - 0.03), Vector((math.cos(a) * 0.145, math.sin(a) * 0.145, (z0 + z1) / 2)), (0, 0, a))
    it.box('anodised_alu', (0.05, 0.05, 0.02), (0, 0, z1 + 0.01))
    return it

# ------------------------------------------------------------------ passive seismometer: tall silver-wrapped can on a flat blanket
def build_pse():
    it = item('pse')
    seg = N(64, 24); nr = N(12, 5); R0, R1 = 0.15, 0.50                                         # blanket ~1.0 m across (AS15-86-11590/91; size from the photo, not a document)
    rnd = random.Random(5); bm = it.bm('silver_mylar#smooth'); rings = []
    ph = [rnd.uniform(0, 6.28) for _ in range(4)]
    for j in range(nr + 1):
        t = j / nr; r = R0 + (R1 - R0) * t; ring = []
        for k in range(seg):
            a = 2 * math.pi * k / seg
            z = 0.012 + 0.03 * (1 - t) ** 2 + 0.006 * math.sin(a * 6 + ph[0]) * t + 0.004 * math.sin(a * 13 + 3 * t + ph[1]) * t + 0.003 * math.sin(a * 3 - 5 * t + ph[2])
            z += 0.007 * abs(math.sin(a * 8)) ** 3 * t                                        # a few radial seams standing proud
            ring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), z)))
        rings.append(ring)
    for j in range(nr):
        for k in range(seg): bm.faces.new([rings[j][k], rings[j][(k + 1) % seg], rings[j + 1][(k + 1) % seg], rings[j + 1][k]])
    it.lathe('silver_mylar#smooth', [(0.135, 0.03), (0.138, 0.08), (0.125, 0.46), (0.115, 0.47), (0.0, 0.47)], N(28, 14))    # can: tapering, wrapped in aluminised Mylar
    it.cyl('dark_steel', 0.128, 0.128, (0, 0, 0.44), (0, 0, 0.455), N(24, 12))
    it.cyl('anodised_alu', 0.004, 0.004, (0.0, 0.0, 0.47), (0, 0, 0.66), 5); it.box('white_paint', (0.05, 0.005, 0.04), (0.025, 0, 0.64))
    return it

# ------------------------------------------------------------------ lunar surface magnetometer (AS16-113-18374, AS15-86-11588/89)
def build_lsm():
    it = item('lsm')
    it.box('white_paint', (0.30, 0.22, 0.14), (0, 0, 0.09)); it.box('white_paint', (0.32, 0.24, 0.015), (0, 0, 0.018))
    for k in range(3): it.box('anodised_alu', (0.22, 0.004, 0.02), (0, -0.112, 0.06 + 0.03 * k))   # louvres
    hub = Vector((0, 0, 0.17))
    it.box('gold_kapton', (0.28, 0.28, 0.012), hub, (0.04, 0, 0.3))                                 # gold hub plate (A16)
    it.cyl('anodised_alu', 0.007, 0.007, hub, hub + Vector((0.02, 0, 0.34)), 5)                       # centre mast / gnomon
    cov = it.child('opt_cover_white', (0, 0, 0)); cov.sphere('white_paint', 0.11, (0, 0, 0.21), N(14, 8), (1, 1, 0.75))   # Apollo 15: a white puffy cover over the hub
    e = math.asin(1 / math.sqrt(3))                                                                  # three orthogonal booms: each 35.26 deg above horizontal, 120 deg apart
    A = 0.9
    for k in range(3):
        a = math.radians(30 + 120 * k); d = Vector((math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)))
        end = hub + d * A
        it.cyl('gold_kapton', 0.036, 0.03, hub + d * 0.03, hub + d * 0.25, N(10, 6)); it.cyl('gold_kapton', 0.026, 0.022, hub + d * 0.25, end - d * 0.05, N(10, 6))
        it.blob('white_paint', end, d, 0.045, 1.6, N(10, 6))                                          # sensor head, white cloth-covered
        it.tube('copper_ribbon', hub + d * 0.04 + Vector((0, 0, 0.03)), hub + d * 0.5 + Vector((0.02, 0.0, -0.1)), 0.006, 4)
    return it

# ------------------------------------------------------------------ solar wind spectrometer (AS15-86-11593/94)
def build_sws():
    it = item('sws')
    for sx in (-1, 1):
        for sy in (-1, 1):
            knee = Vector((sx * 0.20, sy * 0.19, 0.17)); foot = Vector((sx * 0.30, sy * 0.28, 0.0))
            it.tube('anodised_alu', Vector((sx * 0.13, sy * 0.12, 0.28)), knee, 0.008, 5); it.tube('anodised_alu', knee, foot, 0.008, 5)
            it.cyl('anodised_alu', 0.035, 0.035, foot + Vector((0, 0, 0.004)), foot + Vector((0, 0, 0.012)), N(10, 6))
    it.box('white_paint', (0.30, 0.28, 0.20), (0, 0, 0.30))
    for z in (0.24, 0.30, 0.36): it.box('white_paint', (0.31, 0.29, 0.006), (0, 0, z))               # the quilted white blanket
    it.cyl('white_paint', 0.13, 0.13, (0, 0, 0.40), (0, 0, 0.47), 8)                                   # octagonal sensor head, 34.5 cm overall
    it.cyl('anodised_alu', 0.13, 0.07, (0, 0, 0.47), (0, 0, 0.51), 8)
    it.box('copper_ribbon', (0.07, 0.025, 0.07), (0.125, 0, 0.45), (0, 0, 0.0))
    it.tube('anodised_alu', (0.15, 0.12, 0.40), (0.15, 0.12, 0.64), 0.004, 4)                           # gnomon
    return it

# ------------------------------------------------------------------ suprathermal ion detector on its ground screen (AS15-86-11595/96)
def build_side():
    it = item('side')
    it.box('white_paint', (0.50, 0.50, 0.004), (0, 0, 0.002))
    for k in range(N(11, 5)):
        x = -0.25 + 0.5 * k / (N(11, 5) - 1); it.box('dark_steel', (0.004, 0.5, 0.003), (x, 0, 0.0055)); it.box('dark_steel', (0.5, 0.004, 0.003), (0, x, 0.0055))
    it.tube('anodised_alu', (-0.1, 0.0, 0.0), (-0.1, 0.0, 0.2), 0.01, 5); it.tube('anodised_alu', (0.1, 0.0, 0.0), (0.1, 0.0, 0.2), 0.01, 5)
    it.box('white_paint', (0.24, 0.20, 0.15), (0, 0, 0.29), (0.9, 0, 0))                                 # tilted instrument box (5750 cm3 stowed)
    it.box('anodised_alu', (0.22, 0.012, 0.18), (0, 0.11, 0.33), (0.9, 0, 0))
    it.box('copper_ribbon', (0.1, 0.1, 0.01), (0.05, 0.25, 0.02))
    return it

def build_ccig():
    it = item('ccig')      # small instrument ~0.2 m (AS15-86-11597): round base pad, small electronics box, the gauge cylinder with its aperture, a sunshade
    it.cyl('white_paint', 0.09, 0.09, (0, 0, 0.0), (0, 0, 0.012), N(14, 8))
    it.box('white_paint', (0.10, 0.07, 0.09), (-0.02, 0.0, 0.057))
    it.cyl('anodised_alu', 0.026, 0.026, (0.03, 0.0, 0.085), (0.15, 0.0, 0.085), N(12, 8))             # gauge body lying toward +X
    it.cyl('dark_steel', 0.02, 0.02, (0.15, 0.0, 0.085), (0.152, 0.0, 0.085), N(12, 8))                # the aperture
    it.box('white_paint', (0.16, 0.12, 0.006), (0.04, 0.0, 0.17), (0, -0.25, 0))                      # sunshade on two posts
    it.tube('anodised_alu', (-0.03, 0.04, 0.1), (-0.03, 0.04, 0.165), 0.004, 4); it.tube('anodised_alu', (-0.03, -0.04, 0.1), (-0.03, -0.04, 0.165), 0.004, 4)
    it.box('copper_ribbon', (0.1, 0.02, 0.003), (-0.12, 0.0, 0.003))
    return it

# ------------------------------------------------------------------ heat-flow electronics and probe emplacement
def build_hfe():
    it = item('hfe')
    for sx in (-1, 1):
        for sy in (-1, 1): it.tube('anodised_alu', (sx * 0.1, sy * 0.1, 0.0), (sx * 0.1, sy * 0.1, 0.05), 0.008, 5)
    it.box('white_paint', (0.24, 0.25, 0.28), (0, 0, 0.19))                                          # 24 x 25 x 28 cm (RP-1036)
    it.box('gold_kapton', (0.25, 0.26, 0.06), (0, 0, 0.065))
    it.box('anodised_alu', (0.12, 0.02, 0.03), (0, -0.13, 0.28))
    it.tube('anodised_alu', (0.08, 0.08, 0.33), (0.08, 0.08, 0.55), 0.004, 4)
    return it

def build_probe():
    it = item('probe')
    it.cyl('white_paint', 0.0175, 0.0175, (0, 0, -0.35), (0, 0, 0.12), N(10, 6))                     # fibreglass borestem, ~10 cm left standing (ALSJ)
    it.cyl('anodised_alu', 0.022, 0.022, (0, 0, 0.12), (0, 0, 0.14), N(10, 6))
    it.box('copper_ribbon', (0.035, 0.18, 0.004), (0, 0.1, 0.01))
    return it

# ------------------------------------------------------------------ laser ranging retroreflector (Apollo 15: 300 cubes)
def build_lrrr():
    it = item('lrrr')
    it.box('anodised_alu', (0.70, 0.55, 0.02), (0, 0, 0.01))
    for sx in (-1, 1): it.tube('anodised_alu', (sx * 0.28, 0.0, 0.02), (sx * 0.28, 0.0, 0.20), 0.012, 6)
    it.tube('anodised_alu', (-0.28, 0, 0.20), (0.28, 0, 0.20), 0.01, 6)
    # sun compass + gnomon on the base plate (white dial with a bent wire, AS15-85-11468)
    it.cyl('white_paint', 0.05, 0.05, (0.0, -0.20, 0.02), (0.0, -0.20, 0.035), N(14, 8)); it.tube('anodised_alu', (0.0, -0.20, 0.035), (0.0, -0.20, 0.22), 0.004, 4)
    it.tube('anodised_alu', (0.0, -0.20, 0.22), (0.0, -0.17, 0.22), 0.004, 4)
    p = it.child('aim_array', (0, 0, 0.22))
    L, Wd, T = 1.04, 0.64, 0.03       # 300 corner cubes in 15 hex-staggered rows of 20: ~1.04 x 0.64 m (overall size recalled, see SOURCES)
    seg = N(6, 3)
    p.box('anodised_alu', (L + 0.02, 0.02, 0.05), (0, Wd / 2 + 0.005, -0.012)); p.box('anodised_alu', (L + 0.02, 0.02, 0.05), (0, -Wd / 2 - 0.005, -0.012))
    p.box('anodised_alu', (0.02, Wd, 0.05), (L / 2 + 0.01, 0, -0.012)); p.box('anodised_alu', (0.02, Wd, 0.05), (-L / 2 - 0.01, 0, -0.012))
    px = L / 20.0; py = px * 0.866; cups = []
    for j in range(15):
        for i in range(20):
            cups.append(((i - 9.5) * px + (px / 4 if j % 2 else -px / 4), (j - 7) * py))
    assert len(cups) == 300
    if LIGHT:
        p.box('anodised_alu', (L, Wd, T), (0, 0, -T / 2))
        for x, y in cups: p.cyl('dark_steel', 0.0185, 0.0185, (x, y, 0.0004), (x, y, 0.0009), seg, True)
    else:
        p.box('anodised_alu#slab', (L, Wd, 0.02), (0, 0, -0.01))                            # drilled through by a boolean in finish_lrrr()
        p.box('dark_steel', (L, Wd, 0.004), (0, 0, -0.022))
        bm = p.bm('dark_steel')
        for x, y in cups:                                                                    # the corner cube at the bottom of each cup: three faces meeting in a point
            ring = [bm.verts.new((x + 0.0185 * math.cos(2 * math.pi * k / 3), y + 0.0185 * math.sin(2 * math.pi * k / 3), -0.02)) for k in range(3)]
            c = bm.verts.new((x, y, -0.036))
            for k in range(3): bm.faces.new([ring[(k + 1) % 3], ring[k], c])
    LRRR_CUPS.extend(cups)
    return it

LRRR_CUPS = []
def finish_lrrr():
    if LIGHT: return
    slab = bpy.data.objects['aim_array__anodised_alu#slab']; cut = bmesh.new()
    for x, y in LRRR_CUPS:
        bmesh.ops.create_cone(cut, cap_ends=True, cap_tris=False, segments=6, radius1=0.0185, radius2=0.0185, depth=0.03, matrix=Matrix.Translation((x, y, -0.01)))
    me = bpy.data.meshes.new('cutters'); cut.to_mesh(me); cut.free(); co = bpy.data.objects.new('cutters', me); bpy.context.scene.collection.objects.link(co); co.parent = slab.parent
    m = slab.modifiers.new('b', 'BOOLEAN'); m.operation = 'DIFFERENCE'; m.object = co; m.solver = 'EXACT'
    bpy.context.view_layer.objects.active = slab; bpy.ops.object.modifier_apply(modifier='b'); bpy.data.objects.remove(co)

# ------------------------------------------------------------------ Apollo 17 experiments (silhouettes from AS17-147-22565/22568, AS17-136-20711/13; details guessed: see SOURCES)
def build_lsg():
    it = item('lsg')
    for k in range(3):
        a = 2 * math.pi * k / 3 + 0.5; it.tube('anodised_alu', (math.cos(a) * 0.2, math.sin(a) * 0.2, 0.0), (math.cos(a) * 0.1, math.sin(a) * 0.1, 0.12), 0.008, 5)
    it.box('white_paint', (0.32, 0.32, 0.30), (0, 0, 0.27)); it.box('anodised_alu', (0.33, 0.33, 0.01), (0, 0, 0.12))
    it.box('white_paint', (0.30, 0.10, 0.34), (0, 0.0, 0.58), (0.45, 0, 0))                          # the tilted white sunshield/electronics slab above the box (AS17-147-22565)
    it.box('anodised_alu', (0.04, 0.04, 0.02), (0, 0.17, 0.74)); it.tube('anodised_alu', (0, 0.17, 0.74), (0, 0.17, 0.85), 0.004, 4)
    return it

def build_leam():
    it = item('leam')
    it.box('white_paint', (0.27, 0.27, 0.22), (0, 0, 0.14)); it.box('gold_kapton', (0.28, 0.28, 0.08), (0, 0, 0.07))
    for sx in (-1, 1): it.box('anodised_alu', (0.012, 0.18, 0.14), (sx * 0.141, 0, 0.16))            # the east- and west-facing sensor faces
    it.box('white_paint', (0.30, 0.30, 0.006), (0, 0, 0.32))
    for sx in (-1, 1):
        for sy in (-1, 1): it.tube('anodised_alu', (sx * 0.13, sy * 0.13, 0.25), (sx * 0.13, sy * 0.13, 0.32), 0.005, 4)
    return it

def build_lace():
    it = item('lace')
    it.box('white_paint', (0.26, 0.26, 0.26), (0, 0, 0.15)); it.box('gold_kapton', (0.27, 0.27, 0.05), (0, 0, 0.05))
    it.cyl('anodised_alu', 0.03, 0.03, (0, 0, 0.28), (0, 0, 0.36), N(10, 6)); it.cyl('anodised_alu', 0.045, 0.045, (0, 0, 0.36), (0, 0, 0.37), N(10, 6))
    it.tube('anodised_alu', (-0.1, -0.1, 0.28), (-0.1, -0.1, 0.5), 0.004, 4)
    return it

def build_lspe():
    it = item('lspe')
    it.box('white_paint', (0.279, 0.241, 0.254), (0, 0, 0.145))                                      # 27.9 x 24.1 x 25.4 cm (RP-1036)
    it.box('gold_kapton', (0.285, 0.245, 0.06), (0, 0, 0.04)); it.box('anodised_alu', (0.2, 0.012, 0.08), (0, -0.125, 0.2))
    it.tube('anodised_alu', (0.1, 0.1, 0.27), (0.1, 0.1, 0.9), 0.005, 4); it.box('anodised_alu', (0.22, 0.01, 0.01), (0.0, 0.1, 0.9))
    return it

# ------------------------------------------------------------------ Apollo 16: ASE mortar package (AS16-113-18376/77/78), geophone, far-UV camera, cosmic ray detector
def build_mortar():
    it = item('mortar')
    it.box('white_paint', (0.61, 0.66, 0.014), (0, 0, 0.007))                                          # pallet 61 x 66 cm (RP-1036 table 2-I), white with red decals
    for x, y in ((-0.2, 0.2), (0.2, -0.2), (-0.2, -0.22), (0.22, 0.22)): it.cyl('copper_ribbon', 0.035, 0.035, (x, y, 0.014), (x, y, 0.0155), N(12, 8))
    it.box('white_paint', (0.387, 0.152, 0.292), (0, 0.0, 0.16))                                       # mortar box 38.7 x 15.2 x 29.2
    for z in (0.08, 0.23): it.box('anodised_alu', (0.392, 0.157, 0.008), (0, 0, z))
    for sx in (-1, 1):                                                                                   # open frame struts of the launcher cradle
        it.tube('white_paint', (sx * 0.19, 0.07, 0.30), (sx * 0.19, 0.07, 0.36), 0.008, 5)
    it.cyl('anodised_alu', 0.0035, 0.0035, (-0.17, 0.0, 0.31), (-0.17, 0.0, 1.35), 4)                  # antenna whip (long; length guessed from AS16-113-18378)
    it.box('copper_ribbon', (0.3, 0.02, 0.004), (0.3, 0.45, 0.006), (0, 0, 0.5))
    p = it.child('aim_tubes', (0, 0.0, 0.31))
    p.box('white_paint', (0.229, 0.158, 0.34), (0, 0, 0.17))                                             # grenade launch assembly 22.9 x 15.8 x 34.8 cm
    p.box('anodised_alu', (0.234, 0.163, 0.012), (0, 0, 0.346))
    for k in range(4):
        x = (k - 1.5) * 0.054; p.cyl('dark_steel', 0.026, 0.026, (x, 0, 0.34), (x, 0, 0.352), N(10, 6))
    for z in (0.12, 0.24): p.box('anodised_alu', (0.233, 0.162, 0.006), (0, 0, z))
    return it

def build_geophone():
    it = item('geophone')
    it.cyl('anodised_alu', 0.0095, 0.0095, (0, 0, -0.045), (0, 0, 0.0), 5)
    it.cyl('gold_anodised', 0.021, 0.021, (0, 0, 0.0), (0, 0, 0.08), N(10, 6))                           # 4.2 cm dia, 12.2 cm incl. spike (RP-1036)
    it.cyl('anodised_alu', 0.015, 0.015, (0, 0, 0.08), (0, 0, 0.087), N(10, 6))
    it.tube('anodised_alu', (0.05, 0, 0.0), (0.05, 0, 0.62), 0.0035, 4)                                  # marker staff
    bm = it.bm('flag_cloth'); uvl = bm.loops.layers.uv.verify()
    vs = [bm.verts.new(v) for v in ((0.05, 0, 0.62), (0.05, 0, 0.50), (0.19, 0, 0.56))]
    f = bm.faces.new(vs)
    for l, uv in zip(f.loops, ((0.6, 0.985), (0.6, 0.95), (0.9, 0.965))): l[uvl].uv = uv                 # red stripe area of the flag texture
    return it

def build_fuv():
    it = item('fuv')
    G = 'gold_anodised'; top = Vector((0, 0, 0.92))                                                     # tall gold-anodised tripod (AS16-114-18435/18437/18439)
    for k in range(3):
        a = 2 * math.pi * k / 3 + 0.3; foot = Vector((math.cos(a) * 0.52, math.sin(a) * 0.52, 0.0)); head = top + Vector((math.cos(a) * 0.09, math.sin(a) * 0.09, 0.0))
        it.tube(G, foot, head, 0.01, 6); it.sphere(G, 0.022, foot + Vector((0, 0, 0.012)), 6)
    it.cyl(G, 0.15, 0.15, top - Vector((0, 0, 0.02)), top, N(16, 10)); it.cyl(G, 0.11, 0.11, top + Vector((0, 0, 0.03)), top + Vector((0, 0, 0.05)), N(16, 10))
    it.cyl(G, 0.03, 0.03, top, top + Vector((0, 0, 0.12)), N(8, 6)); it.cyl(G, 0.13, 0.13, top + Vector((0, 0, 0.12)), top + Vector((0, 0, 0.14)), N(16, 10))
    p = it.child('aim_camera', top + Vector((0, 0, 0.21)))
    for sx in (-1, 1): p.box(G, (0.012, 0.1, 0.16), (sx * 0.11, 0, -0.03))                                # fork arms
    p.cyl(G, 0.012, 0.012, (-0.12, 0, 0.0), (0.12, 0, 0.0), 6)
    # gold box-frame body: edge bars + two panels, a cylindrical telescope along +Z on the fork's axis
    bx, by, bz = 0.16, 0.14, 0.40
    for sx in (-1, 1):
        for sy in (-1, 1): p.tube(G, (sx * bx / 2, sy * by / 2, 0.0), (sx * bx / 2, sy * by / 2, bz), 0.008, 5)
    for z in (0.0, bz * 0.5, bz):
        for sx in (-1, 1): p.box(G, (0.012, by, 0.012), (sx * bx / 2, 0, z))
        for sy in (-1, 1): p.box(G, (bx, 0.012, 0.012), (0, sy * by / 2, z))
    p.box('gold_kapton', (bx, 0.006, bz * 0.5), (0, by / 2, bz * 0.3)); p.box(G, (0.1, 0.1, 0.12), (0, 0, 0.45))
    p.cyl('dark_steel', 0.065, 0.065, (0, 0, 0.51), (0, 0, 0.74), N(14, 8)); p.cyl(G, 0.072, 0.072, (0, 0, 0.74), (0, 0, 0.77), N(14, 8))
    p.cyl('silver_mylar', 0.06, 0.06, (0, 0, 0.77), (0, 0, 0.772), N(14, 8))
    it.box('white_paint', (0.30, 0.24, 0.22), (0.95, 0.35, 0.11)); it.box('gold_kapton', (0.31, 0.25, 0.04), (0.95, 0.35, 0.04))   # battery box on the ground
    it.box('copper_ribbon', (0.8, 0.03, 0.004), (0.5, 0.3, 0.004))
    return it

def build_crd():
    it = item('crd')
    # Cosmic ray detector: on the real mission it hung on the LM (descent stage, beside the equipment bay: AS16-113-18335; later seen standing at the footpad, AS16-107-17441),
    # a tall narrow panel in four square cells.  Size is a guess from those frames.  Sensitive face toward local -Z of the game = +Y here.
    W_, H_ = 0.13, 0.60
    it.box('anodised_alu', (W_, 0.02, H_), (0, 0, 0.34), (0.0, 0.0, 0.0))
    for k in range(4): it.box('silver_mylar', (0.105, 0.004, 0.125), (0, 0.011, 0.07 + 0.14 * k + 0.0 + 0.05))
    for k in range(5): it.box('dark_steel', (W_ + 0.004, 0.022, 0.006), (0, 0, 0.04 + 0.14 * k + 0.0 + 0.008))
    it.tube('anodised_alu', (0, -0.25, 0.0), (0, -0.01, 0.34), 0.008, 5)                                 # prop strut behind
    return it

def build_all():
    build_flag_nodes(); build_station(); build_rtg(); build_pse(); build_lsm(); build_sws(); build_side(); build_ccig()
    build_hfe(); build_probe(); build_lrrr(); build_lsg(); build_leam(); build_lace(); build_lspe()
    build_mortar(); build_geophone(); build_fuv(); build_crd()

build_all()
for it in list(ALL): it.finish()
finish_lrrr()

def topname(o):
    while o.parent: o = o.parent
    return o.name
per = {}
for o in bpy.data.objects:
    if o.type == 'MESH': per[topname(o)] = per.get(topname(o), 0) + sum(len(p.vertices) - 2 for p in o.data.polygons)
print('ALSEP tris', LOD, sum(per.values()))
print('ALSEP per item', per)
bpy.ops.wm.save_as_mainfile(filepath=W + ('/alsep.blend' if LOD == 'full' else '/alsep_light.blend'))
