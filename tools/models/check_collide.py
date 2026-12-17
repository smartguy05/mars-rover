# blender -b --factory-startup --python check_collide.py
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
import bpy, bmesh, numpy as np
from mathutils.bvhtree import BVHTree
import common, blend_io, astronaut, scene_util as su
bpy.ops.wm.read_factory_settings(use_empty=True)
def figure(fig, x):
    parts, meta = common.gen('full', fig == 'cdr', fig)
    objs = blend_io.make_objects(parts, None)
    for o in objs:
        o.location = su.G(x, astronaut.O[1], astronaut.O[2])
    return {p.name: o for p, o in zip(parts, objs)}
C = figure('cdr', -0.33); L = figure('lmp', 0.33)
su.rover_blockout(with_wheels=False)
rover = [o for o in bpy.data.objects if o.name.split('.')[0] in ('seatpan', 'seatback', 'seatleg', 'seatframe', 'seatbackframe', 'seatbacktop', 'consolemast', 'console', 'handlepost', 'handlebox', 'handlegrip', 'handlecross', 'armrest', 'FOOTREST', 'bag', 'floor')]
bpy.context.view_layer.update()
def bvh(o):
    dg = bpy.context.evaluated_depsgraph_get()
    me = o.evaluated_get(dg).to_mesh()
    me.transform(o.matrix_world)
    bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.triangulate(bm, faces=bm.faces)
    t = BVHTree.FromBMesh(bm); bm.free()
    return t
def rbvh(o):
    me = o.data
    bm = bmesh.new(); bm.from_mesh(me); bm.transform(o.matrix_world); bmesh.ops.triangulate(bm, faces=bm.faces)
    t = BVHTree.FromBMesh(bm); bm.free(); return t
CB = {k: rbvh(o) for k, o in C.items()}
LB = {k: rbvh(o) for k, o in L.items()}
RB = {o.name: rbvh(o) for o in rover}
res = []
for k, t in CB.items():
    for k2, t2 in LB.items():
        n = len(t.overlap(t2))
        if n: res.append((n, 'CDR/' + k, 'LMP/' + k2))
    for k2, t2 in RB.items():
        n = len(t.overlap(t2))
        if n: res.append((n, 'CDR/' + k, 'rover/' + k2))
for k, t in LB.items():
    for k2, t2 in RB.items():
        n = len(t.overlap(t2))
        if n: res.append((n, 'LMP/' + k, 'rover/' + k2))
# self-figure: arm vs hose/leg/etc. not checked
for r in sorted(res, reverse=True)[:60]: print('HIT', r)
print('TOTAL', len(res))
