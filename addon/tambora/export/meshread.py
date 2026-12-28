"""Meshes read by the library (tbReadMesh): what `geometry.mesh` makes, on all cores and without the interpreter lock.
`prepare` runs on the thread that may touch Blender and only notes where the arrays lie; `Job.run` may run anywhere while these stay valid."""
import ctypes as C
import os
import numpy as np
from .. import binding as B
from . import dna, geometry as G

TYPES = {'FLOAT': 0, 'FLOAT2': 1, 'FLOAT_VECTOR': 2, 'FLOAT_COLOR': 3, 'QUATERNION': 3, 'INT': 4, 'INT8': 5, 'BOOLEAN': 6, 'BYTE_COLOR': 7, 'INT32_2D': 8, 'INT16_2D': 9}
DOMAINS = {'POINT': 0, 'CORNER': 1, 'FACE': 2}


def available():
    """Not with the recording library of the tests, which has every function by name, nor with TAMBORA_NATIVE_MESH=0: `geometry.mesh` reads then."""
    try: lib = B.lib()
    except OSError: return False
    return not type(lib).__module__.endswith('fake_lib') and hasattr(lib, 'tbReadMesh') and os.environ.get('TAMBORA_NATIVE_MESH') != '0'


class _Handle:
    """The arrays of one tbReadMesh call; they go when the last view of them goes."""
    def __init__(self, p): self.p = p
    def __del__(self):
        if self.p: B.lib().tbFreeMesh(C.c_void_p(self.p)); self.p = None


def _at(a): return C.addressof(a) if isinstance(a, C.Array) else a.ctypes.data


class Job:
    def __init__(self): self.keep = []; self.d = B.make('tbReadMeshDesc'); self.names = []; self.notes = []; self.late = []; self.tex = None; self.pointiness = self.island = False

    def size(self):
        """About how many bytes the result takes."""
        return int(self.d.cornerCount / 2 * (60 + 24 * max(len(self.names), 1)))

    def run(self):
        """-> MeshData"""
        out = B.make('tbReadMeshOut'); B.call('tbReadMesh', C.byref(self.d), C.byref(out)); self.keep = None
        h = _Handle(out.handle); view = lambda p, shape, kind='<f4': np.asarray(G.View(h, p, shape, kind)); nv, nt = out.vertCount, out.triCount
        m = G.MeshData(view(out.positions, (nv, 3)), view(out.indices, (nt, 3), '<u4'))
        if out.normals: m.normals = view(out.normals, (3 * nt, 3))
        if out.triMaterial: m.tri_mat = view(out.triMaterial, (nt,), '<u4')
        n = self.d.attributeCount; arrays = lambda p: (B.structs['tbReadArray'] * n).from_address(p) if n else (); at, tan = arrays(out.attributes), arrays(out.tangents); one = lambda a: view(a.data, (a.count, a.components)); made = {}
        for name, i, tangent in self.names:
            a = (tan if tangent else at)[i]
            if (i, tangent) not in made: made[i, tangent] = one(a)
            if name == '.orco': continue
            m.attrs.append((name, a.domain, made[i, tangent]))
        k = next((j for j, a in enumerate(m.attrs) if a[0].endswith('.tangent')), len(m.attrs))
        if out.rest: m.attrs.insert(k, ('.orco', 0, view(out.rest, (nv, 3))))
        if self.pointiness: m.attrs.append(('@pointiness', 0, view(out.pointiness, (nv, 1))))
        if self.island: m.attrs.append(('@island', 2, view(out.island, (nt, 1))))
        m.attrs[k + bool(out.rest):] = sorted(m.attrs[k + bool(out.rest):], key=lambda a: self.order[a[0]])
        if out.flags & 4: self.late.append('Invalid rest coordinates use the current position')
        m.active_uv = self.active; m.bounds = np.array(out.lo, np.float32), np.array(out.hi, np.float32); m.finite = not out.flags & 1, not out.flags & 2
        m.tex_loc, m.tex_size = self.tex; return m


