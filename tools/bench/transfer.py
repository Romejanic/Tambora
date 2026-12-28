# Where a warm F12 spends its time outside sampling: scene transfer (Exporter.sync) and what follows the last sample.
# blender -b file.blend -P tools/bench/transfer.py -- out_dir [samples=4] [n=2] [top=45] [pct=..] [tier=..]      samples=0: as the scene says
# Run 0 warms up and is not profiled. Of the last run it prints
#   TIMELINE   seconds between the stations of one F12 (operator, engine.render, sync, sampling, _write, saving)
#   CALLS      every library function: calls and seconds inside it, split into transfer and the rest
#   PROFILE    cProfile of sync and of _write, by own time (library calls appear as binding.call)
# Sampling is cut to a few samples: only its surroundings are measured here. TAMBORA_SUBMIT_LOCK is the shared one unless set.
import bpy, sys, time, os, pathlib, cProfile, pstats, io
ROOT = pathlib.Path(__file__).resolve().parents[2]
a = sys.argv[sys.argv.index('--') + 1:]; out = a[0]; kv = dict(x.split('=') for x in a[1:]); N = int(kv.get('n', 2)); TOP = int(kv.get('top', 45))
sys.path[:0] = [str(ROOT / 'addon')]; os.environ.setdefault('TAMBORA_CACHE', str(ROOT / '.cache/pipelines')); os.environ.setdefault('TAMBORA_LIB', str(ROOT / 'build/tambora.so')); os.environ.setdefault('TAMBORA_SUBMIT_LOCK', '/tmp/tambora_gpu.lock')
import tambora; tambora.register()
from tambora import binding as B, engine as E, context as CX
from tambora.export import Exporter

clock = time.perf_counter; marks = []; calls = {}; phase = ['other']; prof = {}
def mark(name): marks.append((name, clock()))

call_ = B.call
def call(fn, *args):
    t = clock()
    try: return call_(fn, *args)
    finally: c = calls.setdefault((phase[0], fn), [0, 0., 0.]); d = clock() - t; c[0] += 1; c[1] += d; c[2] = max(c[2], d)
B.call = call

def timed(cls, name, label, profile):
    f = getattr(cls, name)
    def g(*args, **kw):
        mark(label + ' begin'); old = phase[0]; phase[0] = label; p = prof.setdefault(label, cProfile.Profile()) if profile and live[0] else None
        if p: p.enable()
        try: return f(*args, **kw)
        finally:
            if p: p.disable()
            phase[0] = old; mark(label + ' end')
    setattr(cls, name, g)

live = [False]
timed(Exporter, 'sync', 'sync', True); timed(E.TamboraRender, '_write', 'write', True); timed(E.TamboraRender, '_render', 'engine', False)
timed(CX.Context, '__init__', 'create', False); timed(CX.Context, 'close', 'close', False); timed(CX.Context, 'begin', 'begin', False); timed(CX.Context, 'end', 'end', False)

sc = bpy.context.scene; r = sc.render; r.engine = 'TAMBORA'; sc.tambora.tier = kv.get('tier', sc.tambora.tier); r.image_settings.file_format = 'PNG'; sc.tambora.samples = int(kv.get('samples', 4)) or sc.tambora.samples
if 'pct' in kv: r.resolution_percentage = int(kv['pct'])
for h, n in ((bpy.app.handlers.render_init, 'render_init'), (bpy.app.handlers.render_pre, 'render_pre'), (bpy.app.handlers.render_post, 'render_post'), (bpy.app.handlers.render_write, 'render_write'), (bpy.app.handlers.render_complete, 'render_complete')): h.append(lambda *_, n=n: mark(n))
for i in range(N):
    live[0] = i == N - 1; marks.clear(); calls.clear(); r.filepath = os.path.join(out, f'profile_{i}'); mark('operator'); bpy.ops.render.render(write_still=True); mark('done')
    print('F12 PROFILE run', i, round(marks[-1][1] - marks[0][1], 3), flush=True)

print('\nSTATS', {k: round(v, 3) if isinstance(v, float) else v for k, v in E.last.items()})
print('\nTIMELINE (seconds since the operator started, step)')
for (n, t), (_, p) in zip(marks, [marks[0]] + marks): print(f'  {t - marks[0][1]:8.3f} {t - p:8.3f}  {n}')
print('\nCALLS (phase, function, calls, seconds, longest)')
for ph in sorted({k[0] for k in calls}):
    rows = sorted(((v[1], k[1], v[0], v[2]) for k, v in calls.items() if k[0] == ph), reverse=True); print(f'  {ph}: {sum(x[0] for x in rows):.3f} s in {sum(x[2] for x in rows)} calls')
    for s, fn, n, mx in rows: print(f'    {fn:24} {n:7d} {s:9.3f} {mx:9.3f}')
for label, p in prof.items():
    s = io.StringIO(); st = pstats.Stats(p, stream=s); st.sort_stats('tottime').print_stats(TOP); print(f'\nPROFILE {label}, by own time\n' + s.getvalue())
    s = io.StringIO(); st = pstats.Stats(p, stream=s); st.sort_stats('cumulative').print_stats(TOP); print(f'\nPROFILE {label}, cumulative\n' + s.getvalue())
