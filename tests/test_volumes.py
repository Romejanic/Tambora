"""Participating media (gate 8). Usage: test_volumes.py [part ...]; every part takes the GPU lock on its own.
Analytic references: Beer-Lambert, numeric integrals of single scattering, white furnace. Pictures go to tests/results/volumes/."""
import sys, os, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from scenes import *
D = RESULTS / 'volumes'; PARTS = {}
def part(f): PARTS[f.__name__] = f; return f
NOCLAMP = dict(clampIndirect=0., clampDirect=0.)

def rays(eye, target, fov, w, h, pts): # pixel positions (x right, y down) -> directions, same camera as Scene.camera
    eye, target = np.asarray(eye, float), np.asarray(target, float); z = eye - target; z /= np.linalg.norm(z); x = np.cross((0, 0, 1), z); x /= np.linalg.norm(x); y = np.cross(z, x); k = math.tan(math.radians(fov) / 2)
    p = np.asarray(pts, float); d = x * ((p[:, :1] / w * 2 - 1) * k) + y * ((1 - p[:, 1:] / h * 2) * k * h / w) - z; return d / np.linalg.norm(d, axis=1, keepdims=True)
def slab(o, d, lo=-1., hi=1.): # ray against a box: entry and exit distance
    with np.errstate(divide='ignore', invalid='ignore'): a, b = (lo - o) / d, (hi - o) / d
    return np.nanmax(np.minimum(a, b), -1), np.nanmin(np.maximum(a, b), -1)
def hg(c, g): return (1 - g * g) / (4 * math.pi * (1 + g * g - 2 * g * c) ** 1.5)
def single(o, d, sa, ss, g, lamp, power, phase=None, n=40000): # light of a small lamp scattered once inside the box [-1, 1]^3 towards -d
    o, lamp, sa, ss = (np.asarray(v, float) for v in (o, lamp, sa, ss)); st = sa + ss; t0, t1 = slab(o, d); t0 = max(t0, 0)
    if t1 <= t0: return np.zeros(3)
    t = t0 + (np.arange(n) + .5) * (t1 - t0) / n; p = o + t[:, None] * d; v = lamp - p; r = np.linalg.norm(v, axis=1); v /= r[:, None]; inside = np.minimum(slab(p, v)[1], r); ph = (phase or (lambda c: hg(c, g)))(v @ d)
    return (np.exp(-st * ((t - t0) + inside)[:, None]) * (ph * power / (4 * math.pi * r * r))[:, None]).sum(0) * (t1 - t0) / n * ss
