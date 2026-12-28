"""Runs in a windowed Blender: does what comes to its mind for a while. t_stress.py -- SECONDS SEED. Edits, undo, other shading, other tiers, renders and stopping them, other files and scenes, all in a random
order and often in the middle of the one before. Blender must neither crash nor stand still, the view must not fail, and at the end it must show what reading the scene anew gives.
A line ACT is printed before everything it does: after a crash the last ones tell what to look at, and the same seed does the same again."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from window import *
import random, threading, tempfile
from mathutils import Quaternion, Vector
tambora.register()
from tambora import engine, context as ctxs, binding as B
SECONDS, SEED = (float(x) for x in sys.argv[sys.argv.index('--') + 1:][:2]); R = random.Random(int(SEED)); D = bpy.data; T0 = time.time(); TMP = tempfile.mkdtemp(prefix='tambora_stress_'); ONLY = os.environ.get('STRESS_ONLY', '').split(); EEVEE = not os.environ.get('STRESS_NO_EEVEE')  # it compiles its own shaders on the window's thread, for many seconds
ENGINE = os.environ.get('STRESS_ENGINE', 'TAMBORA')  # the same with another engine: whose fault is it?
if ENGINE == 'CYCLES': import addon_utils; addon_utils.enable('cycles')
now = ['start']; beat = [time.time()]; gaps = {}; where = {}; fails = []; main = threading.main_thread().ident
engine.SLICE = R.choice((0., .005, .02, .08))


def dog():
    """Where the window's thread is while it stands still"""
    told = again = 0
    while True:
        time.sleep(.05); gap = time.time() - beat[0]; threads = {t.ident: t.name for t in threading.enumerate()}
        if gap > 1: f = sys._current_frames().get(main); where[now[0]] = f'{gap:.1f} s: ' + (' < '.join(f'{os.path.basename(x.filename)}:{x.lineno} {x.name}' for x in reversed(traceback.extract_stack(f)[-6:])) if f else 'no Python')
        if gap > 3 and beat[0] != told: told = beat[0]; print('LONG', now[0], *(f'\nLONG   {threads.get(i, i)}: ' + ' < '.join(f'{os.path.basename(x.filename)}:{x.lineno} {x.name}' for x in reversed(traceback.extract_stack(f)[-9:])) for i, f in sys._current_frames().items()), flush=True)
        if gap > 3 and os.environ.get('STRESS_NATIVE') and time.time() > again: again = time.time() + 3; ctypes.CDLL(None).pthread_kill(ctypes.c_ulong(main), 50)  # a library loaded before Blender prints the call stack
        if gap > 60: print('STANDS STILL', now[0], where.get(now[0]), flush=True); os._exit(9)

def tick(): t = time.time(); gaps[now[0]] = max(gaps.get(now[0], 0), t - beat[0]); beat[0] = t; return .01


def failed(self, e): fails.append((now[0], f'{type(e).__name__}: {e}')); return o_fail(self, e)
o_fail = engine.TamboraRender._view_fail; engine.TamboraRender._view_fail = failed
S = lambda: bpy.context.window_manager.windows[0].scene
def over(): w, a, r, v = view(); return bpy.context.temp_override(window=w, area=a, region=r)
def objects(*types): return [o for o in S().objects if not types or o.type in types]
def pick(*types): v = objects(*types); return R.choice(v) if v else None
def vec(a): return Vector((R.uniform(-a, a), R.uniform(-a, a), R.uniform(-a, a)))
def jobs(): return bpy.app.is_job_running('RENDER')


# What it can do. Each returns None, or a text when there is nothing to do it with ---------------------------------------
def shading(): view()[3].shading.type = R.choice(('RENDERED',) * 5 + ('SOLID', 'WIREFRAME', 'MATERIAL')) if EEVEE else R.choice(('RENDERED', 'RENDERED', 'SOLID'))
def tier(): S().tambora.preview_tier = R.choice(('RASTER', 'ULTRA', 'HYBRID', 'HYBRID', 'FULL'))
def denoiser(): t = S().tambora; t.preview_denoiser = R.choice([i.identifier for i in t.bl_rna.properties['preview_denoiser'].enum_items] or ['AUTO'])
def upscaling(): S().tambora.upscaling = R.choice(('OFF', 'OFF', 'PERFORMANCE', 'QUALITY'))
def orbit(): r = view()[3].region_3d; r.view_rotation = Quaternion([R.uniform(-1, 1) for _ in range(4)]).normalized()
def look(): view()[3].region_3d.view_perspective = R.choice(('PERSP', 'ORTHO', 'CAMERA'))
def lens(): c = S().camera; c and setattr(c.data.dof, 'use_dof', R.random() < .5); c and setattr(c.data, 'lens', R.uniform(10, 100))
def primitive():
    with over():
        if bpy.context.mode != 'OBJECT': bpy.ops.object.mode_set(mode='OBJECT')
        R.choice((lambda: bpy.ops.mesh.primitive_cube_add(location=vec(5)), lambda: bpy.ops.mesh.primitive_uv_sphere_add(segments=R.choice((8, 64, 256)), location=vec(5)), lambda: bpy.ops.mesh.primitive_monkey_add(location=vec(5)), lambda: bpy.ops.mesh.primitive_grid_add(x_subdivisions=300, y_subdivisions=300, size=20, location=(0, 0, -3))))()
