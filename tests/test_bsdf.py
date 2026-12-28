"""BSDF library (shaders/lib/bsdf*.glsl) on the GPU: white furnace, pdf vs sampling, f/pdf vs eval, reciprocity, fuzzing, contact sheet.
usage: test_bsdf.py [-v] [--cycles]   (--cycles also renders the spheres with Cycles and compares)   results: tests/results/bsdf/"""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from harness import *
CL = {n: i for i, n in enumerate('diffuse translucent glossy f82 conductor glass refract sheen velvet toond toong hairr hairt chiang principled thin'.split())}
FIELDS = 'baseColor:3 metallic roughness ior alpha diffuseRoughness sssWeight sssRadius:3 sssScale sssIor sssAniso specLevel specTint:3 anisotropic anisoRotation transmission dispScale dispAbbe coatWeight coatRoughness coatIor coatTint:3 sheenWeight sheenRoughness sheenTint:3 emissionColor:3 emissionStrength filmNm filmIor N:3 coatN:3 T:3 mode:u wavelength'.split()
DEF = dict(baseColor=1, roughness=.5, ior=1.5, alpha=1, sssRadius=(1, .2, .1), sssScale=.005, sssIor=1.4, specLevel=.5, specTint=1, dispAbbe=20, coatRoughness=.03, coatIor=1.5, coatTint=1, sheenRoughness=.5, sheenTint=1, emissionColor=1, filmIor=1.33, T=(1, 0, 0), mode=3)
DT = np.dtype([('closure', 'u4'), ('flags', 'u4'), ('cosO', 'f4'), ('phiO', 'f4')] + [(f.split(':')[0], 'u4') if f.endswith(':u') else (f.split(':')[0], 'f4', (3,)) if f.endswith(':3') else (f, 'f4') for f in FIELDS] + [('x', 'f4', (4,)), ('pad', 'u4', (4,))])
assert DT.itemsize == 256, DT.itemsize
INSIDE, THIN_TRANSPARENT = 1, 2
def case(cl, cosO=.7, phi=.4, flags=0, x=(0, 0, 0, 0), **kw):
    c = np.zeros((), DT); c['closure'], c['cosO'], c['phiO'], c['flags'], c['x'] = CL[cl], cosO, phi, flags, x
    for k, v in {**DEF, **kw}.items(): c[k] = v
    return c
def run(e, mode, cases, words, samples, w=0, h=0, cols=0, seed=1):
    out, ms = np.zeros(words, np.float32), np.zeros(4, np.float32); cs = np.array(cases, DT) if len(cases) else None
    B.call('tbTestBsdf', e.h, mode, cs.ctypes.data_as(C.c_void_p) if cs is not None else None, len(cases), samples, w, h, cols, seed, out.ctypes.data_as(C.c_void_p), words, ms.ctypes.data_as(C.c_void_p)); return out, ms
