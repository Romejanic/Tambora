"""Hair, curves, point clouds: silhouettes and shading against meshes, coverage below a pixel, stability, energy, Hair Info, memory, speed.
Numbers H1..H7, P1 name the checks of the hair design. usage: test_hair.py [thick coverage shapes nodes furnace dolly lod points motion memory big blender junkshop]"""
import sys, pathlib, subprocess; sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from scenes import *
OUTD = OUT / 'hair'; R = RESULTS / 'hair'
WHITE = dict(base=(1, 1, 1), specular=0, roughness=1)
def mat(s, code, flags=0): return s._mat(np.asarray(code, np.uint32), 0, NONE, flags, 1.5, fam=0xffffffff)
def hairinfo(s, k, op='OP_HAIRINFO', mul=1.): # emission of one Hair Info output
    return mat(s, [OPS[op] | 0 << 8 | k << 16 | 1 << 24, OPS['OP_CL_EMISSION'] | 255 << 16, 0, 0xffffff00, *f2u([0, 0, 0, mul]), OPS['OP_END']], F_EMISSIVE | F_NOSAMPLE)
def chiang(s, sigma=(0, 0, 0), rough=.3, radial=.3, coat=0., ior=1.55, offset=math.radians(2)):
    c = f2u([0, 0, 0, 0, 0, 1, 1, 1, *sigma, rough, radial, coat, ior, offset, 0, 0, .5]); return mat(s, [OPS['OP_CL_HAIR_PRINCIPLED'] | 255 << 16, 0, NONE, NONE, NONE, NONE, *c, OPS['OP_END']])
FILM = dict(flags=2 | 4 | 1) # transparent film: alpha = coverage
def supersample(s, w, k, n, **kw): # k x k the pixels with n samples, averaged down to w: every sample is a submission that waits for the other users of the GPU, pixels are free
    a = s.render(w * k, w * k, samples=n, **kw); return a.reshape(w, k, w, k, -1).mean((1, 3))
def lum(a): return a[..., :3].mean(-1)
def strand(s, p, r, shape=0, **kw): p = np.atleast_2d(p); return s.curves(p, [0, len(p)], r, shape, **kw)
def cylinder(r, z0, z1, n=256):
    a = np.arange(n) * 2 * np.pi / n; c = np.stack([np.cos(a), np.sin(a), 0 * a], 1); v = np.concatenate([c * r + [0, 0, z0], c * r + [0, 0, z1]]); i = np.arange(n); j = (i + 1) % n
    return v, np.concatenate([np.stack([i, j, j + n], 1), np.stack([i, j + n, i + n], 1)]), np.concatenate([c, c])
LINE = lambda z0, z1, n=4, x=0, y=0: np.stack([np.full(n, x), np.full(n, y), np.linspace(z0, z1, n)], 1)

def fur(n, seg, r, rng, base=1., length=.5, curl=.15, taper=True):
    d = rng.normal(size=(n, 3)); d /= np.linalg.norm(d, axis=1)[:, None]; side = np.cross(d, [0, 0, 1.]); side /= np.linalg.norm(side, axis=1)[:, None] + 1e-9; t = np.linspace(0, 1, seg + 1)
    L = length * rng.uniform(.7, 1.1, n)[:, None, None]; p = d[:, None] * (base + t[None, :, None] * L) + side[:, None] * (curl * (t ** 2)[None, :, None]) + np.array([0, 0, -1.]) * (.35 * length * (t ** 2)[None, :, None])
    return p.reshape(-1, 3).astype(np.float32), np.arange(0, n * (seg + 1) + 1, seg + 1, dtype=np.uint32), np.tile(r * (1 - .9 * t if taper else 1 + 0 * t), n).astype(np.float32)

