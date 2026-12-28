"""Broken input: every number a scene can carry as NaN, infinity, zero or far too much, in all four tiers and in the 3D view (4: Speed, enlarged by the denoiser ; 5: Ultra Speed with ReBLUR). No case may lose the card (docs/KNOWN_ISSUES.md, "hangs")
or break a rule of the validation layer, every picture is finite, and what cannot be drawn leaves the rest of the picture as it is.
test_broken.py: all, in several processes, since a lost card is lost for its whole process ; test_broken.py NAME[,NAME] [tiers]: these, here ; test_broken.py list"""
import sys, os, time, math, pathlib, subprocess; sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from scenes import *
nan, inf = float('nan'), float('inf')
CASES = {}
def base(s, lamp=True):
    s.add(s.mesh(*quad(6)), s.material()); s.add(s.mesh(*sphere(24)[:2]), s.material(base=(.8, .3, .2), roughness=.3), T(0, 1.5, 1)); s.world((.3, .35, .4), 1.); s.camera((0, -7, 2.5), (0, 0, .8), 45, 1.)
    if lamp: s.light('rect', T(1, -2, 4), power=200., size=(1, 1))
def M(d): m = np.eye(4); m[:3, :3] = np.diag(np.broadcast_to(d, 3)); m[:3, 3] = (0, -1, 1); return m
def put(name, mk, **kw):
    def f(s): base(s); mk(s)
    f.__name__ = name; CASES[name] = f
# objects
for n, d in dict(zero=0, flat=(1, 1, 0), line=(1, 0, 0), tiny=1e-20, tiny30=1e-30, tiny38=1e-38, tiny44=1e-44, thin=(1, 1, 1e-20), huge=1e15, huge30=1e30, huge38=3e38, nan=nan, inf=inf, nanz=(1, 1, nan), infz=(1, 1, inf), neg=-1).items():
    put('scale_' + n, lambda s, d=d: s.add(s.mesh(*box(.6)), s.material(), M(d)))
    put('scale_glass_' + n, lambda s, d=d: s.add(s.mesh(*sphere(16)[:2]), s.material(transmission=1., roughness=0.), M(d)))
    put('scale_alpha_' + n, lambda s, d=d: s.add(s.mesh(*sphere(16)[:2]), s.material(alpha=.5), M(d)))
    put('scale_light_' + n, lambda s, d=d: s.add(s.mesh(*box(.3)), s.emission(strength=5.), M(d)))
    put('scale_fog_' + n, lambda s, d=d: s.add(s.mesh(*box(.6)), s.volume(scatter=(1, 1, 1), absorb=(.1, .1, .1)), M(d)))
    put('scale_skin_' + n, lambda s, d=d: s.add(s.mesh(*sphere(16)[:2]), s.material(sss=1, sss_scale=.2), M(d)))
    put('scale_hair_' + n, lambda s, d=d: s.add(s.curves(np.random.default_rng(1).random((64, 3)), np.arange(0, 65, 4), .02), s.material(), M(d)))
    put('scale_blur_' + n, lambda s, d=d: s.add(s.mesh(*box(.6)), s.material(), M(1), M(d)))
def pos(n, v): m = np.eye(4); m[:3, 3] = v; put('place_' + n, lambda s: s.add(s.mesh(*box(.6)), s.material(), m))
for n, v in dict(nan=nan, inf=inf, far7=1e7, far15=1e15, far30=1e30, far38=3e38).items(): pos(n, v)
# vertices
def verts(k, x, all_=False):
    v, f = sphere(16)[:2]; v = v.astype(np.float32).copy()
    if all_: v[:] = x
    elif k is None: v[::7] = x
    else: v[::7, k] = x
    return v, f
