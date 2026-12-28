"""Runs inside Blender: blender -b scene.blend -P blend_render.py -- out_prefix tier samples percent [key=value ...]
Renders an unmodified scene with Tambora (tier 0..3) or, as the reference, with Cycles on the CPU (tier `cycles`), without denoising unless denoiser=OIDN is given or the file asks for it, and writes <prefix>.exr, <prefix>.png (the scene's own view transform) and <prefix>.json (times, VRAM, warnings)."""
import sys, os, json, time, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / 'addon')]; os.environ.setdefault('TAMBORA_CACHE', str(ROOT / '.cache/pipelines')); os.environ.setdefault('TAMBORA_LIB', str(ROOT / 'build/tambora.so'))
import bpy, tambora
from tambora import properties
out, tier, samples, pct, *kv = sys.argv[sys.argv.index('--') + 1:]
try: tambora.register()
except Exception as e: print('register:', e)
sc = bpy.context.scene; r = sc.render; r.engine = 'TAMBORA'; r.resolution_percentage = int(pct); sc.tambora.samples = int(samples)
T = sc.tambora
def tier_of(v): items = [i.identifier for i in T.bl_rna.properties['tier'].enum_items]; return next((i for i in items if i.endswith(v)), None) or next(i[0] for i in properties.TIERS if i[3] == int(v))  # by the number the library knows, not by the place in the menu
if tier != 'cycles': T.tier = tier_of(tier)
for x in kv:
    k, v = x.split('='); O = sc.cycles if k.startswith('cycles.') else T; k = k.removeprefix('cycles.'); cur = getattr(O, k); setattr(O, k, type(cur)(float(v)) if not isinstance(cur, str) else v)
from tambora import context, binding as B; import ctypes as C
gpu, begin_, end_ = {}, context.Context.begin, context.Context.end
def begin(self, st):
    t = time.perf_counter(); begin_(self, st); gpu.update(begin_s=time.perf_counter() - t, width=st.width, height=st.height); gpu['t'] = time.perf_counter()
def end(self): # GPU time per pass, summed over the render
    gpu['sample_s'] = time.perf_counter() - gpu.pop('t'); end_(self); n = C.c_uint32(64); T_ = (B.structs['tbTiming'] * 64)(); B.call('tbGetTimings', self.h, C.byref(T_), C.byref(n)); i = self.info()
    gpu.update(passes={T_[k].name.decode(): (round(T_[k].ms, 3), T_[k].count) for k in range(min(n.value, 64))}, vram_mb=i.vramAllocated / 2 ** 20, vram_peak_mb=i.vramPeak / 2 ** 20)
context.Context.begin, context.Context.end = begin, end
if tier == 'cycles': r.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.samples = int(samples); sc.cycles.use_adaptive_sampling = sc.cycles.use_denoising = False
r.use_border = False; im = r.image_settings; im.file_format = 'OPEN_EXR'; im.color_depth = '32'; r.filepath = out + '.exr'; t = time.time(); bpy.ops.render.render(write_still=True); dt = time.time() - t
import numpy as np; px = bpy.data.images.load(out + '.exr'); a = np.empty(len(px.pixels), np.float32); px.pixels.foreach_get(a); np.save(out + '.npy', a.reshape(px.size[1], px.size[0], -1)[::-1]); bpy.data.images.remove(px)
im.file_format = 'PNG'; im.color_depth = '8'; bpy.data.images['Render Result'].save_render(out + '.png')
from tambora import engine
json.dump(dict({k: v for k, v in engine.last.items() if isinstance(v, (int, float, str))}, total=dt, gpu=gpu), open(out + '.json', 'w'), indent=1)
