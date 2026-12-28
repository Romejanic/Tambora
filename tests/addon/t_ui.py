"""Runs in a windowed Blender (Xvfb, Vulkan, --enable-event-simulate) with the real library: what users do while something is rendering."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from window import *
tambora.register()
from tambora import engine, context as ctxs
engine.keep_picture = True

done = lambda n: engine.last_view.get('image') is not None and state()[1] >= n
made = []; o_init = ctxs.Context.__init__; o_close = ctxs.Context.close
def init(self, *a, **k): o_init(self, *a, **k); self.of_compiler = sys._getframe(1).f_globals.get('__name__', '').endswith('.shaders'); made.append(self)  # the background shader compiler opens a device of its own for a while
def close(self, *a, **k): made[:] = [c for c in made if c is not self]; o_close(self, *a, **k)
ctxs.Context.__init__, ctxs.Context.close = init, close

engines = []; o_draw = engine.TamboraRender._view_draw
def draw(self, context, dg): engines[:] = [self]; o_draw(self, context, dg)
engine.TamboraRender._view_draw = draw
def state():
    """(error, samples done) of the viewport that was drawn last"""
    try: e = engines[0]; return e.error, e.view_state.done if e.view_state else 0
    except (IndexError, ReferenceError): return None, 0
def patch(): im = engine.last_view['image'][..., :3]; H, W = im.shape[:2]; return im[H // 2 - 40:H // 2 + 40, W // 2 - 40:W // 2 + 40].copy()


def script():
    sc = bpy.context.scene; sc.render.engine = 'TAMBORA'; r = sc.render; r.resolution_x, r.resolution_y = 480, 270; sc.cycles.use_preview_adaptive_sampling = sc.cycles.use_adaptive_sampling = sc.cycles.use_denoising = sc.cycles.use_preview_denoising = False; sc.tambora.preview_samples = 256; sc.tambora.preview_tier = 'ACCUMULATE'
    win, a, reg, v = view(); over = dict(window=win, area=a, region=reg); v.overlay.show_overlays = v.show_gizmo = False; v.shading.type = 'RENDERED'; v.region_3d.view_perspective = 'CAMERA'; cube = bpy.data.objects['Cube']; cam = sc.camera
    # accumulation must converge
    yield from until(lambda: done(1), 60); r3 = v.region_3d; early = patch(); yield from until(lambda: done(256), 40); late = patch(); np.save(OUT / 'ui_patch.npy', np.stack([early, late])); n = lambda p: float(np.std(p[5:55, 1:30] - p[5:55, :29]) / p[5:55, :30].mean());  # inside the dark face of the cube: no edges
    check('viewport accumulates: noise falls', state()[1] >= 256 and n(late) < .05 and state()[0] is None, f'{n(early):.4f} -> {n(late):.4f} after {state()[1]} samples'); shot('ui_converged.png')
    # undo
    with bpy.context.temp_override(**over):
        bpy.ops.ed.undo_push(message='start'); bpy.data.objects['Cube'].location.x = 2.5; bpy.ops.ed.undo_push(message='move'); yield .3
        yield from until(lambda: done(256), 30); moved = patch(); bpy.ops.ed.undo()
    yield .3; yield from until(lambda: done(256), 40); back = patch(); sc = bpy.context.scene; r = sc.render; check('undo in the viewport restores the picture', np.abs(moved - late).mean() > .02 and np.abs(back - late).mean() < .01 * max(late.mean(), .1) + .003, (float(np.abs(moved - late).mean()), float(np.abs(back - late).mean())))
    with bpy.context.temp_override(**over): bpy.ops.ed.redo()
    yield .3; yield from until(lambda: done(256), 30); check('redo', np.abs(patch() - moved).mean() < .005 + .02 * moved.mean(), float(np.abs(patch() - moved).mean()))
    with bpy.context.temp_override(**over): bpy.ops.ed.undo()
    yield .5; sc = bpy.context.scene; r = sc.render  # undo replaces the data-blocks
    # render twice: same picture
    sc.tambora.samples = 64; f = r.image_settings; f.media_type = 'IMAGE'; f.file_format = 'OPEN_EXR'; f.color_depth = '32'; out = []
    for i in range(2): r.filepath = str(OUT / f'ui_{i}.exr'); bpy.ops.render.render(write_still=True); out.append(read_exr(r.filepath)); yield .2
    k = next(iter(out[0])); check('rendering twice gives the same picture', all(np.array_equal(out[0][c], out[1][c]) for c in out[0]) and out[0][k].any())
    # cancel with Escape in the render window
    sc.tambora.samples = 2000000; engine.last.clear(); jobs = []; bpy.app.handlers.render_cancel.append(lambda *_: jobs.append('cancel')); bpy.app.handlers.render_complete.append(lambda *_: jobs.append('complete'))
    def start(): bpy.ops.render.render('INVOKE_DEFAULT')
    running = lambda: bpy.app.is_job_running('RENDER')
    with bpy.context.temp_override(window=win): start()
    yield from until(running, 10); yield 2.; was = running(); t = time.time(); press_escape(); yield from until(lambda: not running(), 20); check('Escape cancels a render', was and not running() and jobs == ['cancel'] and engine.last.get('cancelled'), (jobs, dict(engine.last), f'{time.time() - t:.2f} s'))
    if running(): raise RuntimeError('the render still runs: a second one beside it would prove nothing')
    c = np.empty(0); sc.tambora.samples = 64; r.filepath = str(OUT / 'ui_2.exr'); yield .3; bpy.ops.render.render(write_still=True); c = read_exr(r.filepath); check('the next render is complete', all(np.array_equal(out[0][x], c[x]) for x in c))
    # change the frame, move, delete and add objects while rendering
    for fr, x in ((1, 0.), (20, 3.)): cube = bpy.data.objects['Cube']; cube.location.x = x; cube.keyframe_insert('location', index=0, frame=fr)
    sc.frame_set(1); sc.tambora.samples = 20000; jobs.clear(); r.use_lock_interface = False
    with bpy.context.temp_override(window=win): start()
    yield from until(running, 10)
    for i in range(12):
        sc.frame_set(1 + i % 20); bpy.data.objects['Light'].location.z += .05
        if i == 4: o = bpy.data.objects.new('New', bpy.data.objects['Cube'].data); sc.collection.objects.link(o); o.location = (0, 3, 0)
        if i == 8: bpy.data.objects.remove(bpy.data.objects['New'])
        yield .15
    was = running(); yield from until(lambda: not running(), 90); check('frame and scene changes during a render', jobs == ['complete'] and not engine.last.get('cancelled') and state()[0] is None, (was, jobs, engine.last.get('samples')))
    sc.frame_set(1); bpy.data.objects['Light'].location.z -= .6; yield .5; yield from until(lambda: done(256), 40); check('viewport is right after the render', np.abs(patch() - late).mean() < .004 + .01 * late.mean(), float(np.abs(patch() - late).mean())); shot('ui_after.png')
    # playback
    with bpy.context.temp_override(**over): bpy.ops.screen.animation_play(); yield 2.; bpy.ops.screen.animation_cancel()
    sc.frame_set(1); yield .5; check('playback in rendered shading', state()[0] is None and state()[1] > 0, state())
    # engines and shading modes
    used = []
    for i in range(3):
        for e in ('CYCLES', 'BLENDER_EEVEE', 'TAMBORA'): sc.render.engine = e; yield .6
        v.shading.type = 'SOLID'; yield .3; v.shading.type = 'MATERIAL'; yield .4; v.shading.type = 'RENDERED'; yield from until(lambda: done(64), 15); used.append((sum(not c.of_compiler for c in made), engines[0].session.ctx.info().vramAllocated / 2 ** 20, sum(c.of_compiler for c in made)))
    yield from until(lambda: done(256), 40); check('switching engines and shading keeps the picture', np.abs(patch() - late).mean() < .004 + .01 * late.mean() and state()[0] is None, float(np.abs(patch() - late).mean())); check('switching engines leaks no device and no memory', used[-1][0] <= 2 and all(u[2] <= 1 for u in used) and used[-1][1] < used[0][1] * 1.05 + 1, used)
    # another file while the viewport is live
    p = str(OUT / 'ui_save.blend'); bpy.ops.wm.save_as_mainfile(filepath=p, copy=True); bpy.ops.wm.open_mainfile(filepath=p); yield 1.; win, a, reg, v = view(); engines.clear(); v.shading.type = 'RENDERED'; yield from until(lambda: done(64), 20);  # Blender loads rendered viewports as solid ones
    check('opening a file with a live viewport', state()[0] is None and state()[1] >= 64 and bpy.context.scene.render.engine == 'TAMBORA' and len(made) <= 2, (state(), len(made)))
    v.shading.type = 'SOLID'; yield .5; engines.clear(); tambora.unregister(); check('unregister frees every device', not made, len(made))


drive(script)
