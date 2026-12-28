"""Shadow views of tier 0 draw only what can reach them (instances: tier0.cpp, tileRuns; triangle clusters and strand runs: shadows.cpp,
with receivers and occlusion). The picture must not change: the same scene with culling switched off (TAMBORA_NO_CULL) gives the same
pixels, in a still and in real-time frames where an object and a light move between frames.
The camera's view draws only the triangles that can be seen (camcull.cpp, from TAMBORA_CAM_CULL triangles on): the same comparison for real-time
frames with a camera that moves past walls, with moving and deforming objects, in a flat projection, with motion blur and in every kind of render."""
import os, pathlib, sys
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from scenes import B, Engine, Scene, gpu_lock, T, quad, box, sphere


def build(engine):
    s = Scene(engine); rng = np.random.default_rng(7)
    white = s.material(base=(.8, .8, .8)); red = s.material(base=(.8, .2, .2)); glass = s.material(base=(.6, .9, .7), transmission=1, roughness=0, ior=1.45); cut = s.material(base=(.9, .9, .9), alpha=.5)
    s.add(s.mesh(*quad(12)), white)
    cube, ball = s.mesh(*box(.25)), s.mesh(*sphere(16, .3))
    for k in range(160):  # instances all around the lights, most of them outside any single view
        x, y = rng.uniform(-10, 10, 2); s.add(cube if k % 2 else ball, (white, red, glass, cut)[k % 4], T(x, y, rng.uniform(.3, 3), rz=rng.uniform(0, 3)))
    s.add(cube, red, T(0, 0, 1), M_next=T(1.5, 0, 1, rz=1.))  # a moving one
    v, f, _ = sphere(12, .4); s.add(s.mesh(v + (0, 0, 0), f, v_next=v * (1.6, .7, 1.2) + (5, 0, .3)), white, T(-1.5, 1, 1.4))  # a deforming one, through several views of the point light
    s.mover = s.add(cube, white, T(1.2, 1.4, 1.4))  # moved between real-time frames, near the point light
    pts = np.array([[x, y, z] for x, y in rng.uniform(-6, 6, (40, 2)) for z in (0, .5, 1, 1.5)], np.float32)
    s.add(s.curves(pts, np.arange(0, len(pts) + 1, 4), np.full(len(pts), .03, np.float32)), white)
    s.world((.02, .02, .03))
    s.light('point', T(1, 2, 2.5), power=600, radius=.2); s.light('spot', T(-4, -3, 5), power=900, radius=.1, spread=1.0, spot=(.9, .2)); s.light('sun', T(0, 0, 10, rx=.5, ry=.3), power=1.5); s.light('rect', T(5, -5, 4, rx=.4), power=500, size=(1.5, 1))
    s.camera((0, -16, 9), (0, 0, .8), 50, 4 / 3)
    return s