VERBOSE = '-v' in sys.argv
"""Expectations: 'white' = must return >= 0.97 (nothing is absorbed), 'le' = energy must not exceed 1."""
COS = (1., .7, .3, .05); ROUGH = (0., .02, .1, .3, .6, 1.)
def grid():
    G = []; add = lambda kind, name, c, **o: G.append((kind, name, c, o))
    for mu in COS:
        for r in ROUGH:
            t = f'mu {mu} rough {r}'
            add('white', f'diffuse {t}', case('diffuse', mu, roughness=r)); add('white', f'white metal {t}', case('f82', mu, roughness=r)); add('white', f'glossy {t}', case('glossy', mu, roughness=r))
            add('white', f'metal aniso .8 {t}', case('f82', mu, roughness=r, anisotropic=.8, anisoRotation=.1)); add('le', f'F82 gold {t}', case('f82', mu, roughness=r, baseColor=(1, .78, .34), specTint=(1, .9, .6)))
            add('le', f'conductor n/k {t}', case('conductor', mu, roughness=r, baseColor=(.18, .42, 1.37), specTint=(3.42, 2.35, 1.77))); add('le', f'film metal {t}', case('f82', mu, roughness=r, baseColor=.9, filmNm=400, filmIor=1.5))
            for ior in (1., 1.001, 1.1, 1.5, 2.4):
                for side in (0, INSIDE): add('white', f'glass ior {ior} {"inside" if side else "outside"} {t}', case('glass', mu, roughness=r, ior=ior, flags=side))
            add('white', f'glass aniso {t}', case('glass', mu, roughness=r, anisotropic=.7)); add('white', f'film glass {t}', case('glass', mu, roughness=r, filmNm=350)); add('white', f'film glass inside {t}', case('glass', mu, roughness=r, filmNm=350, flags=INSIDE))
            add('le', f'glass single scatter {t}', case('glass', mu, roughness=r, mode=2)); add('le', f'refraction {t}', case('refract', mu, roughness=r)); add('white', f'thin glass {t}', case('thin', mu, roughness=r)); add('le', f'sheen {t}', case('sheen', mu, roughness=r))
            add('white', f'principled dielectric {t}', case('principled', mu, roughness=r)); add('white', f'principled white metal {t}', case('principled', mu, roughness=r, metallic=1)); add('white', f'principled glass {t}', case('principled', mu, roughness=r, transmission=1))
            add('white', f'principled half metal half glass {t}', case('principled', mu, roughness=r, metallic=.5, transmission=.5)); add('white', f'principled coat {t}', case('principled', mu, roughness=r, coatWeight=1, coatRoughness=.1)); add('white', f'principled sheen {t}', case('principled', mu, roughness=.5, sheenWeight=1, sheenRoughness=max(r, .1)))
            add('white', f'principled thin glass {t}', case('principled', mu, roughness=r, transmission=1, mode=11)); add('white', f'principled thin sss {t}', case('principled', mu, roughness=r, sssWeight=1, mode=11)); add('white', f'principled sss {t}', case('principled', mu, roughness=r, sssWeight=.5))
            add('le', f'principled film {t}', case('principled', mu, roughness=r, filmNm=450)); add('le', f'principled everything {t}', case('principled', mu, roughness=r, metallic=.3, transmission=.4, coatWeight=.6, coatRoughness=.2, coatTint=(.9, .6, .4), sheenWeight=.5, sssWeight=.3, alpha=.8, specTint=(1, .7, .5), anisotropic=.5, diffuseRoughness=.5, filmNm=300, baseColor=(.8, .5, .3)))
        add('white', f'translucent mu {mu}', case('translucent', mu))
        for r in ROUGH[1:]: add('le', f'Ashikhmin-Shirley mu {mu} rough {r}', case('glossy', mu, roughness=r, mode=16)); add('le', f'Ashikhmin-Shirley aniso .6 mu {mu} rough {r}', case('glossy', mu, roughness=r, mode=16, anisotropic=.6, anisoRotation=.1))
        for s in (.1, .5, 1.): add('le', f'velvet mu {mu} sigma {s}', case('velvet', mu, roughness=s))
        for s in ((.5, .1), (.9, .9), (.1, 0.)): add('le', f'toon diffuse mu {mu} {s}', case('toond', mu, x=(*s, 0, 0))); add('le', f'toon glossy mu {mu} {s}', case('toong', mu, x=(*s, 0, 0)))
        for r in (.1, .5, 1.):
            for phi in (.4, 1.5): add('le', f'hair R mu {mu} rough {r} phi {phi}', case('hairr', mu, phi, roughness=r, x=(r, .05, 0, 0))); add('le', f'hair T mu {mu} rough {r} phi {phi}', case('hairt', mu, phi, roughness=r, x=(r, .05, 0, 0)))
            for h in (0., .6, -.95): add('white', f'Chiang hair mu {mu} rough {r} h {h}', case('chiang', mu, phi=1.1, roughness=r, ior=1.55, x=(r, .035, h, 0)))
    for tilt in (.3, .8, 1.3): # shading normal away from the geometric one: only <= 1 is required
        n = (np.sin(tilt), 0, np.cos(tilt))
        for mu in (.9, .3):
            for ph in (0., 2., 3.1):
                for cl, kw in (('diffuse', {}), ('f82', dict(roughness=.3)), ('glass', dict(roughness=.3)), ('principled', dict(roughness=.2, coatWeight=1)), ('translucent', {})): add('le', f'{cl} tilted normal {tilt} mu {mu} phi {ph}', case(cl, mu, ph, N=n, **kw))
    for mu in COS:  # at the end, so that the cases above keep their random numbers. An ior near 1: what passes is sharp, the reflection is not
        for r, ior in ((.055, 1.1), (.065, 1.1), (.09, 1.05), (.07, 1.02)):
            for side in (0, INSIDE): add('white', f'near glass ior {ior} side {side} mu {mu} rough {r}', case('glass', mu, roughness=r, ior=ior, flags=side)); add('white', f'near glass, principled, ior {ior} side {side} mu {mu} rough {r}', case('principled', mu, roughness=r, ior=ior, transmission=1, flags=side))
    return G
