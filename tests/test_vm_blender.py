"""Material VM against Blender's own Cycles. Run: $BLENDER -b --factory-startup -P tests/test_vm_blender.py -- [--only REGEX] [--no-cycles], or -- --scenes a.blend b.blend

For every shader node and every enum mode a small material is compiled, executed on the GPU (tbTestVm: the same mesh, camera and attributes as the Blender
scene) and compared per pixel with a 1 sample Cycles CPU render of Emission(node output). Cycles is the independent reference; the constant folder of the
compiler is compared with the GPU result as well. Writes tests/results/vm/results.json and images for tests/vm_sheets.py."""
import sys, os, re, json, time, itertools, traceback, types, tempfile, ctypes as C
try: import bpy
except ImportError:  # started by tests/run.py: run inside Blender, without Cycles renders (the comparison with Cycles is a development tool)
    import subprocess; sys.exit(subprocess.run([os.environ['BLENDER'], '-b', '--factory-startup', '--python-exit-code', '1', '-P', os.path.abspath(__file__), '--', '--no-cycles', *sys.argv[1:]]).returncode)
import bmesh, numpy as np
from mathutils import Matrix, Euler, Vector
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); ARGS = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
pk = types.ModuleType('tambora'); pk.__path__ = [os.path.join(ROOT, 'addon', 'tambora')]; sys.modules['tambora'] = pk  # the package __init__ belongs to another branch
from tambora import binding as B, vm
OUT = os.path.join(ROOT, 'tests', 'results', 'vm'); os.makedirs(OUT, exist_ok=True); TMP = tempfile.mkdtemp(prefix='tbvm')
W, H = 160, 120
NODES_JSON = json.load(open(os.path.join(ROOT, 'docs', 'blender_5_3_1_nodes.json')))
ONLY = re.compile(ARGS[ARGS.index('--only') + 1]) if '--only' in ARGS else None; CYCLES = '--no-cycles' not in ARGS

os.environ.setdefault('TAMBORA_SUBMIT_LOCK', '/tmp/tambora_gpu.lock')  # as tests/lib/harness.py, which needs PIL: the engine holds the lock while a submission runs

# --- scene ------------------------------------------------------------------------------------------------------------
def build_scene():
    for o in list(bpy.data.objects): bpy.data.objects.remove(o)
    s = bpy.context.scene; bm = bmesh.new(); uv = bm.loops.layers.uv.new('UVMap')
    bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=12, radius=1, matrix=Matrix.Translation((-1.15, 0, 0)), calc_uvs=True)
    for f in bm.faces: f.smooth = True
    n = len(bm.faces); bmesh.ops.create_cube(bm, size=1.6, matrix=Matrix.Translation((1.15, 0, 0)) @ Euler((.35, .2, .6)).to_matrix().to_4x4(), calc_uvs=True); bmesh.ops.create_grid(bm, x_segments=4, y_segments=4, size=2.6, matrix=Matrix.Translation((0, .9, 0)) @ Euler((1.5708, 0, 0)).to_matrix().to_4x4(), calc_uvs=True)
    bmesh.ops.triangulate(bm, faces=bm.faces); me = bpy.data.meshes.new('M'); bm.to_mesh(me); bm.free(); me.uv_layers['UVMap'].active_render = True
    u2 = me.uv_layers.new(name='Second'); a = np.empty(len(me.loops) * 2, np.float32); me.uv_layers['UVMap'].uv.foreach_get('vector', a); a = a.reshape(-1, 2)[:, ::-1] * 2 + .25; u2.uv.foreach_set('vector', a.ravel().copy())
    P, F = np.array([v.co for v in me.vertices]), np.array([p.center for p in me.polygons]); nz = lambda p, n: np.modf(np.abs(np.sin(np.round(p, 3) @ np.array([12.9898, 78.233, 37.719]))[:, None] * (np.arange(n) + 1) * 437.585))[0].astype(np.float32)  # by position: element order varies between runs
    L = P[[l.vertex_index for l in me.loops]] + F.repeat([p.loop_total for p in me.polygons], 0); c = me.color_attributes.new('Col', 'FLOAT_COLOR', 'CORNER'); c.data.foreach_set('color', nz(L, 4).ravel()); me.color_attributes.active_color = c; me.color_attributes.render_color_index = 0
    p = me.attributes.new('pt', 'FLOAT', 'POINT'); p.data.foreach_set('value', nz(P, 1).ravel()); v = me.attributes.new('fv', 'FLOAT_VECTOR', 'FACE'); v.data.foreach_set('vector', nz(F, 3).ravel())
    ob = bpy.data.objects.new('Thing', me); s.collection.objects.link(ob); ob.matrix_world = Matrix.LocRotScale((.1, .2, -.05), Euler((.1, -.15, .2)), (1, .8, 1.15)); ob.color = (.2, .5, .9, .6); ob.pass_index = 3; ob['prop'] = .37; ob['vprop'] = (.1, .6, .9)
    o2 = bpy.data.objects.new('Twin', me); s.collection.objects.link(o2); o2.location = (0, -60, 0)  # a second user: Cycles bakes the transform into single-user meshes and then interpolates normals in world space
    ob.data.materials.append(None); cam = bpy.data.cameras.new('C'); co = bpy.data.objects.new('C', cam); s.collection.objects.link(co); co.matrix_world = Matrix.LocRotScale((.3, -6, 1.2), Euler((1.38, 0, .05)), (1, 1, 1)); cam.lens = 45; cam.clip_start = .0001; s.camera = co
    e = bpy.data.objects.new('Empty', None); s.collection.objects.link(e); e.matrix_world = Matrix.LocRotScale((.4, -.3, .2), Euler((.4, .3, .9)), (.7, 1.3, 1))
    r = s.render; r.engine = 'CYCLES'; r.resolution_x, r.resolution_y, r.resolution_percentage = W, H, 100; r.film_transparent = True; r.image_settings.file_format = 'OPEN_EXR'; r.image_settings.color_depth = '32'; r.image_settings.color_mode = 'RGBA'; r.filepath = os.path.join(TMP, 'r.exr')
    r.use_persistent_data = True; y = s.cycles; y.device = 'CPU'; y.samples = 1; y.use_adaptive_sampling = False; y.use_denoising = False; y.pixel_filter_type = 'BLACKMAN_HARRIS'; y.filter_width = .01; y.seed = 0
    s.world = bpy.data.worlds.new('W'); s.world.color = (0, 0, 0); bpy.context.view_layer.update(); return s, ob, co

def keep(a, L): a = np.ascontiguousarray(a); L.append(a); return a.ctypes.data

def cycles_random(name):
    """Object Info Random as Cycles computes it: hash_uint2(hash_string(name), 0)."""
    M = 0xffffffff; rot = lambda x, k: (x << k | x >> 32 - k) & M; h = 0
    for ch in name.encode(): h = (h * 37 + ch) & M
    b = c = 0xdeadbeef + 8 + 13 & M; a = b + h & M; c ^= b; c = c - rot(b, 14) & M; a ^= c; a = a - rot(c, 11) & M; b ^= a; b = b - rot(a, 25) & M; c ^= b; c = c - rot(b, 16) & M; a ^= c; a = a - rot(c, 4) & M; b ^= a; b = b - rot(a, 14) & M; c ^= b; return c - rot(b, 24) & M

