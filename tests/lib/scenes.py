"""Standalone scene builder: numpy geometry + hand-assembled material bytecode, no Blender needed."""
from harness import *
import re, math
OPS = {m[0]: int(m[1]) for m in re.findall(r'const uint (OP_\w+)\s*=\s*(\d+)u', (ROOT / 'shaders/shared/vm_ops.h').read_text())}
NONE = 0xffffffff
F_ALPHA, F_EMISSIVE, F_VOLUME, F_REFRACTS, F_SSS, F_NOSAMPLE = 1, 2, 4, 8, 16, 32
PRIN = dict(base=(0, 3, (.8, .8, .8)), metallic=(3, 1, 0), roughness=(4, 1, .5), ior=(5, 1, 1.5), alpha=(6, 1, 1), diffuse_roughness=(7, 1, 0), sss=(8, 1, 0), sss_radius=(9, 3, (1, .2, .1)), sss_scale=(12, 1, .05), sss_ior=(13, 1, 1.4), sss_aniso=(14, 1, 0),
            specular=(15, 1, .5), specular_tint=(16, 3, (1, 1, 1)), anisotropic=(19, 1, 0), aniso_rotation=(20, 1, 0), transmission=(21, 1, 0), dispersion=(22, 1, 0), abbe=(23, 1, 20), coat=(24, 1, 0), coat_roughness=(25, 1, .03), coat_ior=(26, 1, 1.5), coat_tint=(27, 3, (1, 1, 1)),
            sheen=(30, 1, 0), sheen_roughness=(31, 1, .5), sheen_tint=(32, 3, (1, 1, 1)), emission=(35, 3, (1, 1, 1)), emission_strength=(38, 1, 0), film=(39, 1, 0), film_ior=(40, 1, 1.33))
def fnv(s):
    h = 2166136261
    for b in s.encode(): h = ((h ^ b) * 16777619) & 0xffffffff
    return h
def f2u(a): return np.asarray(a, np.float32).view(np.uint32)
def word0(op, dst=0, a=255, b=255): return op | dst << 8 | a << 16 | b << 24

