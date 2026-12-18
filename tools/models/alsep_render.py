# blender -b --factory-startup --python alsep_render.py -- <glb> <outprefix> [item,item,...|overview] [--w 700]
# Re-imports the GLB and renders each item (game-like light: black sky, grey ground bounce, one hard sun).
import sys, os, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy, scene_util as su
from mathutils import Vector, Euler
args = sys.argv[sys.argv.index('--') + 1:]
glb, out = args[0], args[1]; rest = args[2:]; Wd = 700; only = None; i = 0
while i < len(rest):
    if rest[i] == '--w': Wd = int(rest[i + 1]); i += 1
    else: only = rest[i].split(',')
    i += 1
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=glb)
tops = {o.name: o for o in bpy.data.objects if o.parent is None and o.type == 'EMPTY'}
for m in bpy.data.materials: m.surface_render_method = 'DITHERED'
# poses: pivots aimed like the game would (Earth ~ az 188 / el 64 for the retroreflector, antenna up and over, tubes 45 deg)
def aim(ob, az, el):
    az, el = math.radians(az), math.radians(el)
    d = Vector((math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)))      # Blender axes: X east, Y north
    ob.rotation_mode = 'QUATERNION'; ob.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(d)
def kids(o): return [c for c in bpy.data.objects if c.parent == o]
for n, o in tops.items():
    for c in kids(o):
        if c.name.startswith('opt_') and not c.name.startswith('opt_cloth_large'): c.hide_render = True
        if c.name == 'aim_antenna': aim(c, 188, 64)
        if c.name == 'aim_array': aim(c, 188, 64)
        if c.name == 'aim_camera': aim(c, 134, 39)
        if c.name == 'aim_tubes': aim(c, 0, 45)
    if n == 'flag':
        for c in kids(o):
            if c.name == 'opt_cloth_large': c.hide_render = True
def descend(o):
    r = [o]
    for c in kids(o): r += descend(c)
    return r
def hide(o, h):
    for c in descend(o): c.hide_render = h if not (c.name.startswith('opt_') and c.name != 'opt_cloth_large' and not h) else True
def bbox(o):
    pts = []
    for c in descend(o):
        if c.type == 'MESH': pts += [c.matrix_world @ Vector(v) for v in c.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))); hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi
def G(v): return (v.x, v.z, -v.y)     # blender -> game coords for scene_util
su.setup_render(Wd, Wd, int(os.environ.get('SPP', '48')))
def lights(az, el):
    for o in [o for o in bpy.data.objects if o.type in ('LIGHT', 'CAMERA') or o.name == 'ground']: bpy.data.objects.remove(o)
    su.lunar_world(az, el, strength=3.2, ambient=0.03)
    nt = bpy.context.scene.world.node_tree; bg = next(n for n in nt.nodes if n.type == 'BACKGROUND')
    tc = nt.nodes.new('ShaderNodeTexCoord'); sp = nt.nodes.new('ShaderNodeSeparateXYZ'); gt = nt.nodes.new('ShaderNodeMath'); gt.operation = 'GREATER_THAN'; gt.inputs[1].default_value = 0.5
    mx = nt.nodes.new('ShaderNodeMix'); mx.data_type = 'RGBA'; mx.inputs[6].default_value = (0.30, 0.30, 0.29, 1); mx.inputs[7].default_value = (0, 0, 0, 1)
    nt.links.new(tc.outputs['Generated'], sp.inputs[0]); nt.links.new(sp.outputs['Z'], gt.inputs[0]); nt.links.new(gt.outputs[0], mx.inputs[0])
    lp = nt.nodes.new('ShaderNodeLightPath'); mx2 = nt.nodes.new('ShaderNodeMix'); mx2.data_type = 'RGBA'
    nt.links.new(lp.outputs['Is Camera Ray'], mx2.inputs[0]); nt.links.new(mx.outputs[2], mx2.inputs[6]); mx2.inputs[7].default_value = (0, 0, 0, 1)
    nt.links.new(mx2.outputs[2], bg.inputs[0]); bg.inputs[1].default_value = 0.6
    # the ground (su makes one 60 m plane; give it the regolith colour already set)
if only == ['overview']:
    names = [n for n in ['flag', 'station', 'rtg', 'pse', 'lsm', 'sws', 'side', 'ccig', 'hfe', 'probe', 'lrrr', 'lsg', 'leam', 'lace', 'lspe', 'mortar', 'geophone', 'fuv', 'crd'] if n in tops]
    rows = [names[:10], names[10:]]
    for ri, row in enumerate(rows):
        x = 0.0; bpy.ops.object.select_all(action='DESELECT')
        for n in row:
            o = tops[n]; lo, hi = bbox(o); w = max(hi.x - lo.x, hi.y - lo.y, 0.5)
            o.location = Vector((x + w / 2, 0, 0)) - Vector((0, 0, 0)); x += w + 0.35
            hide(o, False)
        for n, o in tops.items():
            if n not in row: hide(o, True)
        lights(300, 32)
        su.add_box('scalebar', (0.5, 0.0, 0.0), (1.0, 0.012, 0.03), m=su.mat('bar', (1, 1, 1), 0.6)) if False else None
        # scale bar: 1 m white bar with black ticks every 0.25 m on the ground in front of the row
        for k in range(4):
            su.add_box(f'sb{k}', (0.125 + 0.25 * k, 0.0, 1.6), (0.25, 0.01, 0.05), m=su.mat('bar%d' % k, (0.9, 0.9, 0.9) if k % 2 == 0 else (0.05, 0.05, 0.05), 0.6))
        cam = bpy.data.cameras.new('c'); cam.type = 'ORTHO'; cam.ortho_scale = max(x + 0.5, 14)
        co = bpy.data.objects.new('c', cam); bpy.context.scene.collection.objects.link(co); bpy.context.scene.camera = co
        co.location = Vector((x / 2, -14, 1.9)); co.rotation_euler = Euler((math.radians(84), 0, 0)); cam.clip_end = 100
        bpy.context.scene.render.resolution_x = 2400; bpy.context.scene.render.resolution_y = 560
        cam.shift_y = 0.0
        su.render(f'{out}_overview{ri}.png')
        for k in range(4): bpy.data.objects.remove(bpy.data.objects[f'sb{k}'])
        for n in row: tops[n].location = (0, 0, 0)
    sys.exit(0)
VIEWS = {   # item: [(name, camera az from north deg, elevation deg, distance scale, sun az, sun el)]
}
names = only or sorted(tops)
for n in names:
    if n not in tops: continue
    for k, o in tops.items(): hide(o, k != n)
    lo, hi = bbox(tops[n]); c = (lo + hi) / 2; size = max((hi - lo).length, 0.4)
    for tag, caz, cel, sun in (('a', 215, 24, (300, 32)), ('b', 140, 18, (320, 35))):
        lights(*sun)
        d = size * 1.55
        a, e = math.radians(caz), math.radians(cel)
        pos = c + Vector((math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e))) * d
        su.camera(G(pos), G(c), 50)
        su.render(f'{out}_{n}_{tag}.png')
