"""Blender helpers: block-out rover, lunar lighting, cameras (game coords in, Blender out)."""
import bpy, math, numpy as np
from mathutils import Vector, Matrix

def G(x, y, z):  # game -> blender
    return Vector((x, -z, y))

def mat(name, rgb, rough=0.8, metal=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Base Color'].default_value = (*rgb, 1)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    return m

def add_box(name, c, size, rot=(0, 0, 0), m=None, coll=None):
    bpy.ops.mesh.primitive_cube_add(size=1)
    o = bpy.context.active_object
    o.name = name
    o.dimensions = (size[0], size[2], size[1])
    o.location = G(*c)
    # rotation about game X (tilt): Blender X as well
    o.rotation_euler = (rot[0], 0, 0)
    if m: o.data.materials.append(m)
    return o

def add_tube(name, a, b, r, m=None):
    a, b = G(*a), G(*b)
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=(b - a).length, vertices=12)
    o = bpy.context.active_object
    o.name = name
    o.location = (a + b) / 2
    o.rotation_euler = (b - a).to_track_quat('Z', 'Y').to_euler()
    if m: o.data.materials.append(m)
    return o

def rover_blockout(with_wheels=True):
    g = mat('rover_grey', (0.35, 0.35, 0.36), 0.6, 0.3)
    w = mat('rover_web', (0.55, 0.55, 0.52), 0.9)
    f = mat('rover_floor', (0.3, 0.3, 0.3), 0.7, 0.2)
    gold = mat('gold', (0.6, 0.4, 0.1), 0.4, 0.6)
    RAIL = 0.55
    for sx in (-RAIL, RAIL):
        add_tube('rail', (sx, 0.4, -1.45), (sx, 0.4, 1.45), 0.022, g)
        add_tube('rail2', (sx, 0.56, -0.6), (sx, 0.56, 0.62), 0.018, g)
    add_box('floor', (0, 0.425, 0.01), (1.1, 0.016, 1.2), m=f)
    t = 0.75
    add_box('FOOTREST', (0, 0.5, -0.54), (1.0, 0.012, 0.22), rot=(t, 0, 0), m=f)
    for sx in (-0.33, 0.33):
        y, z0, z1, wd = 0.71, -0.12, 0.34, 0.24
        add_box('seatpan', (sx, y, (z0 + z1) / 2), (2 * wd, 0.01, z1 - z0), m=w)
        for px in (sx - wd, sx + wd):
            add_tube('seatleg', (px, y, z0), (px, 0.43, z0), 0.012, g)
            add_tube('seatleg', (px, y, z1), (px, 0.43, z1), 0.012, g)
            add_tube('seatframe', (px, y, z0), (px, y, z1), 0.014, g)
        add_box('seatback', (sx, 0.795, z1 + 0.025), (2 * wd, 0.17, 0.01), rot=(0.28, 0, 0), m=w)
        add_tube('seatbackframe', (sx - wd, y, z1), (sx - wd, 0.88, z1 + 0.05), 0.014, g)
        add_tube('seatbackframe', (sx + wd, y, z1), (sx + wd, 0.88, z1 + 0.05), 0.014, g)
        add_tube('seatbacktop', (sx - wd, 0.88, z1 + 0.05), (sx + wd, 0.88, z1 + 0.05), 0.014, g)
    add_box('bag', (0, 0.52, 0.12), (0.9, 0.18, 0.36), m=w)
    # console and its mast, T-handle
    add_tube('consolemast', (0, 0.43, -0.62), (0, 0.9, -0.64), 0.03, g)
    add_box('console', (0, 1.0, -0.66), (0.44, 0.3, 0.08), m=gold)
    add_tube('handlepost', (0, 0.43, -0.22), (0, 0.86, -0.22), 0.024, g)
    add_box('handlebox', (0, 0.88, -0.22), (0.08, 0.06, 0.09), m=g)
    add_tube('handlegrip', (0, 0.9, -0.22), (0, 0.98, -0.22), 0.016, g)
    add_tube('handlecross', (-0.055, 0.985, -0.22), (0.055, 0.985, -0.22), 0.014, g)
    add_box('armrest', (0, 0.85, 0.05), (0.08, 0.05, 0.42), m=w)
    add_box('deck', (0, 0.46, 1.04), (1.04, 0.016, 0.82), m=f)
    if with_wheels:
        wm = mat('tyre', (0.25, 0.25, 0.27), 0.9)
        for sx in (-0.915, 0.915):
            for sz in (-1.145, 1.145):
                bpy.ops.mesh.primitive_cylinder_add(radius=0.41, depth=0.23, vertices=24)
                o = bpy.context.active_object
                o.location = G(sx, 0.41, sz)
                o.rotation_euler = (0, math.pi / 2, 0)
                o.data.materials.append(wm)

def lunar_world(sun_az=250, sun_el=35, strength=4.6, ground=True, ambient=0.02):
    sc = bpy.context.scene
    w = bpy.data.worlds.new('moon')
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes['Background']
    bg.inputs[0].default_value = (0, 0, 0, 1)
    bg.inputs[1].default_value = ambient
    s = bpy.data.lights.new('sun', 'SUN')
    s.energy = strength
    s.angle = math.radians(0.5)
    so = bpy.data.objects.new('sun', s)
    sc.collection.objects.link(so)
    # direction the light travels FROM: azimuth compass-like in game coords (x east, -z north)
    az, el = math.radians(sun_az), math.radians(sun_el)
    # from-vector in game coords: east = x, north = -z
    d = G(math.sin(az) * math.cos(el), math.sin(el), -math.cos(az) * math.cos(el))
    so.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    if ground:
        bpy.ops.mesh.primitive_plane_add(size=60)
        gp = bpy.context.active_object
        gp.name = 'ground'
        gp.location = (0, 0, 0)
        gp.data.materials.append(mat('regolith', (0.16, 0.155, 0.15), 0.95))
        return gp
    return None

def setup_render(w=1200, h=1200, samples=96, denoise=True):
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'CPU'
    sc.cycles.samples = samples
    sc.cycles.use_denoising = denoise
    sc.render.resolution_x, sc.render.resolution_y = w, h
    sc.render.resolution_percentage = 100
    sc.render.threads_mode = 'AUTO'
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.look = 'None'
    sc.view_settings.exposure = 0
    sc.cycles.max_bounces = 3
    sc.render.film_transparent = False

def camera(pos, target, lens=50, sensor=36):
    sc = bpy.context.scene
    cam = bpy.data.cameras.new('cam')
    cam.lens = lens
    cam.sensor_width = sensor
    cam.clip_start = 0.02
    cam.clip_end = 500
    co = bpy.data.objects.new('cam', cam)
    sc.collection.objects.link(co)
    co.location = G(*pos)
    co.rotation_euler = (G(*target) - G(*pos)).to_track_quat('-Z', 'Y').to_euler()
    sc.camera = co
    return co

def render(path):
    sc = bpy.context.scene
    sc.render.filepath = path
    sc.render.image_settings.file_format = 'PNG'
    bpy.ops.render.render(write_still=True)