class Scene:
    def __init__(self, e): gpu_yield(); self.e, self.inst, self.mats, self.lights, self.table = e, [], {}, [], []; self.n_tris = 0
    def _p(self, a): return a.ctypes.data_as(C.c_void_p).value
    # self.replace = id: the next material() or emission() changes that one
    def material(self, **kw):
        c = np.zeros(50, np.float32)
        for k, (o, n, d) in PRIN.items(): c[o:o + n] = kw.pop(k, d)
        flags = kw.pop('flags', 0); tex = kw.pop('texture', None); assert not kw, kw; pre, oprs = [], np.full(10, NONE, np.uint32)
        if tex is not None: # base colour = image at the active UV map: attribute -> r0..3, image -> r4..7
            pre = np.concatenate([np.array([OPS['OP_ATTR'] | 8 << 24, NONE, 0, 0, 0, 0, 0, 0], np.uint32), np.array([OPS['OP_TEX_IMAGE'] | 4 << 8 | 11 << 24, 0xffffff00, 0, 0, 0, tex, 0, NONE, 1, 0], np.uint32), f2u([1.])]); oprs[0] = 0xffffff04
        code = np.concatenate([np.asarray(pre, np.uint32), np.array([word0(OPS['OP_CL_PRINCIPLED']), 1 << 24], np.uint32), oprs, c.view(np.uint32), np.array([OPS['OP_END']], np.uint32)])
        if c[38] > 0 and c[35:38].max() > 0: flags |= F_EMISSIVE
        if c[21] > 0: flags |= F_REFRACTS
        if c[8] > 0: flags |= F_SSS
        alpha_pc = NONE
        if c[6] < 1: # alpha program: OP_CL_TRANSPARENT with constant colour
            flags |= F_ALPHA; alpha_pc = len(code); t = 1 - c[6]
            code = np.concatenate([code, np.array([word0(OPS['OP_CL_TRANSPARENT']), 0, NONE], np.uint32), f2u([t, t, t]), np.array([OPS['OP_END']], np.uint32)])
        return self._mat(code, 0, alpha_pc, flags, c[5])
    def image(self, a, srgb=0, mips=1):
        a = np.ascontiguousarray(a); f = {'uint8': 0, 'float16': 1, 'float32': 2}[str(a.dtype)]; assert a.ndim == 3 and a.shape[2] == 4
        i = C.c_uint32(NONE); d = B.make('tbImageDesc', width=a.shape[1], height=a.shape[0], depth=1, format=f, srgb=srgb, mips=mips, data=self._p(a)); B.call('tbImage', self.e.h, C.byref(d), C.byref(i)); return i.value
    def emission(self, color=(1, 1, 1), strength=1.0, flags=0):
        code = np.concatenate([np.array([word0(OPS['OP_CL_EMISSION']), 0, NONE], np.uint32), f2u([*color, strength]), np.array([OPS['OP_END']], np.uint32)]); return self._mat(code, 0, NONE, F_EMISSIVE | flags, 1.5)
    def painted(self, strength=1., fixed=True): # emission by nodes: colour = |position|. fixed: MAT_EMISSION_FIXED, as the material compiler sets it (looks the same from everywhere)
        code = np.concatenate([np.array([OPS['OP_GEOM'] | 2 << 24, 0, OPS['OP_VMATH'] | 17 << 16 | 12 << 24, 0xffffff00] + [0] * 9 + [0x3f800000, word0(OPS['OP_CL_EMISSION']), 0, 0xffffff00, 0, 0, 0], np.uint32), f2u([strength]), np.array([OPS['OP_END']], np.uint32)])
        return self._mat(code, 0, NONE, F_EMISSIVE | 256 | (16384 if fixed else 0), 1.5, fam=0xffffffff)
    def volume(self, absorb=(0, 0, 0), scatter=(0, 0, 0), emission=(0, 0, 0), phase=0, p0=0., p1=0., homogeneous=True, surface=None, flags=0): # Volume Coefficients node; surface: code words of a surface program in front
        code = np.concatenate([np.array([word0(OPS['OP_CL_VOL_COEFF']), phase << 24, NONE, NONE], np.uint32), f2u([*absorb, *scatter, *emission, p0, p1]), np.array([OPS['OP_END']], np.uint32)]); return self._vol(code, (64 if homogeneous else 0) | flags)
    def smoke(self, density=1., color=(.5, .5, .5), g=0., absorption=(0, 0, 0), emission=0., emission_color=(1, 1, 1), blackbody=0., temperature=1000., attr='density', temp_attr='temperature'): # Principled Volume reading grids
        code = np.concatenate([np.array([word0(OPS['OP_CL_VOL_PRINCIPLED']), 0, NONE, NONE, NONE], np.uint32), f2u([*color, density, g, *absorption, emission, *emission_color, blackbody, 1, 1, 1, temperature]), np.array([fnv(attr), 0, fnv(temp_attr) if temp_attr else 0, OPS['OP_END']], np.uint32)]); return self._vol(code, 64)
    def _vol(self, code, flags):
        code = code.astype(np.uint32); i = C.c_uint32(NONE); d = B.make('tbMaterialDesc', pcSurface=NONE, pcAlpha=NONE, pcVolume=0, pcDisplace=NONE, flags=F_VOLUME | flags, maxLobes=1, ior=1., code=self._p(code), codeWords=len(code), registers=32, families=64); B.call('tbMaterial', self.e.h, C.byref(d), C.byref(i)); return i.value
    def glass_volume(self, absorb=(0, 0, 0), scatter=(0, 0, 0), g=0., **kw): # a Principled surface with a homogeneous medium inside
        c = np.zeros(50, np.float32)
        for k, (o, n, d) in PRIN.items(): c[o:o + n] = kw.get(k, d)
        code = np.concatenate([np.array([word0(OPS['OP_CL_PRINCIPLED']), 1 << 24], np.uint32), np.full(10, NONE, np.uint32), c.view(np.uint32), np.array([OPS['OP_END']], np.uint32)]); pv = len(code)
        code = np.concatenate([code, np.array([word0(OPS['OP_CL_VOL_COEFF']), 0, NONE, NONE], np.uint32), f2u([*absorb, *scatter, 0, 0, 0, g, 0]), np.array([OPS['OP_END']], np.uint32)]).astype(np.uint32)
        i = C.c_uint32(NONE); d = B.make('tbMaterialDesc', pcSurface=0, pcAlpha=NONE, pcVolume=pv, pcDisplace=NONE, flags=F_VOLUME | 64 | (F_REFRACTS if c[21] > 0 else 0), maxLobes=8, ior=float(c[5]), code=self._p(code), codeWords=len(code), registers=32, families=64 | 128 | 4096); B.call('tbMaterial', self.e.h, C.byref(d), C.byref(i)); return i.value
    def grid(self, a): # 3D array indexed [z, y, x] -> image id
        a = np.ascontiguousarray(a, np.float32); i = C.c_uint32(NONE); d = B.make('tbImageDesc', width=a.shape[2], height=a.shape[1], depth=a.shape[0], format=3, data=self._p(a)); B.call('tbImage', self.e.h, C.byref(d), C.byref(i)); return i.value
    def _mat(self, code, pcs, pca, flags, ior, idx=0, pcd=NONE, fam=128 | 16 | 4096):
        code = code.astype(np.uint32).copy(); i = C.c_uint32(getattr(self, 'replace', NONE)); d = B.make('tbMaterialDesc', pcSurface=pcs, pcAlpha=pca, pcVolume=NONE, pcDisplace=pcd, flags=flags, maxLobes=8, ior=float(ior), code=self._p(code), codeWords=len(code), passIndex=idx, registers=32, families=fam if pcd == NONE else NONE); B.call('tbMaterial', self.e.h, C.byref(d), C.byref(i)); return i.value
    def mesh(self, v, f, normals=None, tri_mat=None, attrs=(), uv=None, v_next=None, dicing=None, grids=(), flags=0, id=NONE): # id: the mesh this one replaces ; grids: [(name, image id, components, 3x4 object -> texture)]
        v = np.ascontiguousarray(v, np.float32); f = np.ascontiguousarray(f, np.uint32); keep = [v, f]; d = B.make('tbMeshDesc', vertCount=len(v), triCount=len(f), positions=self._p(v), indices=self._p(f)); self.n_tris += len(f)
        if normals is not None: n = np.ascontiguousarray(np.asarray(normals, np.float32)[f.reshape(-1)] if len(normals) == len(v) else normals, np.float32); keep.append(n); d.cornerNormals = self._p(n)
        if v_next is not None: q = np.ascontiguousarray(v_next, np.float32); keep.append(q); d.positionsNext = self._p(q)
        if tri_mat is not None: t = np.ascontiguousarray(tri_mat, np.uint32); keep.append(t); d.triMaterial = self._p(t)
        if dicing: q = B.make('tbDicing', **dicing); keep.append(q); d.dicing = C.addressof(q)
        lo, hi = v.min(0), v.max(0); d.texspaceLoc[:] = ((lo + hi) / 2).tolist(); d.texspaceSize[:] = np.maximum((hi - lo) / 2, 1e-6).tolist(); al = list(attrs)
        if uv is not None: al.append(('UVMap', 1, np.asarray(uv, np.float32))); nm = C.create_string_buffer(b'UVMap'); keep.append(nm); d.activeUV = C.cast(nm, C.c_char_p)
        if al:
            A = (B.structs['tbAttribute'] * len(al))()
            for k, (n, dom, x) in enumerate(al): x = np.ascontiguousarray(x, np.float32); s = C.create_string_buffer(n.encode()); keep += [x, s]; A[k].name = C.cast(s, C.c_char_p); A[k].domain = dom; A[k].components = x.shape[1] if x.ndim > 1 else 1; A[k].data = self._p(x)
            d.attributes = C.addressof(A); d.attributeCount = len(al); keep.append(A)
        if grids:
            G = (B.structs['tbVolumeGrid'] * len(grids))(); d.grids = C.addressof(G); d.gridCount = len(grids); keep.append(G)
            for k, (n, tex, comp, M) in enumerate(grids): b = C.create_string_buffer(n.encode()); keep.append(b); G[k].name = C.cast(b, C.c_char_p); G[k].texture = tex; G[k].components = comp; G[k].matrix[:] = np.asarray(M, np.float32).reshape(-1)[:12].tolist()
        d.flags = flags; i = C.c_uint32(id); B.call('tbMesh', self.e.h, C.byref(d), C.byref(i)); return i.value
    def curves(self, pts, offsets, radii, shape=0, attrs=(), p_next=None, curve_mat=None, uv=None, id=NONE):
        """shape: 0 thick, 1 ribbon, 2 thick linear, 3 point cloud. attrs: (name, domain 0 point | 2 curve | 3 object, data)"""
        p = np.ascontiguousarray(pts, np.float32).reshape(-1, 3); o = np.ascontiguousarray(offsets if offsets is not None else [0, len(p)], np.uint32); r = np.ascontiguousarray(np.broadcast_to(np.asarray(radii, np.float32), len(p))); keep = [p, o, r]
        d = B.make('tbCurvesDesc', curveCount=len(o) - 1, pointCount=len(p), shape=shape, offsets=self._p(o), points=self._p(p), radii=self._p(r)); lo, hi = p.min(0), p.max(0); d.texspaceLoc[:] = ((lo + hi) / 2).tolist(); d.texspaceSize[:] = np.maximum((hi - lo) / 2, 1e-6).tolist()
        if p_next is not None: q = np.ascontiguousarray(p_next, np.float32); keep.append(q); d.pointsNext = self._p(q)
        if curve_mat is not None: c = np.ascontiguousarray(curve_mat, np.uint32); keep.append(c); d.curveMaterial = self._p(c)
        al = list(attrs)
        if uv is not None: al.append(('UVMap', 2, np.asarray(uv, np.float32))); nm = C.create_string_buffer(b'UVMap'); keep.append(nm); d.activeUV = C.cast(nm, C.c_char_p)
        if al:
            A = (B.structs['tbAttribute'] * len(al))()
            for k, (n, dom, x) in enumerate(al): x = np.ascontiguousarray(x, np.float32); t = C.create_string_buffer(n.encode()); keep += [x, t]; A[k].name = C.cast(t, C.c_char_p); A[k].domain = dom; A[k].components = x.shape[1] if x.ndim > 1 else 1; A[k].data = self._p(x)
            d.attributes = C.addressof(A); d.attributeCount = len(al); keep.append(A)
        i = C.c_uint32(id); B.call('tbCurves', self.e.h, C.byref(d), C.byref(i)); return i.value
    def points(self, pts, radii, **kw): return self.curves(pts, None, radii, 3, **kw)
    def add(self, mesh, mat, M=None, M_next=None, mask=127, flags=0, color=(1, 1, 1, 1)):
        M = np.eye(4) if M is None else np.asarray(M, np.float64); t = B.structs['tbInstance'](); m = M[:3].reshape(-1).tolist(); t.matrix[:] = m; t.matrixNext[:] = m if M_next is None else np.asarray(M_next)[:3].reshape(-1).tolist(); t.matrixPrev[:] = m
        ms = mat if isinstance(mat, (list, tuple)) else [mat]; t.mesh = mesh; t.materialOffset = len(self.table); t.materialCount = len(ms); self.table += ms; t.mask = mask; t.flags = flags; t.color[:] = color; t.random = (len(self.inst) * 0.618) % 1; t.objLoc[:] = M[:3, 3].tolist(); self.inst.append(t); return len(self.inst) - 1
    def light(self, type, M, color=(1, 1, 1), power=100., radius=.1, size=(1, 1), spread=math.pi, angle=.00918, spot=(1., .15), mask=127, flags=5, normalize=1):
        t = B.structs['tbLight'](); t.matrix[:] = np.asarray(M, np.float64)[:3].reshape(-1).tolist(); t.type = dict(point=0, spot=1, rect=2, ellipse=3, sun=4)[type]; t.color[:] = color; t.power = power; t.radius = radius; t.sizeX, t.sizeY = size; t.spread = spread; t.angle = angle; t.spotSize, t.spotBlend = spot; t.mask = mask; t.flags = flags; t.normalize = normalize; t.material = NONE; t.maxBounces = 1024; t.factors[:] = (1, 1, 1, 1); self.lights.append(t)
    def world(self, color=(.05, .05, .05), strength=1., material=NONE, res=1024): d = B.make('tbWorldDesc', material=material, strength=strength, mapResolution=res); d.color[:] = color; B.call('tbWorld', self.e.h, C.byref(d))
    def camera(self, eye, target, fov=40., aspect=4 / 3, lens_radius=0., focus=0., up=(0, 0, 1), ortho=None, near=.01, far=1000., M=None, M_next=None, ratio=1., blades=0):
        eye, target = np.asarray(eye, float), np.asarray(target, float); z = eye - target; dist = np.linalg.norm(z); z /= dist; x = np.cross(up, z); x /= np.linalg.norm(x); y = np.cross(z, x); M = np.stack([x, y, z, eye], 1) if M is None else np.asarray(M)[:3]
        d = B.make('tbCameraDesc', type=1 if ortho else 0, nearClip=near, farClip=far, focusDist=focus or dist, lensRadius=lens_radius, apertureRatio=ratio, blades=blades); d.matrix[:] = d.matrixNext[:] = d.matrixPrev[:] = M.reshape(-1).tolist(); 
        if M_next is not None: d.matrixNext[:] = np.asarray(M_next)[:3].reshape(-1).tolist()
        h = ortho / 2 if ortho else math.tan(math.radians(fov) / 2); d.frustum[:] = d.frustumPrev[:] = (-h, h, -h / aspect, h / aspect); B.call('tbCamera', self.e.h, C.byref(d))
    def commit(self):
        I = (B.structs['tbInstance'] * max(len(self.inst), 1))(*self.inst); T = np.array(self.table or [0], np.uint32); B.call('tbInstances', self.e.h, C.byref(I), len(self.inst), C.sizeof(B.structs['tbInstance']), T.ctypes.data_as(C.c_void_p), len(self.table)); L = (B.structs['tbLight'] * max(len(self.lights), 1))(*self.lights); B.call('tbLights', self.e.h, C.byref(L), len(self.lights), C.sizeof(B.structs['tbLight']))
    def settings(self, w=480, h=360, tier=3, samples=64, passes=(), seed=0, **kw):
        s = B.make('tbSettings', width=w, height=h, tier=tier, samples=samples, seed=seed, maxBounces=12, diffuseBounces=4, glossyBounces=4, transmissionBounces=12, transparentBounces=8, volumeBounces=2, flags=2 | 4, filterWidth=1.5, filterType=2, lightCandidates=8, clampIndirect=10., aoDistance=1., aoFactor=1., passMask=1 | sum(1 << p for p in passes if p < 32) if passes else 0)
        for k in ('shadows', 'ao', 'reflections', 'indirect', 'direct', 'antialiasing'): setattr(s, k, NONE) # denoiser stays 0: tests want the estimator itself
        for k, v in kw.items(): assert hasattr(s, k), k; setattr(s, k, v)
        return s
    def render(self, w=480, h=360, tier=3, samples=64, passes=(), seed=0, raw=False, step=0, **kw): # step: samples per call, 0 = all in one
        s = self.settings(w, h, tier, samples, passes, seed, **kw)
        self.commit(); t0 = time.time(); B.call('tbRenderBegin', self.e.h, C.byref(s)); t1 = time.time(); n = C.c_uint32(0); [B.call('tbRenderSamples', self.e.h, step or samples, C.byref(n)) for _ in range(-(-samples // step) if step else 1)]; B.call('tbRenderEnd', self.e.h); t2 = time.time(); self.t_begin, self.t_render, self.samples = t1 - t0, t2 - t1, n.value
        out = self.read(0, w, h, 4); return (out, {p: self.read(p, w, h, 4) for p in passes}) if passes else out
    def read(self, p, w, h, ch=4): a = np.zeros((h, w, ch), np.float32); B.call('tbReadPass', self.e.h, p, ch, a.ctypes.data_as(C.c_void_p)); return a[::-1].copy()  # top-down for files
    def view(self, w, h): a = np.zeros((h, w, 4), np.float16); B.call('tbReadView', self.e.h, a.ctypes.data_as(C.c_void_p)); return a[::-1].astype(np.float32) # what the 3D view shows, enlarged
    def timings(self):
        n = C.c_uint32(64); T = (B.structs['tbTiming'] * 64)(); B.call('tbGetTimings', self.e.h, C.byref(T), C.byref(n)); return {T[i].name.decode(): (T[i].ms, T[i].count) for i in range(min(n.value, 64))}

def T(x=0, y=0, z=0, s=1., rx=0, ry=0, rz=0):
    s = np.broadcast_to(s, 3); M = np.eye(4); c, d = math.cos, math.sin; rx, ry, rz = map(math.radians, (rx, ry, rz))
    M[:3, :3] = np.array([[c(rz), -d(rz), 0], [d(rz), c(rz), 0], [0, 0, 1]]) @ np.array([[c(ry), 0, d(ry)], [0, 1, 0], [-d(ry), 0, c(ry)]]) @ np.array([[1, 0, 0], [0, c(rx), -d(rx)], [0, d(rx), c(rx)]]) @ np.diag(s); M[:3, 3] = (x, y, z); return M
def sphere(n=48, r=1.):
    u, v = np.meshgrid(np.linspace(0, 2 * np.pi, 2 * n + 1), np.linspace(0, np.pi, n + 1)); p = np.stack([np.sin(v) * np.cos(u), np.sin(v) * np.sin(u), np.cos(v)], -1).reshape(-1, 3); w = 2 * n + 1
    a = (np.arange(n)[:, None] * w + np.arange(2 * n)[None]).reshape(-1); f = np.concatenate([np.stack([a, a + w, a + w + 1], 1), np.stack([a, a + w + 1, a + 1], 1)]); q = p[f]; f = f[np.linalg.norm(np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]), axis=1) > 1e-9]; return p * r, f, p
def quad(s=1.): return np.array([[-s, -s, 0], [s, -s, 0], [s, s, 0], [-s, s, 0]], np.float32), np.array([[0, 1, 2], [0, 2, 3]])
def box(s=1.):
    v = np.array([[x, y, z] for x in (-s, s) for y in (-s, s) for z in (-s, s)], np.float32); f = [[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]]; return v, np.array(f)
