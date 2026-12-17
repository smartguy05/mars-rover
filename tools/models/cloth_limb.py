# blender -b --factory-startup --python cloth_limb.py -- <json spec> <out.npz>
"""Cloth-simulate a garment tube around a two-segment limb (straight -> bent) and return the grid.
spec: {name, H, K, A (final-pose joints, game coords), r_body: [[s,r],...], gap, nu, nv, frames, params{...}}"""
import sys, json, math, time
import bpy, numpy as np
from mathutils import Vector, Matrix, Quaternion
spec = json.load(open(sys.argv[sys.argv.index('--') + 1]))
out = sys.argv[sys.argv.index('--') + 2]
def B(p): p = np.asarray(p, float); return Vector((p[0], -p[2], p[1]))
def Gm(v): return np.array([v[0], v[2], -v[1]])
H, K, A = [np.array(spec[k], float) for k in 'HKA']
L1, L2 = np.linalg.norm(K - H), np.linalg.norm(A - K)
d1 = (K - H) / L1; d2 = (A - K) / L2
Ks = H + d1 * L1; As = Ks + d1 * L2
Ltot = L1 + L2
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.gravity = (0, 0, spec.get('gravity', -1.62))
F_END = spec['frames']
sc.frame_start, sc.frame_end = 1, F_END
# armature
arm = bpy.data.armatures.new('arm'); ao = bpy.data.objects.new('arm', arm); sc.collection.objects.link(ao)
bpy.context.view_layer.objects.active = ao
bpy.ops.object.mode_set(mode='EDIT')
b1 = arm.edit_bones.new('b1'); b1.head = B(H); b1.tail = B(Ks)
b2 = arm.edit_bones.new('b2'); b2.head = B(Ks); b2.tail = B(As); b2.parent = b1; b2.use_connect = True
bpy.ops.object.mode_set(mode='POSE')
pb2 = ao.pose.bones['b2']; pb2.rotation_mode = 'QUATERNION'
rot = Quaternion(B(d1).cross(B(d2)).normalized(), math.acos(np.clip(np.dot(d1, d2), -1, 1))) if np.dot(d1, d2) < 0.99999 else Quaternion()
# bone-local rotation: express world-space rotation about the knee in b2's rest frame
rest = arm.bones['b2'].matrix_local.to_3x3()
loc_rot = (rest.inverted() @ rot.to_matrix() @ rest).to_quaternion()
t0, t1 = spec.get('bend_start', 8), spec.get('bend_end', 48)
pb2.rotation_quaternion = Quaternion(); pb2.keyframe_insert('rotation_quaternion', frame=1)
pb2.keyframe_insert('rotation_quaternion', frame=t0)
pb2.rotation_quaternion = loc_rot; pb2.keyframe_insert('rotation_quaternion', frame=t1)
pb2.keyframe_insert('rotation_quaternion', frame=F_END)
bpy.ops.object.mode_set(mode='OBJECT')

def rb(s):  # body radius along the straight limb (s in 0..1)
    a = np.array(spec['r_body']); return float(np.interp(s, a[:, 0], a[:, 1]))
def tube_mesh(name, p0, p1, r0, r1, nu=24, nv=8):
    verts = []; faces = []
    d = np.asarray(p1) - np.asarray(p0)
    for i in range(nv + 1):
        t = i / nv; c = np.asarray(p0) + d * t; r = r0 + (r1 - r0) * t
        n = d / np.linalg.norm(d); a = np.cross(n, [0, 0, 1.0]);
        if np.linalg.norm(a) < 1e-3: a = np.cross(n, [1.0, 0, 0])
        a /= np.linalg.norm(a); b = np.cross(n, a)
        for j in range(nu):
            th = 2 * math.pi * j / nu
            verts.append(B(c + (a * math.cos(th) + b * math.sin(th)) * r))
    for i in range(nv):
        for j in range(nu):
            faces.append((i * nu + j, i * nu + (j + 1) % nu, (i + 1) * nu + (j + 1) % nu, (i + 1) * nu + j))
    me = bpy.data.meshes.new(name); me.from_pydata(verts, [], faces)
    o = bpy.data.objects.new(name, me); sc.collection.objects.link(o); return o
def sphere(name, c, r):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=B(c), segments=24, ring_count=12)
    o = bpy.context.active_object; o.name = name; return o
def skin_to(o, bone):
    vg = o.vertex_groups.new(name=bone); vg.add(list(range(len(o.data.vertices))), 1.0, 'REPLACE')
    m = o.modifiers.new('arm', 'ARMATURE'); m.object = ao
def collider(o):
    c = o.modifiers.new('col', 'COLLISION')
    c.settings.thickness_outer = 0.003; c.settings.use_culling = False; c.settings.cloth_friction = spec.get('col_friction', 8)
    c.settings.damping = 0.5