def thick(e, g):
    W = H = 256; rows = []; res = {}
    for tier in (3, 0):
        im = {}
        for k in ('mesh', 'thick', 'ribbon', 'linear'):
            s = Scene(e); m = s.material(base=(.8, .5, .3), roughness=.4)
            if k == 'mesh': v, f, n = cylinder(.5, -3, 3); s.add(s.mesh(v, f, n), m)
            else: s.add(strand(s, LINE(-3, 3), .5, ('thick', 'ribbon', 'linear').index(k)), m)
            s.world((1, 1, 1), .3); s.light('sun', T(rx=60, rz=50), power=3., angle=.02); s.camera((0, -5, 1.5), (0, 0, 0), 22, 1.); im[k] = supersample(s, W, *((4, 32) if tier else (1, 64)), tier=tier, **FILM); rows.append((f'{k}, tier {tier}', im[k]))
        a = im['mesh']; inner = np.abs(np.arange(W) - W / 2) < .9 * .5 / 5 / math.tan(math.radians(11)) * W / 2 
        for k in ('thick', 'ribbon', 'linear'):
            sil = abs(im[k][..., 3] - a[..., 3]).sum() / a[..., 3].sum(); col = lum(im[k]).mean(0)[inner] / lum(a).mean(0)[inner] - 1; res[k, tier] = sil, np.abs(col).max(), col.mean()
    sheet(R / 'thick.png', rows, 4)
    t = lambda x: ' '.join(f'{k}: silhouette {v[0]:.2%} worst column {v[1]:.2%} mean {v[2]:+.2%};' for (k, tr), v in res.items() if tr == x)
    g.check('thick strand equals a cylinder mesh, tier 3', all(v[0] < .01 and v[1] < .04 and abs(v[2]) < .01 for (k, t_), v in res.items() if t_ == 3), t(3)); g.check('thick strand equals a cylinder mesh, tier 0', all(v[0] < .01 and v[1] < .06 and abs(v[2]) < .02 for (k, t_), v in res.items() if t_ == 0), t(0))

def coverage(e, g):
    def one(shape, tier, d=1., r=.005, n=16, w=800, alpha=1.): # covered part of the frame over the exact one. Strands 1/8 pixel wide at d = 1, under an irrational slope so that rows do not repeat; tier 0 draws
        # lots once per strand and sample, so thinner strands need more of them; a long lens, as a wide one stretches round things off its axis
        N = 8 if r > .1 else 32 if d < 1 else int(256 * max(1, d / 4)); s = Scene(e); x = np.repeat(np.linspace(-14, 14, N) * d, 4); z = np.tile(np.linspace(-20, 20, 4) * d, N); s.add(s.curves(np.stack([x + z * .0618034, 0 * z, z], 1), np.arange(0, 4 * N + 1, 4), r * math.cos(math.atan(.0618034)), shape),
            s.emission() if alpha == 1 else s.material(emission_strength=1., base=(0, 0, 0), specular=0, alpha=alpha)); s.world((0, 0, 0), 0); s.camera((.013 * d, -160 * d, 0), (.013 * d, 0, 0), math.degrees(2 * math.atan(.1)), 1., near=d, far=1000 * d)
        a = s.render(w, w, tier=tier, samples=n, **FILM); return float((a[..., 3] if alpha == 1 else lum(a)).mean()) / (N * 2 * r / (32 * d)) - 1
    tiers = (3, 0)
    c = {(sh, t): one(sh, t) for sh in (0, 1, 2) for t in tiers}; g.check('H1 coverage of strands 1/8 pixel wide', all(abs(v) < .02 for v in c.values()), ' '.join(f'shape {k[0]} tier {k[1]}: {v:+.2%}' for k, v in c.items()))
    c = {(t, d): one(0, t, d, n=64 if d >= 4 else 16) for t in tiers for d in (.05, .2, 4, 16, 64)}; g.check('H2 coverage times distance is constant', all(abs(v) < (.04 if k[1] < 60 else .08) for k, v in c.items()), ' '.join(f'tier {k[0]} {k[1]}x: {v:+.2%}' for k, v in c.items()))
    c = {(t, r): (one(0, t, r=r, alpha=.5) + 1) / .5 - 1 for t in tiers for r in (.005, .3)}; g.check('half transparent strands cover half', all(abs(v) < .03 for v in c.values()), ' '.join(f'tier {k[0]} r {k[1]}: {v:+.2%}' for k, v in c.items()))

