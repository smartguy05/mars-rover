# blender -b --factory-startup --python standing_test.py -- <out.png>   (unpolished: flat materials, no atlas)
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
import bpy, numpy as np
import astronaut, blend_io, scene_util as su, common
from suitlib import *
out = sys.argv[sys.argv.index('--') + 1]
bpy.ops.wm.read_factory_settings(use_empty=True)
parts, meta = common.gen('full', False, 'stand')
white = su.mat('white', (0.7, 0.69, 0.65), 0.9); gold = su.mat('g', (0.85, 0.55, 0.2), 0.08, 1.0); met = su.mat('m', (0.6, 0.6, 0.62), 0.4, 0.8)
for p, o in zip(parts, blend_io.make_objects(parts, None)):
    o.location = su.G(0, 0.93, 0)
    m = {'visor': gold, 'metal': met}.get(p.mat, white)
    if p.solid is not None and p.mat == 'suit':
        m = su.mat('s%d_%d_%d' % p.solid, tuple((c / 255) ** 2.2 for c in p.solid), 0.7)
    o.data.materials.append(m)
su.lunar_world(30, 35, ambient=0.03)
su.setup_render(900, 1200, 64)
su.camera((2.6, 1.15, -3.6), (0, 0.95, 0), 55)
su.render(out)