sK = L1 / Ltot
rK = rb(sK)
T1 = tube_mesh('thigh', H, Ks, rb(0), rK, 40, 14); skin_to(T1, 'b1'); collider(T1)
T2 = tube_mesh('shin', Ks, As, rK, rb(1), 40, 14); skin_to(T2, 'b2'); collider(T2)
S1 = sphere('kneeball', Ks, rK * 0.995); skin_to(S1, 'b1'); collider(S1)
# garment
nu, nv = spec['nu'], spec['nv']
gap = spec.get('gap', 0.012)
verts = []; faces = []
n = d1; a = np.cross(n, [0, 0, 1.0])
if np.linalg.norm(a) < 1e-3: a = np.cross(n, [1.0, 0, 0])
a /= np.linalg.norm(a); b = np.cross(n, a)
ang0 = spec.get('ang0', 0.0)
for i in range(nv):
    s = i / (nv - 1); c = H + n * Ltot * s
    r = rb(s) + gap
    for j in range(nu):
        th = 2 * math.pi * j / nu + ang0
        verts.append(B(c + (a * math.cos(th) + b * math.sin(th)) * r))
for i in range(nv - 1):
    for j in range(nu):
        faces.append((i * nu + j, i * nu + (j + 1) % nu, (i + 1) * nu + (j + 1) % nu, (i + 1) * nu + j))
gm = bpy.data.meshes.new('garment'); gm.from_pydata(verts, [], faces)
go = bpy.data.objects.new('garment', gm); sc.collection.objects.link(go)
for p in gm.polygons: p.use_smooth = True
# rest shape: the same tube stretched along its axis (excess length -> buckles when pinned at the true length)
stretch = spec.get('rest_stretch', 1.0)
e_in = spec.get('e_in', None)
inner = (d2 - d1); inner = inner - n * np.dot(inner, n)
ang_in = math.atan2(np.dot(inner, b), np.dot(inner, a)) if np.linalg.norm(inner) > 1e-6 else 0.0
if e_in is not None:
    stretch = 1.0001
if stretch != 1.0:
    go.shape_key_add(name='Basis')
    rk = go.shape_key_add(name='rest')
    for i in range(nv):
        s_ = i / (nv - 1)
        for j in range(nu):
            th_ = 2 * math.pi * j / nu + ang0
            st = stretch if e_in is None else 1.0 + spec.get('e_base', 0.06) + e_in * (0.5 + 0.5 * math.cos(th_ - ang_in))
            v = Vector(verts[i * nu + j]); c0 = B(H + n * Ltot * s_); c1 = B(H + n * Ltot * s_ * st)
            rk.data[i * nu + j].co = v - c0 + c1
# weights: pins at both ends; skin weights blend across the knee
pin = go.vertex_groups.new(name='pin'); g1 = go.vertex_groups.new(name='b1'); g2 = go.vertex_groups.new(name='b2')
npin = spec.get('npin', 2)
for i in range(nv):
    s = i / (nv - 1)
    w2 = np.clip((s - sK) / 0.0001 + 0.5, 0, 1) if False else float(np.clip((s - sK) / 0.16 + 0.5, 0, 1)); w2 = w2 * w2 * (3 - 2 * w2)
    for j in range(nu):
        v = i * nu + j
        g1.add([v], 1 - w2, 'REPLACE'); g2.add([v], w2, 'REPLACE')
        if i < npin or i >= nv - npin:
            pin.add([v], 1.0, 'REPLACE')
am = go.modifiers.new('arm', 'ARMATURE'); am.object = ao
cm = go.modifiers.new('cloth', 'CLOTH')
P = dict(quality=10, mass=0.25, air_damping=1.2, tension_stiffness=25, compression_stiffness=25, shear_stiffness=12, bending_stiffness=60,
         tension_damping=5, compression_damping=5, shear_damping=5, bending_damping=1.5, shrink_min=-0.16)
P.update(spec.get('params', {}))
cs = cm.settings
for k, v in P.items(): setattr(cs, k, v)
if stretch != 1.0: cs.rest_shape_key = go.data.shape_keys.key_blocks['rest']
cs.vertex_group_mass = 'pin'; cs.pin_stiffness = 1.0
cm.collision_settings.use_collision = True; cm.collision_settings.distance_min = 0.004; cm.collision_settings.collision_quality = 4
cm.collision_settings.use_self_collision = True; cm.collision_settings.self_distance_min = 0.006; cm.collision_settings.self_friction = spec.get('self_friction', 5)
cm.collision_settings.self_impulse_clamp = 0.0
cm.point_cache.frame_start, cm.point_cache.frame_end = 1, F_END
t = time.time()
for f in range(1, F_END + 1):
    sc.frame_set(f)
dg = bpy.context.evaluated_depsgraph_get()
ev = go.evaluated_get(dg); me = ev.to_mesh()
V = np.array([Gm(v.co) for v in me.vertices]).reshape(nv, nu, 3)
V = np.concatenate([V, V[:, :1]], 1)
np.savez(out, V=V, H=H, K=K, A=A)
print('SIM done', time.time() - t, V.shape)
