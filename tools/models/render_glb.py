# blender -b --factory-startup --python render_glb.py -- <outdir> <full|light> [views,...]
import sys, os, math
sys.path.insert(0, os.path.dirname(__file__))
import bpy, numpy as np
import scene_util as su
from mathutils import Vector
args = sys.argv[sys.argv.index('--') + 1:]
out, lod = args[0], args[1]
only = args[2].split(',') if len(args) > 2 else None
W = '/home/anthony/Code/mars/work/models/astronaut'
bpy.ops.wm.read_factory_settings(use_empty=True)
suf = '_light' if lod == 'light' else ''
def load(path, pos):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    roots = [o for o in new if o.parent is None]
    for r in roots:
        r.location = r.location + su.G(*pos)
    return new
load(f'{W}/commander{suf}.glb', (-0.33, 0.77, 0.1))
load(f'{W}/lmp{suf}.glb', (0.33, 0.77, 0.1))
su.rover_blockout()
su.setup_render(1200, 1200, int(os.environ.get("SPP", "96")))
bpy.context.scene.view_settings.exposure = 0.0
sc = bpy.context.scene
# sun azimuth: from the left-rear so the front is lit at three-quarter views
views = {
 'a_front34': ((0.5, 1.5, -2.9), (-0.2, 1.15, 0.1), 50),
 'b_rear34': ((-1.5, 1.85, 1.5), (-0.33, 1.5, 0.3), 58),
 'c_side': ((-4.3, 1.2, -1.9), (-0.33, 1.1, 0.1), 50),
 'd_helmet': ((-0.95, 1.05, -0.72), (-0.33, 1.38, 0.1), 75),
 'd2_helmet_side': ((-1.15, 1.6, -0.15), (-0.33, 1.52, 0.07), 80),
 'e_hands': ((0.55, 1.45, -0.95), (0.0, 1.02, -0.2), 85),
 'e2_boots': ((-1.25, 0.95, -1.35), (-0.48, 0.64, -0.6), 70),
 'f_game': ((2.8, 2.2, -6.4), (0, 1.0, 0.1), 60),
}
SUN = {'a': 40, 'b': 215, 'c': 295, 'd': 325, 'e': 25, 'f': 40}
for k, (p, t, lens) in views.items():
    if only and k not in only: continue
    for o in [o for o in bpy.data.objects if o.type == 'LIGHT' or o.name == 'ground']: bpy.data.objects.remove(o)
    su.lunar_world(SUN[k[0]], 38, ambient=0.03)
    for c in [o for o in bpy.data.objects if o.type == 'CAMERA']: bpy.data.objects.remove(c)
    for o in bpy.data.objects:
        if o.name.startswith('console'): o.hide_render = k[0] in 'ed'
    su.camera(p, t, lens)
    su.render(f'{out}_{k}{"_light" if lod == "light" else ""}.png')
