"""Meshes and textures that stay in video memory from one F12 to the next: whatever is edited in between, the next render must be what a render from
nothing gives. Every edit is rendered twice, once on top of the render before it and once after everything was thrown away.
With the recording library the two recorded scenes are compared array by array; with the real one (argument `real`) the pictures of tier Accumulate."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from tambora import context, engine, fake_lib, hostmem, vm
from tambora.export import images as tb_images, geometry as tb_geometry
tambora.register(); TMP = OUT / '_'.join(['reuse', *(a for a in ('real', 'persistent') if a in sys.argv)]); TMP.mkdir(exist_ok=True)


def scene():
    """The recorded scene, free of ids: what each instance shows and what each texture holds."""
    s = recorded(); flat = lambda m: {k: v for k, v in m.items()}
    return dict(inst=s.instances.copy(), meshes=[flat(s.meshes[int(i['mesh'])]) for i in s.instances], slots=[[s.table[int(i['materialOffset']) + k] for k in range(int(i['materialCount']))] for i in s.instances],
                mats={int(k): dict(v) for k, v in s.materials.items()}, images=dict(s.images), lights=s.lights, world=s.world, camera=s.camera, attrs=getattr(s, 'instance_attrs', None), count=(len(s.meshes), len(s.images)))


def same(a, b, path=''):
    """First difference of two nested records, or None."""
    if isinstance(a, dict): return f'{path}: keys {sorted(map(str, set(a) ^ set(b)))[:4]}' if a.keys() != b.keys() else next((r for k in a if (r := same(a[k], b[k], f'{path}/{k}'))), None)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)): return f'{path}: {len(a)} and {len(b)} entries' if len(a) != len(b) else next((r for k, (x, y) in enumerate(zip(a, b)) if (r := same(x, y, f'{path}/{k}'))), None)
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray): return None if isinstance(a, np.ndarray) and isinstance(b, np.ndarray) and a.shape == b.shape and a.dtype == b.dtype and a.tobytes() == b.tobytes() else f'{path}: arrays differ'
    return None if a == b or a != a and b != b else f'{path}: {a} and {b}'


def settled(s):
    """Without what may differ between a scene that was kept and a new one: where things were in the render before, which meshes were seen changing, how large that picture was."""
    names = {k: m['crypto'] for k, m in s['mats'].items()}; order = np.argsort(s['inst']['objectIndex'], kind='stable'); s['inst'] = s['inst'][order]; s['meshes'], s['slots'] = ([s[k][i] for i in order] for k in ('meshes', 'slots'))  # numbers of materials and places in the list
    s['slots'] = [[names[m] for m in l] for l in s['slots']]; s['mats'] = {names[k]: m for k, m in s['mats'].items() if any(names[k] in l for l in s['slots'])}; s['inst']['materialOffset'] = 0
    s['inst']['matrixPrev'] = s['inst']['matrix']; [m.update(flags=m['flags'] & ~1) for m in s['meshes'] if 'flags' in m]; c = s['camera']
    if isinstance(c, dict): s['camera'] = {k: v for k, v in c.items() if not k.endswith('Prev')}
    s.pop('count', None)


def compare(a, b):
    if KEEP: settled(a), settled(b)
    ia, ib = a.pop('images'), b.pop('images'); ma, mb = a.pop('mats'), b.pop('mats'); a['inst']['mesh'] = b['inst']['mesh'] = 0; bad = same(a, b)
    if bad: return bad
    if ma.keys() != mb.keys(): return 'materials'
    for k in ma:
        x, y = ma[k], mb[k]; cx, cy = x.pop('code'), y.pop('code')
        if x != y or len(cx) != len(cy): return f'material {k}'
        for u, v in zip(cx[cx != cy].tolist(), cy[cx != cy].tolist()):  # the same program may name a texture by another id, if that holds the same pixels
            if u >> 16 != v >> 16 or (u := u & 0xffff) not in ia or (v := v & 0xffff) not in ib or same(ia[u], ib[v]): return f'material {k}: code {u:#x} and {v:#x}'
    left = [v for v in ib.values()]
    for v in ia.values():
        hit = next((k for k, o in enumerate(left) if same(v, o) is None), None)
        if hit is None:
            if KEEP: continue  # freed later
            return 'a texture that a fresh render does not have'
        left.pop(hit)
    return f'{len(left)} textures missing' if left else None


REAL = 'real' in sys.argv; UP = {}; KEEP = 'persistent' in sys.argv  # persistent: with Blender's Persistent Data, where Blender keeps the engine and the evaluated scene and reports what changed
if REAL:  # count what goes into the library
    for n in ('mesh', 'curves', 'image'):
        def wrap(f, n): return lambda *a, **k: (UP.__setitem__(n, UP.get(n, 0) + 1), f(*a, **k))[1]
        setattr(context.Context, n, wrap(getattr(context.Context, n), n))

def shoot(name):
    UP.clear(); sc = bpy.context.scene
    if not REAL:
        last = fake_lib.instance.last if fake_lib.instance else None; n = len(last.calls) if last is not None and KEEP else 0; bpy.ops.render.render(); r = scene(); c = recorded().calls[n if recorded() is last else 0:]; return r, (c.count('tbMesh') + c.count('tbCurves'), c.count('tbImage'))
    r = shot(sc, 'TAMBORA', TMP / f'{name}.exr'); return r, (UP.get('mesh', 0) + UP.get('curves', 0), UP.get('image', 0))


def fresh(): bpy.context.scene.render.use_persistent_data = False; context.drop(); vm._tables.clear(); tb_geometry._cache.clear(); tb_images._cache.clear()


def edit(name, meshes=None, images=None, changes=True, tell=None):
    """Call after the edit. meshes, images: how many uploads are expected at most. tell: what a script has to tag because Blender does not notice the edit; without Persistent Data the engine finds it anyway."""
    global before
    if KEEP and tell is not None: tell.update_tag()
    a, up = shoot('kept'); fresh(); b, _ = shoot('fresh')
    if KEEP: bpy.context.scene.render.use_persistent_data = True; shoot('again'); meshes = None  # the kept scene that the next edit changes
    if REAL:
        pic = lambda d: np.stack([d[k] for k in sorted(d) if 'Combined' in k or k in 'RGB'], -1); x, y = pic(a), pic(b); diff = float(np.abs(x - y).max()); ok = x.shape == y.shape and diff <= 1e-5 * max(1., float(y.max())); detail = f'largest difference {diff:.3g} of {float(y.max()):.3g}'; seen = before is None or before.shape != y.shape or float(np.abs(y - before).max()) > 1e-3; before = y
    else: key = lambda s: {k: v for k, v in s.items()}; c = {k: (dict(v) if isinstance(v, dict) else v) for k, v in b.items()}; c['mats'] = {k: dict(v) for k, v in b['mats'].items()}; c['inst'] = b['inst'].copy(); seen = before is None or compare({**before, 'mats': {k: dict(v) for k, v in before['mats'].items()}, 'inst': before['inst'].copy()}, {**c, 'mats': {k: dict(v) for k, v in c['mats'].items()}, 'inst': c['inst'].copy()}) is not None; before = c; detail = compare(a, b); ok = detail is None
    check(f'{name}: as from nothing', ok, detail or '');
    if changes: check(f'{name}: the edit is in the picture', seen)
    if meshes is not None: check(f'{name}: uploads only what changed', up[0] <= meshes and (images is None or up[1] <= images), f'{up} meshes and images, expected at most {(meshes, images)}')

def lazy(name, count, want):
    if not KEEP: check(name, count[-1] == want, count)  # with Persistent Data nothing is compared that Blender does not report


before = None


def picture(name, color, size=32):
    im = bpy.data.images.new(name, size, size, alpha=False); set_pixels(im, color); return im

def set_pixels(im, color):
    n = im.size[0]; y, x = np.mgrid[0:n, 0:n]; a = np.ones((n, n, 4), np.float32); a[..., :3] = np.array(color) * (.4 + .6 * ((x // 4 + y // 4) & 1))[..., None]; im.pixels.foreach_set(a.ravel()); im.update()

def save_file(path, color):
    im = picture('tmp', color); im.filepath_raw = str(path); im.file_format = 'PNG'; im.save(); bpy.data.images.remove(im)

def material(name, image=None, color=(.8, .8, .8, 1), emit=0.):
    m = bpy.data.materials.new(name); m.use_nodes = True; t = m.node_tree; b = next(n for n in t.nodes if n.type == 'BSDF_PRINCIPLED'); b.inputs['Base Color'].default_value = color
    if image is not None:
        n = t.nodes.new('ShaderNodeTexImage'); n.image = image; n.name = 'Image'; t.links.new(n.outputs['Color'], b.inputs['Base Color'])
        if emit: t.links.new(n.outputs['Color'], b.inputs['Emission Color'])
    b.inputs['Emission Strength'].default_value = emit; return m

def principled(m): return next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')


def build():
    global before
    before = None; sc = reset(); fresh(); sc.render.use_persistent_data = KEEP; camera(sc, (0, -9, 3.5), (1.25, 0, 0)); sc.tambora.tier = 'ACCUMULATE'; sc.tambora.samples = 16; sc.tambora.denoiser = 'NONE'
    sc.render.image_settings.file_format = 'OPEN_EXR'; sc.render.image_settings.color_depth = '32'; sc.render.resolution_x, sc.render.resolution_y = 96, 64
    sc.world = bpy.data.worlds.new('W'); sc.world.use_nodes = True; l = add(sc, 'Lamp', bpy.data.lights.new('l', 'POINT'), (2, -3, 5)); l.data.energy = 400
    def put(ob, loc, *mats): ob.location = loc; ob.data.materials.clear(); [ob.data.materials.append(m) for m in mats]; return ob
    bpy.ops.mesh.primitive_plane_add(size=12); put(bpy.context.object, (0, 0, -1), material('Floor')).name = 'Floor'
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=12, y_subdivisions=12, size=2, rotation=(1.2, 0, 0)); g = put(bpy.context.object, (-2.5, 0, .5), material('Painted', picture('Paint', (.9, .2, .1))), material('Second', color=(.1, .2, .9, 1))); g.name = 'Grid'
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12); put(bpy.context.object, (0, 0, .2), material('Ball')).name = 'Ball'
    save_file(TMP / 'file.png', (.1, .8, .2)); im = bpy.data.images.load(str(TMP / 'file.png')); bpy.ops.mesh.primitive_cube_add(); put(bpy.context.object, (2.5, 0, .2), material('Filed', im)).name = 'Box'
    bpy.ops.mesh.primitive_monkey_add(size=1.4); o = put(bpy.context.object, (0, 2, 1.8), material('Monkey')); o.name = 'Monkey'; o.modifiers.new('sub', 'SUBSURF').render_levels = 1
    return sc


def steady():
    sc = build(); D = bpy.data; shoot('first'); _, up = shoot('second'); check('an unchanged scene uploads nothing', up == (0, 0), up)
    edit('nothing', 0, 0, changes=False)
    sc.camera.location.x += .4; edit('camera', 0, 0); D.objects['Lamp'].location.x -= 2; edit('lamp', 0, 0); D.objects['Ball'].location.z += .3; edit('object moved', 0, 0)
    D.worlds['W'].node_tree.nodes['Background'].inputs[0].default_value = (.3, .1, .1, 1); edit('world', 0, 0)
    sc.render.resolution_x = 80; edit('picture size', 0, 0, changes=False)


def meshes():
    sc = build(); D = bpy.data; g, ball, box = D.objects['Grid'], D.objects['Ball'], D.objects['Box']; shoot('first')
    g.data.vertices[70].co.z += .4; edit('a vertex moved, without telling Blender', 1, 0, tell=g.data)
    g.data.vertices[71].co.z += .4; g.data.update(); edit('a vertex moved', 1, 0)
    ball.data.polygons.foreach_set('use_smooth', [True] * len(ball.data.polygons)); ball.data.update(); edit('smooth shading', 1, 0)
    ball.data.polygons[200].use_smooth = False; edit('one face flat', 1, 0)
    n = np.tile([0, .6, .8], (len(ball.data.loops), 1)); ball.data.normals_split_custom_set(n.tolist()); edit('custom normals', 1, 0)
    g.data.uv_layers[0].data[5].uv.x += .7; g.data.uv_layers[0].data[6].uv.x += .7; g.data.uv_layers[0].data[300].uv.x += .5; edit('texture coordinates', 1, 0)
    u = g.data.uv_layers.new(name='Other'); u.data.foreach_set('uv', np.random.default_rng(1).random(2 * len(g.data.loops))); edit('a second UV map', 1, 0, changes=False)
    u = g.data.uv_layers['Other']; u.active_render = True; edit('another UV map for the render', 1, 0)
    g.data.polygons.foreach_set('material_index', [i % 2 for i in range(len(g.data.polygons))]); edit('material slots of the faces', 1, 0)
    m = D.materials['Second']; a = m.node_tree.nodes.new('ShaderNodeAttribute'); a.attribute_name = 'col'; m.node_tree.links.new(a.outputs['Color'], principled(m).inputs['Base Color']); c = g.data.color_attributes.new('col', 'FLOAT_COLOR', 'POINT'); c.data.foreach_set('color', np.tile([.1, .9, .4, 1], len(g.data.vertices))); edit('an attribute the material now asks for', 1, 0)
    for i in range(60, 90): g.data.color_attributes['col'].data[i].color = (1, 0, 0, 1)
    edit('attribute values', 1, 0, tell=g.data)
    t = D.materials['Ball']; q = t.node_tree.nodes.new('ShaderNodeTexCoord'); t.node_tree.links.new(q.outputs['Generated'], principled(t).inputs['Base Color']); edit('generated coordinates', 1, 0)
    ball.data.use_auto_texspace = False; ball.data.texspace_size = (.4, .4, .4); edit('texture space', 1, 0)
    old = box.data; bpy.ops.mesh.primitive_cone_add(); cone = bpy.context.object; box.data = cone.data; box.data.materials.append(D.materials['Filed']); D.objects.remove(cone); edit('other mesh on the object', 1, 0)
    D.objects.remove(ball); edit('object deleted', 0, 0); add(sc, 'Back', old, (0, -1, .2)); edit('object added', 1, 0); b = add(sc, 'Twin', old, (1, -1, .2)); edit('a second user of a mesh', 0, 0)
    b.hide_render = True; edit('hidden from the render', 0, 0)


def evaluated():
    sc = build(); D = bpy.data; ball, box, monkey = D.objects['Ball'], D.objects['Box'], D.objects['Monkey']; t = D.materials['Ball']; q = t.node_tree.nodes.new('ShaderNodeTexCoord'); t.node_tree.links.new(q.outputs['Generated'], principled(t).inputs['Base Color']); shoot('first')
    d = ball.modifiers.new('d', 'DISPLACE'); d.strength = .2; edit('modifier added', 1, 0); d.strength = .4; edit('modifier value', 1, 0)
    s = ball.modifiers.new('s', 'SUBSURF'); s.render_levels = 1; edit('subdivision', 1, 0); s.render_levels = 2; edit('subdivision level', 1, 0, tell=ball); ball.modifiers.remove(s)
    ball['amount'] = .4; c = d.driver_add('strength').driver; c.type = 'SUM'; v = c.variables.new(); v.targets[0].id = ball; v.targets[0].data_path = '["amount"]'; edit('driver', 1, 0, changes=False); ball['amount'] = -.3; ball.update_tag(); edit('driven value', 1, 0)
    box.shape_key_add(name='Basis'); k = box.shape_key_add(name='K'); [setattr(p, 'co', p.co * 1.5) for p in k.data]; edit('shape key at zero', 1, 0, changes=False); k.value = .6; edit('shape key', 1, 0)
    w = D.objects['Floor'].modifiers; D.objects['Floor'].data = D.objects['Grid'].data.copy(); D.objects['Floor'].scale = (5, 5, 1); w.new('w', 'WAVE').height = .3; sc.frame_set(20); edit('animated modifier', 1, 0); sc.frame_set(31); edit('another frame', 1, 0); sc.frame_set(20); edit('back to the frame before', 1, 0)
    k.keyframe_insert('value', frame=20); k.value = 0; k.keyframe_insert('value', frame=40); sc.frame_set(33); edit('keyed shape', 2, 0)
    tree = D.node_groups.new('G', 'GeometryNodeTree'); tree.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry'); tree.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry'); i, o = tree.nodes.new('NodeGroupInput'), tree.nodes.new('NodeGroupOutput'); x = tree.nodes.new('GeometryNodeTransform'); tree.links.new(i.outputs[0], x.inputs[0]); tree.links.new(x.outputs[0], o.inputs[0])
    monkey.modifiers.new('g', 'NODES').node_group = tree; x.inputs['Scale'].default_value = (1, 1, 1.4); edit('geometry nodes', 1, 0); x.inputs['Scale'].default_value = (1.3, 1, 1); edit('a value in the geometry nodes', 1, 0)
    sc.render.use_motion_blur = True; edit('motion blur', None, None, changes=False); sc.frame_set(34); edit('motion blur, another frame', None, None); sc.render.use_motion_blur = False; edit('motion blur off', None, None)
    cu = D.curves.new('t', 'FONT'); cu.body = 'ab'; tx = add(sc, 'Text', cu, (-1, -2, .5)); tx.rotation_euler.x = 1.2; edit('text', 1, 0); cu.body = 'xy'; edit('text edited', 1, 0)
    e = D.objects['Grid']; p = e.modifiers.new('p', 'PARTICLE_SYSTEM').particle_system.settings; p.type = 'HAIR'; p.count = 40; p.hair_length = 1.; p.radius_scale = .1; edit('hair', 2, 0); p.hair_length = .6; edit('hair length', 1, 0); edit('hair unchanged', 0, 0, changes=False); p.radius_scale = .3; edit('hair radius', 1, 0)


def together():
    sc = build(); D = bpy.data; shoot('first'); b = principled(D.materials['Painted']); g = D.objects['Grid'].data
    g.vertices[70].co.z += .4; D.materials['Painted'].node_tree.links.clear(); t = D.materials['Painted'].node_tree; t.links.new(b.outputs[0], next(n for n in t.nodes if n.type == 'OUTPUT_MATERIAL').inputs[0]); b.inputs['Base Color'].default_value = (.1, .8, .2, 1); edit('a material and a mesh', 1, 0)
    D.objects['Monkey'].data.vertices[100].co.x += .5; principled(D.materials['Monkey']).inputs['Base Color'].default_value = (.9, .8, .1, 1); edit('a material and a subdivided mesh', 1, 1)  # 1: the picture of the node that is linked to nothing now


def subdivided():
    """Meshes that Blender need not subdivide again while what it would make them from is the same."""
    from tambora.export import Exporter
    sc = build(); D = bpy.data; o = D.objects['Monkey']; me = o.data; s = o.modifiers['sub']; count = []; f = Exporter._inputs
    Exporter._inputs = lambda self, dg, geos, dice: (r := f(self, dg, geos, dice), count.append((len(r), sum(x._data is None and x.kind == 'MESH' for x in geos.values()))))[0]
    try:
        u = me.uv_layers[0] if me.uv_layers else me.uv_layers.new(); n = principled(D.materials['Monkey']); t = D.materials['Monkey'].node_tree; im = t.nodes.new('ShaderNodeTexImage'); im.image = D.images['Paint']; t.links.new(im.outputs[0], n.inputs['Base Color'])
        shoot('first'); count.clear(); shoot('second'); lazy('an unchanged mesh is not subdivided again', count, (1, 1))
        me.vertices[100].co.x += .4; edit('cage: a vertex, without telling Blender', 1, 0); c = me.attributes.new('crease_edge', 'FLOAT', 'EDGE'); c.data.foreach_set('value', [1.] * len(me.edges)); edit('cage: creases', 1, 0); me.attributes['crease_edge'].data[40].value = 0; edit('cage: one crease', 1, 0, changes=not REAL)  # REAL: too small for the picture, the recorded arrays show it

        c = me.attributes.new('crease_vert', 'FLOAT', 'POINT'); c.data.foreach_set('value', [.9] * len(me.vertices)); edit('cage: vertex creases', None, 0, changes=False)
        me.polygons.foreach_set('use_smooth', [True] * len(me.polygons)); edit('cage: smooth', 1, 0); me.uv_layers[0].data[100].uv.x += .6; edit('cage: texture coordinates', 1, 0); me.materials.append(D.materials['Second']); me.polygons[30].material_index = 1; edit('cage: material of a face', 1, 0)
        s.render_levels = 2; edit('subdivision level', 1, 0, tell=o); s.use_limit_surface = False; edit('limit surface', 1, 0); s.subdivision_type = 'SIMPLE'; edit('simple subdivision', 1, 0); s.subdivision_type = 'CATMULL_CLARK'; s.boundary_smooth = 'PRESERVE_CORNERS'; edit('boundary', 1, 0); s.uv_smooth = 'NONE'; edit('texture coordinates of the subdivision', 1, 0, changes=not REAL); s.use_creases = False; edit('creases not used', 1, 0)
        s.show_render = False; edit('subdivision hidden', 1, 0, tell=o); s.show_render = True; edit('and shown', 1, 0, tell=o); sc.render.use_simplify = True; sc.render.simplify_subdivision_render = 1; edit('simplify', 1, 0); sc.render.simplify_subdivision_render = 0; edit('simplify to nothing', 1, 0); sc.render.use_simplify = False; edit('simplify off', 1, 0)
        m = o.modifiers.new('m', 'MIRROR'); o.modifiers.move(1, 0); m.use_axis = (False, True, False); edit('mirror', 1, 0); count.clear(); shoot('again'); lazy('nor is a mirrored one', count, (1, 1)); m.use_axis = (False, False, True); edit('mirror axis', 1, 0); m.use_bisect_axis = (False, False, True); edit('mirror cuts', 1, 0)
        h = add(sc, 'Plane', None, (.3, 0, .6)); m.mirror_object = h; edit('mirror object', 1, 0); h.location.x = 1.; h.rotation_euler.y = .5; edit('mirror object moved', 1, 0); o.location.z += .5; edit('object moved against its mirror', 1, 0); h.parent = D.objects['Ball']; D.objects['Ball'].location.x -= .4; edit('mirror object moved by its parent', 1, 0); D.objects.remove(h); edit('mirror object deleted', 1, 0)
        o['level'] = 1; d = s.driver_add('render_levels').driver; v = d.variables.new(); v.targets[0].id = o; v.targets[0].data_path = '["level"]'; d.expression = 'var'; d.type = 'SUM'; edit('driven level', 1, 0); o['level'] = 2; o.update_tag(); edit('and its driver', 1, 0); s.driver_remove('render_levels')
        x = o.modifiers.new('b', 'DISPLACE'); x.strength = .1; edit('another modifier behind', 1, 0); o.modifiers.move(2, 0); edit('and in front', 1, 0); x.strength = .2; edit('its value', 1, 0); o.modifiers.remove(x); edit('and gone', 1, 0)
        k = o.shape_key_add(name='Basis') and o.shape_key_add(name='K'); k.data[50].co.z += 1; k.value = 1; edit('shape key', 1, 0); k.value = .5; edit('shape key value', 1, 0); o.shape_key_clear(); edit('shape keys gone', 1, 0)
        t.links.new(t.nodes.new('ShaderNodeTexCoord').outputs['Generated'], n.inputs['Base Color']); edit('generated coordinates', 1, 0); me.use_auto_texspace = False; me.texspace_size = (.3, .5, .4); edit('texture space', 1, 0); c = me.color_attributes.new('c', 'BYTE_COLOR', 'CORNER'); a = t.nodes.new('ShaderNodeAttribute'); a.attribute_name = 'c'; t.links.new(a.outputs[0], n.inputs['Base Color']); c.data[70].color = (1, 0, 0, 1); edit('colours', 1, 0); me.color_attributes['c'].data[90].color = (1, 1, 0, 1); edit('one colour', 1, 0)
        p = add(sc, 'Pair', me, (-2, 2, 2)); p.modifiers.new('p', 'SUBSURF').render_levels = 1; edit('the same cage in another object', 1, 0); me.vertices[10].co.y -= .5; edit('cage of both', 2, 0); o.data = D.objects['Ball'].data; edit('another cage', 1, 0); o.data = me; edit('and back', 1, 0)
        co = D.collections.new('C'); co.objects.link(p); sc.collection.objects.unlink(p); e = add(sc, 'Copies', None, (-.5, 0, .3)); e.instance_type = 'COLLECTION'; e.instance_collection = co; e2 = add(sc, 'More', None, (.8, 0, .6)); e2.instance_type = 'COLLECTION'; e2.instance_collection = co; edit('only as instances', 1, 0); me.vertices[20].co.y -= .8; edit('cage of instances', 2, 0); p.modifiers[0].render_levels = 2; edit('subdivision of instances', 1, 0, tell=p)
        count.clear(); shoot('once more'); lazy('instanced meshes are not subdivided again either', count, (2, 2))
        if 'use_adaptive_subdivision' in s.bl_rna.properties: s.use_adaptive_subdivision = True; edit('adaptive', None, 0); s.adaptive_pixel_size = 6.; edit('adaptive size', None, 0); sc.camera.location.y += 2; edit('adaptive, camera nearer', None, 0); s.use_adaptive_subdivision = False; edit('not adaptive', None, 0, changes=not REAL)
        s.keyframe_insert('show_render', frame=20); s.show_render = False; s.keyframe_insert('show_render', frame=30); sc.frame_set(20); edit('keyed, frame 20', None, 0, changes=False); sc.frame_set(31); edit('keyed, frame 31', None, 0)
        sc.render.use_motion_blur = True; o.keyframe_insert('location', frame=31); o.location.x += 1; o.keyframe_insert('location', frame=32); edit('motion blur', None, None, changes=False); me.vertices[30].co.y -= .8; edit('motion blur, cage', None, None); sc.render.use_motion_blur = False; edit('without motion blur', None, None)
    finally: Exporter._inputs = f


def caged():
    """The same for a stack that only ends in a subdivision: the mesh before it tells whether the result is another one."""
    from tambora.export import Exporter
    sc = build(); D = bpy.data; o = D.objects['Monkey']; me = o.data; s = o.modifiers['sub']; count = []; f = Exporter._inputs
    Exporter._inputs = lambda self, dg, geos, dice: (r := f(self, dg, geos, dice), count.append((len(r), sum(x._data is None and x.kind == 'MESH' for x in geos.values()))))[0]
    try:
        me.uv_layers[0] if me.uv_layers else me.uv_layers.new(); n = principled(D.materials['Monkey']); t = D.materials['Monkey'].node_tree; im = t.nodes.new('ShaderNodeTexImage'); im.image = D.images['Paint']; t.links.new(im.outputs[0], n.inputs['Base Color'])
        x = o.modifiers.new('b', 'DISPLACE'); x.strength = .1; o.modifiers.move(1, 0); shoot('first'); count.clear(); shoot('second'); lazy('a deformed mesh that stayed the same is not subdivided again', count, (1, 1))
        x.strength = .2; edit('deformed: strength', 1, 0); me.vertices[100].co.x += .4; edit('deformed: a vertex, without telling Blender', 1, 0); c = me.attributes.new('crease_edge', 'FLOAT', 'EDGE'); c.data.foreach_set('value', [1.] * len(me.edges)); edit('deformed: creases', 1, 0)
        me.polygons.foreach_set('use_smooth', [True] * len(me.polygons)); edit('deformed: smooth', 1, 0)
        for c in range(0, len(me.loops), 3): me.uv_layers[0].data[c].uv.x += .6
        edit('deformed: texture coordinates', 1, 0); me.materials.append(D.materials['Second']); me.polygons.foreach_set('material_index', [k % 2 for k in range(len(me.polygons))]); edit('deformed: material of faces', 1, 0)
        s.render_levels = 2; edit('deformed: level', 1, 0, tell=o); s.use_limit_surface = False; edit('deformed: limit surface', 1, 0, changes=not REAL); s.subdivision_type = 'SIMPLE'; edit('deformed: simple', 1, 0); s.subdivision_type = 'CATMULL_CLARK'; s.use_creases = False; edit('deformed: creases not used', 1, 0); s.use_creases = True
        s.show_render = False; edit('deformed: subdivision hidden', 1, 0, tell=o); s.show_render = True; edit('deformed: and shown', 1, 0, tell=o); sc.render.use_simplify = True; sc.render.simplify_subdivision_render = 1; edit('deformed: simplify', 1, 0); sc.render.use_simplify = False; edit('deformed: simplify off', 1, 0)
        k = o.shape_key_add(name='Basis') and o.shape_key_add(name='K'); k.data[50].co.z += 1; k.value = 1; edit('deformed: shape key', 1, 0); k.value = .5; edit('deformed: shape key value', 1, 0); count.clear(); shoot('again'); lazy('nor is one with a shape key', count, (1, 1)); o.shape_key_clear(); edit('deformed: shape keys gone', 1, 0)
        t.links.new(t.nodes.new('ShaderNodeTexCoord').outputs['Generated'], n.inputs['Base Color']); edit('deformed: generated coordinates', 1, 0); me.use_auto_texspace = False; me.texspace_size = (.3, .5, .4); edit('deformed: texture space', 1, 0)
        x.strength = .1; x.keyframe_insert('strength', frame=20); x.strength = .4; x.keyframe_insert('strength', frame=30); sc.frame_set(20); edit('deformed: frame 20', None, 0); sc.frame_set(25); edit('deformed: frame 25', 1, 0); sc.frame_set(31); edit('deformed: frame 31', 1, 0); count.clear(); sc.frame_set(33); shoot('frame 33'); lazy('nor in a frame where nothing moves', count, (1, 1))
        y = o.modifiers.new('c', 'DISPLACE'); y.strength = .1; edit('deformed: a modifier behind', 1, 0); y.strength = .3; edit('deformed: its strength', 1, 0); o.modifiers.remove(y); edit('deformed: gone', 1, 0)
    finally: Exporter._inputs = f


def textures():
    sc = build(); D = bpy.data; paint = D.images['Paint']; filed = D.images['file.png']; shoot('first')
    set_pixels(paint, (.1, .2, .9)); edit('painted over', 0, 1, tell=paint)
    a = np.empty(4 * 32 * 32, np.float32); paint.pixels.foreach_get(a); a[4 * 500:4 * 520] = 1; paint.pixels.foreach_set(a); edit('some pixels, without telling Blender', 0, 1, tell=paint)
    st = os.stat(TMP / 'file.png'); save_file(TMP / 'file.png', (.9, .9, .1)); filed.reload(); edit('file changed and reloaded', 0, 1)
    save_file(TMP / 'file.png', (.9, .1, .9)); os.utime(TMP / 'file.png', ns=(st.st_atime_ns, st.st_mtime_ns)); edit('file changed on disk only, with its old date', 0, 1, tell=filed)
    save_file(TMP / 'other.png', (.1, .9, .9)); filed.filepath = str(TMP / 'other.png'); edit('another file', 0, 1)
    filed.pack(); edit('packed', 0, 1, changes=False); filed.pixels[0:400] = [.5] * 400; filed.update(); edit('a packed image painted', 0, 1, tell=filed); filed.pack(); edit('packed again', 0, 1, changes=False, tell=filed)
    paint.colorspace_settings.name = 'Non-Color'; edit('colour space', 0, 1); paint.scale(16, 16); edit('image scaled', 0, 1, changes=not REAL, tell=paint)
    D.materials['Painted'].node_tree.nodes['Image'].image = filed; edit('other image in the node', 0, 1)
    sc.render.use_simplify = True; sc.cycles.texture_limit_render = '128'; edit('texture limit that changes nothing', 0, 2, changes=False)
    D.materials['Painted'].node_tree.nodes['Image'].image = picture('Large', (.2, .6, .3), 256); edit('a large texture', 0, 1); sc.cycles.texture_limit_render = 'OFF'; edit('no texture limit', 0, 2, changes=not REAL); sc.cycles.texture_limit_render = '128'; edit('texture limit', 0, 2, changes=not REAL)
    glow = picture('Glow', (1, .5, .1)); box = D.objects['Box']; box.data.materials[0] = material('Glow', glow, emit=6.); edit('emission from a texture', 0, 2); set_pixels(glow, (.1, .3, 1)); edit('its pixels', 0, 2, tell=glow)
    sky = picture('Sky', (.2, .5, 1)); t = D.worlds['W'].node_tree; n = t.nodes.new('ShaderNodeTexEnvironment'); n.image = sky; t.links.new(n.outputs[0], t.nodes['Background'].inputs[0]); edit('world from a texture', 0, 2); set_pixels(sky, (1, .2, .1)); edit('pixels of the world', 0, 3, tell=sky)


def materials():
    sc = build(); D = bpy.data; shoot('first'); b = principled(D.materials['Ball'])
    b.inputs['Base Color'].default_value = (.9, .1, .1, 1); edit('a node value', 0, 0); b.inputs['Alpha'].default_value = .4; edit('transparency', 0, 0); b.inputs['Alpha'].default_value = 1; b.inputs['Transmission Weight'].default_value = 1; edit('glass', 0, 0)
    t = D.materials['Ball'].node_tree; n = t.nodes.new('ShaderNodeTexNoise'); t.links.new(n.outputs[0], b.inputs['Base Color']); edit('a node (it asks for generated coordinates)', 1, 0);
    r = t.nodes.new('ShaderNodeValToRGB'); t.links.new(n.outputs[0], r.inputs[0]); t.links.new(r.outputs[0], b.inputs['Base Color']); edit('a colour ramp', 0, 0, changes=not REAL); r.color_ramp.elements[0].color = (.9, .1, .1, 1); edit('its colour', 0, 0); r.color_ramp.elements[1].position = .6; edit('its position', 0, 0); r.color_ramp.interpolation = 'CONSTANT'; edit('its interpolation', 0, 0)
    q = t.nodes.new('ShaderNodeRGBCurve'); t.links.new(r.outputs[0], q.inputs[1]); t.links.new(q.outputs[0], b.inputs['Base Color']); p = q.mapping.curves[0].points; p[0].location = (0, .6); q.mapping.update(); edit('a curve', 0, 0); p[0].location = (0, .2); q.mapping.update(); edit('a point of the curve', 0, 0, tell=t); p.new(.5, .9); q.mapping.update(); edit('a new point', 0, 0, tell=t); p[1].handle_type = 'VECTOR'; q.mapping.update(); edit('its handle', 0, 0, tell=t)
    D.objects['Ball'].data.materials[0] = D.materials['Second']; edit('another material', 0, 0); D.materials.remove(D.materials['Ball']); edit('a material deleted', 0, 0, changes=False)
    m = D.materials['Painted']; h = m.node_tree.nodes.new('ShaderNodeDisplacement'); m.displacement_method = 'DISPLACEMENT'; m.node_tree.links.new(m.node_tree.nodes['Image'].outputs[0], h.inputs['Height']); m.node_tree.links.new(h.outputs[0], next(x for x in m.node_tree.nodes if x.type == 'OUTPUT_MATERIAL').inputs['Displacement']); edit('displacement', None, 0)
    h.inputs['Scale'].default_value = .4; edit('displacement scale', None, 0); set_pixels(D.images['Paint'], (.2, .3, .2)); edit('pixels of the displacement', None, 1, tell=D.images['Paint']); D.objects['Grid'].data.materials[0] = D.materials['Second']; edit('displacement gone', None, 0)
    m = D.materials['Second']; t = m.node_tree; b = principled(m); gr = D.node_groups.new('G', 'ShaderNodeTree'); gr.interface.new_socket('C', in_out='OUTPUT', socket_type='NodeSocketColor'); c = gr.nodes.new('ShaderNodeRGB'); gr.links.new(c.outputs[0], gr.nodes.new('NodeGroupOutput').inputs[0]); gn = t.nodes.new('ShaderNodeGroup'); gn.node_tree = gr; t.links.new(gn.outputs[0], b.inputs['Base Color'])
    c.outputs[0].default_value = (.8, .1, .1, 1); edit('a node group', 0, 0); c.outputs[0].default_value = (.1, .1, .8, 1); edit('a colour inside it', 0, 0); mx = gr.nodes.new('ShaderNodeGamma'); gr.links.new(c.outputs[0], mx.inputs[0]); gr.links.new(mx.outputs[0], gr.nodes['Group Output'].inputs[0]); mx.inputs[1].default_value = 3; edit('a node inside it', 0, 0); mx.mute = True; edit('muted', 0, 0)
    sc['k'] = .9; d = c.outputs[0].driver_add('default_value', 1).driver; d.type = 'SUM'; v = d.variables.new(); v.type = 'SINGLE_PROP'; v.targets[0].id_type = 'SCENE'; v.targets[0].id = sc; v.targets[0].data_path = '["k"]'; edit('a driven colour', 0, 0); sc['k'] = .2; sc.update_tag(); edit('and its driver', 0, 0)
    r = b.inputs['Roughness']; r.default_value = .1; r.keyframe_insert('default_value', frame=1); r.default_value = 1; r.keyframe_insert('default_value', frame=20); sc.frame_set(1); edit('a keyed value', 0, 0); sc.frame_set(15); edit('at another frame', 0, 0)
    h = add(sc, 'Here', None, (0, 0, 0)); q = t.nodes.new('ShaderNodeTexCoord'); q.object = h; t.links.new(q.outputs['Object'], b.inputs['Base Color']); edit('coordinates of an object', 0, 0); h.location = (-2, 0, 1); edit('which moves', 0, 0)
    t.links.new(b.outputs[0], next(x for x in t.nodes if x.type == 'OUTPUT_MATERIAL').inputs[0]); a = t.nodes.new('ShaderNodeAttribute'); a.attribute_type = 'VIEW_LAYER'; a.attribute_name = 'tone'; sc['tone'] = .2; t.links.new(a.outputs['Color'], b.inputs['Base Color']); edit('a value of the scene', 0, 0); sc['tone'] = .9; edit('changed', 0, 0)
    em = next(n for n in D.worlds['W'].node_tree.nodes if n.type == 'BACKGROUND'); em.inputs[1].default_value = .1; edit('strength of the world', 0, 0); l = D.objects['Lamp'].data; l.use_nodes = True; e = next(n for n in l.node_tree.nodes if n.type == 'EMISSION'); e.inputs[0].default_value = (1, .2, .1, 1); edit('nodes of a lamp', 0, 0); e.inputs[0].default_value = (.1, .2, 1, 1); edit('their colour', 0, 0)


def undo():
    sc = build(); D = bpy.data; bpy.context.preferences.edit.use_global_undo = True; bpy.ops.ed.undo_push(message='start'); shoot('first'); D.objects['Grid'].data.vertices[70].co.z += .5; principled(D.materials['Ball']).inputs['Base Color'].default_value = (.9, .1, .1, 1); bpy.ops.ed.undo_push(message='edit'); edit('before undo', 1, 0)
    z = D.objects['Grid'].data.vertices[70].co.z; a, _ = shoot('kept'); bpy.ops.ed.undo(); check('undo took the vertex back', abs(bpy.data.objects['Grid'].data.vertices[70].co.z - z) > .4); edit('undo', 1, 1); bpy.ops.ed.redo(); edit('redo', 1, 1)


def limits():
    sc = build(); name = [None]; shoot('first'); held = lambda: context._pool['idle'].ctx.info().vramAllocated; empty = lambda: (context._pool['idle'].forget(), held())[1]
    h = held(); e = empty(); check('something is kept', h > e, (h, e)); shoot('a'); sc.tambora.reuse_assets = False; _, up = shoot('b'); check('switched off: nothing is left', held() <= e and len(context._pool) == 1, (held(), e)); _, up = shoot('c'); check('switched off: all is uploaded', up[0] == 5 and up[1] == 2, up)
    sc.tambora.reuse_assets = True; shoot('d'); keep, engine.KEEP_SHARE = engine.KEEP_SHARE, 1e-9
    try: shoot('e'); check('nothing is kept beyond the share of the memory', held() <= e, held())
    finally: engine.KEEP_SHARE = keep
    shoot('f'); check('kept again', held() > e); check('and the allocator keeps large blocks', hostmem._kept); engine._expire(); check('freed after a while, the device stays', held() <= e and not hostmem._kept and list(context._pool) == ['idle']); shoot('v'); check('kept for the next still', held() > e)
    parked = context._pool['idle']
    view = engine.open_session('view', sc)
    try:
        check('viewport takes the idle device', view is parked and 'idle' not in context._pool)
        check('freed when a viewport starts', view.ctx.info().vramAllocated <= e and not hostmem._kept)
    finally:
        view.close()
    edit('after that', None, None, changes=False)
    short = []; real = context.Context.begin; notes = context.Context.notes  # the library had to shrink textures because the old scene was still there
    context.Context.begin = lambda self, st: (short.append(1), real(self, st))[1]; context.Context.notes = lambda self: (['Not enough GPU memory: textures were reduced in size to fit'] if len(short) == 1 else []) + notes(self)
    try: _, up = shoot('g')
    finally: context.Context.begin, context.Context.notes = real, notes
    check('short of memory: once more from an empty scene', len(short) == 2 and up[0] >= 5 and up[1] >= 2, (len(short), up))
    # four scenes one after the other: what is kept is the last one, not all of them
    size = []
    for k in range(4): build(); shoot('x'); size.append(held())
    check('memory does not grow from scene to scene', max(size) - min(size) < 1 << 20, size); bpy.ops.wm.read_factory_settings(use_empty=True); check('opening a file frees everything', not context._pool and not tb_geometry._cache.items and not tb_images._cache.items)


run(steady, meshes, evaluated, together, subdivided, caged, textures, materials, undo, *(() if KEEP else (limits,)))
