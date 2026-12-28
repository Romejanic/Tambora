"""Speed Test of the Windows package: renders one picture with Cycles and with the tiers of Tambora on this computer and writes down how long pressing F12 takes.
Started by "Speed Test.bat" beside blender.exe; a .blend file dropped onto it is used instead of the built-in room. Nothing in the file is changed or saved.
blender -b [file.blend] --python speed_test.py -- OUT_DIR [runs=3] [pct=100]"""
import bpy, math, os, random, sys, time, traceback
a = sys.argv[sys.argv.index('--') + 1:]; OUT = os.path.abspath(a[0]); kv = dict(x.split('=') for x in a[1:]); RUNS = int(kv.get('runs', 3)); os.makedirs(OUT, exist_ok=True)
lines = []; NAMES = {'FULL': 'Tambora Quality', 'HYBRID': 'Tambora Speed', 'ULTRA': 'Tambora Ultra Speed'}


def say(t=''):
    lines.append(t); print(t, flush=True)
    with open(os.path.join(OUT, 'results.txt'), 'w', encoding='utf-8') as f: f.write('\n'.join(lines) + '\n')  # after every line: a test that is stopped halfway still leaves its numbers


class Tee:
    """Keeps the lines in which Tambora reports its own times."""
    def __init__(self, to): self.to, self.kept, self.part = to, [], ''
    def write(self, s):
        *full, self.part = (self.part + s).split('\n'); self.kept += [l for l in full if l.startswith('Tambora')]; return self.to.write(s)
    def flush(self): self.to.flush()


def material(name, color, rough=.5, metal=0., glass=0., glow=0.):
    m = bpy.data.materials.new(name); m.use_nodes = True; b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'); v = b.inputs
    v['Base Color'].default_value = (*color, 1); v['Roughness'].default_value = rough; v['Metallic'].default_value = metal; v['Transmission Weight'].default_value = glass
    if glow: v['Emission Color'].default_value = (*color, 1); v['Emission Strength'].default_value = glow
    return m


