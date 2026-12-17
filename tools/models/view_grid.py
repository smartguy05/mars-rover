# blender -b --factory-startup --python view_grid.py -- out.png cam_x cam_y cam_z tx ty tz [files.npz...]
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
import bpy, numpy as np
import blend_io, scene_util as su
from suitlib import grid_normals
a = sys.argv[sys.argv.index('--') + 1:]
out = a[0]; cam = [float(x) for x in a[1:4]]; tgt = [float(x) for x in a[4:7]]; files = a[7:]
bpy.ops.wm.read_factory_settings(use_empty=True)
m = su.mat('w', (0.62, 0.61, 0.58), 0.9)
for f in files:
    V = np.load(f)['V']
    me = blend_io.mesh_from_grid('g', V, None, None)
    o = bpy.data.objects.new('g', me); bpy.context.scene.collection.objects.link(o); o.data.materials.append(m)
    sol = o.modifiers.new('s', 'SOLIDIFY'); sol.thickness = 0.004
su.lunar_world(-50, 35, ambient=1.0, ground=False)
bpy.context.scene.world.node_tree.nodes['Background'].inputs[0].default_value = (0.12, 0.12, 0.12, 1)
su.setup_render(900, 900, 48)
su.camera(cam, tgt, 60)
su.render(out)