def prepare(me, need, undeformed=False):
    """The job of reading `me`, or None when it has to be read the old way."""
    nv, ne, nl, nf = G.counts(me)
    if not nl or not nf: return None
    attrs = me.attributes; j = Job(); d = j.d; j.keep.append(me); custom = me.has_custom_normals; domain = me.normals_domain
    if '@pointiness' in need and custom: return None

    def put(field, name, t, dom, n):  # an array every mesh stores in one way. False: another way
        a = attrs.get(name)
        if a is None: return True
        if a.domain != dom or a.data_type != t or len(a.data) != n: return False
        v = G.raw(a.data, n, G._BYTES[t])
        if v is not None: setattr(d, field, _at(v)); j.keep.append(v)
        return v is not None
    if not (put('positions', 'position', 'FLOAT_VECTOR', 'POINT', nv) and put('cornerVerts', '.corner_vert', 'INT', 'CORNER', nl) and put('cornerEdges', '.corner_edge', 'INT', 'CORNER', nl) and (not ne or put('edges', '.edge_verts', 'INT32_2D', 'EDGE', ne))): return None
    if not (put('materials', 'material_index', 'INT', 'FACE', nf) and put('sharpFaces', 'sharp_face', 'BOOLEAN', 'FACE', nf) and (not ne or put('sharpEdges', 'sharp_edge', 'BOOLEAN', 'EDGE', ne))): return None
    if not d.positions or not d.cornerVerts or not d.cornerEdges or ne and not d.edges: return None
    v = G.raw(me.polygons, nf, 4)  # one more than there are faces lie there
    if v is None or C.c_int32.from_buffer(v, 4 * (nf - 1)).value != me.polygons[nf - 1].loop_start: return None
    d.faces = C.addressof(v); j.keep.append(v)
    d.vertCount, d.edgeCount, d.faceCount, d.cornerCount = nv, ne, nf, nl; d.flags = (domain == 'FACE') | 2 * ('@pointiness' in need) | 4 * ('@island' in need); j.pointiness, j.island = '@pointiness' in need, '@island' in need
    nt = len(me.loop_triangles)
    if nt != nl - 2 * nf: return None
    starts = np.frombuffer(v, np.int32)
    if nl != 3 * nf and nl > 3 * nf and int(max(np.diff(starts).max() if nf > 1 else 0, nl - starts[-1])) > 4: 
        t = G.raw(me.loop_triangles, nt, 12)
        if t is None: return None
        d.triCorners = C.addressof(t); j.keep.append(t)
    if custom and domain != 'FACE':
        c = me.corner_normals; n = G.raw(c, nl, 12) if len(c) == nl else None
        if n is None: n = G.read(c, 'vector', 3 * nl, np.float32)
        d.cornerNormals = _at(n); j.keep.append(n)
    if undeformed and '.generated' in need:
        r = dna.rest_raw(me, nv)
        if r is None: return None
        if r: d.rest = r[0]; d.restLoc[:] = r[1]; d.restSize[:] = r[2]

    uvs = me.uv_layers; j.active = active = next((u.name for u in uvs if u.active_render), None) or (uvs[0].name if len(uvs) else None)
    col = me.color_attributes; ci = col.render_color_index; active_col = col[ci].name if 0 <= ci < len(col) else None; names = dict.fromkeys(need); whole = need.get('', False)
    if active: names[active] = None
    if active_col and whole: names[active_col] = None
    items = []; place = {}
    def add(name, a, wanted=0):
        if name not in place:
            n = {'POINT': nv, 'CORNER': nl, 'FACE': nf}[a.domain]; have = len(a.data); t = a.data_type; v = G.raw(a.data, have, G._BYTES[t]) if have in (n, 1) else None
            if v is None: return False
            j.keep.append(v); place[name] = len(items); items.append(dict(data=_at(v), type=TYPES[t], domain=DOMAINS[a.domain], flags=(a.domain == 'CORNER' and t == 'FLOAT2') | 4 * (have != n)))
        items[place[name]]['flags'] |= wanted; return True
    for name in names:
        a = attrs.get(name)
        if a is None: continue
        if a.domain not in DOMAINS: j.notes.append(f'Attribute "{name}" is stored on edges and cannot be used by materials'); continue
        if a.data_type not in TYPES: j.notes.append(f'Attribute "{name}" has the unsupported type {a.data_type}'); continue
        if not add(name, a): return None
        j.names.append((name, place[name], False))
        if name == active_col and whole: j.names.append(('.active_color', place[name], False))
    for name in need:
        if not name.endswith('.tangent'): continue
        uv = name[:-8] or active
        if uv is None or uv not in uvs: continue
        if not add(uv, attrs[uv], 2): return None
        j.names.append((name, place[uv], True))
    j.order = {n: i for i, n in enumerate(need)}
    if items:
        T = B.structs['tbReadAttribute']; table = (T * len(items))(*(T(**x) for x in items)); d.attributes = C.addressof(table); d.attributeCount = len(items); j.keep.append(table)
    j.tex = tuple(me.texspace_location), tuple(me.texspace_size)
    return j
