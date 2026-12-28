"""Tier 3 sampling: noise falls steadily with the frame count, samples can be grouped in any way, and adaptive sampling saves work without a visible shift or pattern."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from scenes import *
from PIL import ImageFont
FAST_NOISE = .04 # default of the add-on's budget_noise
OUTDIR = RESULTS / 'sampling'; CACHE = ROOT / '.cache/sampling'; N = [1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024]; W, H = 256, 192
def soft(e): # large lamp, diffuse: smooth integrands, where a good sequence gains most
    s = Scene(e); s.add(s.mesh(*quad(20)), s.material(base=(.6, .6, .6), roughness=1, specular=0)); s.add(s.mesh(*sphere(48)), s.material(base=(.8, .4, .2), roughness=.8), T(0, 0, .8, .8)); s.world((.3, .4, .6), .3); s.light('rect', T(-2, -2, 4, rx=20, ry=-25), power=300, size=(1.5, 1.5)); s.camera((0, -5, 2.5), (0, 0, .5), 42, W / H); return s
def mixed(e): # several lamps, gloss, glass, interreflection
    s = Scene(e); s.add(s.mesh(*quad(20)), s.material(base=(.5, .5, .5), roughness=.4)); b = s.mesh(*sphere(48)); s.add(s.mesh(*quad(4)), s.material(base=(.7, .2, .2), roughness=.9), T(0, 2, 2, rx=90))
    for i, m in enumerate((dict(metallic=1, roughness=.2), dict(transmission=1, roughness=.1), dict(roughness=.3, base=(.2, .6, .3)))): s.add(b, s.material(**m), T(1.5 * i - 1.5, 0, .7, .7))
    s.world((.3, .35, .5), .3)
    for i in range(6): s.light(('point', 'rect', 'spot')[i % 3], T(i * 1.4 - 3.5, -2 + i % 2, 3.2), power=70, radius=.15, size=(.4, .4), color=((1, .8, .6), (.6, .8, 1))[i % 2])
    s.camera((0, -6, 2.6), (0, 0, .6), 42, W / H); return s
SCENES = dict(soft=soft, mixed=mixed)
def block(a, k=4): h, w = a.shape[0] // k * k, a.shape[1] // k * k; return a[:h, :w].reshape(h // k, k, w // k, k, -1).mean((1, 3))
def rms(d): return float(np.sqrt((d ** 2).mean()))
def reference(e, name): # another seed: independent of every measured picture
    a = np.zeros((H, W, 3), np.float64)
    for k in range(8): a += SCENES[name](e).render(W, H, samples=4096, seed=1000 + k, clampIndirect=0.)[..., :3] / 8
    return a # never kept on disk: a picture of an older engine looks like noise that does not fall
def curves(e):
    out = {}
    for name in SCENES:
        ref = reference(e, name); r = dict(pixel=[], block=[])
        for n in N:
            p, b = [], []
            for seed in range(3): d = SCENES[name](e).render(W, H, samples=n, seed=seed, clampIndirect=0.)[..., :3] - ref; p.append(rms(d)); b.append(rms(block(d)))
            r['pixel'].append(float(np.mean(p))); r['block'].append(float(np.mean(b)))
        out[name] = r
    return out
def plot(path, now): # PNG, no plotting package here; twice the size, then reduced
    from itertools import product
    ink, soft_, grid, col = (25, 25, 25), (102, 102, 102), (228, 228, 228), (0x25, 0x7d, 0xe0); pw, ph, L, TOP = 620, 420, 110, 150; I = Image.new('RGB', (2 * (pw + L + 60), 2 * (ph + 110) + TOP), 'white'); d = ImageDraw.Draw(I); F = lambda s: ImageFont.load_default(s)
    d.text((40, 24), 'Tier 3 noise against samples per pixel', fill=ink, font=F(34)); x0 = 40
    d.text((x0, 84), 'blue: measured, mean of three seeds; grey, dashed: slope of random sampling (1/sqrt n)', fill=soft_, font=F(24))
    for (i, name), (j, kind) in product(enumerate(now), enumerate(('pixel', 'block'))):
        X, Y = L + j * (pw + L + 60), TOP + 50 + i * (ph + 110); v = now[name][kind]; lo, hi = math.floor(math.log10(min(v)) * 2) / 2, math.ceil(math.log10(max(v)) * 2) / 2
        px = lambda n: X + math.log2(n) / 10 * pw; py = lambda q: Y + (hi - math.log10(q)) / (hi - lo) * ph; d.text((X, Y - 40), f'{name}: RMS error ' + ('per pixel' if kind == 'pixel' else 'of 4 x 4 pixel means'), fill=ink, font=F(26))
        for t in (p * 10. ** q for q in range(-6, 3) for p in (1, 3)):
            if 10 ** lo <= t <= 10 ** hi: d.line((X, py(t), X + pw, py(t)), fill=grid, width=2); d.text((X - 12, py(t)), f'{t:g}', fill=soft_, font=F(20), anchor='rm')
        for n in N[::2]: d.text((px(n), Y + ph + 8), str(n), fill=soft_, font=F(20), anchor='ma')
        a = now[name][kind][0]; seg = [(px(2 ** t), py(a * 2 ** (-t / 2))) for t in np.arange(0, 10.01, .1)]
        for q in range(0, len(seg) - 1, 2):
            if seg[q + 1][1] < Y + ph: d.line((*seg[q], *seg[q + 1]), fill=(150, 150, 150), width=2)
        pts = [(px(n), py(q)) for n, q in zip(N, now[name][kind])]; d.line(pts, fill=col, width=4, joint='curve'); [d.ellipse((x - 7, y - 7, x + 7, y + 7), fill=col, outline='white', width=2) for x, y in pts]
    path.parent.mkdir(parents=True, exist_ok=True); I.resize((I.width // 2, I.height // 2), Image.LANCZOS).save(path)

def main():
    OUTDIR.mkdir(parents=True, exist_ok=True)
    g = Gate(94, 21); only = sys.argv[1:]
    with gpu_lock(), Engine() as e:
        def converge():
            c = curves(e); plot(OUTDIR / 'convergence.png', c)
            for name in SCENES:
                p = np.array(c[name]['pixel']); slope = np.polyfit(np.log2(N), np.log2(p), 1)[0]; g.check(f'{name}: noise falls at every doubling', (p[1:] < p[:-1] * .85).all() and slope < -.48, f'slope {slope:.3f}, ratios {np.round(p[1:] / p[:-1], 2).tolist()}')
        if not only or 'converge' in only: g.run('converge', converge)
        def batch(): # samples share a submission: the picture must not depend on how they are grouped. A new scene each time, so that stale constants would point at freed meshes
            a = mixed(e).render(W, H, samples=45); b = mixed(e).render(W, H, samples=45, step=1); g.check('samples in one go equal samples one by one', np.abs(a - b).max() < 1e-4 * b.max(), f'{np.abs(a - b).max():.2g}')
        if not only or 'batch' in only: g.run('batch', batch)
        def adaptive():
            n = 1024; items = [] # indirect light clamped as by default; limits at what is visible in a picture: 1 % in the mean, 2 % in the part that stopped early
            for name in SCENES:
                ref = np.mean([SCENES[name](e).render(W, H, samples=4096, seed=1000 + q, clampIndirect=10.)[..., :3] for q in range(2)], 0, np.float64); s = SCENES[name](e); a = s.render(W, H, samples=n, noiseThreshold=.03, clampIndirect=10.)[..., :3]; k = s.read(27, W, H)[..., 0]; m = float(k.mean()); t = s.timings()
                f = SCENES[name](e).render(W, H, samples=max(int(round(m)), 1), clampIndirect=10.)[..., :3]; full = SCENES[name](e).render(W, H, samples=n, clampIndirect=10.)[..., :3]; shift = [float(v.mean() / ref.mean() - 1) for v in (a, full)]
                # error on the scale that the threshold is stated in (Cycles): |d| / sqrt(I) below 1, / I above
                q = lambda v: np.abs(v - ref).sum(-1) / np.where(ref.sum(-1) < 1, np.sqrt(ref.sum(-1)), ref.sum(-1)); items += [(f'{name}: adaptive, {m:.0f} samples on average', a), (f'{name}: {m:.0f} samples everywhere', f), ('samples per pixel / 1024', np.repeat(k[..., None] / n, 3, -1) ** 2.2)]
                g.check(f'{name}: adaptive saves samples and meets the threshold', k.min() >= 16 and m < .95 * n and np.percentile(q(a), 95) < .12, f'{k.min():.0f}..{k.max():.0f}, mean {m:.0f}; 95 % of the pixels below {np.percentile(q(a), 95):.4f}, worst tenth of a percent: adaptive {np.percentile(q(a), 99.9):.3f}, the same work spread evenly {np.percentile(q(f), 99.9):.3f}')
                # stopping at a lucky moment darkens fireflies: the mean over converged pixels must stay
                g.check(f'{name}: no brightness shift', abs(shift[0]) < .01, f'adaptive {shift[0] * 100:+.3f} %, all {n} samples {shift[1] * 100:+.3f} %')
                dark = [float(v[k < n].mean() / ref[k < n].mean() - 1) for v in (a, full)]; g.check(f'{name}: no shift in the pixels that stopped early', abs(dark[0] - dark[1]) < .02, f'{dark[0] * 100:+.3f} %, {dark[1] * 100:+.3f} %')
                # no blocks or lines in the sample map or the error: neighbours must not be tied together along a grid
                err = (a - ref).mean(-1); c = lambda v, p: float((v[:, p:] * v[:, :-p]).mean() / (v ** 2).mean()); g.check(f'{name}: errors of neighbours are unrelated', max(abs(c(err, p)) for p in (1, 2, 4, 8)) < .12, [round(c(err, p), 3) for p in (1, 2, 4, 8)])
                # the stop for pictures that get denoised (the add-on's fast budget, an option): the noise that is left after averaging over like neighbours. A fraction of the samples, and the denoised picture is as close to the reference
                s2 = SCENES[name](e); d = s2.render(W, H, samples=n, noiseThreshold=FAST_NOISE, noiseAfterDenoising=1, minSamples=16, denoiser=2, clampIndirect=10.)[..., :3]; k2 = s2.read(27, W, H)[..., 0]; spp = e.info().samplesPerPixel; items += [(f'{name}: stopped for the denoiser, {k2.mean():.0f} samples on average, denoised', d), ('the same before denoising', s2.read(26, W, H)[..., :3]), ('samples per pixel / 256', np.repeat(k2[..., None] / 256, 3, -1) ** 2.2)]
                g.check(f'{name}: judged after denoising, a fraction of the samples and a clean picture', k2.min() >= 16 and k2.mean() < .5 * m and abs(spp - k2.mean()) < .01 * k2.mean() and np.percentile(q(d), 95) < .12 and abs(d.mean() / ref.mean() - 1) < .01, f'{k2.min():.0f}..{k2.max():.0f}, mean {k2.mean():.1f} against {m:.0f} (tbInfo says {spp:.1f}); 95 % of the pixels below {np.percentile(q(d), 95):.4f}, brightness {(d.mean() / ref.mean() - 1) * 100:+.3f} %')
            sheet(OUTDIR / 'adaptive.png', items, 3, cell=(512, 384))
            s = SCENES['soft'](e); s.render(W, H, samples=256, noiseThreshold=.5, minSamples=100, clampIndirect=0.); k = s.read(27, W, H)[..., 0]; g.check('minimum samples are respected, then rendering stops', k.min() >= 100 and s.samples < 256, f'{k.min():.0f}, rendered {s.samples}')
            p = dict(dd=9, di=10, dc=11, gd=12, gi=13, gc=14, td=15, ti=16, tc=17, vd=18, vi=19, em=20, env=21); s = mixed(e); s.render(W, H, samples=256, noiseThreshold=.1, passMask=sum(1 << x for x in range(27))); r = {x: s.read(v, W, H)[..., :3].astype(np.float64) for x, v in p.items()}
            t = (r['dd'] + r['di']) * r['dc'] + (r['gd'] + r['gi']) * r['gc'] + (r['td'] + r['ti']) * r['tc'] + r['vd'] + r['vi'] + r['em'] + r['env']; n_ = s.read(26, W, H)[..., :3]; g.check('light passes still add up', np.abs(t - n_).max() < 1e-3 * n_.max(), f'{np.abs(t - n_).max() / n_.max():.2g}')
            z = s.read(1, W, H, 1); s.render(W, H, samples=64, passMask=sum(1 << x for x in range(27))); g.check('data passes are not changed by stopped pixels', np.allclose(z, s.read(1, W, H, 1), rtol=1e-4), '')
        if not only or 'adaptive' in only: g.run('adaptive', adaptive)
        def judged(): # Quality and Speed from 64 samples on: the denoiser is asked where the picture is finished (Renderer::judge)
            for name in SCENES:
                ref = reference(e, name)
                for tier in (1, 2):
                    kw = dict(tier=tier, samples=128, denoiser=2, clampIndirect=0.); full = SCENES[name](e).render(W, H, **kw)[..., :3]; s = SCENES[name](e); a = s.render(W, H, noiseThreshold=.84 / 255, noiseAfterDenoising=3, **kw)[..., :3]; spp = e.info().samplesPerPixel
                    v = lambda x: (np.clip(x, 0, None) / (1 + np.clip(x, 0, None))) ** (1 / 2.2) * 255; err = [rms(v(x) - v(ref)) for x in (a, full)]
                    g.check(f'{name}, tier {tier}: judged by the denoiser, fewer samples and the same picture', 32 <= spp < 120 and err[0] < err[1] + .25 and abs(a.mean() / full.mean() - 1) < .005, f'{spp:.0f} of 128 samples; error on the screen {err[0]:.2f} of 255, all samples {err[1]:.2f}; mean {(a.mean() / full.mean() - 1) * 100:+.2f} %')
            for rule, less in ((3, False), (2, True)): # below 64 samples: animations take all of them, single pictures use the estimate
                s = soft(e); s.render(W, H, tier=2, samples=48, denoiser=2, noiseThreshold=.84 / 255, noiseAfterDenoising=rule); spp = e.info().samplesPerPixel; g.check(f'48 samples, rule {rule}: ' + ('the estimate stops pixels' if less else 'every pixel takes all'), spp < 47.9 if less else abs(spp - 48) < .01, f'{spp:.1f}')
        if not only or 'judged' in only: g.run('judged', judged)
        def spread(): # stills without a denoiser: the noise of 128 samples per pixel with fewer, more of them where the noise is (Renderer::spread)
            v = lambda x: (np.clip(x, 0, None) / (1 + np.clip(x, 0, None))) ** (1 / 2.2) * 255; used = 0
            for name in SCENES:
                for tier in (1, 2):
                    kw = dict(tier=tier, denoiser=0, clampIndirect=0.); plain = [SCENES[name](e).render(W, H, samples=128, seed=i, **kw)[..., :3].copy() for i in (1, 2)]; got = []; spp = []
                    for i in (1, 2): got.append(SCENES[name](e).render(W, H, samples=256, minSamples=128, noiseThreshold=1., noiseAfterDenoising=4, seed=i, **kw)[..., :3].copy()); spp.append(e.info().samplesPerPixel)
                    a, b = rms(v(got[0]) - v(got[1])), rms(v(plain[0]) - v(plain[1])); same = max(spp) == min(spp) == 128; used += not same; bias = np.mean(got) / np.mean(plain) - 1
                    g.check(f'{name}, tier {tier}: the same noise, not more samples, as bright', max(spp) <= 128 and (same or max(spp) < 120) and .85 < a / b < 1.06 and abs(bias) < .005, f'{spp[0]:.1f} and {spp[1]:.1f} of 128 samples; noise {a:.2f} of 255, evenly spread {b:.2f}; mean {bias * 100:+.2f} %')
            g.check('the rule is used in at least one of the scenes', used > 0, used)
        if not only or 'spread' in only: g.run('spread', spread)
        g.check('no validation errors', e.info().validationErrors == 0, e.info().validationErrors)
    return g.finish()
if __name__ == '__main__': sys.exit(not main())
