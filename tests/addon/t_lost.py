"""Runs in a windowed Blender with the real library: the graphics card is lost (TAMBORA_LOSE_AT, as the driver would report it) while the 3D view draws, while a render runs in its own thread, and while the
view and a render share it. Blender must go on, the view must say so and stay off until its shading is switched, and the next render must be as good as the first."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from window import *
tambora.register()
from tambora import engine, context as ctxs
import numpy as np
lv, said = engine.last_view, []; o_fail = engine.TamboraRender._view_fail
def failed(self, e): said.append(str(e)); return o_fail(self, e)
engine.TamboraRender._view_fail = failed; engine.keep_picture = True


def lose(n): os.environ['TAMBORA_LOSE_AT'] = str(n) if n else ''
def shade(t): view()[3].shading.type = t
def picture(): i = lv.get('image'); return None if i is None else np.asarray(i, np.float32)
def running(): return bpy.app.is_job_running('RENDER')
def still(name):
    p = f'{TMP}/{name}.exr'; r = bpy.context.scene.render; r.filepath = p; r.image_settings.file_format = 'OPEN_EXR'; bpy.ops.render.render(write_still=True); i = bpy.data.images.load(p); a = np.empty(len(i.pixels), np.float32); i.pixels.foreach_get(a); bpy.data.images.remove(i); return a.reshape(-1, 4)[:, :3]
TMP = os.environ['TAMBORA_LOST_DIR']


def script():
    sc = bpy.context.scene; sc.render.engine = 'TAMBORA'; t = sc.tambora; t.preview_tier = 'HYBRID'; t.tier = 'HYBRID'; t.samples = 8; sc.render.resolution_x, sc.render.resolution_y = 320, 180; cube = bpy.data.objects['Cube']
    first = still('first'); shade('RENDERED'); yield from until(lambda: lv.get('done', 0) >= 4 or said, 60); check('the view draws', not said, said)
    lose(3); cube.location.x += .01; yield from until(lambda: said, 20); lose(0); n = len(said); check('the view says that the card was lost', n == 1 and 'lost' in said[0], said)
    for i in range(5): cube.location.x += .01; yield .2
    check('it stays off: another edit does not try again', len(said) == n, said); cube.location.x -= .06; a = still('second'); check('a render has a new card and the same picture', np.allclose(a, first, atol=2e-3) and a.std() > .01, float(np.abs(a - first).max()))
    lv.clear(); shade('SOLID'); yield .5; shade('RENDERED'); yield from until(lambda: lv.get('done', 0) >= 4 or len(said) > n, 60); check('the view is back after its shading was switched', len(said) == n and lv.get('done', 0) >= 4, (said, lv.get('done')))
    # in a render job, with the view beside it
    t.samples = 64; done = []; h = lambda *a: done.append('complete'); c = lambda *a: done.append('cancel'); bpy.app.handlers.render_complete.append(h); bpy.app.handlers.render_cancel.append(c); lose(25)
    with bpy.context.temp_override(window=view()[0], area=view()[1], region=view()[2]): bpy.ops.render.render('INVOKE_DEFAULT')
    yield from until(lambda: done, 60); yield from until(lambda: not running(), 60); lose(0); yield 1.; check('a render that loses the card ends', done and not running(), done); t.samples = 8
    a = still('third'); check('and the next one is right', np.allclose(a, first, atol=2e-3), float(np.abs(a - first).max())); lv.clear(); shade('SOLID'); yield .5; shade('RENDERED'); n = len(said); yield from until(lambda: lv.get('done', 0) >= 4 or len(said) > n, 60)
    check('and so is the view', len(said) == n and lv.get('done', 0) >= 4, (said[n:], lv.get('done'))); check('no lost device is kept', all(not s.gone for s in ctxs._pool.values()) if ctxs._pool and hasattr(next(iter(ctxs._pool.values())), 'gone') else True, len(ctxs._pool))


drive(script)
