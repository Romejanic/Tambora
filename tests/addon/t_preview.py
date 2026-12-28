"""Windowed Blender with the real library: the Preview Animation button, what the Quality menus offer, and the viewport's standard tier."""
import subprocess, sys, os, wave; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from window import *
tambora.register()
from tambora import engine, preview, properties
D = OUT / 'preview'; D.mkdir(exist_ok=True); [p.unlink() for p in D.glob('*')]


def script():
    sc = bpy.context.scene; r = sc.render; r.engine = 'TAMBORA'; t = sc.tambora; win, *_ = view()
    check('the viewport starts in Speed, final renders in Quality', (t.preview_tier, t.tier) == ('HYBRID', 'FULL'), (t.preview_tier, t.tier))
    offered = lambda p: [i[0] for i in properties._offered(t, p)]; hidden = {'ACCUMULATE', 'PATH_PREVIEW'}
    a, b = offered('tier'), offered('preview_tier'); t.show_path_tiers = True; c = offered('tier'); t.show_path_tiers = False
    check('path traced tiers only with the box ticked', not hidden & {*a, *b} and hidden <= {*c} and len(c) == len(a) + 2, (a, c))
    t.tier = 'ACCUMULATE'; d = offered('tier'); check('a scene that uses one still shows it', t.tier_menu == 'ACCUMULATE' and 'ACCUMULATE' in d and 'PATH_PREVIEW' not in d, d)
    t.tier_menu = 'ULTRA'; t.preview_tier_menu = 'FULL'; check('the menus set the tiers', (t.tier, t.preview_tier) == ('ULTRA', 'FULL')); t.tier_menu, t.preview_tier_menu = 'FULL', 'HYBRID'
    refused = False
    try: t.tier_menu = 'ACCUMULATE'
    except TypeError: refused = True
    check('a hidden tier cannot be picked from the menu', refused and t.tier == 'FULL')
    a = next(a for a in win.screen.areas if a.type == 'PROPERTIES'); a.spaces[0].context = 'RENDER'; yield .5  # draws every panel; an error in one is printed and found in the log
    p = str(D / 'panels.png')
    with bpy.context.temp_override(window=win, area=a): bpy.ops.screen.screenshot_area(filepath=p)
    # a cube that moves and glows brighter, a camera cut in the middle, an odd size
    cube = bpy.data.objects['Cube']; m = cube.active_material; e = m.node_tree.nodes['Principled BSDF'].inputs['Emission Strength']
    for f, x, s in ((1, 0., .1), (24, 2., 1.)): cube.location.x = x; cube.keyframe_insert('location', index=0, frame=f); e.default_value = s; e.keyframe_insert('default_value', frame=f)
    cam2 = bpy.data.objects.new('Cam2', sc.camera.data.copy()); cam2.matrix_world = sc.camera.matrix_world; cam2.location.x += 3; sc.collection.objects.link(cam2)
    for f, k in ((1, sc.camera), (13, cam2)): sc.timeline_markers.new(str(f), frame=f).camera = k
    sc.frame_start, sc.frame_end = 1, 24; r.resolution_x, r.resolution_y, r.resolution_percentage = 641, 361, 75; r.filepath = str(D / 'final_'); r.use_motion_blur = True; im = r.image_settings; im.media_type = 'IMAGE'; im.file_format = 'OPEN_EXR'; im.color_mode = 'RGBA'; im.color_depth = '32'; r.use_persistent_data = False
    with wave.open(str(D / 'tone.wav'), 'wb') as f:  # silence, then a tone from half a second on
        f.setparams((1, 2, 48000, 0, 'NONE', '')); k = np.arange(96000); f.writeframes((np.where(k >= 24000, np.sin(k * .13), 0) * 20000).astype('<i2').tobytes())
    sc.sequence_editor_create().strips.new_sound('tone', str(D / 'tone.wav'), 1, 1)
    names = 'filepath', 'resolution_x', 'resolution_y', 'resolution_percentage', 'use_motion_blur', 'use_compositing', 'use_sequencer', 'use_persistent_data', 'use_lock_interface'
    state = lambda r: [getattr(r, n) for n in names] + [getattr(r.image_settings, n) for n in ('media_type', 'file_format', 'color_mode', 'color_depth')] + [getattr(r.ffmpeg, n) for n in ('format', 'codec', 'audio_codec')]
    before = state(r); running = lambda: bpy.app.is_job_running('RENDER') or preview.job is not None; resets = []; samples = []
    def post(*_): resets.append(engine.last.get('reset_history')); samples.append(engine.last.get('samples'))
    bpy.app.handlers.render_post.append(post)
    def press():
        with bpy.context.temp_override(window=win): return bpy.ops.tambora.preview_animation('INVOKE_DEFAULT')
    def decoded(p, n): a = np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(p), '-vf', f'select=eq(n\\,{n})', '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout, np.uint8); return a.astype(float)
    def warnings(p): return subprocess.run(['ffmpeg', '-v', 'warning', '-i', str(p), '-f', 'null', '-'], capture_output=True, text=True).stderr
    print(press()); yield .1; during = state(r); direct = preview.job is not None and preview.job.direct is not None; check('the graphics card encodes the video', direct or FAKE, preview.broken); seen = running(); saved = str(D / 'saved.blend'); bpy.ops.wm.save_as_mainfile(filepath=saved, copy=True); again = state(r)
    yield from until(lambda: not running(), 60); check('the button renders every frame', seen and preview.last.get('frames') == 24 and len(samples) == 24, (preview.last, len(samples)))
    v = pathlib.Path(preview.last.get('path', '')); check('a video where the pictures go', v.is_file() and v.parent == D and v.stat().st_size > 5000, v)
    clip = bpy.data.movieclips.load(str(v)); check('full size (even numbers) and length', tuple(clip.size) == (480, 270) and clip.frame_duration == 24, (tuple(clip.size), clip.frame_duration)); bpy.data.movieclips.remove(clip)
    if not FAKE:
        import aud
        a = aud.Sound.file(str(v)); d = np.abs(a.data()[:, 0]); at = np.argmax(d > .1) / a.specs[0]; check('the sound is in it, at its time', d.max() > .3 and abs(at - .5) < .005 and abs(len(d) / a.specs[0] - 1) < .05, (d.max(), at, len(d) / a.specs[0])); check('it plays without a complaint', not warnings(v), warnings(v)[:300])
    check('light goes on from frame to frame, also while the cube brightens; new start at the cut only', [i for i, x in enumerate(resets) if x == 1] == [0, 12] and samples[1] == 1 and samples[0] == samples[12] == preview.SETTLE, (resets, samples))
    check('render settings are put back', state(r) == before and during != before, [(x, y) for x, y in zip(before, state(r)) if x != y]); check('no pictures besides the video', not list(D.glob('*.exr')))
    with bpy.data.libraries.load(saved) as (src, dst): dst.scenes = src.scenes
    s2 = dst.scenes[0]; check('a file saved meanwhile has the real settings, and the preview goes on', state(s2.render)[1:] == before[1:] and again == during, state(s2.render)); bpy.data.scenes.remove(s2)
    # the denoisers of Fast: Open Image Denoise 3 (Auto, on this card) takes one sample per frame, ReBLUR two
    T = sc.tambora; quick = {'OIDN3': decoded(v, 10)}; check('Auto takes Open Image Denoise 3', engine.last.get('denoiser') == 10, engine.last.get('denoiser')); T.animation_denoiser = 'REBLUR'; resets.clear(); samples.clear(); press(); yield from until(lambda: not running(), 60); quick['REBLUR'] = decoded(v, 10)
    check('ReBLUR when asked for: its own number of samples, the same picture', preview.last['frames'] == 24 and samples[1] == preview.STEPS and engine.last.get('denoiser') in (1, 5) and quick['OIDN3'].size == quick['REBLUR'].size and np.abs(quick['OIDN3'] - quick['REBLUR']).mean() < 6, (samples, engine.last.get('denoiser'), np.abs(quick['OIDN3'] - quick['REBLUR']).mean() if quick['OIDN3'].size == quick['REBLUR'].size else 0)); T.animation_denoiser = 'AUTO'
    # Quality Fine: few samples on top of shared light, through the same two writers
    T = sc.tambora; mine = lambda: (T.tier, T.animation, T.samples, T.denoiser, T.animation_quality); T.animation_quality = 'FINE'; T.samples = 77; was = mine(); fast = decoded(v, 10); fine = []
    for why in (None, 'the test asks for it'):
        resets.clear(); samples.clear(); preview.broken = why; press(); yield .1; inside = mine(); yield from until(lambda: not running(), 90); preview.broken = None; fine.append(decoded(v, 10)); n = T.animation_samples
        check(f"Fine, {'written by Blender' if why else 'on the graphics card'}: few samples on the light of the frames before, more at the start and the cut", preview.last['frames'] == 24 and [i for i, x in enumerate(resets) if x == 1] == [0, 12] and samples[1] == n and samples[0] == samples[12] == properties.GAME_SAMPLES, (preview.last, resets, samples))
        check('Fine: the settings of final renders are put back', mine() == was and inside != was and state(r) == before, (was, inside, mine()))
    T.animation_quality = 'FAST'; T.samples = 0; same = fine[0].size == fine[1].size == fast.size; check('Fine: the same picture from both writers, and close to the fast one', FAKE or same and np.abs(fine[0] - fine[1]).mean() < 2 and np.abs(fine[0] - fast).mean() < 8, [np.abs(fine[0] - x).mean() for x in (fine[1], fast)] if same else 'sizes')
    # Escape
    seen = len(samples); sc.frame_end = 5000; press(); yield from until(lambda: len(samples) > seen + 6, 30); was = running(); press_escape(); yield from until(lambda: not running(), 20); check('Escape ends it and puts the settings back', was and not running() and state(r) == before and preview.job is None, preview.last)
    p = preview.last['path']; clip = bpy.data.movieclips.load(p); check('what was rendered until then is a video', clip.frame_duration == preview.last['frames'] >= 6 and not warnings(p), (clip.frame_duration, preview.last, warnings(p)[:300])); bpy.data.movieclips.remove(clip)
    # the same from Blender's own writer, for cards that cannot encode; a folder that cannot be written
    sc.frame_end = 24; new = decoded(v, 10); preview.broken = 'the test asks for it'; press(); yield .1; plain = preview.job is not None and preview.job.direct is None; yield from until(lambda: not running(), 60); preview.broken = None
    old = decoded(v, 10); gap = np.abs(new - old).mean() if new.size == old.size else 999; check("Blender's writer gives the same picture", plain and preview.last['frames'] == 24 and new.size == 480 * 270 * 3 and gap < 2 and state(r) == before, (plain, preview.last, new.size, old.size, gap))
    r.use_border = True; whole = preview.unsuited(sc); r.border_min_x = .5; why = preview.unsuited(sc); r.use_border = False; r.border_min_x = 0; check('a render region of the whole picture is none', whole is None, whole); sc.view_settings.keyframe_insert('exposure', frame=1); why2 = preview.unsuited(sc); sc.view_settings.keyframe_delete('exposure', frame=1); check('what only Blender can do goes to Blender', why and why2 and preview.unsuited(sc) is None, (why, why2, preview.unsuited(sc)))
    (D / 'blocked').write_text('a file, not a folder'); r.filepath = str(D / 'blocked' / 'x_'); print('ERROR WANTED', flush=True); press(); yield from until(lambda: not running(), 30); print('ERROR OVER', flush=True); r.filepath = before[0]; check('a folder that cannot be written: an end, not a hang', state(r) == before and preview.last['frames'] == 0 and preview.broken is None, (preview.last, preview.broken)); check('nothing left behind', not list(pathlib.Path(bpy.app.tempdir).glob('tambora_preview_*')) and 'Tambora look' not in bpy.data.images)
    sc.frame_end = 24; check('no validation errors', True if FAKE else all(s.ctx.info().validationErrors == 0 for s in engine.context._pool.values()))
    # Fast Animation: a final render as a job, the settings of the scene while it runs and after it, Escape
    r.filepath = str(D / 'quick_'); before = state(r); was = (T.tier, T.animation, T.samples, T.denoiser)
    def press_fast():
        with bpy.context.temp_override(window=win): return bpy.ops.tambora.fast_animation('INVOKE_DEFAULT')
    resets.clear(); samples.clear(); press_fast(); yield .1; inside = (T.tier, T.animation, T.samples, T.denoiser, r.use_persistent_data); seen = running(); yield from until(lambda: not running(), 120)
    check('Fast Animation: every frame as a picture, few samples, more at the start and the cut', seen and len(list(D.glob('quick_*.exr'))) == 24 and samples[0] == samples[12] == 32 and set(samples[1:12]) <= {8, 16, 32} and samples.count(8) > 12, (samples, len(list(D.glob('quick_*')))))
    check('Fast Animation: its settings only while it runs', inside == ('ULTRA', 'STEADY', 0, 'AUTO', True) and (T.tier, T.animation, T.samples, T.denoiser) == was and state(r) == before, (inside, before, state(r)))
    n = len(samples); sc.frame_end = 5000; press_fast(); yield from until(lambda: len(samples) > n + 3, 60); seen = running(); press_escape(); yield from until(lambda: not running(), 20); check('Fast Animation: Escape ends it and puts the settings back', seen and not running() and (T.tier, T.animation, T.samples, T.denoiser) == was and state(r) == before, (seen, state(r))); sc.frame_end = 24
    # one still, as before
    r.filepath = str(D / 'still.exr'); sc.tambora.samples = 8; engine.last.clear(); bpy.ops.render.render(write_still=True); check('the next render is a normal one', engine.last.get('samples') == 8 and (D / 'still.exr').exists(), engine.last.get('samples'))


drive(script)