HEAD, BINS = 32, 256
def integrate(e, g, gate, stats):
    S = 2048; N = 16 * 64 * S; G = grid(); out, ms = run(e, 0, [c for _, _, c, _ in G], len(G) * (HEAD + 3 * BINS), S, seed=7); R = out.reshape(len(G), -1).astype(np.float64); stats['ms'] = ms; bad = {k: [] for k in ('energy', 'loss', 'pdf', 'chi', 'est', 'albedo', 'nan')}
    for (kind, name, c, o), r in zip(G, R):
        If, Sf, Ss, al = r[0:3], r[4:7], r[8:11], r[12:15]; Ip, nv, ns = r[3], r[7], r[11]; se = lambda m2, m: np.sqrt(max(m2 - m * m, 0) / N); seI, seP, seS = se(r[16], If.mean()), se(r[17], Ip), se(r[18], Sf.mean())
        tot_eval, tot_smp = If + Ss, Sf + Ss; det = f'{name}: eval {tot_eval.round(4)} sampled {tot_smp.round(4)} albedo {al.round(4)} pdf {Ip:.4f} sampled {nv:.4f}+{ns:.4f} se {seI:.4f}/{seS:.4f}'
        if VERBOSE: print('  ', kind, det)
        tol = 4 * max(seI, seS)
        if tot_smp.max() > 1.01 + 4 * seS: bad['energy'].append((tot_smp.max(), det))
        if kind == 'white' and tot_smp.min() < .97 - 4 * seS: bad['loss'].append((tot_smp.min(), det))
        if abs(Ip - nv) > 2e-3 + 5 * seP: bad['pdf'].append((abs(Ip - nv), det))
        if np.abs(If - Sf).max() > 3e-3 + 5 * (seI + seS): bad['est'].append((np.abs(If - Sf).max(), det))
        if r[19] > 0: bad['nan'].append((r[19], det))
        stats.setdefault('albedo', []).append((np.abs(al - tot_smp).max(), det)); stats.setdefault('energy', []).append((tot_smp.max(), tot_smp.min(), kind, name))
        n, E, V = r[HEAD:HEAD + BINS], r[HEAD + BINS:HEAD + 2 * BINS] * N, r[HEAD + 2 * BINS:] * N; var = np.maximum(E, n) + np.maximum(V, 0); use = np.maximum(E, n) > 25
        if use.sum(): z = (n - E)[use] / np.sqrt(var[use] + (3e-3 * E[use]) ** 2); chi = (z ** 2).mean(); lim = 1 + 6 * np.sqrt(2 / use.sum()) + .5
        if use.sum() and (chi > lim or np.abs(z).max() > 7): bad['chi'].append((chi, f'{det} | chi2/dof {chi:.2f} over {use.sum()} bins, max z {np.abs(z).max():.1f}'))
    for k, t in (('energy', '(a) furnace <= 1.01, all materials'), ('loss', '(a) furnace >= 0.97, white lossless materials'), ('pdf', '(b) integral of pdf = fraction of non-singular samples'), ('chi', '(b) histogram of samples follows the pdf'), ('est', '(c) mean f/pdf = integral of f'), ('nan', '(e) no NaN in the integrals')):
        b = sorted(bad[k], key=lambda x: -x[0] if k != 'loss' else x[0]); gate.check(t, not b, f'{len(G)} cases' if not b else f'{len(b)} of {len(G)} cases'); [print('      ', d) for _, d in b[:12]]
    near = [(n, 'side 0' in n or float(n.split(' mu ')[1].split()[0]) > .5, r[7], r[11]) for (_, n, _, _), r in zip(G, R) if n.startswith('near glass') and 'ior 1.1 ' in n]  # expected to blur (from inside not where all is reflected) ; shares of blurred and of sharp samples
    gate.check('(b) glass with an ior near 1 blurs its reflection, not what passes', len(near) == 32 and all((v > 1e-3) == blur for _, blur, v, _ in near) and all(w > .5 for n, _, _, w in near if n.endswith('0.055') and ('mu 1' in n or 'mu 0.7' in n)), f'{len(near)} cases, smallest blurred share {min(v for _, b, v, _ in near if b):.4f}')
