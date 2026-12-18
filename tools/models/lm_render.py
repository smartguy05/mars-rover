# blender -b --factory-startup --python lm_render.py -- <glb> <outprefix> [views,..] [--w 1200] [--crew]
import sys, os, math
sys.path.insert(0, os.path.dirname(__file__))
import bpy, scene_util as su
args = sys.argv[sys.argv.index('--') + 1:]
glb, out = args[0], args[1]; rest = args[2:]
only = None; Wd = 1200; crew = False; i = 0
while i < len(rest):
    a = rest[i]
    if a == '--w': Wd = int(rest[i + 1]); i += 1
    elif a == '--crew': crew = True
    else: only = a.split(',')
    i += 1
bpy.ops.wm.read_factory_settings(use_empty=True)
def load(path, pos=(0, 0, 0)):
    before = set(bpy.data.objects); bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    for r in [o for o in new if o.parent is None]: r.location = r.location + su.G(*pos)
    return new
lm = load(glb)
for o in lm:
    if o.name.startswith('opt_'): o.hide_render = True
if crew:
    P = '/home/anthony/Code/mars/public/vehicles/'
    suf = '_light' if 'light' in os.path.basename(glb) else ''
    # LRV parked 12 m in front-right (game -Z forward, +X right), facing away
    import math as m
    rv = load(P + f'lrv{suf}.glb', (5.0, 0, -11.0))
    load(P + f'crew/commander{suf}.glb', (5.0 - 0.33, 0.77, -11.0 + 0.1))
    load(P + f'crew/lmp{suf}.glb', (5.0 + 0.33, 0.77, -11.0 + 0.1))
for m in bpy.data.materials:
    if m.name.startswith('mesh'): m.surface_render_method = 'DITHERED'
su.setup_render(Wd, Wd, int(os.environ.get('SPP', '64')))
# (cam pos), target, lens, sun az, sun el
V = {
 'a_front34': ((7.5, 3.4, -11.5), (0, 2.6, 0), 40, 320, 32),
 'b_mesa': ((-9.0, 3.0, -10.0), (0, 2.4, 0), 40, 20, 32),
 'c_rear': ((5.5, 3.6, 12.0), (0, 2.8, 0), 42, 60, 35),
 'd_foil': ((2.6, 1.9, -4.3), (1.6, 2.0, -1.6), 50, 300, 30),
 'e_foot': ((3.0, 0.9, -6.4), (0.2, 1.0, -4.2), 50, 300, 30),
 'f_light30': ((15, 6, -26), (0, 3, 0), 50, 320, 32),
 'g_scale': ((14, 4.5, -26), (3, 2.2, -6), 40, 320, 32),
 'h_side_q1': ((10.5, 2.4, -2.0), (0, 2.2, -0.5), 40, 280, 30),
 'i_porch': ((-1.2, 2.2, -7.0), (0.0, 2.2, -2.8), 45, 340, 30),
 'k_front': ((0.0, 3.0, -13.0), (0, 2.8, 0), 40, 330, 35),
 'j_foil2': ((-3.4, 1.5, -3.4), (-1.6, 1.8, -1.6), 45, 20, 30),
}
for k, (p, t, lens, az, el) in V.items():
    if only and k not in only: continue
    for o in [o for o in bpy.data.objects if o.type in ('LIGHT', 'CAMERA') or o.name == 'ground']: bpy.data.objects.remove(o)
    su.lunar_world(az, el, strength=3.2, ambient=0.03)
    if os.environ.get('GAME_ENV', '1') == '1':
        # the game's ground-bounce environment: black above the horizon, mid-grey below
        nt = bpy.context.scene.world.node_tree; bg = next(n for n in nt.nodes if n.type == 'BACKGROUND')
        tc = nt.nodes.new('ShaderNodeTexCoord'); sp = nt.nodes.new('ShaderNodeSeparateXYZ'); gt = nt.nodes.new('ShaderNodeMath'); gt.operation = 'GREATER_THAN'; gt.inputs[1].default_value = 0.5
        mx = nt.nodes.new('ShaderNodeMix'); mx.data_type = 'RGBA'; mx.inputs[6].default_value = (0.30, 0.30, 0.29, 1); mx.inputs[7].default_value = (0, 0, 0, 1)
        nt.links.new(tc.outputs['Generated'], sp.inputs[0]); nt.links.new(sp.outputs['Z'], gt.inputs[0]); nt.links.new(gt.outputs[0], mx.inputs[0])
        lp = nt.nodes.new('ShaderNodeLightPath'); mx2 = nt.nodes.new('ShaderNodeMix'); mx2.data_type = 'RGBA'
        nt.links.new(lp.outputs['Is Camera Ray'], mx2.inputs[0]); nt.links.new(mx.outputs[2], mx2.inputs[6]); mx2.inputs[7].default_value = (0, 0, 0, 1)   # camera rays: black sky; everything else: the bounce environment
        nt.links.new(mx2.outputs[2], bg.inputs[0]); bg.inputs[1].default_value = 0.6
    su.camera(p, t, lens)
    su.render(f'{out}_{k}.png')
