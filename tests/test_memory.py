"""Running out of memory gives a clear error, never a crash, and the context keeps working (gate 10)."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from scenes import *
OUTDIR = RESULTS / 'memory'
def picture(n, k=0): y, x = np.mgrid[0:n, 0:n]; c = ((x * 16 // n + y * 16 // n) & 1).astype(np.float32); t = np.array([(.9, .3, .2), (.2, .7, .3), (.2, .4, .9), (.9, .8, .3)][k % 4]); a = c[..., None] * t + (1 - c[..., None]) * .15; return (np.dstack([a, np.ones((n, n))]) * 255 + .5).astype(np.uint8)
def uvquad(s=1.): v, f = quad(s); return v, f, np.array([[0, 0], [1, 0], [1, 1], [0, 0], [1, 1], [0, 1]], np.float32)
def remove(s, meshes=(), images=()):
    for i in meshes: B.call('tbMeshRemove', s.e.h, i)
    for i in images: B.call('tbImageRemove', s.e.h, i)
class Env:
    def __init__(self, **kw): self.kw = kw
    def __enter__(self): os.environ.update({k: str(v) for k, v in self.kw.items()})
    def __exit__(self, *a): [os.environ.pop(k, None) for k in self.kw]
def build(e, ids, tex=True):
    """A scene that uses every kind of allocation; ids collects what was created so that a failed build can be cleaned up."""
    s = Scene(e); v, f, uv = uvquad(3); m = s.mesh(v, f, uv=uv); ids['meshes'].append(m); im = s.image(picture(512), srgb=1, mips=10) if tex else None; ids['images'] += [im] if tex else []; s.add(m, s.material(texture=im, base=(.5, .5, .5)))
    b = s.mesh(*sphere(24)); ids['meshes'].append(b); s.add(b, s.material(base=(.8, .8, .8), transmission=1, roughness=.1), T(-.8, 0, .8, .7)); s.add(b, s.material(base=(.9, .6, .3), metallic=1, roughness=.3), T(.9, 0, .8, .7)); s.add(b, s.material(base=(0, 0, 0), emission=(1, .8, .5), emission_strength=20), T(0, 1.6, 2, .2))
    s.world((.3, .4, .6), .4); s.light('rect', T(0, -1, 4), power=150, size=(1, 1)); s.camera((0, -5, 3), (0, 0, .4), 45, 4 / 3); return s
def attempt(e, tier, tex=True, size=(96, 72), **kw):
    ids = dict(meshes=[], images=[])
    try: return build(e, ids, tex).render(*size, tier=tier, samples=4, **kw), None
    except B.TamboraError as x: return None, x
    finally: s = Scene(e); remove(s, **{k: v for k, v in ids.items()})

def main():
    g = Gate(92, 16); OUTDIR.mkdir(parents=True, exist_ok=True); only = sys.argv[1:]
    def faults(tier, tex):
        what = f"tier {tier}, {'with' if tex else 'no'} textures"; bad, names, stat, leak = [], [], dict(errors=0, val=0), []; t0 = time.time(); kw = dict(passMask=1 | 1 << 12, noiseThreshold=.1 if tier == 3 else 0) | (dict(denoiser=12, resetHistory=1) if tier == 1 else {})
        def one(e, n, ref): # False: the render has fewer allocations than n
            e.notes()
            with Env(TAMBORA_FAIL_ALLOC=n): a, x = attempt(e, tier, tex, size=(128, 96), **kw)
            hit = [l for l in e.notes() if 'injected' in l]
            if not hit: return False
            names.append(hit[0].split("'")[1]); stat['errors'] += x is not None; say = lambda t: bad.append((n, names[-1], t))
            if x is not None and (x.code != 2 or not str(x).startswith('out of')): say(str(x)[:120])
            if x is None and not np.isfinite(a).all(): say('picture is not finite')
            a, x = attempt(e, tier, tex, **kw) # another size: the buffers of the renderer are made again every time
            if x is not None: say('next render: ' + str(x)[:120])
            elif np.abs(a - ref).max() > 1e-3 * max(ref.max(), 1): say(f'next render differs by {np.abs(a - ref).max():.3g}')
            return True
        with gpu_lock():
            with Engine() as e: # what a first render allocates
                with Env(TAMBORA_FAIL_ALLOC=0): ref, x = attempt(e, tier, tex, **kw)
                assert x is None, x; all_ = [l.split("'")[1] for l in e.notes() if l.startswith('allocation')]
            with Engine() as e:
                attempt(e, tier, tex, size=(128, 96), **kw); attempt(e, tier, tex, **kw); n = 1
                while n < 300 and one(e, n, ref): leak.append(e.info().vramAllocated); n += 1
                stat['val'] += e.info().validationErrors
            once = [(k + 1, a) for k, a in enumerate(all_) if a not in names] # made once per context: each needs a new one
            for k, a in once: # the choice of compiled materials is kept per process and budget: with another budget the context makes it, and its allocations, as the first one did
                with Env(TAMBORA_MATGEN_BUDGET=25 + k * 1e-6), Engine() as e: one(e, k, ref); stat['val'] += e.info().validationErrors
            for a in sorted(set(all_) - set(names)): # what belongs to the compiled materials comes when their thread is ready, a few allocations sooner or later than in the first run: look around that place
                for j in (0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5):
                    k = all_.index(a) + 1 + j
                    if a in names or k < 1: continue
                    with Env(TAMBORA_MATGEN_BUDGET=25 + (1000 + 20 * k + j) * 1e-6), Engine() as e: one(e, k, ref); stat['val'] += e.info().validationErrors
        missing = sorted(set(all_) - set(names)); g.check(f'{what}: every failed allocation gives an error or a picture, and the next render is right', n > 20 and not bad and not missing, f"{len(names)} points ({len(once)} in a new context), {stat['errors']} errors, {time.time() - t0:.0f} s {bad[:6]} {missing}")
        g.check(f'{what}: failures leak no GPU memory', max(leak) - leak[0] < 1 << 20, f'{leak[0] >> 10} KB at first, most {max(leak) >> 10}, last {leak[-1] >> 10}'); g.check(f'{what}: no validation errors', stat['val'] == 0, stat['val'])
        (OUTDIR / f"fault_points_t{tier}{'_tex' if tex else ''}.json").write_text(json.dumps(names))
    for t, x in ((3, 0), (0, 0), (3, 1), (1, 0)): # 1: with the filter over time
        if not only or 'faults' in only or f'faults{t}{x}' in only: g.run(f'faults {t} {x}', lambda: faults(t, x))
    def start():
        with gpu_lock():
            out = []
            for n in range(1, 40):
                with Env(TAMBORA_FAIL_ALLOC=n):
                    try: e = Engine()
                    except B.TamboraError as x: out.append(x); continue
                fired = [l for l in e.notes() if 'injected' in l]; e.close()
                if not fired: break
            g.check('failures while the context is created are reported', len(out) > 1 and all(x.code == 2 for x in out), f'{len(out)} points')
    if not only or 'start' in only: g.run('start', start)
    def limits():
        with gpu_lock(), Engine() as e:
            ref, _ = attempt(e, 3); used = e.info().vramAllocated >> 20; e.notes(); ids = dict(meshes=[], images=[])
            s = build(e, ids)
            with Env(TAMBORA_VRAM_LIMIT_MB=used + 600):
                try: s.render(16384, 16384, samples=1); m = None
                except B.TamboraError as x: m = x
            g.check('a picture that is too large says so', m is not None and m.code == 2 and '16384 x 16384' in str(m) and 'resolution' in str(m), str(m))
            with Env(TAMBORA_VRAM_LIMIT_MB=used + 600): # never the real limit: other engines share the card
                try: s.render(60000, 60000, samples=1); m = None
                except B.TamboraError as x: m = x
            g.check('a size beyond the format limit says so', m is not None and m.code == 5 and '60000 x 60000' in str(m), str(m)); a = s.render(96, 72, samples=4); g.check('render after that', np.abs(a - ref).max() < 1e-3 * ref.max(), f'{np.abs(a - ref).max():.2g}'); remove(s, **ids)
            # textures: 24 of 2048^2 with mips need about 536 MB
            def many(s): return [s.image(picture(2048, k), srgb=1, mips=12) for k in range(24)]
            def wall(s, im):
                v, f, uv = uvquad(.5); m = s.mesh(v, f, uv=uv)
                for k, i in enumerate(im): s.add(m, s.material(texture=i), T(k % 6 * 1.1 - 2.75, 0, k // 6 * 1.1 - 1.65, rx=90))
                s.world((1, 1, 1), 1.); s.camera((0, -7, 0), (0, 0, 0), 42, 6 / 4); return m
            s = Scene(e); im = many(s); m = wall(s, im); A = s.render(480, 320, samples=32); remove(s, [m], im); e.notes(); used = e.info().vramAllocated >> 20
            with Env(TAMBORA_VRAM_LIMIT_MB=used + 260):
                s = Scene(e); im = many(s); m = wall(s, im); b = s.render(480, 320, samples=32); note = e.notes(); peak = e.info().vramAllocated >> 20
            d = np.abs(A - b)[..., :3]; sheet(OUTDIR / 'textures.png', [('all textures fit', A), (f'{260} MB left: textures reduced', b), ('difference x 8', d * 8)], 3)
            g.check('textures that do not fit are reduced, with a note', peak <= used + 261 and any('reduced' in l for l in note) and d.mean() < .02 * A[..., :3].mean(), f'{peak - used} MB, {note}, mean difference {d.mean() / A[..., :3].mean():.4f}'); remove(s, [m], im)
            # a large mesh
            n = 1200; y, x = np.mgrid[0:n, 0:n].astype(np.float32) / n; v = np.stack([x * 4 - 2, y * 4 - 2, .1 * np.sin(x * 40) * np.cos(y * 40)], -1).reshape(-1, 3); i = (np.arange(n - 1)[:, None] * n + np.arange(n - 1)[None]).reshape(-1); f = np.concatenate([np.stack([i, i + 1, i + n + 1], 1), np.stack([i, i + n + 1, i + n], 1)])
            used = e.info().vramAllocated >> 20; m = None; s = Scene(e); made = []
            with Env(TAMBORA_VRAM_LIMIT_MB=used + 60):
                try: made.append(s.mesh(v, f)); s.add(made[0], s.material()); s.world(); s.camera((0, -5, 3), (0, 0, 0)); s.render(96, 72, samples=1)
                except B.TamboraError as x: m = x
            g.check('a mesh that does not fit says so', m is not None and m.code == 2, str(m)); remove(s, made)
            a, x = attempt(e, 3); g.check('render after all of it, no validation errors', x is None and np.abs(a - ref).max() < 1e-3 * ref.max() and e.info().validationErrors == 0, e.info().validationErrors)
    if not only or 'limits' in only: g.run('limits', limits)
    return g.finish()
if __name__ == '__main__': sys.exit(not main())