def closed_sphere(e, g, stats):
    """White sky, path traced through the closed sphere: many crossings compound any per-bounce loss. Cycles without world light sampling gives 1.000 .. 0.999 here."""
    RR = (0, .3, .5, .8, 1.); K = [('glass 1.5', dict(transmission=1)), ('glass 1.1', dict(transmission=1, ior=1.1)), ('white metal', dict(metallic=1)), ('half glass, coat', dict(transmission=.5, coatWeight=1, coatRoughness=.2))]
    w, h = 128 * len(RR), 128 * len(K); out, _ = run(e, 5, [case('principled', roughness=r, **k) for _, k in K for r in RR], w * h * 4, 1024, w, h, len(RR)); a = out.reshape(h, w, 4); a = a[..., 0] / a[..., 3]; y, x = (np.mgrid[0:128, 0:128] + .5) / 128 * 2.2 - 1.1; d = x * x + y * y < .97
    T = np.array([[a[i * 128:(i + 1) * 128, j * 128:(j + 1) * 128][d].mean() for j in range(len(RR))] for i in range(len(K))]); [print('      ', n, dict(zip(RR, t.round(4)))) for (n, _), t in zip(K, T)]; g.check('(a) closed sphere furnace, 62 bounces, 0.99 .. 1.002', T.min() > .99 and T.max() < 1.002, f'min {T.min():.4f} max {T.max():.4f}')
def fuzz(e, g, stats):
    n = 4096 * 64 * 32; tot = np.zeros(10, np.int64); mx = 0.; first = None
    for seed in (3, 11):
        out, ms = run(e, 1, [], 32, 32, seed=seed); u = out.view(np.uint32); assert u[17] == n % 2 ** 32 or u[17] > 0, 'no fuzz iterations ran'; tot += u[:10].astype(np.int64); mx = max(mx, float(out[16])); first = first or (tuple(int(x) for x in u[21:24]) if u[:10].any() else None)
    names = ('state not finite', 'eval/pdf not finite', 'negative eval/pdf', 'sample not finite', 'negative sample', 'direction not unit', 'no kind', 'wrong side of the surface', 'eval pdf differs from sample pdf', 'albedo not finite/negative')
    g.check('(e) fuzz: no NaN, Inf or negative value', tot[[0, 1, 2, 3, 4, 9]].sum() == 0, f'{2 * n / 1e6:.1f} M random closure stacks, {8 * n / 1e6:.0f} M evals and samples'); g.check('(e) fuzz: unit directions on the correct side', tot[[5, 6, 7]].sum() == 0); g.check('(e) fuzz: sample pdf equals eval pdf', tot[8] == 0)
    if tot.any(): print('      ', {k: int(v) for k, v in zip(names, tot) if v}, 'first failure seed/closure bits/error bits', first)
    stats['fuzz max throughput'] = mx
def reciprocity(e, g, stats):
    C_ = [(f'diffuse {r}', case('diffuse', roughness=r, baseColor=.8)) for r in (0, .5, 1)] + [(f'velvet {r}', case('velvet', roughness=r)) for r in (.3, 1)]
    for r in (.2, .5, 1): C_ += [(f'Ashikhmin-Shirley {r}', case('glossy', roughness=r, mode=16, anisotropic=.6)), (f'glossy {r}', case('glossy', roughness=r, mode=2)), (f'glossy aniso {r}', case('glossy', roughness=r, mode=2, anisotropic=.6, anisoRotation=.1)), (f'F82 {r}', case('f82', roughness=r, mode=2, baseColor=(1, .7, .3), specTint=.7)), (f'conductor film {r}', case('conductor', roughness=r, mode=2, baseColor=.3, specTint=3, filmNm=300)),
        *[(f'glass {i} {r}', case('glass', roughness=r, mode=2, ior=i)) for i in (1.1, 1.5, 2.4)], (f'glass film {r}', case('glass', roughness=r, mode=2, filmNm=400)), (f'glass aniso {r}', case('glass', roughness=r, mode=2, anisotropic=.5))]
    out, _ = run(e, 2, [c for _, c in C_], len(C_) * 4, 64); R = out.reshape(-1, 4); worst = R[:, 0].view(np.float32); bad = [(n, float(w), int(k)) for (n, _), w, k in zip(C_, worst, R[:, 1]) if w > 5e-3 or k < 1000]
    g.check('(d) reciprocity (lobes without view-dependent compensation)', not bad, f'{len(C_)} cases, worst relative error {worst.max():.1e}' if not bad else bad[:8])
