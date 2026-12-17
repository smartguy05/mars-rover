# blender -b --factory-startup --python render_lrv.py -- <glb> <outprefix> [views,...] [--nocrew] [--w 1200]
import sys, os, math
sys.path.insert(0, os.path.dirname(__file__))
import bpy
import scene_util as su
from mathutils import Vector
args = sys.argv[sys.argv.index('--') + 1:]
glb, out = args[0], args[1]
rest = args[2:]
only = None; crew = True; nolmp = False; W = 1200; H = 1200
i = 0
while i < len(rest):
    a = rest[i]
    if a == '--nocrew': crew = False
    elif a == '--nolmp': nolmp = True
    elif a == '--w': W = H = int(rest[i + 1]); i += 1
    elif a == '--wh': W, H = int(rest[i + 1]), int(rest[i + 2]); i += 2
    else: only = a.split(',')
    i += 1
bpy.ops.wm.read_factory_settings(use_empty=True)
def load(path, pos=(0, 0, 0)):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    for r in [o for o in new if o.parent is None]:
        r.location = r.location + su.G(*pos)
    return new
load(glb)
if crew:
    cd = '/home/anthony/Code/mars/public/vehicles/crew/'
    suf = '_light' if 'light' in os.path.basename(glb) else ''
    load(f'{cd}commander{suf}.glb', (-0.33, 0.77, 0.1))
    if not nolmp: load(f'{cd}lmp{suf}.glb', (0.33, 0.77, 0.1))
# wire mesh: make sure the alpha-masked material clips in Cycles
for m in bpy.data.materials:
    if m.name.startswith('mesh'):
        m.surface_render_method = 'DITHERED'
for o in bpy.data.objects:
    if o.name.startswith('opt_fender_mended') and not os.environ.get('MENDED'):
        for c in [o] + list(o.children_recursive): c.hide_render = True
su.setup_render(W, H, int(os.environ.get('SPP', '64')))
views = {
 'a_front34': ((2.9, 1.5, -3.9), (0, 0.8, -0.2), 40, 305, 38),
 'b_rear34': ((2.7, 1.9, 4.0), (0, 0.8, 0.3), 40, 120, 38),
 'c_side': ((5.2, 0.95, 0.0), (0, 0.75, 0.0), 50, 50, 38),
 'd_front_close': ((-1.5, 1.55, -2.7), (-0.1, 0.8, -1.2), 38, 140, 40),
 'e_wheel': ((2.1, 0.75, -2.35), (0.915, 0.4, -1.145), 50, 60, 38),
 'f_seats': ((0.0, 2.6, 1.3), (0.0, 0.85, -0.25), 50, 300, 45),
 'g_light7m': ((4.4, 2.4, -5.0), (0, 0.8, 0), 50, 305, 38),
 'h_top': ((0.0, 5.5, 0.3), (0, 0.5, 0.0), 50, 300, 45),
 'i_front': ((0.0, 1.3, -5.0), (0, 0.9, 0), 50, 300, 38),
 'k_22526': ((4.0, 1.4, -3.5), (0, 0.8, 0), (60, 55), 25, 35),
 'l_wheel_20979': ((2.5, 1.0, 3.1), (0.8, 0.5, 1.0), (60, 55), 130, 30),
 'm_seats_18344': ((-0.45, 1.5, -0.3), (0.5, 0.85, 0.15), (60, 55), 280, 40),
 'n_aft_18433': ((-1.2, 1.5, 2.9), (0, 0.8, 1.2), (50, 36), 40, 38),
 'o_front_18718': ((0.4, 1.6, -3.0), (-0.1, 0.85, -1.2), (60, 55), 335, 38),
 'p_top_11891': ((0.1, 2.4, -2.6), (0, 0.55, -1.15), (60, 55), 330, 45),
 'j_rear_close': ((-1.4, 1.5, 3.0), (0, 0.9, 1.3), 45, 40, 38),
}
for k, (p, t, lens, az, el) in views.items():
    if only and k not in only: continue
    for o in [o for o in bpy.data.objects if o.type in ('LIGHT', 'CAMERA') or o.name == 'ground']: bpy.data.objects.remove(o)
    su.lunar_world(az, el, strength=3.2, ambient=0.03)
    su.camera(p, t, lens if not isinstance(lens, tuple) else lens[0], lens[1] if isinstance(lens, tuple) else 36)
    su.render(f'{out}_{k}.png')
