# Blender side of tools/bench/flicker.py: builds one test animation in a script and renders it through the add-on, as Render Animation does.
# blender -b [file.blend] -P flicker_scene.py -- anim=classroom|sharp|toys|cut|toyscut|toyscam out=<dir> [frames=16] [size=960x540] [setup=default|ref|temporal|relax|reblur|builtin]
#         [tier=FULL] [samples=n] [persistent=0|1] [step=1] [start=1] [mode=anim|loop] [guides=1] [nohistory=1] [blur=1] [t.<setting>=<value> ...] [c.<Cycles setting>=<value> ...]
# temporal, relax, reblur, builtin (and t.animation=HISTORY, the removed animation mode on ReBLUR): final renders on the real-time path. No setting offers that any more;
# the script sets TAMBORA_FINAL_REALTIME for the render.
# Prints one line "FLICKFRAME {json}" per frame: wall seconds between Blender's render_pre and render_post, and what the engine says it spent.
import bpy, sys, os, json, math, time, pathlib
from mathutils import Matrix, Vector
ROOT = pathlib.Path(__file__).resolve().parents[2]; MAIN = __name__ == '__main__'  # tests/test_anim.py imports the scenes and run()
sys.path[:0] = [str(ROOT / 'addon')]; os.environ.setdefault('TAMBORA_CACHE', str(ROOT / '.cache/pipelines')); os.environ.setdefault('TAMBORA_LIB', str(ROOT / 'build/tambora.so'))
os.environ.setdefault('TAMBORA_NRD', str(ROOT.parent / 'tools/nrd/linux/libNRD.so'))
import tambora; from tambora import engine
N = 16
DEFORM_INDEX = 7  # object pass index of meshes that change shape: the Vector pass knows nothing of their motion, the analysis leaves them out of the warp


def key(ob, path, frame, value, index=-1):
    setattr(ob, path, value) if index < 0 else getattr(ob, path).__setitem__(index, value); ob.keyframe_insert(path, frame=frame, index=index)


def linear(*ids):
    """Every key of these data blocks: straight lines, constant speed, no easing at either end."""
    for i in ids:
        ad = i.animation_data
        if not ad or not ad.action: continue
        act = ad.action; curves = list(getattr(act, 'fcurves', ()) or ())
        for layer in getattr(act, 'layers', ()):  # layered actions
            for strip in layer.strips:
                for bag in getattr(strip, 'channelbags', ()): curves += list(bag.fcurves)
        for c in curves:
            for k in c.keyframe_points: k.interpolation = 'LINEAR'


def travel(cam, first, last, side, turn, base=None):
    """A slow move: `side` metres along the camera's own x axis and `turn` degrees of pan, from frame first to last."""
    m = (base or cam.matrix_world).copy(); cam.animation_data_clear(); cam.parent = None
    for f, t in ((first, -.5), (last, .5)):
        q = m @ Matrix.Translation((side * t, 0, 0)) @ Matrix.Rotation(math.radians(turn * t), 4, 'Y'); cam.matrix_world = q
        cam.keyframe_insert('location', frame=f); cam.rotation_mode = 'XYZ'; cam.rotation_euler = q.to_euler('XYZ'); cam.keyframe_insert('rotation_euler', frame=f)
    linear(cam)


def classroom(sc):
    travel(sc.camera, 1, N, .35, 4.)


def sharp(sc):
    """Classroom without the camera's depth of field, which the real-time denoisers render coarsely."""
    sc.camera.data.dof.use_dof = False; classroom(sc)


def cut(sc):
    """Two cameras bound to markers: the first half is one slow move, the second half another view of the same room."""
    a = sc.camera; base = a.matrix_world.copy(); b = a.copy(); b.data = a.data.copy(); b.name = 'Camera.cut'; sc.collection.objects.link(b); half = N // 2
    travel(a, 1, half, .2, 2., base); travel(b, half + 1, N, .2, -2., base @ Matrix.Rotation(math.radians(-24), 4, 'Y') @ Matrix.Translation((.3, -.1, -.6)))
    for f, c in ((1, a), (half + 1, b)): m = sc.timeline_markers.new(f'cam{f}', frame=f); m.camera = c