def shapes(e, g):
    out = {}
    for name, sh in (('thick', 0), ('ribbon', 1), ('linear', 2)):
        for tier in (3, 0): # H6: control points (-1,0) (0,1) (1,0): the spline passes x = -.5 at .637, straight segments at .5
            s = Scene(e); s.add(strand(s, [[-1, 0, 0], [0, 0, 1], [1, 0, 0]], .01, sh), s.emission()); s.world((0, 0, 0), 0); s.camera((0, -9, .5), (0, 0, .5), 1, 1., ortho=3.); a = s.render(600, 600, tier=tier, samples=16, **FILM)[..., 3]; col = a[:, 199:201].sum(1); z = .5 + 1.5 - (np.arange(600) + .5) / 200; out[name, tier] = float((col * z).sum() / max(col.sum(), 1e-9))
    g.check('H6 spline and straight shapes', all(abs(v - (.5 if k[0] == 'linear' else .637)) < .003 for k, v in out.items()), ' '.join(f'{k[0]} {k[1]}: {v:.3f}' for k, v in out.items()) + ' (exact .637 / .5)')

def nodes(e, g):
    import numpy as np
    def jenkins(x, y): # util/hash.h hash_uint2, the source of Cycles' per-curve random
        M = 0xffffffff; rot = lambda v, k: ((v << k) | (v >> (32 - k))) & M; a = b = c = (0xdeadbeef + 8 + 13) & M; b = (b + y) & M; a = (a + x) & M
        for p, q, k in (('c', 'b', 14), ('a', 'c', 11), ('b', 'a', 25), ('c', 'b', 16), ('a', 'c', 4), ('b', 'a', 14), ('c', 'b', 24)):
            v = dict(a=a, b=b, c=c); v[p] = ((v[p] ^ v[q]) - rot(v[q], k)) & M; a, b, c = v['a'], v['b'], v['c']
        return c / 0xffffffff
    p = np.concatenate([LINE(-1, 1, 3, -.6), [[0, 0, -1], [0, 0, -.5], [0, 0, 1]], LINE(-1, 1, 5, .6)]); off = [0, 3, 6, 11]; rad = np.r_[.2, .1, .05, .1, .1, .1, np.full(5, .15)]; sc = 1.5; M = T(s=sc); bad = []
    z = lambda row: (1.8 - (row + .5) / 100) / sc # object z of a pixel row, 360 px = 3.6
    for tier in (3, 0):
        for k, name in ((1, 'intercept'), (2, 'length'), (3, 'thickness'), (5, 'random')):
            s = Scene(e); s.add(s.curves(p, off, rad, 0), hairinfo(s, k), M); s.world((0, 0, 0), 0); s.camera((0, -9, 0), (0, 0, 0), 1, 1., ortho=3.6); im = s.render(360, 360, tier=tier, samples=4, filterType=0)[..., 0]
            for c, x in enumerate((-.9, 0, .9)):
                for zo in (-.8, -.2, .3, .8):
                    row = int(round((1.8 - zo * sc) * 100)); v = im[row, int(180 + x * 100)]; zz = z(row); q = p[off[c]:off[c + 1], 2]; rr = rad[off[c]:off[c + 1]]
                    i = int(np.clip(np.searchsorted(q, zz) - 1, 0, len(q) - 2)); pm, p0, p1, p2 = q[max(i - 1, 0)], q[i], q[i + 1], q[min(i + 2, len(q) - 1)]; U = np.linspace(0, 1, 20001); cr = .5 * (2 * p0 + (p1 - pm) * U + (2 * pm - 5 * p0 + 4 * p1 - p2) * U ** 2 + (-pm + 3 * p0 - 3 * p1 + p2) * U ** 3); u = U[np.abs(cr - zz).argmin()]; I = (q - q[0]) / 2
                    crr = lambda a, b, c_, d: .5 * (2 * b + (c_ - a) * u + (2 * a - 5 * b + 4 * c_ - d) * u * u + (-a + 3 * b - 3 * c_ + d) * u ** 3); R4 = [rr[max(i - 1, 0)], rr[i], rr[i + 1], rr[min(i + 2, len(q) - 1)]]
                    want = dict(intercept=I[i] + (I[i + 1] - I[i]) * u, length=2., thickness=2 * sc * (crr(*R4)), random=jenkins(c, 0))[name]
                    if abs(v - want) > (.012 if name in ('intercept', 'thickness') else 1e-4): bad.append((tier, name, c, zo, round(float(v), 4), round(float(want), 4)))
    g.check('H7 Hair Info equals the Cycles definitions', not bad, bad[:6] or 'intercept, length, thickness, random on 3 strands, tiers 3 and 0')
    # middle strand: the row's centre is at z = -.005, where the spline through -1, -.5, 1, 1 has u = .341
    s = Scene(e); col = np.random.default_rng(0).random((11, 3)).astype(np.float32); cc = np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1]], np.float32); res = []
    for nm, want in (('pc', None), ('cc', cc)):
        h = 2166136261
        for ch in nm.encode(): h = ((h ^ ch) * 16777619) & 0xffffffff
        s = Scene(e); m = mat(s, [OPS['OP_ATTR'] | 0 << 8 | 8 << 24, NONE, 0, 0, 0, 0, h, 0, OPS['OP_CL_EMISSION'] | 255 << 16, 0, 0xffffff00, *f2u([0, 0, 0, 1.]), OPS['OP_END']], F_EMISSIVE | F_NOSAMPLE); s.add(s.curves(p, off, rad, 0, attrs=[('pc', 0, col), ('cc', 2, cc)]), m); s.world((0, 0, 0), 0); s.camera((0, -9, 0), (0, 0, 0), 1, 1., ortho=3.6); im = s.render(360, 360, tier=3, samples=4, filterType=0)
        for c, x in enumerate((-.6, 0, .6)): v = im[180, int(180 + x * 100), :3]; res.append(abs(v - (cc[c] if nm == 'cc' else col[[1, 4, 8][c]] if c != 1 else col[4] + (col[5] - col[4]) * .341)).max())
    g.check('attributes per point and per curve', max(res) < .02, np.round(res, 4).tolist())

