# blender -b --python lrv_collide.py   (reads work/models/lrv/lrv.blend + the crew GLBs; prints rover parts that overlap the crew)
import sys, os, ast, collections
import bpy, bmesh
from mathutils.bvhtree import BVHTree
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scene_util as su
W = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'work', 'models', 'lrv')
bpy.ops.wm.open_mainfile(filepath=os.path.join(W, 'lrv.blend'))
bpy.context.view_layer.update()
rover = [o for o in bpy.data.objects if o.type == 'MESH']
def bvh_of(objs):
    bm = bmesh.new()
    for o in objs:
        m = bpy.data.meshes.new('t'); m.from_pydata([o.matrix_world @ v.co for v in o.data.vertices], [], [tuple(p.vertices) for p in o.data.polygons])
        bm.from_mesh(m)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    t = BVHTree.FromBMesh(bm); bm.free(); return t
verts_of = {}; tris_of = {}
def tree_for(o):
    verts = [o.matrix_world @ v.co for v in o.data.vertices]
    tris = []; mp = []
    for pi, p in enumerate(o.data.polygons):
        vs = list(p.vertices)
        for k in range(1, len(vs) - 1):
            tris.append((vs[0], vs[k], vs[k + 1])); mp.append(pi)
    verts_of[o.name] = verts; tris_of[o.name] = tris
    return BVHTree.FromPolygons(verts, tris), mp
results = collections.Counter(); loc = {}
for crew_name, x in (('CDR', -0.33), ('LMP', 0.33)):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath='/home/anthony/Code/mars/public/vehicles/crew/' + ('commander' if crew_name == 'CDR' else 'lmp') + '.glb')
    new = [o for o in bpy.data.objects if o not in before]
    for r in [o for o in new if o.parent is None]: r.location = r.location + su.G(x, 0.77, 0.1)
    bpy.context.view_layer.update()
    ct = bvh_of([o for o in new if o.type == 'MESH'])
    for o in rover:
        if not o.name.startswith('body') and not o.name.startswith('opt_'): continue
        t, mp = tree_for(o)
        parts = ast.literal_eval(o['parts'])
        # original polygon index = face's index in the pre-triangulation order: bmesh keeps tri's from the same poly adjacent; use mapping via loops count
        hits = t.overlap(ct)
        for ti, _ in hits:
            pi = mp[ti] if ti < len(mp) else -1
            nm = next((n for n, a, b in parts if a <= pi < b), '?')
            results[(crew_name, o.name, nm)] += 1
            tri = [verts_of[o.name][i] for i in tris_of[o.name][ti]]
            c = sum(tri, tri[0] * 0) / 3
            loc.setdefault((crew_name, nm), []).append((round(c.x, 2), round(-c.y, 2), round(c.z, 2)))
for k, v in sorted(results.items(), key=lambda kv: -kv[1]): print('HIT', k, v)
for k, v in loc.items():
    xs = [p[0] for p in v]; ys = [p[2] for p in v]; zs = [p[1] for p in v]
    print('LOC', k, 'game x', min(xs), max(xs), 'y', min(ys), max(ys), 'z', min(zs), max(zs))
print('TOTAL part-groups', len(results), 'tri pairs', sum(results.values()))
