# Blender side of tools/bench/run.py: what pressing F12 costs, start to finish, at the settings of the file.
# blender -b file.blend -P f12.py -- ENGINE out_dir [n=3] [pct=..] [png=..] [tag=..] [map=1] [<add-on property>=..]
# Prints one line "F12 <engine> run <i> <seconds>" per render. Run 0 pays for kernel and shader loading and is not counted by the driver.
import bpy, sys, time, os, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[2]
a = sys.argv[sys.argv.index('--') + 1:]; eng, out = a[0], a[1]; kv = dict(x.split('=') for x in a[2:]); tag = kv.get('tag', eng.lower())  # tag: name of the pictures, to keep several settings side by side
if eng == 'CYCLES' and 'tag' in kv: tag += '_cycles'
if eng == 'TAMBORA':
    sys.path[:0] = [str(ROOT / 'addon')]; os.environ.setdefault('TAMBORA_CACHE', str(ROOT / '.cache/pipelines')); os.environ.setdefault('TAMBORA_LIB', str(ROOT / 'build/tambora.so'))
    import tambora; tambora.register()
sc = bpy.context.scene; r = sc.render; r.engine = eng
if 'pct' in kv: r.resolution_percentage = int(kv['pct'])
if eng == 'CYCLES': # the fastest Cycles there is on this machine: OptiX on the GPU
    p = bpy.context.preferences.addons['cycles'].preferences; p.compute_device_type = kv.get('dev', 'OPTIX'); p.get_devices()
    for d in p.devices: d.use = d.type == p.compute_device_type
    active = [d.name for d in p.devices if d.use]
    if not active: raise RuntimeError(f'No {p.compute_device_type} device available')
    print('DEVICE', p.compute_device_type, *active, flush=True)
    sc.cycles.device = 'GPU'
    if 'samples' in kv: sc.cycles.samples = int(kv['samples'])
else:
    T = sc.tambora  # any property of the add-on: budget=CYCLES, tier=FULL, samples=64, denoiser=OIDN_FAST, budget_noise=0.02
    for k, v in kv.items():
        if k in T.bl_rna.properties: cur = getattr(T, k); setattr(T, k, v if isinstance(cur, str) else type(cur)(float(v)))
    if kv.get('budget') == 'FAST' and T.tier != 'ACCUMULATE':
        raise ValueError('Fast budget requires tier=ACCUMULATE')
    if 'map' in kv:  # samples per pixel and the picture before denoising, as <out>/<tag>_samples.npy and _noisy.npy: read after the render, outside its sampling time
        import numpy as np; from tambora import context as X; begin_, end_ = X.Context.begin, X.Context.end; size = {}
        def begin(self, st): size.update(w=st.width, h=st.height); begin_(self, st)
        def end(self):
            end_(self); w, h = size['w'], size['h']; a = self.read(27, w, h, 1).reshape(h, w)[::-1]; np.save(os.path.join(out, tag + '_samples.npy'), a.astype(np.float16)); np.save(os.path.join(out, tag + '_noisy.npy'), self.read(26, w, h, 4).reshape(h, w, 4)[::-1, :, :3].astype(np.float16))
        X.Context.begin, X.Context.end = begin, end
if 'persistent' in kv: r.use_persistent_data = bool(int(kv['persistent']))
c = sc.cycles; r.image_settings.file_format = 'PNG'
if 'png' in kv: r.image_settings.compression = int(kv['png'])
print('PNG compression', r.image_settings.compression, flush=True)
print('SETTINGS', eng, r.resolution_x * r.resolution_percentage // 100, r.resolution_y * r.resolution_percentage // 100, 'samples', c.samples, 'adaptive', c.use_adaptive_sampling, round(c.adaptive_threshold, 4), 'denoise', c.use_denoising, flush=True)
for i in range(int(kv.get('n', 3))):
    r.filepath = os.path.join(out, f'{tag}_{i}'); t = time.perf_counter(); bpy.ops.render.render(write_still=True); print('F12', eng, 'run', i, round(time.perf_counter() - t, 3), flush=True)

# Optional sweep after the untouched F12 runs. Use a separate log marker and
# filenames so a tuned configuration can never substitute for the default.
if eng == 'TAMBORA' and 'lights' in kv:
    old = sc.tambora.light_candidates
    try:
        for count in map(int, kv['lights'].split(',')):
            if not 1 <= count <= 64: raise ValueError('Invalid light candidate count')
            sc.tambora.light_candidates = count
            print('LIGHT TRIAL', count, flush=True)
            r.filepath = os.path.join(out, f'lights_{count}')
            t = time.perf_counter()
            bpy.ops.render.render(write_still=True)
            print('LIGHT TIME', count, round(time.perf_counter() - t, 3), flush=True)
    finally:
        sc.tambora.light_candidates = old