P = lambda **k: case('principled', **{**dict(baseColor=.8, roughness=.3), **k})
gold, red = dict(baseColor=(1, .71, .29), metallic=1.), dict(baseColor=(.8, .1, .05))
def rows(): # (label, case, parameters for Blender's Principled BSDF or None)
    R = []; pr = lambda label, **k: R.append((label, P(**k), {**dict(baseColor=.8, roughness=.3), **k})); ot = lambda label, c: R.append((label, c, None)); six = (0., .2, .4, .6, .8, 1.)
    for r in six: pr(f'metal, roughness {r}', **gold | dict(roughness=r))
    for r in six: pr(f'plastic, roughness {r}', **red | dict(roughness=r))
    for m in six: pr(f'metallic {m}', **gold | dict(metallic=m))
    for r in (0., .1, .25, .45, .7, 1.): pr(f'glass, roughness {r}', baseColor=1, transmission=1, roughness=r)
    for i in (1., 1.05, 1.2, 1.33, 2., 3.): pr(f'glass ior {i}', baseColor=(.9, 1, .95), transmission=1, roughness=.05, ior=i)
    for w, r, t in ((0, .03, 1), (.5, .03, 1), (1, .03, 1), (1, .2, 1), (1, .5, 1), (1, .03, (.9, .5, .2))): pr(f'coat {w}, roughness {r}{", tint" if t != 1 else ""}', **red | dict(roughness=.6, coatWeight=w, coatRoughness=r, coatTint=t))
    for w, r in ((0, .5), (.5, .5), (1, .1), (1, .3), (1, .6), (1, 1)): pr(f'sheen {w}, roughness {r}', baseColor=(.1, .15, .4), roughness=.9, specLevel=0, sheenWeight=w, sheenRoughness=r)
    for a, o in ((0, 0), (.3, 0), (.6, 0), (.9, 0), (.9, .125), (.9, .25)): pr(f'anisotropic {a}, rotation {o}', baseColor=.9, metallic=1, roughness=.35, anisotropic=a, anisoRotation=o)
    for nm in (100, 200, 300, 400, 600, 900): pr(f'film {nm} nm on plastic', baseColor=.02, roughness=.1, filmNm=nm, filmIor=1.6, ior=1.8)
    for nm in (100, 200, 300, 400, 600, 900): pr(f'film {nm} nm on metal', baseColor=.7, metallic=1, roughness=.2, filmNm=nm, filmIor=1.5)
    for k, nm in enumerate((250, 450, 700)): pr(f'film {nm} nm on glass', baseColor=1, transmission=1, roughness=.02, filmNm=nm, filmIor=1.8)
    for r in (0., .3, .7): pr(f'thin glass, roughness {r}', baseColor=(.9, .6, .5), transmission=1, roughness=r, mode=11)
    ot('translucent', case('translucent', baseColor=.8)); ot('velvet .5', case('velvet', baseColor=.8)); ot('toon diffuse', case('toond', baseColor=.8, x=(.5, .05, 0, 0))); ot('toon glossy', case('toong', baseColor=.8, x=(.2, .05, 0, 0)))
    ot('Chiang hair, h 0.3', case('chiang', baseColor=(.6, .35, .2), roughness=.3, ior=1.55, x=(.3, .035, .3, 0))); ot('copper n/k', case('conductor', baseColor=(.27, .68, 1.32), specTint=(3.6, 2.6, 2.3), roughness=.25))
    return R
