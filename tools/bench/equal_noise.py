"""Time to equal noise: Cycles against the tiers of Tambora, without denoiser and without early stop.

  blender -b file.blend -P tools/bench/equal_noise.py -- OUT_DIR SCENE [engines=CYCLES,FULL,HYBRID,ULTRA] [width=960] [cycles=32,128,512] [tambora=8,32,128] [adaptive=10,30,100]
  python tools/bench/equal_noise.py OUT_DIR [SCENE..]      the table

Every setting renders one picture with each of two seeds, as F12 does (start to saved picture), after a warm-up. Noise: difference of the two pictures as they are seen (view transform of the
file, steps of 255), so that bias of either engine does not count; 'typical' is the median over blocks of 8 by 8 pixels, where rare bright dots do not count. Time grows with the samples from a fixed part (reading
the scene, saving), both are fitted; noise is interpolated between the sample counts on logarithmic scales. The engine CYCLES_AD is Cycles with its own adaptive sampling: `adaptive` lists 1 / noise threshold (100 is
Blender's default of 0.01), with at most 4096 samples; its time is interpolated over the noise. The graphics card must be free."""
import sys, os, json, time, pathlib
try: import bpy
except ImportError: bpy = None


def render():
    a = sys.argv[sys.argv.index('--') + 1:]; out = pathlib.Path(a[0]) / a[1]; kv = dict(x.split('=') for x in a[2:]); out.mkdir(parents=True, exist_ok=True); s = bpy.context.scene; r = s.render; c = s.cycles
    engines = kv.get('engines', 'CYCLES,FULL,HYBRID,ULTRA').split(','); width = int(kv.get('width', 960)); counts = {'CYCLES': kv.get('cycles', '32,128,512'), 'CYCLES_AD': kv.get('adaptive', '10,30,100'), None: kv.get('tambora', '8,32,128')}
    if any(not e.startswith('CYCLES') for e in engines):
        root = pathlib.Path(__file__).resolve().parents[2]; sys.path[:0] = [str(root / 'addon')]; os.environ.setdefault('TAMBORA_CACHE', str(root / '.cache/pipelines')); os.environ.setdefault('TAMBORA_LIB', str(root / 'build/tambora.so')); import tambora; tambora.register()
    r.resolution_percentage = 100; r.resolution_x, r.resolution_y = width, round(r.resolution_y * width / r.resolution_x / 2) * 2; r.use_compositing = r.use_sequencer = False; r.dither_intensity = 0; r.use_border = False
    f = r.image_settings
    if hasattr(f, 'media_type'): f.media_type = 'IMAGE'
    f.file_format = 'PNG'; f.color_mode = 'RGB'; f.color_depth = '8'; f.compression = 15
    for fc in list(s.animation_data.drivers) if s.animation_data else []:  # some files drive the seed
        if 'seed' in fc.data_path: s.animation_data.drivers.remove(fc)
    act = s.animation_data.action if s.animation_data else None  # others animate it (Classroom): both pictures would get the same seed
    for layer in act.layers if act else []:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for fc in [x for x in bag.fcurves if 'seed' in x.data_path]: bag.fcurves.remove(fc)
    c.use_animated_seed = False; c.use_adaptive_sampling = False; c.use_denoising = False; c.time_limit = 0
    p = bpy.context.preferences.addons['cycles'].preferences; p.compute_device_type = 'OPTIX'; p.get_devices(); c.device = 'GPU'
    for d in p.devices: d.use = d.type == 'OPTIX'
    file = out / 'times.json'; data = json.loads(file.read_text()) if file.is_file() else {}
    for e in engines:
        cy = e.startswith('CYCLES'); r.engine = 'CYCLES' if cy else 'TAMBORA'; c.use_adaptive_sampling = e == 'CYCLES_AD'; c.adaptive_min_samples = 0; ns = [int(x) for x in counts[e if cy else None].split(',')]; rows = {}
        if not cy: t = s.tambora; t.tier = e; t.early_stop = False; t.denoiser = 'NONE'
        def go(n, seed, name):
            c.seed = seed
            if e == 'CYCLES_AD': c.samples = 4096; c.adaptive_threshold = 1 / n
            elif cy: c.samples = n
            else: s.tambora.samples = n
            r.filepath = str(out / name); t0 = time.perf_counter(); bpy.ops.render.render(write_still=True); return time.perf_counter() - t0
        for _ in range(2): go(ns[0], 9, f'{e}_warm')
        for n in ns: rows[n] = [go(n, seed, f'{e}_{n}_{seed}') for seed in (1, 2)]; print('EQ', a[1], e, n, *(round(x, 3) for x in rows[n]), flush=True)
        data[e] = rows; file.write_text(json.dumps(data))


