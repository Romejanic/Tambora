# Blender side, for tuning by eye: one scene, loaded once, rendered with several settings of the add-on. Not a timing: it shares the GPU.
# blender -b file.blend -P variants.py -- out_dir [pct=..] name:key=value,key=value ...     keys: add-on properties, or TAMBORA_* variables of the library (environment)
# Writes <out>/<name>.png (the scene's view transform), <name>_samples.npy (samples per pixel) and prints "VARIANT name frames per_pixel seconds denoise_ms".
import bpy, sys, time, os, pathlib
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / 'addon')]; os.environ.setdefault('TAMBORA_CACHE', str(ROOT / '.cache/pipelines')); os.environ.setdefault('TAMBORA_LIB', str(ROOT / 'build/tambora.so')); os.environ.setdefault('TAMBORA_SUBMIT_LOCK', '/tmp/tambora_gpu.lock')
import tambora; tambora.register()
from tambora import context as X, engine, binding as B; import ctypes as C
a = sys.argv[sys.argv.index('--') + 1:]; out = a[0]; os.makedirs(out, exist_ok=True); sc = bpy.context.scene; r = sc.render; r.engine = 'TAMBORA'; r.use_persistent_data = True; r.image_settings.file_format = 'PNG'; T = sc.tambora; base = {p.identifier: getattr(T, p.identifier) for p in T.bl_rna.properties if not p.is_readonly and p.identifier != 'name'}
begin_, end_ = X.Context.begin, X.Context.end; size = {}; got = {}; env0 = {}
def begin(self, st): size.update(w=st.width, h=st.height); begin_(self, st)
def end(self):
    end_(self); w, h = size['w'], size['h']; n = C.c_uint32(64); t = (B.structs['tbTiming'] * 64)(); B.call('tbGetTimings', self.h, C.byref(t), C.byref(n)); got['ms'] = {t[k].name.decode(): t[k].ms for k in range(min(n.value, 64))}
    got['samples'] = self.read(27, w, h, 1).reshape(h, w)[::-1].astype(np.float16)
X.Context.begin, X.Context.end = begin, end
for v in a[1:]:
    if v.startswith('pct='): r.resolution_percentage = int(v[4:]); continue
    name, _, opts = v.partition(':'); kv = dict(x.split('=') for x in opts.split(',') if x)
    for k, x in base.items(): setattr(T, k, x)
    for k, x in env0.items():
        if x is None: os.environ.pop(k, None)
        else: os.environ[k] = x
    for k, x in kv.items():
        if k.startswith('TAMBORA_'): env0.setdefault(k, os.environ.get(k)); os.environ[k] = x
        else: cur = getattr(T, k); setattr(T, k, x if isinstance(cur, str) else type(cur)(float(x)))
    r.filepath = os.path.join(out, name); t = time.perf_counter(); bpy.ops.render.render(write_still=True); dt = time.perf_counter() - t; L = engine.last; np.save(os.path.join(out, name + '_samples.npy'), got['samples'])
    print('VARIANT', name, L['samples'], round(L['samples_per_pixel'], 1), 'render', round(L['render_seconds'], 2), 'denoise_ms', round(got['ms'].get('denoise', 0)), 'total', round(dt, 2), flush=True)
