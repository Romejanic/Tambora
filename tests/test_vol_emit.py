"""Media that neither absorb nor scatter (a volume with emission alone) cannot dim a shadow ray, so the pass that computes the
transmittance of every shadow ray is left out for scenes that hold no other medium (Scene::mediaExtinct). The picture must not change
by a single bit: the same render with the pass forced (TAMBORA_VSHADOW_ALWAYS) gives equal pixels. A scene with a medium that does
absorb keeps the pass, and so does a heterogeneous medium unless the material compiler marked its program as free of absorbing and
scattering closures: its coefficients are otherwise only known where the bake sampled them.

Tiers 1 and 2 draw all media on their own route, in stills and in real time (no medium sends them to the path tracer of tier 3): the part of the camera ray before the first surface is marched at
half resolution, every later ray gathers the glow as in tier 3. The average must be that of tier 3, in mirrors, glass and behind windows too. Media that absorb or scatter: test_volumes.py fast_tiers."""
import os, pathlib, sys
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from scenes import B, Engine, Scene, gpu_lock, T, quad, box, sphere


def build(engine, glow, haze=None, homogeneous=True, flags=0):
    s = Scene(engine); white = s.material(base=(.8, .8, .8)); red = s.material(base=(.8, .2, .2)); glass = s.material(base=(.9, .95, .9), transmission=1, roughness=0, ior=1.45)
    s.add(s.mesh(*quad(6)), white); s.add(s.mesh(*box(.6)), red, T(-1.2, .3, .6, rz=.5)); s.add(s.mesh(*sphere(24, .7)), glass, T(1.1, -.2, .7)); s.add(s.mesh(*box(.3)), white, T(.2, 1.5, .3))
    s.add(s.mesh(*box(1)), s.volume(emission=glow, homogeneous=homogeneous, flags=flags), T(0, 0, 1.5, (3, 3, 1.5)))  # the glowing box holds the whole scene, camera outside
    if haze: s.add(s.mesh(*box(1)), s.volume(absorb=haze, scatter=haze), T(-1.5, -1, 1, (.8, .8, 1)))
    s.world((.03, .03, .04)); s.light('point', T(1.5, -1.5, 2.6), power=300, radius=.15); s.light('rect', T(-2, -2, 2.8, rx=.6, ry=-.5), power=250, size=(1, 1))
    s.camera((0, -9, 4.5), (0, 0, .8), 38, 4 / 3)
    return s


def pair(s, **kw):
    out = {}
    for name in ('left out', 'forced', 'left out again'):
        if name == 'forced': os.environ['TAMBORA_VSHADOW_ALWAYS'] = '1'
        else: os.environ.pop('TAMBORA_VSHADOW_ALWAYS', None)
        out[name] = s.render(320, 240, **kw), 'volume shadows' in s.timings()
    os.environ.pop('TAMBORA_VSHADOW_ALWAYS', None); return out


def route(s, n=2): s.render(64, 48, tier=2, samples=n); return s.timings()


def room(engine, lamps):
    """A small glowing ball (one without lamps is the only light) behind a window, beside a mirror and a glass sphere; a second, weak one around the camera"""
    s = Scene(engine); white = s.material(base=(.8, .8, .8), specular=0, roughness=1); glass = s.material(base=(1, 1, 1), transmission=1, roughness=0, ior=1.45)
    s.add(s.mesh(*quad(6)), white); s.add(s.mesh(*sphere(24, .7)), glass, T(1.1, -.2, .7)); s.add(s.mesh(*quad(1)), s.material(base=(.2, .5, .9), alpha=.5), T(.1, -2, 1, (.9, .9, 1), rx=90))
    s.add(s.mesh(*quad(1)), s.material(base=(.9, .9, .9), metallic=1, roughness=0), T(-2.2, 2, 1.3, rx=70, rz=20)); s.add(s.mesh(*box(1)), s.volume(emission=(.02, .01, .04)), T(0, -5, 4, (5, 5, 4.2)))
    s.add(s.mesh(*sphere(24, 1)), s.volume(emission=(3, 1.5, .5)), T(0, 1.2, 1.2)); s.world((.03, .03, .04) if lamps else (0, 0, 0))
    if lamps: s.light('point', T(1.5, -1.5, 2.6), power=100, radius=.15)
    s.camera((0, -9, 4.5), (0, 0, .8), 38, 4 / 3); return s


def resampled(engine):
    """Tiers 1 and 2 on their own route against tier 3: mean and 16 x 16 blocks, and real-time frames that keep the glow"""
    out = [('final render with media: own route', 'resampled shading' in route(build(engine, (.5, .25, .08)), 8), '')]; kw = dict(clampDirect=0, clampIndirect=0, denoiser=0)
    for lamps in (True, False):
        r = room(engine, lamps).render(256, 192, tier=3, samples=4096, seed=5, **kw)[..., :3]; f = lambda a: a[..., :3].reshape(12, 16, 16, 16, 3).mean((1, 3))
        for tier in (1, 2):
            s = room(engine, lamps); a = s.render(256, 192, tier=tier, samples=512, **kw); own = 'resampled shading' in s.timings(); e = np.abs(f(a) - f(r)).max() / r.mean(); q = a[..., :3].mean() / r.mean()
            out.append((f'glowing ball, {"lamp" if lamps else "no other light"}: tier {tier} = tier 3 on its own route', own and abs(q - 1) < .01 and e < .1, f'own route {own}, mean {q:.4f}, largest block error {e:.3f}'))
    return out


