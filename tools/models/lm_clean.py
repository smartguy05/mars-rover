"""Import NINATOR's Apollo 11 LM, orient it to the game (+Y up, ladder toward -Z, origin between the footpads, pad bottoms at y=0)
and return a bmesh-free set of Blender objects. Everything stays in Blender axes here (z up, ladder at +Y) and is converted at export
(glTF exporter turns Blender +Y into -Z, Blender z into y)."""
import bpy, bmesh, math
from mathutils import Vector, Matrix
SRC = '/home/anthony/Code/mars/work/models/lm/src/scene.gltf'

def import_source():
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=SRC)
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == 'MESH']
    rot = Matrix.Rotation(math.pi / 2, 4, 'Z') @ Matrix.Translation((0, 0, 2.27 - 0.0))
    # bake world transform into the data, then rotate (+X ladder -> +Y) and lift pad bottoms (z=-2.27) to 0
    for o in meshes:
        me = o.data
        me.transform(o.matrix_world)
        me.transform(Matrix.Rotation(math.pi / 2, 4, 'Z'))
        me.transform(Matrix.Translation((0, 0, 2.27)))
        o.parent = None; o.matrix_world = Matrix.Identity(4)
    for o in new:
        if o.type != 'MESH': bpy.data.objects.remove(o)
    return meshes

def split_islands(obj):
    """-> list of (face index list) per loose island (by shared edges)."""
    me = obj.data
    bm = bmesh.new(); bm.from_mesh(me); bm.faces.ensure_lookup_table()
    seen = {}; islands = []
    for f in bm.faces:
        if f.index in seen: continue
        st = [f]; seen[f.index] = len(islands); fs = [f.index]
        while st:
            a = st.pop()
            for e in a.edges:
                for g in e.link_faces:
                    if g.index not in seen: seen[g.index] = len(islands); st.append(g); fs.append(g.index)
        islands.append(fs)
    bm.free()
    return islands