def table(out, scenes):
    import numpy as np; from PIL import Image
    out = pathlib.Path(out); total = {}
    for d in sorted(x for x in out.iterdir() if (x / 'times.json').is_file() and (not scenes or x.name in scenes)):
        data = json.loads((d / 'times.json').read_text()); L = lambda n: np.asarray(Image.open(d / f'{n}.png').convert('RGB'), np.float32); fit = {}; print(f'\n{d.name}')
        for e, rows in data.items():
            ns = sorted(map(int, rows)); q = []
            for n in ns: x = np.abs(L(f'{e}_{n}_1') - L(f'{e}_{n}_2')); h, w = x.shape[0] // 8 * 8, x.shape[1] // 8 * 8; b = (x[:h, :w] ** 2).reshape(h // 8, 8, w // 8, 8, 3).mean((1, 3, 4)); q.append((float(np.sqrt((x ** 2).mean() / 2)), float(np.sqrt(np.median(b) / 2)), min(rows[str(n)])))
            if min(x[0] for x in q) < 0.05: print(f'  {e}: the two pictures are the same, the seed did not reach it'); continue
            k, t0 = np.polyfit(ns, [x[2] for x in q], 1); mean = L(f'{e}_{ns[-1]}_1').mean(); fit[e] = (np.log(ns), np.log([x[0] for x in q]), np.log(np.maximum([x[1] for x in q], 1e-3)), max(t0, 0), k, ns, q)
            print((f'  {e:7s} mean {mean:5.1f}, 1 / threshold | ' if e == 'CYCLES_AD' else f'  {e:7s} fixed {max(t0, 0):5.2f} s, per sample {k * 1000:6.1f} ms, mean {mean:5.1f} | ') + ' | '.join(f'{n}: {x[2]:.2f} s, noise {x[0]:.2f}, typical {x[1]:.2f}' for n, x in zip(ns, q)))
        if 'CYCLES' not in fit: continue
        cy = fit['CYCLES']
        for e, f in fit.items():
            if e == 'CYCLES': continue
            line = []
            for i, n in enumerate(cy[5]):
                for w, name in ((1, 'noise'), (2, 'typical')):
                    if e == 'CYCLES_AD':
                        y = f[w]; o = np.argsort(y); T = np.log([z[2] for z in f[6]]); out_of = not y.min() - .05 <= cy[w][i] <= y.max() + .05
                        ratio = cy[6][i][2] / float(np.exp(np.interp(cy[w][i], y[o], T[o]))); line.append(f'{name} ' + ('not reached' if out_of else f'{ratio:.2f}x')); out_of or total.setdefault((e, n, name), []).append(ratio); continue
                    x, y = f[0], f[w]; j = int(np.clip(np.searchsorted(-y, -cy[w][i]) - 1, 0, len(x) - 2)); N = float(np.exp(x[j] + (cy[w][i] - y[j]) * (x[j + 1] - x[j]) / (y[j + 1] - y[j]))); t = f[3] + f[4] * max(N, 1); ratio = cy[6][i][2] / t; line.append(f'{name} {ratio:.2f}x with {N:.0f}'); total.setdefault((e, n, name), []).append(ratio)
            print(f'  {e:7s} faster at the noise of Cycles ' + ' | '.join(f'{n}: {a}, {b}' for n, a, b in zip(cy[5], line[::2], line[1::2])))
    print('\nGeometric mean, times as fast at equal noise')
    for (e, n, name), v in total.items(): print(f'  {e:7s} Cycles {n:4d} {name:8s} {np.exp(np.mean(np.log(v))):.2f}x (worst {min(v):.2f}x, {len(v)} scenes)')


if bpy: render()
else: table(sys.argv[1], sys.argv[2:])
