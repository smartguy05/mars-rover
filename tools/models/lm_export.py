# blender -b --python lm_export.py -- <full|light>
import bpy, sys, os
LOD = sys.argv[sys.argv.index('--') + 1]
W = '/home/anthony/Code/mars/work/models/lm'
bpy.ops.wm.open_mainfile(filepath=W + ('/lm.blend' if LOD == 'full' else '/lm_light.blend'))
for o in bpy.data.objects:
    if o.type == 'MESH':
        bpy.context.view_layer.objects.active = o; o.select_set(True)
        for m in list(o.modifiers):
            try: bpy.ops.object.modifier_apply(modifier=m.name)
            except Exception as e: print('mod err', e)
        # triangulate
        import bmesh
        bm = bmesh.new(); bm.from_mesh(o.data); bmesh.ops.triangulate(bm, faces=bm.faces); bm.to_mesh(o.data); bm.free()
bpy.ops.object.select_all(action='SELECT')
q = 80 if LOD == 'full' else 70
out = W + ('/lm.glb' if LOD == 'full' else '/lm_light.glb')
props = [p.identifier for p in bpy.ops.export_scene.gltf.get_rna_type().properties]
kw = dict(filepath=out, export_format='GLB', export_yup=True, export_apply=False, export_image_format='WEBP', export_image_quality=q,
          export_draco_mesh_compression_enable=True, export_draco_mesh_compression_level=6, export_draco_position_quantization=14,
          export_draco_normal_quantization=10, export_draco_texcoord_quantization=12, export_materials='EXPORT', export_cameras=False, export_lights=False)
if 'export_vertex_color' in props: kw['export_vertex_color'] = 'ACTIVE'
if 'export_active_vertex_color_when_no_material' in props: pass
bpy.ops.export_scene.gltf(**kw)
print('wrote', out, os.path.getsize(out))