def skin(engine):
    """Light that leaves a subsurface ball in tiers 1 and 2 starts among the media around it, as in tier 3. The ball fills most of the picture, once beside the glow and once inside it.
    These paths once started with whatever their memory held: 22 % too dark in this test, and a GPU hang with anything else (Sprite Fright at a quarter of its size, 22 Dec)."""
    out = []; kw = dict(clampDirect=0, clampIndirect=0, denoiser=0)
    for label, at, size in (('beside', (0, 0, 2.6), (1.2, 1.2, .5)), ('inside', (0, 0, 1), (3, 3, 3))):
        def ball():
            s = Scene(engine); s.add(s.mesh(*sphere(48, 1)), s.material(base=(.8, .5, .4), sss=1, sss_radius=(1, .4, .2), sss_scale=.1, specular=0, roughness=1), T(0, 0, 1)); s.add(s.mesh(*box(1)), s.volume(emission=(.4, .2, .1)), T(*at, size))
            s.world((.02, .02, .02)); s.light('point', T(2, -3, 1.5), power=60, radius=.15); s.camera((0, -5, 1.2), (0, 0, 1), 30, 4 / 3); return s
        f = lambda a: a[..., :3].reshape(6, 16, 8, 16, 3).mean((1, 3)); r = ball().render(128, 96, tier=3, samples=1024, seed=5, **kw)
        for tier in (1, 2):
            a = ball().render(128, 96, tier=tier, samples=256, **kw); e = np.abs(f(a) - f(r)).max() / r[..., :3].mean(); q = a[..., :3].mean() / r[..., :3].mean()
            out.append((f'subsurface ball {label} a glow: tier {tier} = tier 3', abs(q - 1) < .02 and e < .1, f'mean {q:.4f}, largest block error {e:.3f}'))
    return out


def realtime(engine, flags, haze=None):
    """The last of 24 one-sample frames and the passes of it"""
    s = build(engine, (.5, .25, .08), haze=haze, flags=flags)
    for k in range(24): a = s.render(256, 192, tier=2, samples=1, denoiser=1, resetHistory=int(k == 0), frameIndex=k)
    return a[..., :3], s.timings()


def live_routes(engine):
    out = []; f = lambda a: a.reshape(12, 16, 16, 16, 3).mean((1, 3))
    for label, flags, haze in (('glow', 0, None), ('absorbing', 0, (.4, .4, .4)), ('camera-only', 4096 | 8192, None)):
        a, t = realtime(engine, flags, haze); s = build(engine, (.5, .25, .08), haze=haze, flags=flags); r = s.render(256, 192, tier=3, samples=1024, denoiser=0)[..., :3]; e = np.abs(f(a) - f(r)).mean() / r.mean()
        out.append((f'real time, {label} medium: own route', 'antialiasing' in t and 'path reprojection' not in t and e < .08, f'mean {a.mean() / r.mean():.3f}, average block error {e:.3f}'))
    return out


def main():
    ok = True; checks = []
    with gpu_lock(), Engine(validation=True) as engine:
        NO_EXTINCTION = 4096  # MAT_VOLUME_NO_EXTINCTION: what the material compiler sets for programs without absorbing or scattering closures
        for label, homogeneous, flags in (('homogeneous', True, 0), ('heterogeneous', False, 0), ('heterogeneous and marked by the compiler', False, NO_EXTINCTION)):
            for tier, n in ((3, 48), (1, 8)):
                skip = homogeneous or flags
                r = pair(build(engine, (.5, .25, .08), homogeneous=homogeneous, flags=flags), tier=tier, samples=n); a, b, c = (r[k][0] for k in ('left out', 'forced', 'left out again'))
                dark = pair(build(engine, (0, 0, 0), homogeneous=homogeneous, flags=flags), tier=tier, samples=n)['left out'][0]
                checks += [(f'{label} glow, tier {tier}: the medium is in the picture', float((a[..., :3] - dark[..., :3]).mean()) > .01 and np.isfinite(a).all(), f'mean {a[..., :3].mean():.4f}, without the glow {dark[..., :3].mean():.4f}'),
                           (f'{label} glow, tier {tier}: the pass runs ' + (('only when forced' if tier == 3 else 'never: nothing here dims light') if skip else 'always (bounds of a heterogeneous medium prove nothing)'), (r['left out'][1], r['forced'][1], r['left out again'][1]) == ((False, tier == 3, False) if skip else (True, True, True)), str([r[k][1] for k in r])),
                           (f'{label} glow, tier {tier}: equal pixels with and without the pass', np.array_equal(a, b) and np.array_equal(a, c), f'largest difference {float(np.abs(a - b).max()):.3g}')]
        r = pair(build(engine, (.5, .25, .08), haze=(.4, .4, .4)), tier=3, samples=16)
        checks.append(('a scene that also holds an absorbing medium keeps the pass', r['left out'][1] and r['forced'][1], str([r[k][1] for k in r])))
        checks.append(('a medium that absorbs keeps tier 2 on its own route', 'resampled shading' in route(build(engine, (.5, .25, .08), haze=(.4, .4, .4))), '')); checks += resampled(engine) + skin(engine) + live_routes(engine)
        checks.append(('validation clean', engine.info().validationErrors == 0, ''))
    for label, good, note in checks: print('PASS' if good else 'FAIL', label, note); ok &= bool(good)
    print('GATE volume emission:', 'PASS' if ok else 'FAIL'); return 0 if ok else 1


if __name__ == '__main__': sys.exit(main())
