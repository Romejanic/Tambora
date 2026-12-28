"""Compiled materials (src/render/matgen.cpp): the G-buffer pass of tiers 1 and 2 runs each material program as its own GLSL function in place of
the interpreter. The picture must be the interpreter's: compared here with TAMBORA_COMPILED_MATERIALS=0, allowed the difference of two equal
interpreter renders (the same rule as test_replay.py). Over the instruction budget the programs with most pixels are compiled and the rest stay
with the interpreter in another dispatch (TAMBORA_MATGEN_BUDGET forces that here), and the programs go into several shaders, a dispatch each
(TAMBORA_MATGEN_PART, the size of one, forces several here). The same holds for the other shaders that run programs on a sorted queue
(sharp and tail shade, pt_shade.comp, in tiers 1 and 2; the path tracer's shade, tier 3). Tests wait for the compile (TAMBORA_STAND_INS=0). These programs are a few
instructions each, which the renderer leaves to the interpreter: TAMBORA_MATGEN_MIN=0 compiles them anyway."""
import os, pathlib, sys, tempfile
os.environ['TAMBORA_MATGEN_MIN'] = '0'
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from scenes import Engine, Scene, gpu_lock, T, quad, box, sphere


def scene(engine):
    s = Scene(engine); u = np.linspace(0, 1, 64, dtype=np.float32); img = np.stack(np.broadcast_arrays(u[None, :], u[:, None], u[None, :] * u[:, None], np.ones((64, 64), np.float32)), -1).astype(np.float32)
    mats = [s.material(base=(.8, .8, .8)), s.material(base=(.98, .98, .98), transmission=1, roughness=0, ior=1.5), s.material(base=(.97, .97, .97), metallic=1, roughness=.02),
            s.material(base=(.9, .5, .3), sss=1, sss_radius=(1, .4, .2), sss_scale=.2), s.material(base=(.2, .3, .7), coat=1, sheen=.5, anisotropic=.6, roughness=.3),
            s.material(texture=s.image(np.ascontiguousarray(img))), s.material(base=(.3, .7, .2), alpha=.5), s.emission((1, .7, .3), 4.)]
    s.add(s.mesh(*quad(4)), mats[5]); side = s.mesh(*quad(2)); s.add(side, mats[2], T(-1.6, 0, 1.5, ry=1.57)); s.add(side, mats[0], T(1.6, 0, 1.5, ry=-1.57))
    ball = s.mesh(*sphere(24, .4))
    for k in range(9): s.add(ball, mats[k % 5], T(-1 + k % 3, -1 + k // 3, .5 + .2 * k))
    s.add(s.mesh(*quad(.8)), mats[6], T(0, .6, 1.2, rx=90)); s.add(s.mesh(*sphere(12, .15)), mats[7], T(.5, -1, 2.8)); s.add(s.mesh(*box(.3)), mats[4], T(0, 0, 2.4))
    s.world((.05, .06, .08)); s.light('rect', T(0, 0, 4), power=400, size=(1, 1)); s.light('point', T(1, -2, 3), power=100, radius=.1)
    s.camera((0, -6, 2), (0, 0, 1.2), 50, 4 / 3); return s


class Log:
    """How many shaders the library has made from material programs (its own lines, TAMBORA_SHADER_LOG)"""
    def __enter__(self): self.f = tempfile.TemporaryFile(); sys.stderr.flush(); self.was = os.dup(2); os.dup2(self.f.fileno(), 2); os.environ['TAMBORA_SHADER_LOG'] = '1'; self.at = 0; return self
    def new(self): self.f.seek(self.at); t = self.f.read().decode(errors='replace'); self.at += len(t.encode()); return sum(' programs, ' in l and ' keys, ' in l for l in t.splitlines())
    def __exit__(self, *a): os.dup2(self.was, 2); os.close(self.was); self.f.close(); os.environ.pop('TAMBORA_SHADER_LOG')


def shader_cache(check):
    """The cache on disk stays below its limit: what was not used for the longest time goes, nothing else"""
    import ctypes as C, pathlib, tempfile, time
    from tambora import binding as B
    with tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR')) as tmp:
        def start(mb):
            h = C.c_void_p(); os.environ['TAMBORA_SHADER_CACHE_MB'] = str(mb); ci = B.make('tbCreateInfo', validation=0, forceNoRayTracing=0, device=-1, cacheDir=tmp.encode()); B.call('tbCreate', C.byref(ci), C.byref(h)); B.lib().tbDestroy(h)
        was = os.environ.get('TAMBORA_SHADER_CACHE_MB'); root = pathlib.Path(tmp) / 'shaders'; start(4096); mine = next(root.iterdir()); other = root / mine.name.translate(str.maketrans('0123456789abcdef', '123456789abcdef0')); other.mkdir(); now = time.time()
        files = [(other if k % 2 else mine) / f'{k:016x}.{"spv" if k == 3 else "bin"}' for k in range(8)]; foreign = root / 'notes.bin'
        for k, f in enumerate(files): f.touch(); os.truncate(f, 64 << 20); os.utime(f, (now - 3600 * (24 - k),) * 2)
        foreign.touch(); os.truncate(foreign, 900 << 20); os.utime(foreign, (now - 1e6,) * 2); left = lambda: [k for k, f in enumerate(files) if f.exists()]
        start(600); a = left(); start(300); b = left(); os.environ.pop('TAMBORA_SHADER_CACHE_MB'); os.environ.update({} if was is None else dict(TAMBORA_SHADER_CACHE_MB=was))
        check('shader cache: below its limit nothing goes', a == list(range(8)), a); check('shader cache: above it the files longest unused go, of every driver, down to three quarters', b == [5, 6, 7], b); check('shader cache: files of others stay', foreign.exists())


def main():
    ok = True
    def check(label, good, note=''):
        nonlocal ok; print('PASS' if good else 'FAIL', label, note); ok &= bool(good)
    diff = lambda a, b: float(np.abs(a - b)[..., :3].max())
    with gpu_lock(), Engine(validation=True) as engine:
        s = scene(engine)
        def render(tier, **env):
            old = {k: os.environ.get(k) for k in env}; os.environ.update(env)
            try: a = s.render(320, 240, tier=tier, samples=16); return a, engine.info().materialsCompiled
            finally: [os.environ.pop(k) if v is None else os.environ.__setitem__(k, v) for k, v in old.items()]
        for tier in (1, 2, 3):
            a, n0 = render(tier, TAMBORA_COMPILED_MATERIALS='0'); a2, _ = render(tier, TAMBORA_COMPILED_MATERIALS='0'); again = diff(a, a2); lim = max(2 * again, 2e-4 * float(a[..., :3].max()))
            check(f'tier {tier}: interpreter only when switched off', n0 == 0, n0)
            for label, env in (('all compiled', {}), ('in parts', dict(TAMBORA_MATGEN_PART='8000')), ('over the budget: compiled and interpreter', dict(TAMBORA_MATGEN_BUDGET='2.5' if tier < 3 else '5', TAMBORA_MATGEN_PART='8000'))):
                b, n = render(tier, **env); b, n = render(tier, **env) if 'BUDGET' in str(env) else (b, n) # over the budget the first frame counts pixels per program
                check(f'tier {tier}, {label}: programs compiled', n > 0, n)
                check(f'tier {tier}, {label}: the interpreter\'s picture', diff(a, b) <= lim, f'largest difference {diff(a, b):.3g}, between two interpreter renders {again:.3g}')
            if tier == 2: check('over the budget: some programs compiled, the interpreter for the rest', 0 < n < 8 and 'G-buffer parts' in s.timings(), f"{n} of 8; {sorted(k for k in s.timings() if 'G-buffer' in k)}")
            if tier == 2: b, n = render(tier, TAMBORA_MATGEN_PART='8000'); check('in parts: all compiled, a G-buffer dispatch per part', n == 8 and 'G-buffer parts' in s.timings(), f"{n} of 8; {sorted(k for k in s.timings() if 'G-buffer' in k)}")
        # values that change from frame to frame (animated lights and colours) stay in the buffer: the second frame compiles once more, then nothing does
        for tier in (2, 3):
            s = scene(engine); lamp = s.emission((1, .7, .3), 6.); red = s.material(base=(.9, .2, .2), roughness=.4); ball = s.mesh(*sphere(24, .4)); s.add(ball, lamp, T(-.6, -1.6, 1.4, .5)); s.add(ball, red, T(.6, -1.6, 1.2)); NONE = 0xffffffff
            def film(log=None, **env):
                out, made = [], []
                for f in range(6):
                    s.replace = lamp; s.emission((1, .7, .3), 6. + 2 * f); s.replace = red; s.material(base=(.9 - .1 * f, .2 + .1 * f, .2), roughness=.4 - .05 * f); s.replace = NONE; a, n = render(tier, **env); out.append((a, n)); made.append(log.new() if log else 0)
                return out, made
            plain, _ = film(TAMBORA_COMPILED_MATERIALS='0'); again, _ = film(TAMBORA_COMPILED_MATERIALS='0'); lim = max(2 * max(diff(a, b) for (a, _), (b, _) in zip(plain, again)), 2e-4 * float(plain[-1][0][..., :3].max()))
            with Log() as log: comp, made = film(log)
            d = [diff(a, b) for (a, _), (b, _) in zip(plain, comp)]; check(f'tier {tier}, changing values: the interpreter\'s pictures', max(d) <= lim, f'{[f"{x:.2g}" for x in d]}, limit {lim:.2g}'); check(f'tier {tier}, changing values: they do change the picture', diff(plain[0][0], plain[-1][0]) > .05)
            check(f'tier {tier}, changing values: compiled in the first two frames only, and used in all', made[0] > 0 and made[1] > 0 and not any(made[2:]) and all(n > 0 for _, n in comp), f'new shaders per frame {made}, programs compiled {[n for _, n in comp]}')
        # other instructions in every frame: the interpreter after the third, until a frame has the programs of the one before
        s = scene(engine); ball = s.mesh(*sphere(12, .2)); made = []; stand = dict(TAMBORA_STAND_INS='1', TAMBORA_COMPILED_MATERIALS='1')
        with Log() as log:
            for f in range(6): s.add(ball, s.material(base=(.1 * f, .5, .5)), T(-1.5 + .5 * f, -1.8, .4)); render(2, **stand); made.append(log.new())
            render(2, **stand); calm = log.new()
        check('other programs in every frame: compiled for three frames, then not until they stay', all(made[:3]) and not any(made[3:]) and calm > 0, f'{made}, then {calm}')
        check('no validation errors', engine.info().validationErrors == 0, engine.info().validationErrors)
    shader_cache(check)
    print('GATE compiled:', 'PASS' if ok else 'FAIL'); return 0 if ok else 1


if __name__ == '__main__': sys.exit(main())