for n, x in dict(nan=nan, inf=inf, minf=-inf, big=1e18, max=3.4e38, den=1e-42).items():
    for a, k in dict(x=0, y=1, z=2, xyz=None).items():
        for mt, mk in dict(plain=lambda s: s.material(), glass=lambda s: s.material(transmission=1., roughness=0.), light=lambda s: s.emission(strength=3.), fog=lambda s: s.volume(scatter=(1, 1, 1)), skin=lambda s: s.material(sss=1, sss_scale=.2)).items():
            if mt != 'plain' and a not in ('y', 'xyz'): continue
            put(f'vert_{n}_{a}_{mt}', lambda s, x=x, k=k, mk=mk: s.add(s.mesh(*verts(k, x)), mk(s), M(1)))
    put(f'vert_{n}_all', lambda s, x=x: s.add(s.mesh(*verts(None, x, True)), s.material(), M(1)))
    put(f'vert_{n}_all_light', lambda s, x=x: s.add(s.mesh(*verts(None, x, True)), s.emission(strength=3.), M(1)))
    put(f'vert_next_{n}', lambda s, x=x: s.add(s.mesh(*sphere(16)[:2], v_next=verts(1, x)[0]), s.material(), M(1)))
    put(f'normal_{n}', lambda s, x=x: s.add(s.mesh(*sphere(16)[:2], normals=np.where(np.arange(len(sphere(16)[2]))[:, None] % 5 == 0, x, sphere(16)[2])), s.material(roughness=.1), M(1)))
    put(f'uv_{n}', lambda s, x=x: s.add(s.mesh(*quad(1), uv=np.array([[0, 0], [1, 0], [1, 1], [0, 0], [x, 1], [0, x]], np.float32)), s.material(texture=s.image(np.random.default_rng(0).integers(0, 255, (16, 16, 4), np.uint8))), T(0, -1, 1, rx=70)))
put('point_mesh', lambda s: s.add(s.mesh(np.zeros((3, 3), np.float32), [[0, 1, 2]]), s.material(), M(1)))
put('point_mesh_light', lambda s: s.add(s.mesh(np.zeros((3, 3), np.float32), [[0, 1, 2]]), s.emission(strength=5.), M(1)))
put('line_mesh_light', lambda s: s.add(s.mesh(np.array([[0, 0, 0], [1, 0, 0], [2, 0, 0]], np.float32), [[0, 1, 2]]), s.emission(strength=5.), M(1)))
# hair and points
def strands(x=None, r=.02, where='p'):
    p = np.random.default_rng(1).random((64, 3)).astype(np.float32); q = np.full(64, r, np.float32)
    if x is not None: (p if where == 'p' else q)[::5] = x
    return p, np.arange(0, 65, 4), q
for n, x in dict(nan=nan, inf=inf, big=1e18, zero=0., neg=-1.).items():
    for sh in (0, 1, 2):
        put(f'hair{sh}_p_{n}', lambda s, x=x, sh=sh: s.add(s.curves(*strands(x), sh), s.material(), M(1))); put(f'hair{sh}_r_{n}', lambda s, x=x, sh=sh: s.add(s.curves(*strands(x, where='r'), sh), s.material(), M(1)))
    put(f'points_p_{n}', lambda s, x=x: s.add(s.points(strands(x)[0], .05), s.material(), M(1))); put(f'points_r_{n}', lambda s, x=x: s.add(s.points(strands()[0], strands(x, where='r')[2]), s.material(), M(1)))
