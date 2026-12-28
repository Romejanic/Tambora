# Makes a driving animation of the BMW benchmark scene (BMW27.blend, Mike Pan): the car drives through a lit tunnel, the wheels turn, the camera goes along and swings around.
# A test for shiny things in animations: light panels, pillars and lane marks slide over the paint. blender -b --disable-autoexec BMW27.blend -P car_scene.py -- out.blend [frames=72] [speed=7]
import bpy, sys, math
from mathutils import Vector
a = sys.argv[sys.argv.index('--') + 1:]; kv = dict(x.split('=') for x in a[1:]); N = int(kv.get('frames', 72)); V = float(kv.get('speed', 7.)); FPS = 24
sc = bpy.context.scene; r = sc.render; ob = bpy.data.objects; shell = ob['carShell']; way = V * (N - 1) / FPS; R = .47  # radius of a tyre, metres
for n in ('Floor', 'Light', 'carRigArrow', 'carRigOutline', '1M'):
    if n in ob: bpy.data.objects.remove(ob[n])


def linear(o):
    act = o.animation_data.action; curves = list(getattr(act, 'fcurves', ()) or ())
    for layer in getattr(act, 'layers', ()):
        for strip in layer.strips:
            for bag in getattr(strip, 'channelbags', ()): curves += list(bag.fcurves)
    for c in curves:
        for k in c.keyframe_points: k.interpolation = 'LINEAR'


def mat(name, color, rough=.5, metal=0., glow=0.):
    m = bpy.data.materials.new(name); m.use_nodes = True; b = m.node_tree.nodes.get('Principled BSDF')
    b.inputs['Base Color'].default_value = (*color, 1); b.inputs['Roughness'].default_value = rough; b.inputs['Metallic'].default_value = metal
    b.inputs['Emission Color'].default_value = (*color, 1); b.inputs['Emission Strength'].default_value = glow; return m


def box(name, size, at, m):
    x, y, z = (s / 2 for s in size); v = [(sx * x, sy * y, sz * z) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    me = bpy.data.meshes.new(name); me.from_pydata(v, [], f); me.materials.append(m); me.update(); o = bpy.data.objects.new(name, me); o.location = at; sc.collection.objects.link(o); return o


# the car drives towards -x (its nose), everything on it is a child of the shell
x0 = shell.location.x + way / 2
for f, x in ((1, x0), (N, x0 - way)): shell.location.x = x; shell.keyframe_insert('location', index=0, frame=f)
linear(shell)
for k in range(1, 5):
    w = ob[f'Tire{k}']; w.rotation_mode = 'XYZ'; turn = way / R; axis = (w.matrix_world.to_3x3().inverted() @ Vector((0, 1, 0))).normalized(); i = max(range(3), key=lambda j: abs(axis[j])); s = 1 if axis[i] > 0 else -1; base = w.rotation_euler[i]
    print('CAR wheel', w.name, 'axis', i, s, 'offset', [round(c, 3) for c in w.instance_collection.instance_offset], 'rot', [round(c, 2) for c in w.rotation_euler])
    for f, t in ((1, 0.), (N, -turn * s)): w.rotation_euler[i] = base + t; w.keyframe_insert('rotation_euler', index=i, frame=f)
    linear(w)
# the tunnel
L = way + 60.; road = mat('Road', (.055, .058, .065), .32); wall = mat('Wall', (.42, .40, .37), .6); pillar = mat('Pillar', (.55, .16, .06), .45); dark = mat('Ceiling', (.12, .12, .13), .8)
line = mat('Line', (.8, .8, .75), .5); lamp = mat('Panel', (1., .93, .82), .5, 0., 9.); cool = mat('Strip', (.45, .7, 1.), .5, 0., 6.)
box('Road', (L, 14, .2), (0, 0, -.1), road); box('Roof', (L, 14, .2), (0, 0, 5.1), dark)
for s in (-1, 1): box(f'Wall{s}', (L, .2, 5), (0, s * 7, 2.5), wall); box(f'Strip{s}', (L, .06, .12), (0, s * 6.86, 1.1), cool); box(f'Edge{s}', (L, .12, .01), (0, s * 3.2, .005), line)
n = int(L / 4)
for k in range(n):
    x = (k - (n - 1) / 2) * 4; box(f'Panel{k}', (1.6, 3.2, .06), (x, 0, 4.95), lamp)
    for s in (-1, 1): box(f'Pillar{k}{s}', (.5, .5, 5), (x + 2, s * 6.5, 2.5), pillar)
    if k % 2: box(f'Dash{k}', (2.2, .12, .01), (x, -2.05, .005), line)
for s in (-1, 1): box(f'End{s}', (.2, 14, 5), (s * L / 2, 0, 2.5), dark)
sc.world.use_nodes = True; bg = next(n for n in sc.world.node_tree.nodes if n.type == 'BACKGROUND'); bg.inputs['Strength'].default_value = 0.
# the camera goes along and swings from the nose to the side
cam = sc.camera; cam.animation_data_clear(); cam.constraints.clear(); cam.parent = None; cam.data.lens = 40; cam.data.sensor_width = 36; cam.data.dof.use_dof = False; cam.data.clip_end = 500; cam.rotation_mode = 'QUATERNION'; last = None
for f in range(1, N + 1):
    t = (f - 1) / (N - 1); car = Vector((x0 - way * t + .5, 0, .75)); g = math.radians(150 + 62 * t); p = car + Vector((math.cos(g) * 6.3, math.sin(g) * 5.6, .75 + .5 * t)); q = (car - p).to_track_quat('-Z', 'Y')
    if last is not None and q.dot(last) < 0: q.negate()
    last = q; cam.location = p; cam.rotation_quaternion = q; cam.keyframe_insert('location', frame=f); cam.keyframe_insert('rotation_quaternion', frame=f)
linear(cam)
sc.frame_start, sc.frame_end = 1, N; r.fps = FPS; r.resolution_x, r.resolution_y, r.resolution_percentage = 1920, 1080, 100; r.use_motion_blur = False; r.film_transparent = False; sc.cycles.samples = 512; sc.cycles.use_denoising = True
bpy.ops.wm.save_as_mainfile(filepath=a[0], compress=True); print('CAR saved', a[0], 'frames', N, 'way', round(way, 1), 'm')
