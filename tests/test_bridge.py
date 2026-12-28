"""Blender bridge: lamps under scale, view layer without world, retry after a failed call (found by the phase 3 review).
    python tests/test_bridge.py [library spot shear sky]     (needs BLENDER and build/tambora.so)
Run by Python it starts Blender on itself; inside Blender it renders and prints CHECK lines. `library` needs no GPU: it uses the recording library."""
import sys, os, pathlib, math
ROOT = pathlib.Path(__file__).resolve().parents[1]; ALL = ['library', 'spot', 'shear', 'sky']
try: import bpy
except ImportError: bpy = None
if bpy is None:
    sys.path.insert(0, str(ROOT / 'tests/lib')); import subprocess
    from harness import Gate, gpu_lock
    want = sys.argv[1:] or ALL; g = Gate('bridge', 1 * len({n == 'library' for n in want}) + sum(dict(library=2, spot=2, shear=1, sky=1)[n] for n in want)); o = ROOT / 'tests/out/bridge'; o.mkdir(parents=True, exist_ok=True)
    with gpu_lock():
        for lib, names in (('fake', [n for n in want if n == 'library']), (str(ROOT / 'build/tambora.so'), [n for n in want if n != 'library'])):
            if not names: continue
            p = subprocess.run([os.environ['BLENDER'], '-b', '--factory-startup', '-P', __file__, '--', str(o), *names], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=1500, env=dict(os.environ, TAMBORA_LIB=lib)); log = p.stdout.decode('utf8', 'replace'); (o / f'log_{"fake" if lib == "fake" else "real"}.txt').write_text(log)
            for l in log.splitlines():
                if l.startswith('CHECK\t'): _, ok, name, detail = l.split('\t'); g.check(name, ok == 'PASS', detail)
            g.check(f'script finished ({", ".join(names)})', 'ALLDONE' in log, '' if 'ALLDONE' in log else log[-400:])
    sys.exit(0 if g.finish() else 1)

import numpy as np
from mathutils import Vector
sys.path.insert(0, str(ROOT / 'addon')); os.environ.setdefault('TAMBORA_CACHE', str(ROOT / '.cache/pipelines'))
import tambora; tambora.register(); out, *want = sys.argv[sys.argv.index('--') + 1:]
def check(name, ok, detail=''): print('CHECK', 'PASS' if ok else 'FAIL', name, str(detail).replace('\n', ' ')[:300], sep='\t', flush=True)
def fresh():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if not hasattr(bpy.types.Scene, 'tambora'): tambora.register()
    sc = bpy.context.scene; r = sc.render; r.resolution_x = r.resolution_y = 96; c = sc.cycles; c.samples = 128; c.use_adaptive_sampling = c.use_denoising = False; c.device = 'CPU'; sc.tambora.samples = 128; sc.tambora.denoiser = 'NONE'
    w = bpy.data.worlds.new('W'); w.use_nodes = True; t = w.node_tree; t.nodes.clear(); b = t.nodes.new('ShaderNodeBackground'); o = t.nodes.new('ShaderNodeOutputWorld'); t.links.new(b.outputs[0], o.inputs[0]); b.inputs[0].default_value = (0, 0, 0, 1); sc.world = w; return sc, b.inputs[0]
def put(name, data, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1)): o = bpy.data.objects.new(name, data); o.location, o.rotation_euler, o.scale = loc, rot, scale; bpy.context.scene.collection.objects.link(o); return o
def camera(eye, fov=40): c = bpy.data.cameras.new('cam'); c.angle = math.radians(fov); o = put('cam', c, eye, (-Vector(eye)).to_track_quat('-Z', 'Y').to_euler()); bpy.context.scene.camera = o
def quad(s, m=None): me = bpy.data.meshes.new('quad'); me.from_pydata([(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0)], [], [(0, 1, 2, 3)]); me.materials.append(m); return me
def color(name, c): m = bpy.data.materials.new(name); m.use_nodes = True; m.node_tree.nodes['Principled BSDF'].inputs[0].default_value = (*c, 1); return m
def shot():
    r = bpy.context.scene.render; r.engine = 'TAMBORA'; s = r.image_settings; s.file_format = 'OPEN_EXR'; s.color_depth = '32'; r.filepath = os.path.join(out, 'shot.exr'); bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load(r.filepath); im.colorspace_settings.name = 'Non-Color'; a = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(a); a = a.reshape(im.size[1], im.size[0], -1)[::-1, :, :3].copy(); bpy.data.images.remove(im); return a
def lum(a): return a.mean(-1)
def blocks(a): return a.reshape(12, 8, 12, 8, 3).mean((1, 3))