def room():
    """A living room that belongs to nobody: made here from simple bodies, daylight through a wide window, three lamps, glass, metal, and a shelf full of books."""
    bpy.ops.wm.read_homefile(use_factory_startup=True, use_empty=True); s = bpy.context.scene; rnd = random.Random(4)
    wall, oak, dark, cloth = material('Wall', (.8, .78, .74), .8), material('Oak', (.42, .25, .13), .35), material('Dark', (.05, .05, .06), .3), material('Cloth', (.25, .32, .36), .9)
    steel, glass, glow = material('Steel', (.8, .8, .82), .18, 1.), material('Glass', (1, 1, 1), 0., 0., 1.), material('Shade', (1, .75, .45), .5, glow=6.)
    n, t = oak.node_tree.nodes, oak.node_tree.links; w = n.new('ShaderNodeTexNoise'); w.inputs['Scale'].default_value = 6; r = n.new('ShaderNodeValToRGB'); r.color_ramp.elements[0].color = (.25, .13, .06, 1); r.color_ramp.elements[1].color = (.5, .32, .18, 1)
    t.new(w.outputs[0], r.inputs[0]); t.new(r.outputs[0], next(x for x in n if x.type == 'BSDF_PRINCIPLED').inputs['Base Color'])
    def put(o, m, smooth=False):
        o.data.materials.append(m)
        if smooth:
            for p in o.data.polygons: p.use_smooth = True
        return o
    def box(x, y, z, sx, sy, sz, m, bevel=0., turn=0.):
        bpy.ops.mesh.primitive_cube_add(size=1, location=(x, y, z), rotation=(0, 0, turn)); o = bpy.context.object; o.scale = (sx, sy, sz)
        if bevel: bpy.ops.object.transform_apply(location=False, rotation=False, scale=True); b = o.modifiers.new('Bevel', 'BEVEL'); b.width = bevel; b.segments = 5
        return put(o, m, bool(bevel))
    def ball(x, y, z, r, m): bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=r, location=(x, y, z)); return put(bpy.context.object, m, True)
    def tube(x, y, z, r, h, m): bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=r, depth=h, location=(x, y, z)); return put(bpy.context.object, m, True)
    box(0, 0, -.05, 6, 7, .1, oak); box(0, 0, 2.85, 6, 7, .1, wall); box(3.05, 0, 1.4, .1, 7, 2.8, wall); box(0, 3.55, 1.4, 6, .1, 2.8, wall); box(0, -3.55, 1.4, 6, .1, 2.8, wall)
    box(-3.05, 0, .3, .1, 7, .6, wall); box(-3.05, 0, 2.6, .1, 7, .4, wall); box(-3.05, -2.75, 1.5, .1, 1.5, 1.8, wall); box(-3.05, 2.75, 1.5, .1, 1.5, 1.8, wall)
    for y in (-2., -.67, .67, 2.): box(-3.03, y, 1.5, .06, .06, 1.8, dark)
    box(.2, .4, .01, 3.2, 2.4, .02, cloth)
    box(1.9, .4, .28, .95, 2.4, .3, cloth, .08); box(2.35, .4, .6, .25, 2.4, .7, cloth, .1); box(1.9, 1.65, .45, .95, .25, .5, cloth, .1); box(1.9, -.85, .45, .95, .25, .5, cloth, .1)
    for y, c in ((-.3, (.7, .3, .12)), (1.1, (.75, .7, .6))): box(2.1, y, .68, .18, .5, .45, material(f'Pillow {y}', c, .95), .08, .15)
    tube(.3, .4, .4, .6, .03, glass); tube(.3, .4, .2, .05, .38, steel); tube(.3, .4, .02, .35, .02, steel); ball(.15, .55, .53, .11, glass); ball(.5, .25, .49, .07, steel); ball(.45, .65, .5, .08, material('Clay', (.5, .16, .08), .5))
    for x in (-1.8, 1.4): box(x, 3.3, 1.1, .04, .35, 2.2, dark)
    books = [material(f'Book {i}', [rnd.uniform(.05, .8) for _ in range(3)], .6) for i in range(12)]
    for k in range(6):
        box(-.2, 3.3, .04 + .42 * k, 3.2, .35, .035, oak); x = -1.7
        while k < 5 and x < 1.25:
            d = rnd.uniform(.02, .06); h = rnd.uniform(.2, .33)
            if rnd.random() < .85: box(x + d / 2, 3.28, .06 + .42 * k + h / 2, d, rnd.uniform(.17, .25), h, rnd.choice(books))
            x += d + .003
    tube(-2.3, 2.6, .75, .015, 1.5, steel); ball(-2.3, 2.6, 1.6, .16, glow); tube(.3, .4, 2.4, .01, .8, dark); ball(.3, .4, 1.95, .14, glow)
    for i in range(40):  # a plant
        q = i * 2.4; bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=.12, location=(2.4 + .22 * math.cos(q) * (i % 7) / 6, 2.6 + .22 * math.sin(q) * (i % 7) / 6, .5 + i * .025), rotation=(rnd.uniform(-1, 1), rnd.uniform(-1, 1), q)); o = bpy.context.object; o.scale = (1, .35, .06); put(o, bpy.data.materials.get('Leaf') or material('Leaf', (.06, .22, .05), .4), True)
    tube(2.4, 2.6, .22, .2, .44, material('Pot', (.75, .75, .72), .3))
    def lamp(kind, loc, rot, power, color, **k):
        l = bpy.data.lights.new(kind, kind); l.energy = power; l.color = color; o = bpy.data.objects.new(kind, l); o.location = loc; o.rotation_euler = rot; s.collection.objects.link(o)
        for n_, v in k.items(): setattr(l, n_, v)
    lamp('SUN', (0, 0, 5), (math.radians(35), math.radians(-52), 0), 4., (1, .92, .8), angle=.02); lamp('AREA', (-1, -2, 2.75), (0, 0, 0), 25., (1, .85, .7), size=.6); lamp('POINT', (-2.3, 2.6, 1.95), (0, 0, 0), 12., (1, .7, .4), shadow_soft_size=.05)
    wd = bpy.data.worlds.new('Sky'); s.world = wd; wd.use_nodes = True; b = next(x for x in wd.node_tree.nodes if x.type == 'BACKGROUND'); b.inputs[0].default_value = (.55, .72, 1, 1); b.inputs[1].default_value = 2.5
    c = bpy.data.cameras.new('Camera'); c.lens = 22; o = bpy.data.objects.new('Camera', c); o.location = (-1.9, -3.2, 1.45); o.rotation_euler = (math.radians(84), 0, math.radians(-27)); s.collection.objects.link(o); s.camera = o
    s.render.resolution_x, s.render.resolution_y, s.render.resolution_percentage = 1920, 1080, 100; s.cycles.use_denoising = True


