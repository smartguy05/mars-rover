# blender -b --factory-startup --python preview_geo.py -- <out_prefix> [pose]
import sys, os, math
sys.path.insert(0, os.path.dirname(__file__))
import bpy, numpy as np
import astronaut, suitlib, blend_io, scene_util as su
from suitlib import *
args = sys.argv[sys.argv.index('--') + 1:]
out = args[0]
which = args[1] if len(args) > 1 else 'both'
res = float(args[2]) if len(args) > 2 else 1.0
bpy.ops.wm.read_factory_settings(use_empty=True)
white = su.mat('white', (0.75, 0.74, 0.7), 0.85)
gold = su.mat('goldv', (0.9, 0.6, 0.2), 0.1, 1.0)
met = su.mat('met', (0.7, 0.7, 0.72), 0.4, 0.8)
dark = su.mat('dark', (0.3, 0.3, 0.32), 0.8)
def add_fig(pose, cmd, xoff):
    P, folds, meta = astronaut.build(cmd, res, pose=pose)
    for p in P:
        V = displace(p, folds, fine=0.0006, bulk=0.0035)
        uv = np.zeros(V.shape[:2] + (2,))
        me = blend_io.mesh_from_grid(p.name, V, uv, p.mask)
        # winding by outward check
        n = grid_normals(p.V)
        o = bpy.data.objects.new(p.name, me)
        bpy.context.scene.collection.objects.link(o)
        o.location = su.G(xoff, astronaut.O[1], astronaut.O[2])
        m = gold if p.mat == 'visor' else (met if p.mat == 'metal' else white)
        if p.solid is not None and p.mat != 'visor':
            c = tuple(np.array(p.solid) / 255.0)
            m = su.mat('s%d_%d_%d' % p.solid, tuple(x ** 2.2 for x in c), 0.6, 0.6 if p.mat == 'metal' else 0)
        o.data.materials.append(m)
    return meta
if which in ('both', 'cdr'): add_fig('cdr', True, -0.33)
if which in ('both', 'lmp'): add_fig('lmp', False, 0.33)
su.rover_blockout()
su.lunar_world(250, 38)
su.setup_render(900, 900, 32)
views = {'leg': ((-1.5, 1.0, -0.9), (-0.5, 0.85, -0.3)), 'q': ((1.9, 1.5, -2.5), (0, 1.05, 0.1)), 'rear': ((-2.0, 1.7, 2.8), (0, 1.0, 0.15)), 'side': ((-3.4, 1.0, -0.2), (-0.33, 1.0, 0.0)), 'face': ((-0.9, 1.35, -1.0), (-0.33, 1.2, 0.1)), 'helm': ((-0.7, 1.6, -0.9), (-0.33, 1.5, 0.1)), 'helm2': ((-1.0, 1.55, -0.2), (-0.33, 1.5, 0.1)), 'leg': ((-1.5, 1.0, -0.9), (-0.5, 0.85, -0.3))}
for k, (p, t) in views.items():
    if len(args) > 3 and k not in args[3].split(','): continue
    su.camera(p, t, 50 if not k.startswith(('face', 'helm', 'leg')) else 70)
    su.render(f'{out}_{k}.png')
