"""Gate 2: raster core. Sphere grid across roughness/metallic; furnace: no material returns more light than it receives."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from scenes import *
D = RESULTS / 'phase02'; W, H = 560, 400
def sphere_mask(w, h, r_frac): y, x = np.mgrid[0:h, 0:w]; return np.hypot(x + .5 - w / 2, y + .5 - h / 2) < r_frac * h
FURNACE = {'diffuse': dict(roughness=1, specular=0), 'diffuse rough (Oren-Nayar)': dict(roughness=1, specular=0, diffuse_roughness=1), 'dielectric r=0': dict(roughness=0), 'dielectric r=.3': dict(roughness=.3), 'dielectric r=1': dict(roughness=1), 'dielectric ior 2.5': dict(roughness=.4, ior=2.5), 'metal r=0': dict(metallic=1, roughness=0), 'metal r=.25': dict(metallic=1, roughness=.25), 'metal r=.6': dict(metallic=1, roughness=.6), 'metal r=1': dict(metallic=1, roughness=1), 'half metal': dict(metallic=.5, roughness=.4),
    'glass r=0': dict(transmission=1, roughness=0), 'glass r=.3': dict(transmission=1, roughness=.3), 'glass r=.8': dict(transmission=1, roughness=.8), 'coat': dict(coat=1, roughness=.6), 'coat on metal': dict(coat=1, metallic=1, roughness=.5, coat_roughness=.3), 'sheen': dict(sheen=1, roughness=.8), 'sheen smooth': dict(sheen=1, sheen_roughness=.15), 'all layers': dict(coat=.7, sheen=.6, metallic=.3, transmission=.4, roughness=.35, sss=.3), 'subsurface': dict(sss=1, roughness=.5)}
with gpu_lock():
    g = Gate(2, 14)
    def grid():
        with Engine() as e:
            s = Scene(e); m = s.mesh(*sphere(64)); s.add(s.mesh(*quad(30)), s.material(base=(.35, .35, .35), roughness=.7))
            for j in range(5):
                for i in range(7): s.add(m, s.material(base=(.85, .45, .2), metallic=j / 4, roughness=i / 6), T(i * 1.12 - 3.36, j * 1.12 - 2.24, .5, .5))
            s.world((.45, .55, .75), .6); s.light('rect', T(-5, -5, 7, rx=35, ry=-35), power=900, size=(2.5, 2.5)); s.light('point', T(5, -3, 4), color=(1, .75, .5), power=250, radius=.25); s.camera((0, -7.2, 8.2), (0, -.1, .35), 34, W / H); out = []
            for tier, n in ((0, 1), (0, 64), (3, 256)):
                
                with gpu_lock(exclusive=True): a = s.render(W, H, tier=tier, samples=n)
                out.append((f'tier {tier}, {n} frame(s), {s.t_render * 1e3:.0f} ms', a)); write_exr(OUT / f'gate02_grid_t{tier}_{n}.exr', a)
                g.check(f'grid tier {tier}/{n}: finite, nothing black', np.isfinite(a).all() and a[..., :3].max(-1).min() > .004, f'min {a[..., :3].max(-1).min():.4f} mean {a[..., :3].mean():.3f}')
            b = s.render(W, H, tier=0, samples=64); g.check('same seed, same image', np.array_equal(b, out[1][1]))
            a0, a3 = out[1][1], out[2][1]; r = a0[..., :3].mean() / a3[..., :3].mean(); g.check('tier 0 brightness within 20% of tier 3 (no bounce light in tier 0)', .8 < r < 1.05, f'ratio {r:.3f}')
            sheet(D / 'sphere_grid.png', out, 1, 'Gate 2: roughness 0..1 left to right, metallic 0..1 front to back. Tier 0 (raster) single frame and 64 frames, tier 3 reference.'); g.check('validation clean', e.info().validationErrors == 0)
    g.run('grid', grid)
    def furnace():
        with Engine() as e:
            rows = []; worst = {}
            for tier, n in ((0, 256), (3, 1024)):
                hi = (0, ''); lo = (9, ''); rim = ring_mean = (0, '') # around the silhouette: largest pixel, mean
                for name, kw in FURNACE.items():
                    s = Scene(e); s.add(s.mesh(*sphere(96)), s.material(base=(1, 1, 1), **({'sss_radius': (1, 1, 1)} | kw))); s.world((1, 1, 1), 1.); s.camera((0, -10, 0), (0, 0, 0), 14, 1.); a = s.render(96, 96, tier=tier, samples=n * 4 if name in ('glass r=.8', 'subsurface') and tier else n, maxBounces=62, diffuseBounces=62, glossyBounces=62, transmissionBounces=62, clampIndirect=0)
                    # 4x4 block means: sampling noise is not energy (glass r=.8 is the noisiest: its block maximum falls 1.016 -> 1.011 from 1024 to 4096 samples, mean 0.998; subsurface with the random walk likewise: 1.027 -> 1.011 -> 1.006 at 1024, 4096, 16384 samples, mean 1.0003)
                    c = a[16:80, 16:80, :3].mean(-1); mx = c.reshape(16, 4, 16, 4).mean((1, 3)).max(); mean = a[..., :3][sphere_mask(96, 96, .385)].mean(); hi = max(hi, (mx, name)); lo = min(lo, (mean, name)); ring = a[..., :3][sphere_mask(96, 96, .42) & ~sphere_mask(96, 96, .36)].mean(-1); rim = max(rim, (float(ring.max()), name)); ring_mean = max(ring_mean, (float(ring.mean()), name)); gm = ((a[..., :3] - .5) * 1.0).clip(0); rows.append((f't{tier} {name} {mean:.3f}/{mx:.3f}', gm))
                g.check(f'furnace tier {tier}: never brighter than the environment', hi[0] <= 1.015, f'max {hi[0]:.4f} ({hi[1]})'); g.check(f'furnace tier {tier}: white materials keep their energy', lo[0] >= .95, f'min mean {lo[0]:.4f} ({lo[1]})')
                # Light sequences in sample order once followed the pixel jitter, and the samples of an edge pixel that land on the object saw biased light directions: pixels up to 1.16.
                # Such a pixel still has only part of the samples, so its noise is larger (about 5 % at 256 samples): the mean of the ring finds an outline, the largest pixel a gross one.
                if tier == 0: g.check('furnace tier 0: no bright outline at the silhouette', ring_mean[0] <= 1.01 and rim[0] <= 1.1, f'ring mean {ring_mean[0]:.4f} ({ring_mean[1]}), largest pixel {rim[0]:.4f} ({rim[1]})')
            sheet(D / 'furnace.png', rows, 10, 'Furnace test: white materials in a white environment must vanish. Shown as (value - 0.5); labels: mean/max over the sphere.', cell=(150, 150)); g.check('validation clean (furnace)', e.info().validationErrors == 0)
    g.run('furnace', furnace)
    def alpha():
        with Engine() as e:
            s = Scene(e); q = s.mesh(*quad(5)); s.add(q, s.emission((0, 0, 1), 1.)); s.add(q, s.material(base=(0, 0, 0), specular=0, roughness=1, emission=(1, 0, 0), emission_strength=1., alpha=.25), T(0, 0, 1)); s.world((0, 0, 0), 0.); s.camera((0, 0, 8), (0, 0, 0), 20, 1., up=(0, 1, 0))
            for tier, n in ((0, 256), (3, 256)): a = s.render(48, 48, tier=tier, samples=n)[..., :3].mean((0, 1)); g.check(f'alpha 0.25 surface blends exactly, tier {tier}', np.allclose(a, (.25, 0, .75), atol=.012), np.round(a, 4))
    g.run('alpha', alpha)
    def units(): # analytic irradiance: white diffuse plane under each light type
        with Engine() as e:
            P = 100.; r = []
            for nm, kw, E in (('point', dict(M=T(0, 0, 4), power=P, radius=.05), P / (4 * math.pi * 16)), ('sun', dict(M=T(0, 0, 9), power=3., angle=.01), 3.), ('spot', dict(M=T(0, 0, 4), power=P, radius=.05, spot=(1., .1)), P / (4 * math.pi * 16)), ('area', dict(M=T(0, 0, 8), power=P, size=(.2, .2)), P / (math.pi * 64))):
                for tier, n in ((0, 64), (3, 256)):
                    s = Scene(e); s.add(s.mesh(*quad(20)), s.material(base=(1, 1, 1), specular=0, roughness=1)); s.world((0, 0, 0), 0.); s.light(nm if nm != 'area' else 'rect', **{'M': kw.pop('M') if False else kw['M']}, **{k: v for k, v in kw.items() if k != 'M'}); s.camera((0, -.01, 3), (0, 0, 0), 4, 1.); a = s.render(32, 32, tier=tier, samples=n, maxBounces=0 if tier == 3 else 4)[..., :3].mean(); r.append((nm, tier, a * math.pi / E))
            g.check('light units: plane radiance * pi / irradiance = 1', all(abs(x[2] - 1) < .04 for x in r), ' '.join(f'{n}/t{t}:{v:.3f}' for n, t, v in r))
    g.run('units', units)
    ok = g.finish()
sys.exit(0 if ok else 1)
