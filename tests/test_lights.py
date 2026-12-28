"""Light transport checks with exact answers: every way of finding a light (light sampling, BSDF rays, both) must add up to the same energy."""
import os, sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from scenes import *
def mean(a): return float(a[..., :3].mean())
def main():
    only = sys.argv[1:]; g = Gate(90 if not only else 'lights_part', 8 if not only else 1); run = g.run; g.run = lambda name, fn: run(name, fn) if not only or name in only else None  # test_lights.py portals: this part alone
    with gpu_lock(), Engine() as e:
        def plane(mat, light=None, world=0., eye=(0, 0, 6), n=512, fov=8, **kw):
            s = Scene(e); s.add(s.mesh(*quad(50)), s.material(**mat)); s.world((1, 1, 1), world)
            if light: s.light(**light)
            s.camera(eye, (0, 0, 0), fov, 1., up=(0, 1, 0)); return mean(s.render(48, 48, tier=3, samples=n, **kw))
        white = dict(base=(1, 1, 1), specular=0, roughness=1); up = T(0, 0, 9)
        def suns():
            r = {a: plane(white, dict(type='sun', M=up, power=3., angle=math.radians(a))) * math.pi / 3 for a in (.005, .012, .02, .05, .1, .53, 5, 60)}
            g.check('sun of any size: plane irradiance = strength', all(abs(v - 1) < .02 for v in r.values()), ' '.join(f'{k}:{v:.3f}' for k, v in r.items()))
        g.run('suns', suns)
        def sun_seen():
            h = math.radians(5); L = 1 / (math.pi * math.sin(h) ** 2); sun = dict(type='sun', M=up, power=1., angle=2 * h); v = plane(dict(base=(1, 1, 1), metallic=1, roughness=0), sun, n=64, fov=4) / L
            g.check('sun disk in a mirror has its full radiance', abs(v - 1) < .01, f'{v:.4f}')
            dome = dict(type='sun', M=up, power=math.pi, angle=math.pi); r = {x: plane(dict(base=(1, 1, 1), metallic=1, roughness=x), dome, maxBounces=8) for x in (0., .1, .3, .6, 1.)}
            g.check('half-sphere sun on white metal returns 1 at any roughness', all(abs(v - 1) < .025 for v in r.values()), ' '.join(f'{k}:{v:.3f}' for k, v in r.items()))
        g.run('sun_seen', sun_seen)
        def soft_lamp():
            """A lamp with soft falloff is a disk of radius R that faces the receiver, as in Cycles: from height h the floor below gets R^2 / (h^2 + R^2) of what it would get from a sky as bright,
            also where the floor lies inside the radius. It was a sphere that left everything inside it dark (a dip in the ground of Sprite Fright)."""
            for tier, n, flags in ((3, 512, 1 | 4 | 8), (3, 2048, 1 | 8), (2, 256, 1 | 4 | 8), (1, 256, 1 | 4 | 8)):
                r = {}
                for h in (.3, .8, 1.5, 4.):
                    s = Scene(e); s.add(s.mesh(*quad(50)), s.material(**white)); s.world((0, 0, 0), 0.); s.light('point', T(0, 0, h), power=400., radius=1., flags=flags, mask=126); s.camera((4, 0, 5), (0, 0, 0), 1, 1., up=(0, 1, 0)); r[h] = mean(s.render(48, 48, tier=tier, samples=n)) * (h * h + 1)
                m = sum(r.values()) / 4; g.check(f'soft lamp lights the floor as a disk, also inside its radius, tier {tier}, {"with" if flags & 4 else "without"} MIS', m > .1 and all(abs(v / m - 1) < .02 for v in r.values()), ' '.join(f'{k}:{v / max(m, 1e-9):.3f}' for k, v in r.items()))
        g.run('soft_lamp', soft_lamp)
        def bounces():
            r = {f'{k}/{b}': plane(m, world=1., maxBounces=b, diffuseBounces=b, glossyBounces=b) for k, m in (('diffuse', white), ('metal .3', dict(base=(1, 1, 1), metallic=1, roughness=.3))) for b in (0, 1, 4)}
            g.check('bounce limits do not darken directly lit surfaces', all(abs(v - 1) < .02 for v in r.values()), ' '.join(f'{k}:{v:.3f}' for k, v in r.items()))
        g.run('bounces', bounces)
        def mis():
            for nm, m in (('diffuse', white), ('glossy', dict(base=(1, 1, 1), metallic=1, roughness=.35))):
                a = dict(type='rect', M=T(0, 0, 3), power=200., size=(2, 2)); eye = (4, 0, 5); r = [plane(m, dict(a, flags=f), eye=eye, n=4096) for f in (1 | 4, 1)]
                g.check(f'area light with and without MIS agree, {nm}', abs(r[0] / r[1] - 1) < .02, f'{r[0]:.4f} {r[1]:.4f}')
            a = [plane(white, world=1., n=1024, seed=k) for k in (1, 2)]; g.check('seeds agree', abs(a[0] - a[1]) < .01, a)
        g.run('mis', mis)
        def caustics():
            r = [plane(white, world=1., flags=f, n=1024) for f in (0, 6)]; g.check('caustics switch leaves direct light alone', abs(r[0] - r[1]) < .01, r)
        def one_sided():
            """A panel that shines from its back only (Geometry node, Backfacing), as window portals do: light sampling must know it, at both orientations and under mirroring."""
            def lit(tilt, sided, tier, n, mirror=1, spatial=0):
                s = Scene(e); s.add(s.mesh(*quad(50)), s.material(**white)); head = [OPS['OP_GEOM'] | 6 << 16 | 2 << 24, 0] if sided else [OPS['OP_TEXCOORD'] | 3 << 24, NONE, 0]
                code = np.concatenate([np.array(head + [word0(OPS['OP_CL_EMISSION']), 0, 0 | 255 << 8 | 255 << 16 | 255 << 24], np.uint32), f2u([0, 0, 0, 5.]), np.array([OPS['OP_END']], np.uint32)])
                lamp = s._mat(code, 0, NONE, F_EMISSIVE | spatial, 1.5) if sided else s.material(base=(0, 0, 0), specular=0, emission=(1, 1, 1), emission_strength=5); M = T(0, 0, 3, rx=tilt); M = np.array(M, np.float32, copy=True); M[0, 0] *= mirror
                s.add(s.mesh(*quad(1)), lamp, M); s.world((0, 0, 0), 0); s.camera((4, 0, 5), (0, 0, 0), 8, 1., up=(0, 1, 0)); a = s.render(48, 48, tier=tier, samples=n); return mean(a), float(a[..., 0].std())
            for tier, n in ((3, 64), (2, 64), (1, 4)):
                ref = lit(0, False, tier, n); r = {k: lit(*k[:1], True, tier, n, *k[1:]) for k in ((0, 1), (0, 1, 256), (0, -1))}; dark = lit(180, True, tier, n)
                g.check(f'a panel with one bright side lights like a plain one, tier {tier}', ref[0] > .05 and all(abs(v[0] / ref[0] - 1) < .03 and v[1] < 1.3 * ref[1] + 1e-3 for v in r.values()), f'plain {ref[0]:.4f} +- {ref[1]:.4f}; ' + ' '.join(f'{v[0]:.4f} +- {v[1]:.4f}' for v in r.values()))
                g.check(f'its dark side does not light, tier {tier}', dark[0] < 1e-4, dark[0])
        g.run('one_sided', one_sided)
        def portals():
            """A closed room with one window, a sky, and a sun that reaches only the roof. Light portals choose better samples: the picture must not get brighter or darker, wherever a portal is, and calmer where it marks the window."""
            def room(portal, tier, n, **kw):
                s = Scene(e); w = s.material(base=(.7, .7, .7), specular=0, roughness=1); q = lambda x, z: s.mesh(np.array([[-x, -z, 0], [x, -z, 0], [x, z, 0], [-x, z, 0]], np.float32), np.array([[0, 1, 2], [0, 2, 3]]))
                for M in (T(0, 0, 0), T(0, 0, 3), T(-2, 0, 1.5, ry=90), T(2, 0, 1.5, ry=90), T(0, -2, 1.5, rx=90)): s.add(q(2, 2), w, M)
                for x, z, M in ((2, .5, T(0, 2, .5, rx=90)), (2, .5, T(0, 2, 2.5, rx=90)), (.75, .5, T(-1.25, 2, 1.5, rx=90)), (.75, .5, T(1.25, 2, 1.5, rx=90))): s.add(q(x, z), w, M)  # leaves a window of 1 by 1
                s.light('sun', T(0, 0, 9), power=20., angle=.02); s.world((1, 1, 1), 1.); s.camera((0, 1.6, 1.5), (0, -2, 1.2), 60, 1.)
                where = dict(window=T(0, 2, 1.5, rx=-90), wall=T(-1.95, 0, 1.5, ry=-90), outside=T(0, 5, 1.5, rx=90))
                for k in portal: s.light('ellipse' if k == 'round' else 'rect', where['window' if k == 'round' else k], power=0., size=(1.5, 1.5) if k == 'round' else (1, 1), flags=256)
                return s.render(256, 256, tier=tier, samples=n, clampIndirect=0, **kw)[..., :3].copy()
            sets = {'no portal': (), 'window': ('window',), 'round': ('round',), 'on the wall': ('wall',), 'faces away': ('outside',), 'window and wall': ('window', 'wall')}; r = room((), 3, 4096, seed=5); ref = float(r.mean())
            for tier, n in ((3, 384), (2, 192), (1, 192)):
                m = {k: float(room(v, tier, n, denoiser=0).mean()) / ref for k, v in sets.items()}; g.check(f'portals change no brightness, tier {tier}', ref > .01 and all(abs(v - 1) < .02 for v in m.values()), ' '.join(f'{k}: {v:.3f}' for k, v in m.items()))
            for tier in (3, 2, 1):
                d = {k: float(np.sqrt(((room(sets[k], tier, 16, denoiser=0) - r) ** 2).mean())) / ref for k in ('no portal', 'window', 'round', 'on the wall')}
                g.check(f'a portal in the window makes the room calmer, tier {tier}', d['window'] < .7 * d['no portal'] and d['round'] < .8 * d['no portal'], ' '.join(f'{k}: {v:.3f}' for k, v in d.items()))
        os.environ['TAMBORA_COMPILED_MATERIALS'] = '0'  # every room is a new scene, and tests wait 12 s for each one's compiled materials; test_compiled covers those
        g.run('portals', portals); os.environ.pop('TAMBORA_COMPILED_MATERIALS')
        g.run('caustics', caustics); g.check('validation clean', e.info().validationErrors == 0)
    return g.finish()
if __name__ == '__main__': sys.exit(0 if main() else 1)