def many():
    me = D.meshes.new_from_object(R.choice(objects('MESH'))) if objects('MESH') else D.meshes.new('none')
    for i in range(40): o = D.objects.new('many', me if i % 2 else me.copy()); o.location = vec(8); o.scale = (.2,) * 3; S().collection.objects.link(o)
def delete(): o = pick(); return 'nothing' if o is None or len(objects()) < 3 else D.objects.remove(o)
def delete_all_but_few(): [D.objects.remove(o) for o in objects('MESH')[6:]]
def purge(): D.orphans_purge(do_recursive=True)
def duplicate():
    o = pick()
    if o is None: return 'nothing'
    c = o.copy(); c.location += vec(3); S().collection.objects.link(c)
    if R.random() < .5 and c.data: c.data = o.data.copy()
def move(): o = pick(); return 'nothing' if o is None else setattr(o, 'location', vec(6))
def scale(): o = pick('MESH'); return 'nothing' if o is None else setattr(o, 'scale', R.choice(((1, 1, 1), (-1, 1, 1), (0, 0, 0), (1, 1, 0), (.01, 3, 1), (2, 2, 2))))
def vertex():
    o = pick('MESH')
    if o is None or o.mode != 'OBJECT' or not len(o.data.vertices): return 'nothing'
    for v in list(o.data.vertices)[:R.choice((1, 50))]: v.co += vec(.3)
    o.data.update()
def edit_mode():
    o = pick('MESH')
    if o is None: return 'nothing'
    with over():
        if bpy.context.mode != 'OBJECT': bpy.ops.object.mode_set(mode='OBJECT'); return
        if o.name not in bpy.context.view_layer.objects or o.hide_get() or o.hide_viewport or len(o.data.polygons) > 9999: return 'nothing'
        bpy.context.view_layer.objects.active = o; o.select_set(True); bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT'); R.choice((lambda: bpy.ops.mesh.subdivide(), lambda: bpy.ops.mesh.delete(type='FACE'), lambda: None))()
def modifier():
    o = pick('MESH')
    if o is None: return 'nothing'
    if o.modifiers and R.random() < .5: o.modifiers.remove(o.modifiers[0]); return
    m = o.modifiers.new('m', R.choice(('SUBSURF', 'ARRAY', 'SOLIDIFY', 'TRIANGULATE', 'DECIMATE')))
    if m and m.type == 'SUBSURF': m.levels = R.randint(0, 3)
def hair():
    o = pick('MESH')
    if o is None or len(o.data.polygons) > 9999: return 'nothing'
    if o.particle_systems: o.modifiers.remove(next(m for m in o.modifiers if m.type == 'PARTICLE_SYSTEM')); return
    s = o.modifiers.new('hair', 'PARTICLE_SYSTEM').particle_system.settings; s.type = 'HAIR'; s.count = R.choice((10, 900)); s.hair_length = .3
def tree():
    m = R.choice([x for x in D.materials if x.node_tree] or [None]); return (m, m.node_tree, next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)) if m else (None,) * 3
def material(): o = pick('MESH'); m = D.materials.new('mat'); m.use_nodes = True; return 'nothing' if o is None else (o.data.materials.append(m) if not o.data.materials else o.data.materials.__setitem__(0, R.choice(list(D.materials))))
def value():
    m, t, b = tree()
    if b is None: return 'nothing'
    i = R.choice(('Base Color', 'Roughness', 'Metallic', 'Alpha', 'Transmission Weight', 'Subsurface Weight', 'Emission Strength', 'IOR')); s = b.inputs[i]; s.default_value = [R.random() for _ in range(4)] if i == 'Base Color' else R.random() * (3 if i in ('IOR', 'Emission Strength') else 1)