CELL, COLS = 160, 6
def image(e, g, stats, spp=1024):
    R = rows(); n = -(-len(R) // COLS); w, h = CELL * COLS, CELL * n; out, ms = run(e, 3, [c for _, c, _ in R], w * h * 4, spp, w, h, COLS); a = out.reshape(h, w, 4); a = a[..., :3] / np.maximum(a[..., 3:], 1); stats['image ms'] = ms[0]
    cells = [a[k // COLS * CELL:(k // COLS + 1) * CELL, k % COLS * CELL:(k % COLS + 1) * CELL] for k in range(len(R))]; np.save(OUT / 'bsdf_cells.npy', np.array(cells)) if OUT.mkdir(parents=True, exist_ok=True) is None else 0
    sheet(RESULTS / 'bsdf/spheres.png', [(l, c) for (l, _, _), c in zip(R, cells)], COLS, 'Analytic spheres, shaders/lib/bsdf.glsl on the GPU, procedural sky with two bright discs; path traced inside the sphere, 1024 samples.'); g.check('(f) contact sheet: finite and not empty', np.isfinite(a).all() and all(c[40:120, 40:120].mean() > 1e-3 for c in cells), str(RESULTS / 'bsdf/spheres.png'))
def environment(w=4096): # the sky of bsdf_test.comp:IMAGE as Blender equirectangular map
    y, x = np.mgrid[0:w // 2, 0:w] + .5; el, az = np.pi / 2 - y / (w // 2) * np.pi, np.pi - x / w * 2 * np.pi; d = np.stack([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)], -1).astype(np.float32); z = d[..., 2:]
    c = np.where(z > .02, np.array([.55, .6, .7]) * (1 - z) + np.array([.15, .3, .7]) * z, [.16, .13, .1]); c[d @ np.float32([-.48, -.6, .64]) > .97] = (16, 15, 14); c[d @ np.float32([.8, -.36, .48]) > .99] = (12, 7, 3); return c.astype(np.float32)
def cycles(g, spp=1024):
    """Same spheres in Cycles. Not pixel-identical by design: the mean of each sphere and the blurred image are compared."""
    import subprocess; R = rows(); d = OUT / 'bsdf_cycles'; d.mkdir(parents=True, exist_ok=True); write_exr(d / 'env.exr', environment()); (d / 'cases.json').write_text(json.dumps([c for _, _, c in R])); t = time.time()
    r = subprocess.run([os.environ['BLENDER'], '-b', '--factory-startup', '-P', str(ROOT / 'tests/lib/bsdf_cycles_ref.py'), '--', str(d / 'cases.json'), str(d / 'env.exr'), str(d / 'ref.npy'), str(CELL), str(spp)], capture_output=True, text=True)
    if 'CYCLES REFERENCE DONE' not in r.stdout: raise RuntimeError(r.stdout[-1500:] + r.stderr[-1500:])
    print([l for l in r.stdout.splitlines() if 'thin wall' in l][:1], f'{time.time() - t:.0f} s'); A, B_ = np.load(OUT / 'bsdf_cells.npy'), np.load(d / 'ref.npy'); items, bad = [], []
    y, x = (np.mgrid[0:CELL, 0:CELL] + .5) / CELL * 2.2 - 1.1; disc = x * x + y * y < .97; blur = lambda i: i.reshape(CELL // 8, 8, CELL // 8, 8, 3).mean((1, 3))
    for (l, _, c), a, b in zip(R, A, B_):
        if c is None: continue
        mean = a[disc].mean(0) / b[disc].mean(0); rel = np.abs(blur(a) - blur(b)).mean() / b[disc].mean(); items += [(f'{l} | Tambora', a), (f'Cycles | mean x{mean.mean():.3f} err {rel:.3f}', b)]; bad.append((float(np.abs(mean - 1).max()), float(rel), l))
    for lo in range(0, len(items), 72): sheet(RESULTS / f'bsdf/vs_cycles_{lo // 72}.png', items[lo:lo + 72], 12)
    bad.sort(reverse=True); print('   worst spheres (mean ratio - 1, blurred error):'); [print(f'      {m:.3f} {e:.3f} {l}') for m, e, l in bad[:14]]; g.check('mean of every sphere within 5% of Cycles', bad[0][0] < .05, f'{len(bad)} spheres, median deviation {np.median([b[0] for b in bad]):.4f}')
def main():
    g = Gate('bsdf', 14); stats = {}
    with gpu_lock():
        def gpu():
            with Engine() as e:
                g.run('integrate', lambda: integrate(e, g, g, stats)); g.run('closed sphere', lambda: closed_sphere(e, g, stats)); g.run('fuzz', lambda: fuzz(e, g, stats)); g.run('reciprocity', lambda: reciprocity(e, g, stats)); g.run('image', lambda: image(e, g, stats)); m = stats['ms']; E = stats['energy']; W = [x for x in E if x[2] == 'white']; print('furnace: highest', max(E)[0].round(4), max(E)[3], '| lowest lossless', min(x[1] for x in W).round(4), min(W, key=lambda x: x[1])[3]); print(f'GPU {m[0]:.0f} ms, test pipeline creation {m[1]:.0f} ms, tables {m[2]:.1f} ms GPU / {m[3]:.0f} ms wall')
                g.check('validation clean', e.info().validationErrors == 0)
        g.run('gpu', gpu)
    if '--cycles' in sys.argv: g.run('cycles', lambda: cycles(g))
    return g, stats
if __name__ == '__main__':
    g, s = main(); n = len(g.checks); ok = all(o for _, o, _ in g.checks) and n >= g.expect + ('--cycles' in sys.argv); print(f'{"PASS" if ok else "FAIL"}: {sum(o for _, o, _ in g.checks)} of {n} checks, {g.expect} expected'); sys.exit(0 if ok else 1)