class Bench:
    """Owns the engine and the exported mesh."""
    def __init__(self, s, ob, cam):
        self.h = C.c_void_p(); cache = os.path.join(ROOT, '.cache', 'pipelines'); os.makedirs(cache, exist_ok=True)
        B.call('tbCreate', C.byref(B.make('tbCreateInfo', validation=1, device=-1, cacheDir=cache.encode())), C.byref(self.h))
        self.k = k = []; dg = bpy.context.evaluated_depsgraph_get(); me = ob.evaluated_get(dg).data; nl, nv = len(me.loops), len(me.vertices); self.ob = ob
        get = lambda c, p, n, t=np.float32: (lambda a: (c.foreach_get(p, a), a)[1])(np.empty(n, t)); assert all(len(p.vertices) == 3 for p in me.polygons)
        pos = get(me.vertices, 'co', nv * 3); idx = get(me.loops, 'vertex_index', nl, np.int32).astype(np.uint32); nrm = get(me.corner_normals, 'vector', nl * 3); at = []
        for u in me.uv_layers:
            at.append((u.name, 1, 2, get(u.uv, 'vector', nl * 2))); me.calc_tangents(uvmap=u.name); t = np.concatenate([get(me.loops, 'tangent', nl * 3).reshape(-1, 3), get(me.loops, 'bitangent_sign', nl)[:, None]], 1); me.free_tangents(); at.append((u.name + '.tangent', 1, 4, t))
        self.active_tangent = next(a for a in at if a[0] == 'UVMap.tangent'); at.append(('.tangent', 1, 4, self.active_tangent[3])); col = get(me.color_attributes['Col'].data, 'color', nl * 4)
        at += [('Col', 1, 4, col), ('.active_color', 1, 4, col), ('pt', 0, 1, get(me.attributes['pt'].data, 'value', nv)), ('fv', 2, 3, get(me.attributes['fv'].data, 'vector', len(me.polygons) * 3)), ('@object:prop', 3, 1, np.array([ob['prop']], np.float32)), ('@instancer:prop', 3, 1, np.array([ob['prop']], np.float32)), ('@object:vprop', 3, 3, np.array(list(ob['vprop']), np.float32))]
        A = (B.structs['tbAttribute'] * len(at))()
        for i, (n, d, c, v) in enumerate(at): A[i].name, A[i].domain, A[i].components, A[i].data = n.encode(), d, c, keep(v.astype(np.float32).reshape(-1), k)
        k.append(A); self.mesh = B.make('tbMeshDesc', vertCount=nv, triCount=nl // 3, attributeCount=len(at), positions=keep(pos, k), indices=keep(idx, k), cornerNormals=keep(nrm, k), attributes=C.addressof(A), activeUV=b'UVMap', texspaceLoc=tuple(me.texspace_location), texspaceSize=tuple(me.texspace_size))
        rnd = cycles_random(ob.name); aff = lambda m: tuple(m[r][c] for r in range(3) for c in range(4))
        self.inst = B.make('tbInstance', matrix=aff(ob.matrix_world), passObject=ob.pass_index, random=rnd / 0xffffffff, color=tuple(ob.color), objLoc=tuple(ob.matrix_world.translation))
        p = cam.calc_matrix_camera(dg, x=W, y=H); self.cam = B.make('tbCameraDesc', matrix=aff(cam.matrix_world), frustum=((p[0][2] - 1) / p[0][0], (p[0][2] + 1) / p[0][0], (p[1][2] - 1) / p[1][1], (p[1][2] + 1) / p[1][1])); self.pipe_ms = {}; self.max_gpu = 0; self.hw = False
    def run(self, prog, entry='surface', kind=None, families=None, registers=32, path=1, depth=0, pass_index=0):
        """-> (H x W x 8), None when the program has no such entry"""
        pc = prog.entries[entry]; L = []; words = prog.code.copy()
        if pc is None: return None
        kind = {'surface': 0, 'alpha': 1, 'volume': 2, 'displacement': 3}[entry] if kind is None else kind; out = np.empty((H, W, 8), np.float32); code = keep(words, L); regs = max(registers, -(-prog.registers // 32) * 32)
        ims = (B.structs['tbImageDesc'] * max(len(prog.images), 1))()
        for i, im in enumerate(prog.images):
            ims[i] = self.image(im, L)
            if words[im[2]] >> 25 & 1 and not self.hw: words[im[2]] ^= 1 << 25 | 1 << 19  # the resolver flag IMG_SRGB: the shader decodes
        d = B.make('tbVmTest', width=W, height=H, kind=kind, pc=pc, codeWords=len(prog.code), registers=regs, families=0xffffffff if families is None else families, pathFlags=path, depth=depth, passIndex=pass_index, imageCount=len(prog.images), code=code, mesh=C.addressof(self.mesh), instance=C.addressof(self.inst), camera=C.addressof(self.cam),
                   images=C.addressof(ims), imageWords=keep(np.array([i[2] for i in prog.images] or [0], np.uint32), L), out=out.ctypes.data)
        B.call('tbTestVm', self.h, C.byref(d))
        if d.pipelineMs: self.pipe_ms[regs, d.families] = round(d.pipelineMs, 1)
        self.max_gpu = max(self.max_gpu, d.gpuMs); self.gpu = d.gpuMs; return out
    def image(self, im, L):
        """Uploads by the rules in docs/VM.md. 8-bit sRGB: undecoded like Cycles, which filters the encoded values; with self.hw the sampler decodes."""
        image = im[0]; tile = im[3] if len(im) > 3 else None
        if tile is not None: image = IMAGES['tile%d' % tile]
        w, h = image.size; px = np.empty(w * h * image.channels, np.float32); image.pixels.foreach_get(px); px = px.reshape(h, w, -1); px = np.concatenate([px, np.ones((h, w, 4 - px.shape[2]), np.float32)], 2) if px.shape[2] < 4 else px
        if image.is_float and image.alpha_mode == 'STRAIGHT': px[..., :3] *= px[..., 3:]  # Cycles multiplies float images as well
        if image.is_float: return B.make('tbImageDesc', width=w, height=h, depth=1, format=2, mips=0, data=keep(px, L))
        return B.make('tbImageDesc', width=w, height=h, depth=1, format=0, srgb=int(self.hw and image.colorspace_settings.name == 'sRGB'), mips=0, data=keep((px * 255 + .5).astype(np.uint8), L))
    def errors(self): i = B.make('tbInfo'); B.call('tbGetInfo', self.h, C.byref(i)); return i.validationErrors
    def close(self): B.lib().tbDestroy(self.h)

def cycles_render():
    bpy.ops.render.render(write_still=True); im = bpy.data.images.load(bpy.context.scene.render.filepath, check_existing=False); a = np.empty(W * H * 4, np.float32); im.pixels.foreach_get(a); bpy.data.images.remove(im); return a.reshape(H, W, 4)

USED = set()  # node types that were compiled and executed
# --- materials --------------------------------------------------------------------------------------------------------
class Mat:
    """A fresh material (or world) with named varying inputs. const: {source: value} replaces the sources by constants (constant folding test)."""
    def __init__(self, const=None, world=False):
        self.id = (bpy.data.worlds if world else bpy.data.materials).new('T'); self.nt = t = self.id.node_tree or (setattr(self.id, 'use_nodes', True), self.id.node_tree)[1]; t.nodes.clear(); self.const, self.src, self.world = const, {}, world
        self.out = t.nodes.new('ShaderNodeOutputWorld' if world else 'ShaderNodeOutputMaterial')
    def new(self, idname, **props):
        USED.add(idname); n = self.nt.nodes.new(idname)
        for k, v in props.items(): setattr(n, k, v)
        return n
    def link(self, a, b): self.nt.links.new(a, b)
    def source(self, name):
        if name in self.src: return self.src[name]
        if self.const is not None:
            v = self.const[name]; n = self.new('ShaderNodeValue' if name[0] == 'f' else 'ShaderNodeRGB' if name[0] == 'c' else 'ShaderNodeCombineXYZ')
            if name[0] == 'f': n.outputs[0].default_value = v[0]
            elif name[0] == 'c': n.outputs[0].default_value = (*v, 1)
            else:
                for i in range(3): n.inputs[i].default_value = v[i]
            self.src[name] = n.outputs[0]; return n.outputs[0]
        tc = self.new('ShaderNodeTexCoord'); sep = self.new('ShaderNodeSeparateXYZ'); self.link(tc.outputs['UV'], sep.inputs[0]); u, v = sep.outputs[0], sep.outputs[1]
        def ma(x, a, b): n = self.new('ShaderNodeMath', operation='MULTIPLY_ADD'); self.link(x, n.inputs[0]); n.inputs[1].default_value = a; n.inputs[2].default_value = b; return n.outputs[0]
        def tilt(x): n = self.new('ShaderNodeVectorMath', operation='MULTIPLY_ADD'); self.link(x, n.inputs[0]); n.inputs[1].default_value = (.9, .8, .7); n.inputs[2].default_value = (.31, .13, -.23); return n.outputs[0]  # no component rests at zero
        def rgb(*c):
            n = self.new('ShaderNodeCombineColor')
            for s, x in zip(n.inputs, c):
                if isinstance(x, float): s.default_value = x
                else: self.link(x, s)
            return n.outputs[0]
        r = {'fa': lambda: ma(u, 4, -2), 'fb': lambda: ma(v, 3, -1), 'fc': lambda: ma(u, .5, .2), 'fu': lambda: u, 'va': lambda: tc.outputs['Object'], 'vb': lambda: tilt(tc.outputs['Normal']), 'vc': lambda: tc.outputs['Generated'], 'ca': lambda: rgb(u, v, .4), 'cb': lambda: rgb(v, .2, u), 'cw': lambda: rgb(ma(u, 2, -.4), ma(v, 3, -.6), .9)}[name]()
        self.src[name] = r; return r
    def wire(self, node, order=None, skip=()):
        """Connects varying sources to every usable input."""
        cnt = dict(f=0, v=0, c=0); names = dict(f=['fa', 'fb', 'fc', 'fu'], v=['va', 'vb', 'vc'], c=['ca', 'cb', 'cw'])
        for s in node.inputs:
            if not s.enabled or s.name in skip or s.identifier in skip: continue
            k = {'VALUE': 'f', 'INT': 'f', 'BOOLEAN': 'f', 'VECTOR': 'v', 'ROTATION': 'v', 'RGBA': 'c'}.get(s.type)
            if k is None: continue
            nm = 'fu' if s.name in ('Fac', 'Factor') and k == 'f' else names[k][min(cnt[k], len(names[k]) - 1)]; cnt[k] += nm != 'fu'; self.link(self.source(nm), s)
    def emit(self, sock):
        
        if sock.type == 'SHADER': self.link(sock, self.out.inputs['Surface']); return self
        e = self.new('ShaderNodeBackground' if self.world else 'ShaderNodeEmission'); e.inputs['Strength'].default_value = 1; self.link(sock, e.inputs['Color']); self.link(e.outputs[0], self.out.inputs['Surface']); return self
    def free(self): (bpy.data.worlds if self.world else bpy.data.materials).remove(self.id)

def enum(node, prop): return [i.identifier for i in node.bl_rna.properties[prop].enum_items]
IMAGES = {}
def make_images():
    y, x = np.mgrid[0:48, 0:64]; chk = ((x // 8 + y // 8) % 2).astype(np.float32); rgb = np.stack([x / 63, y / 47, chk * .7 + .1], -1); a = np.clip(1.2 - np.hypot(x - 32, y - 24) / 26, 0, 1)
    def mk(name, alpha, fl, cs='sRGB'):
        im = bpy.data.images.new(name, 64, 48, alpha=alpha, float_buffer=fl); im.colorspace_settings.name = cs; px = np.ones((48, 64, 4), np.float32); px[..., :3] = rgb * (a[..., None] if fl and alpha else 1) * (1.5 if fl else 1)
        if alpha: px[..., 3] = a
        im.pixels.foreach_set(px.ravel()); im.update(); im.pack(); IMAGES[name] = im
    mk('rgb8', False, False); mk('rgba8', True, False); mk('data8', False, False, 'Non-Color'); mk('flt', False, True, 'Linear Rec.709'); mk('flta', True, True, 'Linear Rec.709')
    b = np.round(rgb * 255) / 255; px = np.ones((48, 64, 4), np.float32); px[..., :3] = np.where(b <= .04045, b / 12.92, ((b + .055) / 1.055) ** 2.4); mk('lin8', False, True, 'Linear Rec.709'); IMAGES['lin8'].pixels.foreach_set(px.ravel()); IMAGES['lin8'].update(); IMAGES['lin8'].pack()
    for t in (1001, 1002, 1011): # tiles 1001 and 1002 exist next to each other, 1011 above
        im = bpy.data.images.new('tile%d' % t, 32, 32); p = np.ones((32, 32, 4), np.float32); p[..., :3] = dict(zip((1001, 1002, 1011), ((.8, .2, .2), (.2, .8, .2), (.2, .2, .8))))[t]; p[::4, :, :3] *= .5; im.pixels.foreach_set(p.ravel()); im.filepath_raw = os.path.join(TMP, f'u.{t}.png'); im.file_format = 'PNG'; im.save(); IMAGES['tile%d' % t] = im
    u = bpy.data.images.load(os.path.join(TMP, 'u.1001.png')); u.source = 'TILED'; u.filepath = os.path.join(TMP, 'u.<UDIM>.png'); have = {t.number for t in u.tiles}; [u.tiles.new(t) for t in (1002, 1011) if t not in have]; IMAGES['udim'] = u

# --- cases ------------------------------------------------------------------------------------------------------------
class Case:
    """build(m) -> output socket. frac: share of hit pixels that may differ by more than tol (cell borders, float hashing at discontinuities)."""
    def __init__(self, name, build, tol=.004, frac=.004, ref='cycles', world=False, fold=False, warn=False, sheet=None, why='', hw=False): self.__dict__.update(locals()); del self.__dict__['self']
CASES = []
def case(*a, **k): CASES.append(Case(*a, **k))

def outputs_of(idname, **props):
    m = Mat(); n = m.new(idname, **props); r = [(o.name, o.identifier) for o in n.outputs if o.enabled and o.type not in ('SHADER', 'CUSTOM')]; m.free(); return r
def generic(idname, props={}, wire=True, skip=(), sets={}, links={}, outs=None, tag='', **kw):
    for oname, oid in outputs_of(idname, **props):
        if outs and oname not in outs: continue
        def build(m, oid=oid):
            n = m.new(idname, **props)
            if wire: m.wire(n, skip=skip)
            for k, v in sets.items():
                if k in n.inputs: n.inputs[k].default_value = v
            for k, v in links.items(): m.link(m.source(v), n.inputs[k])
            return next(o for o in n.outputs if o.identifier == oid)
        case(f"{idname[10:] if idname.startswith('ShaderNode') else idname}{''.join('.' + str(v) for v in props.values())}{tag}:{oname}", build, **kw)

def probe(idname): m = Mat(); n = m.new(idname); r = {p: enum(n, p) for p, d in NODES_JSON.get(idname, {}).get('props', {}).items() if d['type'] == 'ENUM'}; m.free(); return r

def make_cases():
    E = {k: probe(k) for k, v in NODES_JSON.items() if k.startswith('ShaderNode') and 'error' not in v}
    for op in E['ShaderNodeMath']['operation']:
        generic('ShaderNodeMath', dict(operation=op), fold=True, frac=.02 if op in ('SNAP', 'FLOOR', 'CEIL', 'ROUND', 'TRUNC', 'COMPARE', 'TANGENT', 'FRACT', 'MODULO', 'FLOORED_MODULO', 'WRAP') else .004)
    generic('ShaderNodeMath', dict(operation='MULTIPLY', use_clamp=True), fold=True)
    for op in E['ShaderNodeVectorMath']['operation']: generic('ShaderNodeVectorMath', dict(operation=op), fold=True, frac=.02 if op in ('SNAP', 'FLOOR', 'CEIL', 'ROUND', 'FRACTION', 'MODULO', 'WRAP', 'TANGENT', 'DIVIDE', 'SIGN') else .004)
    for op in E['ShaderNodeMix']['blend_type']:
        for c in (False, True): generic('ShaderNodeMix', dict(data_type='RGBA', blend_type=op, clamp_result=c), fold=True)
        generic('ShaderNodeMixRGB', dict(blend_type=op, use_clamp=True), fold=True)
    for p in (dict(data_type='FLOAT'), dict(data_type='FLOAT', clamp_factor=False), dict(data_type='VECTOR'), dict(data_type='VECTOR', factor_mode='NON_UNIFORM'), dict(data_type='VECTOR', factor_mode='NON_UNIFORM', clamp_factor=False)): generic('ShaderNodeMix', p, fold=True)
    for k in E['ShaderNodeMapRange']['interpolation_type']:
        for dt in ('FLOAT', 'FLOAT_VECTOR'):
            for c in (False, True): generic('ShaderNodeMapRange', dict(data_type=dt, interpolation_type=k, clamp=c), fold=True, frac=.03)
    for t in E['ShaderNodeClamp']['clamp_type']: generic('ShaderNodeClamp', dict(clamp_type=t), fold=True)
    for n in ('RGBToBW', 'Gamma', 'BrightContrast', 'Invert', 'HueSaturation', 'CombineXYZ', 'SeparateXYZ'): generic('ShaderNode' + n, fold=True)
    generic('ShaderNodeSqueeze', ref='finite', why='Cycles has no Squeeze node; Squeeze.formula checks the values')
    generic('ShaderNodeHueSaturation', wire=True, skip=('Hue', 'Saturation', 'Value'), sets={'Hue': .7, 'Saturation': 1.4, 'Value': .8}, tag='.const')
    for md in E['ShaderNodeSeparateColor']['mode']: generic('ShaderNodeSeparateColor', dict(mode=md), fold=True, frac=.01); generic('ShaderNodeCombineColor', dict(mode=md), fold=True, frac=.01)
    for t in E['ShaderNodeMapping']['vector_type']: generic('ShaderNodeMapping', dict(vector_type=t), fold=True); generic('ShaderNodeMapping', dict(vector_type=t), skip=('Location', 'Rotation', 'Scale'), sets={'Location': (.3, .1, -.2), 'Rotation': (.4, .5, .6), 'Scale': (2, .7, 1.1)}, tag='.const', fold=True)
    for t in E['ShaderNodeVectorRotate']['rotation_type']:
        for i in (False, True): generic('ShaderNodeVectorRotate', dict(rotation_type=t, invert=i))
    T = E['ShaderNodeVectorTransform']
    for t in T['vector_type']:
        for a in ('WORLD', 'OBJECT', 'CAMERA'):
            for b in ('WORLD', 'OBJECT', 'CAMERA'):
                if a != b: generic('ShaderNodeVectorTransform', dict(vector_type=t, convert_from=a, convert_to=b))
    def ramp(interp, cm='RGB', hue='NEAR'):
        def b(m):
            n = m.new('ShaderNodeValToRGB'); r = n.color_ramp; r.color_mode = cm; r.interpolation = interp if cm == 'RGB' else 'EASE'
            if cm != 'RGB': r.hue_interpolation = hue
            r.elements[0].color = (.1, .2, .9, 1); r.elements[1].color = (.9, .6, .1, .5); e = r.elements.new(.4); e.color = (.2, .9, .3, .2); m.link(m.source('fu'), n.inputs[0]); return n.outputs[0]
        return b
    for i in ('LINEAR', 'EASE', 'B_SPLINE', 'CARDINAL', 'CONSTANT'): case(f'ValToRGB.{i}:Color', ramp(i), frac=.02, sheet='color')
    for c in ('HSV', 'HSL'): case(f'ValToRGB.{c}:Color', ramp('', c, 'FAR'), frac=.02, sheet='color')
    def ramp_a(m): return ramp('LINEAR')(m).node.outputs['Alpha']
    case('ValToRGB.LINEAR:Alpha', ramp_a)
    def curve(idn, extend='EXTRAPOLATED', f=1.0, levels=False):
        def b(m):
            n = m.new(idn); mp = n.mapping; mp.extend = extend
            for k, c in enumerate(mp.curves): c.points.new(.3 + .1 * k, .7 - .05 * k)
            if levels: mp.black_level = (.1, .05, 0); mp.white_level = (.8, .9, 1)
            mp.update(); m.wire(n, skip=('Fac', 'Factor')); n.inputs[0].default_value = f; return n.outputs[0]
        return b
    for idn in ('ShaderNodeRGBCurve', 'ShaderNodeVectorCurve', 'ShaderNodeFloatCurve'):
        for ex in ('EXTRAPOLATED', 'HORIZONTAL'): case(f'{idn[10:]}.{ex}:0', curve(idn, ex), tol=.01, frac=.01)
        case(f'{idn[10:]}.half:0', curve(idn, f=.5), tol=.01, frac=.01)
    case('RGBCurve.levels:0', curve('ShaderNodeRGBCurve', 'HORIZONTAL', .7, True), tol=.01, frac=.01)
    def temp(m): n = m.new('ShaderNodeBlackbody'); s = m.new('ShaderNodeMath', operation='MULTIPLY_ADD'); m.link(m.source('fu'), s.inputs[0]); s.inputs[1].default_value = 13000; s.inputs[2].default_value = 500; m.link(s.outputs[0], n.inputs[0]); return n.outputs[0]
    case('Blackbody:Color', temp, sheet='color')
    for t in (600, 900, 1100, 1300, 1700, 2500, 5000, 9000, 15000): generic('ShaderNodeBlackbody', wire=False, sets={'Temperature': t}, tag=f'.{t}')
    def wave(m): n = m.new('ShaderNodeWavelength'); s = m.new('ShaderNodeMath', operation='MULTIPLY_ADD'); m.link(m.source('fu'), s.inputs[0]); s.inputs[1].default_value = 420; s.inputs[2].default_value = 370; m.link(s.outputs[0], n.inputs[0]); return n.outputs[0]
    case('Wavelength:Color', wave, sheet='color')
    def normal_node(o):
        def b(m): n = m.new('ShaderNodeNormal'); n.outputs[0].default_value = (.3, .5, .8); m.link(m.source('vb'), n.inputs[0]); return n.outputs[o]
        return b
    case('Normal:Normal', normal_node(0)); case('Normal:Dot', normal_node(1)); generic('ShaderNodeValue', wire=False); generic('ShaderNodeRGB', wire=False)
    # scene inputs
    generic('ShaderNodeTexCoord', wire=False, sheet='coord', outs=('Generated', 'Normal', 'UV', 'Object', 'Camera', 'Window', 'Reflection'))
    case('TexCoord.empty:Object', lambda m: m.new('ShaderNodeTexCoord', object=bpy.data.objects['Empty']).outputs['Object']); generic('ShaderNodeTexCoord', dict(from_instancer=True), wire=False, outs=('Generated', 'UV'))
    generic('ShaderNodeNewGeometry', wire=False, outs=('Position', 'Normal', 'Tangent', 'True Normal', 'Incoming', 'Parametric', 'Backfacing')); generic('ShaderNodeNewGeometry', wire=False, outs=('Pointiness', 'Random Per Island'), ref='finite', warn=False, why='needs exporter attributes')
    generic('ShaderNodeUVMap', wire=False); generic('ShaderNodeUVMap', dict(uv_map='Second'), wire=False); generic('ShaderNodeUVMap', dict(uv_map='missing'), wire=False); generic('ShaderNodeUVMap', dict(from_instancer=True), wire=False)
    for l in ('', 'Col', 'missing'): generic('ShaderNodeVertexColor', dict(layer_name=l), wire=False)
    for t, names in (('GEOMETRY', ('Col', 'pt', 'fv', 'UVMap', 'missing')), ('OBJECT', ('prop', 'vprop', '["prop"]', 'color', 'location', 'pass_index', 'missing')), ('INSTANCER', ('prop',)), ('VIEW_LAYER', ('vl', 'missing'))):
        for nm in names: generic('ShaderNodeAttribute', dict(attribute_type=t, attribute_name=nm), wire=False, warn=t == 'VIEW_LAYER' and nm == 'missing')
    for n in ('CameraData', 'LightPath', 'ParticleInfo', 'HairInfo', 'PointInfo', 'VolumeInfo', 'LightFalloff'): generic('ShaderNode' + n, wire=n == 'LightFalloff')
    generic('ShaderNodeObjectInfo', wire=False); generic('ShaderNodeFresnel', wire=False); generic('ShaderNodeFresnel', tag='.linked', skip=('Normal',)); generic('ShaderNodeLayerWeight', wire=False); generic('ShaderNodeLayerWeight', skip=('Blend',), sets={'Blend': .2}, tag='.linked')
    generic('ShaderNodeWireframe', wire=False, sets={'Size': .05}, frac=.02); generic('ShaderNodeWireframe', dict(use_pixel_size=True), wire=False, sets={'Size': 2}, frac=.03)
    for p in [dict(direction_type='RADIAL', axis=a) for a in 'XYZ'] + [dict(direction_type='UV_MAP'), dict(direction_type='UV_MAP', uv_map='Second')]: generic('ShaderNodeTangent', p, wire=False, tol=.02, frac=.02)
    for sp in E['ShaderNodeNormalMap']['space']:
        for cv in E['ShaderNodeNormalMap'].get('convention', [None]):
            for st in (1.0, .4): generic('ShaderNodeNormalMap', dict(space=sp, **({'convention': cv} if cv else {})), skip=('Strength',), sets={'Strength': st}, tag=f'.{st}', tol=.02, frac=.02, sheet='bump')
    generic('ShaderNodeNormalMap', dict(uv_map='Second'), skip=('Strength',), tol=.02, frac=.02, tag='.uv2')
    def bump(tex, inv=False, **v):
        def b(m):
            n = m.new('ShaderNodeBump', invert=inv); h = m.new(tex)
            if 'Scale' in h.inputs: h.inputs['Scale'].default_value = 3
            m.link(h.outputs[-1 if tex == 'ShaderNodeTexGradient' else 0], n.inputs['Height'])
            for k, x in v.items(): n.inputs[k].default_value = x
            return n.outputs[0]
        return b
    for inv in (False, True): case(f'Bump.invert={inv}:Normal', bump('ShaderNodeTexNoise', inv, Distance=.3), tol=.03, frac=.02, sheet='bump')
    case('Bump.default:Normal', bump('ShaderNodeTexNoise'), tol=.03, frac=.02, sheet='bump'); case('Bump.strength:Normal', bump('ShaderNodeTexNoise', Distance=1, Strength=.3), tol=.03, frac=.02, sheet='bump'); case('Bump.voronoi:Normal', bump('ShaderNodeTexVoronoi', Distance=.2), tol=.05, frac=.04, sheet='bump')
    case('Bump.unlinked:Normal', lambda m: m.new('ShaderNodeBump').outputs[0])
    def disp_bump(m, sp='OBJECT', vec=False):  # the Displacement output rendered as bump changes the shading normal
        n = m.new('ShaderNodeTexNoise'); n.inputs['Scale'].default_value = 3; d = m.new('ShaderNodeVectorDisplacement' if vec else 'ShaderNodeDisplacement', space=sp); m.link(n.outputs['Color' if vec else 0], d.inputs[0]); d.inputs['Scale'].default_value = .4; m.link(d.outputs[0], m.out.inputs['Displacement']); m.id.displacement_method = 'BUMP'; return m.new('ShaderNodeNewGeometry').outputs['Normal']
    for sp in ('OBJECT', 'WORLD'): case(f'DisplacementBump.{sp}', lambda m, sp=sp: disp_bump(m, sp), tol=.02, frac=.02, sheet='bump')
    case('DisplacementBump.vector', lambda m: disp_bump(m, 'OBJECT', True), tol=.02, frac=.02, sheet='bump')
    def mixed(m, f=None, nested=False):  # both branches evaluate their own texture plus a shared one; skipped where the factor is 0 or 1
        def em(s): e = m.new('ShaderNodeEmission'); m.link(s, e.inputs[0]); return e.outputs[0]
        def mix(f, a, b): x = m.new('ShaderNodeMixShader'); m.link(f, x.inputs[0]) if not isinstance(f, float) else setattr(x.inputs[0], 'default_value', f); m.link(a, x.inputs[1]); m.link(b, x.inputs[2]); return x.outputs[0]
        def mul(a, b): x = m.new('ShaderNodeVectorMath', operation='MULTIPLY'); m.link(a, x.inputs[0]); m.link(b, x.inputs[1]); return x.outputs[0]
        n, v, w, sh = m.new('ShaderNodeTexNoise'), m.new('ShaderNodeTexVoronoi'), m.new('ShaderNodeTexWave'), m.new('ShaderNodeTexMagic'); r = mix(m.source('fa') if f is None else f, em(mul(n.outputs['Color'], sh.outputs[0])), em(mul(v.outputs['Color'], sh.outputs[0])))
        if nested: ad = m.new('ShaderNodeAddShader'); m.link(mix(m.source('fb'), r, em(w.outputs[0])), ad.inputs[0]); m.link(em(v.outputs['Position']), ad.inputs[1]); r = ad.outputs[0]
        return r
    case('MixShader.branches', mixed, frac=.01, sheet='color'); case('MixShader.nested', lambda m: mixed(m, nested=True), frac=.01, sheet='color')
    for f in (0.0, .3, 1.0): case(f'MixShader.const{f}', lambda m, f=f: mixed(m, f), frac=.01)
    for sp in E['ShaderNodeDisplacement']['space']: generic('ShaderNodeDisplacement', dict(space=sp), tol=.01, frac=.01)
    for sp in E['ShaderNodeVectorDisplacement']['space']: generic('ShaderNodeVectorDisplacement', dict(space=sp), tol=.02, frac=.02)
    for n in ('AmbientOcclusion', 'Bevel'): generic('ShaderNode' + n, wire=False, ref='finite', why='stochastic rays, hook returns its default in the test shader')
    for i, l in itertools.product((False, True), repeat=2): generic('ShaderNodeAmbientOcclusion', dict(inside=i, only_local=l), wire=False, ref='finite')
    for l in (False, True): generic('ShaderNodeRaycast', dict(only_local=l), wire=False, frac=.02, sets={'Length': 10.0})
    # textures
    tx = dict(wire=False, sheet='tex'); no = E['ShaderNodeTexNoise']
    for d in no['noise_dimensions']:
        for t in no['noise_type']:
            wv = dict(links={} if d in ('2D', '3D') else {'W': 'fa'}); generic('ShaderNodeTexNoise', dict(noise_dimensions=d, noise_type=t), sets={'Scale': 4}, **wv, **{**tx, 'sheet': 'noise'}, skip=()); generic('ShaderNodeTexNoise', dict(noise_dimensions=d, noise_type=t), outs=('Color',), tag='.distorted', sets={'Scale': 2.5, 'Distortion': 1.2, 'Detail': 3.5, 'Roughness': .7, 'Lacunarity': 2.3}, **wv, **{**tx, 'sheet': 'noise'})
    generic('ShaderNodeTexNoise', dict(normalize=False), sets={'Scale': 4}, **{**tx, 'sheet': 'noise'}); generic('ShaderNodeTexNoise', sets={'Scale': 4, 'Detail': 0}, tag='.detail0', **{**tx, 'sheet': 'noise'}); generic('ShaderNodeTexNoise', sets={'Scale': 60, 'Detail': 15}, tag='.detail15', tol=.02, frac=.01, **{**tx, 'sheet': 'noise'})
    for t in ('HYBRID_MULTIFRACTAL', 'RIDGED_MULTIFRACTAL', 'HETERO_TERRAIN'): generic('ShaderNodeTexNoise', dict(noise_type=t), sets={'Scale': 3, 'Offset': .7, **({'Gain': 2} if t != 'HETERO_TERRAIN' else {})}, tag='.offset', outs=('Fac', 'Factor'), **{**tx, 'sheet': 'noise'})
    vo = E['ShaderNodeTexVoronoi']; vt = {**tx, 'sheet': 'voronoi', 'frac': .015}
    for d in vo['voronoi_dimensions']:
        for f in vo['feature']:
            for mt in vo['distance'] if f in ('F1', 'F2', 'SMOOTH_F1') and d != '1D' else ['EUCLIDEAN']:
                generic('ShaderNodeTexVoronoi', dict(voronoi_dimensions=d, feature=f, distance=mt), sets={'Scale': 3, **({'Exponent': 1.5} if mt == 'MINKOWSKI' else {})}, links={'W': 'fa'} if d in ('1D', '4D') else {}, **vt)
    for f in ('F1', 'F2', 'SMOOTH_F1', 'DISTANCE_TO_EDGE'): generic('ShaderNodeTexVoronoi', dict(feature=f, normalize=True), sets={'Scale': 3, 'Detail': 2.5, 'Roughness': .6, 'Lacunarity': 2.2, 'Randomness': .6}, tag='.fractal', **vt)
    generic('ShaderNodeTexVoronoi', dict(feature='SMOOTH_F1'), sets={'Scale': 3, 'Smoothness': .25}, tag='.s25', **vt); wa = E['ShaderNodeTexWave']
    for t in wa['wave_type']:
        for d in wa['bands_direction' if t == 'BANDS' else 'rings_direction']:
            for p in wa['wave_profile']: generic('ShaderNodeTexWave', {'wave_type': t, ('bands_direction' if t == 'BANDS' else 'rings_direction'): d, 'wave_profile': p}, outs=('Color',), sets={'Scale': 1.5}, frac=.01, **{**tx, 'sheet': 'wave'})
    generic('ShaderNodeTexWave', sets={'Scale': 1.5, 'Distortion': 4, 'Detail': 3, 'Phase Offset': 1}, tag='.distorted', **{**tx, 'sheet': 'wave'})
    for dp in (0, 1, 2, 3, 5, 10): generic('ShaderNodeTexMagic', dict(turbulence_depth=dp), sets={'Distortion': 1.5}, **{**tx, 'sheet': 'pattern'}, frac=.01)
    generic('ShaderNodeTexChecker', **{**tx, 'sheet': 'pattern'}, frac=.02); generic('ShaderNodeTexBrick', **{**tx, 'sheet': 'pattern'}, frac=.02); generic('ShaderNodeTexBrick', dict(offset=.3, offset_frequency=3, squash=.6, squash_frequency=2), sets={'Mortar Smooth': .5, 'Bias': -.3, 'Scale': 4, 'Mortar Size': .03}, tag='.v2', **{**tx, 'sheet': 'pattern'}, frac=.02)
    for g in E['ShaderNodeTexGradient']['gradient_type']: generic('ShaderNodeTexGradient', dict(gradient_type=g), **{**tx, 'sheet': 'pattern'})
    for d in E['ShaderNodeTexWhiteNoise']['noise_dimensions']:
        def wn(m, d=d, o=0):
            n = m.new('ShaderNodeTexWhiteNoise', noise_dimensions=d); s = m.new('ShaderNodeVectorMath', operation='SNAP'); m.link(m.source('vc'), s.inputs[0]); s.inputs[1].default_value = (.125,) * 3
            if d != '1D': m.link(s.outputs[0], n.inputs['Vector'])
            if d in ('1D', '4D'): x = m.new('ShaderNodeSeparateXYZ'); m.link(s.outputs[0], x.inputs[0]); m.link(x.outputs[0], n.inputs['W'])
            return n.outputs[o]
        case(f'TexWhiteNoise.{d}:Value', wn, frac=.03, sheet='pattern'); case(f'TexWhiteNoise.{d}:Color', lambda m, f=wn: f(m, o=1), frac=.03, sheet='pattern')
    for g in E['ShaderNodeTexGabor']['gabor_type']: generic('ShaderNodeTexGabor', dict(gabor_type=g), **{**tx, 'sheet': 'pattern'}, tol=.01, frac=.02); generic('ShaderNodeTexGabor', dict(gabor_type=g), sets={'Scale': 3, 'Frequency': 1.3, 'Anisotropy': .4}, tag='.v2', **{**tx, 'sheet': 'pattern'}, tol=.01, frac=.02)
    for s in (1, 3, 5.4):
        for r in (0, .4, 1):
            for nz in (False, True):
                inf = (s, r) == (1, .4); k = dict(wire=False, sets={'Sides': s, 'Roundness': r}, links={'Vector': 'va'}, tag=f'.{s}.{r}', frac=.03, sheet='pattern'); generic('ShaderNodeRadialTiling', dict(normalize=nz), outs=('Segment Coordinates', 'Segment ID', 'Segment Rotation') + (() if inf else ('Segment Width',)), **k)
                if inf: generic('ShaderNodeRadialTiling', dict(normalize=nz), outs=('Segment Width',), **k, ref='finite', why='a rounded 2-gon is infinitely wide: Cycles returns the rounding error of tan(pi / 2)')
    def mapped(m):  # legacy texture mapping stored on the node
        n = m.new('ShaderNodeTexNoise'); t = n.texture_mapping; t.translation = (.3, .2, .1); t.rotation = (.2, .1, .5); t.scale = (2, 1, .5); t.mapping_x = 'Y'; t.mapping_y = 'X'; return n.outputs['Color']
    case('TexNoise.texture_mapping:Color', mapped, sheet='noise')
    # images
    I = E['ShaderNodeTexImage']
    def image(name, coord='UV', out='Color', scale=1.0, both=False, **p):
        def b(m):
            n = m.new('ShaderNodeTexImage', image=IMAGES[name], **p); c = m.new('ShaderNodeTexCoord'); v = m.new('ShaderNodeMapping'); v.inputs['Scale'].default_value = (scale,) * 3; v.inputs['Location'].default_value = (.5 - scale / 2,) * 3 if scale != 1 else (0, 0, 0); m.link(c.outputs[coord], v.inputs[0]); m.link(v.outputs[0], n.inputs[0])
            if both: x = m.new('ShaderNodeMixRGB'); m.link(n.outputs['Alpha'], x.inputs[0]); x.inputs[1].default_value = (0, 0, 1, 1); m.link(n.outputs['Color'], x.inputs[2]); return x.outputs[0]
            return n.outputs[out]
        return b
    im = dict(sheet='image', tol=.012, frac=.03)
    for pr in I['projection']: case(f'TexImage.{pr}:Color', image('rgb8', 'UV' if pr == 'FLAT' else 'Generated', projection=pr, projection_blend=.3), **im)
    case('TexImage.BOX.sharp:Color', image('rgb8', 'Object', projection='BOX'), **im)
    for it in I['interpolation']: case(f'TexImage.{it}:Color', image('rgb8', interpolation=it), **im)
    for ex in I['extension']:
        for it in ('Linear', 'Closest', 'Cubic'): case(f'TexImage.{ex}.{it}:Color', image('rgb8', scale=2.6, extension=ex, interpolation=it), **im)
    for nm in ('rgba8', 'flt', 'flta', 'data8'): case(f'TexImage.{nm}:Color', image(nm), **im); case(f'TexImage.{nm}:Alpha', image(nm, out='Alpha'), **im); case(f'TexImage.{nm}:both', image(nm, both=True), **im)
    case('TexImage.udim:Color', image('udim', scale=1.8), **im); case('TexImage.none:Color', lambda m: m.new('ShaderNodeTexImage').outputs[0]); case('TexEnvironment.none:Color', lambda m: m.new('ShaderNodeTexEnvironment').outputs[0])
    for it in I['interpolation']: case(f'TexImage.hw.{it}:Color', image('rgb8', interpolation=it, projection='BOX'), hw=True, **im)
    for o in ('Color', 'both'): case(f'TexImage.hw.rgba8.{o}', image('rgba8', both=o == 'both', interpolation='Closest'), hw=True, **im)
    for ex in I['extension']: case(f'TexImage.udim.{ex}:Color', image('udim', scale=1.8, extension=ex), **im)
    for am in ('STRAIGHT', 'PREMUL', 'CHANNEL_PACKED', 'NONE'):
        def alpha(m, am=am): IMAGES['rgba8'].alpha_mode = am; return image('rgba8')(m)
        case(f'TexImage.alpha_{am}:Color', alpha, **im)
    for pr in E['ShaderNodeTexEnvironment']['projection']:
        for it in E['ShaderNodeTexEnvironment']['interpolation']:
            def env(m, pr=pr, it=it): IMAGES['rgba8'].alpha_mode = 'STRAIGHT'; return m.new('ShaderNodeTexEnvironment', image=IMAGES['rgb8'], projection=pr, interpolation=it).outputs[0]
            case(f'TexEnvironment.{pr}.{it}:Color', env, **im); case(f'World.TexEnvironment.{pr}.{it}:Color', env, world=True, **im)
    # world
    for k in E['ShaderNodeTexSky']['sky_type']: generic('ShaderNodeTexSky', dict(sky_type=k), wire=False, world=True, tag='.world', sheet='sky', tol=.03, frac=.03)
    for k in ('SINGLE_SCATTERING', 'MULTIPLE_SCATTERING'): generic('ShaderNodeTexSky', dict(sky_type=k, sun_elevation=.02, sun_rotation=.6, air_density=2, aerosol_density=3, altitude=2000), wire=False, world=True, tag='.low', sheet='sky', tol=.03, frac=.03)
    generic('ShaderNodeTexCoord', wire=False, outs=('Generated', 'Object', 'Camera', 'Window', 'Reflection', 'Normal'), world=True, tag='.world'); generic('ShaderNodeNewGeometry', wire=False, outs=('Position', 'Normal', 'Incoming', 'True Normal'), world=True, tag='.world'); generic('ShaderNodeTexNoise', world=True, tag='.world', wire=False); generic('ShaderNodeTexGradient', world=True, tag='.world', wire=False); generic('ShaderNodeLightPath', world=True, tag='.world', wire=False)
    def ies(m): n = m.new('ShaderNodeTexIES', mode='INTERNAL', ies=ies_text()); m.link(m.source('va'), n.inputs['Vector']); return n.outputs[0]
    case('TexIES:Fac', ies, tol=.01, frac=.01, sheet='pattern'); case('TexIES.missing:Fac', lambda m: m.new('ShaderNodeTexIES').outputs[0], ref='finite', warn=True)
    # unsupported in Cycles or here: must compile to something finite and warn
    for n in ('Script', 'ShaderToRGB', 'LightEvaluation', 'LightInfo', 'ShadowRaycast', 'UVAlongStroke'): generic('ShaderNode' + n, wire=False, ref='finite', warn=None if n.startswith(('Light', 'Shadow')) else True, why='not a Cycles node or OSL; links of the light nodes are invalid outside of their zone')
    # conversions, groups, mutes
    def group(m):
        g = bpy.data.node_groups.new('G', 'ShaderNodeTree'); i = g.interface; a = i.new_socket('A', in_out='INPUT', socket_type='NodeSocketFloat'); i.new_socket('C', in_out='INPUT', socket_type='NodeSocketColor'); i.new_socket('O', in_out='OUTPUT', socket_type='NodeSocketColor'); a.default_value = .4
        USED.update(('NodeGroup', 'NodeGroupInput', 'NodeGroupOutput', 'NodeReroute')); gi, go, mx, rr = g.nodes.new('NodeGroupInput'), g.nodes.new('NodeGroupOutput'), g.nodes.new('ShaderNodeMixRGB'), g.nodes.new('NodeReroute'); g.links.new(gi.outputs[0], rr.inputs[0]); g.links.new(rr.outputs[0], mx.inputs[0]); g.links.new(gi.outputs[1], mx.inputs[1]); mx.inputs[2].default_value = (.9, .1, .2, 1); g.links.new(mx.outputs[0], go.inputs[0])
        o = bpy.data.node_groups.new('G2', 'ShaderNodeTree'); o.interface.new_socket('C', in_out='INPUT', socket_type='NodeSocketColor'); o.interface.new_socket('O', in_out='OUTPUT', socket_type='NodeSocketColor'); oi, oo, n1, n2 = o.nodes.new('NodeGroupInput'), o.nodes.new('NodeGroupOutput'), o.nodes.new('ShaderNodeGroup'), o.nodes.new('ShaderNodeGroup'); n1.node_tree = n2.node_tree = g
        o.links.new(oi.outputs[0], n1.inputs[1]); o.links.new(n1.outputs[0], n2.inputs[1]); o.links.new(oi.outputs[0], n2.inputs[0]); o.links.new(n2.outputs[0], oo.inputs[0]); n = m.new('ShaderNodeGroup'); n.node_tree = o; m.link(m.source('ca'), n.inputs[0]); return n.outputs[0]
    case('Group.nested:O', group)
    def muted(m): n = m.new('ShaderNodeMixRGB', mute=True); m.wire(n); g = m.new('ShaderNodeGamma', mute=True); m.link(n.outputs[0], g.inputs[0]); return g.outputs[0]
    case('Mute:Color', muted)
    for s in ('f', 'v', 'c'):
        for d in ('f', 'v', 'c'):
            def conv(m, s=s, d=d): r = m.new('NodeReroute'); r.socket_idname = dict(f='NodeSocketFloat', v='NodeSocketVector', c='NodeSocketColor')[d]; m.link(m.source(s + 'a'), r.inputs[0]); x = m.new('ShaderNodeGroup'); g = bpy.data.node_groups.new('cv', 'ShaderNodeTree'); t = r.socket_idname; g.interface.new_socket('I', in_out='INPUT', socket_type=t); g.interface.new_socket('O', in_out='OUTPUT', socket_type=t); gi, go = g.nodes.new('NodeGroupInput'), g.nodes.new('NodeGroupOutput'); g.links.new(gi.outputs[0], go.inputs[0]); x.node_tree = g; m.link(m.source(s + 'a'), x.inputs[0]); return x.outputs[0]
            case(f'Convert.{s}-{d}', conv)

IES = """IESNA:LM-63-1995
TILT=NONE
1 1000 1 7 5 1 2 0 0 0
1 1 100
0 30 60 90 120 150 180
0 22.5 45 67.5 90
1000 900 600 300 100 20 0
900 1000 500 250 80 20 0
800 700 900 200 60 20 0
700 600 300 150 400 20 0
500 400 200 100 30 20 0
"""
def ies_text():
    t = bpy.data.texts.get('ies') or bpy.data.texts.new('ies')
    if not t.as_string(): t.write(IES)
    return t

# --- checks -----------------------------------------------------------------------------------------------------------
RES = []
def record(name, ok, detail='', **k): RES.append(dict(name=name, ok=bool(ok), detail=detail, **k)); ok or print('FAIL', name, detail, flush=True)

SRC_VALUES = {}
def check_fold(bench, c, mine):
    """Replaces the varying inputs by their values at some pixels; the program must fold to the colour the GPU computed there."""
    pts = [(y, x) for y in range(9, H, 23) for x in range(11, W, 31) if mine[y, x, 3] == 0]; worst = 0; n = 0
    for y, x in pts:
        m = Mat({k: tuple(float(q) for q in v[y, x, :3]) for k, v in SRC_VALUES.items()}); m.emit(c.build(m)); p = vm.compile_material(m.id); m.free()
        if p.emission is None: return record(c.name + ' fold', False, 'constant inputs did not fold')
        e = np.abs(np.array(p.emission) - mine[y, x, :3]); e = float((e / np.maximum(1, np.abs(mine[y, x, :3]))).max()); worst = max(worst, e); n += e > 2e-3
    record(c.name + ' fold', n <= len(pts) * .1, f'{n}/{len(pts)} off, worst {worst:.2g}')

def run_gpu(bench, c):
    """Compiles and executes one case. Stores the result in c.mine, or records the failure and leaves None."""
    m = Mat(world=c.world); c.mine = None
    try:
        m.emit(c.build(m)); p = vm.compile_world(m.id) if c.world else vm.compile_material(m.id); c.regs = p.registers; k = 4 if c.world else 0
        bench.hw = c.hw
        if c.warn is not None and c.warn != bool(p.warnings): return record(c.name, False, f'warnings {p.warnings}')
        mine = bench.run(p, kind=k)
        if mine is None: mine = np.zeros((H, W, 8), np.float32)  # nothing is emitted
        bad = mine[..., 3].max()
        if bad > 0: return record(c.name, False, f'unknown opcode {int(bad) - 1}')
        if not np.isfinite(mine).all(): return record(c.name, False, f'{int((~np.isfinite(mine[..., :3])).any(-1).sum())} pixels are not finite')
        # another specialization rounds differently in the last bit; a missing family would read stale registers
        if c.name in STRIP and p.entries['surface'] is not None: st = bench.run(p, kind=k, families=p.families); ne = (np.abs(st - mine) > 1e-5 * np.maximum(1, np.abs(mine))).any(-1); record(c.name + ' families', not ne.any(), f'unused families stripped ({p.families:#x}): {int(ne.sum())} pixels differ, by at most {np.abs(st - mine).max():.3g}')
        c.mine = mine
    except Exception as e: traceback.print_exc(); record(c.name, False, f'{type(e).__name__}: {e}')
    finally: m.free()

REFS = os.environ.get('TB_VM_REFS')  # optional directory that keeps the Cycles images between runs
def reference(ob, c):
    f = REFS and os.path.join(REFS, re.sub(r'[^\w.+-]', '_', c.name) + '.npy')
    if f and os.path.isfile(f): return np.load(f)
    m = Mat(world=c.world); s = bpy.context.scene
    sw = IMAGES['rgb8']
    try:
        if c.hw: IMAGES['rgb8'] = IMAGES['lin8']  # hardware decoding filters linear values: Cycles gets the decoded image
        m.emit(c.build(m)); old = s.world
        if c.world: s.world = m.id; ob.hide_render = True; s.render.film_transparent = False
        else: ob.material_slots[0].material = m.id
        r = cycles_render()
    finally: IMAGES['rgb8'] = sw; s.world = old; ob.hide_render = False; s.render.film_transparent = True; ob.material_slots[0].material = None; m.free()
    if f: np.save(f, r)
    return r

def check_case(bench, ob, c, images):
    if c.mine is None: return
    mine = c.mine; hit = mine[..., 3] >= 0; ref = None
    if c.fold: check_fold(bench, c, mine)
    if c.ref == 'cycles' and CYCLES:
        ref = reference(ob, c); both = hit if c.world else hit & (ref[..., 3] > .5); e = np.abs(ref[..., :3] - mine[..., :3]).max(-1) / np.maximum(1, np.abs(ref[..., :3]).max(-1)); off = both & ~(e <= c.tol); f = off.sum() / max(both.sum(), 1)
        record(c.name, f <= c.frac and both.sum() > 1000, f'{100 * f:.2f}% of pixels off by more than {c.tol}, median {np.median(e[both]):.2g}, max {e[both].max():.2g}', frac=float(f), limit=c.frac, regs=c.regs)
    else: record(c.name, True, 'finite, no unknown opcode only: ' + (c.why or 'Cycles comparison switched off'), regs=c.regs)
    if c.sheet: images[c.name] = (c.sheet, mine[::-1, :, :3].copy(), None if ref is None else ref[::-1, :, :3].copy(), hit[::-1].copy())
# --- closures, entry points and compiler decisions ------------------------------------------------------------------------
# Every socket gets its own value (linked: varying over the image, const: a constant), so that a swapped operand cannot go unnoticed. The expected values are computed here from the socket values.
REC, _at = {}, 0  # recorded quantity -> (offset, components), the order of kind 6 in vm_test.comp
for _n in ('count type weight:3 x:4 mode baseColor:3 metallic roughness ior alpha diffuseRoughness sssWeight sssRadius:3 sssScale sssIor sssAniso specLevel specTint:3 anisotropic anisoRotation transmission dispScale dispAbbe coatWeight coatRoughness coatIor coatTint:3 '
           'sheenWeight sheenRoughness sheenTint:3 emissionColor:3 emissionStrength filmNm filmIor N:3 coatN:3 T:3 emission:3 transparent:3 holdout sssW:3 sssR:3 sssI sssA sssMethod sssN:3 sigmaA:3 sigmaS:3 phase p0 p1 aov:3 aovValue sdN:3').split(): _k, _, _c = _n.partition(':'); REC[_k] = (_at, int(_c or 1)); _at += REC[_k][1]
UVS = {}
def uniq(k, n): u, v = UVS['u'], UVS['v']; a = [.02 + .03 * k + .04 * u, .9 - .02 * k - .05 * v, .3 + .01 * k + .03 * u]; return np.stack(a[:n], -1)
def uniq_socket(m, k, n):
    if 'uv' not in m.src: t = m.new('ShaderNodeTexCoord'); x = m.new('ShaderNodeSeparateXYZ'); m.link(t.outputs['UV'], x.inputs[0]); m.src['uv'] = x.outputs
    c = m.new('ShaderNodeCombineXYZ') if n == 3 else None
    for i, (src, a, b) in enumerate(((0, .04, .02 + .03 * k), (1, -.05, .9 - .02 * k), (0, .03, .3 + .01 * k))[:n]):
        x = m.new('ShaderNodeMath', operation='MULTIPLY_ADD'); m.link(m.src['uv'][src], x.inputs[0]); x.inputs[1].default_value = a; x.inputs[2].default_value = b
        if n == 1: return x.outputs[0]
        m.link(x.outputs[0], c.inputs[i])
    return c.outputs[0]
class In:
    """Socket values of a node under test: feeds them (linked or constant) and returns what they are."""
    def __init__(self, m, node, linked):
        self.v = {}
        for k, s in enumerate(x for x in node.inputs if x.enabled and x.name != 'Weight' and x.type in ('VALUE', 'RGBA', 'VECTOR', 'INT')):
            n = 1 if s.type in ('VALUE', 'INT') else 3; full = uniq(k, n)
            if linked: m.link(uniq_socket(m, k, n), s); self.v[s.name] = full
            elif s.hide_value: self.v[s.name] = full * np.nan  # cannot hold a constant: Cycles uses the geometry's own value (compare skips NaN)
            else: c = full[H // 2, W // 2]; s.default_value = float(c[0]) if n == 1 else tuple(map(float, c)) + ((1.0,) if s.type == 'RGBA' else ()); self.v[s.name] = np.broadcast_to(np.array(s.default_value[:3] if n == 3 else [s.default_value], np.float32), full.shape)
    def __getitem__(self, k): return self.v[k]
def record_all(bench, p, entry='surface'): return np.concatenate([bench.run(p, entry, kind=6, depth=g, registers=32)[..., [0, 1, 2, 4, 5, 6, 7]] for g in range(14)], -1)
def unit(v): return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-20)
def compare(name, rec, hit, want, tol=2e-3):
    bad = []
    for k, v in want.items():
        if np.isnan(v).all(): continue
        key, norm = (k[:-1], True) if k.endswith('~') else (k, False); a, n = REC[key]; got = rec[..., a:a + n]; v = np.broadcast_to(np.asarray(v, np.float64), got.shape); got, v = (unit(got), unit(v)) if norm else (got, v); e = np.abs(got - v)[hit] / np.maximum(1, np.abs(v[hit]))
        if not e.max() <= tol: bad.append(f'{k}: off by {e.max():.3g} (got {got[hit][0]}, want {v[hit][0]})')
    record(name, not bad, '; '.join(bad) or f'{len(want)} quantities')
def sigma_color(c, r): return (np.log(np.maximum(c, 1e-5)) / (5.969 - .215 * r + 2.532 * r ** 2 - 10.73 * r ** 3 + 5.574 * r ** 4 + .245 * r ** 5)) ** 2
def sigma_melanin(m, red): q = -np.log(np.maximum(1 - m, 1e-4)); return q * (1 - red) * np.array([.506, .841, 1.653]) + q * red * np.array([.343, .733, 1.924])

def closure_specs():
    """(node, properties, closure type, i -> expected quantities, extra keyword arguments)"""
    base = lambda i: {'baseColor': i['Color'], 'N': i['Normal']}; mg = lambda d: int(d == 'MULTI_GGX'); r = []; add = lambda n, p, t, f, **k: r.append((n, p, t, f, k))
    aniso = lambda i: {'anisotropic': i['Anisotropy'], 'anisoRotation': i['Rotation'], 'T': i['Tangent'], 'roughness': i['Roughness'], 'N': i['Normal']}
    add('ShaderNodeBsdfDiffuse', {}, 0, lambda i: {**base(i), 'roughness': i['Roughness']}); add('ShaderNodeBsdfTranslucent', {}, 1, base)
    for d in ('BECKMANN', 'GGX', 'ASHIKHMIN_SHIRLEY', 'MULTI_GGX'): add('ShaderNodeBsdfAnisotropic', dict(distribution=d), 2, lambda i, d=d: {**aniso(i), 'baseColor': i['Color'], 'mode': 16 if d == 'ASHIKHMIN_SHIRLEY' else mg(d)})
    for d in ('BECKMANN', 'GGX', 'MULTI_GGX'):
        film = lambda i: {'filmNm': i['Thin Film Thickness'], 'filmIor': i['Thin Film IOR']}
        add('ShaderNodeBsdfMetallic', dict(distribution=d, fresnel_type='F82'), 3, lambda i, d=d, film=film: {**aniso(i), **film(i), 'baseColor': i['Base Color'], 'specTint': i['Edge Tint'], 'mode': mg(d)})
        add('ShaderNodeBsdfMetallic', dict(distribution=d, fresnel_type='PHYSICAL_CONDUCTOR'), 4, lambda i, d=d, film=film: {**aniso(i), **film(i), 'baseColor': i['IOR'], 'specTint': i['Extinction'], 'mode': mg(d)})
        add('ShaderNodeBsdfGlass', dict(distribution=d), 5, lambda i, d=d, film=film: {**aniso(i), **film(i), 'baseColor': i['Color'], 'ior': i['IOR'], 'mode': mg(d)}, flags=vm.MAT_REFRACTS)
    for d in ('BECKMANN', 'GGX'): add('ShaderNodeBsdfRefraction', dict(distribution=d), 6, lambda i: {**base(i), 'roughness': i['Roughness'], 'ior': i['IOR']}, flags=vm.MAT_REFRACTS)
    for k, d in enumerate(('MICROFIBER', 'ASHIKHMIN')): add('ShaderNodeBsdfSheen', dict(distribution=d), 7 + k, lambda i: {**base(i), 'roughness': i['Roughness']})
    for k, d in enumerate(('DIFFUSE', 'GLOSSY')): add('ShaderNodeBsdfToon', dict(component=d), 9 + k, lambda i: {**base(i), 'x': np.concatenate([i['Size'], i['Smooth'], i['Size'] * 0, i['Size'] * 0], -1)})
    for k, d in enumerate(('Reflection', 'Transmission')): add('ShaderNodeBsdfHair', dict(component=d), 11 + k, lambda i: {'baseColor': i['Color'], 'roughness': i['RoughnessU'], 'T~': i['Tangent'], 'x': np.concatenate([i['RoughnessV']] + [i['Offset'] * 0] * 3, -1)})
    for pz in ('ABSORPTION', 'MELANIN', 'COLOR'):
        for mo in ('CHIANG', 'HUANG'):
            def hair(i, pz=pz, mo=mo):
                f = 2 * (i['Random'] - .5); k = 1 + f * i['Random Roughness']; ro = i['Roughness'] * k; rr = i['Radial Roughness'] * k if mo == 'CHIANG' else ro
                return {'roughness': ro, 'ior': i['IOR'], 'baseColor': i['Absorption Coefficient'] if pz == 'ABSORPTION' else sigma_color(i['Color'], rr) if pz == 'COLOR' else sigma_melanin(i['Melanin'] * (1 + f * i['Random Color']), i['Melanin Redness']) + sigma_color(i['Tint'], rr)}
            add('ShaderNodeBsdfHairPrincipled', dict(model=mo, parametrization=pz), 13, hair, warn=mo == 'HUANG', tol=4e-3)
    for d, k in dict(BURLEY=0, RANDOM_WALK=1, RANDOM_WALK_SKIN=2, RANDOM_WALK_LEGACY=3).items(): add('ShaderNodeSubsurfaceScattering', dict(falloff=d), None, lambda i, k=k: {'sssW': i['Color'], 'sssR': i['Radius'] * i['Scale'], **({'sssI': i['IOR']} if 'IOR' in i.v else {}), **({'sssA': i['Anisotropy']} if 'Anisotropy' in i.v else {}), 'sssMethod': k, 'sssN~': i['Normal']}, flags=vm.MAT_SSS)
    names = dict(baseColor='Base Color', metallic='Metallic', roughness='Roughness', ior='IOR', alpha='Alpha', diffuseRoughness='Diffuse Roughness', sssWeight='Subsurface Weight', sssRadius='Subsurface Radius', sssScale='Subsurface Scale', sssAniso='Subsurface Anisotropy', specLevel='Specular IOR Level', specTint='Specular Tint', anisotropic='Anisotropic',
                 anisoRotation='Anisotropic Rotation', transmission='Transmission Weight', dispScale='Transmission Dispersion Scale', dispAbbe='Transmission Dispersion Abbe Number', coatWeight='Coat Weight', coatRoughness='Coat Roughness', coatIor='Coat IOR', coatTint='Coat Tint', sheenWeight='Sheen Weight', sheenRoughness='Sheen Roughness', sheenTint='Sheen Tint',
                 emissionColor='Emission Color', emissionStrength='Emission Strength', filmNm='Thin Film Thickness', filmIor='Thin Film IOR', N='Normal', coatN='Coat Normal', T='Tangent')
    for d in ('GGX', 'MULTI_GGX'):
        for sm, k in dict(BURLEY=0, RANDOM_WALK=1, RANDOM_WALK_SKIN=2).items(): add('ShaderNodeBsdfPrincipled', dict(distribution=d, subsurface_method=sm), 14, lambda i, d=d, k=k: {**{f: i[s] for f, s in names.items()}, 'mode': mg(d) | k << 1}, flags=vm.MAT_HAS_ALPHA | vm.MAT_SSS | vm.MAT_REFRACTS | vm.MAT_EMISSIVE)
    z = lambda i: 0 * next(iter(i.v.values()))[..., :1]
    add('ShaderNodeBsdfTransparent', {}, None, lambda i: {'transparent': i['Color'], 'count': 0}, flags=vm.MAT_HAS_ALPHA); add('ShaderNodeBsdfRayPortal', {}, None, lambda i: {'transparent': i['Color']}, warn=True, flags=vm.MAT_HAS_ALPHA)
    add('ShaderNodeEmission', {}, None, lambda i: {'emission': i['Color'] * i['Strength']}, flags=vm.MAT_EMISSIVE); add('ShaderNodeHoldout', {}, None, lambda i: {'holdout': 1})
    add('ShaderNodeEeveeSpecular', {}, 2, lambda i: {'transparent': np.repeat(i['Transparency'], 3, -1), 'baseColor': i['Specular'], 'roughness': i['Roughness'], 'N': i['Normal'], 'weight': np.repeat(1 - i['Transparency'], 3, -1), 'emission': i['Emissive Color'] * (1 - i['Transparency']), 'count': 2}, warn=True)
    ph = lambda i, k: {'HENYEY_GREENSTEIN': (0, 'Anisotropy', None), 'FOURNIER_FORAND': (1, 'IOR', 'Backscatter'), 'DRAINE': (2, 'Anisotropy', 'Alpha'), 'RAYLEIGH': (3, None, None), 'MIE': (4, 'Diameter', None)}[k]
    phq = lambda i, k: {'phase': ph(i, k)[0], **({'p0': i[ph(i, k)[1]]} if ph(i, k)[1] else {}), **({'p1': i[ph(i, k)[2]]} if ph(i, k)[2] else {})}; vol = dict(volume=True, flags=vm.MAT_HAS_VOLUME)
    add('ShaderNodeVolumeAbsorption', {}, None, lambda i: {'sigmaA': (1 - i['Color']) * i['Density'], 'sigmaS': 0}, **vol)
    for k in vm.PHASES: add('ShaderNodeVolumeScatter', dict(phase=k), None, lambda i, k=k: {'sigmaS': i['Color'] * i['Density'], 'sigmaA': 0, **phq(i, k)}, **vol); add('ShaderNodeVolumeCoefficients', dict(phase=k), None, lambda i, k=k: {'sigmaS': i['Scatter Coefficients'], 'sigmaA': i['Absorption Coefficients'], 'emission': i['Emission Coefficients'], **phq(i, k)}, **vol)
    # the density attribute "density" reads 0.5 in the bench; a blackbody below 1 K is negligible
    add('ShaderNodeVolumePrincipled', {}, None, lambda i: {'sigmaS': i['Color'] * i['Density'] * .5, 'sigmaA': (1 - i['Color']) * (1 - np.sqrt(i['Absorption Color'])) * i['Density'] * .5, 'emission': i['Emission Color'] * i['Emission Strength'], 'phase': 0, 'p0': i['Anisotropy']}, **vol)
    return r

def guarded(name, f, *a):
    if ONLY is not None and not ONLY.search(name): return
    try: f(name, *a)
    except Exception as e: traceback.print_exc(); record(name, False, f'{type(e).__name__}: {e}')

def program_tests(bench, ob):
    hit = SRC_VALUES['fu'][..., 3] >= 0; UVS['u'] = SRC_VALUES['fu'][..., 0]; UVS['v'] = (SRC_VALUES['fb'][..., 0] + 1) / 3
    def closure_test(name, idname, props, ctype, expect, kw, how):
        m = Mat(); n = m.new(idname, **props); i = In(m, n, how != 'const'); vol = kw.get('volume'); want = expect(i); w = None
        if how == 'mixed':  # weighted by a Mix Shader with a varying factor, second input empty
            x = m.new('ShaderNodeMixShader'); m.link(uniq_socket(m, 9, 1), x.inputs[0]); m.link(n.outputs[0], x.inputs[1]); w = 1 - uniq(9, 1); sock = x.outputs[0]
            want = {k: v * w if k in ('emission', 'transparent', 'holdout', 'sssW', 'sigmaA', 'sigmaS') else v for k, v in want.items() if k != 'weight'}
            if ctype is not None and 'weight' not in expect(i): want['weight'] = np.repeat(w, 3, -1)
        else: sock = n.outputs[0]
        m.link(sock, m.out.inputs['Volume' if vol else 'Surface']); p = vm.compile_material(m.id); m.free()
        if ctype is not None: want = {'type': ctype, 'count': 1, **want}
        rec = record_all(bench, p, 'volume' if vol else 'surface'); fl = kw.get('flags', 0)
        if bool(p.warnings) != kw.get('warn', False): return record(name, False, f'warnings {p.warnings}')
        if p.flags & fl != fl: return record(name, False, f'flags {p.flags:#x} lack {fl & ~p.flags:#x}')
        if vol and bool(p.flags & vm.MAT_HOMOGENEOUS_VOLUME) != (how == 'const') or (idname == 'ShaderNodeVolumePrincipled') != (p.volume_attributes == ['density', 'temperature']): return record(name, False, f'homogeneous flag or volume attributes {p.volume_attributes} are wrong')
        compare(name, rec, hit, want, kw.get('tol', 2e-3))
    for idname, props, ctype, expect, kw in closure_specs():
        for how in ('linked', 'const', 'mixed'):
            if how != 'linked' and idname == 'ShaderNodeHoldout' and how == 'const': continue
            guarded(f"Closure.{idname[10:]}{''.join('.' + str(v) for v in props.values())}.{how}", closure_test, idname, props, ctype, expect, kw, how)

    def alpha(name, kind):
        m = Mat(); d = m.new('ShaderNodeBsdfDiffuse'); want = None; out = d.outputs[0]
        noise = m.new('ShaderNodeTexNoise'); m.link(noise.outputs['Color'], d.inputs['Color'])  # expensive and irrelevant for transparency
        if kind == 'opaque_mix':
            x = m.new('ShaderNodeMixShader'); m.link(uniq_socket(m, 4, 1), x.inputs[0]); m.link(d.outputs[0], x.inputs[1])
            m.link(m.new('ShaderNodeBsdfPrincipled').outputs[0], x.inputs[2]); out = x.outputs[0]
        if kind == 'mix': t = m.new('ShaderNodeBsdfTransparent'); x = m.new('ShaderNodeMixShader'); m.link(uniq_socket(m, 1, 3), t.inputs[0]); m.link(uniq_socket(m, 4, 1), x.inputs[0]); m.link(d.outputs[0], x.inputs[1]); m.link(t.outputs[0], x.inputs[2]); out = x.outputs[0]; want = uniq(1, 3) * uniq(4, 1)
        if kind == 'principled': q = m.new('ShaderNodeBsdfPrincipled'); m.link(noise.outputs['Color'], q.inputs[0]); m.link(uniq_socket(m, 5, 1), q.inputs['Alpha']); out = q.outputs[0]; want = np.repeat(1 - uniq(5, 1), 3, -1)
        if kind == 'add': t = m.new('ShaderNodeBsdfTransparent'); t.inputs[0].default_value = (.2, .3, .4, 1); x = m.new('ShaderNodeAddShader'); m.link(d.outputs[0], x.inputs[0]); m.link(t.outputs[0], x.inputs[1]); out = x.outputs[0]; want = np.broadcast_to(np.array([.2, .3, .4]), (H, W, 3))
        m.link(out, m.out.inputs[0]); p = vm.compile_material(m.id); m.free(); has = p.entries['alpha'] is not None
        if want is None: return record(name, not has and not p.flags & vm.MAT_HAS_ALPHA, f'opaque: alpha program {has}, flags {p.flags:#x}')
        if not has or not p.flags & vm.MAT_HAS_ALPHA: return record(name, False, 'no alpha program')
        if 'NOISE' in vm.disassemble(p, 'alpha') or 'NOISE' not in vm.disassemble(p): return record(name, False, 'the alpha program evaluates the colour')
        e = np.abs(bench.run(p, 'alpha')[..., :3] - want)[hit].max(); record(name, e < 2e-3, f'largest error {e:.2g}')
    for k in ('opaque', 'opaque_mix', 'mix', 'principled', 'add'): guarded(f'Alpha.{k}', alpha, k)

    def no_extinction(name, kind):  # a volume program that only emits is marked: shadow rays need no transmittance through it
        m = Mat(); e = m.new('ShaderNodeEmission'); out = e.outputs[0]
        if kind in ('ray', 'mirror_ray'): lp = m.new('ShaderNodeLightPath'); m.link(lp.outputs['Is Camera Ray' if kind == 'ray' else 'Is Glossy Ray'], e.inputs['Strength'])
        if kind == 'absorbing': a = m.new('ShaderNodeVolumeAbsorption'); x = m.new('ShaderNodeAddShader'); m.link(e.outputs[0], x.inputs[0]); m.link(a.outputs[0], x.inputs[1]); out = x.outputs[0]
        if kind == 'scatter': out = m.new('ShaderNodeVolumeScatter').outputs[0]
        if kind == 'principled': out = m.new('ShaderNodeVolumePrincipled').outputs[0]
        m.link(out, m.out.inputs['Volume']); p = vm.compile_material(m.id); m.free(); got = bool(p.flags & vm.MAT_VOLUME_NO_EXTINCTION)
        record(name, bool(p.flags & vm.MAT_HAS_VOLUME) and got == (kind in ('emission', 'ray', 'mirror_ray')) and bool(p.flags & vm.MAT_VOLUME_CAMERA_ONLY) == (kind == 'ray'), f'flags {p.flags:#x}')  # 'ray': empty for every ray but the camera's
    for k in ('emission', 'ray', 'mirror_ray', 'absorbing', 'scatter', 'principled'): guarded(f'Volume.no_extinction.{k}', no_extinction, k)

    def displacement(name, method, space):
        m = Mat(); d = m.new('ShaderNodeDisplacement', space=space); m.link(uniq_socket(m, 12, 1), d.inputs['Height']); d.inputs['Midlevel'].default_value = .3; d.inputs['Scale'].default_value = .7; m.link(d.outputs[0], m.out.inputs['Displacement']); m.id.displacement_method = method
        m.link(m.new('ShaderNodeBsdfDiffuse').outputs[0], m.out.inputs[0]); p = vm.compile_material(m.id); m.free(); has, bump = p.entries['displacement'] is not None, 'SETNORMAL' in vm.disassemble(p)
        if (has, bump) != (method != 'BUMP', method != 'DISPLACEMENT'): return record(name, False, f'displacement program {has}, bump {bump}')
        if not has: return record(name, True, 'bump only')
        m = Mat(); m.emit(m.new('ShaderNodeNewGeometry').outputs['Normal']); N = bench.run(vm.compile_material(m.id))[..., :3]; m.free(); got = bench.run(p, 'displacement')[..., :3]; h = (uniq(12, 1) - .3) * .7
        if space == 'WORLD': want = N * h
        else: M = np.array(ob.matrix_world.to_3x3()); want = unit(N @ M) * h @ M.T  # object space normal, then the offset as a direction
        e = np.abs(got - want)[hit].max(); record(name, e < 2e-3, f'largest error {e:.2g}')
    for me in ('BUMP', 'DISPLACEMENT', 'BOTH'):
        for sp in ('OBJECT', 'WORLD'): guarded(f'DisplacementProgram.{me}.{sp}', displacement, me, sp)

    def aov(name):
        m = Mat(); a = m.new('ShaderNodeOutputAOV'); a.aov_name = 'mask'; m.link(uniq_socket(m, 2, 3), a.inputs['Color']); m.link(uniq_socket(m, 7, 1), a.inputs['Value']); m.link(m.new('ShaderNodeBsdfDiffuse').outputs[0], m.out.inputs[0]); p = vm.compile_material(m.id); m.free()
        if p.aovs != ['mask']: return record(name, False, f'aovs {p.aovs}')
        compare(name, record_all(bench, p), hit, {'aov': uniq(2, 3), 'aovValue': uniq(7, 1), 'count': 1})
    guarded('AOV', aov)

    def light(name, kind):
        l = bpy.data.lights.new('L', 'AREA'); l.use_nodes = True; t = l.node_tree; t.nodes.clear(); o = t.nodes.new('ShaderNodeOutputLight'); e = t.nodes.new('ShaderNodeEmission'); t.links.new(e.outputs[0], o.inputs[0]); y, x = np.mgrid[0:H, 0:W]; u, v = (x + .5) / W, (y + .5) / H; USED.add('ShaderNodeOutputLight')
        e.inputs['Color'].default_value = (1, 1, 1, 1); e.inputs['Strength'].default_value = 1; want = None
        if kind == 'constant': e.inputs['Color'].default_value = (.5, .25, 1, 1); e.inputs['Strength'].default_value = 3; want = np.broadcast_to(np.array([1.5, .75, 3]), (H, W, 3))
        if kind == 'parametric': g = t.nodes.new('ShaderNodeNewGeometry'); t.links.new(g.outputs['Parametric'], e.inputs['Color']); want = np.stack([u, v, 0 * u], -1)
        if kind == 'falloff': f = t.nodes.new('ShaderNodeLightFalloff'); f.inputs['Strength'].default_value = 2; f.inputs['Smooth'].default_value = .5; t.links.new(f.outputs['Constant'], e.inputs['Strength']); want = np.full((H, W, 3), 2 * 4 * (4 / (.5 + 4)))  # distance 2: constant = strength * d^2, smooth d^2 / (smooth + d^2)
        p = vm.compile_light(l); bpy.data.lights.remove(l)
        if kind == 'plain': return record(name, p.entries['surface'] is None, 'a light whose nodes change nothing needs no program')
        got = bench.run(p, kind=5)[..., :3]; er = np.abs(got - want).max(); record(name, er < 2e-3, f'largest error {er:.2g}')
    for k in ('plain', 'constant', 'parametric', 'falloff'): guarded(f'Light.{k}', light, k)

    def decision(name, kind):
        m = Mat(); a, b, x = m.new('ShaderNodeEmission'), m.new('ShaderNodeEmission'), m.new('ShaderNodeMixShader'); n1, n2 = m.new('ShaderNodeTexNoise'), m.new('ShaderNodeTexVoronoi'); m.link(n1.outputs[0], a.inputs[0]); m.link(n2.outputs['Distance'], b.inputs[0]); m.link(a.outputs[0], x.inputs[1]); m.link(b.outputs[0], x.inputs[2]); m.link(x.outputs[0], m.out.inputs[0])
        if kind == 'skip': m.link(m.source('fu'), x.inputs[0])
        else: x.inputs[0].default_value = dict(first=0, second=1)[kind]
        d = vm.disassemble(vm.compile_material(m.id)); m.free(); got = 'NOISE' in d, 'VORONOI' in d, d.count('JZERO'); record(name, got == dict(skip=(True, True, 2), first=(True, False, 0), second=(False, True, 0))[kind], f'noise, voronoi, jumps = {got}')
    for k in ('skip', 'first', 'second'): guarded(f'DeadCode.{k}', decision, k)

    def cse(name):
        m = Mat(); n = m.new('ShaderNodeTexNoise'); p = m.new('ShaderNodeBsdfPrincipled')
        for s in ('Base Color', 'Coat Tint'): m.link(n.outputs['Color'], p.inputs[s])
        for s in ('Roughness', 'Metallic', 'Coat Weight'): m.link(n.outputs[0], p.inputs[s])
        m.link(p.outputs[0], m.out.inputs[0]); d = vm.disassemble(vm.compile_material(m.id)); m.free(); record(name, d.count('NOISE') == 1, f'{d.count("NOISE")} noise evaluations')
    guarded('CommonSubexpression', cse)

    def constants(name):
        m = Mat(); e = m.new('ShaderNodeEmission'); e.inputs['Color'].default_value = (.5, 1, .25, 1); e.inputs['Strength'].default_value = 4; x = m.new('ShaderNodeMixShader'); x.inputs[0].default_value = .25; m.link(e.outputs[0], x.inputs[2]); m.link(m.new('ShaderNodeBsdfDiffuse').outputs[0], x.inputs[1]); m.link(x.outputs[0], m.out.inputs[0])
        p = vm.compile_material(m.id); ok = p.flags & vm.MAT_EMISSIVE and not p.flags & vm.MAT_SPATIAL_EMISSION and np.allclose(p.emission, (.5, 1, .25)); n = m.new('ShaderNodeTexNoise'); m.link(n.outputs['Color'], e.inputs['Color']); q = vm.compile_material(m.id); m.free()
        record(name, bool(ok and q.flags & vm.MAT_SPATIAL_EMISSION and q.emission is None), f'{p.emission} {p.flags:#x}, textured {q.emission} {q.flags:#x}')
    guarded('EmissionDetection', constants)

    def fixed(name): # emission by nodes that looks the same from everywhere, and some that does not
        got = {}
        for kind in ('noise', 'position', 'layer weight', 'incoming', 'light path', 'camera'):
            m = Mat(); e = m.new('ShaderNodeEmission'); src = dict(noise=('ShaderNodeTexNoise', 0), position=('ShaderNodeNewGeometry', 'Position'), incoming=('ShaderNodeNewGeometry', 'Incoming'), camera=('ShaderNodeCameraData', 0)).get(kind) or ({'layer weight': 'ShaderNodeLayerWeight', 'light path': 'ShaderNodeLightPath'}[kind], 1)
            m.link(m.new(src[0]).outputs[src[1]], e.inputs['Color']); m.link(e.outputs[0], m.out.inputs[0]); p = vm.compile_material(m.id); m.free(); got[kind] = bool(p.flags & vm.MAT_EMISSION_FIXED)
        record(name, got == {k: k in ('noise', 'position') for k in got}, got)
    guarded('EmissionFixed', fixed)

    def resolver(name):
        m = Mat(); n = m.new('ShaderNodeTexImage', image=IMAGES['rgb8']); t = m.new('ShaderNodeTexImage', image=IMAGES['udim']); x = m.new('ShaderNodeMixRGB'); m.link(n.outputs[0], x.inputs[1]); m.link(t.outputs[0], x.inputs[2]); m.emit(x.outputs[0]); seen = []
        def f(image, user, cs, interp, ext, proj): seen.append((image.name, cs, interp, ext, proj)); return ([(1001, 7), (1002, 8)], 0) if image.source == 'TILED' else (5, 1)
        p = vm.compile_material(m.id, image_slot=f); m.free(); w = p.code.tolist(); img = [i for i, v in enumerate(w) if v == 1001]; ok = not p.images and len(seen) == 2 and any(v & 0xffff == 5 and v >> 19 & 1 for v in w) and img and w[img[0] - 1] == 2 and w[img[0] + 1] & 0xffff == 7 and w[img[0] + 2] == 1002 and w[img[0] + 3] & 0xffff == 8
        record(name, bool(ok), f'callback saw {seen}')
    guarded('ImageResolver', resolver)

    def squeeze(name):  # not a Cycles node: against the sigmoid that Blender documents
        m = Mat(); n = m.new('ShaderNodeSqueeze'); i = In(m, n, True); m.emit(n.outputs[0]); p = vm.compile_material(m.id); m.free(); want = 1 / (1 + np.exp(-(i['Value'] - i['Center']) * i['Width'])); e = np.abs(bench.run(p)[..., :1] - want)[hit].max(); record(name, e < 1e-5, f'largest error {e:.2g}')
    guarded('Squeeze.formula', squeeze)

    def none_inputs(name):
        a, b = vm.compile_material(None), vm.compile_world(None); r = record_all(bench, a); ok = r[hit][0, REC['type'][0]] == 14 and b.emission == (0, 0, 0) and vm.compile_light(None).entries['surface'] is None; record(name, bool(ok), 'default material, world and light')
    guarded('NoDatablock', none_inputs)

# node types that have no image to compare: reason
NOT_TESTED = {'NodeFrame': 'layout only', 'NodeReroute': 'tested through groups', 'ShaderNode': 'abstract base class', 'ShaderNodeTree': 'not a node', 'ShaderNodeCustomGroup': 'Python base class, compiled like a group', 'ShaderNodeOutputLineStyle': 'Freestyle only', 'ShaderNodeLightIterInternalInput': 'internal to Eevee light loops', 'ShaderNodeLightIterInternalOutput': 'internal to Eevee light loops',
              }

def scene_test(path):
    """Compiles every material, world and light of a real file and runs each program on the bench mesh. Its attributes are missing there and images are replaced by a small one, so this checks opcodes and finite values."""
    name = os.path.basename(path); s0, ob, cam = None, None, None; bpy.ops.wm.open_mainfile(filepath=path, load_ui=False); progs, warn, fail, t = [], [], [], time.time()
    for kind, blocks, f in ((0, bpy.data.materials, vm.compile_material), (4, bpy.data.worlds, vm.compile_world), (5, bpy.data.lights, vm.compile_light)):
        for b in blocks:
            try: p = f(b); progs.append((b.name, kind, p)); warn += [f'{b.name}: {w}' for w in p.warnings]
            except Exception as e: traceback.print_exc(); fail.append(f'{b.name}: {type(e).__name__} {e}')
    ms = (time.time() - t) * 1000; big = max(progs, key=lambda x: len(x[2].code)); record(f'Scene.{name}.compile', not fail and not warn, f'{len(progs)} programs, {ms / len(progs):.1f} ms each, at most {max(p.registers for _, _, p in progs)} registers, longest {big[0]} {len(big[2].code)} words; failed {fail}; warnings {warn}')
    for _, _, p in progs: p.images = [(None,) + tuple(i[1:]) for i in p.images]  # the data-blocks die with the file
    bpy.ops.wm.read_factory_settings(use_empty=True); s0, ob, cam = build_scene(); bad, worst = [], 0
    bench = Bench(s0, ob, cam); bench.image = lambda im, L: B.make('tbImageDesc', width=2, height=2, depth=1, format=0, srgb=0, mips=0, data=keep(np.array([[200, 90, 40, 255], [60, 160, 90, 255], [30, 80, 190, 128], [220, 220, 220, 255]], np.uint8), L))
    fam = 0
    for _, _, p in progs: fam |= p.families
    for n, kind, p in progs:
        for e, pc in p.entries.items():
            if pc is None: continue
            r = bench.run(p, e, kind={'surface': kind, 'alpha': 1, 'volume': 2, 'displacement': 3}[e], families=fam); worst = max(worst, bench.max_gpu)
            if r[..., 3].max() > 0 or not np.isfinite(r).all(): bad.append(f'{n} {e}: opcode {r[..., 3].max()}, {int((~np.isfinite(r)).any(-1).sum())} pixels not finite')
    err = bench.errors(); bench.close()
    record(f'Scene.{name}.run', not bad and not err, f'families {fam:#x}, slowest dispatch {worst:.2f} ms, pipeline {bench.pipe_ms}, {err} validation errors; {bad}')

STRIP = set()

def main():
    if '--scenes' in ARGS:
        for f in ARGS[ARGS.index('--scenes') + 1:]: guarded(f'Scene.{os.path.basename(f)}', lambda n, f=f: scene_test(f))
        for r in RES: print('PASS' if r['ok'] else 'FAIL', r['name'], r['detail'])
        print('VM SCENES:', 'PASS' if all(r['ok'] for r in RES) else 'FAIL', flush=True); os._exit(0 if all(r['ok'] for r in RES) else 1)
    s, ob, cam = build_scene(); s['vl'] = (.2, .4, .6); make_images(); t = time.time(); images = {}; make_cases(); run = [c for c in CASES if ONLY is None or ONLY.search(c.name)]; STRIP.update(c.name for c in run[::5])
    t1 = time.time(); bench = Bench(s, ob, cam)
    for k in ('fa', 'fb', 'fc', 'fu', 'va', 'vb', 'vc', 'ca', 'cb', 'cw'): m = Mat(); m.emit(m.source(k)); SRC_VALUES[k] = bench.run(vm.compile_material(m.id)); m.free()
    for c in run: run_gpu(bench, c)
    program_tests(bench, ob)
    record('validation', bench.errors() == 0, f'{bench.errors()} validation errors'); bench.close(); print(f'GPU part: {len(run)} cases in {time.time() - t1:.1f} s', flush=True)
    for c in run: check_case(bench, ob, c, images)
    if ONLY is None: miss = sorted(k for k in NODES_JSON if k.startswith(('ShaderNode', 'Node')) and k not in USED and k not in NOT_TESTED); record('coverage', not miss, f'{len(USED)} node types compiled and executed; not covered: {miss}')
    n = sum(r['ok'] for r in RES); print('PIPELINES', len(bench.pipe_ms), sorted(bench.pipe_ms.values())[-4:], 'ms ; slowest dispatch', round(bench.max_gpu, 3), 'ms')
    if ONLY is None: json.dump(dict(cases=len(CASES), passed=n, total=len(RES), seconds=round(time.time() - t, 1), checks=RES), open(os.path.join(OUT, 'results.json'), 'w'), indent=0)
    np.savez(os.path.join(os.environ.get('TB_VM_OUT', TMP), 'vm_images.npz'), **{f'{k}|{sh}|{q}': v for k, (sh, *r) in images.items() for q, v in zip('abh', r) if v is not None})
    print(f'VM TEST: {"PASS" if n == len(RES) else "FAIL"} {n}/{len(RES)} in {time.time() - t:.0f} s', flush=True); sys.stdout.flush(); os._exit(0 if n == len(RES) else 1)
main()
