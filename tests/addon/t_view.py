"""Runs in a windowed Blender (Xvfb, Vulkan). Each `yield` gives the event loop time; view_draw only runs from there."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from window import *
from mathutils import Matrix, Vector, Quaternion
tambora.register()
from tambora import engine, fake_lib, context as ctxs
engine.keep_picture = True


def script():
    sc = setup(bpy.context.scene, 320, 180); sc.view_settings.view_transform = 'Standard'; sc.tambora.preview_samples = 40; sc.tambora.preview_tier = 'ACCUMULATE' # the checks below are about accumulation; the real-time tiers redraw one frame at a time (checked at the end)
    w, a, r, v = view(); r3 = v.region_3d; v.overlay.show_overlays = False; v.show_gizmo = False; v.shading.type = 'RENDERED'; log = []; f = lib()
    for n in ('tbMeshRemove', 'tbMesh', 'tbMaterial', 'tbInstances', 'tbInstancesAt', 'tbCamera', 'tbRenderBegin', 'tbLights', 'tbImage', 'tbRenderSamples'):
        def wrap(*x, o=getattr(f, n), n=n): log.append(n); return o(*x)
        setattr(f, n, wrap)
    S = lambda: recorded(); lv = engine.last_view; take = lambda: (list(log), log.clear())[0]
    if os.environ.get('DEBUG'): o_ = engine.Exporter.changes; engine.Exporter.changes = staticmethod(lambda dg: (print('UPD', [(u.id.name, type(u.id).__name__, u.is_updated_geometry, u.is_updated_shading, u.is_updated_transform) for u in dg.updates]), o_(dg))[1])
    yield from until(lambda: S() is not None and S().samples >= 40)
    s = S(); c = s.camera; W, H = r.width, r.height; check('viewport renders the region', s.settings['width'] == W and s.settings['height'] == H and s.samples == 40, (W, H, s.samples)); P = r3.window_matrix; fr = c['frustum']
    check('viewport frustum equals the window matrix', np.allclose([2 / (fr[1] - fr[0]), 2 / (fr[3] - fr[2])], [P[0][0], P[1][1]], rtol=1e-5) and np.allclose(np.reshape(c['matrix'], (3, 4)), np.array(r3.view_matrix.inverted())[:3], atol=1e-5), fr)
    take(); yield .5; n = take(); check('converged viewport stays idle', not n, n)
    q = shot('view.png'); im = lv['image']; g = srgb(im[..., :3]); d = np.abs(q[30:-60, 90:-60, :3] - g[30:-60, 90:-60]).max(); check('picture on screen: upright, unscaled, display transform applied', d < .03 and im[-1, 0, 1] > im[0, 0, 1], d)
    # orbit
    take(); r3.view_rotation = Quaternion((.9, .3, .2, .1)).normalized(); yield from until(lambda: s.samples >= 40 and 'tbCamera' in log); n = take(); check('orbit: camera only, accumulation restarts', 'tbCamera' in n and not {'tbMesh', 'tbMaterial', 'tbInstances', 'tbInstancesAt'} & set(n), n[:6]); check('orbit: camera pose', np.allclose(np.reshape(S().camera['matrix'], (3, 4)), np.array(r3.view_matrix.inverted())[:3], atol=1e-5))
    # incremental updates
    cube = bpy.data.objects['Cube']; cube.location.x = 3; yield from until(lambda: {'tbInstances', 'tbInstancesAt'} & set(log)); yield .3; n = take(); check('moving an object uploads no geometry', 'tbMesh' not in n and 'tbMaterial' not in n and abs(S().instances[by_name(S(), 'Cube')[0]]['matrix'][3] - 3) < 1e-5, sorted(set(n)))
    mat = bpy.data.materials.new('New'); cube.data.materials.clear(); cube.data.materials.append(mat); yield from until(lambda: 'tbMaterial' in log); yield .3; take(); bs = mat.node_tree.nodes[0]
    mat.pass_index = 4; yield from until(lambda: 'tbMaterial' in log); n = take(); check('material edit uploads only the material', 'tbMaterial' in n and 'tbMesh' not in n, sorted(set(n)))
    yield .3; take(); cube.data.vertices[0].co.x -= 1; cube.data.update(); yield from until(lambda: 'tbMesh' in log); yield .2; n = take(); check('mesh edit uploads one mesh', n.count('tbMesh') == 1, n.count('tbMesh'))
    w_, a_, r_, v_ = view()
    with bpy.context.temp_override(window=w_, area=a_, region=r_): bpy.ops.object.select_all(action='DESELECT'); cube.select_set(True); bpy.context.view_layer.objects.active = cube; bpy.ops.object.mode_set(mode='EDIT'); yield .3; bpy.ops.mesh.select_all(action='SELECT'); bpy.ops.mesh.subdivide(); yield .5
    t = S().meshes[int(S().instances[by_name(S(), 'Cube')[0]]['mesh'])]; check('edit mode changes are shown', len(t['idx']) == 48, len(t['idx']))
    with bpy.context.temp_override(window=w_, area=a_, region=r_): bpy.ops.object.mode_set(mode='OBJECT')
    yield .3; new = bpy.data.objects.new('Added', cube.data); sc.collection.objects.link(new); yield from until(lambda: len(S().instances) == 2, 3); check('added object appears', len(S().instances) == 2); bpy.data.objects.remove(new); yield from until(lambda: len(S().instances) == 1, 3); check('deleted object vanishes', len(S().instances) == 1); cube.hide_set(True); yield from until(lambda: len(S().instances) == 0, 3); check('object hidden in the viewport vanishes', len(S().instances) == 0); cube.hide_set(False); yield from until(lambda: len(S().instances) == 1, 3)
    lt = bpy.data.objects['Light'].data; rad = lambda: np.array(S().lights[0]['color']) * S().lights[0]['power']; e0 = rad(); take(); lt.energy *= 2; yield from until(lambda: 'tbLights' in log); n = take(); check('light edit', np.allclose(rad(), 2 * e0) and 'tbMesh' not in n, (e0, rad()))
    # camera view, zoom, border
    r3.view_perspective = 'CAMERA'; yield .5; s = S(); bx = engine.camera.film(sc.camera.data, 320, 180, (1, 1), 0, 0)[0]; fr = s.camera['frustum']; P = r3.window_matrix; check('camera view uses the camera pose and the zoomed frustum', np.allclose(np.reshape(s.camera['matrix'], (3, 4)), np.array(sc.camera.matrix_world)[:3], atol=1e-4) and np.allclose([(P[0][2] - 1) / P[0][0], (P[0][2] + 1) / P[0][0]], fr[:2], atol=1e-4) and fr[0] < bx[0], (fr, bx))
    sc.render.use_border = True; sc.render.border_min_x, sc.render.border_max_x, sc.render.border_min_y, sc.render.border_max_y = .25, .75, 0, .5; sc.render.use_border = True; yield .6; s = S(); fr = s.camera['frustum']; e = bx[0] + (bx[1] - bx[0]) * .25, bx[0] + (bx[1] - bx[0]) * .75, bx[2], (bx[2] + bx[3]) / 2; px = (bx[1] - bx[0]) / 200
    check('render border in camera view', np.allclose(fr, e, atol=px * 2) and s.settings['width'] < W * .75, (fr, e, s.settings['width'])); q = shot('border.png'); im = lv['image']; check('outside the border nothing is drawn', np.ptp(q[300:500, 80:250, :3]) < .02 and np.ptp(q[230:300, 400:650, :3]) > .3)
    sc.render.use_border = False; r3.view_perspective = 'ORTHO'; yield .5; s = S(); P = r3.window_matrix; fr = s.camera['frustum']; check('orthographic view', s.camera['type'] == 1 and abs((fr[1] - fr[0]) - 2 / P[0][0]) < 1e-4, fr); r3.view_perspective = 'PERSP'; yield .3
    # navigation resolution and resize
    sc.render.preview_pixel_size = '4'; yield .5; s = S(); check('viewport pixel size', s.settings['width'] == W // 4 and s.settings['height'] == H // 4, (s.settings['width'], W)); sc.render.preview_pixel_size = 'AUTO'; yield .3
    with bpy.context.temp_override(window=w_, area=a_, region=r_): bpy.ops.screen.area_split(direction='VERTICAL', factor=.5)
    for x in bpy.context.window_manager.windows[0].screen.areas:
        if x.type == 'VIEW_3D': x.spaces[0].shading.type = 'RENDERED'  # Blender starts the new area in Solid
    yield 1.5; sizes = {(x.settings['width'], x.settings['height']) for x in f.scenes.values() if x.settings}; rs = {(q.width, q.height) for x in bpy.context.window_manager.windows[0].screen.areas if x.type == 'VIEW_3D' for q in x.regions if q.type == 'WINDOW'}; check('resize and a second viewport with its own context', sizes == rs and len(sizes) == 2, (sizes, rs))
    # F12 during a live viewport
    bpy.ops.render.render()
    check('final render releases its scene while both viewports stay live',
          engine.last['instances'] == 1 and sum(x.settings is not None for x in f.scenes.values()) == 2
          and len(f.scenes) == 3 and 'idle' in ctxs._pool, len(f.scenes))
    ctxs.drop('idle')
    check('dropping the idle device preserves both viewports', len(f.scenes) == 2, len(f.scenes))
    # error: shown once, recovers with the next change
    f.fail['tbInstances'] = f.fail['tbInstancesAt'] = fake_lib.Bad('injected', 1); cube.location.y = 1; yield .5; f.fail.clear(); cube.location.y = 2; yield .8; check('viewport recovers after an error', any(abs(x.instances[0]['matrix'][7] - 2) < 1e-5 for x in f.scenes.values() if x.instances is not None and len(x.instances)))
    f.delay = .02; take(); f.requested.clear(); bpy.context.scene.tambora.use_adaptive_resolution = False; yield .3; take(); f.requested.clear(); r3.view_rotation = Quaternion((.8, .1, .3, .1)).normalized(); yield from until(lambda: len(f.requested) > 5, 60); q = f.requested[:]; f.delay = 0; n = take(); check('slow device: few samples per redraw, one image', len(q) > 5 and max(q) == 1 and n.count('tbRenderBegin') <= 2, (q, n.count('tbRenderBegin')))  # 20 ms a sample, 30 ms a redraw: one sample each, however busy the machine is. One resolution: going back to the full one at rest starts another image
    jobs = []; o_write = engine.TamboraRender._write
    def spy(self, ses, ex, dg, plan, pw, ph, *more): jobs.append((self.is_preview, pw, ph, len(ses.ctx and ex.array), len(ex.meshes), ex.stats['warnings'])); return o_write(self, ses, ex, dg, plan, pw, ph, *more)
    engine.TamboraRender._write = spy; pr = next(x for x in bpy.context.window_manager.windows[0].screen.areas if x.type == 'PROPERTIES'); pr.spaces[0].context = 'MATERIAL'; yield from until(lambda: jobs, 3); yield 1.; shot('preview.png')
    with bpy.context.temp_override(window=w_, area=a_, region=r_, id=mat): print('PREVIEW OP', bpy.ops.ed.lib_id_generate_preview()); yield from until(lambda: len(jobs) > 1, 4); yield .5
    im = np.array(mat.preview.image_pixels_float[:]) if mat.preview else np.zeros(0); check('material preview renders', bool(jobs) and all(j[0] for j in jobs), (jobs, im.size)); engine.TamboraRender._write = o_write
    sc.tambora.preview_tier = 'PATH_PREVIEW'
    yield from until(lambda: S().settings['denoiser'] == 7 and S().settings['frameIndex'] > 1, 15)
    check('path preview advances one sample per redraw', S().samples == 1 and S().settings['tier'] == 3)
    sc.tambora.preview_tier = 'FULL'; yield .5; take(); yield from until(lambda: log.count('tbRenderBegin') >= 5, 30); s = S(); q = take(); check('real-time tier: every redraw is one new frame on top of the history', q.count('tbRenderBegin') >= 5 and q.count('tbRenderBegin') == q.count('tbRenderSamples') and s.settings['samples'] == 1 and s.settings['denoiser'] not in (0, 2, 3), (q.count('tbRenderBegin'), q.count('tbRenderSamples'), s.settings['samples'], s.settings['denoiser']))
    # the denoiser of the real-time tiers on Auto: Open Image Denoise 3 on this card, started in the background
    t = sc.tambora; dn = lambda: S().settings['denoiser']; later = lambda: S().settings['flags'] >> 30 & 1
    check('real-time tiers on Auto take Open Image Denoise 3 in its fast variant, without waiting for it', dn() == 11 and later() == 1, (dn(), later()))
    t.preview_denoiser = 'OIDN3'; yield from until(lambda: dn() == 10, 5); check('the exact variant when chosen, without waiting for it either', dn() == 10 and later() == 1, (dn(), later()))
    t.preview_denoiser = 'REBLUR'; yield from until(lambda: dn() == 5, 5); check('ReBLUR when chosen', dn() == 5 and not later(), (dn(), later()))
    f.startup = 1; t.preview_denoiser = 'AUTO'; yield from until(lambda: dn() == 11 and lv['done'] >= lv['samples'], 30); yield .3; take(); yield .5; n = take()
    check('while the denoiser loads: the finished picture stays, nothing is rendered', dn() == 11 and 'tbRenderBegin' not in n, n[:6])
    f.startup = 2; yield from until(lambda: log.count('tbRenderBegin') >= 3, 10); n = take(); yield from until(lambda: lv['done'] >= lv['samples'], 30); yield .3; take(); yield .5; m = take()
    check('once it has loaded: a new picture by itself, then rest', n.count('tbRenderBegin') >= 3 and f.startup == 0 and 'tbRenderBegin' not in m, (n.count('tbRenderBegin'), f.startup, m[:6]))
    from tambora import properties; fast = properties.view_denoiser; properties.view_denoiser = lambda s, oidn3, plain: fast(s, 1, plain)
    t.preview_tier = 'HYBRID'; yield from until(lambda: S().settings['tier'] == 1, 5); check('a card that runs it slowly keeps the choice of the tier', S().settings['tier'] == 1 and dn() not in (0, 2, 3, 10, 11), dn()); properties.view_denoiser = fast
    t.preview_tier = 'FULL'; yield from until(lambda: S().settings['tier'] == 2 and dn() == 11, 5)
    # FSR upscaling: rendered smaller, shown at full size
    t = sc.tambora; w, a, r, v = view(); W, H = r.width, r.height; half = -(-W // 2), -(-H // 2); size = lambda: tuple(S().settings[k] for k in ('width', 'height', 'outputWidth', 'outputHeight', 'antialiasing')); yield .3; bias = S().settings['textureLodBias']
    check('no upscaling unless asked for', t.upscaling == 'OFF' and size()[:2] == (W, H) and size()[4] != 2, size())
    t.upscaling = 'PERFORMANCE'; yield from until(lambda: size()[4] == 2, 5); yield .3; im = lv['image']; q = S().settings; check('upscaling: a quarter of the pixels, a picture of full size', size() == (*half, W, H, 2) and im.shape[:2] == (H, W) and abs(q['textureLodBias'] - bias + 1) < .01, (size(), im.shape, q['textureLodBias'], bias))
    t.preview_tier = 'PATH_PREVIEW'; yield .5; check('upscaling is left out where the tier cannot do it', size()[:2] == (W, H) and size()[4] != 2 and lv['image'].shape[:2] == (H, W), size()); t.preview_tier = 'FULL'; yield .5
    cd = sc.camera.data; r3 = v.region_3d; r3.view_perspective = 'CAMERA'; cd.type = 'PANO'; yield .6; check('upscaling and Open Image Denoise 3 are left out in panoramic views', S().camera['type'] > 1 and size()[4] != 2 and dn() not in (10, 11), (S().camera['type'], size())); cd.type = 'PERSP'; r3.view_perspective = 'PERSP'; yield .5
    check('upscaling comes back with the view', size() == (*half, W, H, 2), size()); t.upscaling = 'OFF'; yield .5; check('upscaling off again', size()[:2] == (W, H) and size()[4] != 2 and lv['image'].shape[:2] == (H, W), size())
    # undo of a move: the records kept between edits must not outlive the data they came from
    w, a, r, v = view(); cube = bpy.data.objects['Cube']
    if cube.mode != 'OBJECT':
        with bpy.context.temp_override(window=w, area=a, region=r): bpy.ops.object.mode_set(mode='OBJECT')
    V = lambda: next((q for q in f.scenes.values() if q.settings and q.settings['flags'] >> 31 & 1 and q.instances is not None and len(by_name(q, 'Cube'))), S())  # a 3D view: Blender may be rendering an icon of the material as well
    X = lambda: float(V().instances[by_name(V(), 'Cube')[0]]['matrix'][3])
    with bpy.context.temp_override(window=w): bpy.ops.ed.undo_push(message='before')
    cube.location.x = 6; yield from until(lambda: abs(X() - 6) < 1e-5)
    with bpy.context.temp_override(window=w): bpy.ops.ed.undo_push(message='moved'); bpy.ops.ed.undo()
    yield .5; cube = bpy.data.objects['Cube']; x = cube.location.x; check('undo of a move', x != 6 and abs(X() - x) < 1e-5, (x, X())); cube.location.x = 7; yield .5; check('move after undo', abs(X() - 7) < 1e-5, X())
    def shade(k):
        for x in bpy.context.window_manager.windows[0].screen.areas:
            if x.type == 'VIEW_3D': x.spaces[0].shading.type = k
    # a shader that is not there yet: the view keeps its picture and asks again. Only a 3D view does: a render waits
    check('a 3D view never waits for a shader', V().settings['flags'] >> 31 & 1 == 1)
    for n, name in enumerate(('tbRenderBegin', 'tbRenderSamples', 'tbRenderEnd')):
        f.fail[name] = fake_lib.Bad('shader x is still being compiled', 7); take(); cube.location.x = 7.2 + n / 10; yield .8; m = take(); f.fail.clear(); yield from until(lambda: abs(X() - 7.2 - n / 10) < 1e-5 and 'tbRenderSamples' in log, 5); yield .3
        check(f'{name} without its shader: asked again until it is there', 4 <= m.count('tbRenderBegin') <= 60 and 'tbCreate' not in m and 'tbRenderSamples' in take() and V().state == 'done', (len(m), m[:8], V().state))
    bpy.ops.render.render(); check('a render waits', not f.last.settings['flags'] >> 31 & 1 if f.last is not None and f.last.settings else True)
    # a scene that takes long to read: the window has its turn on the way, and what is done meanwhile counts
    sc = bpy.context.scene  # another one since the undo
    more = [bpy.data.objects.new(f'More{i}', cube.data.copy()) for i in range(40)]; turns = []; o_read, o_slice = engine.TamboraRender._read, engine.SLICE
    def read(self, *q): ok = o_read(self, *q); turns.append(ok); return ok
    for i, o in enumerate(more): o.location = i, 5, 0; sc.collection.objects.link(o)
    engine.TamboraRender._read = read; engine.SLICE = 0.; shade('SOLID'); yield .6; turns.clear(); shade('RENDERED'); yield from until(lambda: turns.count(True) >= 2, 30); n = len(turns); check('a scene is read in pieces', n > 80 and lv.get('meshes') == 41, (n, lv.get('meshes')))
    yield .3; shade('SOLID'); yield .6; turns.clear(); shade('RENDERED'); yield from until(lambda: len(turns) > 20, 30); early = True not in turns; cube.location.x = 3.5; more[3].data.vertices[0].co.x = 9; more[3].data.update(); bpy.data.objects.remove(more.pop()); yield from until(lambda: turns.count(True) >= 2, 30); yield .3
    a = V(); m = [q for q in range(len(a.instances)) if abs(a.instances[q]['matrix'][3] - 3) < 1e-5 and abs(a.instances[q]['matrix'][7] - 5) < 1e-5]
    check('edits while it is read are in the picture', early and lv.get('meshes') == 40 and abs(X() - 3.5) < 1e-5 and len(m) == 1 and float(np.max(a.meshes[int(a.instances[m[0]]['mesh'])]['pos'])) == 9, (early, lv.get('meshes'), X(), len(m)))
    shade('SOLID'); yield .6; turns.clear(); shade('RENDERED'); yield from until(lambda: len(turns) > 20, 30); early = True not in turns; bpy.ops.render.render(); shade('SOLID'); yield .8; n = len(turns); yield .4; check('a view closed while it reads stops reading, a render on the way is complete', early and len(turns) == n and engine.last['meshes'] == 40, (early, n, len(turns), engine.last.get('meshes')))
    shade('SOLID'); yield .6; turns.clear(); lv.clear(); swap, starts, o_steps = [0], [], engine.Exporter.steps; engine.Exporter.steps = lambda self, *q, **k: (starts.append(k['updated']), o_steps(self, *q, **k))[1]  # Blender goes over to another evaluated scene and does not say so
    def other(self, context, dg):
        if self.box.reading is not None and len(turns) > 20 and not swap[0]: swap[0] = self.view_state.graph; self.view_state.graph = 1
        return o_draw(self, context, dg)
    o_draw, engine.TamboraRender._view_draw = engine.TamboraRender._view_draw, other; shade('RENDERED'); yield from until(lambda: turns.count(True), 30); engine.TamboraRender._view_draw, engine.Exporter.steps = o_draw, o_steps; check('another scene while it is read: from the start', swap[0] and lv.get('meshes') == 40 and len(starts) >= 2 and starts[-1] is None, (swap, lv.get('meshes'), starts))
    # objects deleted and the shading set in one go: Blender tells the view of the shading first, with a scene that still has them. Asked for their originals it gives away references to their Python objects that are not its own: a crash, later
    engine.TamboraRender._read, engine.SLICE = o_read, o_slice; yield .3; lv.clear(); [bpy.data.objects.remove(o) for o in more]; shade('RENDERED'); yield 1.; take()
    own = [[] for _ in range(3)]; refs = {sys.getrefcount(o) for o in more}; check('objects deleted and the shading set at once: the view waits for the new scene', refs == {sys.getrefcount(o) for o in own} and lv.get('instances') == 1 and lv.get('meshes') == 1, (refs, lv.get('instances'), lv.get('meshes')))
    # a lost graphics card: the views say so and stay off, or every edit could take it down again. Switching the shading brings them back. A final render starts with a new device
    made = []; create = f.tbCreate; f.tbCreate = lambda *q: (made.append(1), create(*q))[1]; bpy.ops.render.render(); idle = 'idle' in ctxs._pool
    f.fail['tbRenderSamples'] = fake_lib.Bad('injected', 3); cube.location.x = 8; yield 1.; f.fail.clear(); n = len(made); take()
    for x in (9, 10, 11): cube.location.x = x; yield .3
    m = take(); check('a view that lost the graphics card stays off', len(made) == n and not m, (n, len(made), m[:6]))
    bpy.ops.render.render(); check('the render after it has a new device', idle and len(made) == n + 1 and engine.last['instances'] >= 1 and not engine.last['cancelled'], (idle, n, len(made))); f.tbCreate = create
    shade('SOLID'); yield .5; shade('RENDERED'); yield from until(lambda: any(q.instances is not None and len(q.instances) and abs(q.instances[0]['matrix'][3] - 11) < 1e-5 for q in f.scenes.values()), 5); m = take(); check('the view is back once its shading was switched', 'tbRenderSamples' in m, m[-6:])
    for x in bpy.context.window_manager.windows[0].screen.areas:
        if x.type == 'VIEW_3D': x.spaces[0].shading.type = 'SOLID'
    yield 1.; yield from until(lambda: len(f.scenes) <= 2, 5); keep = ctxs; check('leaving rendered shading keeps at most one pooled context per role', len(f.scenes) <= 2, len(f.scenes)); tambora.unregister(); check('unregister frees everything', len(f.scenes) == 0, len(f.scenes))


drive(script)