def furnace(e, g):
    rng = np.random.default_rng(3); rows = []; r = {}
    P, O, Rr = fur(1500, 6, .012, rng, .5, .5) # not denser: white Lambert fur needs more than the engine's 62 bounces (6000 strands: .759 .843 .912 .965 at 8 16 32 62)
    kinds = dict(diffuse=lambda s: s.material(**WHITE), chiang=lambda s: chiang(s), chiang_coat=lambda s: chiang(s, coat=.5, rough=.15, radial=.5))
    for k, f in kinds.items():
        for nm in ('thin', 'tube', 'ball'):
            s = Scene(e); m = f(s); s.world((1, 1, 1), 1.)
            if nm == 'ball': s.add(s.curves(P, O, Rr, 0), m); s.camera((0, -5, 0), (0, 0, 0), 25, 1.)
            else: s.add(strand(s, [[0, 0, -3], [.3, 0, -1], [-.3, 0, 1], [0, 0, 3]], .004 if nm == 'thin' else .4), m); s.camera((0, -5, 0), (0, 0, 0), .4 if nm == 'thin' and 0 else 25, 1.)
            a = supersample(s, 128, 3, 32, tier=3, maxBounces=62, diffuseBounces=62, glossyBounces=62, transmissionBounces=62, clampIndirect=0., **FILM); cov = a[..., 3]; hit = cov > .5 if nm != 'thin' else cov > .001; r[k, nm] = float(lum(a)[hit].sum() / cov[hit].sum()); rows.append((f'{k} {nm} {r[k, nm]:.4f}', a * .7))
    sheet(R / 'furnace.png', rows, 3); g.check('H4 white furnace', all(abs(v - 1) < (.02 if 'ball' not in k else .03) for k, v in r.items()), ' '.join(f'{a} {b}: {v:.4f};' for (a, b), v in r.items()))

