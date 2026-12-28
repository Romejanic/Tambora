"""Gate 9: a 100-frame animation through Blender has no flicker and no popping (that passes sum to the image: test_denoise, test_addon).
Flicker is what changes against the mean of the frame before and after; smooth motion cancels out of that. Frames 1-50 have a still camera. `gate09.py ACCUMULATE` runs one tier."""
import sys, os, pathlib, subprocess, time; R = pathlib.Path(__file__).parent; sys.path[:0] = [str(R / 'lib')]
from scenes import *
W, H = 480, 270; TIERS = dict(ACCUMULATE=48, RASTER=8); only = sys.argv[1:]; todo = only or list(TIERS); D = RESULTS / 'phase09'
g = Gate(9, 5 * len(todo))
for tier in todo:
    o = OUT / 'gate09' / tier; o.mkdir(parents=True, exist_ok=True); t = time.time()
    with gpu_lock(): p = subprocess.run([os.environ['BLENDER'], '-b', '--factory-startup', '-P', R / 'scenes/anim.py', '--', o, tier, str(TIERS.get(tier, 1)), str(W), str(H)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=1500); log = p.stdout.decode('utf8', 'replace'); (o / 'log.txt').write_text(log)
    g.check(f'{tier}: 100 frames rendered', 'ANIMDONE' in log and 'Traceback' not in log and 'Tambora warning' not in log, f'{time.time() - t:.0f} s ' + ' '.join(l for l in log.splitlines() if 'Tambora warning' in l) if 'ANIMDONE' in log else log[-300:])
    if 'ANIMDONE' not in log: continue
    a = np.load(o / 'frames.npy'); v = np.clip(a, 0, 1) ** (1 / 2.2); hf = np.abs(v[1:-1] - (v[:-2] + v[2:]) / 2) * 255; L = a.mean((1, 2, 3)); b = v[:, :H // 8 * 8].reshape(100, H // 8, 8, W // 8, 8, 3).mean((2, 4, 5)) * 255; hb = np.abs(b[1:-1] - (b[:-2] + b[2:]) / 2)
    g.check(f'{tier}: finite, nothing black', np.isfinite(a).all() and (a.max((-1)) <= 0).mean() < 1e-4)
    g.check(f'{tier}: still regions do not flicker', np.median(hf[:47]) < 1.5 and np.percentile(hb[:47], 90) < 1., f'of 255: median pixel {np.median(hf[:47]):.2f}, 8x8 blocks: 90 % below {np.percentile(hb[:47], 90):.2f}, 99 % below {np.percentile(hb[:47], 99):.2f}')
    q = np.abs(L[1:-1] - (L[:-2] + L[2:]) / 2) / L.mean(); g.check(f'{tier}: no jump in brightness', q.max() < .004, f'largest {q.max() * 100:.3f} % at frame {q.argmax() + 2}')
    k = hb.max((1, 2)); big = np.median(k) * 4 + 2; g.check(f'{tier}: nothing pops', k.max() < big, f'worst block change {k.max():.1f} at frame {k.argmax() + 2}, usual {np.median(k):.1f}')
    heat = lambda x: np.repeat(np.clip(x.max(-1, keepdims=True) / 16, 0, 1) ** 2.2, 3, -1); sheet(D / f'anim_{tier.lower()}.png', [(f'frame {f}', a[f - 1]) for f in (1, 12, 25, 37, 50, 62, 75, 87, 100)] + [('flicker, frames 2-49, mean (white = 16 of 255)', heat(hf[:48].mean(0))), ('flicker, frames 2-49, worst', heat(hf[:48].max(0))), ('flicker, frames 51-99, mean', heat(hf[50:].mean(0)))], 3, f'Gate 9: 100 frames, {tier}, {TIERS.get(tier, 1)} samples')
sys.exit(0 if g.finish() else 1)
