"""A few of many instances sent on their own (tbInstancesAt) must give the picture that sending all of them gives. Two scenes go through the same edits, one each way;
what follows from an instance is made anew only for those (Scene::commitMoved): bounds, draw lists, the structure for rays, lights, media, histories of the 3D view."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
sys.path.insert(1, str(pathlib.Path(__file__).parent))
from rt_scenes import *
from test_matx import displaced


class Few(Scene):
    """Sends only the instances named in `rows` after the first time."""
    rows = None
    def commit(self):
        if self.rows is None: self.rows = set(); return super().commit()
        self.send(); L = (B.structs['tbLight'] * max(len(self.lights), 1))(*self.lights); B.call('tbLights', self.e.h, C.byref(L), len(self.lights), C.sizeof(B.structs['tbLight']))
    def send(self):
        r = sorted(self.rows); self.rows = set()
        if r: self.at(r, [self.inst[k] for k in r])
    def at(self, rows, values): R = np.array(rows, np.uint32); I = (B.structs['tbInstance'] * max(len(values), 1))(*values); B.call('tbInstancesAt', self.e.h, C.c_void_p(R.ctypes.data), C.byref(I), C.c_uint32(len(R)), C.c_uint32(C.sizeof(B.structs['tbInstance'])))


def garden(e, kind, fog=False, sky=(.3, .4, .6), bumpy=True):
    """Rows: 0 floor, 1-5 one of a kind (glow, glass, leaf, wax, strands), 6 a box of smoke, then 144 small things of three kinds, at the end one whose surface is displaced"""
    s = kind(e); grey = s.material(base=(.6, .6, .6)); red, blue, shiny = s.material(base=(.8, .1, .1)), s.material(base=(.1, .2, .8)), s.material(base=(.9, .8, .5), metallic=1, roughness=.2); ball, cube = s.mesh(*sphere(12, .16)), s.mesh(*box(.13)); rng = np.random.default_rng(5)
    s.add(s.mesh(*quad(6)), grey); s.add(ball, s.emission((1, .7, .3), 20.), T(-1, -1.5, .8)); s.add(ball, s.material(base=(.98, .98, .98), transmission=1, roughness=0), T(.4, -1.8, .5, 2.)); s.add(s.mesh(*quad(.4)), s.material(base=(.3, .7, .2), alpha=.5), T(1.2, -1.6, .6, rx=80))
    s.add(ball, s.material(base=(.9, .5, .4), sss=1, sss_scale=.1), T(-.4, -1.8, .4, 1.8)); a = rng.uniform(0, 6.28, 200); p = np.stack([.3 * np.cos(a), .3 * np.sin(a), 0 * a], 1); s.add(s.curves(np.stack([p, p * 1.2 + (0, 0, .5)], 1).reshape(-1, 3), np.arange(201) * 2, .008), red, T(1.9, -1.2, 0))
    s.add(s.mesh(*box(.35)), s.volume(scatter=(2, 2, 2), absorb=(.2, .2, .2)), T(-2, -1.2, .5))
    for k in range(144): s.add((ball, cube, cube)[k % 3], (red, blue, shiny)[k % 3], T(k % 12 * .5 - 2.75, k // 12 * .5 - .6, .2, rz=float(rng.uniform(0, 90))))
    if bumpy: s.add(s.mesh(*sphere(24, .3)), displaced(s, .08, base=(.4, .7, .6)), T(-1.6, -2.2, .4))
    s.world(sky, 1., s.volume(scatter=(.02, .02, .02)) if fog else NONE); s.light('sun', T(rx=40, ry=20), power=2., angle=.05); s.light('point', T(1, -3, 3), power=150, radius=.1); s.camera((0, -7, 3), (0, 0, .4), 42); return s


def main(names):
    G = Gate('moved', 60)
    def pictures(name, edits, tier, scenes, wh=(240, 180), **kw):
        """Every edit is a function of the scene that returns the rows it touched."""
        few, all_ = scenes; w, h = wh
        def shot(s): return s.render(w, h, **(dict(tier=tier, samples=8, seed=3) | kw))[..., :3].copy()
        a, b = shot(few), shot(all_); base = b
        for what, edit in edits:
            r = edit(few), edit(all_); few.rows |= set(r[0] or ()); a, b = shot(few), shot(all_); again = float(np.abs(b - shot(all_)).max()); d = float(np.abs(a - b).max())
            G.check(f'{name}, tier {tier}: {what}', d <= max(2 * again, 2e-4 * float(b.max())), f'largest difference {d:.3g}, between two equal renders {again:.3g}, by the edit {float(np.abs(b - base).max()):.3g}'); base = b
    def go(k, *a, prev=None, **q):
        def f(s): place(s, k, T(*a, **q), prev); return [k]
        return f
    def many(s): [place(s, k, T(k % 12 * .5 - 2.75, k // 12 * .5 - .6, .2 + .03 * (k % 7), rz=k)) for k in range(10, 60, 3)]; return list(range(10, 60, 3))
    def says(k, **v):
        def f(s):
            for n, x in v.items(): (getattr(s.inst[k], n).__setitem__(slice(None), x) if isinstance(x, tuple) else setattr(s.inst[k], n, x))
            return [k]
        return f
    def both(*fs): return lambda s: sum((list(f(s) or ()) for f in fs), [])
    def lamp(x): return lambda s: s.lights[1].matrix.__setitem__(3, x)
    EDITS = [('one thing moves', go(20, 0, -2.4, .5)), ('and further, another stays behind', go(20, .3, -2.4, .6, rz=30)), ('seventeen at once', many), ('mirrored', lambda s: (place(s, 21, T(0, -2.2, .3, (-1, 1, 2))), setattr(s.inst[21], 'flags', 4), [21])[2]), ('nothing', lambda s: []), ('only the colour and the number', says(22, color=(1, 0, 0, 1), objectIndex=77, passObject=3)),
             ('the glowing one', go(1, .2, -2.6, 1.1)), ('the glass', go(2, -.6, -2.3, .5, 2.5)), ('the leaf', go(3, .9, -2.4, .7, rx=60, rz=20)), ('the wax', go(4, .1, -2, .4, 2.)), ('the strands', go(5, 1.4, -1.9, 0, 1.5, rz=20)), ('near the camera, strands get rounder', go(5, .3, -5.2, 1.7, 1.)), ('the smoke', go(6, -1.4, -1.7, .7, rz=30)), ('the displaced one', go(151, -1.2, -2.6, .5, rz=40)), ('displaced, larger', go(151, -1.2, -2.6, .5, 1.6, rz=40)), ('away from the rest', go(23, 9, 14, 3, 6.)), ('and back', go(23, -2.75, -.1, .2)),
             ('flat', go(24, .5, -2.9, .5, (1, 1, 0))), ('and whole again', go(24, .5, -2.9, .5)), ('not seen by the camera', says(25, mask=126)), ('no shadow', says(26, mask=95)), ('both again', both(says(25, mask=127), says(26, mask=127))), ('no reflection of it', says(27, mask=123)), ('a holdout', says(28, flags=2)), ('a shadow catcher', says(0, flags=1)), ('another thing moves under a catcher', go(29, -.2, -2.7, .3)), ('no catcher', says(0, flags=0)),
             ('a lamp and a thing', both(lamp(-1.), go(30, .8, -2.9, .3))), ('only the lamp', lamp(1.5)), ('light linking', says(31, receiverSet=1, blockerSet=2))]
    def stills():
        for tier in (3, 2, 1, 0):
            with Engine() as e, Engine() as f: pictures('garden', EDITS, tier, (garden(e, Few), garden(f, Scene))); G.check(f'tier {tier}: no validation errors', e.info().validationErrors + f.info().validationErrors == 0)
    def fog():
        with Engine() as e, Engine() as f: pictures('fog', [x for x in EDITS if x[0] in ('one thing moves', 'seventeen at once', 'the smoke', 'away from the rest', 'and back')], 3, (garden(e, Few, True), garden(f, Scene, True)))
    def blur():
        def swing(x):
            def g(s): place(s, 40, T(x, -2.5, .5)); s.inst[40].matrixNext[:] = T(x + .6, -2.5, .9, rz=80)[:3].ravel().tolist(); return [40]
            return g
        for tier in (3, 1):
            with Engine() as e, Engine() as f: pictures('motion blur', [('one swings', swing(-.5)), ('another moves without blur', go(20, .9, -2.6, .5)), ('the first swings elsewhere', swing(-.9)), ('a third moves', go(41, .2, -2.9, .3)), ('it stands still', go(40, .1, -2.5, .5))], tier, (garden(e, Few), garden(f, Scene)), samples=16)
    def view():
        for tier, den in ((2, 1), (1, 1), (0, 0)):  # frames of the 3D view: what the frames before left behind must be the same too
            with Engine() as e, Engine() as f:
                scenes = garden(e, Few), garden(f, Scene); got = []
                for s in scenes:
                    was = [T(-2.75 + .5 * (k % 12), k // 12 * .5 - .6, .2) for k in range(3)]
                    def each(k, s=s, was=was):
                        rows = [20, 45, 2] if k in range(3, 14) or k > 20 else []
                        for q, i in enumerate(rows): M = T(-1 + .1 * k + .4 * q, -2.4 + .2 * q, .4 + .02 * k, 1 + q, rz=9 * k); place(s, i, M, was[q] if k not in (3, 21) else M); was[q] = M
                        if k in (14, 15): rows = [20, 45, 2]; [place(s, i, was[q]) for q, i in enumerate(rows)]
                        if k == 17: s.lights[1].power = 60.
                        if isinstance(s, Few) and s.rows is not None: s.rows |= set(rows)
                    got.append(live(s, 26, 240, 180, tier, each=each, denoiser=den))
                worst = max(range(26), key=lambda k: float(np.abs(got[0][k] - got[1][k]).max())); d = float(np.abs(got[0][worst] - got[1][worst]).max()); G.check(f'3D view, tier {tier}: 26 frames', d <= 2e-3 * float(got[1][worst].max()), f'largest difference {d:.3g} in frame {worst}')
    def early():
        """Things are made, take another pose and go again, all before the next picture: what was still to be copied for them goes with them"""
        ring = lambda n, r: ((lambda a: np.stack([r * np.cos(a), r * np.sin(a), 0 * a], 1))(np.linspace(0, 6, 3 * n)), np.arange(n + 1) * 3, .01)
        for tier in (2, 1):
            with Engine() as e:
                s = garden(e, Scene); live(s, 2, 240, 180, tier); shot = lambda: s.render(240, 180, tier=3, samples=8, seed=3)[..., :3].copy(); base = shot(); live(s, 1, 240, 180, tier); v, f = box(.3)
                for k in range(3):
                    for new, pose, other in ((lambda: s.mesh(v, f, flags=1), lambda i, q: s.mesh(v * q, f, flags=1, id=i), lambda i: s.mesh(*sphere(8, .3), flags=1, id=i)), (lambda: s.curves(*ring(20, .3)), lambda i, q: s.curves(*ring(20, q), id=i), lambda i: s.curves(*ring(30, .3), id=i))):
                        i = new(); pose(i, 1.1)
                        if k: pose(i, 1.2)
                        if k < 2: other(i)
                        else: B.call('tbMeshRemove', e.h, i)
                    live(s, 1, 240, 180, tier); G.check(f'tier {tier}: made, bent and {("replaced", "bent again and replaced", "bent again and removed")[k]} before the next picture', e.info().validationErrors == 0, f'{e.info().validationErrors} validation errors')
                d = float(np.abs(shot() - base).max()); G.check(f'tier {tier}: the picture is the one from before', d <= 2e-4 * float(base.max()), f'largest difference {d:.3g}')
    def calls():
        with Engine() as e:
            s = garden(e, Few); s.render(64, 48, samples=1); v = s.inst[20]
            def refused(name, rows, values, stride=None):
                try: s.at(rows, values); G.check(f'refused: {name}', False)
                except B.TamboraError as x: G.check(f'refused: {name}', x.code == 5, str(x)[:120])
            refused('rows in the wrong order', [21, 20], [s.inst[21], v]); refused('the same row twice', [20, 20], [v, v]); refused('a row that does not exist', [999], [v]); refused("another mesh", [19], [v])
            s.at([], []); G.check('no rows at all', True)
            with Engine() as f:  # several calls before one picture, also right after all were sent, and before the first picture
                a, b = garden(e, Few), garden(f, Scene); a.commit(); [place(x, k, T(.2 * k - 4, -2.5, .4)) for x in (a, b) for k in (20, 21)]; a.rows = {20}; a.send(); a.rows = {21}; a.send(); x = a.render(200, 150, samples=4)[..., :3]; y = b.render(200, 150, samples=4)[..., :3]; G.check('two calls before the first picture', np.abs(x - y).max() <= 2e-4 * y.max(), float(np.abs(x - y).max()))
                [place(q, 20, T(1, -2.5, .4)) for q in (a, b)]; a.rows = {20}; a.send(); [place(q, 20, T(-1, -2.5, .4)) for q in (a, b)]; a.rows = {20}; a.send(); x = a.render(200, 150, samples=4)[..., :3]; y = b.render(200, 150, samples=4)[..., :3]; G.check('the same one twice before a picture', np.abs(x - y).max() <= 2e-4 * y.max(), float(np.abs(x - y).max()))
                r = a.rows; a.rows = None; a.commit(); [place(q, 22, T(1, -2.5, .4)) for q in (a, b)]; a.rows = {22}; a.send(); x = a.render(200, 150, samples=4)[..., :3]; y = b.render(200, 150, samples=4)[..., :3]; G.check('after all were sent again', np.abs(x - y).max() <= 2e-4 * y.max(), float(np.abs(x - y).max()))
    def pace():
        with Engine(validation=False) as e, Engine(validation=False) as f:
            t = []
            for s in (Few(e), Scene(f)):
                s.add(s.mesh(*quad(400)), s.material(base=(.5, .5, .5))); m, c = s.mesh(*box(.3)), s.material(base=(.8, .3, .1)); [s.add(m, c, T(k % 400 - 200, k // 400 - 10, .3)) for k in range(200000)]; s.world((1, 1, 1)); s.camera((0, -40, 20), (0, 60, 0), 50); s.render(64, 48, samples=1); took = []
                for k in range(6): place(s, 50, T(k, -12, 1)); (setattr(s, 'rows', {50}) if isinstance(s, Few) else None); s.render(64, 48, samples=1); took.append(s.t_begin)
                t.append(min(took))
            G.check('one of 200,000 moves: much sooner ready than when all are sent', t[0] < t[1] / 3, f'{t[0] * 1e3:.1f} ms against {t[1] * 1e3:.1f} ms')
    parts = dict(stills=stills, fog=fog, blur=blur, view=view, early=early, calls=calls, pace=pace); G.expect = 60 if not names else 1
    with gpu_lock():
        for n in names or parts: G.run(n, parts[n])
    return G.finish()


if __name__ == '__main__': sys.exit(0 if main(sys.argv[1:]) else 1)