def dolly(e, g):
    rng = np.random.default_rng(11); n = 12000; x = rng.uniform(-3, 3, (n, 2)); t = np.linspace(0, 1, 5); lean = rng.normal(size=(n, 2)) * .35; P = np.zeros((n, 5, 3), np.float32); P[..., 0] = x[:, :1] + lean[:, :1] * t ** 2; P[..., 1] = x[:, 1:] * .5 + lean[:, 1:] * t ** 2; P[..., 2] = -1 + 2 * t
    O = np.arange(0, n * 5 + 1, 5); Rr = np.tile(.003 * (1 - .8 * t), n); W = 192; rows = []
    def frame(d, tier, spp, seed=0, k=1):
        s = Scene(e); s.add(s.curves(P, O, Rr, 0), s.material(base=(.7, .5, .3), roughness=.5)); s.world((1, 1, 1), .5); s.light('sun', T(rx=50, rz=40), power=3., angle=.05); s.camera((0, -d, .3), (0, 0, 0), 35, 1.); return supersample(s, W, k, spp, tier=tier, seed=seed, **FILM)
    for tier, spp in ((0, 16), (3, 16)):
        ds = 8 * 1.004 ** np.arange(20); fr = np.stack([frame(d, tier, spp) for d in ds]); ref = [frame(ds[i], 3, 64, k=4)[..., 3].mean() for i in (0, -1)]; a = fr[..., 3].mean((1, 2)); px = 2 * ds[0] * math.tan(math.radians(17.5)) / W
        err = max(abs(a[0] / ref[0] - 1), abs(a[-1] / ref[1] - 1)); res = {}
        for nm, v in (('coverage', a), ('brightness', lum(fr).mean((1, 2)))): k = np.arange(len(v)); res[nm] = np.abs(v / np.polyval(np.polyfit(k, v, 2), k) - 1).max() # off the smooth trend: what the eye sees as flicker of the whole
        fine = np.stack([lum(frame(8 * 1.0002 ** i, tier, spp)) for i in range(8)]); seeds = np.stack([lum(frame(8, tier, spp, seed=i + 1)) for i in range(8)]); m = fine.mean(0) > .02; st, ss = np.sqrt((np.diff(fine, axis=0)[:, m] ** 2).mean() / 2), np.sqrt((np.diff(seeds, axis=0)[:, m] ** 2).mean() / 2)
        g.check(f'field of strands {.003 / px:.2f} pixel wide, dolly-out, tier {tier}', err < .03 and max(res.values()) < .01 and st < 1.2 * ss, f'coverage against 1024 samples {err:.2%}, flicker of coverage {res["coverage"]:.3%} brightness {res["brightness"]:.3%}, pixel sigma between steps {st:.4f}, between seeds {ss:.4f}, mean {fine.mean():.3f}'); rows += [(f'tier {tier}, 16 samples, d {ds[0]:.1f}', fr[0]), (f'tier {tier}, d {ds[-1]:.1f}', fr[-1])]
    rows.append(('tier 3, 1024 samples', frame(8, 3, 64, k=4))); sheet(R / 'dolly.png', rows, 3, cell=(384, 384))

