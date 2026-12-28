"""Light lists per tile and lighting at half resolution (tiers 1 and 2, shaders/lib/rt_tiles.glsl, rt_lowres.glsl). python tests/test_light_lists.py [part ...]
The lists change only which lights are tried, never the expected value: the mean brightness with them equals the mean without, within noise."""
import os
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from rt_scenes import *
RES = RESULTS / 'light_lists'; parts = {}
LISTS, HALF = 1 << 28, 1 << 29  # RTS_* in shaders/shared/rt_types.h
def part(f): parts[f.__name__] = f; return f
def mean(a): return float(a[..., :3].mean())

def two_rooms(e, n=240):
    """A room cut in two by a wall with a door; the camera looks into one half, most of the small lamps hang in the other."""
    s = Scene(e); room(s, front=True); q = s.mesh(*quad(1)); g = s.material(**GREY); [s.add(q, g, T(x, .2, z, (hx, hz, 1), rx=r)) for x, z, hx, hz in ((-.45, 1, .55, 1), (.8, 1, .2, 1), (.35, 1.65, .25, .35)) for r in (90, -90)]  # the wall, both faces, a door at x .1 to .6
    s.add(s.mesh(*sphere(24)), s.material(base=(.8, .8, .8), roughness=.4), T(.3, -.5, .3, .3)); rng = np.random.default_rng(5)
    for k in range(n):
        far = k % 6 != 0; p = rng.uniform((-.95, .3 if far else -.95, .05), (.95, .95 if far else .1, 1.95)); c = np.clip(np.abs(np.sin(rng.uniform(0, 6, 3))) + .1, 0, 1)
        if k % 4 == 0: s.light('rect', T(*p, rx=rng.uniform(0, 360), ry=rng.uniform(0, 360)), color=c, power=.4, size=(.05, .05))
        else: s.light('point', T(*p), color=c, power=.3, radius=.02)
    s.add(q, s.emission((1, .8, .6), 3.), T(0, .95, 1.99, (.2, .05, 1), rx=180)); s.world((0, 0, 0), 0.); s.camera((0, -.95, 1.2), (0, .5, .8), 70, 1.); return s
@part
def mean_brightness(g, e):
    """Same expected value with and without lists: tier 2 stills (accumulated frames) and tier 1, direct light only and with bounces"""
    items = []
    for nm, make, cases in (('two rooms', two_rooms, ((2, True), (2, False), (1, False))), ('many lights', many_lights, ((2, False),))):
        s = make(e)
        for tier, direct in cases:
            kw = dict(maxBounces=0) if direct else {}; a = lit(s, 128, 128, tier=tier, samples=384, clampIndirect=0, flags=2 | 4, **kw); b = lit(s, 128, 128, tier=tier, samples=384, clampIndirect=0, flags=2 | 4 | LISTS, **kw)
            c = lit(s, 128, 128, tier=tier, samples=384, clampIndirect=0, seed=9, flags=2 | 4, **kw)  # a second seed: how far two runs without lists differ
            q, noise = mean(b) / mean(a), abs(mean(c) / mean(a) - 1); what = f'{nm}, tier {tier}, {"direct only" if kw else "all bounces"}'
            g.check(f'lists keep the mean: {what}', abs(q - 1) < max(.004, 3 * noise), f'with / without {q:.4f}, two seeds without differ by {noise:.4f}')
            if kw and tier == 2: items += [(f'{nm}: without lists', a), ('with lists', b)]
    sheet(RES / 'mean.png', items, 4, 'Light lists: tier 2, direct light, 384 frames')

@part
def less_noise(g, e):
    """Where most lamps are hidden behind a wall, the lists cut the noise of direct light at the same number of frames"""
    s = two_rooms(e); kw = dict(maxBounces=0, clampIndirect=0); r = lit(s, 192, 192, tier=2, samples=2048, seed=11, **kw)
    a = lit(s, 192, 192, tier=2, samples=32, **kw); b = lit(s, 192, 192, tier=2, samples=32, flags=2 | 4 | LISTS, **kw); tm = lambda x: x[..., :3] / (x[..., :3] + .2)  # error as seen: lamps and their glare would decide a linear rms
    ea, eb = [float(np.sqrt(((tm(x) - tm(r)) ** 2).mean())) for x in (a, b)]
    g.check('lists: less noise in direct light, most lamps behind a wall', eb < .8 * ea, f'rms (tone mapped) at 32 frames without {ea:.4f}, with {eb:.4f}')
    sheet(RES / 'noise.png', [('without lists, 32 frames', a), ('with lists', b), ('2048 frames', r)], 3, 'Two rooms, direct light')

@part
def half_resolution(g, e):
    """Lighting at half resolution keeps the mean in real time; accumulated stills keep full-resolution lighting (the setting leaves them alone)"""
    for nm, make in (('cornell', cornell), ('many lights', many_lights)):
        # Extra passes request full resolution, so compare Combined only.
        s = make(e); a = still(s, 512, 128, 128, denoiser=0); b = still(s, 512, 128, 128, denoiser=0, flags=2 | 4 | HALF)
        g.check(f'stills keep full-resolution lighting: {nm}', np.array_equal(a, b), f'largest difference {np.max(np.abs(a - b)):.5g}')
        a = still(s, 64, 128, 128, tier=2, denoiser=6); b = still(s, 64, 128, 128, tier=2, denoiser=6, flags=2 | 4 | HALF)
        g.check(f'half resolution keeps the mean: {nm}, real time', abs(mean(b) / mean(a) - 1) < .02, f'{mean(b) / mean(a):.4f}')

@part
def repeatability(g, e):
    """Check tied list weights, odd extents and half-resolution lighting with reciprocal partners."""
    B.call('tbSetPassTiming', e.h, 1)
    s = many_lights(e, aspect=131 / 99, n=48)
    for bits in (LISTS, LISTS | HALF | (1 << 26) | (1 << 27)):
        def draw():
            return s.render(131, 99, tier=2, samples=8, flags=6 | bits, direct=2, maxBounces=0, seed=73)
        if bits & HALF: os.environ['TAMBORA_HALF_LIGHT'] = '1'  # the setting acts on real-time frames only; this forces it on the still
        try: a, b = draw(), draw()
        finally: os.environ.pop('TAMBORA_HALF_LIGHT', None)
        passes = s.timings()
        g.check(f'lighting passes selected ({bits})', 'light lists' in passes and
                ('half resolution light: the others' in passes) == bool(bits & HALF))
        g.check(f'repeatable light lists ({bits})', np.isfinite(a).all() and mean(a) > 0 and np.array_equal(a, b),
                f'largest difference {np.max(np.abs(a-b)):.5g}')


if __name__ == '__main__':
    todo = sys.argv[1:] or list(parts)
    checks = dict(mean_brightness=4, less_noise=1, half_resolution=4, repeatability=4)
    g = Gate('light_lists', sum(checks[n] + 1 for n in todo))
    for key in ('TAMBORA_LIGHT_LISTS', 'TAMBORA_HALF_LIGHT', 'TAMBORA_HALF_MEAN', 'TAMBORA_RESTIR', 'TAMBORA_LIST_HIDDEN', 'TAMBORA_LIST_CAP', 'TAMBORA_LIST_GLOBAL'):
        os.environ.pop(key, None)
    for n in todo:
        with gpu_lock(), Engine(validation=True) as e: g.run(n, lambda: parts[n](g, e)); g.check(f'{n}: validation clean', e.info().validationErrors == 0, e.info().validationErrors)
    sys.exit(0 if g.finish() else 1)
