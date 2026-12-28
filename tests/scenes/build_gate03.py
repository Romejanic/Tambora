"""blender -b --factory-startup -P build_gate03.py -- gate03.blend instances.blend : writes the two gate 3 files with plain bpy calls; Tambora is not involved."""
import sys, os, math; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy, numpy as np, mathutils, gate03_desc as D
IN = dict(base='Base Color', metallic='Metallic', roughness='Roughness', transmission='Transmission Weight', emission='Emission Color', emission_strength='Emission Strength', alpha='Alpha')
def mesh(name, g, smooth):
    v, f = g; m = bpy.data.meshes.new(name); m.from_pydata(v.tolist(), [], f.tolist()); m.shade_smooth() if smooth else m.shade_flat(); m.update(); return m
def material(name, kw):
    m = bpy.data.materials.new(name)
    if not m.node_tree: m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    for k, x in kw.items(): b.inputs[IN[k]].default_value = (*x, 1) if isinstance(x, tuple) else x
    return m
def start():
    bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene; r = sc.render; r.engine = 'CYCLES'; r.resolution_x, r.resolution_y, r.resolution_percentage = D.W, D.H, 100; w = bpy.data.worlds.new('World'); sc.world = w; w.light_settings.distance, w.light_settings.ao_factor = D.SETTINGS["aoDistance"], D.SETTINGS["aoFactor"]
    if not w.node_tree: w.use_nodes = True
    n = next((n for n in w.node_tree.nodes if n.type == 'BACKGROUND'), None)
    if n is None: n = w.node_tree.nodes.new('ShaderNodeBackground'); o = w.node_tree.nodes.new('ShaderNodeOutputWorld'); w.node_tree.links.new(n.outputs[0], o.inputs[0])
    n.inputs[0].default_value = (*D.WORLD, 1); n.inputs[1].default_value = 1; return sc
def put(sc, name, data, M): o = bpy.data.objects.new(name, data); o.matrix_world = mathutils.Matrix(M.tolist()); sc.collection.objects.link(o); return o
def camera(sc, eye, at, fov):
    c = bpy.data.cameras.new('Camera'); c.sensor_fit = 'HORIZONTAL'; c.angle = math.radians(fov); c.clip_start, c.clip_end = .01, 1000; e, a = mathutils.Vector(eye), mathutils.Vector(at); o = bpy.data.objects.new('Camera', c); o.matrix_world = mathutils.Matrix.LocRotScale(e, (a - e).to_track_quat('-Z', 'Y'), None); sc.collection.objects.link(o); sc.camera = o
def lights(sc):
    for i, (k, d) in enumerate(D.LIGHTS):
        l = bpy.data.lights.new(k, dict(rect='AREA', point='POINT', spot='SPOT', sun='SUN')[k]); l.energy = d['power']; l.color = d.get('color', (1, 1, 1))
        if k == 'rect': l.shape = 'RECTANGLE'; l.size, l.size_y = d['size']
        if k in ('point', 'spot'): l.shadow_soft_size = d['radius']
        if k == 'spot': l.spot_size, l.spot_blend = d['spot']
        if k == 'sun': l.angle = d['angle']
        put(sc, f'{i}_{k}', l, d['M'])
a, b = sys.argv[sys.argv.index('--') + 1:]
sc = start(); ms = {k: mesh(k, *v) for k, v in D.MESHES.items()}; mt = {k: material(k, v) for k, v in D.MATERIALS.items()}
for i, (m, t, M) in enumerate(D.OBJECTS):
    o = put(sc, f'{i:02d}_{m}_{t}', ms[m], M)
    if not ms[m].materials: ms[m].materials.append(None)
    o.material_slots[0].link = 'OBJECT'; o.material_slots[0].material = mt[t]
lights(sc); camera(sc, D.EYE, D.AT, D.FOV); bpy.ops.wm.save_as_mainfile(filepath=a, compress=True)
# thousands of instances, three ways: linked objects, a collection instance, instances on vertices
sc = start(); mt = {k: material(k, v) for k, v in D.MATERIALS.items()}; ball, cube = mesh('ball', D.sphere(12), True), mesh('cube', D.cube(), False); ball.materials.append(mt['red']); cube.materials.append(mt['gold']); fl = mesh('floor', D.plane(90), False); fl.materials.append(mt['floor']); put(sc, 'floor', fl, D.T())
n = 60; rng = np.random.default_rng(3)
for i in range(n):
    for j in range(n): put(sc, f'o{i:02d}{j:02d}', (ball, cube)[(i + j) % 2], D.T((i - n / 2) * .9 + .45, (j - n / 2) * .9 + .45, .3, .3, rz=float(rng.uniform(0, 90))))      # 3600 linked objects
col = bpy.data.collections.new('cluster')
for k in range(20): o = bpy.data.objects.new(f'c{k}', cube if k % 2 else ball); o.matrix_world = mathutils.Matrix(D.T(*(rng.uniform(-1, 1, 3) * (1.2, 1.2, .8) + (0, 0, 1.2)).tolist(), .22).tolist()); col.objects.link(o)
for k in range(150): e = bpy.data.objects.new(f'i{k}', None); e.instance_type = 'COLLECTION'; e.instance_collection = col; a0 = k / 150 * 2 * math.pi; R = 34 + 3 * (k % 4); e.location = (R * math.cos(a0), R * math.sin(a0), 0); sc.collection.objects.link(e)  # 3000
v = np.stack(np.meshgrid(np.arange(50) * 1.1 - 27, np.arange(50) * 1.1 - 27), -1).reshape(-1, 2); pm = bpy.data.meshes.new('points'); pm.from_pydata([(x, y, 5 + .6 * math.sin(x * .3) * math.cos(y * .3)) for x, y in v], [], []); p = put(sc, 'points', pm, D.T()); p.instance_type = 'VERTS'; c = put(sc, 'child', ball, D.T(0, 0, 0, .12)); c.parent = p  # 2500
lights(sc); bpy.data.lights['rect'].energy = 60000; bpy.data.objects['0_rect'].location = (-25, -25, 30); camera(sc, (30, -52, 30), (0, -2, 0), 38); bpy.ops.wm.save_as_mainfile(filepath=b, compress=True)