def shot(s, w, h, samples, **kw): # every sample is one submission in a queue shared with other processes: 4 x 4 finer pixels instead of 16 times the samples
    k = 4 if samples >= 16 else 1; a = s.render(w * k, h * k, samples=max(samples // (k * k), 1), **kw); return a.reshape(h, k, w, k, -1).mean((1, 3))
def block(a, x, y, r=1): return a[y - r:y + r + 1, x - r:x + r + 1, :3].mean((0, 1))
def blockref(f, x, y, r=1, n=4): # mean of f over the same pixels
    q = np.array([(x - r + (i + .5) / n, y - r + (j + .5) / n) for i in range((2 * r + 1) * n) for j in range((2 * r + 1) * n)]); return np.mean([f(p) for p in q], 0)

@part
def absorption(g): # gate 8: fog darkens exponentially with depth
    with Engine() as e:
        for tier, tol, n in ((3, .01, 64), (2, .01, 64), (0, .02, 64)):
            worst = 0; ab = (.3, .6, 1.2)
            for k, (sx, what) in enumerate(((.1, 'thin box'), (1., 'box'), (2.5, 'thick box'))):
                s = Scene(e); s.world((1, 1, 1), 1.); s.add(s.mesh(*box(1.)), s.volume(absorb=ab), T(s=(1, sx, 1))); s.camera((0, -8, 0), (0, 0, 0), 4, 1.); a = shot(s, 32, 32, tier=tier, samples=n); worst = max(worst, np.abs(a[12:20, 12:20, :3].mean((0, 1)) / np.exp(-np.array(ab) * 2 * sx) - 1).max())
            g.check(f'tier {tier}: homogeneous absorption = exp(-sigma d)', worst < tol, f'largest relative error {worst:.5f}')
            s = Scene(e); s.world((0, 0, 0), 0., s.volume(absorb=ab)); m = s.mesh(*quad(1.)); R = []
            for k, y in enumerate((2., 5., 9.)): s.add(m, s.emission((1, 1, 1), 1.), T((k - 1) * y * .12, y, 0, y * .05, rx=90))
            s.camera((0, 0, 0), (0, 5, 0), 24, 2., near=1e-3); a = shot(s, 96, 48, tier=tier, samples=n); err = max(np.abs(block(a, int(48 + (k - 1) * 96 * .12 / (2 * math.tan(math.radians(12))) * 1), 24) / np.exp(-np.array(ab) * y * math.hypot(1, (k - 1) * .12)) - 1).max() for k, y in enumerate((2., 5., 9.)))
            g.check(f'tier {tier}: world volume darkens surfaces at 2, 5, 9 m by exp(-sigma d)', err < tol, f'largest relative error {err:.5f}')
        g.check('validation clean', e.info().validationErrors == 0)

@part
def scattering(g): # single scattering of a small lamp against a numeric integral
    with Engine() as e:
        W, eye, fov = 33, (0, -6, 0), 24; sa, ss = (.1, .2, .3), (.4, .8, 1.2)
        for tier, tol, n in ((3, .02, 1024), (2, .02, 1024), (0, .02, 256)):
            for name, lamp, gg in (('lamp inside, g 0', (.35, .2, .4), 0.), ('lamp inside, g 0.7', (.35, .2, .4), .7), ('lamp outside, g -0.4', (2.2, -.5, 1.4), -.4)):
                s = Scene(e); s.world((0, 0, 0), 0.); s.add(s.mesh(*box(1.)), s.volume(absorb=sa, scatter=ss, p0=gg)); s.light('point', T(*lamp), power=100., radius=.01); s.camera(eye, (0, 0, 0), fov, 1.); a = shot(s, W, W, tier=tier, samples=n, volumeBounces=0, filterType=0, **NOCLAMP); r = []
                for x, y in ((16, 16), (10, 12), (22, 20), (8, 24)):
                    ref = blockref(lambda p: single(eye, rays(eye, (0, 0, 0), fov, W, W, [p])[0], sa, ss, gg, lamp, 100.), x, y, 1, 2); r.append(np.abs(block(a, x, y) / ref - 1).max())
                g.check(f'tier {tier}: single scattering = numeric integral, {name}', max(r) < tol, 'relative errors ' + ' '.join(f'{v:.4f}' for v in r))
        v = [] # fog light and surface light of one pixel arrive in the same pass: none may get lost (large image: many requests in flight)
        for tier in (3, 0): s = Scene(e); s.world((0, 0, 0), 0., s.volume(scatter=(.08,) * 3)); s.add(s.mesh(*quad(12)), s.material(base=(.5,) * 3, specular=0, roughness=1)); s.light('spot', T(0, 0, 4.5), power=900, radius=.03, spot=(.6, .15)); s.camera((0, -8.5, 2), (0, 0, 0), 10, 1.); v.append(s.render(512, 512, tier=tier, samples=16, maxBounces=0, volumeBounces=0, **NOCLAMP)[192:320, 192:320, :3].mean())
        g.check('lit floor behind lit fog: tier 3 = tier 0', abs(v[0] / v[1] - 1) < .01, f'{v[0]:.4f} {v[1]:.4f}')
        # light sampling and phase function sampling are two estimates of one integral: with a wide lamp both must agree for every phase function
        for nm, ph, p0, p1 in (('Henyey-Greenstein', 0, .8, 0), ('Fournier-Forand', 1, 1.33, .1), ('Draine', 2, .6, 5.), ('Draine g 0', 2, 0., 2.), ('Rayleigh', 3, 0, 0), ('Mie 2 um', 4, 2., 0), ('Mie 20 um', 4, 20., 0), ('Mie 0.05 um', 4, .05, 0), ('Mie 0.8 um', 4, .8, 0)):
            v = []
            for fl in (5, 1): # with and without multiple importance sampling
                s = Scene(e); s.world((0, 0, 0), 0.); s.add(s.mesh(*box(1.)), s.volume(absorb=sa, scatter=ss, phase=ph, p0=p0, p1=p1)); s.light('rect', T(0, 3, .5, rx=-90), power=100., size=(5, 5), flags=fl); s.camera(eye, (0, 0, 0), fov, 1., far=8.); a = shot(s, W, W, tier=3, samples=1024, volumeBounces=0, **NOCLAMP); v.append(a[10:23, 10:23, :3].mean((0, 1)))
            fs = Scene(e); fs.world((.5, .5, .5), 1.); fs.add(fs.mesh(*box(1.)), fs.volume(scatter=(2, 2, 2), phase=ph, p0=p0, p1=p1)); fs.camera(eye, (0, 0, 0), 20, 1.); f = shot(fs, W, W, tier=3, samples=512, maxBounces=62, volumeBounces=62, **NOCLAMP)[10:23, 10:23, :3].mean()
            g.check(f'{nm}: light and phase sampling agree, furnace', np.abs(v[0] / v[1] - 1).max() < .02 and abs(f / .5 - 1) < .02, f'ratio {np.round(v[0] / v[1], 4)} furnace {f / .5:.4f}')
        g.check('validation clean', e.info().validationErrors == 0)

def walk(sigma, g, limit, radius, n=200000): # share of random walks that leave the unit sphere after at most `limit` scatterings: what a bounce limit costs
    r = np.random.default_rng(5); a = np.sqrt(r.random(n)) * radius; f = r.random(n) * 2 * np.pi; p = np.stack([a * np.cos(f), -np.sqrt(1 - a * a), a * np.sin(f)], 1); d = np.tile([0., 1, 0], (n, 1)); out = 0
    for k in range(limit + 1):
        b = (p * d).sum(1); t = -b + np.sqrt(np.maximum(b * b - (p * p).sum(1) + 1, 0)); l = -np.log(1 - r.random(len(p))) / sigma; e = l >= t; out += e.sum(); p = (p + d * l[:, None])[~e]; d = d[~e]; m = len(p); u = r.random(m)
        c = 1 - 2 * u if abs(g) < 1e-3 else (1 + g * g - ((1 - g * g) / (1 - g + 2 * g * u)) ** 2) / (2 * g); q = r.random(m) * 2 * np.pi; x = np.cross(np.where(np.abs(d[:, :1]) > .9, [[0, 1., 0]], [[1., 0, 0]]), d); x /= np.linalg.norm(x, axis=1, keepdims=True); y = np.cross(d, x); z = np.sqrt(np.maximum(1 - c * c, 0)); d = x * (z * np.cos(q))[:, None] + y * (z * np.sin(q))[:, None] + d * c[:, None]
    return out / n
@part
def furnace(g): # albedo 1 in a white room stays white
    with Engine() as e:
        for nm, sc, gg, het in (('thin', (.2, .5, 1.), 0., 0), ('dense', (2., 4., 8.), 0., 0), ('dense, g 0.8', (2., 4., 8.), .8, 0), ('grid', None, 0., 1)):
            s = Scene(e); s.world((1, 1, 1), 1.)
            if het: z, y, x = np.mgrid[0:24, 0:24, 0:24] / 11.5 - 1; d = np.clip(1 - np.sqrt(x * x + y * y + z * z), 0, 1) * 12; s.add(s.mesh(*box(1.), grids=[('density', s.grid(d), 1, [.5, 0, 0, .5, 0, .5, 0, .5, 0, 0, .5, .5])]), s.smoke(1., (1, 1, 1)))
            else: s.add(s.mesh(*sphere(48)), s.volume(scatter=sc, p0=gg))
            s.camera((0, -10, 0), (0, 0, 0), 14, 1.); a = shot(s, 96, 96, tier=3, samples=512, maxBounces=62, volumeBounces=62, **NOCLAMP); m = a[16:80, 16:80, :3].reshape(16, 4, 16, 4, 3).mean((1, 3)); mean = a[sphere_mask(96, .38)][:, :3].mean(0)
            want = np.array([1.] * 3 if het else [walk(v, gg, 62, 10 * math.tan(math.radians(7)) * .76) for v in sc]) # the engine stops at 62 bounces: only the densest channel (16 mean free paths across) loses light to that
            g.check(f'white furnace, {nm}: 1 within 2 %, or what 62 bounces leave of it', np.abs(mean / want - 1).max() < .01 and np.abs(m - 1)[..., want > .99].max() < .05, f'mean {np.round(mean, 4)} expected {np.round(want, 4)} blocks {m.min():.3f}..{m.max():.3f}')
        s = Scene(e); s.world((.5, .5, .5), 1.); s.add(s.mesh(*sphere(48)), s.glass_volume(scatter=(1, 2, 4), base=(1, 1, 1), transmission=1., roughness=0., ior=1.)); s.camera((0, -10, 0), (0, 0, 0), 14, 1.); a = shot(s, 96, 96, tier=3, samples=512, maxBounces=62, volumeBounces=62, transmissionBounces=62, **NOCLAMP); m = a[sphere_mask(96, .38)][:, :3].mean(0) / .5
        g.check('white furnace inside a clear shell with index 1', np.abs(m - 1).max() < .02, np.round(m, 4)); g.check('validation clean', e.info().validationErrors == 0)
def sphere_mask(n, r): y, x = np.mgrid[0:n, 0:n]; return np.hypot(x + .5 - n / 2, y + .5 - n / 2) < r * n

GM = [.25, 0, 0, .5, 0, .25, 0, .5, 0, 0, .25, .5] # the grid spans [-2, 2]: its faded border stays outside the box [-1, 1]
@part
def grids(g): # heterogeneous media
    with Engine() as e:
        def look(mat, res=None, scale=None, grid=True, lamp=True, n=512, **kw):
            for k, v in (('TAMBORA_VOL_RES', res), ('TAMBORA_VOL_SCALE', scale)): os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, str(v))
            s = Scene(e); s.world((.2, .3, .4), 1.); s.add(s.mesh(*box(1.), grids=[('density', s.grid(const), 1, GM)] if grid else ()), mat(s)); s.light('point', T(2, -1, 2), power=300, radius=.2)
            s.camera((0, -6, 1), (0, 0, 0), 24, 1.); return shot(s, 64, 64, samples=n, tier=3, volumeBounces=4, **NOCLAMP, **kw)
        const = np.full((16, 16, 16), .8, np.float32); col = (.9, .6, .3); blocks = lambda a: a[:, :, :3].reshape(8, 8, 8, 8, 3).mean((1, 3))
        hom = blocks(look(lambda s: s.smoke(1.5 * .8, col, g=.3, attr='x'), grid=False)); het = blocks(look(lambda s: s.smoke(1.5, col, g=.3)))
        g.check('constant density grid = homogeneous medium', np.abs(het - hom).max() / hom.mean() < .03 and abs(het.mean() / hom.mean() - 1) < .005, f'mean ratio {het.mean() / hom.mean():.4f} worst block {np.abs(het - hom).max() / hom.mean():.4f}')
        rng = np.random.default_rng(1); z, y, x = np.mgrid[0:32, 0:32, 0:32] / 15.5 - 1; const = (np.clip(1.2 - 1.4 * np.sqrt(x * x + y * y + z * z), 0, 1) * rng.random((32, 32, 32)) * 6).astype(np.float32); base = None; r = []
        for res, scale in ((None, None), (1, None), (5, None), (64, None), (None, 4), (None, .8)):
            b = blocks(look(lambda s: s.smoke(1., col, g=.3, absorption=(.1, .1, .1)), res, scale, n=1024)); base = b if base is None else base; r.append((res, scale, b.mean() / base.mean(), np.abs(b - base).max() / base.mean()))
        g.check('result does not depend on the bounds grid', all(abs(q[2] - 1) < .005 and q[3] < .03 for q in r[:-1]), ' '.join(f'res {a} scale {b}: {c:.4f}/{d:.4f}' for a, b, c, d in r[:-1]))
        g.check('bounds a fifth too low (cannot happen with grids, could with steep procedural media) cost under 1 %', abs(r[-1][2] - 1) < .01, f'{r[-1][2]:.4f}')
        os.environ.pop('TAMBORA_VOL_RES', None); os.environ.pop('TAMBORA_VOL_SCALE', None)
        # ratio tracking against the exact line integral of a linear density ramp
        ramp = np.broadcast_to((np.arange(64, dtype=np.float32) / 63)[None, :, None], (64, 64, 64)).copy(); s = Scene(e); s.world((1, 1, 1), 1.); s.add(s.mesh(*box(1.), grids=[('density', s.grid(ramp), 1, GM)]), s.smoke(2., (0, 0, 0))); s.camera((0, -8, 0), (0, 0, 0), 4, 1.); a = shot(s, 32, 32, tier=3, samples=512)[12:20, 12:20, :3].mean(); g.check('linear density ramp: exp(-integral)', abs(a / math.exp(-2.) - 1) < .02, f'{a:.5f} expected {math.exp(-2.):.5f}')
        # emission without absorption, and fire that absorbs: int e exp(-sigma t) dt
        s = Scene(e); s.world((0, 0, 0), 0.); s.add(s.mesh(*box(1.)), s.volume(emission=(1., .5, .2))); s.camera((0, -8, 0), (0, 0, 0), 4, 1.); a = shot(s, 32, 32, tier=3, samples=16)[16, 16, :3]; s = Scene(e); s.world((0, 0, 0), 0.); s.add(s.mesh(*box(1.)), s.volume(absorb=(1., 2., 0), emission=(1., .5, .2))); s.camera((0, -8, 0), (0, 0, 0), 4, 1.); b = shot(s, 32, 32, tier=3, samples=16)[16, 16, :3]
        g.check('emission with and without absorption', np.allclose(a, (2, 1, .4), rtol=.01) and np.allclose(b, (1 - math.exp(-2), .25 * (1 - math.exp(-4)), .4), rtol=.01), f'{np.round(a, 4)} {np.round(b, 4)}')
        one = np.ones((8, 8, 8), np.float32); s = Scene(e); s.world((0, 0, 0), 0.); s.add(s.mesh(*box(1.), grids=[('density', s.grid(one * 0), 1, GM)]), s.smoke(1., emission=.7, emission_color=(1, .5, .2))); s.camera((0, -8, 0), (0, 0, 0), 4, 1.); a = shot(s, 32, 32, tier=3, samples=512)[12:20, 12:20, :3].mean((0, 1)); g.check('emission in an empty grid', np.allclose(a, np.array((1, .5, .2)) * 1.4, rtol=.02), np.round(a, 4))
        g.check('validation clean', e.info().validationErrors == 0)

@part
def stack(g): # overlap, camera inside, mirrored and moving objects
    with Engine() as e:
        A, B_ = np.array((.3, .1, .5)), np.array((.2, .7, .1)); far = dict(tier=3, samples=64)
        def one(objs, eye, want, name, world=None, tol=.01):
            s = Scene(e); s.world((1, 1, 1), 1., NONE if world is None else s.volume(absorb=world))
            for ab, M in objs: s.add(s.mesh(*box(1.)), s.volume(absorb=ab), M)
            s.camera(eye, (eye[0], 99, eye[2]), 4, 1., near=1e-3); a = shot(s, 32, 32, **far)[12:20, 12:20, :3].mean((0, 1)); g.check(name, np.allclose(a, np.exp(-np.asarray(want)), atol=tol), f'{np.round(a, 4)} expected {np.round(np.exp(-np.asarray(want)), 4)}')
        one([(A, T()), (B_, T(0, 1, 0))], (0, -5, 0), 2 * A + 2 * B_, 'two overlapping volumes'); one([(A, T()), (B_, T(s=.5))], (0, -5, 0), 2 * A + B_, 'nested volumes'); one([(A, T()), (A, T(0, 2, 0))], (0, -5, 0), 4 * A, 'two volumes that share a face')
        one([(A, T())], (0, -.5, 0), 1.5 * A, 'camera inside a volume'); one([(A, T()), (B_, T(0, .25, 0))], (0, 0, 0), A + 1.25 * B_, 'camera inside two volumes'); one([(A, T(s=(-1, 1, 1)))], (0, -5, 0), 2 * A, 'mirrored volume'); one([(A, T(s=(-1, 1, 1)))], (0, -.5, 0), 1.5 * A, 'camera inside a mirrored volume'); one([(A, T(s=(1, 1, 1), rz=30))], (0, -5, 0), 2 / math.cos(math.radians(30)) * A, 'rotated volume', tol=.02)
        one([(A * .1, T(0, 3 * k, 0)) for k in range(24)], (0, -5, 0), 4.8 * A, '24 volumes in a row'); one([(A * .1, T(s=1 + .1 * k)) for k in range(12)], (0, -5, 0), .1 * A * sum(2 + .2 * k for k in range(12)), '12 nested volumes')
        # a floor that coincides with the bottom of the fog must not leave speckles
        s = Scene(e); s.world((.5, .5, .5), 1.); s.add(s.mesh(*quad(30)), s.material(base=(.5, .5, .5), specular=0, roughness=1)); s.add(s.mesh(*box(1.)), s.volume(absorb=(.5, .5, .5)), T(0, 0, 1)); s.camera((0, 0, 6), (0, .001, 0), 12, 1.); a = shot(s, 64, 64, tier=3, samples=256, **NOCLAMP)[8:56, 8:56, :3].mean(-1); g.check('fog on a coplanar floor: even, no speckles', a.std() / a.mean() < .04, f'deviation {a.std() / a.mean():.4f}')
        # (shutter time is drawn once per sample: many samples, not many pixels) moving volume: a box that crosses the line of sight for half of the shutter time
        s = Scene(e); s.world((1, 1, 1), 1.); s.add(s.mesh(*box(1.)), s.volume(absorb=(1, 1, 1)), T(0, 0, 0), T(2, 0, 0)); s.camera((0, -8, 0), (0, 0, 0), 2, 1.); a = s.render(32, 32, tier=3, samples=512)[12:20, 12:20, :3].mean(); g.check('moving volume', abs(a - (.5 + .5 * math.exp(-2))) < .02, f'{a:.4f} expected {.5 + .5 * math.exp(-2):.4f}')
        g.check('validation clean', e.info().validationErrors == 0)

def fog_room(s, dens=.12): # the scene of the frame times: floor, spheres, spot and area light, world fog
    fl = s.material(base=(.5, .5, .5), specular=0, roughness=1); s.add(s.mesh(*quad(20)), fl); m = s.mesh(*sphere(48))
    for k in range(5): s.add(m, s.material(base=((.8, .2, .1), (.2, .6, .3), (.2, .3, .8), (.8, .7, .2), (.6, .6, .6))[k], roughness=.4), T(1.5 * k - 3, .6 * (k % 2), .6, .6))
    s.light('spot', T(-1.5, 0, 5), power=1500, radius=.05, spot=(.8, .2)); s.light('rect', T(3, -3, 4, rx=35, ry=25), power=150, size=(1, 1)); s.camera((0, -9, 2.2), (0, 0, 1.4), 40, 16 / 9)
    s.world((.03, .04, .06), 1., s.volume(absorb=(.01,) * 3, scatter=(dens,) * 3, p0=.3) if dens else NONE)
def puff(n=48):
    z, y, x = np.mgrid[0:n, 0:n, 0:n] / ((n - 1) / 2) - 1; r = np.random.default_rng(3); d = np.zeros((n, n, n))
    for k in (4, 8, 16): # value noise
        c = r.random((k + 1,) * 3); q = np.linspace(0, k - 1e-6, n); i = q.astype(int); f = q - i; f = f * f * (3 - 2 * f)
        for ax in range(3): c = np.take(c, i, ax) * (1 - f).reshape([-1 if a == ax else 1 for a in range(3)]) + np.take(c, i + 1, ax) * f.reshape([-1 if a == ax else 1 for a in range(3)])
        d += (c - .5) * 4 / k
    return np.clip(1.1 - 1.5 * np.sqrt(x * x + y * y + z * z) + 1.6 * d, 0, 1).astype(np.float32)
UNIT = [.5, 0, 0, .5, 0, .5, 0, .5, 0, 0, .5, .5]

@part
def pictures(g): # criterion 4: looked at by a person; here only the numbers that can be checked
    P = OUT / 'volumes'; P.mkdir(parents=True, exist_ok=True)
    def base(s, w=(.1, .12, .16)): s.world(w, 1.); s.add(s.mesh(*quad(20)), s.material(base=(.5, .5, .5), specular=0, roughness=1))
    def inside(s): base(s); s.add(s.mesh(*box(1.), grids=[('density', s.grid(puff()), 1, UNIT)]), s.smoke(2.5, (.9, .9, .9)), T(0, 0, 1.2, (2.5, 2.5, 1.19))); s.add(s.mesh(*sphere()), s.material(base=(.8, .2, .1)), T(0, 1.2, .6, .6)); s.light('point', T(1, .2, 2), power=200, radius=.1); s.camera((0, -1.6, 1.), (0, 1, .9), 60)
    def overlap(s): base(s); m = s.mesh(*sphere(64)); s.add(m, s.volume(absorb=(.1, 1.4, 1.4), scatter=(1., .2, .2)), T(-.5, 0, 1.2)); s.add(m, s.volume(absorb=(1.4, 1.4, .1), scatter=(.2, .2, 1.)), T(.5, 0, 1.2)); s.add(s.mesh(*box(1.), grids=[('density', s.grid(puff()), 1, UNIT)]), s.smoke(4., (.9, .9, .9)), T(0, -.2, 1.1, 1.)); s.light('rect', T(-2, -2, 4, rx=35, ry=-25), power=250, size=(1, 1)); s.camera((0, -6, 2), (0, 0, 1.), 34)
    def glass(s): base(s, (.2, .22, .26)); s.add(s.mesh(*box(1.)), s.volume(scatter=(.5, .5, .5), absorb=(.05, .05, .05)), T(0, 0, 1.01, (3, 3, 1.))); s.add(s.mesh(*sphere(64)), s.material(base=(1, 1, 1), transmission=1., roughness=0., ior=1.5), T(-.6, -.5, .7, .6)); s.add(s.mesh(*sphere(64)), s.glass_volume(absorb=(.2, 1.5, 2.5), transmission=1., roughness=0., ior=1.5, base=(1, 1, 1)), T(.8, -.2, .7, .6)); s.light('rect', T(1, -1, 4, rx=10, ry=12), power=350, size=(1.5, 1.5)); s.camera((0, -6, 2), (0, 0, .8), 34)
    def shadow(s): base(s, (.01, .012, .016)); s.add(s.mesh(*box(1.)), s.volume(scatter=(.35, .35, .35)), T(0, 0, 1.51, (3, 2, 1.5))); m = s.material(base=(.2, .3, .8)); s.add(s.mesh(*box(.45)), m, T(0, 0, 1.3, rz=30)); s.light('point', T(0, .3, 2.8), power=300, radius=.03); s.camera((0, -8, 2.4), (0, 0, 1.3), 34)
    def cone(s): fog_room(s)
    def cells(s): base(s, (.7, .7, .7)); n = 64; z, y, x = np.mgrid[0:n, 0:n, 0:n] / (n - 1); s.add(s.mesh(*box(1.), grids=[('density', s.grid((x * .9 + .1).astype(np.float32)), 1, UNIT)]), s.smoke(1.2, (.8, .8, .8)), T(0, 0, 1.2)); s.light('sun', T(0, 0, 5, rx=30), power=3, angle=.02); s.camera((0, -6, 1.6), (0, 0, 1.1), 30)
    with Engine() as e:
        for f in (inside, overlap, glass, shadow, cone, cells):
            v = {}
            for t, n in ((3, 384), (0, 64)): s = Scene(e); f(s); a = s.render(480, 320, tier=t, samples=n, **({} if t == 3 else dict(volumeBounces=0))); np.save(P / f'{f.__name__}_t{t}.npy', a[..., :3]); v[t] = a[..., :3]
            g.check(f'{f.__name__}: finite', all(np.isfinite(q).all() for q in v.values()), f'mean tier 3 {v[3].mean():.4f} tier 0 {v[0].mean():.4f}')
        g.check('validation clean', e.info().validationErrors == 0)

@part
def fast_tiers(g): # smoke and fog in tiers 1 and 2: stills agree with tier 3 everywhere, real time stays near it and steady, and neither runs the path tracer of tier 3
    def blocks(a, k=16): h, w = a.shape[0] // k, a.shape[1] // k; return a[:h * k, :w * k, :3].reshape(h, k, w, k, 3).mean((1, 3, 4))
    def smoke(s): s.world((.1, .12, .16), 1.); s.add(s.mesh(*quad(20)), s.material(base=(.5, .5, .5), specular=0, roughness=1)); s.add(s.mesh(*box(1.), grids=[('density', s.grid(puff()), 1, UNIT)]), s.smoke(4., (.9, .9, .9)), T(0, -.2, 1.1, 1.)); s.add(s.mesh(*sphere(48)), s.material(base=(.8, .2, .1)), T(0, 1.8, .8, .8)); s.light('rect', T(-2, -2, 4, rx=35, ry=-25), power=250, size=(1, 1)); s.camera((0, -6, 2), (0, 0, 1.), 34)
    def fire(s): s.world((.05, .05, .05), 1.); s.add(s.mesh(*quad(20)), s.material(base=(.5, .5, .5), specular=0, roughness=1)); s.add(s.mesh(*box(1.), grids=[('density', s.grid(puff()), 1, UNIT)]), s.smoke(3., (.3, .3, .3), emission=6., emission_color=(1., .35, .08)), T(0, 0, 1.1, 1.)); s.camera((0, -6, 2), (0, 0, 1.), 34)
    with Engine() as e:
        for f in (fog_room, smoke, fire):
            s = Scene(e); f(s); a = s.render(240, 160, tier=3, samples=1024, denoiser=0, **NOCLAMP); A = blocks(a)
            for t in (2, 1):
                b = s.render(240, 160, tier=t, samples=512, denoiser=0, **NOCLAMP); r = blocks(b) / A; names = set(s.timings()); g.check(f'{f.__name__}: tier {t} stills = tier 3', abs(b[..., :3].mean() / a[..., :3].mean() - 1) < .02 and np.median(abs(r - 1)) < .03 and 'media before the surface' in names, f'mean {b[..., :3].mean() / a[..., :3].mean():.4f} blocks median {np.median(r):.3f}, {np.percentile(r, 2):.3f} to {np.percentile(r, 98):.3f}')
                v = [s.render(240, 160, tier=t, samples=1, denoiser=6, frameIndex=k, resetHistory=int(k == 0))[..., :3] for k in range(24)]; names = set(s.timings()); g.check(f'{f.__name__}: tier {t} real time, near and steady', .65 < v[-1].mean() / a[..., :3].mean() < 1.4 and np.abs(v[-1] - v[-2]).mean() < .02 * v[-1].mean() and 'media over the picture' in names, f'mean {v[-1].mean() / a[..., :3].mean():.3f} change per frame {np.abs(v[-1] - v[-2]).mean() / v[-1].mean():.4f}')
        # Volume bounces 0, Blender's default: real time gave the fog light from surfaces that the limit forbids (10 to 19 % too bright)
        s = Scene(e); fog_room(s); kw = dict(volumeBounces=0, clampDirect=0, clampIndirect=10); a = s.render(240, 160, tier=3, samples=1024, denoiser=0, **kw)[:100, :, :3].mean()
        for t in (2, 1): v = [s.render(240, 160, tier=t, samples=1, denoiser=6, frameIndex=k, resetHistory=int(k == 0), **kw)[:100, :, :3].mean() for k in range(40)]; b = np.mean(v[-8:]) / a; g.check(f'fog_room: tier {t} real time without volume bounces', abs(b - 1) < .03, f'mean of the fog {b:.3f}')
        g.check('validation clean', e.info().validationErrors == 0)

@part
def timings(g): # GPU time per frame of a fog scene, without validation layers
    R = []
    with Engine(validation=False) as e:
        for name, dens in (('fog room', .12), ('fog room without fog', 0)):
            for t in (0, 1, 2, 3): # tiers 1 and 2 run the path tracer on this branch
                s = Scene(e); fog_room(s, dens); s.render(1920, 1080, tier=t, samples=2); n = 64 if t == 0 else 24; s.render(1920, 1080, tier=t, samples=n); ms = sum(v[0] for v in s.timings().values()) / n; R.append(dict(scene=name, tier=t, res='1920x1080', frames=n, ms_frame=round(ms, 3), vram_mb=round(e.info().vramUsed / 2 ** 20)))
    D.mkdir(parents=True, exist_ok=True); (D / 'timings.json').write_text(json.dumps(R, indent=1)); g.check('timings written', len(R) == 8, '; '.join(f"{r['scene']} t{r['tier']} {r['ms_frame']}" for r in R))

class VolGate(Gate):
    def finish(self):
        ok = bool(self.checks) and all(c[1] for c in self.checks); D.mkdir(parents=True, exist_ok=True); (D / f'gate_{self.phase}.json').write_text(json.dumps(dict(part=self.phase, passed=ok, seconds=round(time.time() - self.t, 1), checks=[dict(name=n, ok=o, detail=t) for n, o, t in self.checks]), indent=1)); print(f'{self.phase}: {"PASS" if ok else "FAIL"} ({sum(c[1] for c in self.checks)}/{len(self.checks)})', flush=True); return ok
if __name__ == '__main__':
    ok = True
    for n in sys.argv[1:] or list(PARTS):
        with gpu_lock(): g = VolGate(n, 1); g.run(n, lambda: PARTS[n](g)); ok &= g.finish()
    sys.exit(0 if ok else 1)
