# Blender side of tools/bench/profile.py: every tier of one scene in one Blender start.
# blender -b file.blend -P prof.py -- out_dir [tiers=RASTER,HYBRID,FULL,ACCUMULATE,PATH_PREVIEW] [frames=32] [pct=100]
# Per tier three renders: one sample (first use of the tier: loads its shaders), one sample again (time to first pixel, warm),
# then the frame as a user gets it (tier 3: the file's sample count; the other tiers: `frames` frames). Prints one PROF line each.
import bpy, sys, time, os, json, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[2]; a = sys.argv[sys.argv.index('--') + 1:]; out = a[0]; kv = dict(x.split('=') for x in a[1:])
sys.path[:0] = [str(ROOT / 'addon')]; os.environ.setdefault('TAMBORA_CACHE', str(ROOT / '.cache/pipelines')); os.environ.setdefault('TAMBORA_LIB', str(ROOT / 'build/tambora.so'))
import tambora; from tambora import engine
T = {}  # seconds inside the engine's own entry points during one render: what is left of the wall time is Blender's
def timed(cls, name, key, callback=True):
    f = getattr(cls, name)
    def run(a, k):
        t = time.perf_counter()
        try: return f(*a, **k)
        finally: T[key] = T.get(key, 0) + time.perf_counter() - t; STAMP[key + '_in'] = t; STAMP[key + '_out'] = time.perf_counter()
    g = {1: lambda self: run((self,), {}), 2: lambda self, a: run((self, a), {}), 3: lambda self, a, b: run((self, a, b), {})}[f.__code__.co_argcount] if callback else lambda *a, **k: run(a, k)  # Blender checks the argument count of engine callbacks
    setattr(cls, name, g)
ENG = next(c for c in vars(engine).values() if isinstance(c, type) and getattr(c, 'bl_idname', None) == 'TAMBORA')
# The scene transfer split by what it is spent on. Exclusive times: a nested part is taken out of the one around it.
SPLIT = {}; _stack = []
def part(owner, name, key):
    f = getattr(owner, name)
    def g(*a, **k):
        if not _stack and key != 'other': return f(*a, **k)  # outside the transfer: not counted here
        t = time.perf_counter(); _stack.append(0.)
        try: return f(*a, **k)
        finally:
            d = time.perf_counter() - t; inner = _stack.pop(); SPLIT[key] = SPLIT.get(key, 0) + d - inner
            if _stack: _stack[-1] += d
    setattr(owner, name, g)
from tambora import binding as _B, export as _X
from tambora.export import geometry as _G, images as _I, materials as _M
# Blender evaluates modifiers and subdivision of an object when its data is first asked for: that is in Geo.data.
class _Data:
    fget = staticmethod(_X.Geo.data.fget)
part(_Data, 'fget', 'Blender evaluating object data (modifiers, subdivision)'); _X.Geo.data = property(lambda g: g._data if g._data is not None else _Data.fget(g), _X.Geo.data.fset)
part(_X.Exporter, 'sync', 'other'); part(_X.Exporter, 'walk', 'object walk'); part(_X.Exporter, '_materials', 'materials compiled'); part(_X.Exporter, '_geometry', 'mesh arrays read and prepared')
part(_X.Exporter, '_instances', 'instances'); part(_G, 'particle_hair', 'hair strands read'); part(_I.ImageStore, 'prefetch', 'images'); part(_I.ImageStore, 'ref', 'images'); part(_B, 'call', 'library (upload, mesh records)')
timed(ENG, 'render', 'engine'); timed(engine.Box, 'release', 'release', False); timed(ENG, 'update_render_passes', 'passes')
tambora.register()
STAMP = {}
def MEM():
    """Share of the container's memory limit in use (cgroup v1 or v2), 0 when unknown. At the limit every large allocation waits for the
    kernel to free page cache, which doubles the time of the transfer and of writing passes: such a measurement is not the engine's."""
    for use, lim in (('/sys/fs/cgroup/memory/memory.usage_in_bytes', '/sys/fs/cgroup/memory/memory.limit_in_bytes'), ('/sys/fs/cgroup/memory.current', '/sys/fs/cgroup/memory.max')):
        try: return round(int(open(use).read()) / int(open(lim).read()), 3)
        except Exception: pass
    return 0
for h in ('render_init', 'render_pre', 'render_post', 'render_write', 'render_complete'): getattr(bpy.app.handlers, h).append(lambda *a, h=h: STAMP.__setitem__(h, time.perf_counter()))
sc = bpy.context.scene; r = sc.render; r.engine = 'TAMBORA'; r.image_settings.file_format = 'PNG'
if 'pct' in kv: r.resolution_percentage = int(kv['pct'])
if 'png' in kv: r.image_settings.compression = int(kv['png'])  # Blender's PNG effort, 0 to 100 (its default is 15): to tell its encoding time from ours
W, H = r.resolution_x * r.resolution_percentage // 100, r.resolution_y * r.resolution_percentage // 100
# Two rounds: every tier's first use, then per tier a warm single sample and the frame. Blender's memory is then warm for all tiers alike (in
# one round the tier that came first measured the start of the process), and the frame follows a render of its own tier, so the host caches
# hold what that tier needs (Junk Shop fills the 384 MiB cache of derived geometry: a change of tier evicts and recomputes).
for rnd in (0, 1):
    for tier in kv.get('tiers', 'RASTER,HYBRID,FULL,ACCUMULATE,PATH_PREVIEW').split(','):
        try:
            sc.tambora.tier = tier
            for tag, n in ((('first', 1),) if rnd == 0 else (('one', 1), ('frame', 0 if tier == 'ACCUMULATE' else int(kv.get('frames', 32))))):
                sc.tambora.samples = n; r.filepath = os.path.join(out, f'{tier.lower()}_{tag}'); print('PROFBEGIN', tier, tag, flush=True); sys.stderr.flush()
                T.clear(); SPLIT.clear(); t = time.perf_counter(); bpy.ops.render.render(write_still=True); wall = time.perf_counter() - t; st = dict(engine.last)
                print('STAMPS', tier, tag, ' '.join(f'{k}={v - t:.3f}' for k, v in sorted(STAMP.items(), key=lambda x: x[1])), f'end={wall:.3f}', flush=True); STAMP.clear()
                print('PROF', json.dumps(dict(tier=tier, tag=tag, wall=round(wall, 4), width=W, height=H, sync=round(st.get('sync_seconds', 0), 4), render=round(st.get('render_seconds', 0), 4), write=round(st.get('write_seconds', 0), 4), samples=st.get('samples', 0), vram_peak_mb=round(st.get('vram_peak', 0) / 2 ** 20), vram_used_mb=round(st.get('vram_used', 0) / 2 ** 20), split={k: round(v, 4) for k, v in SPLIT.items()}, mem_frac=MEM(), other_blenders=sum(1 for q in os.listdir('/proc') if q.isdigit() and int(q) != os.getpid() and os.path.exists(f'/proc/{q}/comm') and open(f'/proc/{q}/comm').read().strip() == 'blender') if os.path.isdir('/proc') else 0, load=os.getloadavg()[0] if hasattr(os, 'getloadavg') else 0, derived_cache_mb=round(_G._cache.size / 2**20), derived_cache_items=len(_G._cache.items), engine_s=round(T.get('engine', 0), 4), release_s=round(T.get('release', 0), 4), triangles=st.get('triangles'), instances=st.get('instances'))), flush=True)
        except Exception as e: print('PROFERROR', tier, repr(e)[:300], flush=True)