def spot():
    """The cone of a spot scales with the object: X by 2 lights an ellipse twice as wide, Z by 2 halves the circle."""
    def size(scale, tier):
        fresh(); bpy.context.scene.tambora.tier = tier; put('f', quad(10, color('w', (.8, .8, .8)))); l = bpy.data.lights.new('s', 'SPOT'); l.energy, l.spot_size, l.spot_blend, l.shadow_soft_size = 200, .8, 0, .01; put('s', l, (0, 0, 2), scale=scale); camera((0, 0, 10)); a = lum(shot()); on = a > a.max() * .1; return on[48].sum(), on[:, 48].sum()
    for tier in ('RASTER', 'ACCUMULATE'):
        w, h = size((1, 1, 1), tier); W, H = size((2, 1, 1), tier); x, y = size((1, 1, 2), tier)
        check(f'spot cone scales with the lamp (tier {tier})', abs(W / w - 2) < .2 and abs(H / h - 1) < .1 and abs(x / w - .5) < .1 and abs(y / h - .5) < .1, f'width x height {w} x {h}, scaled in X {W} x {H}, in Z {x} x {y}')

def shear():
    """An area lamp under a non-uniformly scaled parent is a parallelogram. It must light the floor like a glowing mesh of that shape."""
    def view(lamp):
        fresh(); put('f', quad(10, color('w', (.8, .8, .8)))); p = put('p', None, (0, 0, 1), scale=(2, .3, 1))
        if lamp: l = bpy.data.lights.new('a', 'AREA'); l.shape, l.size, l.size_y, l.energy = 'RECTANGLE', 2, .5, 50; o = put('a', l, rot=(0, 0, .7))
        else:
            m = bpy.data.materials.new('e'); m.use_nodes = True; t = m.node_tree; t.nodes.clear(); e = t.nodes.new('ShaderNodeEmission'); t.links.new(e.outputs[0], t.nodes.new('ShaderNodeOutputMaterial').inputs[0]); me = quad(1, m); [setattr(v, 'co', (v.co.x, v.co.y * .25, 0)) for v in me.vertices]; o = put('a', me, rot=(0, 0, .7)); o.visible_camera = False
            e.inputs[1].default_value = 50 / (math.pi * 2 * .5 * 2 * .3)  # power / (pi area): the area shrinks by the determinant of the parent's scale
        o.parent = p; camera((0, 0, 7)); return blocks(shot())
    a, b = view(True), view(False); d = np.abs(a - b).max() / b.max(); check('skewed area lamp lights like a glowing mesh of its shape', d < .05, f'largest block difference {d:.3f} of the peak, means {a.mean():.4f} {b.mean():.4f}')

def sky():
    """View layer > Filter > Environment off: no world, neither visible nor as light."""
    sc, bg = fresh(); bg.default_value = (.5, .5, .5, 1); put('f', quad(1, color('w', (.8, .8, .8)))); camera((0, 0, 8)); a = shot(); sc.view_layers[0].use_sky = False; b = shot(); check('view layer without Environment has no world', a.mean() > .1 and b.max() == 0, f'with {a.mean():.3f}, without {b.max():.3f}')

def library():
    """A library call that fails once must be repeated by the next render. Exporter._send remembers the data before the call succeeds, so the retry skips it and renders with the old lamps or world."""
    from tambora import fake_lib, context
    for fn, read in (('tbLights', lambda s: s.lights[0]['power']), ('tbWorld', lambda s: s.world['color'][0])):
        sc, bg = fresh(); context.drop(); sc.tambora.use_persistent_gpu = True; sc.render.engine = 'TAMBORA'; bg.default_value = (.5, 0, 0, 1); put('f', quad(1)); l = bpy.data.lights.new('p', 'POINT'); l.energy = 10; put('p', l, (0, 0, 2)); camera((0, 0, 8)); bpy.ops.render.render(); lib = fake_lib.instance
        l.energy = 99; bg.default_value = (.25, 0, 0, 1); lib.fail[fn] = fake_lib.Bad('injected', 1)
        try: bpy.ops.render.render()
        except RuntimeError: pass
        lib.fail.clear(); bpy.ops.render.render(); v = read(lib.last); check(f'render after a failed {fn} sends the data again', abs(v - dict(tbLights=99, tbWorld=.25)[fn]) < 1e-3, f'library has {v}')

for n in want:
    try: globals()[n]()
    except Exception as e: import traceback; traceback.print_exc(); check(n, False, f'{type(e).__name__}: {e}')
print('ALLDONE', flush=True)
