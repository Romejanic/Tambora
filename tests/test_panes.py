"""Stills through panes: a partly transparent surface in front (a windscreen: some glass, mostly plain transparency) is no longer tossed for while the ray is traced, and what clear glass
mirrors gets more than its share of the rays (rt_gbuf.comp). Neither may change the brightness, both must lower the noise. The data passes still toss: their average is what they show."""
import os, pathlib, sys
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from scenes import Engine, Scene, gpu_lock, T, quad, box, sphere

OLD = dict(TAMBORA_TOSS_ALPHA='1', TAMBORA_MIRROR_LEAST='0'); W, H, DEPTH, MIST = 192, 144, 1, 8


def scene(engine, lens=0.):
    s = Scene(engine); s.add(s.mesh(*quad(6)), s.material(base=(.5, .5, .5))); q = s.mesh(*quad(.62)) # side by side: panes in one and the same plane would hide each other
    for x, c in ((-1.4, (.9, .2, .1)), (0, (.2, .8, .3)), (1.4, (.2, .3, .9))): s.add(s.mesh(*box(.35)), s.material(base=c), T(x, 1.2, .5))
    panes = (dict(alpha=.36, transmission=1, base=(1, 1, 1), roughness=0), dict(transmission=1, base=(.95, .95, .95), roughness=0), dict(alpha=.5, base=(.8, .7, .2)))
    for x, m in zip((-1.4, 0, 1.4), panes): s.add(q, s.material(**m), T(x, -.4, .9, rx=62))
    s.world((.1, .12, .15)); s.light('rect', T(0, -3, 5.5), power=900, size=(5, 1.2)); s.camera((0, -5, 1.4), (0, 0, .8), 42, W / H, **(dict(lens_radius=lens, focus=5.) if lens else {})); return s


def main():
    ok = True
    def check(label, good, note=''):
        nonlocal ok; print('PASS' if good else 'FAIL', label, note, flush=True); ok &= bool(good)
    parts = {'windscreen': np.s_[55:85, 38:60], 'clear glass': np.s_[55:85, 84:108], 'alpha': np.s_[55:85, 132:154], 'whole picture': np.s_[:, :]}
    os.environ['TAMBORA_COMPILED_MATERIALS'] = '0'
    with gpu_lock(), Engine(validation=True) as engine:
        for lens in (0., .04):
            s = scene(engine, lens); true = s.render(W, H, tier=3, samples=4096, clampIndirect=0., hasDof=int(lens > 0))[..., :3]; how = 'lens blur' if lens else 'raster'
            for tier in (2, 1):
                def pics(**env):
                    os.environ.update(env)
                    try: return np.stack([s.render(W, H, tier=tier, samples=64, seed=k, clampIndirect=0., hasDof=int(lens > 0))[..., :3] for k in range(1, 9)])
                    finally: [os.environ.pop(k, None) for k in env]
                new, old = pics(), pics(**OLD); noise = lambda p, a: float(np.sqrt(np.minimum(p, 4)[(slice(None),) + a].var(0, ddof=1).mean()))
                for n, a in parts.items():
                    m, t, o = (float(np.minimum(x, 4)[a].mean()) for x in (new.mean(0), true, old.mean(0))); lo, hi = noise(new, a), noise(old, a)
                    check(f'{how}, tier {tier}, {n}: as bright as the Reference', abs(m / t - 1) < .02 or abs(m / t - 1) < abs(o / t - 1) + .004, f'{m / t - 1:+.2%}, tossed {o / t - 1:+.2%}')
                    check(f'{how}, tier {tier}, {n}: noise', lo < hi * (.75 if n == 'windscreen' else 1.05), f'{hi:.4f} -> {lo:.4f}')
        # the data passes toss for themselves: depth of one sample, mist the average of all, both as before
        for lens in (0., .04):
            s = scene(engine, lens); out = []
            for env in ({}, OLD): os.environ.update(env); out.append(s.render(W, H, tier=2, samples=256, passes=(DEPTH, MIST), hasDof=int(lens > 0))[1]); [os.environ.pop(k, None) for k in env]
            new, old = out; a = parts['windscreen']; d, e = (np.minimum(x[DEPTH][a][..., 0], 100.) for x in out); m, n = (x[MIST][a][..., 0] for x in out); near = float(e.min()) + .6; how = 'lens blur' if lens else 'raster'
            check(f'{how}: the depth pass shows pane and background as before', abs((d < near).mean() - (e < near).mean()) < .06 and .2 < (e < near).mean() < .8, f'{(d < near).mean():.3f} of the pixels show the pane, before {(e < near).mean():.3f}')
            check(f'{how}: the mist pass averages both as before', n.std() > 0 and abs(m.mean() - n.mean()) < .01 * n.mean() and abs(m.std() / n.std() - 1) < .25, f'mean {m.mean():.4f}, before {n.mean():.4f}; scatter {m.std():.4f}, before {n.std():.4f}')
        check('no validation errors', engine.info().validationErrors == 0, engine.info().validationErrors)
    print('GATE panes:', 'PASS' if ok else 'FAIL'); return 0 if ok else 1


if __name__ == '__main__': sys.exit(main())
