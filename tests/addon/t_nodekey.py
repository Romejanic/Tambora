"""export/nodekey.py: whatever changes the program of a material changes its key. Every property and every input of every shader node is set to other
values; each time the compiler runs, and where its result is another one the key has to be another one too."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from tambora import vm
from tambora.export.nodekey import NodeKeys
tambora.register(); sc = bpy.context.scene
IM = [bpy.data.images.new(n, 4, 4) for n in 'ab']; IM[1].colorspace_settings.name = 'Non-Color'
OB = [bpy.data.objects.new(n, None) for n in 'ab']; OB[1].location = 1, 2, 3; [sc.collection.objects.link(o) for o in OB]; bpy.context.view_layer.update()
TX = [bpy.data.texts.new(n) for n in 'ab']; TX[0].write('IESNA:LM-63-2002\nTILT=NONE\n1 1000 1 3 1 1 2 0 0 0\n1 1 10\n0 45 90\n0\n100 50 0\n'); GR = []
for n in 'ab':
    g = bpy.data.node_groups.new(n, 'ShaderNodeTree'); g.interface.new_socket('V', in_out='INPUT', socket_type='NodeSocketFloat'); g.interface.new_socket('V', in_out='OUTPUT', socket_type='NodeSocketFloat')
    i, o = g.nodes.new('NodeGroupInput'), g.nodes.new('NodeGroupOutput'); m = g.nodes.new('ShaderNodeMath'); m.operation = 'ADD' if n == 'a' else 'MULTIPLY'; m.inputs[1].default_value = .2; g.links.new(i.outputs[0], m.inputs[0]); g.links.new(m.outputs[0], o.inputs[0]); GR.append(g)
POOL = dict(Image=IM, Object=OB, Text=TX, NodeTree=GR)


def compiled(m):
    """What compile_material returns, free of addresses."""
    p = vm.compile_material(m, image_slot=lambda im, *a: (1 + IM.index(im) if im in IM else 3, 0), scene=sc)
    return p.code.tobytes(), {k: v for k, v in vars(p).items() if k not in ('code', 'images', 'objects')}.__repr__(), [(o.name, tuple(map(tuple, o.matrix_world)), w) for o, w in p.objects]


def others(o, p):
    """Values to try for a property: every entry of a menu, a few numbers."""
    v = getattr(o, p.identifier)
    if p.type == 'ENUM':
        if p.is_enum_flag: return []
        try: o.path_resolve(p.identifier); items = [i.identifier for i in p.enum_items]
        except Exception: items = []
        return [i for i in items if i != v]
    if p.type == 'BOOLEAN': return [[not x for x in v]] if p.is_array else [not v]
    if p.type in ('INT', 'FLOAT'):
        if p.is_array: return [[x * .5 + .3 for x in v] if p.type == 'FLOAT' else [x + 1 for x in v]] if not isinstance(v[0], mathutils_vector) else []
        return [v + 1, v * .5 + .25] if p.type == 'FLOAT' else [v + 1, v + 2]
    if p.type == 'STRING': return [v + 'x']
    if p.type == 'POINTER': return [x for x in POOL.get(p.fixed_type.identifier, []) if x != v]
    return []


import mathutils; mathutils_vector = mathutils.Vector; COUNT = dict(nodes=0, edits=0, other=0, none=0); MISSED = []

def attempt(m, name, o, p):
    v = getattr(o, p.identifier); v = list(v) if getattr(p, 'is_array', False) else v
    for x in others(o, p):
        a, ka = compiled(m), NodeKeys().get(m)
        try: setattr(o, p.identifier, x)
        except Exception: continue
        judge(m, f'{name}.{p.identifier} = {x!r}', a, ka)
    try: setattr(o, p.identifier, v)
    except Exception: pass

def judge(m, what, a, ka):
    b, kb = compiled(m), NodeKeys().get(m); COUNT['edits'] += 1
    if kb is None or ka is None: COUNT['none'] += 1
    elif a != b:
        COUNT['other'] += 1
        if ka == kb: MISSED.append(what)

def structs(o, p):
    if p.type == 'POINTER' and p.identifier != 'rna_type' and getattr(o, p.identifier) is not None and not isinstance(getattr(o, p.identifier), (bpy.types.ID, bpy.types.Node)): yield getattr(o, p.identifier)
    if p.type == 'COLLECTION' and p.identifier not in ('inputs', 'outputs', 'internal_links', 'panel_states'): yield from getattr(o, p.identifier)

def walk(m, name, o, skip, depth=0):
    for p in o.bl_rna.properties:
        if p.identifier in skip or p.identifier == 'rna_type': continue
        if not p.is_readonly: attempt(m, name, o, p)
        if depth < 4:
            for s in structs(o, p): walk(m, f'{name}.{p.identifier}', s, (), depth + 1)


EDITOR = {p.identifier for p in bpy.types.Node.bl_rna.properties} - {'mute', 'name'}
def material():
    m = bpy.data.materials.new('m'); m.node_tree.nodes.clear(); out = m.node_tree.nodes.new('ShaderNodeOutputMaterial'); return m, m.node_tree, out

def plug(t, n, out, k):
    """Output k of the node becomes the surface, bump or emission."""
    s = n.outputs[k]
    if s.type == 'SHADER':
        t.links.new(s, out.inputs['Surface']); return
    e = t.nodes.new('ShaderNodeEmission'); t.links.new(s, e.inputs['Color']); t.links.new(e.outputs[0], out.inputs['Surface'])

kinds = [n for n in dir(bpy.types) if n.startswith(('ShaderNode', 'FunctionNode', 'GeometryNodeInputSceneTime')) and not n.startswith(('ShaderNodeOutput', 'ShaderNodeTree', 'ShaderNodeCustom'))]; tried = []
for kind in kinds:
    m, t, out = material()
    try: n = t.nodes.new(kind)
    except Exception: bpy.data.materials.remove(m); continue
    tried.append(kind); COUNT['nodes'] += 1
    for p in n.bl_rna.properties:  # something to read from
        if p.type == 'POINTER' and p.identifier not in EDITOR and not p.is_readonly and p.fixed_type.identifier in POOL: setattr(n, p.identifier, POOL[p.fixed_type.identifier][0])
    for k in range(len(n.outputs)):
        if not n.outputs[k].enabled and kind != 'ShaderNodeMix': continue
        plug(t, n, out, k)
        if k == 0 or kind in ('ShaderNodeMix', 'ShaderNodeTexImage', 'ShaderNodeTexVoronoi'): walk(m, f'{kind}[{k}]', n, EDITOR)
        for i, s in enumerate(list(n.inputs)):
            d = s.bl_rna.properties.get('default_value')
            if d is not None: attempt(m, f'{kind}[{k}].inputs[{i}]', s, d)
        a, ka = compiled(m), NodeKeys().get(m); n.mute = True; judge(m, f'{kind}[{k}] muted', a, ka); n.mute = False
    bpy.data.materials.remove(m)
check('every node type was tried', COUNT['nodes'] > 90 and COUNT['other'] > 600, COUNT)
check('every edit that changes a program changes its key', not MISSED, (len(MISSED), MISSED[:12]))


# links, groups, the material itself, and what nodes point to
def step(m, what, f, expect=True):
    """expect: the program has to be another one, so that the check means something."""
    a, ka = compiled(m), NodeKeys().get(m); f(); bpy.context.view_layer.update(); b, kb = compiled(m), NodeKeys().get(m)
    check(f'{what}: another key', ka is not None and kb is not None and (a != b or not expect) and ka != kb, '' if a != b or not expect else 'the program is the same')

m, t, out = material(); N, L = t.nodes, t.links; p = N.new('ShaderNodeBsdfPrincipled'); L.new(p.outputs[0], out.inputs[0]); r = N.new('ShaderNodeTexNoise'); v = N.new('ShaderNodeTexVoronoi'); g = N.new('ShaderNodeGroup'); g.node_tree = GR[0]
check('the same key twice', NodeKeys().get(m) == NodeKeys().get(m) != None)
step(m, 'new link', lambda: L.new(r.outputs[0], p.inputs['Roughness'])); step(m, 'link from another node', lambda: L.new(v.outputs[0], p.inputs['Roughness'])); step(m, 'link from another socket', lambda: L.new(v.outputs['Color'], p.inputs['Roughness']))
step(m, 'muted link', lambda: setattr(p.inputs['Roughness'].links[0], 'is_muted', True)); step(m, 'removed link', lambda: L.remove(p.inputs['Roughness'].links[0]), False)
step(m, 'group linked', lambda: L.new(g.outputs[0], p.inputs['Roughness'])); step(m, 'value inside a group', lambda: setattr(GR[0].nodes['Math'].inputs[1], 'default_value', .123)); step(m, 'input of a group', lambda: setattr(g.inputs[0], 'default_value', .321)); step(m, 'another group', lambda: setattr(g, 'node_tree', GR[1]))
outer = bpy.data.node_groups.new('outer', 'ShaderNodeTree'); outer.interface.new_socket('V', in_out='OUTPUT', socket_type='NodeSocketFloat'); gi = outer.nodes.new('ShaderNodeGroup'); gi.node_tree = GR[1]; gi.inputs[0].default_value = .4; outer.links.new(gi.outputs[0], outer.nodes.new('NodeGroupOutput').inputs[0])
step(m, 'a group in a group', lambda: (setattr(g, 'node_tree', outer), L.new(g.outputs[0], p.inputs['Roughness']))); step(m, 'value two groups down', lambda: setattr(GR[1].nodes['Math'].inputs[1], 'default_value', .77))
tex = N.new('ShaderNodeTexImage'); tex.image = IM[0]; step(m, 'image', lambda: L.new(tex.outputs[0], p.inputs['Base Color'])); step(m, 'colour space of an image', lambda: setattr(IM[0].colorspace_settings, 'name', 'Non-Color'), False); step(m, 'alpha mode of an image', lambda: setattr(IM[0], 'alpha_mode', 'NONE'))
co = N.new('ShaderNodeTexCoord'); co.object = OB[0]; step(m, 'object coordinates', lambda: L.new(co.outputs['Object'], tex.inputs[0])); step(m, 'their object moves', lambda: setattr(OB[0], 'location', (0, 0, 5)))
ramp = N.new('ShaderNodeValToRGB'); step(m, 'ramp', lambda: (L.new(r.outputs[0], ramp.inputs[0]), L.new(ramp.outputs[0], p.inputs['Base Color']))); step(m, 'stop of a ramp moved', lambda: setattr(ramp.color_ramp.elements[0], 'position', .2)); step(m, 'stop of a ramp added', lambda: ramp.color_ramp.elements.new(.6).__setattr__('color', (1, 0, 0, 1)))
cv = N.new('ShaderNodeRGBCurve'); step(m, 'curves', lambda: (L.new(r.outputs[1], cv.inputs[1]), L.new(cv.outputs[0], p.inputs['Base Color']))); step(m, 'point of a curve added', lambda: cv.mapping.curves[0].points.new(.5, .9)); step(m, 'point of a curve moved', lambda: (setattr(cv.mapping.curves[0].points[1], 'location', (.5, .1)), cv.mapping.update()))
d = N.new('ShaderNodeDisplacement'); L.new(r.outputs[0], d.inputs['Height']); step(m, 'displacement', lambda: L.new(d.outputs[0], out.inputs['Displacement'])); step(m, 'displacement method', lambda: setattr(m, 'displacement_method', 'BOTH' if m.displacement_method != 'BOTH' else 'BUMP'))
step(m, 'emission sampling', lambda: setattr(m.cycles, 'emission_sampling', 'NONE')); vol = N.new('ShaderNodeVolumeScatter'); step(m, 'volume', lambda: L.new(vol.outputs[0], out.inputs['Volume']))
def second(): o2 = N.new('ShaderNodeOutputMaterial'); o2.is_active_output = True; L.new(N.new('ShaderNodeEmission').outputs[0], o2.inputs[0])
step(m, 'another active output', second); step(m, 'AOV output', lambda: (a := N.new('ShaderNodeOutputAOV')) and setattr(a, 'aov_name', 'x'))

w = sc.world or bpy.data.worlds.new('w'); bg = next(n for n in w.node_tree.nodes if n.type == 'BACKGROUND'); a = NodeKeys().get(w); bg.inputs[1].default_value += .5; check('world: another key', a != NodeKeys().get(w) != None)
for kind in ('ShaderNodeTexIES', 'GeometryNodeInputSceneTime', 'ShaderNodeScript'):
    m, t, out = material()
    try: t.nodes.new(kind)
    except RuntimeError: continue
    check(f'{kind}: no key, compiled every time', NodeKeys().get(m) is None)
m, t, out = material(); a = t.nodes.new('ShaderNodeAttribute'); a.attribute_type = 'VIEW_LAYER'; check('view layer attribute: no key', NodeKeys().get(m) is None)
if os.environ.get('TAMBORA_LIB') != 'fake':  # the same edits with the trees hashed in place by the library
    from tambora.export.nodekey import Native
    check('trees are read in place', isinstance(NodeKeys.native, Native) and bin(NodeKeys.native.known).count('1') >= 7, vars(NodeKeys.native).get('known') if NodeKeys.native else NodeKeys.native)
    m, t, out = material(); n = t.nodes.new('ShaderNodeEmission'); t.links.new(n.outputs[0], out.inputs[0]); a = NodeKeys().get(m); n.select = not n.select; n.location.x += 50; check('selecting and moving a node in the editor: the same key', a == NodeKeys().get(m) != None)
    import threading; ms = []; bad = []  # a render and the viewport read at the same time
    for i in range(24): m2, t2, o2 = material(); [t2.nodes.new('ShaderNodeEmission') for _ in range(i + 1)]; ms.append(m2)
    want = [NodeKeys().get(x) for x in ms]; old = sys.getswitchinterval(); sys.setswitchinterval(1e-6)
    def loop(order): bad.extend(i for _ in range(60) for k in [NodeKeys()] for i in order if k.get(ms[i]) != want[i])
    ts = [threading.Thread(target=loop, args=(o,)) for o in (range(24), range(23, -1, -1))]; [x.start() for x in ts]; [x.join() for x in ts]; sys.setswitchinterval(old); check('two threads at once: each its own keys', len(set(want)) == 24 and not bad, len(bad))
    kept = NodeKeys.native; NodeKeys.native = False; b = NodeKeys().get(m); NodeKeys.native = kept; check('without the library: a key too', b not in (None, a))
g = bpy.data.node_groups.new('deep', 'ShaderNodeTree'); g.nodes.new('ShaderNodeTexIES'); m, t, out = material(); t.nodes.new('ShaderNodeGroup').node_tree = g; k = NodeKeys(); check('an IES file inside a group: no key', k.get(m) is None and k.get(m) is None)
run()
