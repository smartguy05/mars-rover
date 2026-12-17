# blender -b --factory-startup --python stage3_export.py -- <cdr|lmp> <full|light> [apollo17|apollo16|apollo15]
import sys, os, json
sys.path.insert(0, os.path.dirname(__file__))
import bpy, numpy as np
import common, blend_io, astronaut
args = sys.argv[sys.argv.index('--') + 1:]
fig, lod = args[0], args[1]
mission = args[2] if len(args) > 2 else 'apollo17'
cmd = fig == 'cdr'
W = common.WORK
lay = json.load(open(W + '/layout.json'))
rects = {k: tuple(v) for k, v in lay['rects'].items()}
cols = [tuple(c) for c in lay['cols']]
bpy.ops.wm.read_factory_settings(use_empty=True)
parts, meta = common.gen(lod, cmd, fig)
uvs = {p.name: common.uv_for(p, rects, cols, 2048) for p in parts}
size = 2048 if lod == 'full' else 1024
cimg = bpy.data.images.load(f'{W}/{fig}_color_{size}.png'); cimg.name = f'{fig}_{lod}_color'
cimg.colorspace_settings.name = 'sRGB'
nimg = bpy.data.images.load(f'{W}/bake/{fig}_normal_{lod}.png'); nimg.name = f'{fig}_{lod}_normal'
nimg.colorspace_settings.name = 'Non-Color'

def principled(name, metal, rough, tex=True, color=(1, 1, 1)):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Metallic'].default_value = metal
    b.inputs['Roughness'].default_value = rough
    if tex:
        t = nt.nodes.new('ShaderNodeTexImage'); t.image = cimg
        nt.links.new(t.outputs['Color'], b.inputs['Base Color'])
        nm = nt.nodes.new('ShaderNodeTexImage'); nm.image = nimg
        nn = nt.nodes.new('ShaderNodeNormalMap')
        nt.links.new(nm.outputs['Color'], nn.inputs['Color'])
        nt.links.new(nn.outputs['Normal'], b.inputs['Normal'])
    else:
        b.inputs['Base Color'].default_value = (*color, 1)
    return m
mats = {'suit': principled('suit', 0.0, 0.92), 'metal': principled('metal', 0.85, 0.38), 'visor': principled('visor', 1.0, 0.06, tex=False, color=(0.86, 0.58, 0.2))}
objs = []
for mk in ('suit', 'metal', 'visor'):
    ps = [p for p in parts if p.mat == mk]
    if not ps: continue
    os_ = blend_io.make_objects(ps, uvs)
    o = blend_io.join_objects(os_, mk)
    o.data.materials.append(mats[mk])
    objs.append(o)

# decals: separate named nodes with small textures
def decal(name, img_path, cx, cy, w, h, flip=True):
    V = astronaut.decal_patch(cx, cy, w, h)
    nv, nu = V.shape[:2]
    s, t = np.meshgrid(np.linspace(0, 1, nu), np.linspace(0, 1, nv))
    uv = np.stack([1 - s, t], -1)
    me = blend_io.mesh_from_grid(name, V, uv, None, ref=V)
    o = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(o)
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Roughness'].default_value = 0.95
    ti = m.node_tree.nodes.new('ShaderNodeTexImage'); im = bpy.data.images.load(img_path); im.name = name + '_tex'
    ti.image = im
    m.node_tree.links.new(ti.outputs['Color'], b.inputs['Base Color'])
    o.data.materials.append(m)
    return o
names = {'apollo17': ('CERNAN', 'SCHMITT'), 'apollo16': ('YOUNG', 'DUKE'), 'apollo15': ('SCOTT', 'IRWIN')}[mission]
who = names[0] if cmd else names[1]
objs.append(decal('nametag', f'{W}/decals/nametag_{who.lower()}.png', 0.178, 0.468, 0.085, 0.028))
objs.append(decal('missionpatch', f'{W}/decals/patch_{mission}.png', -0.15, 0.505, 0.07, 0.07))

