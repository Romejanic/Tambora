"""Classroom, Ultra Speed, 8 samples: what is seen through the glass of the wall clock and through the panes above the door must not light up in patches that come and go with the seed.
The light cache once served such surfaces: a cell of 12 pixels with one extreme sample in it lit up as a whole, for one frame of an animation. Compared with the same renders without the cache.
    python3 tests/test_glass_cache.py        two runs of Blender side by side, about a minute"""
import json, os, pathlib, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parents[1]; FILE = pathlib.Path(os.environ.get('TAMBORA_CLASSROOM', '/workspace/projekt-tambora/tools/scenes/classroom/classroom/classroom.blend')); SEEDS, B = 24, 8
SPOTS = dict(clock=(1021, 264, 1053, 296), panes=(300, 300, 316, 332))  # x0, y0, x1, y1 from the top left in 1920 x 1080


def inside():
    import bpy, numpy as np
    sys.path[:0] = [str(ROOT / 'addon')]; import tambora; tambora.register(); s = bpy.context.scene; r = s.render; t = s.tambora; out = sys.argv[sys.argv.index('--') + 1]
    r.engine = 'TAMBORA'; r.resolution_x, r.resolution_y, r.resolution_percentage = 1920, 1080, 100; r.use_border = r.use_compositing = r.use_sequencer = False; r.use_persistent_data = True; s.cycles.use_animated_seed = False
    t.tier = 'ULTRA'; t.samples = 8; t.animation = 'FRAMES'; t.denoiser = 'NONE'; im = r.image_settings; im.file_format = 'OPEN_EXR'; im.color_depth = '32'; P = {k: [] for k in SPOTS}
    for seed in range(SEEDS):
        s.cycles.seed = seed; r.filepath = out + '.exr'; bpy.ops.render.render(write_still=True); i = bpy.data.images.load(out + '.exr'); a = np.empty(len(i.pixels), np.float32); i.pixels.foreach_get(a); a = a.reshape(1080, 1920, -1)[::-1, :, :3].mean(2); bpy.data.images.remove(i)
        for k, (x0, y0, x1, y1) in SPOTS.items(): P[k].append(a[y0:y1, x0:x1].reshape((y1 - y0) // B, B, (x1 - x0) // B, B).mean((1, 3)))
    json.dump({k: (np.std(v, 0) / np.mean(v, 0)).mean().item() for k, v in P.items()} | {k + ' level': float(np.mean(v)) for k, v in P.items()}, open(out + '.json', 'w'))


def main():
    ok = True; out = ROOT / 'tests/out/glass_cache'; out.mkdir(parents=True, exist_ok=True); jobs = []
    if not FILE.exists(): print('SKIP: no', FILE); return 0
    for n, env in (('cache', {}), ('without', dict(TAMBORA_STILL_CACHE='0'))): (out / f'{n}.json').unlink(missing_ok=True); jobs.append((n, subprocess.Popen([os.environ['BLENDER'], '-b', '--disable-autoexec', str(FILE), '-P', __file__, '--', str(out / n)], env=os.environ | env, stdout=open(out / f'{n}.log', 'w'), stderr=subprocess.STDOUT)))
    for n, p in jobs: p.wait(400)
    a, b = (json.loads((out / f'{n}.json').read_text()) for n in ('cache', 'without'))
    for k in SPOTS:
        good = a[k] < 1.5 * b[k]; ok &= good; print('PASS' if good else 'FAIL', f'{k}: no patches from seed to seed', f'scatter {a[k]:.3f}, without the light cache {b[k]:.3f}')
        print('INFO', f"{k}: brightness against the same without the cache {a[k + ' level'] / b[k + ' level'] - 1:+.1%}")
    print('GATE glass cache:', 'PASS' if ok else 'FAIL'); return 0 if ok else 1


if __name__ == '__main__':
    if 'bpy' in sys.modules or '--' in sys.argv: inside()
    else: sys.exit(main())