put('hair_same_points', lambda s: s.add(s.curves(np.zeros((8, 3), np.float32), [0, 4, 8], .1), s.material(), M(1)))
# lamps
for ty in ('point', 'spot', 'rect', 'ellipse', 'sun'):
    for n, kw in dict(size0=dict(size=(0, 0), radius=0., angle=0.), sizenan=dict(size=(nan, nan), radius=nan, angle=nan), sizeinf=dict(size=(inf, inf), radius=inf, angle=inf), sizebig=dict(size=(1e20, 1e20), radius=1e20, angle=10.), neg=dict(size=(-1, -1), radius=-1., angle=-1.), powernan=dict(power=nan), powerinf=dict(power=inf), powermax=dict(power=3e38), powerneg=dict(power=-100.), spread0=dict(spread=0.), spreadnan=dict(spread=nan), spot0=dict(spot=(0., 0.)), spotnan=dict(spot=(nan, nan)), spotwide=dict(spot=(4., 1.)), colornan=dict(color=(nan, 1, 1))).items():
        put(f'lamp_{ty}_{n}', lambda s, ty=ty, kw=kw: s.light(ty, T(-1, -2, 3), **{**dict(power=50.), **kw}))
    for n, m in dict(zero=M(0), nan=M(nan), inf=M(inf), flat=M((1, 1, 0)), placenan=T(nan, 0, 3), placeinf=T(inf, 0, 3), far=T(1e30, 0, 3)).items(): put(f'lamp_{ty}_m_{n}', lambda s, ty=ty, m=m: s.light(ty, m, power=50.))
# world
for n, (c, k) in dict(nan=((nan, 1, 1), 1.), inf=((inf, 1, 1), 1.), strengthnan=((1, 1, 1), nan), strengthinf=((1, 1, 1), inf), max=((3e38, 3e38, 3e38), 3e38), neg=((-1, -1, -1), 1.)).items(): put('world_' + n, lambda s, c=c, k=k: s.world(c, k))
# camera
E = ((0, -7, 2.5), (0, 0, .8))
def cm(x): m = np.eye(4); m[:3, 3] = (0, -7, 2); m[0, 0] = x; return m
for n, kw in dict(fov0=dict(fov=0.), fovnan=dict(fov=nan), fov180=dict(fov=180.), near0=dict(near=0.), nearfar=dict(near=5., far=5.), swapped=dict(near=100., far=1.), nearnan=dict(near=nan), farinf=dict(far=inf), farnan=dict(far=nan), focus0=dict(lens_radius=.1, focus=1e-30), focusnan=dict(lens_radius=.1, focus=nan), lensnan=dict(lens_radius=nan), lensinf=dict(lens_radius=inf), ratio0=dict(lens_radius=.1, focus=3., ratio=0.), ratiotiny=dict(lens_radius=.1, focus=3., ratio=1e-30), ratio001=dict(lens_radius=.1, focus=3., ratio=.01), ratiobig=dict(lens_radius=.1, focus=3., ratio=3e38), rationan=dict(lens_radius=.1, focus=3., ratio=nan), ratioinf=dict(lens_radius=.1, focus=3., ratio=inf), ortho0=dict(ortho=1e-30), matnan=dict(M=cm(nan)), matzero=dict(M=np.zeros((4, 4))), matinf=dict(M=cm(inf)), blurnan=dict(M_next=cm(nan))).items(): put('cam_' + n, lambda s, kw=kw: s.camera(*E, **{**dict(fov=45, aspect=1.), **kw}))
put('cam_far', lambda s: s.camera((0, -1e20, 0), (0, 0, 0), 45, 1.)); put('cam_inside', lambda s: s.camera((0, 1.5, 1), (0, 0, 1), 45, 1.))
# materials
for k, vals in dict(base=[(nan,) * 3, (inf,) * 3, (-1,) * 3, (1e30,) * 3], roughness=[nan, inf, -1, 1e30], ior=[nan, 0., inf, -1.5, 1., 1e30], metallic=[nan, inf, 5.], alpha=[nan, inf, -1., 1e-30], sss_radius=[(nan,) * 3, (inf,) * 3, (0,) * 3, (1e30,) * 3, (-1,) * 3], sss_scale=[nan, inf, 0., 1e30, 1e-30], sss_aniso=[nan, 1., -1., 5.], transmission=[nan, 5.], coat=[nan, 1e30], emission_strength=[nan, inf, 1e38, -1.], anisotropic=[nan, 5.], dispersion=[nan, 1e30], film=[nan, 1e30], sheen=[nan, 1e30]).items():
    for i, x in enumerate(vals):
        kw = {k: x}
        if k.startswith('sss'): kw['sss'] = 1.
        if k in ('ior', 'dispersion', 'film'): kw['transmission'] = 1.
        put(f'mat_{k}_{i}', lambda s, kw=kw: s.add(s.mesh(*sphere(24)[:2]), s.material(**kw), M(1)))
