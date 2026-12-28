"""Runs inside Blender: blender -b scene.blend -P blend_timing.py -- out.json name tier:samples [tier:samples ...] [oom]
Renders the unmodified scene at 1280 x 720 in each tier and records GPU time per sample and pass, and video memory. `oom`: afterwards one render with too little
video memory, which must end with a message, and one more that must work again."""
import sys, os, json, time, pathlib, fcntl
ROOT = pathlib.Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / 'addon')]; os.environ.setdefault('TAMBORA_CACHE', str(ROOT / '.cache/pipelines')); os.environ.setdefault('TAMBORA_LIB', str(ROOT / 'build/tambora.so'))
import bpy, tambora, numpy as np, ctypes as C
from tambora import context, binding as B
tambora.register(); out, name, *runs = sys.argv[sys.argv.index('--') + 1:]; sc = bpy.context.scene; r = sc.render; T = sc.tambora; r.engine = 'TAMBORA'
r.resolution_x, r.resolution_y, r.resolution_percentage, r.use_border = 1280, 720, 100, False; sc.cycles.use_adaptive_sampling = False; T.denoiser = 'NONE'; from tambora.properties import TIERS; items = {i[3]: i[0] for i in TIERS}  # by the number the library knows
begin_, end_ = context.Context.begin, context.Context.end; got, lock = {}, []
def begin(self, st): # other engines stay off the GPU while the samples run, a few seconds; not while the scene is loaded. No lock file: the caller has the GPU already
    begin_(self, st); p = os.environ.get('TAMBORA_SUBMIT_LOCK')
    if p: f = open(p, 'a'); fcntl.flock(f, fcntl.LOCK_EX); os.environ['TAMBORA_SUBMIT_LOCK'] = ''; lock[:] = [f, p]
def release():
    if lock: os.environ['TAMBORA_SUBMIT_LOCK'] = lock[1]; lock[0].close(); lock.clear()
def end(self):
    end_(self); release(); n = C.c_uint32(64); t = (B.structs['tbTiming'] * 64)(); B.call('tbGetTimings', self.h, C.byref(t), C.byref(n)); i = self.info(); got.update(passes={t[k].name.decode(): t[k].ms for k in range(min(n.value, 64))}, vram=i.vramPeak / 2 ** 20, val=i.validationErrors)
context.Context.begin, context.Context.end = begin, end
def render(tier, samples, path):
    got.clear(); T.tier = items[tier]; T.samples = samples; r.filepath = path; t = time.time(); err = ''
    try: bpy.ops.render.render(write_still=True)
    except RuntimeError as e: err = str(e).strip()
    release(); return time.time() - t, err
res = dict(rows=[], oom=None); r.image_settings.file_format = 'PNG'; base = out.removesuffix('.json')
for x in runs:
    if x == 'oom':
        os.environ['TAMBORA_VRAM_LIMIT_MB'] = '64'; _, e = render(tier, samples, base + '_oom.png'); del os.environ['TAMBORA_VRAM_LIMIT_MB']; _, again = render(tier, samples, base + '_again.png'); res['oom'] = dict(message=e, again=again or ('ok' if got else 'nothing rendered')); continue
    tier, samples = map(int, x.split(':')); t, e = render(tier, samples, f'{base}_t{tier}.png'); ps = {k: v / samples for k, v in got.get('passes', {}).items()}
    res['rows'].append(dict(scene=name, tier=tier, res='1280x720', frames=samples, ms_frame=round(sum(ps.values()), 3), total_s=round(t, 2), vram_mb=round(got.get('vram', 0)), error=e, passes={k: round(v, 3) for k, v in sorted(ps.items(), key=lambda p: -p[1]) if v >= .01}))
pathlib.Path(out).write_text(json.dumps(res, indent=1))