def lod(e, g):
    out = {}
    for nm, f in (('diffuse', lambda s: s.material(**WHITE)), ('chiang', lambda s: chiang(s, (.3, .6, 1.2)))):
        for sc, rp in (('strip', .95), ('tube', 1.05)):
            s = Scene(e); w = 512 * .04 / rp; z = np.linspace(-13, 13, 40); q = np.concatenate([np.stack([x + .15 * np.sin(z * 2 + x), 0 * z, z], 1) for x in np.linspace(-7, 7, 128)]); s.add(s.curves(q, np.arange(0, 5121, 40), .02), f(s)); s.world((0, 0, 0), 0); s.light('sun', T(rx=60, rz=70), power=3., angle=.1); s.light('sun', T(rx=-70, rz=10), power=3., angle=.1); s.camera((0, -9, 0), (0, 0, 0), 1, 1., ortho=w); a = s.render(1024, 1024, tier=3, samples=32, **FILM); out[nm, sc] = lum(a).sum() / a[..., 3].sum(), a[..., 3].mean() * w
    d = {k: (out[k, 'strip'][0] / out[k, 'tube'][0] - 1, out[k, 'strip'][1] / out[k, 'tube'][1] - 1) for k in ('diffuse', 'chiang')}; g.check('H5 no jump between strips and tubes', all(abs(x) < .02 for v in d.values() for x in v), ' '.join(f'{k}: brightness {v[0]:+.2%} width {v[1]:+.2%};' for k, v in d.items()))

def points(e, g):
    rows = []; res = {}; rng = np.random.default_rng(2)
    for tier in (3, 0):
        im = {}
        for k in ('mesh', 'points'):
            s = Scene(e); m = s.material(base=(.8, .4, .2), roughness=.3); M = [T(-.7, 0, .2), T(.8, .3, -.3)]; rr = (.7, .5)
            if k == 'mesh': v, f, n = sphere(96); sm = s.mesh(v, f, n); [s.add(sm, m, A @ T(s=r)) for A, r in zip(M, rr)]
            else: s.add(s.points([A[:3, 3] for A in M], rr), m)
            s.add(s.mesh(*quad(8)), s.material(), T(0, 0, -1)); s.world((1, 1, 1), .4); s.light('sun', T(rx=40, rz=40), power=3., angle=.05); s.camera((0, -5, 1), (0, 0, 0), 35, 1.); im[k] = supersample(s, 200, *((4, 32) if tier else (1, 64)), tier=tier); rows.append((f'{k} tier {tier}', im[k]))
        d = np.abs(lum(im['points']) - lum(im['mesh'])); res[tier] = float(d.mean() / lum(im['mesh']).mean()), float(np.percentile(d, 99.9))
    sheet(R / 'points.png', rows, 4); g.check('P1 points equal sphere meshes', all(v[0] < .012 and v[1] < .25 for v in res.values()), ' '.join(f'tier {k}: mean difference {v[0]:.2%}, 99.9 % below {v[1]:.3f};' for k, v in res.items()))
    n = 256000; P = np.c_[rng.uniform(-8, 8, n), np.zeros(n), rng.uniform(-8, 8, n)]; out = {}
    for tier in (3, 0):
        s = Scene(e); s.add(s.points(P, .002), s.emission()); s.world((0, 0, 0), 0); s.camera((0, -9, 0), (0, 0, 0), 1, 1., ortho=20.); out[tier] = s.render(800, 800, tier=tier, samples=8, **FILM)[..., 3].mean() / (n * math.pi * .002 ** 2 / 20 ** 2) - 1
    g.check('points of 0.16 pixel cover their area', all(abs(v) < .04 for v in out.values()), ' '.join(f'tier {k}: {v:+.2%}' for k, v in out.items()))
    s = Scene(e); s.add(s.points([[-.5, 0, 0], [.5, 0, .2]], [.3, .2]), hairinfo(s, 1, 'OP_POINTINFO'), T(s=2)); s.add(s.points([[-.5, 0, 0], [.5, 0, .2]], [.3, .2]), hairinfo(s, 0, 'OP_POINTINFO'), T(0, 0, 3, s=2)); s.world((0, 0, 0), 0); s.camera((0, -9, 1.5), (0, 0, 1.5), 1, 1., ortho=6); a = s.render(120, 120, tier=3, samples=1, filterType=0); q = lambda x, z: a[int((4.5 - z) * 20), int((x + 3) * 20)]
    g.check('Point Info: world radius and position', abs(q(-1, 0)[0] - .6) < 1e-4 and abs(q(1, .4)[0] - .4) < 1e-4 and np.allclose(q(1, 3.4)[[0, 2]], (1, 3.4), atol=1e-3), (q(-1, 0)[:3].round(3).tolist(), q(1, 3.4)[:3].round(3).tolist()))

