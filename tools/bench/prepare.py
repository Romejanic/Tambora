#!/usr/bin/env python3
"""Time and size of preparing the general shader set, as after installing the add-on: Blender without a window, an empty or given cache.
  tools/bench/prepare.py <cache folder> [threads=N] [scene.blend]
Peak memory is the largest resident size of the Blender process. The driver's own shader cache is off."""
import os, sys, time, subprocess, pathlib, threading
R = pathlib.Path(__file__).resolve().parents[2]
if '--' in sys.argv and 'bpy' in sys.modules or os.environ.get('TAMBORA_PREPARE_INNER'):
    import bpy; sys.path[:0] = [str(R / 'addon')]; import tambora; tambora.register()
    if bpy.data.filepath: sc = bpy.context.scene; sc.render.engine = 'TAMBORA'; sc.tambora.tier = 'FULL'  # a file: its own variants as well
    t = time.perf_counter(); bpy.ops.tambora.prepare_shaders(wait=True); print(f'PREPARED in {time.perf_counter() - t:.1f} s', flush=True)
    from tambora import shaders, context; c = context.Context(); st = shaders._status(c); c.close()
    print(f'GENERAL {st.generalReady} of {st.generalTotal} on disk, {st.diskFiles} files before, {st.diskBytes / 2**20:.1f} MB written now', flush=True)
else:
    a = sys.argv[1:]; cache = os.path.abspath(a[0]); kv = dict(x.split('=') for x in a[1:] if '=' in x); blend = [x for x in a[1:] if x.endswith('.blend')]; os.makedirs(cache, exist_ok=True)
    env = dict(os.environ, TAMBORA_CACHE=cache, TAMBORA_SUBMIT_LOCK='/tmp/tambora_gpu.lock', __GL_SHADER_DISK_CACHE='0', TAMBORA_PREPARE_INNER='1', TAMBORA_LIB=os.environ.get('TAMBORA_LIB', str(R / 'build/tambora.so')))
    if 'threads' in kv: env['TAMBORA_SHADER_THREADS'] = kv['threads']
    p = subprocess.Popen([os.environ.get('BLENDER', 'blender'), '-b', *blend, '--factory-startup', '-P', __file__], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    peak = [0]
    def watch():
        while p.poll() is None:
            try: peak[0] = max(peak[0], int(next(l for l in open(f'/proc/{p.pid}/status') if l.startswith('VmRSS')).split()[1]))
            except Exception: pass
            time.sleep(0.5)
    threading.Thread(target=watch, daemon=True).start(); t = time.perf_counter(); out = p.communicate()[0]
    for l in out.splitlines():
        if l.startswith(('PREPARED', 'GENERAL', 'Traceback', 'Error')) or 'failed' in l: print(l)
    size = sum(f.stat().st_size for f in pathlib.Path(cache).rglob('*.bin')); n = len(list(pathlib.Path(cache).rglob('*.bin')))
    print(f'whole run {time.perf_counter() - t:.1f} s, cache {n} files {size / 2**20:.1f} MB, peak resident {peak[0] / 2**20:.2f} GB')