def cycles_device():
    """The fastest kind of device that Cycles offers here."""
    p = bpy.context.preferences.addons['cycles'].preferences
    for k in ('OPTIX', 'HIP', 'ONEAPI', 'CUDA'):
        try: p.compute_device_type = k; p.get_devices()
        except Exception: continue
        d = [x for x in p.devices if x.type == k]
        if d:
            for x in p.devices: x.use = x.type == k
            return k, d[0].name
    return None, 'processor'


def main():
    bpy.context.preferences.use_preferences_save = False; own = bool(bpy.data.filepath)
    if not own: room()
    s = bpy.context.scene; r = s.render; pct = int(kv.get('pct', r.resolution_percentage)); r.resolution_percentage = pct; r.image_settings.file_format = 'PNG'; r.use_file_extension = True
    if s.camera is None: say('This file has no camera, so nothing can be rendered.'); return
    kind, name = cycles_device(); s.cycles.device = 'GPU' if kind else 'CPU'; c = s.cycles
    say('TAMBORA SPEED TEST'); say(f'Picture: {os.path.basename(bpy.data.filepath) if own else "built-in room"}, {r.resolution_x * pct // 100} x {r.resolution_y * pct // 100}'); say(f'Cycles runs on: {name}{" (" + kind + ")" if kind else ""}')
    say(f'Cycles settings: at most {c.samples} samples, noise threshold {format(c.adaptive_threshold, ".3g") if c.use_adaptive_sampling else "off"}, denoiser {"on" if c.use_denoising else "off"}'); say('Second Cycles time: 128 samples (or fewer, if the file says so), denoiser on, no noise threshold.'); say('Each time is one press of F12, from start to saved picture. Warm-up renders are not counted.'); say()
    tee = Tee(sys.stdout); sys.stdout = tee; mean = {}
    def shot(label, i): r.filepath = os.path.join(OUT, label + ('' if i else ' warm-up')); t = time.perf_counter(); bpy.ops.render.render(write_still=True); return time.perf_counter() - t
    def measure(label, warm):
        try:
            tee.kept.clear(); w = warm(); t = [shot(label, i + 1) for i in range(RUNS)]; mean[label] = sorted(t)[len(t) // 2]
            say(f'{label:22s} {mean[label]:7.2f} s     single renders: {", ".join(f"{x:.2f}" for x in t)}     warm-up {w:.1f}'); own_ = [l for l in tee.kept if ' render ' in l]
            if own_: say('    ' + own_[-1])
            for l in dict.fromkeys(l for l in tee.kept if 'warning' in l): say('    ' + l)
        except Exception as e: traceback.print_exc(); say(f'{label:22s} failed: {e}')
        try: os.remove(os.path.join(OUT, label + ' warm-up.png'))
        except OSError: pass
    def cycles_warm(): n = c.samples; c.samples = min(n, 16); x = shot('Cycles', 0); c.samples = n; return x  # loads the same kernels and the denoiser
    r.engine = 'CYCLES'; measure('Cycles', cycles_warm); few = min(c.samples, 128); c.samples = few; c.use_adaptive_sampling = False; c.use_denoising = True
    short = f'Cycles {few} samples'; measure(short, cycles_warm)  # what many people really use; the factory setting of 4096 samples alone would flatter Tambora
    r.engine = 'TAMBORA'
    for tier in kv.get('tiers', 'FULL,HYBRID,ULTRA').split(','): s.tambora.tier = tier; measure(NAMES[tier], lambda: shot(NAMES[tier], 0) + shot(NAMES[tier], 0))
    say()
    for base in ('Cycles', short):
        for k, v in mean.items():
            if base in mean and k.startswith('Tambora'): b = mean[base]; say(f'{k}: {b / v:.1f} times as fast as "{base}" here.' if v <= b else f'{k}: {v / b:.1f} times SLOWER than "{base}" here.')
    say('The pictures are beside this file. They do not look exactly the same, so please compare them too: Tambora uses fewer rays and more reuse.')


if __name__ == '__main__':
    try: main()
    except Exception: say('The test stopped with an error:\n' + traceback.format_exc()); sys.exit(1)