def camera_view():
    ok = True; from rt_scenes import live
    def rooms(engine):  # walls that hide most of what is there, and openings to see some of it
        s = build(engine); wall = s.material(base=(.7, .7, .6)); net = s.material(base=(.3, .7, .3), alpha=.6); b = s.mesh(*box(.5)); fine = s.mesh(*sphere(220, .5))  # a sphere of triangles smaller than a pixel
        for k in range(7): s.add(b, wall, T(-9 + 3 * k, -4 + (k % 2) * 3, 1) @ np.diag([2.2, .2, 3., 1.]))
        for k in range(12): s.add(fine, (wall, net)[k % 4 == 3], T(-6 + k, 1 + k % 3, 1.2))
        return s
    def eye(s, k, **kw): s.camera((-5 + .7 * k, -13 + .5 * k, 3.5 - .2 * k), (.2 * k, 0, .9), 50, 4 / 3, **kw)
    def frames(s, tier, **kw):  # the camera, an object and its instance move
        def each(k): eye(s, k, **kw); t = s.inst[s.mover]; t.matrix[:] = t.matrixNext[:] = t.matrixPrev[:] = T(1.2 - .5 * k, -3 + .2 * k, 1.4, rz=20 * k)[:3].ravel().tolist()
        each(0); return np.stack([f[..., :3] for f in live(s, 10, 320, 240, tier, seed=1, denoiser=5, each=each)])
    cases = {'moving camera, Quality': lambda s: frames(s, 2), 'moving camera, Speed': lambda s: frames(s, 1), 'flat projection': lambda s: frames(s, 2, ortho=9.), 'near plane through the scene': lambda s: frames(s, 2, near=9.),
             'final render': lambda s: (eye(s, 3), s.render(320, 240, tier=2, samples=16))[1][..., :3], 'reference with motion blur': lambda s: (eye(s, 0), s.render(320, 240, tier=3, samples=16, flags=2 | 4 | 128))[1][..., :3], 'raster tier': lambda s: (eye(s, 0), s.render(320, 240, tier=0, samples=16))[1][..., :3]}
    for name, run in cases.items():
        out = []
        for env in ('TAMBORA_CAM_CULL', 'TAMBORA_NO_CULL', 'TAMBORA_NO_CULL'):  # a new engine for each: real-time frames go on with the random numbers of those before
            os.environ[env] = '1'
            with Engine(validation=True) as engine: s = rooms(engine); out.append(run(s)); used = 'camera culling' in s.timings()
            os.environ.pop(env)
            if used != (env == 'TAMBORA_CAM_CULL'): print('FAIL', name, 'the wrong path ran'); ok = False
        d = np.abs(out[0] - out[1]).max(-1); again = np.abs(out[2] - out[1]).max(-1); good = float(again.max()) <= 1e-5 and float(d.max()) <= 1e-5 and float(out[1].std()) > .01
        print('PASS' if good else 'FAIL', f'camera view, {name}: only what is visible is drawn, the same picture', f'largest difference {d.max():.3g} ({(d > 1e-5).sum()} pixels), between two runs {again.max():.3g} ({(again > 1e-5).sum()})'); ok &= good
    return ok


def main():
    ok = True
    with gpu_lock(), Engine(validation=True) as engine:
        s = build(engine); frames = {}
        for name, off in (('culled', False), ('all', True), ('culled again', False)):
            if off: os.environ['TAMBORA_NO_CULL'] = '1'
            else: os.environ.pop('TAMBORA_NO_CULL', None)
            frames[name] = s.render(320, 240, tier=0, samples=16)
        os.environ.pop('TAMBORA_NO_CULL', None)
        def moving():  # real-time frames (one sample each): the cube and the point light move between them
            out = []
            for k in range(3):
                M = T(1.2 + .4 * k, 1.4 - .3 * k, 1.4, rz=20 * k)[:3].ravel().tolist(); t = s.inst[s.mover]; t.matrix[:] = t.matrixNext[:] = t.matrixPrev[:] = M
                s.lights[0].matrix[:] = T(1 - .5 * k, 2, 2.5 + .3 * k)[:3].reshape(-1).tolist(); out.append(s.render(320, 240, tier=0, samples=1)[..., :3].copy())
            return out
        live = moving(); os.environ['TAMBORA_NO_CULL'] = '1'; ref = moving(); os.environ.pop('TAMBORA_NO_CULL', None)
        a, b, c = frames['culled'][..., :3], frames['all'][..., :3], frames['culled again'][..., :3]
        lit = float(a.mean()); same = float(np.abs(a - b).max()); again = float(np.abs(a - c).max())
        for label, good, note in (('the scene is lit and shadowed', lit > .01 and float(a.std()) > .01, f'mean {lit:.4f}'),
                                  ('culled shadow views give the picture of unculled ones', same <= max(again, 1e-6), f'largest difference {same:.3g}, between two culled renders {again:.3g}'),
                                  ('moved object and light: each frame equals the unculled one', max(float(np.abs(x - y).max()) for x, y in zip(live, ref)) <= max(again, 1e-6), f'largest difference {max(float(np.abs(x - y).max()) for x, y in zip(live, ref)):.3g}'),
                                  ('the moves show at once', min(float(np.abs(live[k + 1] - live[k]).mean()) for k in range(2)) > 1e-3, f'mean change per frame {[round(float(np.abs(live[k + 1] - live[k]).mean()), 4) for k in range(2)]}')):
            print('PASS' if good else 'FAIL', label, note); ok &= good
    ok &= camera_view()
    print('GATE cull:', 'PASS' if ok else 'FAIL'); return 0 if ok else 1


if __name__ == '__main__': sys.exit(main())
