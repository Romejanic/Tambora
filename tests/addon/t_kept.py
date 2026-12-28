"""Final renders with Blender's Persistent Data: the scene is only read again as far as Blender reports edits (Exporter._edited). After every kind of edit the
library must have been sent what reading everything sends. A second exporter does that beside the one of the engine, from the same evaluated scene.
`way`: 'none' the list of instances was not read, 'short' only the edited objects were looked at, 'look' also where all instances stand, 'full' everything."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import addon_utils
from tambora import context
from tambora.export import Exporter, dna
tambora.register()
SAME = 'use_lights', 'use_world', 'hair_shape', 'use_sums', 'track', 'still', 'traced'


def state(e):
    a = e.array.copy(); mesh = {c.id: k for k, c in e.meshes.items() if c.id is not None}; name = {v.id: k for k, v in e.materials.entries.items()}; read = e.materials.particles(e.used_keys)
    rows = [(mesh.get(int(r['mesh'])), *(name.get(int(e.table[int(r['materialOffset']) + j])) for j in range(int(r['materialCount'])))) for r in a]; a['mesh'] = a['materialOffset'] = 0
    if not read:  # numbers of particles that no material asks for may be those of an earlier frame
        for f in a.dtype.names:
            if f.startswith('particle'): a[f] = 0
    p = Places(a); return dict(instances={f: a[f].tobytes() for f in a.dtype.names if f not in p}, places=p, held=held(e), what=rows, lights=Lamps(type(l).from_buffer_copy(l) for l in e.light_list), codes={k: (e.materials.entries[k].prog.code.tobytes(), e.materials.entries[k].attrs) for k in e.used_keys if k in e.materials.entries},
                meshes={k: (c.attrs, c.tris, c.verts, c.empty, c.sum) for k, c in e.meshes.items()}, world=bytes(e.world_desc), attributes=e.sent.get('attributes'), warnings=sorted(l.split(' (')[0] for l in e.warn.lines()), counts={k: e.stats[k] for k in ('instances', 'lights', 'meshes', 'triangles', 'instanced_triangles')})


class Beside:
    """Runs the second exporter whenever the engine reads a scene."""
    def __enter__(self):
        self.real = Exporter.steps; self.ctx = self.ref = None; self.log = []; me = self
        def steps(ex, dg, view, **k):
            if me.busy: return (yield from me.real(ex, dg, view, **k))
            me.busy = True; ways = []
            try:
                if me.ref is None or k.get('updated') is None:
                    if me.ctx is not None: me.ctx.close()
                    me.ctx = context.Context(); me.ref = Exporter(me.ctx); me.ref._edited = lambda *a: None
                def reread(*a): r = Exporter._reread(ex, *a); r is not None and (a[2] or a[3]) and ways[-1:] != ['look'] and ways.append('short'); return r
                def swept(*a): r = Exporter._swept(ex, *a); r is not None and ways.append('look'); return r
                ex.walk = lambda *a, **q: (ways.append('full'), Exporter.walk(ex, *a, **q))[1]; ex._reread, ex._swept = reread, swept
                try: yield from me.real(ex, dg, view, **k)
                finally: del ex.walk, ex._reread, ex._swept
                [setattr(me.ref, n, getattr(ex, n)) for n in SAME]; me.ref.sync(dg, view, **{**k, 'progress': lambda f, t: None, 'engine': k.get('engine')}); me.log.append((ways[-1] if ways else 'none', state(ex), state(me.ref)))
            finally: me.busy = False
        self.busy = False; Exporter.steps = steps; return self
    def __exit__(self, *a):
        Exporter.steps = self.real
        if self.ctx is not None: self.ctx.close()


def step(b, name, fn=None, way=None, changes=True):
    """changes: whether the edit has to show in what is sent, None: either."""
    old = b.log[-1][1] if b.log else None
    if fn is not None: fn()
    n = len(b.log); render()
    if len(b.log) != n + 1: return check(f'{name}: one read per render', False, len(b.log) - n)
    how, x, y = b.log[-1]; bad = [k if k != 'instances' else 'instances ' + ' '.join(f for f in x[k] if x[k][f] != y[k].get(f)) for k in x if x[k] != y[k]] + [(q, x['meshes'].get(q), y['meshes'].get(q)) for q in (*x['meshes'], *(q for q in y['meshes'] if q not in x['meshes'])) if x['meshes'].get(q) != y['meshes'].get(q)][:3] + ['places ' + ' '.join(x['places'].far(y['places']))] * (x['places'] != y['places']) + ['the library holds others'] * (not x['held'])
    check(f'{name}: the same as reading everything ({how})', not bad, bad)
    if way is not None: check(f'{name}: {way}', how in way.split(' or '), how)
    if old is not None and fn is not None and changes is not None: check(f'{name}: ' + ('the edit arrives' if changes else 'nothing else is sent'), (old != x) == changes, [k for k in x if x[k] != old[k]])


def base():
    sc = reset(); addon_utils.enable('cycles'); sc.tambora.tier = 'HYBRID'; sc.render.use_persistent_data = True; sc.render.resolution_x = sc.render.resolution_y = 32; D = bpy.data; camera(sc); sc.world = D.worlds.new('W'); sc.world.use_nodes = True
    def material(name): m = D.materials.new(name); m.use_nodes = True; return m, next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    m1, b1 = material('one'); m2, b2 = material('two'); bpy.ops.mesh.primitive_cube_add(); cube = bpy.context.object; cube.name = 'cube'; me = cube.data; me.materials.append(m1)
    A, C, I = D.collections.new('A'), D.collections.new('C'), D.collections.new('I'); [sc.collection.children.link(c) for c in (A, C)]
    def ob(n, data, c, loc=(0, 0, 0)): o = D.objects.new(n, data); c.objects.link(o); o.location = loc; return o
    a, b = ob('a', me, A, (-3, 0, 0)), ob('b', me, C, (3, 0, 0)); i1 = ob('i1', me, I); e = [ob(f'e{k}', None, sc.collection, (k * 2, 5, 0)) for k in range(3)]
    for x in e: x.instance_type = 'COLLECTION'; x.instance_collection = I
    ball = ob('ball', D.meshes.new_from_object(cube), sc.collection, (0, 3, 0)); ball.data.materials.clear(); ball.data.materials.append(m2); ball.modifiers.new('s', 'SUBSURF').render_levels = 1
    lamp = ob('lamp', D.lights.new('lamp', 'POINT'), sc.collection, (0, 0, 5)); return sc, D, dict(m1=m1, m2=m2, b1=b1, b2=b2, cube=cube, me=me, A=A, C=C, I=I, a=a, b=b, i1=i1, e=e, ball=ball, lamp=lamp, ob=ob)


def S(o, k, v): return lambda: setattr(o, k, v)


def edits():
    sc, D, n = base(); vl = sc.view_layers[0]; lc = lambda x: vl.layer_collection.children[x]; b, a, cube, me, ball, lamp, cam = *(n[k] for k in ('b', 'a', 'cube', 'me', 'ball', 'lamp')), sc.camera
    bg = sc.world.node_tree.nodes['Background'].inputs
    with Beside() as z:
        t = lambda *k, **q: step(z, *k, **q)
        t('start', way='full'); t('nothing', way='none'); t('noise seed', S(sc.cycles, 'seed', 5), 'none', False)
        t('camera moved', S(cam, 'location', (0, -9, 2)), 'none', False); t('camera lens', S(cam.data, 'lens', 40.), 'none', False); t('world strength', lambda: setattr(bg[1], 'default_value', 2.), 'none'); t('and nothing', way='none')
        t('object moved', S(a, 'location', (-3, 1, 0)), 'short'); t('the render after a move', way='none'); t('mirrored', S(a, 'scale', (-1, 1, 1)), 'short'); t('lamp moved', S(lamp, 'location', (1, 0, 5)), 'short'); t('instancer moved', S(n['e'][1], 'location', (2, 6, 0)), 'short')
        rig, path = n['ob']('rig', None, sc.collection), n['ob']('path', D.curves.new('path', 'CURVE'), sc.collection); line = path.data.splines.new('POLY'); line.points.add(1); line.points[1].co = (0, 3, 0, 1); path.data.dimensions = '3D'; path.data.use_path = True; cam.parent = rig; f = rig.constraints.new('FOLLOW_PATH'); f.target = path; f.use_fixed_location = True
        t('camera on a rig', way='full'); t('camera carried by a rig', S(rig, 'location', (0, 0, 1)), 'none', False); t('along a path', S(f, 'offset_factor', .5), 'none', False); t('path edited', lambda: setattr(line.points[1], 'co', (0, 4, 0, 1)), None, None); t('aperture', lambda: (setattr(cam.data.dof, 'use_dof', True), setattr(cam.data.dof, 'aperture_fstop', 1.)), 'none', False)
        t('lamp power', S(lamp.data, 'energy', 77.)); t('material value', lambda: setattr(n['b1'].inputs['Roughness'], 'default_value', .2)); t('material of a subdivided object', lambda: setattr(n['b2'].inputs['Roughness'], 'default_value', .2))
        for k, v in (('visible_camera', False), ('is_shadow_catcher', True), ('is_holdout', True), ('pass_index', 4), ('color', (1, .5, .2, 1)), ('shadow_terminator_geometry_offset', .4), ('name', 'renamed')):
            old = getattr(b, k); old = old if isinstance(old, (bool, int, str, float)) else tuple(old); t(f'object {k}', S(b, k, v)); t(f'object {k} back', S(b, k, old))
        t('hidden', S(b, 'hide_render', True), 'full'); t('while one is hidden, another moves', S(a, 'location', (-3, 2, 0)), 'short'); t('shown', S(b, 'hide_render', False), 'full')
        t('instanced object hidden', S(n['i1'], 'hide_render', True), 'full'); t('and shown', S(n['i1'], 'hide_render', False), 'full')
        for k in ('hide_render',): t('collection hidden', S(n['C'], k, True), 'full'); t('collection shown', S(n['C'], k, False), 'full')
        for k in ('exclude', 'holdout', 'indirect_only'): t(f'layer collection {k}', lambda: setattr(lc('C'), k, True), 'full'); t(f'layer collection {k} back', lambda: setattr(lc('C'), k, False), 'full')
        t('material override', S(vl, 'material_override', n['m2']), 'full'); t('override gone', S(vl, 'material_override', None), 'full'); t('solid objects off', S(vl, 'use_solid', False), 'full'); t('and on', S(vl, 'use_solid', True), 'full'); t('sky off', S(vl, 'use_sky', False), 'none'); t('sky on', S(vl, 'use_sky', True), 'none')
        t('slot of the mesh', lambda: me.materials.__setitem__(0, n['m2']), 'full'); t('slot of the object', lambda: (setattr(b.material_slots[0], 'link', 'OBJECT'), setattr(b.material_slots[0], 'material', n['m1'])), 'full')
        t('mesh edited', lambda: (setattr(me.vertices[0].co, 'x', 3.), me.update())); t('modifier added', lambda: b.modifiers.new('d', 'DISPLACE'), 'full'); t('its strength', lambda: setattr(b.modifiers['d'], 'strength', .3), 'look')
        t('parent', S(b, 'parent', a), 'full'); t('parent moved', S(a, 'location', (-3, 0, 1)), 'short'); t('light linking', lambda: setattr(lamp.light_linking, 'receiver_collection', n['A']), 'full'); t('a new member of the linked set', lambda: n['A'].objects.link(ball), 'full')
        t('object into the instanced collection', lambda: n['I'].objects.link(D.objects.new('i2', me)), 'full'); t('object out of it', lambda: n['I'].objects.unlink(n['i1']), 'full'); t('another collection for an instancer', S(n['e'][0], 'instance_collection', n['A']), 'full'); t('offset of a collection', S(n['A'], 'instance_offset', (1, 0, 0)))
        t('other mesh', S(cube, 'data', ball.data), 'full'); t('deleted', lambda: D.objects.remove(cube), 'full'); t('one out, one in', lambda: (D.objects.remove(b), n['ob']('new', me, sc.collection, (1, 1, 1))), 'full'); t('picture size', S(sc.render, 'resolution_x', 40), 'none', False)
        t('nothing again', way='none')
        t('an attribute of the object', lambda: (lambda x: (setattr(x, 'attribute_type', 'OBJECT'), setattr(x, 'attribute_name', 'color'), n['m2'].node_tree.links.new(x.outputs[0], n['b2'].inputs[0])))(n['m2'].node_tree.nodes.new('ShaderNodeAttribute'))); t('object colour in use', S(a, 'color', (.3, .1, .9, 1))); t('unchanged with an attribute', way='none')


def settings():
    """Settings of the scene and the view layer. Blender reports the scene for each of them, for objects that come or go too: see dna.marks."""
    sc, D, n = base(); r = sc.render; vl = sc.view_layers[0]; a, b = n['a'], n['b']
    with Beside() as z:
        t = lambda *k, **q: step(z, *k, **q); t('start', way='full')
        for name, o, k, v in (('file name', r, 'filepath', '/tmp/x'), ('exposure', sc.view_settings, 'exposure', .5), ('look', sc.view_settings, 'view_transform', 'Standard'), ('transparent film', r, 'film_transparent', True), ('last frame', sc, 'frame_end', 77), ('compression', r.image_settings, 'compression', 7),
                              ('border', r, 'use_border', True), ('border size', r, 'border_max_x', .7), ('a pass', vl, 'use_pass_z', True), ('dither', r, 'dither_intensity', .5), ('gravity', sc, 'gravity', (0, 0, -5)), ('strand type', r, 'hair_type', 'STRIP')): t(name, S(o, k, v), 'none', False)
        t('a setting and a move', lambda: (setattr(r, 'filepath', '/tmp/y'), setattr(a, 'location', (-3, 1, 0))), 'short'); t('a setting and an object less', lambda: (setattr(r, 'filepath', '/tmp/z'), setattr(b, 'hide_render', True)), 'full'); t('a setting and an object more', lambda: (setattr(sc.view_settings, 'exposure', .1), setattr(b, 'hide_render', False)), 'full')
        t('a setting and a holdout', lambda: (setattr(r, 'filepath', '/tmp/w'), setattr(vl.layer_collection.children['C'], 'holdout', True)), 'full'); t('a setting and none', lambda: (setattr(r, 'filepath', '/tmp/v'), setattr(vl.layer_collection.children['C'], 'holdout', False)), 'full')
        t('meshes off', S(vl, 'use_solid', False), 'full'); t('meshes on', S(vl, 'use_solid', True), 'full'); t('volumes off', S(vl, 'use_volumes', False), 'full', False); t('volumes on', S(vl, 'use_volumes', True), 'full', False)
        a.lightgroup = 'g'; t('an object asks for a light group', S(a, 'pass_index', 2)); vl.lightgroups.add(name='g'); t('the group is there', S(r, 'filepath', '/tmp/u'), 'full'); t('and nothing', way='none')
        t('simplify', S(r, 'use_simplify', True), 'full', None); t('subdivision by simplify', S(r, 'simplify_subdivision_render', 0), 'full'); t('no simplify', S(r, 'use_simplify', False), 'full')
        def read(k): x = n['m1'].node_tree.nodes.new('ShaderNodeAttribute'); x.attribute_type = 'VIEW_LAYER'; x.attribute_name = k; n['m1'].node_tree.links.new(x.outputs['Fac'], n['b1'].inputs['Roughness']); return x
        sc['wet'] = .2; t('a material reads a property of the scene', lambda: read('wet')); t('the property changes', lambda: (sc.__setitem__('wet', .7), sc.update_tag()), 'full'); t('a file name, the property stays', S(r, 'filepath', '/tmp/t'), 'none', False)
        t('property and an object less', lambda: (sc.__setitem__('wet', .9), setattr(b, 'hide_render', True)), 'full'); t('one of the view layer goes first', lambda: (vl.__setitem__('wet', .4), sc.update_tag()), 'full')
        t('a material reads a setting', lambda: read('view_settings.exposure')); t('the setting changes', S(sc.view_settings, 'exposure', .3), 'none'); bg = sc.world.node_tree.nodes['Background']; x = sc.world.node_tree.nodes.new('ShaderNodeAttribute'); x.attribute_type = 'VIEW_LAYER'; x.attribute_name = 'cycles.film_exposure'; sc.cycles.film_exposure = 3.
        t('the world reads one', lambda: sc.world.node_tree.links.new(x.outputs['Fac'], bg.inputs['Strength'])); t('it changes', lambda: (setattr(sc.cycles, 'film_exposure', 2.), setattr(r, 'filepath', '/tmp/s')), 'none'); t('and nothing again', way='none')
        # what is driven by a property of the scene. In Blender's panels an edit of such a property, or of any setting of an add-on, leaves the marks 0 and 1 as well: set here by hand
        def driven(o, path, text, k, *i): d = o.driver_add(path, *i).driver; d.type = 'SCRIPTED'; d.expression = text; v = d.variables.new(); v.name = 'x'; v.type = 'SINGLE_PROP'; q = v.targets[0]; q.id_type = 'SCENE'; q.id = sc; q.data_path = f'["{k}"]'
        for k in 'pqs': sc[k] = 0
        driven(b, 'hide_render', 'x > 0', 'p'); driven(a, 'location', 'x * 2 - 3', 'q', 0); m = n['ball'].modifiers.new('d', 'DISPLACE'); driven(m, 'strength', 'x * .1', 's'); t('drivers', changes=None); t('drivers, nothing', way='none'); real = dna.marks; count = [0]
        def panel(k, v): count[0] += 1; sc[k] = v; r.filepath = f'/tmp/p{count[0]}'
        dna.marks = lambda i: (lambda m: m if m is None or not m & dna.COPIED else m | 3)(real(i))
        try:
            t('panel: a setting that moves nothing', lambda: panel('unused', 1), None, False); t('panel: hides an object', lambda: panel('p', 1)); t('panel: shows it', lambda: panel('p', 0)); t('panel: moves one', lambda: panel('q', 1)); t('panel: shapes one', lambda: panel('s', 3)); t('panel: hides one and moves another', lambda: (panel('p', 1), panel('q', 2)))
            vl.pop('wet', None); read('wet'); t('a material reads the property again', None); t('panel: a property that a material reads', lambda: panel('wet', .6)); t('panel: and once more', lambda: panel('wet', .8))
        finally: dna.marks = real


def frames():
    """What changes with the frame: keys and drivers."""
    sc, D, n = base(); b, a, cam = n['b'], n['a'], sc.camera
    def key(o, path, v, w, f=2): setattr(o, path, v); o.keyframe_insert(path, frame=1); setattr(o, path, w); o.keyframe_insert(path, frame=f)
    def script(o, path, text, *i): d = o.driver_add(path, *i).driver; d.type = 'SCRIPTED'; d.expression = text
    with Beside() as z:
        t = lambda name, f, way=None, changes=True: step(z, name, lambda: sc.frame_set(f), way, changes)
        sc.frame_set(1); step(z, 'start'); t('another frame, nothing keyed', 2, 'none', False)
        key(cam, 'location', (0, -9, 2), (0, -8, 2), 9); t('camera flight', 1, None, None); [t(f'camera flight, frame {f}', f, 'none', False) for f in (2, 3, 4)]
        key(a, 'location', (-3, 0, 0), (-3, 4, 0), 9); t('keyed object', 1, None, None); [t(f'keyed object, frame {f}', f, 'short') for f in (2, 3)]
        for p, v, w in (('hide_render', False, True), ('visible_camera', True, False), ('is_holdout', False, True), ('pass_index', 1, 2), ('is_shadow_catcher', False, True)):
            key(b, p, v, w); t(f'keyed {p}, before', 1, None, None); t(f'keyed {p}, after', 2); t(f'keyed {p}, back', 1); b.animation_data_clear(); setattr(b, p, v)
        a.animation_data_clear(); script(b, 'hide_render', 'frame > 1'); t('driven visibility, before', 1, None, None); t('driven visibility, after', 2); t('driven visibility, back', 1); b.driver_remove('hide_render'); b.hide_render = False
        script(b, 'pass_index', 'frame'); t('driven pass index', 3); t('driven pass index, next frame', 4); b.driver_remove('pass_index'); script(b, 'location', 'frame * 2', 0); t('driven place', 5); t('driven place, next frame', 6, 'short'); b.driver_remove('location', 0)
        script(n['b1'].inputs['Roughness'], 'default_value', 'frame / 20'); t('driven material', 7); t('driven material, next frame', 8)
        w = sc.world.node_tree.nodes['Background'].inputs[1]; w.default_value = 1; w.keyframe_insert('default_value', frame=8); w.default_value = 3; w.keyframe_insert('default_value', frame=12); t('keyed world', 9); t('keyed world, next frame', 10)
        n['b1'].inputs['Roughness'].driver_remove('default_value'); w.id_data.animation_data_clear()
        k = n['ball'].shape_key_add(name='Basis') and n['ball'].shape_key_add(name='K'); [setattr(p, 'co', p.co * 1.5) for p in k.data]; key(k, 'value', 0., 1., 20); t('shape key', 11); t('shape key, next frame', 12)
        cam2 = n['ob']('cam2', cam.data, sc.collection, (0, -9, 3)); cam.animation_data_clear(); sc.timeline_markers.new('a', frame=1).camera = cam; sc.timeline_markers.new('b', frame=14).camera = cam2; t('camera marker, before', 13, None, None); t('camera marker, after', 14, None, None); t('after the cut', 15, None, None)


def steered():
    """A scene with an animation of its own, which Blender therefore reports in every render, and adaptive subdivision, which goes by the camera and by settings that are not reported."""
    sc, D, n = base(); b, a, cam, c = n['b'], n['a'], sc.camera, sc.cycles; layer = sc.view_layers[0].layer_collection.children['C']
    with Beside() as z:
        t = lambda *k, **q: step(z, *k, **q); at = lambda f: lambda: sc.frame_set(f)
        def key(path, v, w): o, _, k = path.rpartition('.'); o = sc.path_resolve(o); [(setattr(o, k, x), sc.keyframe_insert(path, frame=f)) for x, f in ((v, 1), (w, 9))]
        t('start', way='full'); key('view_settings.exposure', 0, 1); t('exposure keyed', at(1), None, None); [t(f'keyed exposure, frame {f}', at(f), 'none', False) for f in (2, 3)]; t('keyed exposure, nothing', way='none')
        d = sc.driver_add('cycles.seed').driver; d.type = 'SCRIPTED'; d.expression = 'frame'; t('seed driven', at(4), None, None); [t(f'driven seed, frame {f}', at(f), 'none', False) for f in (5, 6)]; sc.animation_data.action = None; t('driver alone', at(7), None, None); t('driver alone, next frame', at(8), 'none', False)
        t('driver alone, an object moves', S(a, 'location', (-3, 1, 0)), 'short'); t('driver alone, one is hidden', S(b, 'hide_render', True), 'full'); t('driver alone, and shown', S(b, 'hide_render', False), 'full'); t('driver alone, catcher', S(b, 'is_shadow_catcher', True)); t('driver alone, exposure by hand', S(sc.view_settings, 'exposure', .5), 'none', False)
        for k in ('exclude', 'holdout', 'indirect_only'): t(f'driver alone, layer collection {k}', lambda: setattr(layer, k, True), 'full'); t(f'driver alone, layer collection {k} back', lambda: setattr(layer, k, False), 'full')
        t('driver alone, simplify', S(sc.render, 'use_simplify', True), 'full', None); sc.render.use_simplify = False; key('render.simplify_subdivision_render', 0, 6); t('keyed simplify', at(1), None, None); t('keyed simplify, next frame', at(2), 'full', None); sc.animation_data_clear()
        m = n['ball'].modifiers['s']; m.use_adaptive_subdivision = True; m.adaptive_pixel_size = 4.; t('adaptive subdivision'); t('adaptive, nothing', way='none'); t('adaptive, the camera moves', S(cam, 'location', (0, -9, 2)), 'none'); t('adaptive, nothing again', way='none')
        for k, v in (('dicing_rate', 3.), ('max_subdivisions', 5), ('offscreen_dicing_scale', 2.)): t(f'adaptive, {k}', S(c, k, v), 'none')
        t('adaptive, camera and a material', lambda: (setattr(cam, 'location', (0, -8, 2)), setattr(n['b1'].inputs['Roughness'], 'default_value', .3)), 'short'); t('adaptive, camera and another object', lambda: (setattr(cam, 'location', (0, -7, 2)), setattr(a, 'pass_index', 3)), 'short'); t('adaptive, the object itself moves', S(n['ball'], 'location', (0, 4, 0)))
        t('by edge length', S(m, 'adaptive_space', 'OBJECT')); t('by edge length, the camera moves', S(cam, 'location', (0, -6, 2)), 'none', False); t('no longer adaptive', S(m, 'use_adaptive_subdivision', False)); t('no longer adaptive, the camera moves', S(cam, 'location', (0, -9, 2)), 'none', False)
        sc.frame_set(1); bpy.ops.object.select_all(action='DESELECT'); a.select_set(True); bpy.context.view_layer.objects.active = a; bpy.ops.rigidbody.world_add(); bpy.ops.rigidbody.object_add(); t('physics', None, None); t('physics, nothing', way='short')  # reported as moved in every render
        for f in (2, 3, 4): t(f'falling, frame {f}', at(f), 'short')
        t('falling, the same frame again', way='short')


def scattered():
    """Particles, which Blender evaluates again in every frame, and geometry nodes."""
    sc, D, n = base(); me = n['me']; bpy.ops.mesh.primitive_grid_add(size=6, x_subdivisions=8, y_subdivisions=8, location=(0, 0, -2)); g = bpy.context.object; g.name = 'ground'; g.data.materials.append(n['m1'])
    ps = g.modifiers.new('p', 'PARTICLE_SYSTEM').particle_system.settings; ps.count = 30; ps.frame_start = ps.frame_end = 1; ps.lifetime = 500; ps.physics_type = 'NO'; ps.render_type = 'OBJECT'; ps.instance_object = n['ball']; ps.particle_size = .1; sc.frame_set(3)
    with Beside() as z:
        t = lambda *k, **q: step(z, *k, **q)
        t('start', way='full'); t('particles that stand still', way='none'); t('in the next frame', lambda: sc.frame_set(4), 'none', False); t('camera moved', S(sc.camera, 'location', (0, -9, 3)), 'none', False)
        t('another object moved', S(n['a'], 'location', (-3, 1, 1)), 'short'); t('after that', way='none'); t('the placed object scaled', S(n['ball'], 'scale', (2, 2, 2)), 'full'); t('emitter moved', S(g, 'location', (0, 0, -3)), 'full'); t('emitter pass index', S(g, 'pass_index', 3), 'full'); t('emitter seen by the camera no more', S(g, 'visible_camera', False), 'full'); t('and again', S(g, 'visible_camera', True), 'full')
        t('more particles', S(ps, 'count', 31), 'full'); t('another seed', S(g.particle_systems[0], 'seed', 5), 'full'); t('another size', S(ps, 'particle_size', .2), 'full'); t('another object', S(ps, 'instance_object', n['cube']), 'full'); t('emitter mesh', lambda: (setattr(g.data.vertices[3].co, 'z', 1.), g.data.update()), 'full'); t('emitter hidden, particles stay', S(g, 'show_instancer_for_render', False), 'full'); t('again unchanged', way='none')
        d = g.driver_add('pass_index').driver; d.type = 'SCRIPTED'; d.expression = 'frame'; g.show_instancer_for_render = True; t('driven number of the emitter', lambda: sc.frame_set(5)); t('driven number, next frame', lambda: sc.frame_set(6), 'full'); g.driver_remove('pass_index')
        x = n['m1'].node_tree.nodes.new('ShaderNodeParticleInfo'); n['m1'].node_tree.links.new(x.outputs['Age'], n['b1'].inputs['Roughness']); t('a material asks for the age', lambda: sc.frame_set(7)); t('age in the next frame', lambda: sc.frame_set(8), 'none'); n['m1'].node_tree.nodes.remove(x)
        ps.physics_type = 'NEWTON'; ps.normal_factor = 2; t('falling', lambda: sc.frame_set(9), 'full'); t('falling, next frame', lambda: sc.frame_set(10), 'full'); ps.type = 'HAIR'; ps.render_type = 'PATH'; t('hair', way='full'); t('hair, unchanged', way='none'); t('hair in the next frame', lambda: sc.frame_set(11), 'none', False); g.modifiers.clear()
        # an emitter that is itself part of an instanced collection
        h = n['ob']('nested', g.data.copy(), n['I']); q = h.modifiers.new('p', 'PARTICLE_SYSTEM').particle_system.settings; q.count = 5; q.frame_start = q.frame_end = 1; q.lifetime = 500; q.physics_type = 'NO'; q.render_type = 'OBJECT'; q.instance_object = n['cube']; t('particles inside an instanced collection'); t('unchanged', way='full'); t('and in the next frame', lambda: sc.frame_set(12), 'full', False); n['I'].objects.unlink(h)
        tree = D.node_groups.new('G', 'GeometryNodeTree'); [tree.interface.new_socket('Geometry', in_out=k, socket_type='NodeSocketGeometry') for k in ('INPUT', 'OUTPUT')]; N, L = tree.nodes, tree.links; i, o, p, q, c = (N.new(k) for k in ('NodeGroupInput', 'NodeGroupOutput', 'GeometryNodeDistributePointsOnFaces', 'GeometryNodeInstanceOnPoints', 'GeometryNodeMeshCube')); L.new(i.outputs[0], p.inputs['Mesh']); L.new(p.outputs[0], q.inputs['Points']); L.new(c.outputs[0], q.inputs['Instance']); L.new(q.outputs[0], o.inputs[0]); p.inputs['Density'].default_value = 1; c.inputs[0].default_value = (.1, .1, .1)
        g.modifiers.new('g', 'NODES').node_group = tree; t('scattered by nodes'); t('nodes, unchanged', way='none'); t('nodes, another frame', lambda: sc.frame_set(13), 'none', False); t('scattering object moved', S(g, 'location', (1, 0, -3)), 'short'); t('another shape', lambda: setattr(c.inputs[0], 'default_value', (.2, .1, .1)), 'full'); t('more density', lambda: setattr(p.inputs['Density'], 'default_value', 2.), 'full')
        f = N.new('GeometryNodeInputSceneTime'); L.new(f.outputs['Frame'], p.inputs['Seed']); t('seed by time', lambda: sc.frame_set(14), 'full'); t('seed by time, next frame', lambda: sc.frame_set(15), 'full')


def moving():
    """By what an object can be moved, and what goes along with it: frame after frame the list has to be what reading everything gives."""
    def tri(n, k=1.): m = D.meshes.new(n); m.from_pydata([(0, 0, 0), (k, 0, 0), (0, k, 0)], [], [(0, 1, 2)]); m.materials.append(mat); return m
    def ob(n, d=None, c=None, loc=(0, 0, 0), **k): o = D.objects.new(n, d); (c or sc.collection).objects.link(o); o.location = loc; [setattr(o, *i) for i in k.items()]; return o
    def key(o, path='location', a=(0, 0, 0), b=(1, 2, 3)): setattr(o, path, a); o.keyframe_insert(path, frame=1); setattr(o, path, b); o.keyframe_insert(path, frame=6); return o
    def group(n, *members, scene=False): c = D.collections.new(n); [c.objects.link(m) for m in members]; scene and sc.collection.children.link(c); return c
    def empty(n, c, loc=(0, 0, 0), **k): return ob(n, loc=loc, instance_type='COLLECTION', instance_collection=c, **k)
    def loose(n, d=None): o = D.objects.new(n, d); return o
    def turned(o): o.rotation_euler = (.4, .7, .2); o.scale = (1.5, .5, 2.); return o
    def tree(*sockets):
        g = D.node_groups.new('g', 'GeometryNodeTree'); [g.interface.new_socket('Geometry', in_out=k, socket_type='NodeSocketGeometry') for k in ('INPUT', 'OUTPUT')]; N = [g.nodes.new(t) for t in ('NodeGroupInput', 'NodeGroupOutput', *sockets)]; return g, g.links.new, N
    def scatter(o, blade):
        g, link, (i, u, k, q) = tree('GeometryNodeInstanceOnPoints', 'GeometryNodeObjectInfo'); q.inputs['Object'].default_value = blade; q.inputs['As Instance'].default_value = True; link(i.outputs[0], k.inputs['Points']); link(q.outputs['Geometry'], k.inputs['Instance']); link(k.outputs[0], u.inputs[0]); o.modifiers.new('g', 'NODES').node_group = g; return o
    def plain(): key(ob('a', tri('a')))
    def turning(): o = turned(ob('a', tri('a'))); key(o, 'rotation_euler', (0, 0, 0), (1, 2, 3))
    def through_zero(): key(ob('a', tri('a')), 'scale', (-1, 1, 1), (1.5, 1, 1))
    def child(): p = turned(key(ob('p'))); ob('a', tri('a'), parent=p); q = ob('q', parent=p); ob('b', tri('b'), parent=q)
    def child_of_mesh(): p = key(ob('p', tri('p'))); ob('a', tri('a'), parent=p, loc=(1, 1, 1))
    def constrained(): p = key(ob('p')); c = ob('a', tri('a')).constraints.new('COPY_LOCATION'); c.target = p
    def tracking(): p = key(ob('p')); c = ob('a', tri('a'), loc=(3, 3, 0)).constraints.new('TRACK_TO'); c.target = p
    def driven(): p = key(ob('p')); d = ob('a', tri('a')).driver_add('location', 0).driver; v = d.variables.new(); v.type = 'TRANSFORMS'; v.targets[0].id = p; d.expression = v.name
    def bones():
        ar = D.armatures.new('arm'); o = ob('arm', ar); bpy.context.view_layer.objects.active = o; bpy.ops.object.mode_set(mode='EDIT'); b = ar.edit_bones.new('b'); b.tail = (0, 0, 1); bpy.ops.object.mode_set(mode='OBJECT'); pb = o.pose.bones['b']; pb.keyframe_insert('location', frame=1); pb.location = (1, 0, 2); pb.keyframe_insert('location', frame=6)
        a = ob('a', tri('a'), parent=o, parent_type='BONE', parent_bone='b'); d = ob('d', tri('d')); d.modifiers.new('m', 'ARMATURE').object = o; d.vertex_groups.new(name='b').add([0, 1, 2], 1, 'REPLACE'); e = empty('e', group('C', loose('m', tri('m')))); e.parent = o; e.parent_type = 'BONE'; e.parent_bone = 'b'
    def lamp(): key(ob('l', D.lights.new('l', 'POINT')))
    def carried_lamp(): m = loose('l', D.lights.new('l', 'AREA')); m.location = (1, 2, 3); turned(key(empty('e', group('C', m, loose('m', tri('m')))))); empty('f', D.collections['C'], (5, 0, 0))
    def carried(): m = turned(loose('m', tri('m'))); m.location = (1, 2, 3); turned(key(empty('e', group('C', m)))); empty('f', D.collections['C'], (5, 0, 0))
    def carried_offset(): carried(); D.collections['C'].instance_offset = (1, 0, 2)
    def carried_child(): m = loose('m', tri('m')); empty('e', group('C', m)).parent = turned(key(ob('p')))
    def carried_flat(): key(empty('e', group('C', loose('m', tri('m')))), 'scale', (0, 1, 1), (2, 1, 1))
    def carried_mirror(): key(empty('e', group('C', loose('m', tri('m')))), 'scale', (-1, 1, 1), (1.5, 1, 1))
    def member(): empty('e', group('C', key(loose('m', tri('m'))), loose('n', tri('n')))); empty('f', D.collections['C'], (5, 0, 0))
    def member_of_shown(): m = key(loose('m', tri('m'))); empty('e', group('C', m, scene=True), (4, 0, 0))
    def in_collection(): group('C', key(loose('m', tri('m'))), scene=True)
    def nested(who): i = loose('inner'); i.instance_type = 'COLLECTION'; i.instance_collection = group('C', loose('m', tri('m'))); i.location = (1, 0, 0); c2 = group('C2', i, loose('n', tri('n'))); o = empty('outer', c2, (0, 1, 0)); key(o if who == 'outer' else i if who == 'inner' else D.objects['m'])
    def member_bends(): m = bend(loose('m', tri('m'))); empty('e', group('C', m)); empty('f', D.collections['C'], (5, 0, 0)); key(ob('a', tri('a')))
    def member_bends_and_moves(): m = bend(loose('m', tri('m'))); turned(key(empty('e', group('C', m)))); empty('f', D.collections['C'], (5, 0, 0))
    def member_carried(): p = key(loose('p')); m = loose('m', tri('m')); m.parent = p; empty('e', group('C', m, p)); empty('f', D.collections['C'], (5, 0, 0))
    def member_led_from_outside(): m = loose('m', tri('m')); m.parent = key(ob('p')); empty('e', group('C', m)); empty('f', D.collections['C'], (5, 0, 0))
    def nodes_collection(what):
        c = group('C', loose('m', tri('m')), loose('n', tri('n'))); s = ob('s', tri('s', 4.)); g, link, (i, u, k, q) = tree('GeometryNodeInstanceOnPoints', 'GeometryNodeCollectionInfo'); q.inputs['Collection'].default_value = c; link(i.outputs[0], k.inputs['Points']); link(q.outputs[0], k.inputs['Instance']); link(k.outputs[0], u.inputs[0]); s.modifiers.new('g', 'NODES').node_group = g; what(D.objects['m'])
    def offset(): m = loose('m', tri('m')); empty('e', group('C', m)); c2 = group('C2', loose('n', tri('n'))); i = loose('inner'); i.instance_type = 'COLLECTION'; i.instance_collection = c2; c2.instance_offset = (0, 0, 1); empty('f', group('C3', i)); key(ob('a', tri('a'))); hand.append(lambda f: (f > 1 and setattr(D.collections['C'], 'instance_offset', (f, 0, 0)), f > 3 and setattr(c2, 'instance_offset', (0, f, 0))))
    def grows():  # nothing at first
        o = ob('a', tri('a')); g, link, (i, u, s, t, c) = tree('GeometryNodeSwitch', 'GeometryNodeInputSceneTime', 'FunctionNodeCompare'); link(t.outputs['Frame'], c.inputs[0]); c.inputs[1].default_value = 2.5; link(c.outputs[0], s.inputs[0]); x = next(x for x in s.inputs if x.name == 'True' and x.enabled); link(i.outputs[0], x); link(next(x for x in s.outputs if x.enabled), u.inputs[0]); o.modifiers.new('g', 'NODES').node_group = g; key(ob('b', tri('b')))
    def another_kind(): o = loose('l', D.lights.new('l', 'POINT')); sc.collection.objects.link(o); key(o); key(ob('a', tri('a'))); hand.append(lambda f: f == 3 and (setattr(o.data, 'type', 'AREA'), setattr(D.lights['l'], 'size', 2)))
    def points(who, kind='VERTS', shape=False):
        p = ob('p', tri('p', 3.), instance_type=kind); a = ob('a', tri('a'), parent=p); (kind == 'FACES') and setattr(p, 'use_instance_faces_scale', True); key(p if who == 'p' else a) if not shape else bend(p)
    def bend(o): o.shape_key_add(name='B'); k = o.shape_key_add(name='k'); k.data[1].co = (4, 1, 1); k.value = 0; k.keyframe_insert('value', frame=1); k.value = 1; k.keyframe_insert('value', frame=6); return o
    def nodes(who): b = ob('blade', tri('blade')); s = scatter(ob('s', tri('s', 4.)), b); key(b if who == 'blade' else s) if who != 'shape' else bend(s)
    def nodes_child(): s = scatter(ob('s', tri('s', 4.)), ob('blade', tri('blade'))); s.parent = key(ob('p'))
    def grown(kind):
        bpy.ops.mesh.primitive_plane_add(size=4); g = bpy.context.object; g.name = 'ground'; b = ob('blade', tri('blade')); g.modifiers.new('p', 'PARTICLE_SYSTEM'); s = g.particle_systems[0].settings; s.type = 'HAIR'; s.count = 5; s.render_type = 'OBJECT' if kind != 'strands' else 'PATH'; s.instance_object = b if kind != 'strands' else None; s.use_advanced_hair = True; key(g if kind != 'blade' else b)
    def text(): t = D.curves.new('t', 'FONT'); t.body = 'ab'; key(ob('t', t))
    def other(): grown('none'); D.objects['ground'].animation_data_clear(); key(ob('a', tri('a')))
    def catching(): o = key(ob('a', tri('a'))); o.is_shadow_catcher = True; o.pass_index = 3; o.color = (1, 0, 0, 1)
    def flicker(): o = key(ob('a', tri('a'))); o.is_holdout = False; o.keyframe_insert('is_holdout', frame=3); o.is_holdout = True; o.keyframe_insert('is_holdout', frame=4)
    def flicker_carrier(): e = key(empty('e', group('C', loose('m', tri('m')), loose('n', tri('n'))))); e.visible_camera = True; e.keyframe_insert('visible_camera', frame=3); e.visible_camera = False; e.keyframe_insert('visible_camera', frame=4)
    def instancer_seen(): p = ob('p', tri('p', 3.), instance_type='VERTS'); ob('a', tri('a'), parent=p); p.show_instancer_for_render = True; p.keyframe_insert('show_instancer_for_render', frame=3); p.show_instancer_for_render = False; p.keyframe_insert('show_instancer_for_render', frame=4)
    from functools import partial as P
    for name, fn, way in (('a keyed object', plain, 'short'), ('one that turns', turning, 'short'), ('one that is mirrored on the way', through_zero, 'short'), ('children', child, 'short'), ('a child of a mesh', child_of_mesh, 'short'), ('a constraint', constrained, 'short'), ('one that looks at another', tracking, 'short'), ('a driver', driven, 'short'), ('bones', bones, 'short'),
                          ('a lamp', lamp, 'short'), ('a lamp and a mesh in a collection', carried_lamp, 'short'), ('a collection', carried, 'short'), ('a collection with an offset', carried_offset, 'short'), ('a collection on a parent', carried_child, 'short'), ('a collection that was flat', carried_flat, 'short or look'), ('a collection that is mirrored', carried_mirror, 'short or look'),
                          ('a member of a collection', member, 'look'), ('a member that is shown as well', member_of_shown, 'look'), ('in a collection', in_collection, 'short'), ('a member that bends while another object moves', member_bends, 'short'), ('a member that bends in a collection that moves', member_bends_and_moves, 'look'), ('a member on a parent in the collection', member_carried, 'look'), ('a member led from outside', member_led_from_outside, 'look'), ('scattered from a collection, one moves', P(nodes_collection, key), 'look'), ('scattered from a collection, one bends', P(nodes_collection, bend), 'look'), ('collections in one another, outside', P(nested, 'outer'), None), ('collections in one another, inside', P(nested, 'inner'), 'look'), ('collections in one another, the mesh', P(nested, 'm'), 'look'),
                          ('points of a mesh', P(points, 'p'), 'look'), ('points, the child', P(points, 'a'), None), ('points of a mesh that bends', P(points, 'p', shape=True), None), ('faces of a mesh', P(points, 'p', 'FACES'), 'look'), ('faces of a mesh that bends', P(points, 'p', 'FACES', True), None),
                          ('scattered by nodes', P(nodes, 's'), 'short'), ('scattered, what is placed', P(nodes, 'blade'), None), ('scattered, on a parent', nodes_child, None), ('scattered on a mesh that bends', P(nodes, 'shape'), None), ('hair objects', P(grown, 'ground'), None), ('hair objects, what is placed', P(grown, 'blade'), None), ('hair strands', P(grown, 'strands'), None), ('text', text, None), ('the offset of a collection beside one that moves', offset, None), ('a mesh that is empty at first', grows, None), ('a lamp becomes one of another kind', another_kind, None),
                          ('an object beside hair', other, 'short'), ('a shadow catcher', catching, 'short'), ('a holdout after a while', flicker, 'short'), ('a collection that the camera sees no more', flicker_carrier, 'short'), ('an instancer that is shown no more', instancer_seen, None)):
        sc, D, n = base(); mat = n['m1']; hand = []; ob('still', tri('still')); fn(); bpy.context.view_layer.update()
        with Beside() as z:
            for f in (1, 2, 3, 4, 5): step(z, f'{name}, frame {f}', lambda: (sc.frame_set(f), [h(f) for h in hand]), way if f == 5 or f == 2 and fn is not member_bends else None, None)  # the first time a collection is reported all is looked at
            step(z, f'{name}, back to the first', lambda: sc.frame_set(1), None, None); step(z, f'{name}, at rest', lambda: None, None, None); step(z, f'{name}, unchanged', lambda: None, None, False)
            print(f'INFO\t{name}: ' + ' '.join(w for w, *_ in z.log), flush=True)


def compared():
    """A material and a modifier edited together: Blender only says that the mesh may be another one. All of it is compared, not the positions alone."""
    sc, D, n = base(); ball = n['ball']; u = ball.data.uv_layers.new(name='map') if not ball.data.uv_layers else ball.data.uv_layers[0]; x = n['m2'].node_tree.nodes.new('ShaderNodeTexCoord'); n['m2'].node_tree.links.new(x.outputs['UV'], n['b2'].inputs['Base Color']); w = ball.modifiers.new('w', 'UV_WARP'); w.uv_layer = ball.data.uv_layers[0].name
    with Beside() as z:
        step(z, 'start'); step(z, 'only the material', lambda: setattr(n['b2'].inputs['Roughness'], 'default_value', .3)); a = z.log[-1][1]['meshes']; step(z, 'the material and where the texture lies', lambda: (setattr(n['b2'].inputs['Roughness'], 'default_value', .4), setattr(w, 'offset', (.4, .1)))); b = z.log[-1][1]['meshes']; check('the new texture coordinates arrive', a != b)
        step(z, 'the material and nothing else', lambda: setattr(n['b2'].inputs['Roughness'], 'default_value', .5)); check('and are not sent twice', z.log[-1][1]['meshes'] == b)


def joined():
    """Reports of several updates count together: a render that was stopped before it read the scene leaves its edits to the next one."""
    sc, D, n = base()
    with Beside() as z:
        from tambora import engine
        step(z, 'start'); cls = next(c for c in vars(engine).values() if isinstance(c, type) and issubclass(c, bpy.types.RenderEngine) and c is not bpy.types.RenderEngine); real = cls._render_layer; cls._render_layer = lambda self, dg: None
        try: n['b'].hide_render = True; bpy.ops.render.render(); n['a'].location.z = 3; bpy.ops.render.render()
        finally: cls._render_layer = real
        step(z, 'the render after two that read nothing', way='full'); check('the hidden object is gone', z.log[-1][1]['counts']['instances'] == z.log[0][1]['counts']['instances'] - 1)
        cls._render_layer = lambda self, dg: None
        try: n['a'].location.z = 4; bpy.ops.render.render()
        finally: cls._render_layer = real
        step(z, 'a move that was reported to a stopped render', way='short')


run(edits, settings, frames, steered, scattered, moving, compared, joined)
