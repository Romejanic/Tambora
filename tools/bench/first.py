#!/usr/bin/env python3
"""What a user waits for in a fresh Blender: the first F12 (tier Full, 32 samples), the first picture in real time, and both again when warm.
  tools/bench/first.py <cache folder> [scene ...] [order=final,live] [log=prefix]      the cache folder is used as it is: empty = nothing prepared
The driver's own shader cache is off, so only the library's cache can help. Holds the GPU lock per scene."""
import sys, os, re, fcntl, subprocess, pathlib
R = pathlib.Path(__file__).resolve().parents[2]
if 'bpy' in sys.modules or '--' in sys.argv and '-P' in sys.argv:  # inside Blender
    import bpy, time
    out, order, tag = sys.argv[sys.argv.index('--') + 1:]; sys.path[:0] = [str(R / 'addon')]; import tambora; from tambora import engine; tambora.register(); sc = bpy.context.scene; sc.render.engine = 'TAMBORA'; sc.tambora.tier = 'FULL'; sc.render.image_settings.file_format = 'PNG'
    for rnd in ('first', 'warm'):
        for what in order.split(','):
            sc.tambora.samples = 32 if what == 'final' else 1; sc.tambora.denoiser = 'NONE' if what == 'final' else 'AUTO'; os.environ.pop('TAMBORA_FINAL_REALTIME', None)
            if what != 'final': os.environ['TAMBORA_FINAL_REALTIME'] = 'TEMPORAL'  # real time, as the viewport runs it (no setting offers that for final renders)
            print('FIRSTBEGIN', rnd, what, flush=True); t = time.perf_counter(); sc.render.filepath = f'{out}/{tag}_{what}_{rnd}'; bpy.ops.render.render(write_still=True); d = engine.last
            print(f'FIRST {rnd} {what} wall {time.perf_counter() - t:.2f} sync {d.get("sync_seconds", 0):.2f} render {d.get("render_seconds", 0):.2f}', flush=True)
else:
    S = R.parent / 'tools/scenes'; SC = dict(bmw=S / 'bmw/BMW27.blend', classroom=S / 'classroom/classroom/classroom.blend', junkshop=S / 'junkshop/junkshop/main.blend', barbershop=S / 'barbershop/barbershop_interior/main.blend')
    a = sys.argv[1:]; cache = a[0]; kv = dict(x.split('=') for x in a[1:] if '=' in x); names = [x for x in a[1:] if x in SC] or list(SC); os.makedirs(cache, exist_ok=True)
    env = dict(os.environ, TAMBORA_CACHE=os.path.abspath(cache), TAMBORA_LIB=os.environ.get('TAMBORA_LIB', str(R / 'build/tambora.so')), __GL_SHADER_DISK_CACHE='0', TAMBORA_SUBMIT_LOCK='', TAMBORA_SHADER_LOG='1')
    for n in names:
        out = R / 'tests/out/first' / n; out.mkdir(parents=True, exist_ok=True); locks = [open('/tmp/tambora_gpu.lock' + x, 'w') for x in ('.gate', '')]; [fcntl.flock(x, fcntl.LOCK_EX) for x in locks]
        p = subprocess.run([os.environ.get('BLENDER', 'blender'), '-b', str(SC[n]), '-P', __file__, '--', str(out), kv.get('order', 'final,live'), kv.get('log', 'first')], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, timeout=1200); [x.close() for x in locks]
        (out / f'{kv.get("log", "first")}.log').write_text(p.stdout)
        for seg in p.stdout.split('FIRSTBEGIN ')[1:]:
            m = re.search(r'^FIRST (.*)$', seg, re.M); c = [(float(t), k) for k, t in re.findall(r'compiled (\S+) \[.*?\] in ([\d.]+) s', seg)]; bg = len(re.findall(r'compiled in the background', seg))
            print(f'{n:10} {m[1] if m else "FAILED"}  | {len(c)} pipelines, {sum(t for t, _ in c):.1f} s of compiling waited for, {bg} in the background |', '; '.join(f'{k} {t:.1f}' for t, k in sorted(c, reverse=True)[:6]), flush=True)
        for l in dict.fromkeys(re.findall(r'spec \w.*', p.stdout)): print('  ', l)
