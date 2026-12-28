# Builds the many-light test scene of the light lists (docs: shaders/lib/rt_tiles.glsl): a corridor with twelve rooms behind walls,
# about 500 small lamps (point, spot, area) and glowing ceiling strips. From the corridor most lamps hide behind walls, which the
# global light table cannot know, and a few rooms show through their doors. Thin poles and a checker floor test half resolution lighting.
#   $BLENDER -b --factory-startup -P tools/bench/many_lights.py -- out.blend [lights_per_room=40]
import bpy, sys, math, random
a = sys.argv[sys.argv.index('--') + 1:]; out = a[0]; kv = dict(x.split('=') for x in a[1:]); per_room = int(kv.get('lights_per_room', 40))
bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene; rng = random.Random(7)

def material(name, color, rough=.6, emission=None, strength=0., checker=False):
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; b = nt.nodes['Principled BSDF']; b.inputs['Base Color'].default_value = (*color, 1); b.inputs['Roughness'].default_value = rough
    if emission: b.inputs['Emission Color'].default_value = (*emission, 1); b.inputs['Emission Strength'].default_value = strength
    if checker:
        c = nt.nodes.new('ShaderNodeTexChecker'); c.inputs['Scale'].default_value = 40.; c.inputs['Color1'].default_value = (*color, 1); c.inputs['Color2'].default_value = (.08, .07, .06, 1); nt.links.new(c.outputs['Color'], b.inputs['Base Color'])
    return m

def box(name, lo, hi, mat):
    (x0, y0, z0), (x1, y1, z1) = lo, hi; v = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    me = bpy.data.meshes.new(name); me.from_pydata(v, [], f); me.update(); me.materials.append(mat); o = bpy.data.objects.new(name, me); sc.collection.objects.link(o); return o

def lamp(kind, loc, color, power, **k):
    d = bpy.data.lights.new(kind, kind); d.color = color; d.energy = power
    for n, v in k.items(): setattr(d, n, v)
    o = bpy.data.objects.new(kind, d); o.location = loc; sc.collection.objects.link(o); return o

white, grey, wood = material('wall', (.75, .73, .7), .8), material('grey', (.4, .4, .42), .5), material('wood', (.45, .28, .15), .4)
floor = material('floor', (.7, .68, .62), .5, checker=True); metal = material('metal', (.9, .9, .9), .25); metal.node_tree.nodes['Principled BSDF'].inputs['Metallic'].default_value = 1
W, L, H, D, R, T = 3., 30., 3., 6., 5., .15  # corridor width and length, height, room depth, room length, wall thickness
box('floor', (-W / 2 - D, -2, -T), (W / 2 + D, L, 0), floor); box('ceiling', (-W / 2 - D, -2, H), (W / 2 + D, L, H + T), white)
box('end', (-W / 2, L, 0), (W / 2, L + T, H), white); box('back', (-W / 2 - D, -2 - T, 0), (W / 2 + D, -2, H), white)
for side in (-1, 1):
    x0 = side * W / 2; xo = side * (W / 2 + D)
    box(f'outer{side}', (min(xo, xo + side * T), -2, 0), (max(xo, xo + side * T), L, H), white)
    for r in range(6):
        y0 = r * R; door = y0 + 1.5 + (r % 3) * 0.8  # each room has its door elsewhere
        lo, hi = (min(x0, x0 + side * T), y0), (max(x0, x0 + side * T), y0 + R)
        box(f'wall{side}_{r}a', (lo[0], y0, 0), (hi[0], door, H), white); box(f'wall{side}_{r}b', (lo[0], door + 1.2, 0), (hi[0], y0 + R, H), white); box(f'lintel{side}_{r}', (lo[0], door, 2.2), (hi[0], door + 1.2, H), white)
        box(f'split{side}_{r}', (min(x0, xo), y0 + R - T, 0), (max(x0, xo), y0 + R, H), white)
        xc = side * (W / 2 + D / 2)
        box(f'table{side}_{r}', (xc - 1, y0 + 1.5, .7), (xc + 1, y0 + 3, .76), wood)
        for dx in (-.9, .9):
            for dy in (1.6, 2.9): box(f'leg{side}_{r}', (xc + dx - .03, y0 + dy - .03, 0), (xc + dx + .03, y0 + dy + .03, .7), wood)
        box(f'shelf{side}_{r}', (xo - side * .5 if side > 0 else xo, y0 + .5, 0), (xo if side > 0 else xo + .5, y0 + 4, 2), grey)
        for s in range(2):  # glowing strips under the ceiling
            c = (1., .85, .6) if (r + s) % 2 else (.6, .8, 1.)
            box(f'strip{side}_{r}_{s}', (xc - .9 + s * 1.2, y0 + 1, H - .05), (xc - .85 + s * 1.2, y0 + 4, H - .01), material(f'glow{side}{r}{s}', (0, 0, 0), emission=c, strength=2.))
        for k in range(per_room):
            p = (xc + rng.uniform(-D / 2 + .3, D / 2 - .3), y0 + rng.uniform(.3, R - .4), rng.uniform(.3, H - .3)); c = (rng.uniform(.3, 1), rng.uniform(.3, 1), rng.uniform(.3, 1))
            if k % 5 == 0: o = lamp('SPOT', (p[0], p[1], H - .1), c, rng.uniform(6, 20), spot_size=rng.uniform(.5, 1.2), shadow_soft_size=.03)
            elif k % 5 == 1: o = lamp('AREA', (p[0], p[1], H - .02), c, rng.uniform(3, 10), size=.25)
            else: o = lamp('POINT', p, c, rng.uniform(.6, 2.5), shadow_soft_size=rng.uniform(.01, .05))
for k in range(10):  # the corridor itself
    lamp('AREA', (0, 1 + k * 3, H - .02), (1, .95, .9), 10., size=.4); lamp('POINT', ((-1) ** k * (W / 2 - .2), 2 + k * 3, 1.8), (1, .7, .4), 1., shadow_soft_size=.02)
for k in range(6):  # thin poles and a wire: half resolution lighting must keep them
    box(f'pole{k}', (-.6 + k * .25 - .012, 4 + k * 2.5, 0), (-.6 + k * .25 + .012, 4 + k * 2.5 + .024, 2.4), metal)
box('wire', (-W / 2, 9, 2.5), (W / 2, 9.01, 2.51), metal)
sc.world = bpy.data.worlds.new('w'); sc.world.use_nodes = True; sc.world.node_tree.nodes['Background'].inputs['Strength'].default_value = .02
cam = bpy.data.cameras.new('cam'); cam.lens = 18; o = bpy.data.objects.new('cam', cam); o.location = (.9, -1.6, 1.6); o.rotation_euler = (math.radians(86), 0, math.radians(-8)); sc.collection.objects.link(o); sc.camera = o
r = sc.render; r.resolution_x, r.resolution_y, r.resolution_percentage = 1280, 720, 100; r.engine = 'CYCLES'; sc.cycles.samples = 128
print('lights', sum(1 for o in sc.objects if o.type == 'LIGHT'), 'objects', len(sc.objects)); bpy.ops.wm.save_as_mainfile(filepath=out)