def node():
    m, t, b = tree()
    if b is None: return 'nothing'
    if len(t.nodes) > 6: t.nodes.remove(R.choice([n for n in t.nodes if n is not b])); return
    n = t.nodes.new(R.choice(('ShaderNodeTexNoise', 'ShaderNodeTexImage', 'ShaderNodeTexChecker', 'ShaderNodeNewGeometry', 'ShaderNodeAttribute', 'ShaderNodeBump', 'ShaderNodeTexVoronoi', 'ShaderNodeObjectInfo')))
    if n.type == 'TEX_IMAGE' and D.images: n.image = R.choice(list(D.images))
    t.links.new(n.outputs[0], b.inputs['Normal' if n.type == 'BUMP' else R.choice(('Base Color', 'Roughness', 'Alpha'))])
def delete_material(): m = R.choice(list(D.materials) or [None]); return 'nothing' if m is None else D.materials.remove(m)
def image():
    k = R.choice(('new', 'pack', 'unpack', 'paint', 'delete')); im = R.choice([i for i in D.images if i.type == 'IMAGE'] or [None])
    if k == 'new' or im is None: i = D.images.new('img', R.choice((8, 600)), 64, float_buffer=R.random() < .3); i.generated_type = 'COLOR_GRID'
    elif k == 'pack': im.pack()
    elif k == 'unpack': im.packed_file and im.unpack(method='REMOVE')
    elif k == 'paint' and im.size[0]: im.pixels[0] = R.random(); im.update()
    else: D.images.remove(im)
def lamp():
    o = pick('LIGHT')
    if o is None or R.random() < .3: S().collection.objects.link(D.objects.new('lamp', D.lights.new('lamp', R.choice(('POINT', 'SUN', 'SPOT', 'AREA'))))); return
    o.data.energy = R.uniform(0, 500); R.random() < .3 and setattr(o.data, 'type', R.choice(('POINT', 'SUN', 'SPOT', 'AREA')))
def world(): s = S(); s.world = s.world or D.worlds.new('world'); s.world.color = [R.random() for _ in range(3)]
def hide(): o = pick(); return 'nothing' if o is None or o.name not in bpy.context.view_layer.objects else o.hide_set(not o.hide_get())
def collection():
    c = R.choice(list(D.collections) or [None])
    if c is None or R.random() < .4: c = D.collections.new('c'); S().collection.children.link(c); [c.objects.link(o) for o in objects()[:3]]; return
    if R.random() < .4: o = D.objects.new('instance', None); o.instance_type = 'COLLECTION'; o.instance_collection = c; S().collection.objects.link(o); return
    c.hide_viewport = not c.hide_viewport
def frame(): S().frame_set(R.randint(1, 50))
def play():
    with over(): bpy.ops.screen.animation_play()
def key(): o = pick(); o and (o.keyframe_insert('location', frame=R.randint(1, 50)), setattr(o, 'location', vec(5)), o.keyframe_insert('location', frame=R.randint(1, 50)))
def push():
    with over(): bpy.ops.ed.undo_push(message='step')
def undo():
    with over(): bpy.ops.ed.undo()
def redo():
    with over(): bpy.ops.ed.redo()
def render():
    if jobs(): return 'busy'
    s = S(); s.render.engine = ENGINE; s.render.resolution_x, s.render.resolution_y = R.choice(((64, 48), (400, 300), (1280, 720))); s.render.use_persistent_data = R.random() < .3; s.render.use_motion_blur = R.random() < .2; s.tambora.tier = R.choice(('RASTER', 'ULTRA', 'HYBRID', 'FULL'))
    if not s.camera: s.collection.objects.link(D.objects.new('Cam', D.cameras.new('Cam'))); s.camera = s.objects[-1]
    with over(): bpy.ops.render.render('INVOKE_DEFAULT', animation=R.random() < .2)
def stop(): return press_escape() if jobs() else 'no render'
def file():
    p = f'{TMP}/{R.randint(0, 2)}.blend'
    if jobs(): return 'busy'
    if R.random() < .5 or not os.path.exists(p): bpy.ops.wm.save_as_mainfile(filepath=p, copy=True); return
    with over(): bpy.ops.wm.open_mainfile(filepath=p, load_ui=False)
def new_file():
    if jobs() or R.random() < .6: return 'not now'
    with over(): bpy.ops.wm.read_homefile(use_factory_startup=True, load_ui=False)
    start()
def scene():
    if jobs(): return 'busy'
    w = bpy.context.window_manager.windows[0]; k = R.random()
    if len(D.scenes) > 1 and k < .4: D.scenes.remove(R.choice([s for s in D.scenes])); return
    if len(D.scenes) > 1 and k < .8: w.scene = R.choice(list(D.scenes)); return
    s = S().copy() if k < .9 else D.scenes.new('other'); s.render.engine = ENGINE; w.scene = s
