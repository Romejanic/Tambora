"""Final denoise (Open Image Denoise): less error, sharp textures, right alpha, no halos at lamps, the noisy image and the passes stay, and no library is no error."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from scenes import *
from test_memory import picture, uvquad, Env, remove
OUTDIR = RESULTS / 'denoise'; NOISY, ALPHA = 26, 4
PM = sum(1 << p for p in range(27)) # all passes of tbSettings.passMask
def rmse(a, b): return float(np.sqrt(((a[..., :3] - b[..., :3]) ** 2).mean()))
def relerr(a, b): a, b = a[..., :3], b[..., :3]; return float((np.abs(a - b) / (np.abs(b) + .05)).mean()) # bright spots do not decide alone
def still(e):
    """Textured floor and wall, glass, metal, a visible lamp, small bright lamps in shadow."""
    s = Scene(e); im = [s.image(picture(1024, k), srgb=1, mips=11) for k in range(2)]; v, f, uv = uvquad(4); m = s.mesh(v, f, uv=uv); s.add(m, s.material(texture=im[0], roughness=.6)); s.add(m, s.material(texture=im[1], roughness=.9), T(0, 3, 2, rx=90))
    b = s.mesh(*sphere(64)); s.add(b, s.material(transmission=1, roughness=0, base=(1, 1, 1)), T(-1.3, 0, .7, .7)); s.add(b, s.material(metallic=1, roughness=.25, base=(.95, .7, .4)), T(.3, .4, .7, .7)); s.add(b, s.material(base=(.2, .5, .8), roughness=.4, coat=1), T(1.8, -.2, .6, .6))
    s.add(b, s.material(base=(0, 0, 0), emission=(1, .7, .4), emission_strength=60), T(1., 2.2, 2.2, .08)); s.world((.2, .25, .35), .25); s.light('rect', T(-2, -1.5, 3.4, rx=25, ry=-30), power=120, size=(.8, .8), color=(1, .95, .85)); s.camera((.2, -6, 2.6), (0, 0, .8), 46, 4 / 3); return s
def cut(s): # objects over transparent film, one of them half transparent
    b = s.mesh(*sphere(64)); s.add(b, s.material(base=(.9, .3, .2), roughness=.5), T(-.9, 0, 0, .8)); s.add(b, s.material(base=(.3, .8, .3), alpha=.5), T(.9, 0, 0, .8)); s.world((.5, .6, .8), 1.); s.light('point', T(1, -3, 3), power=300, radius=.3); s.camera((0, -6, 0), (0, 0, 0), 32, 4 / 3)
def main():
    g = Gate(93, 16); W, H = 640, 480
    with gpu_lock(), Engine() as e:
        def quality():
            s = still(e); ref = s.render(W, H, samples=4096, clampIndirect=0.); rows = []; items = []
            for n in (8, 32, 128):
                a = s.render(W, H, samples=n, denoiser=2, clampIndirect=0.); ms = s.timings().get('denoise', (0, 0))[0]; noisy = s.read(NOISY, W, H); raw = s.render(W, H, samples=n, clampIndirect=0.); fast = s.render(W, H, samples=n, denoiser=3, clampIndirect=0.)
                rows.append(dict(samples=n, noisy=relerr(noisy, ref), high=relerr(a, ref), fast=relerr(fast, ref), ms=ms, same=float(np.abs(noisy - raw).max()))); items += [(f'{n} samples', noisy), (f'{n} denoised', a), ('reference 4096', ref)]
            sheet(OUTDIR / 'quality.png', items, 3); print(rows, flush=True)
            g.check('denoised is closer to the reference than noisy, at every sample count', all(r['high'] < .6 * r['noisy'] and r['fast'] < .7 * r['noisy'] for r in rows), [{k: round(v, 4) for k, v in r.items()} for r in rows])
            g.check('the noisy image stays available, unchanged', all(r['same'] == 0 for r in rows)); d = a[..., :3].mean() / ref[..., :3].mean() - 1; g.check('no brightness shift', abs(d) < .005, f'{d * 100:.3f} %')
            # texture: contrast of the checker edges on the back wall
            grad = lambda x: np.abs(np.diff(x[30:150, 150:500, :3].mean(-1), axis=1)); hi = grad(ref) > .5 * grad(ref).max(); r = [float(grad(x)[hi].mean() / grad(ref)[hi].mean()) for x in (s.render(W, H, samples=32, denoiser=2, clampIndirect=0.), a)]; g.check('texture edges keep their contrast', min(r) > .95, np.round(r, 3).tolist())
            # lamp: a ring around the visible bulb must be no brighter than in the reference
            y, x = np.unravel_index(np.argmax(ref[:, 320:, :3].sum(-1)), (H, W - 320)); x += 320; Y, X = np.mgrid[0:H, 0:W]; seen = ref[..., :3].sum(-1) > 5; yy, xx = np.nonzero(seen & (np.hypot(Y - y, X - x) < 40)); rad = np.hypot(yy - yy.mean(), xx - xx.mean()).max(); ring = np.hypot(Y - yy.mean(), X - xx.mean()); ring = (ring > rad + 2) & (ring < rad + 8)
            q = [float(v[ring][:, :3].mean()) for v in (ref, noisy, a)]; box = np.s_[max(int(y) - 30, 0):int(y) + 30, int(x) - 40:int(x) + 40]; big = lambda v: np.repeat(np.repeat(v[box], 5, 0), 5, 1); sheet(OUTDIR / 'lamp.png', [('noisy 128', big(noisy)), ('denoised', big(a)), ('reference', big(ref))], 3)
            g.check('no halo around a visible lamp', abs(q[2] / q[0] - 1) < .05, f'ring mean: reference {q[0]:.4f}, noisy {q[1]:.4f}, denoised {q[2]:.4f}'); crop = np.s_[20:260, 120:440]; sheet(OUTDIR / 'texture.png', [('noisy 32', items[3][1][crop]), ('denoised', items[4][1][crop]), ('reference', ref[crop])], 3)
        g.run('quality', quality)
        def alpha():
            s = Scene(e); cut(s); ref = s.render(W, H, samples=1024, flags=2 | 4 | 1); s.render(W, H, samples=16, flags=2 | 4 | 1, denoiser=2); a = s.read(0, W, H); n = s.read(NOISY, W, H); empty = (n[..., 3] == 0)
            over = lambda v: v[..., :3] + (1 - v[..., 3:4]) * np.where((np.mgrid[0:H, 0:W].sum(0) // 16 % 2)[..., None] > 0, .25, .6); sheet(OUTDIR / 'alpha.png', [('noisy 16 over checks', over(n)), ('denoised', over(a)), ('reference', over(ref))], 3)
            g.check('alpha is exactly the rendered one', empty.mean() > .3 and (a[..., 3] == n[..., 3]).all(), f'{empty.mean():.2f} empty'); g.check('nothing glows where the film is empty', (a[empty] == 0).all()); g.check('denoised over a background', relerr(over(a), over(ref)) < relerr(over(n), over(ref)), f'{relerr(over(a), over(ref)):.4f} < {relerr(over(n), over(ref)):.4f}')
        g.run('alpha', alpha)
        def passes():
            s = still(e); p = dict(dd=9, di=10, dc=11, gd=12, gi=13, gc=14, td=15, ti=16, tc=17, vd=18, vi=19, em=20, env=21); s.render(320, 240, samples=32, passMask=PM, denoiser=2); r = {k: s.read(v, 320, 240)[..., :3].astype(np.float64) for k, v in p.items()}
            t = (r['dd'] + r['di']) * r['dc'] + (r['gd'] + r['gi']) * r['gc'] + (r['td'] + r['ti']) * r['tc'] + r['vd'] + r['vi'] + r['em'] + r['env']; n = s.read(NOISY, 320, 240)[..., :3]; d = np.abs(t - n).max() / n.max(); g.check('light passes add up to the noisy image', d < 1e-3, f'{d:.2g}')
        g.run('passes', passes)
        def tiers():
            s = still(e); ref = s.render(320, 240, samples=1024); a = s.render(320, 240, tier=0, samples=1); s.render(320, 240, tier=0, samples=1, denoiser=3); b, n = s.read(0, 320, 240), s.read(NOISY, 320, 240); g.check('tier 0 denoises only when asked', (a == n).all() and np.abs(b - n).max() > 0, f'changed by {np.abs(b - n).mean():.4f}')
            s.render(320, 240, samples=8, denoiser=NONE); g.check('tier 3 denoises by default', np.abs(s.read(0, 320, 240) - s.read(NOISY, 320, 240)).max() > 0)
        g.run('tiers', tiers)
        def places():
            s = still(e); ref = s.render(320, 240, samples=1024); gpu = s.render(320, 240, samples=16, denoiser=2); noisy = s.read(NOISY, 320, 240)
            with Env(TAMBORA_OIDN_DEVICE='cpu'): cpu = s.render(320, 240, samples=16, denoiser=2); ms = s.timings().get('denoise', (0, 0))[0]
            g.check('CPU and GPU both clean the picture', max(relerr(gpu, ref), relerr(cpu, ref)) < .6 * relerr(noisy, ref) and ms > 0, f'error noisy {relerr(noisy, ref):.4f}, GPU {relerr(gpu, ref):.4f}, CPU {relerr(cpu, ref):.4f}; CPU {ms:.0f} ms'); used = e.info().vramAllocated >> 20; e.notes()
            with Env(TAMBORA_VRAM_LIMIT_MB=used + 40): low = s.render(320, 240, samples=16, denoiser=2)
            said = e.notes(); g.check('too little GPU memory: the CPU does it, and says so', rmse(low, cpu) < 1e-3 and len(said) == 1 and 'processor' in said[0], f'{rmse(low, cpu):.2g} {said}')
        g.run('places', places)
        def short(): # memory runs out in the middle of a film, because another program took it: the graphics card goes on denoising, and the pictures are the same
            w, h = 1280, 720; still(e)
            def same(a, b): d = np.abs(a - b)[..., :3].max(-1) / (a[..., :3].max(-1) + .05); return float(d.max()), float(d.mean()) # to a hundredth at most, 0.05 % on average: with little memory the ray traced tiers do without the buffers that only save time, and round elsewhere
            def film(s, limits, **kw):
                out = []
                for f, limit in enumerate(limits):
                    s.camera((.2 + .02 * f, -6, 2.6), (0, 0, .8), 46, 16 / 9); full = e.info().vramAllocated >> 20 if f == 1 else full if f else 0 # what a frame needs, without the denoiser
                    with Env(**({} if limit is None else dict(TAMBORA_VRAM_LIMIT_MB=full + limit))): out.append(s.render(w, h, seed=f * 7919, frameIndex=f, resetHistory=int(f == 0), **kw))
                return out
            for what, kw, n in (('a still, 16 samples', dict(tier=3, samples=16, denoiser=2), 3), ('light of several frames', dict(tier=1, samples=8, denoiser=8), 4), ('filter over time', dict(tier=1, samples=8, denoiser=12), 4)):
                s = still(e); a = film(s, [None] * n, **kw); e.notes(); b = film(s, [None] + [120] * (n - 2) + [None], **kw); said = e.notes(); d = [same(x, y) for x, y in zip(a, b)]
                g.check(f'{what}: 120 MB left in the middle of the film, the pictures are the same', all(m < .01 and k < 5e-4 for m, k in d) and not said, f'{[f"{m:.2g} {k:.2g}" for m, k in d]} {said}')
        g.run('short', short); g.check('no validation errors', e.info().validationErrors == 0, e.info().validationErrors)
    def missing(): # own process: the library is loaded once
        import subprocess
        code = "import sys; sys.path[:0] = [%r, %r]\nfrom test_denoise import *\nwith gpu_lock(), Engine() as e:\n s = still(e); a = s.render(160, 120, samples=4, denoiser=2); n = s.read(26, 160, 120); print('RESULT', bool((a == n).all()), a[..., :3].mean() > 0, e.notes())" % (str(ROOT / 'tests'), str(ROOT / 'tests/lib'))
        r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, env=os.environ | {'TAMBORA_OIDN': 'none'}, timeout=900); l = [x for x in r.stdout.splitlines() if x.startswith('RESULT')]; g.check('without the library: the noisy picture and a note', l and l[0].startswith('RESULT True True') and 'not denoised' in l[0], l or r.stderr[-300:])
        import subprocess as sp; need = sp.run(['readelf', '-d', str(ROOT / 'build/tambora.so')], capture_output=True, text=True).stdout; g.check('no link dependency on the denoiser', 'NEEDED' in need and 'OpenImage' not in need)
    g.run('missing', missing)
    return g.finish()
if __name__ == '__main__': sys.exit(not main())
