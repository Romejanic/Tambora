"""Stills of tiers 1 and 2 record the passes of a frame once and run them again, several frames in one submission, let shadow rays and the next bounce overlap, and run the last bounces
of both path loops side by side, each path to its end in one pass, subsurface walks included (realtime.cpp: rtDeep, loop mode). None of it may change the picture: each is switched off here and the pixels compared.
The table of glowing triangles is kept when it comes out the same (Scene::buildLights): a changed lamp and back again must give the first picture."""
import os, pathlib, sys
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from scenes import Engine, Scene, gpu_lock, T, quad, box, sphere

OFF = ('TAMBORA_NO_REPLAY', 'TAMBORA_NO_CHAIN', 'TAMBORA_NO_BESIDE', 'TAMBORA_NO_DEEP', 'TAMBORA_NO_LOOP', 'TAMBORA_PIECE')  # the last one: 1 ms, so that every frame goes to the card in many pieces (Graph::execute)


def room(engine, smoke=False, moving=False, leaves=False, wax=False, painted=None):
    s = Scene(engine); white = s.material(base=(.8, .8, .8)); glass = s.material(base=(.98, .98, .98), transmission=1, roughness=0, ior=1.5); mirror = s.material(base=(.97, .97, .97), metallic=1, roughness=.02); glow = s.emission((1, .7, .3), 4.) if painted is None else s.painted(2., fixed=painted)
    s.add(s.mesh(*quad(4)), white); side = s.mesh(*quad(2)); s.add(side, mirror, T(-1.6, 0, 1.5, ry=1.57)); s.add(side, mirror, T(1.6, 0, 1.5, ry=-1.57))
    ball = s.mesh(*sphere(24, .4))
    for k in range(9): s.add(ball, glass, T(-1 + k % 3, -1 + k // 3, .5 + .2 * k))
    s.add(s.mesh(*box(.2)), white, T(0, 0, 2.4), M_next=T(.8, 0, 2.4, rz=1.) if moving else None); s.add(s.mesh(*sphere(12, .15)), glow, T(.5, -1, 2.8))
    if leaves: [s.add(s.mesh(*quad(.8)), s.material(base=(.3, .7, .2), alpha=a), T(x, .6, 1.2, rx=90)) for x, a in ((-.9, .5), (.9, .3))] # alpha programs in the last bounces: loop mode stops at them
    if wax: # subsurface walks at every depth, thick (many steps) and thin: loop mode walks on the spot, the passes in queues
        for k, (x, scale) in enumerate(((-1.1, .3), (0, .05), (1.1, .01))): s.add(ball, s.material(base=((.9, .5, .4), (.8, .8, .7), (.5, .8, .5))[k], sss=1, sss_radius=(1, .4, .2), sss_scale=scale, sss_aniso=.4 * (k == 1), roughness=.2), T(x, 1.2, .45))
    if smoke: s.add(s.mesh(*box(.6)), s.volume(scatter=(1, 1, 1), absorb=(.2, .2, .2)), T(0, -1, 1))
    s.world((.05, .06, .08)); s.light('rect', T(0, 0, 4), power=400, size=(1, 1)); s.light('point', T(1, -2, 3), power=100, radius=.1)
    s.camera((0, -6, 2), (0, 0, 1.2), 50, 4 / 3); return s


def main():
    ok = True
    def check(label, good, note=''):
        nonlocal ok; print('PASS' if good else 'FAIL', label, note); ok &= bool(good)
    diff = lambda a, b: float(np.abs(a - b)[..., :3].max())
    with gpu_lock(), Engine(validation=True) as engine:
        def render(s, off=(), **kw):
            for k in OFF: os.environ.pop(k, None)
            os.environ.update({k: '1' for k in off})
            try: return s.render(320, 240, samples=16, **kw)
            finally: [os.environ.pop(k, None) for k in OFF]
        for name, what, kw in (('glass between mirrors', {}, dict(maxBounces=40, transmissionBounces=40, glossyBounces=40)), ('glass, mirrors and leaves', dict(leaves=True), dict(maxBounces=40, transmissionBounces=40, glossyBounces=40)), ('glass, mirrors, leaves and wax', dict(leaves=True, wax=True), dict(maxBounces=40, transmissionBounces=40, glossyBounces=40, diffuseBounces=40)), ('motion blur', dict(moving=True), {}), ('motion blur and smoke', dict(moving=True, smoke=True), {}), ('light passes', {}, dict(passes=(9, 10, 12, 13))), ('light painted by nodes', dict(painted=True), {}), ('light painted by nodes, motion blur', dict(painted=True, moving=True), {})):
            s = room(engine, **what); get = lambda **k: (lambda r: r[0] if isinstance(r, tuple) else r)(render(s, **k, **kw))
            for tier in (1, 2):
                a = get(tier=tier); names = set(s.timings()); lit = float(a[..., :3].mean()); check(f'{name}, tier {tier}: lit', lit > .01, f'mean {lit:.4f}')
                if name.startswith('glass'): check(f'{name}, tier {tier}: the last bounces run side by side', any(n.startswith('tail loop + sharp loop') for n in names), sorted(n for n in names if 'loop' in n))  # (the light candidates of the next sample may run beside them)
                b = get(tier=tier); again = diff(a, b)
                for k in OFF: c = get(tier=tier, off=(k,)); check(f'{name}, tier {tier}: the same with {k}', diff(a, c) <= max(2 * again, 2e-4 * float(a[..., :3].max())), f'largest difference {diff(a, c):.3g}, between two equal renders {again:.3g}')
        for tier in (1, 2):  # a light point that looks the same from everywhere is worked out once and its neighbours read it
            a, b, c = (render(room(engine, painted=p), tier=tier) for p in (True, True, False)); check(f'tier {tier}: painted light worked out once or by every reader', diff(a, c) <= max(2 * diff(a, b), 2e-4 * float(a.max())), f'{diff(a, c):.3g}, between two equal renders {diff(a, b):.3g}')
        s = room(engine); a = render(s, tier=2); s.lights.clear(); s.light('rect', T(0, 0, 4), power=50, size=(1, 1)); s.light('point', T(1, -2, 3), power=100, radius=.1); b = render(s, tier=2)
        s.lights.clear(); s.light('rect', T(0, 0, 4), power=400, size=(1, 1)); s.light('point', T(1, -2, 3), power=100, radius=.1); c = render(s, tier=2)
        check('a lamp changed and changed back', diff(a, c) <= 2e-4 * float(a.max()) and diff(a, b) > .05, f'{diff(a, c):.3g}, changed {diff(a, b):.3g}')
        check('no validation errors', engine.info().validationErrors == 0, engine.info().validationErrors)
    print('GATE replay:', 'PASS' if ok else 'FAIL'); return 0 if ok else 1


if __name__ == '__main__': sys.exit(main())