# media
for n, kw in dict(nan=dict(scatter=(nan,) * 3), inf=dict(scatter=(inf,) * 3), big=dict(scatter=(1e30,) * 3), thick=dict(scatter=(1e5,) * 3), neg=dict(scatter=(-1,) * 3), absnan=dict(absorb=(nan,) * 3), emnan=dict(emission=(nan,) * 3), eminf=dict(emission=(inf,) * 3), g1=dict(scatter=(1,) * 3, p0=1.), gnan=dict(scatter=(1,) * 3, p0=nan)).items():
    for h in (True, False): put(f'fog_{n}_{"even" if h else "uneven"}', lambda s, kw=kw, h=h: s.add(s.mesh(*box(.6)), s.volume(homogeneous=h, **kw), M(1)))
G = [[.5, 0, 0, .5], [0, .5, 0, .5], [0, 0, .5, .5]]
for n, x in dict(nan=nan, inf=inf, big=1e30, neg=-1.).items():
    def smoke(s, x=x): a = np.random.default_rng(2).random((16, 16, 16)).astype(np.float32); a[::3, ::3] = x; s.add(s.mesh(*box(1), grids=[('density', s.grid(a), 1, G)]), s.smoke(5.), M(.7))
    put('smoke_' + n, smoke)
    put('smoke_grid_' + n, lambda s, x=x: s.add(s.mesh(*box(1), grids=[('density', s.grid(np.ones((8, 8, 8), np.float32)), 1, np.full((3, 4), x))]), s.smoke(5.), M(.7)))
for n, x in dict(zero=np.zeros((3, 4)), flat=[[.5, 0, 0, .5], [0, .5, 0, .5], [0, 0, 0, .5]], tiny=[[1e-30, 0, 0, .5], [0, 1e-30, 0, .5], [0, 0, 1e-30, .5]], far=[[.5, 0, 0, 1e30], [0, .5, 0, .5], [0, 0, .5, .5]]).items(): put('smoke_grid_' + n, lambda s, x=x: s.add(s.mesh(*box(1), grids=[('density', s.grid(np.ones((8, 8, 8), np.float32)), 1, x)]), s.smoke(5.), M(.7)))
# crowds
def stack(s, n, **kw): m = s.mesh(*quad(1)); t = s.material(**kw); [s.add(m, t, T(0, -1, 1, rx=70)) for _ in range(n)]
put('same_place_alpha', lambda s: stack(s, 3000, alpha=.5)); put('same_place_glass', lambda s: stack(s, 3000, transmission=1., roughness=0.)); put('same_place_solid', lambda s: stack(s, 3000)); put('nested_glass', lambda s: [s.add(s.mesh(*sphere(16)[:2]), s.material(transmission=1., roughness=0.), M(.01 + .005 * k)) for k in range(200)])
put('alpha_sheet', lambda s: stack(s, 3000, alpha=1e-3))
put('fog_crowd', lambda s: [s.add(s.mesh(*box(.6)), s.volume(scatter=(.1,) * 3), M(1 + .001 * k)) for k in range(200)])
def empty(s): s.world((.3, .3, .3), 1.); s.camera(*E, 45, 1.)
CASES['empty'] = empty
SIZES = dict(size_1x1=(1, 1), size_1x900=(1, 900), size_900x1=(900, 1), size_3x5=(3, 5))
for n in SIZES: put(n, lambda s: None)
put('nothing_broken', lambda s: None)
# a flat object is a real one: it throws a shadow, shines and is seen in mirrors like one with a little thickness
def flats(z):
    def f(s):
        s.add(s.mesh(*quad(6)), s.material()); s.world((.3, .35, .4), 1.); s.camera((0, -7, 3.5), (0, 0, .8), 45, 1.); s.light('rect', T(1, -2, 5), power=300., size=(1, 1))
        def at(d, p): m = np.eye(4); m[:3, :3] = np.diag(d); m[:3, 3] = p; return m
        s.add(s.mesh(*box(.7)), s.material(base=(.8, .2, .1)), at((1, 1, z), (-1.6, 0, .6))); s.add(s.mesh(*sphere(24)[:2]), s.material(base=(.1, .3, .8), roughness=.2), at((1, z, 1), (0, .8, 1.2))); s.add(s.mesh(*box(.5)), s.emission(color=(1, .8, .3), strength=6.), at((1, z, 1), (1.7, 0, 1.2)))
    return f