bpy.ops.object.select_all(action='DESELECT')
for o in objs: o.select_set(True)
bpy.context.view_layer.objects.active = objs[0]
out = f'{W}/{"commander" if cmd else "lmp"}{"_light" if lod == "light" else ""}.glb'
kw = dict(filepath=out, export_format='GLB', use_selection=True, export_yup=True, export_apply=False,
          export_draco_mesh_compression_enable=True, export_draco_mesh_compression_level=6,
          export_draco_position_quantization=14, export_draco_normal_quantization=10, export_draco_texcoord_quantization=12,
          export_image_format='WEBP', export_image_quality=82, export_materials='EXPORT', export_cameras=False, export_lights=False)
try:
    bpy.ops.export_scene.gltf(**kw)
except Exception as e:
    print('EXPORT ERR', e)
    kw['export_image_format'] = 'AUTO'
    bpy.ops.export_scene.gltf(**kw)
print('wrote', out, os.path.getsize(out))
tris = sum(len(o.data.polygons) for o in objs)
print('QUADS', tris)
if lod == 'full' and mission == 'apollo17':
    # .blend source: one named object per rigid assembly, each with its own local origin
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    def assembly(n):
        side = 'L' if n.endswith('_-1') else ('R' if n.endswith('_1') else '')
        base = n.split('_')[0]
        if n in ('leva', 'visor', 'leva_rim', 'brim', 'neckring', 'collar') or n.startswith('sideshade'): return 'leva'
        if n in ('plss', 'ops', 'opsflap', 'antenna') or n.startswith('plssstrap'): return 'pack'
        if n.startswith('rcu') or n in ('cambracket', 'camera', 'cammag', 'camlens', 'camlens2'): return 'rcu_camera'
        if base in ('hose', 'conn'): return 'hoses'
        if base in ('palm', 'finger', 'thumb', 'gauntlet', 'wristring'): return 'glove_' + (('L' if '_-1' in n else 'R'))
        if base in ('sole', 'boot', 'shaft', 'bootcuff', 'bootstrap', 'bootbuckle'): return 'overshoe_' + side
        if base in ('arm', 'shoulder'): return 'sleeve_' + side
        if base == 'leg': return 'leg_' + side
        if base in ('belt', 'buckle'): return 'belt'
        if base in ('checklist', 'pocket'): return 'suit_details'
        return 'torso'
    pd = astronaut.POSES[fig]
    fr = meta['torso_front']
    anch = {'leva': meta['H'], 'pack': meta['Pf'](0), 'rcu_camera': np.array([0, 0.43, fr(0.43)]), 'belt': np.zeros(3), 'hoses': np.zeros(3),
            'suit_details': np.zeros(3), 'torso': np.zeros(3)}
    for sx, sd in (( -1, 'L'), (1, 'R')):
        anch['glove_' + sd] = meta['arm'][sx]['W']; anch['overshoe_' + sd] = meta['foot'][sx][0]
        anch['sleeve_' + sd] = meta['S'][sx]; anch['leg_' + sd] = pd['legs'][sx][0]
    groups = {}
    for p in parts:
        groups.setdefault(assembly(p.name), []).append(p)
    for g, ps in groups.items():
        os_ = blend_io.make_objects(ps, uvs)
        for o, p in zip(os_, ps):
            o.data.materials.append(mats[p.mat])
        o = blend_io.join_objects(os_, g)
        a = blend_io.to_blender_xyz(np.asarray(anch[g], float))
        for v in o.data.vertices:
            v.co.x -= a[0]; v.co.y -= a[1]; v.co.z -= a[2]
        o.location = (a[0], a[1], a[2])
        o['assembly_anchor_game_xyz'] = [float(x) for x in anch[g]]
    for n, m in (('nametag', f'{W}/decals/nametag_{who.lower()}.png'), ('missionpatch', f'{W}/decals/patch_{mission}.png')):
        pass
    objs2 = [decal('nametag', f'{W}/decals/nametag_{who.lower()}.png', 0.178, 0.468, 0.085, 0.028), decal('missionpatch', f'{W}/decals/patch_{mission}.png', -0.15, 0.505, 0.07, 0.07)]
    bpy.ops.wm.save_as_mainfile(filepath=f'{W}/{"commander" if cmd else "lmp"}.blend')
    print('saved blend with assemblies', sorted(groups))
