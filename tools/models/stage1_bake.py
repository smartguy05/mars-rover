# blender -b --factory-startup --python stage1_bake.py -- <cdr|lmp> [kinds]
# Normal maps are baked per part (high part -> same part of the game mesh, tight cage) after culling faces that
# lie inside other parts; AO is baked from the culled, joined high model.
import sys, os, json, time
sys.path.insert(0, os.path.dirname(__file__))
import bpy, bmesh, numpy as np
from mathutils.bvhtree import BVHTree
from mathutils import Vector
import common, blend_io
args = sys.argv[sys.argv.index('--') + 1:]
fig = args[0]
what = args[1].split(',') if len(args) > 1 else ['normal_full', 'normal_light', 'ao_full']
cmd = fig == 'cdr'
W = common.WORK
os.makedirs(W + '/bake', exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
full, meta = common.gen('full', cmd, fig)
rects, cols, scale = common.layout(full, 2048)
json.dump({'rects': rects, 'cols': cols, 'scale': scale}, open(W + '/layout.json', 'w'))
t0 = time.time()

def cull_hidden(objs):
    """Delete faces whose outward ray first hits the back of a surface (i.e. faces inside another part)."""
    bm_all = bmesh.new()
    for o in objs:
        bm_all.from_mesh(o.data)
    bm_all.faces.ensure_lookup_table()
    tris = bmesh.ops.triangulate(bm_all, faces=bm_all.faces[:])
    bvh = BVHTree.FromBMesh(bm_all)
    bm_all.free()
    removed = 0
    for o in objs:
        bm = bmesh.new(); bm.from_mesh(o.data); bm.faces.ensure_lookup_table()
        kill = []
        for f in bm.faces:
            n = f.normal
            if n.length < 1e-9: continue
            c = f.calc_center_median() + n * 0.0006
            hit = bvh.ray_cast(c, n)
            if hit[0] is not None and hit[1].dot(n) > 0.0 and hit[3] < 0.35:
                kill.append(f)
        if kill:
            bmesh.ops.delete(bm, geom=kill, context='FACES')
            removed += len(kill)
        bm.to_mesh(o.data); bm.free()
    return removed

hi, _ = common.gen('hi', cmd, fig)
hobjs = blend_io.make_objects(hi, None)
for o in hobjs: o.data.materials.clear()
hmap = {p.name: o for p, o in zip(hi, hobjs)}
print('hi built', time.time() - t0, sum(len(o.data.polygons) for o in hobjs))
print('hi culled', cull_hidden(hobjs), 'faces;', sum(len(o.data.polygons) for o in hobjs), 'left')
w = bpy.data.worlds.new('w'); bpy.context.scene.world = w; w.use_nodes = True
w.light_settings.distance = 0.12

def bake_normal_per_part(parts, lows, size, path):
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'; sc.cycles.device = 'CPU'
    img = bpy.data.images.new('bake_n', size, size, alpha=False)
    img.colorspace_settings.name = 'Non-Color'
    px = np.empty((size, size, 4), np.float32); px[:] = (0.5, 0.5, 1.0, 1.0)
    img.pixels.foreach_set(px.ravel())
    mat = bpy.data.materials.new('bakemat'); mat.use_nodes = True
    tex = mat.node_tree.nodes.new('ShaderNodeTexImage'); tex.image = img; mat.node_tree.nodes.active = tex
    b = sc.render.bake
    b.use_selected_to_active = True; b.cage_extrusion = 0.007; b.max_ray_distance = 0.02
    b.margin = 6; b.margin_type = 'EXTEND'; b.use_clear = False; b.normal_space = 'TANGENT'; b.target = 'IMAGE_TEXTURES'
    sc.cycles.samples = 2
    n = 0
    for p in parts:
        if p.solid is not None: continue
        lo, hi_o = lows[p.name], hmap[p.name]
        if len(lo.data.polygons) == 0 or len(hi_o.data.polygons) == 0: continue
        lo.data.materials.clear(); lo.data.materials.append(mat)
        bpy.ops.object.select_all(action='DESELECT')
        hi_o.select_set(True); lo.select_set(True)
        bpy.context.view_layer.objects.active = lo
        bpy.ops.object.bake(type='NORMAL'); n += 1
    img.filepath_raw = path; img.file_format = 'PNG'; img.save()
    return n

for key in what:
    kind, lod = key.split('_')
    parts = full if lod == 'full' else common.gen('light', cmd, fig)[0]
    size = 2048 if lod == 'full' else 1024
    uvs = {p.name: common.uv_for(p, rects, cols, 2048) for p in parts}
    lows = blend_io.make_objects(parts, uvs)
    lmap = {p.name: o for p, o in zip(parts, lows)}
    path = f'{W}/bake/{fig}_{kind}_{lod}.png'
    if kind == 'normal':
        # cull only for the AO/inside test on the high model; the game mesh keeps every face
        n = bake_normal_per_part(parts, lmap, size, path)
        print('per-part bakes', n)
    else:
        low = blend_io.join_objects(lows, 'low_' + lod); lows = [low]
        hj = [o.copy() for o in hobjs]
        for o in hj: o.data = o.data.copy(); bpy.context.scene.collection.objects.link(o)
        hi_obj = blend_io.join_objects(hj, 'hi_join')
        blend_io.bake(low, [hi_obj], 'AO', size, path, samples=24, extrusion=0.012, maxray=0.05, bg=(1, 1, 1, 1))
        bpy.data.objects.remove(hi_obj)
    print('baked', key, time.time() - t0)
    for o in lows: 
        if o.name in bpy.data.objects: bpy.data.objects.remove(o)
