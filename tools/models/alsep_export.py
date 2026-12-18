# blender -b --python alsep_export.py -- <full|light>
import bpy, sys, os, bmesh
LOD = sys.argv[sys.argv.index('--') + 1]
W = '/home/anthony/Code/mars/work/models/alsep'
bpy.ops.wm.open_mainfile(filepath=W + ('/alsep.blend' if LOD == 'full' else '/alsep_light.blend'))
for o in bpy.data.objects:
    if o.type == 'MESH':
        bm = bmesh.new(); bm.from_mesh(o.data); bmesh.ops.triangulate(bm, faces=bm.faces); bm.to_mesh(o.data); bm.free()
bpy.ops.object.select_all(action='SELECT')
q = 80 if LOD == 'full' else 70
out = '/home/anthony/Code/mars/public/props/' + ('alsep.glb' if LOD == 'full' else 'alsep_light.glb')
kw = dict(filepath=out, export_format='GLB', export_yup=True, export_apply=False, export_image_format='WEBP', export_image_quality=q,
          export_draco_mesh_compression_enable=True, export_draco_mesh_compression_level=6, export_draco_position_quantization=14,
          export_draco_normal_quantization=10, export_draco_texcoord_quantization=12, export_materials='EXPORT', export_cameras=False, export_lights=False)
bpy.ops.export_scene.gltf(**kw)
print('wrote', out, os.path.getsize(out))
