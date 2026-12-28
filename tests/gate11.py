"""Gate 11: BMW27, Classroom, Junk Shop, Barbershop as downloaded, through Blender, in tier 3 with Tambora's denoiser switched on
(the only setting changed besides samples and size: these old files have denoising off, and the add-on follows the file). No unsupported nodes, nothing pink, no fireflies,
no noise at the target time; the rest of the checklist (leaks, missing objects) is for the eye: tests/results/phase11. `gate11.py bmw` runs one scene; SAMPLES=n, PCT=n change the defaults."""
import sys, os, json, subprocess, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from harness import *
import gate10
N, PCT = os.environ.get('SAMPLES', '128'), os.environ.get('PCT', '50'); only = [a for a in sys.argv[1:] if a in gate10.SCENES] or list(gate10.SCENES); D = OUT / 'gate11'; D.mkdir(parents=True, exist_ok=True); R11 = RESULTS / 'phase11'
g = Gate(11, 5 * len(only)); items = []; EYE = 'nothing pink (missing texture or node)'
for k in only:
    def one():
        name, blend = gate10.SCENES[k]; o = D / k; [p.unlink() for p in D.glob(f'{k}.*')]
        with gpu_lock(): p = subprocess.run([gate10.BLENDER, '-b', '--disable-autoexec', str(blend), '-P', str(ROOT / 'tests/lib/blend_render.py'), '--', str(o), '3', N, PCT, 'denoiser=OIDN'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=1500, env=dict(os.environ, TAMBORA_VALIDATION='0')); log = p.stdout.decode('utf8', 'replace'); (D / f'{k}.log').write_text(log)
        if not (D / f'{k}.npy').exists(): g.check(f'{name}: renders', False, log[-400:]); return
        a = np.load(D / f'{k}.npy')[..., :3]; info = json.loads((D / f'{k}.json').read_text()); warn = sorted({l.split('Tambora warning: ')[1] for l in log.splitlines() if 'Tambora warning: ' in l})
        g.check(f'{name}: renders', np.isfinite(a).all() and 'Traceback' not in log and a.mean() > 1e-3, f"{a.shape[1]}x{a.shape[0]}, {N} samples, {info['total']:.0f} s in all, {info['gpu'].get('sample_s', 0):.1f} s of it sampling, {info['gpu'].get('vram_mb', 0):.0f} MB")
        bad = [w for w in warn if any(s in w.lower() for s in ('support', 'not denoised', 'missing', 'implement', 'refused', 'left out', 'ignored'))]; g.check(f'{name}: no unsupported nodes or features', not bad, '; '.join(bad) or '; '.join(warn) or 'no warnings')
        t = np.clip(a / (a + np.median(a.max(-1)) * 4 + 1e-6), 0, 1); pad = np.pad(t.max(-1), 2, 'edge'); n = np.sort(np.stack([pad[2 + y:pad.shape[0] - 2 + y, 2 + x:pad.shape[1] - 2 + x] for y in range(-2, 3) for x in range(-2, 3) if x or y]), 0)
        m = t.max(-1); hot = []
        for y, x in np.argwhere(m > n[-2] + .25): # a firefly outshines everything around it; lettering and highlights have pixels like it nearby
            w = m[max(y - 16, 0):y + 17, max(x - 16, 0):x + 17].copy(); cy, cx = min(y, 16), min(x, 16); w[max(cy - 1, 0):cy + 2, max(cx - 1, 0):cx + 2] = 0; hot += [(int(x), int(y))] if m[y, x] > np.sort(w, None)[-3] + .1 else []
        g.check(f'{name}: no fireflies', len(hot) <= 3, f'{len(hot)} single bright pixels {hot[:8]}')
        # noise: what a 3x3 median removes in places without edges, as seen on the screen
        v = t.mean(-1); e = np.abs(v[1:-1, 1:-1] - (v[:-2, 1:-1] + v[2:, 1:-1] + v[1:-1, :-2] + v[1:-1, 2:]) / 4); h, w = e.shape[0] // 16 * 16, e.shape[1] // 16 * 16; b = np.median(e[:h, :w].reshape(h // 16, 16, w // 16, 16), (1, 3)); g.check(f'{name}: no visible noise', np.percentile(b, 95) < .02, f'95 % of the blocks below {np.percentile(b, 95):.4f}')
        pink = (a[..., 0] > .7) & (a[..., 2] > .7) & (a[..., 1] < .15 * a[..., 0]); g.check(f'{name}: {EYE}', pink.mean() < 1e-3, f'{pink.sum()} pixels')
        R11.mkdir(parents=True, exist_ok=True); im = Image.open(D / f'{k}.png').convert('RGB'); im.save(R11 / f'{k}.png'); (R11 / f'{k}.txt').write_text(f"{name}, unmodified, tier 3, {N} samples plus denoiser, {info['gpu'].get('sample_s', 0):.1f} s of sampling")
    g.run(gate10.SCENES[k][0], one)
sys.exit(0 if g.finish() else 1)