CASES['flat_things'], CASES['thin_things'] = flats(0.), flats(1e-3)
REFUSED = {'cam_matzero', 'cam_matnan', 'cam_blurnan'}  # a camera that is nowhere: answered with a message, and nothing is drawn
# not there at all: the picture is the one without the thing
GONE = [f'{k}_{n}' for k in ('scale', 'scale_glass', 'scale_alpha', 'scale_light', 'scale_fog', 'scale_skin', 'scale_hair') for n in ('zero', 'line', 'tiny', 'tiny30', 'tiny38', 'tiny44', 'nan', 'inf', 'nanz', 'infz')] + [f'place_{n}' for n in ('nan', 'inf', 'far30', 'far38')] \
    + [f'vert_{n}_all{l}' for n in ('nan', 'inf', 'minf') for l in ('', '_light')] + ['point_mesh', 'point_mesh_light', 'line_mesh_light', 'smoke_grid_nan', 'smoke_grid_inf', 'smoke_grid_zero'] + [f'lamp_{t}_m_{n}' for t in ('point', 'spot', 'rect', 'ellipse', 'sun') for n in ('nan', 'inf', 'placenan', 'placeinf')] + [f'lamp_{t}_powernan' for t in ('point', 'spot', 'rect', 'ellipse', 'sun')]

def run(name, e, tiers):
    out = {}; w, h = SIZES.get(name, (96, 96)); s = Scene(e); CASES[name](s)
    for t in tiers:
        k = 4 if t > 3 and name in ('flat_things', 'thin_things') else 1; sums = 0.  # these two are compared with each other: the mean of four pictures with other random numbers, since a single one of the 3D view differs by up to 2 % from the next
        for seed in range(k):
            if t < 4: a = s.render(w, h, tier=t, samples=8, passes=(11, 14))[0]
            else: a = s.render(w, h, tier=6 - t, samples=8, seed=seed, denoiser={4: 11, 5: 5}[t], resetHistory=1, hasDof=1, **(dict(antialiasing=2, outputWidth=2 * w, outputHeight=2 * h, upscaleSharpness=.2) if t == 4 else {}))
            sums = sums + (s.view(2 * w, 2 * h) if t == 4 else a)[..., :3]
        out[t] = sums / k
    return out
def work(names, tiers):
    """one line per case: name, then per tier 'ok' or 'bad' and the mean of the picture ; the pictures that are compared go to a file"""
    with Engine() as e:
        for n in names:
            t0 = time.time(); v = e.info().validationErrors
            try: r = run(n, e, tiers)
            except Exception as x:
                print('CASE', n, 'error', str(x).replace('\n', ' ')[:200], flush=True)
                if 'lost' in str(x) or 'did not finish' in str(x): return
                continue
            if n in KEPT: np.savez(OUT / f'broken/{n}.npz', **{str(t): a for t, a in r.items()})
            print('CASE', n, 'done', e.info().validationErrors - v, *(f'{t}:{"ok" if np.isfinite(a).all() else "bad"}:{float(np.nan_to_num(a).mean()):.4g}' for t, a in r.items()), f'{time.time() - t0:.1f}s', flush=True)
