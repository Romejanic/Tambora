"""Shared by the scripts that run inside Blender. Results are printed as CHECK lines and read by tests/test_addon.py."""
import os, sys, time, traceback, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[2]; OUT = ROOT / 'tests/out/addon'; OUT.mkdir(parents=True, exist_ok=True)
os.environ.setdefault('TAMBORA_CACHE', str(ROOT / '.cache/pipelines')); sys.path[:0] = [str(ROOT / 'addon'), str(ROOT / 'tests/addon')]
import bpy, numpy as np
FAKE = os.environ.setdefault('TAMBORA_LIB', 'fake') == 'fake'
import tambora
VM = os.environ.get('TAMBORA_VM', 'fake')  # 'fake', 'own' (addon/tambora/vm.py) or a folder that holds vm.py
if VM not in ('fake', 'own'): tambora.__path__.append(VM)
if VM == 'fake':
    import fake_vm; sys.modules['tambora.vm'] = fake_vm; tambora.vm = fake_vm


def check(name, ok, detail=''): print(f'CHECK\t{"PASS" if ok else "FAIL"}\t{name}\t{str(detail)[:400]}'.replace('\n', ' '), flush=True); return bool(ok)

def run(*tests):
    for t in tests:
        try: t()
        except Exception as e: traceback.print_exc(); check(t.__name__, False, f'{type(e).__name__}: {e}')
    print('CHECK\tDONE\t\t', flush=True)

def recorded():
    """The most recently used recorded scene."""
    from tambora import fake_lib
    return fake_lib.instance.last

def lib():
    from tambora import binding
    return binding.lib()

def reset(): bpy.ops.wm.read_factory_settings(use_empty=True); return setup(bpy.context.scene)

def setup(sc, w=64, h=48):
    r = sc.render; r.engine = 'TAMBORA'; r.resolution_x, r.resolution_y, r.resolution_percentage = w, h, 100; sc.tambora.samples = 2; sc.tambora.tier = 'ACCUMULATE'; r.threads_mode = 'AUTO'; return sc

def camera(sc, loc=(0, -10, 2), rot=(1.4, 0, 0)):
    c = bpy.data.objects.new('Cam', bpy.data.cameras.new('Cam')); c.location = loc; c.rotation_euler = rot; sc.collection.objects.link(c); sc.camera = c; return c

def add(sc, name, data, loc=(0, 0, 0)): o = bpy.data.objects.new(name, data); o.location = loc; sc.collection.objects.link(o); return o

def render(sc=None, **kw):
    """F12. With the recording library any refused call fails the test, even where the add-on would carry on with a warning."""
    from tambora import engine, fake_lib
    n = len(fake_lib.instance.history) if fake_lib.instance else 0; bpy.ops.render.render(**kw)
    if fake_lib.instance and len(fake_lib.instance.history) > n: raise AssertionError(f'refused: {fake_lib.instance.history[n:][:3]}')
    return dict(engine.last)

os.environ.setdefault('TAMBORA_SUBMIT_LOCK', '/tmp/tambora_gpu.lock')  # the library holds the shared lock itself, only while a submission runs

def shot(sc, engine, path, **kw):
    """Renders to an EXR file with either engine -> channels."""
    sc.render.engine = engine; path = pathlib.Path(path); path.unlink(missing_ok=True); sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True, **kw)
    return read_exr(path)

def bounds(s, i):
    """World bounds of one recorded instance."""
    a = s.instances[i]; p = s.meshes[int(a['mesh'])]['pos']; m = a['matrix'].reshape(3, 4); q = p @ m[:, :3].T + m[:, 3]; return q.min(0), q.max(0)

class Places(dict):
    """The matrices of an exporter's instances. Equal: the same numbers; for a copy, which goes along with what places it, up to rounding."""
    def __init__(self, a): super().__init__({f: a[f].astype(np.float64) for f in ('matrix', 'matrixPrev', 'matrixNext', 'objLoc')}); self.copy = (a['flags'] & 8) > 0
    def far(self, o):
        if len(self.copy) != len(o.copy) or not np.array_equal(self.copy, o.copy): return ['another number of them']
        return [f for f in self if (np.abs(self[f] - o[f]) > np.where(self.copy, 2e-6, 0)[:, None] * (1 + np.abs(o[f]).max(1, keepdims=True))).any()]
    def __eq__(self, o): return not self.far(o)
    def __ne__(self, o): return bool(self.far(o))


class Lamps(list):
    """The lamps of an exporter, likewise: those that a collection carries stand where they should up to rounding."""
    def far(self, o):
        def split(l): m = np.array(l.matrix[:], np.float64); c = type(l).from_buffer_copy(l); c.matrix[:] = [0] * len(m); return m, bytes(c)
        return len(self) != len(o) or any(p != q or (np.abs(a - b) > 2e-6 * (1 + np.abs(b).max())).any() for (a, p), (b, q) in ((split(x), split(y)) for x, y in zip(self, o)))
    def __eq__(self, o): return not self.far(o)
    def __ne__(self, o): return self.far(o)


def held(e):
    """Does the recording library hold the instances that the exporter believes it does?"""
    from tambora import fake_lib
    s = fake_lib.instance.scenes[e.ctx.h.value]; return len(s.instances) == len(e.array) and all(np.array_equal(s.instances[f], e.array[f]) for f in e.array.dtype.names)


def by_name(s, name):
    from tambora.util import crypto_id
    return np.nonzero(s.instances['cryptoObject'] == crypto_id(name))[0]

def read_exr(path):
    """{channel name: top-down H x W array}"""
    import OpenEXR
    with OpenEXR.File(str(path), separate_channels=True) as f: out = {}; [out.update({n: np.array(c.pixels) for n, c in p.channels.items()}) for p in f.parts]; return out