def material(name, color, rough=.5, metal=0., checker=None):
    m = bpy.data.materials.new(name); m.use_nodes = True; b = m.node_tree.nodes['Principled BSDF']; b.inputs['Base Color'].default_value = (*color, 1); b.inputs['Roughness'].default_value = rough; b.inputs['Metallic'].default_value = metal
    if checker: t = m.node_tree.nodes.new('ShaderNodeTexChecker'); t.inputs['Scale'].default_value = checker; t.inputs['Color1'].default_value = (*color, 1); t.inputs['Color2'].default_value = (*[c * .35 for c in color], 1); m.node_tree.links.new(t.outputs['Color'], b.inputs['Base Color'])
    return m


def toys(sc, two=False, camera_only=False):
    """A small room made here: a ball that rolls across, a pole that bends (a mesh that changes shape), a lamp that travels, and things that stand still."""
    for o in list(bpy.data.objects): bpy.data.objects.remove(o)
    def add(o, mat=None, **kw):
        for k, v in kw.items(): setattr(o, k, v)
        if mat: o.data.materials.append(mat)
        return o
    op = bpy.ops.mesh; act = lambda: bpy.context.object
    op.primitive_plane_add(size=10); add(act(), material('floor', (.7, .65, .55), .6, checker=14.))
    op.primitive_plane_add(size=10, location=(0, 3, 5), rotation=(math.radians(90), 0, 0)); add(act(), material('wall', (.75, .75, .8), .9))
    op.primitive_plane_add(size=10, location=(-4, 0, 5), rotation=(0, math.radians(90), 0)); add(act(), material('red', (.65, .12, .1), .9))
    op.primitive_cube_add(size=1.2, location=(2.1, 1.2, .6), rotation=(0, 0, .5)); add(act(), material('steel', (.8, .8, .82), .35, 1.))
    op.primitive_monkey_add(size=1.3, location=(-2.2, 1.4, .9), rotation=(0, 0, -.5)); o = add(act(), material('clay', (.25, .45, .7), .5)); o.modifiers.new('s', 'SUBSURF').levels = 1; bpy.ops.object.shade_smooth()
    op.primitive_torus_add(location=(.3, 1.9, .45), major_radius=.8, minor_radius=.3, rotation=(.3, 0, 0)); add(act(), material('gold', (.9, .65, .2), .25, 1.)); bpy.ops.object.shade_smooth()
    op.primitive_uv_sphere_add(radius=.45, location=(-2.4, -.6, .45), segments=48, ring_count=24); ball = add(act(), material('ball', (.9, .9, .9), .3), name='Ball'); bpy.ops.object.shade_smooth()
    key(ball, 'location', 1, -2.4, 0); key(ball, 'location', N, -2.4 + .1 * (N - 1), 0)
    op.primitive_cylinder_add(radius=.16, depth=2.6, location=(1., -.9, 1.3), vertices=32); pole = add(act(), material('pole', (.2, .6, .25), .6), name='Pole', pass_index=DEFORM_INDEX); bpy.ops.object.shade_smooth()
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT'); bpy.ops.mesh.subdivide(number_cuts=24); bpy.ops.object.mode_set(mode='OBJECT')  # rings along the pole, or it could not bend
    d = pole.modifiers.new('bend', 'SIMPLE_DEFORM'); d.deform_method = 'BEND'; d.deform_axis = 'Y'
    for f, a in ((1, -50), (N, 50)): d.angle = math.radians(a); d.keyframe_insert('angle', frame=f)
    bpy.ops.object.light_add(type='POINT', location=(-2.5, -2.2, 3.2)); lamp = act(); lamp.data.energy = 900; lamp.data.shadow_soft_size = .12; key(lamp, 'location', 1, -2.5, 0); key(lamp, 'location', N, -2.5 + .16 * (N - 1), 0)
    bpy.ops.object.light_add(type='AREA', location=(1.5, -1, 4.5)); a = act(); a.data.energy = 500; a.data.size = 2.5; a.data.color = (1, .9, .8)
    bpy.ops.object.camera_add(location=(0, -8.2, 2.6), rotation=(math.radians(78), 0, 0)); sc.camera = act(); sc.camera.data.lens = 32
    w = sc.world or bpy.data.worlds.new('World'); sc.world = w; w.use_nodes = True; w.node_tree.nodes['Background'].inputs['Color'].default_value = (.05, .06, .08, 1)
    linear(ball, pole, lamp)
    if camera_only:  # everything stands still and the camera travels: nothing but the history decides how much a frame can reuse
        for o in (ball, pole, lamp): o.animation_data_clear()
        travel(sc.camera, 1, N, 1.2, 6.)
    if two:  # a second camera takes over in the middle
        a = sc.camera; bpy.ops.object.camera_add(location=(5.5, -6.5, 3.4), rotation=(math.radians(72), 0, math.radians(38))); b = act(); b.data.lens = 32
        for f, c in ((1, a), (N // 2 + 1, b)): sc.timeline_markers.new(f'cam{f}', frame=f).camera = c
        sc.camera = a


SHINY_INDEX = 9  # object pass index of the shiny things of shine()


def shine(sc, rough=0.):
    """A shiny ball and a metal panel that stand still while light panels pass by: all that moves on them is what they reflect. rough: of both, instead of 0.12 and 0.15"""
    toys(sc, camera_only=True); sc.camera.animation_data_clear(); op = bpy.ops.mesh; act = lambda: bpy.context.object
    op.primitive_uv_sphere_add(radius=1.1, location=(-1.2, -1.6, 1.1), segments=64, ring_count=32); o = act(); o.data.materials.append(material('paint', (.6, .08, .03), rough or .12, 1.)); o.pass_index = SHINY_INDEX; bpy.ops.object.shade_smooth()
    op.primitive_plane_add(size=2.4, location=(2., -1.2, 1.3), rotation=(math.radians(75), 0, 0)); o = act(); o.data.materials.append(material('panel', (.8, .8, .82), rough or .15, 1.)); o.pass_index = SHINY_INDEX
    m = material('light', (1, 1, 1)); m.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = 6.; m.node_tree.nodes['Principled BSDF'].inputs['Emission Color'].default_value = (1, .95, .85, 1)
    for k in range(6):
        for y, z in ((-5.5, 5.2), (-9.5, 3.2)): op.primitive_cube_add(size=1, location=(k * 2.4 - 7, y, z)); o = act(); o.scale = (.7, 1.6, .05); o.data.materials.append(m); key(o, 'location', 1, k * 2.4 - 7, 0); key(o, 'location', N, k * 2.4 - 7 + .3 * (N - 1), 0); linear(o)


def barbershop(sc):
    """Barbershop, the camera on a slow move: many lamps, mirrors and glass."""
    travel(sc.camera, 1, N, .25, 3.)


ANIMS = dict(classroom=classroom, sharp=sharp, toys=toys, cut=cut, barbershop=barbershop, toyscut=lambda sc: toys(sc, True), toyscam=lambda sc: toys(sc, camera_only=True), shine=shine)


def run(kv, build=True):
    """Renders one set-up. build=False: the animation is there already (several set-ups in one Blender). -> one record per frame"""
    global N
    N = int(kv.get('frames', 16)); W, H = map(int, kv.get('size', '960x540').split('x')); setup = kv.get('setup', 'default'); out = pathlib.Path(kv['out']); out.mkdir(parents=True, exist_ok=True)
    sc = bpy.context.scene; r = sc.render; r.engine = 'TAMBORA'
    if build: ANIMS[kv['anim']](sc)
    r.resolution_x, r.resolution_y, r.resolution_percentage = W, H, 100; r.use_border = False; r.use_compositing = r.use_sequencer = False; r.use_motion_blur = bool(int(kv.get('blur', 0))); r.use_stamp = False
    step = int(kv.get('step', 1)); sc.frame_start = int(kv.get('start', 1)); sc.frame_end = N; sc.frame_step = step; t = sc.tambora; t.tier = kv.get('tier', 'FULL'); layer = bpy.context.view_layer
    for v in sc.view_layers: v.use = v == layer
    DEN = dict(default='AUTO', ref='AUTO', oidn='OIDN', none='NONE'); t.denoiser = DEN.get(setup, 'AUTO')
    # the real-time denoisers are no choice for final renders any more: measured through TAMBORA_FINAL_REALTIME. t.animation=HISTORY was the animation mode that used ReBLUR
    real = dict(temporal='TEMPORAL', relax='RELAX', reblur='REBLUR', builtin='BUILTIN').get(setup) or ('REBLUR' if kv.get('t.animation') == 'HISTORY' else None)
    r.use_persistent_data = bool(int(kv.get('persistent', setup == 'ref'))); t.samples = int(kv.get('samples', 0)); conv = {'BOOLEAN': lambda s: bool(int(s)), 'INT': int, 'FLOAT': float}
    if 'animation' in t.bl_rna.properties: t.animation = 'FRAMES'  # (the script also runs against checkouts from before the setting, for the pictures of before)
    for k, v in kv.items():
        for pre, target in (('t.', t), ('c.', sc.cycles)):
            if k.startswith(pre) and (k, v) != ('t.animation', 'HISTORY'): setattr(target, k[2:], conv.get(target.bl_rna.properties[k[2:]].type, str)(v))
    im = r.image_settings; im.media_type = 'IMAGE'; im.color_mode = 'RGBA'; guides = setup == 'ref' or int(kv.get('guides', 0))
    layer.use_pass_vector = layer.use_pass_object_index = setup == 'ref'; layer.use_pass_z = guides; layer.cycles.denoising_store_passes = guides and setup != 'ref'; layer.update_render_passes()
    # ref: the passes that say where every pixel was a frame ago, and what was hidden then ; guides: the denoiser's albedo and normal beside the picture, for experiments with filters after the fact
    if guides: im.media_type = 'MULTI_LAYER_IMAGE'; im.file_format = 'OPEN_EXR_MULTILAYER'; im.color_depth = '32'
    else: im.file_format = 'OPEN_EXR'; im.color_depth = '16'
    im.exr_codec = 'ZIP'; r.filepath = str(out / 'frame_'); r.use_file_extension = True; r.use_overwrite = True
    keep = getattr(engine, 'jumped', None), engine.LIVE_FRAMES
    if int(kv.get('nohistory', 0)): engine.jumped = lambda a, b: True; engine.LIVE_FRAMES = 1  # control: every picture starts from nothing, with the same number of real-time frames
    T = {}; frames = []
    def pre(*_): T['t'] = time.perf_counter()
    def post(*_):
        st = dict(engine.last); frames.append(dict(frame=sc.frame_current, camera=sc.camera.name, wall=round(time.perf_counter() - T['t'], 4), sync=round(st.get('sync_seconds', 0), 4), render=round(st.get('render_seconds', 0), 4), write=round(st.get('write_seconds', 0), 4), samples=st.get('samples', 0), reset=st.get('reset_history')))
        print('FLICKFRAME', json.dumps(frames[-1]), flush=True)
    bpy.app.handlers.render_pre.append(pre); bpy.app.handlers.render_post.append(post)
    print('FLICKSETUP', json.dumps(dict(anim=kv.get('anim'), setup=setup, tier=t.tier, denoiser=real or t.denoiser, animation=getattr(t, 'animation', None), samples=t.samples, persistent=r.use_persistent_data, frames=N, size=[W, H], cycles_samples=sc.cycles.samples, seed_animated=sc.cycles.use_animated_seed)), flush=True)
    try:
        if real: os.environ['TAMBORA_FINAL_REALTIME'] = real
        if kv.get('mode', 'anim') == 'anim': bpy.ops.render.render(animation=True)
        else:  # what a script does that renders frame by frame: every frame a still
            for f in range(sc.frame_start, N + 1, step): sc.frame_set(f); r.filepath = str(out / f'frame_{f:04d}'); bpy.ops.render.render(write_still=True)
    finally: bpy.app.handlers.render_pre.remove(pre); bpy.app.handlers.render_post.remove(post); engine.jumped, engine.LIVE_FRAMES = keep; os.environ.pop('TAMBORA_FINAL_REALTIME', None)
    return frames


if MAIN:
    kv = dict(x.split('=', 1) for x in sys.argv[sys.argv.index('--') + 1:]); tambora.register(); N = int(kv.get('frames', 16)); run(kv); print('FLICKDONE', flush=True)