def motion(e, g): # one shutter time per sample: needs samples, not pixels
    out = {}
    for nm in ('strand', 'points'):
        for mv in (0, 1):
            s = Scene(e); A = LINE(-3, 3) if nm == 'strand' else np.array([[0, 0, z] for z in np.linspace(-.8, .8, 5)]); D = A + [.8 * mv, 0, 0]; s.add(strand(s, A - [.4 * mv, 0, 0], .1, p_next=D - [.4 * mv, 0, 0]) if nm == 'strand' else s.points(A - [.4 * mv, 0, 0], .1, p_next=D - [.4 * mv, 0, 0]), s.emission()); s.world((0, 0, 0), 0); s.camera((0, -9, 0), (0, 0, 0), 1, 1., ortho=2.); a = s.render(100, 100, tier=3, samples=512 if mv else 64, **FILM)[..., 3]; out[nm, mv] = a
    r = {k: out[k, 1].mean() / out[k, 0].mean() - 1 for k in ('strand', 'points')}; c = out['strand', 1].mean(0); x = (np.arange(100) + .5) / 50 - 1; want = np.clip((.5 - np.abs(x)) / .2, 0, 1) * .25 # trapezoid of a .2 wide strand moving .8
    g.check('moving strands and points blur over their path', all(abs(v) < .02 for v in r.values()) and np.abs(c - want).max() < .02, ' '.join(f'{k}: coverage {v:+.2%}' for k, v in r.items()) + f', profile off by {np.abs(c - want).max():.4f}')

def memory(e, g):
    rng = np.random.default_rng(0); P, O, Rr = fur(200000, 8, .001, rng); s = Scene(e); m = s.material(); s.camera((0, -5, 0), (0, 0, 0), 30, 1.); msg = {}
    for mb in (40, 300, 600):
        os.environ['TAMBORA_VRAM_LIMIT_MB'] = str(mb)
        try: k = s.curves(P, O, Rr); s.inst.clear(); s.table.clear(); s.add(k, m); s.render(64, 64, samples=1); msg[mb] = 'rendered'
        except B.TamboraError as x: msg[mb] = str(x)
        finally: del os.environ['TAMBORA_VRAM_LIMIT_MB']
    s.inst.clear(); s.table.clear(); s.add(s.curves(P, O, Rr), m); ok = s.render(64, 64, samples=1).mean() > 0; bad = [v for v in msg.values() if v != 'rendered']
    g.check('too little memory: clear error, then the engine goes on', ok and bad and all('memory' in v and 'segments' in v for v in bad), {k: v[:170] for k, v in msg.items()})

def big(e, g):
    rng = np.random.default_rng(0); P, O, Rr = fur(1000000, 8, .0009, rng, 1., .5); W, H = 1280, 720; base = e.info(); s = Scene(e); m = chiang(s, (.2, .4, .9), .25, .3); t0 = time.time(); k = s.curves(P, O, Rr); t_up = time.time() - t0; s.add(k, m); v, f, n = sphere(64); s.add(s.mesh(v, f, n), s.material(base=(.2, .1, .05))); s.world((.6, .7, 1), .5); s.light('sun', T(rx=40, rz=40), power=4., angle=.05); s.camera((0, -5, .6), (0, 0, 0), 38, W / H); rows = []; out = []
    for tier, n in ((3, 32), (0, 32)):
        s.render(W, H, tier=tier, samples=1); b = s.t_begin; a = s.render(W, H, tier=tier, samples=n); rows.append((f'tier {tier}, {n} samples, {s.t_render / n * 1000:.1f} ms per sample', a)); out.append(f'tier {tier}: first begin {b:.2f} s, {s.t_render / n * 1000:.1f} ms per sample'); tm = s.timings(); out.append(' '.join(f'{k} {v[0]:.2f}' for k, v in sorted(tm.items(), key=lambda q: -q[1][0] * q[1][1])[:4]))
    i = e.info(); fld = {f: getattr(i, f) for f, *_ in i._fields_ if 'ram' in f.lower() or 'mem' in f.lower() or 'used' in f.lower() or 'budget' in f.lower()}
    sheet(R / 'million.png', rows, 1); g.check('one million strands, 8 segments', all(np.isfinite(r[1]).all() for r in rows), f'upload and tessellation {t_up:.2f} s; ' + '; '.join(out) + f'; {fld}')