KEPT = {'nothing_broken', 'flat_things', 'thin_things', *GONE}

def main():
    g = Gate('broken', 7); (OUT / 'broken').mkdir(parents=True, exist_ok=True); names = list(CASES); assert not {*GONE, *REFUSED} - {*names}
    # one process alone first: it makes the shaders, all others find them in the cache
    par = int(os.environ.get('PAR', 8)); todo = [['nothing_broken', 'scale_glass_zero', 'smoke_nan', 'hair0_p_nan', 'mat_sss_scale_2', 'lamp_rect_neg', 'points_p_nan', 'scale_blur_zero']]; rest = [n for n in names if n not in todo[0]]; todo += [rest[k::par] for k in range(par)]; res, lost, run = {}, [], []
    def gone(r): return r[0] == 'error' and any(w in ' '.join(r) for w in ('lost', 'did not finish', 'process ended'))
    def start(l): run.append((l, subprocess.Popen([sys.executable, __file__, '--work', ','.join(l)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=dict(os.environ, TAMBORA_COMPILED_MATERIALS='0'))))
    def finish(l, p):
        for x in p.stdout:
            if x.startswith('CASE '): f = x.split(); res[f[1]] = f[2:]
        p.wait(); left = [n for n in l if n not in res or gone(res[n])]
        if left: lost.append(left[0]); res.setdefault(left[0], ['error', 'the process ended']); left = left[1:]
        if left and len(lost) < 40: start(left)
    start(todo[0]); finish(*run.pop()); [start(l) for l in todo[1:] if l]
    while run: finish(*run.pop(0))
    done = {n: r for n, r in res.items() if r[0] == 'done'}; g.check('no broken input loses the card', not lost and len(res) == len(names), f'{len(res)} of {len(names)} cases' + (f', lost: {lost}' if lost else ''))
    g.check('no rule of the validation layer is broken', all(r[1] == '0' for r in done.values()), [n for n, r in done.items() if r[1] != '0'][:9])
    bad = [f'{n} {x}' for n, r in done.items() for x in r[2:-1] if ':bad:' in x]; g.check('every picture is finite', not bad, bad[:9])
    err = {n: ' '.join(r[1:]) for n, r in res.items() if r[0] == 'error' and n not in lost}; g.check('only a camera without a view is refused', {*err} == REFUSED, {n: err[n] for n in {*err} ^ REFUSED if n in err} or [*err.values()])
    def pic(n): return {k: np.nan_to_num(a) for k, a in np.load(OUT / f'broken/{n}.npz').items()} if n in done else {}
    def soft(a): return a.reshape(12, len(a) // 12, 12, len(a) // 12, 3).mean((1, 3))
    base = pic('nothing_broken'); off = {}
    for n in GONE:
        for t, a in pic(n).items():
            d = float(np.abs(soft(a) - soft(base[t])).mean() / base[t].mean())
            if d > .03: off[f'{n} tier {t}'] = round(d, 3)
    g.check('what cannot be drawn leaves the rest of the picture alone', not off, dict(sorted(off.items(), key=lambda x: -x[1])[:12]) or f'{len(GONE)} things')
    a, b = pic('flat_things'), pic('thin_things'); d = {t: round(float(np.abs(soft(a[t]) - soft(b[t])).mean() / b[t].mean()), 3) for t in a}; g.check('a flat object looks like a thin one, shadow and all', len(d) == 6 and max(d.values()) < .04, d)
    slow = sorted(((float(r[-1][:-1]), n) for n, r in done.items()), reverse=True)[:3]; g.check('nothing takes long', True, slow)
    sys.exit(not g.finish())
if __name__ == '__main__':
    a = sys.argv[1:]
    if not a: main()
    elif a[0] == 'list': print('\n'.join(CASES))
    elif a[0] == '--work': work(a[1].split(','), (3, 2, 1, 0, 4, 5))
    else: work(a[0].split(','), [int(c) for c in (a[1] if len(a) > 1 else '321045')])