def other_engine(): S().render.engine = R.choice(('BLENDER_WORKBENCH', 'BLENDER_EEVEE' if EEVEE else ENGINE, ENGINE, ENGINE))
def back(): S().render.engine = ENGINE; view()[3].shading.type = 'RENDERED'
def area():
    w, a, r, v = view(); k = R.random()
    with over():
        if k < .3: bpy.ops.screen.area_split(direction=R.choice(('VERTICAL', 'HORIZONTAL')), factor=.4)
        elif k < .5 and sum(x.type == 'VIEW_3D' for x in w.screen.areas) > 1: bpy.ops.screen.area_close()
        elif k < .75: bpy.ops.screen.region_quadview()
        else: bpy.ops.screen.screen_full_area()
    if R.random() < .5:
        for x in bpy.context.window_manager.windows[0].screen.areas:
            if x.type == 'VIEW_3D': x.spaces[0].shading.type = 'RENDERED'
def simplify(): s = S().render; s.use_simplify = not s.use_simplify; s.simplify_subdivision = R.randint(0, 2)
def border(): r = S().render; r.use_border = not r.use_border; r.border_max_x = .5


ACTS = {shading: 4, tier: 2, denoiser: 1, upscaling: 1, orbit: 4, look: 1, lens: 1, primitive: 4, many: 2, delete: 3, delete_all_but_few: 1, purge: 1, duplicate: 3, move: 5, scale: 2, vertex: 3, edit_mode: 2, modifier: 3, hair: 1, material: 3, value: 4, node: 4, delete_material: 1, image: 3, lamp: 2, world: 1, hide: 2,
        collection: 2, frame: 2, play: 1, key: 1, push: 4, undo: 4, redo: 2, render: 2, stop: 3, file: 1, new_file: 1, scene: 1, other_engine: 1, back: 4, area: 1, simplify: 1, border: 1}


ALWAYS = stop, orbit, look, lens, shading, tier, denoiser, upscaling, move, value, world, border, simplify, play, push  # while a render runs. Blender crashes, with any engine, when a script adds or removes data then
FREE = undo, redo, push, stop, render, orbit, look, shading, play  # no step of their own


def start(): s = S(); s.render.engine = ENGINE; s.render.filepath = TMP + '/'; s.tambora.samples = 8; view()[3].shading.type = 'RENDERED'


def script():
    bpy.app.timers.register(tick, persistent=True); threading.Thread(target=dog, daemon=True).start(); start(); push(); acts = [a for a in ACTS if not ONLY or a.__name__ in ONLY]; weights = [ACTS[a] for a in acts]; n = 0; skipped = {}
    while time.time() - T0 < SECONDS:
        a = R.choices(acts, weights)[0]
        if a not in ALWAYS and jobs(): a = R.choice((stop, stop, orbit, move, value, border))
        now[0] = a.__name__; print(f'ACT {n} {time.time() - T0:.1f} {a.__name__}', flush=True)
        try: r = a()
        except (RuntimeError, ReferenceError, AttributeError, TypeError, ValueError, KeyError, IndexError) as e: r = f'{type(e).__name__}: {e}'
        if isinstance(r, str): skipped.setdefault(a.__name__, r.strip()[:120])
        if a not in FREE:  # as the interface does after every edit. Blender crashes, with any engine, when it undoes across changes that no step has recorded
            try: push()
            except RuntimeError: pass
        n += 1; yield R.choice((0., 0., .02, .05, .1, .4))
    now[0] = 'the end'; print('INFO\t', n, 'actions;', 'not done at least once:', skipped, flush=True)
    t = time.time()
    while jobs() and time.time() - t < 60: press_escape(); yield .3
    check('the last render ends', not jobs()); w = bpy.context.window_manager.windows[0]
    if bpy.context.screen.is_animation_playing: play()
    with over():
        if bpy.context.mode != 'OBJECT': bpy.ops.object.mode_set(mode='OBJECT')
    S().tambora.preview_tier = 'HYBRID'; view()[3].shading.type = 'SOLID'; S().render.engine = 'TAMBORA'; yield .5; ends = len(fails); view()[3].shading.type = 'RENDERED'; engine.last_view.clear(); yield from until(lambda: engine.last_view.get('instances') is not None, 20); yield .5
    check('the view comes back at the end', engine.last_view.get('instances') is not None and len(fails) == ends, (dict(engine.last_view), fails[ends:])); check('the view never failed', not fails, fails[:3])
    long = {k: round(v, 2) for k, v in sorted(gaps.items(), key=lambda x: -x[1]) if v > 1}; print('INFO\t longest standstills', {k: round(v, 2) for k, v in sorted(gaps.items(), key=lambda x: -x[1])[:8]}, flush=True)
    check('the window never stands still for long', not any(v > 10 for v in gaps.values()), (long, where)); check('no graphics card is left behind', len(ctxs._pool) <= 4, list(ctxs._pool))  # 10 s: up to 8.5 with Cycles in the same place, Blender's own work


drive(script)