def bl(*a, timeout=1500): return subprocess.run([os.environ['BLENDER'], '-b', *map(str, a)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', timeout=timeout).stdout
def through_blender(blend, out, tier, spp, pct): # a picture of an earlier run must never pass for this one
    for x in ('exr', 'npy', 'png', 'json'): pathlib.Path(f'{out}.{x}').unlink(missing_ok=True)
    log = bl(blend, '-P', ROOT / 'tests/lib/blend_render.py', '--', out, tier, spp, pct, 'validation=1') # the scene property: the add-on reads no environment variable for it
    if not pathlib.Path(f'{out}.npy').exists(): raise RuntimeError(f'no picture from Blender: {log[-600:]}')
    if '[VALIDATION]' in log or 'Traceback' in log: raise RuntimeError('Blender log not clean: ' + '\n'.join([l for l in log.splitlines() if 'VALIDATION' in l or 'Error' in l][:4]))
    return np.load(f'{out}.npy')[..., :3], json.loads(pathlib.Path(f'{out}.json').read_text()), log
def both(g, name, blend, out, pct, boxes): # tiers 3 and 0 through the add-on: clean log, finite, and no object missing, black or glowing in one of them
    im = {t: through_blender(blend, f'{out}{t}', t, 64, pct) for t in (3, 0)}; r = {n: im[0][0][b].mean() / im[3][0][b].mean() for n, b in boxes.items()}
    g.check(f'{name} through Blender', all(np.isfinite(i[0]).all() and not i[1]['warnings'] for i in im.values()) and all(.5 < v < 2 for v in r.values()), 'tier 0 / tier 3: ' + ' '.join(f'{k} {v:.2f}' for k, v in r.items())); return [(f'tier {t}, 64 samples', i[0]) for t, i in im.items()]
def blender(g):
    f = OUTD / 'fur_RIBBONS.blend'; OUTD.mkdir(parents=True, exist_ok=True)
    if not f.exists(): bl('--factory-startup', '-P', ROOT / 'tests/lib/hair_scene.py', '--', f, 'RIBBONS')
    sheet(R / 'blender.png', both(g, 'fur, Hair Info, points', f, OUTD / 'bl', 100, {n: np.s_[40:400, k * 400:k * 400 + 400] for k, n in enumerate(('fur', 'strands', 'points'))}), 1)
def junkshop(g):
    rows = both(g, 'Junk Shop', ROOT / '../tools/scenes/junkshop/junkshop/main.blend', OUTD / 'junk', 50, dict(hair=np.s_[160:280, 585:705])); up = lambda i: np.repeat(np.repeat(i[100:290, 560:800], 2, 0), 2, 1); sheet(R / 'junkshop.png', rows + [(f'hair, {l}', up(i)) for l, i in rows], 2)

def main():
    import inspect; g = Gate('hair', 20); want = [a for a in sys.argv[1:] if not a.startswith('-')]
    fns = [thick, coverage, shapes, nodes, furnace, dolly, lod, points, motion, memory, big, blender, junkshop]
    for f in fns:
        if want and f.__name__ not in want: continue
        if f in (blender, junkshop): g.run(f.__name__, lambda: f(g)); continue
        with gpu_lock(), Engine() as e:
            g.run(f.__name__, lambda: f(e, g)); n = e.info().validationErrors
            if n: g.check(f'{f.__name__}: validation clean', False, n)
    return g.finish() if not want else all(c[1] for c in g.checks)
if __name__ == '__main__': sys.exit(0 if main() else 1)
