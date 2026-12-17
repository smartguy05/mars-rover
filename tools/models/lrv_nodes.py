# blender -b --factory-startup --python lrv_nodes.py -- <glb>   (re-imports a GLB and prints every node's world transform)
import sys, math
import bpy
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=sys.argv[sys.argv.index('--') + 1])
bpy.context.view_layer.update()
def depth(o):
    d = 0
    while o.parent: o = o.parent; d += 1
    return d
rows = sorted(bpy.data.objects, key=lambda o: (depth(o), o.name))
for o in bpy.data.objects:
    if o.type == 'MESH' and o.parent is None: print('ORPHAN MESH', o.name)
for o in bpy.data.objects:
    if o.type == 'MESH': continue
    m = o.matrix_world; t = m.to_translation(); e = m.to_euler()
    # glTF/game axes: x, y=blender z, z=-blender y
    print(f"{'  ' * depth(o)}{o.name:28s} world game xyz = ({t.x:+.4f}, {t.z:+.4f}, {-t.y:+.4f})  rot(deg) = ({math.degrees(e.x):+.2f}, {math.degrees(e.y):+.2f}, {math.degrees(e.z):+.2f})  scale = ({m.to_scale().x:.3f},{m.to_scale().y:.3f},{m.to_scale().z:.3f})")
print('meshes', sum(1 for o in bpy.data.objects if o.type == 'MESH'), 'empties', sum(1 for o in bpy.data.objects if o.type == 'EMPTY'))
