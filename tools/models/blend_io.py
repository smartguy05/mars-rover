"""Blender side: Parts -> objects, UVs, bake and export helpers."""
import bpy, numpy as np
from suitlib import grid_normals

def to_blender_xyz(V):
    # game (x, y, z) -> Blender (x, -z, y); the glTF exporter (+Y up) maps it back
    return np.stack([V[..., 0], -V[..., 2], V[..., 1]], -1)

def mesh_from_grid(name, V, uv=None, mask=None, ref=None):
    nv, nu1, _ = V.shape
    idx = np.arange(nv * nu1).reshape(nv, nu1)
    a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, 1:], idx[1:, :-1]
    # winding: faces (a,b,c,d) have normal ~ cross(du, dv); outward is grid_normals
    n = grid_normals(ref if ref is not None else V)
    du = np.zeros_like(V); du[:, :-1] = V[:, 1:] - V[:, :-1]; du[:, -1] = du[:, -2]
    dv = np.zeros_like(V); dv[:-1] = V[1:] - V[:-1]; dv[-1] = dv[-2]
    s = (np.cross(du, dv) * n).sum(-1).mean()
    q = np.stack([a, b, c, d], -1).reshape(-1, 4)
    if s < 0:
        q = q[:, ::-1]
    if mask is not None:
        q = q[mask.reshape(-1)]
    me = bpy.data.meshes.new(name)
    B = to_blender_xyz(V).reshape(-1, 3).astype(np.float32)
    me.vertices.add(len(B)); me.vertices.foreach_set('co', B.ravel())
    me.loops.add(len(q) * 4); me.polygons.add(len(q))
    me.loops.foreach_set('vertex_index', q.ravel().astype(np.int32))
    me.polygons.foreach_set('loop_start', np.arange(len(q), dtype=np.int32) * 4)
    me.polygons.foreach_set('loop_total', np.full(len(q), 4, np.int32))
    me.update(calc_edges=True)
    if uv is not None:
        uvl = me.uv_layers.new(name='UV')
        flat = uv.reshape(-1, 2).astype(np.float32)
        uvl.data.foreach_set('uv', flat[q.ravel()].ravel())
    me.polygons.foreach_set('use_smooth', np.ones(len(q), bool))
    return me

def join_objects(objs, name):
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    o = bpy.context.active_object
    o.name = name
    return o

def make_objects(parts, uvs, names=None):
    objs = []
    for p in parts:
        me = mesh_from_grid(p.name, p.V, uvs.get(p.name) if uvs else None, p.mask, ref=getattr(p, 'base', None))
        o = bpy.data.objects.new(p.name, me)
        bpy.context.scene.collection.objects.link(o)
        objs.append(o)
    return objs

def bake(low, highs, kind, size, path, samples=16, extrusion=0.012, maxray=0.04, bg=(0.5, 0.5, 1.0, 1.0), margin=10):
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'CPU'
    sc.cycles.samples = samples
    img = bpy.data.images.new('bake_' + kind, size, size, alpha=False)
    img.colorspace_settings.name = 'Non-Color'
    px = np.empty((size, size, 4), np.float32); px[:] = bg
    img.pixels.foreach_set(px.ravel())
    mat = bpy.data.materials.new('bakemat')
    mat.use_nodes = True
    low.data.materials.clear(); low.data.materials.append(mat)
    nt = mat.node_tree
    tex = nt.nodes.new('ShaderNodeTexImage'); tex.image = img
    nt.nodes.active = tex
    bpy.ops.object.select_all(action='DESELECT')
    for h in highs:
        h.select_set(True)
    low.select_set(True)
    bpy.context.view_layer.objects.active = low
    b = sc.render.bake
    b.use_selected_to_active = True
    b.cage_extrusion = extrusion
    b.max_ray_distance = maxray
    b.margin = margin
    b.margin_type = 'EXTEND'
    b.use_clear = False
    b.normal_space = 'TANGENT'
    b.target = 'IMAGE_TEXTURES'
    bpy.ops.object.bake(type=kind)
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    return img
