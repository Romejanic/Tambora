"""Bulk read of Blender data that RNA only hands out one element per call: particle hair paths (`co_hair`: one call per key).
They are plain arrays in Blender's memory.

Where they are is not guessed: the struct layouts come from the running Blender itself, which writes its DNA (names, types and sizes of all
fields) into every .blend file; `layout()` lets it write an empty one once per session and reads the offsets from it. What is read is then
compared with RNA on samples, and every function returns None when anything is unexpected, so the callers fall back to RNA.
Only in the Blender line this was checked in (VERSIONS); any other falls back to RNA. TAMBORA_SAFE_READS=1 turns all of this off."""
import ctypes as C, os, re, struct, tempfile
import numpy as np
import bpy
from . import par

F32 = np.float32
KEY = 60  # ParticleCacheKey (BKE_particle.h, not part of DNA): float co[3], vel[3], rot[4], col[3], time; int segments
VERSIONS = {(5, 3)}  # ParticleCacheKey is not in the DNA: its layout was checked against these Blender lines only
CD_FACES = {4: 20, 5: 32, 6: 16}  # CD_MFACE, CD_MTFACE, CD_MCOL: bytes per face of the triangles and quads that particles sit on
CD_ORCO = 14  # float[3] per vertex: the shape before modifiers and shape keys
CD_TANGENT = 39  # CD_MLOOPTANGENT: float[4] per corner, written by Mesh.calc_tangents()
_layout, _object = [], []


class Structs(dict):
    """{struct: {field: (offset, type, bytes)}} of the DNA block of a .blend file. A struct is taken apart when it is first asked for: Blender has a thousand, and a dozen are."""
    def __init__(self, blob):
        super().__init__(); i = blob.find(b'SDNANAME')
        if i < 0: raise ValueError('no DNA')
        al = lambda q: i + ((q - i + 3) & ~3)
        def strings(p, tag):
            if blob[p:p + 4] != tag: raise ValueError(tag)
            n = struct.unpack_from('<i', blob, p + 4)[0]; out = blob[p + 8:].split(b'\0', n)
            if len(out) != n + 1: raise ValueError(tag)
            return out[:n], al(len(blob) - len(out[n]))
        self.names, p = strings(i + 4, b'NAME'); types, p = strings(p, b'TYPE'); self.types = [t.decode() for t in types]
        if blob[p:p + 4] != b'TLEN': raise ValueError('TLEN')
        self.sizes = struct.unpack_from(f'<{len(types)}h', blob, p + 4); p = al(p + 4 + 2 * len(types))
        if blob[p:p + 4] != b'STRC': raise ValueError('STRC')
        n = struct.unpack_from('<i', blob, p + 4)[0]; p += 8; self.at = {}
        for _ in range(n): t, k = struct.unpack_from('<hh', blob, p); self.at[self.types[t]] = blob[p + 4:p + 4 + 4 * k]; p += 4 + 4 * k

    def __missing__(self, name):
        raw = self.at[name]; off = 0; fields = {}
        for ft, fn in struct.iter_unpack('<hh', raw):
            field = self.names[fn].decode(); count = 1
            for d in re.findall(r'\[(\d+)\]', field): count *= int(d)
            size = (8 if field.startswith(('*', '(*')) else self.sizes[ft]) * count; fields[field.split('[')[0]] = (off, self.types[ft], size); off += size
        self[name] = fields; return fields

    def get(self, name, default=None): return self[name] if name in self.at else default


def layout():
    """Struct layouts of this Blender, or None (32 bit, big endian, writing refused, switched off)."""
    if not _layout:
        d = None
        try:
            if C.sizeof(C.c_void_p) == 8 and tuple(bpy.app.version[:2]) in VERSIONS and not os.environ.get('TAMBORA_SAFE_READS'):
                fd, path = tempfile.mkstemp('.blend', 'tambora_dna_', bpy.app.tempdir or None); os.close(fd)
                try:
                    bpy.data.libraries.write(path, set(), compress=False)  # no data-blocks: header and DNA only
                    with open(path, 'rb') as f: d = Structs(f.read())
                finally:
                    for q in (path, path + '1'):
                        if os.path.exists(q): os.unlink(q)
        except Exception: d = None
        _layout.append(d)
    return _layout[0]


def data_pointer(ob):
    """Address of an object's data-block without `ob.data`, which makes Blender subdivide the mesh first. Only good for telling whether two objects of one
    evaluation show the same data. The place is checked on the original object, where both ways must agree."""
    if not _object:
        d = layout(); f = d and d.get('Object', {}).get('*data'); o = ob.original; ok = f and f[2] == 8 and o.data is not None and C.c_uint64.from_address(o.as_pointer() + f[0]).value == o.data.as_pointer(); _object.append(f[0] if ok else None)
    if _object[0] is None: return ob.data.as_pointer() if ob.data else 0
    return C.c_uint64.from_address(ob.as_pointer() + _object[0]).value


COPIED = 1 << 13  # ID_RECALC_SYNC_TO_EVAL
PLAIN = COPIED | 1 << 21 | 1 << 2 | 3  # with ID_RECALC_PARAMETERS and ANIMATION ; TRANSFORM and GEOMETRY, which Blender's panels add for settings of add-ons and custom properties (rna_property_update), and a rigid body simulation leaves
_copied = []

def marks(i):
    """What Blender did to this evaluated data-block since the last time (ID.recalc, DNA_ID.h), or None when that is not known. COPIED: it was copied from the original again,
    as every edit makes it be; without that only its own animation, drivers or simulation ran. A scene with nothing but PLAIN had an edit of its settings: objects that come, go
    or hide and layer collections leave further marks. The marks count from when COPIED was first seen, as it is when Blender builds its scene."""
    try: v = C.c_uint32.from_address(i.as_pointer() + _field(layout(), 'ID', 'recalc', size=4)).value
    except Exception: return None
    if v & COPIED and not _copied: _copied.append(True)
    return v if _copied else None


RELATIONS = 1 << 10 | 1 << 26  # ID_RECALC_BASE_FLAGS, HIERARCHY: the scene of every graph gets them whenever data-blocks come or go (DEG_graph_tag_relations_update)

def pending(dg):
    """Between two evaluations: will Blender build this graph anew, because data-blocks came or went? Until then it lists what may be gone, and `.original` of that is freed memory:
    Python's object for it loses a reference that is not ours. (In the calls of the evaluation that did it, the marks are still there.)"""
    try: return bool(C.c_uint32.from_address(dg.scene_eval.as_pointer() + _field(layout(), 'ID', 'recalc', size=4)).value & RELATIONS)
    except Exception: return False


def _field(d, struct_name, *names, size=None):
    f = d.get(struct_name) or {}
    for n in names:
        if n in f and (size is None or f[n][2] == size): return f[n][0]
    raise KeyError(names[0])


def _floats(address, count): return np.ctypeslib.as_array((C.c_float * count).from_address(address))


def transform(m, v):
    """Blender's mul_m4_v3 in single precision, term by term in its order. m: 4 x 4 as stored (m[column][row])."""
    return v[..., 0:1] * m[0, :3] + v[..., 1:2] * m[1, :3] + v[..., 2:3] * m[2, :3] + m[3, :3]


def hair_raw(ps, ob, first, total, keys):
    """The path caches of a particle system as Blender has them, for hair_paths: (positions, segments per strand, strands there are, inverse matrix
    of the system, matrix of the object), or None.
    RNA: parents come from the path cache, children from the child cache, each key goes through the inverse matrix of the system and the
    matrix of the object; strands that do not exist and keys past the end of a strand are zero."""
    try:
        d = layout(); n = total - first
        if d is None or first < 0 or n <= 0 or keys <= 0: return None
        base = ps.as_pointer(); o = lambda name, size: base + _field(d, 'ParticleSystem', name, size=size)
        path, child = (C.c_void_p.from_address(o(x, 8)).value for x in ('**pathcache', '**childcache'))
        n_path, n_child = (C.c_int.from_address(o(x, 4)).value for x in ('totcached', 'totchildcache'))
        if n_path < 0 or n_child < 0 or n_path and not path: return None
        if not child: n_child = 0
        have = max(min(total, n_path + n_child) - first, 0); ptr = np.empty(have, np.uint64); a = min(max(n_path - first, 0), have)  # a parents, then children
        if a: ptr[:a] = np.ctypeslib.as_array((C.c_uint64 * n_path).from_address(path))[first:first + a]
        if have > a: c0 = first + a - n_path; ptr[a:] = np.ctypeslib.as_array((C.c_uint64 * n_child).from_address(child))[c0:c0 + have - a]
        if not ptr.all(): return None
        raw = np.zeros((n, keys, 3), F32); seg = np.full(n, -1, np.int64); step = np.diff(ptr.astype(np.int64)); s = 0
        while s < have:
            # strands are allocated in blocks, one after the other: three or more at equal distance are copied at once, all but the last
            # (nothing says how much room follows that one)
            e = s + 1; gap = int(step[s]) if s < have - 1 else 0
            if gap >= KEY * keys and gap % 4 == 0:
                while e < have and step[e - 1] == gap: e += 1
            if e - s >= 3:
                m = e - s - 1; block = _floats(int(ptr[s]), m * (gap // 4)).reshape(m, gap // 4)
                seg[s:s + m] = block[:, 14].view(np.int32); raw[s:s + m] = block[:, :15 * keys].reshape(m, keys, 15)[:, :, :3]; s += m; continue
            g = C.c_int.from_address(int(ptr[s]) + 56).value; k = min(max(g, 0) + 1, keys); seg[s] = g; raw[s, :k] = _floats(int(ptr[s]), 15 * k).reshape(k, 15)[:, :3]; s += 1
        return raw, seg, have, _floats(o('imat', 64), 16).reshape(4, 4).astype(F32), np.array(ob.matrix_world, F32).T  # both matrices as Blender stores them: [column][row]
    except Exception: return None


def hair_paths(ps, ob, first, found):
    """What `ps.co_hair(ob, particle_no=first + i, step=k)` returns, as (strands, keys, 3) float32, from what hair_raw found; None when it is not the same."""
    try:
        raw, seg, have, imat, world = found; n, keys = raw.shape[:2]
        valid = (np.arange(keys) <= np.maximum(seg, 0)[:, None]) & (np.arange(n) < have)[:, None]
        res = np.empty((n, keys, 3), F32)
        def part(a, b): res[a:b] = np.where(valid[a:b, :, None], transform(world, transform(imat, raw[a:b])), 0)
        par.run(part, n, (1 << 15) // keys)  # strand by strand the same arithmetic, in pieces on several threads
        co = ps.co_hair  # the same strands through RNA, spread over the system
        for i in sorted({0, n - 1, *np.linspace(0, n - 1, 12).astype(int).tolist()}):
            ref = np.array([co(ob, particle_no=first + i, step=k) for k in range(keys)], F32)
            if not np.allclose(ref, res[i], rtol=1e-5, atol=1e-6): return None
        return res
    except Exception: return None


def rest_raw(me, nv):
    """Where the rest positions lie, for the library: (address, location, size of the texture space they are relative to) ; () and None as in rest_positions."""
    try:
        r = _rest(me, nv)
        if not r: return r
        loc, size = tuple(me.texspace_location), tuple(me.texspace_size); a = _floats(r[0], 3 * nv); v = me.vertices; at, by = np.array(loc, F32), np.array(size, F32)
        return (r[0], loc, size) if all(np.array(v[k].undeformed_co, F32).tobytes() == (at + a[3 * k:3 * k + 3] * by).tobytes() for k in {k * (nv - 1) // 7 for k in range(8)}) else None
    except Exception: return None


def _rest(me, nv):
    """(address,) of the layer of rest positions, () when there is none, None when that cannot be told."""
    d = layout()
    if d is None: return None
    data = me.as_pointer() + _field(d, 'Mesh', 'vert_data', 'vdata'); size = sum(f[2] for f in d['CustomDataLayer'].values())
    layers = C.c_void_p.from_address(data + _field(d, 'CustomData', '*layers', size=8)).value; count = C.c_int.from_address(data + _field(d, 'CustomData', 'totlayer', size=4)).value
    o_type, o_data = _field(d, 'CustomDataLayer', 'type', size=4), _field(d, 'CustomDataLayer', '*data', size=8)
    if not 0 <= count < 4096 or count and not layers: return None
    found = [C.c_void_p.from_address(layers + k * size + o_data).value for k in range(count) if C.c_int.from_address(layers + k * size + o_type).value == CD_ORCO]
    v = me.vertices
    if not found: return () if all(tuple(v[k].undeformed_co) == tuple(v[k].co) for k in {k * (nv - 1) // 7 for k in range(8)}) else None
    return (found[0],) if len(found) == 1 and found[0] else None


def rest_positions(me, nv):
    """What `vertices.foreach_get('undeformed_co')` returns, (3 * nv) float32; () when the mesh has no such layer and answers with its
    positions; None when that cannot be told. Blender keeps the layer relative to the texture space."""
    try:
        d = layout()
        if d is None: return None
        data = me.as_pointer() + _field(d, 'Mesh', 'vert_data', 'vdata'); size = sum(f[2] for f in d['CustomDataLayer'].values())
        layers = C.c_void_p.from_address(data + _field(d, 'CustomData', '*layers', size=8)).value; count = C.c_int.from_address(data + _field(d, 'CustomData', 'totlayer', size=4)).value
        o_type, o_data = _field(d, 'CustomDataLayer', 'type', size=4), _field(d, 'CustomDataLayer', '*data', size=8)
        if not 0 <= count < 4096 or count and not layers: return None
        found = [C.c_void_p.from_address(layers + k * size + o_data).value for k in range(count) if C.c_int.from_address(layers + k * size + o_type).value == CD_ORCO]
        v = me.vertices
        if not found: return () if all(tuple(v[k].undeformed_co) == tuple(v[k].co) for k in {k * (nv - 1) // 7 for k in range(8)}) else None
        if len(found) != 1 or not found[0]: return None
        a = (np.array(me.texspace_location, F32) + _floats(found[0], 3 * nv).reshape(nv, 3) * np.array(me.texspace_size, F32)).reshape(-1)
        return a if all(np.array(v[k].undeformed_co, F32).tobytes() == a[3 * k:3 * k + 3].tobytes() for k in {k * (nv - 1) // 7 for k in range(8)}) else None
    except Exception: return None


def root_sources(mod, ps):
    """Everything `uv_on_emitter` and `mcol_on_emitter` read: where each particle and child sits, and the faces, UV maps and colours of the mesh the particle
    modifier saw, as arrays in place; or None. Equal contents give equal answers."""
    try:
        d = layout()
        if d is None: return None
        base, m = ps.as_pointer(), mod.as_pointer(); at = lambda name, size: base + _field(d, 'ParticleSystem', name, size=size); out = []
        for ptr, count, name, fields in (('*particles', 'totpart', 'ParticleData', ('num', 'num_dmcache', 'fuv', 'foffset')), ('*child', 'totchild', 'ChildParticle', None)):
            a, n = C.c_void_p.from_address(at(ptr, 8)).value, C.c_int.from_address(at(count, 4)).value; size = sum(f[2] for f in d[name].values())
            if n < 0 or n and not a: return None
            rows = np.ctypeslib.as_array((C.c_ubyte * (n * size)).from_address(a)).reshape(n, size) if n else np.zeros((0, size), np.uint8)
            out += [rows] if fields is None else [rows[:, d[name][f][0]:d[name][f][0] + d[name][f][2]] for f in fields]
        me = C.c_void_p.from_address(m + _field(d, 'ParticleSystemModifierData', '*mesh_final', size=8)).value
        if C.c_void_p.from_address(m + _field(d, 'ParticleSystemModifierData', '*psys', size=8)).value != base or not me: return None
        n = C.c_int.from_address(me + _field(d, 'Mesh', 'totface_legacy', 'totface', size=4)).value; data = me + _field(d, 'Mesh', 'fdata_legacy', 'fdata'); size = sum(f[2] for f in d['CustomDataLayer'].values())
        layers = C.c_void_p.from_address(data + _field(d, 'CustomData', '*layers', size=8)).value; count = C.c_int.from_address(data + _field(d, 'CustomData', 'totlayer', size=4)).value
        o_type, o_data = _field(d, 'CustomDataLayer', 'type', size=4), _field(d, 'CustomDataLayer', '*data', size=8); faces = 0
        if n <= 0 or not layers or not 0 < count < 4096: return None
        for k in range(count):
            t = C.c_int.from_address(layers + k * size + o_type).value; a = C.c_void_p.from_address(layers + k * size + o_data).value
            if t not in CD_FACES: continue
            if not a: return None
            faces += t == 4; out.append(np.ctypeslib.as_array((C.c_ubyte * (n * CD_FACES[t])).from_address(a)))
        return out if faces == 1 else None
    except Exception: return None


_byte_light = np.full((2, 256), np.nan, F32)  # what `color` returns for a byte of red, green or blue, and of alpha; filled from Blender's own answers

def byte_colors(data, n):
    """What `data.foreach_get('color')` returns for byte colours, (n, 4) float32, or None. That call converts one value at a time; this looks the bytes up
    in a table made of what Blender returned for each byte value when it was first met."""
    try:
        if layout() is None or n < 256 or len(data) != n: return None
        p = data[0].as_pointer()
        if data[n - 1].as_pointer() - p != 4 * (n - 1): return None
        raw = np.ctypeslib.as_array((C.c_ubyte * (4 * n)).from_address(p)).reshape(n, 4)
        res = np.empty((n, 4), F32)
        def piece(a, b): res[a:b, :3] = _byte_light[0].take(raw[a:b, :3]); res[a:b, 3] = _byte_light[1].take(raw[a:b, 3]); return not np.isnan(res[a:b]).any()
        if not all(par.run(piece, n, 1 << 16)):  # byte values not met before
            for table, part in ((_byte_light[0], raw[:, :3]), (_byte_light[1], raw[:, 3:])):
                flat = part.reshape(-1); where = np.full(256, -1, np.int64); where[flat] = np.arange(len(flat)); w = part.shape[1]
                for v in np.nonzero((where >= 0) & np.isnan(table))[0]: i = int(where[v]); table[v] = data[i // w].color[i % w if w == 3 else 3]
            if not all(par.run(piece, n, 1 << 16)): return None
        return res if all(np.array(data[i].color, F32).tobytes() == res[i].tobytes() for i in {k * (n - 1) // 15 for k in range(16)}) else None
    except Exception: return None


def packed(pf):
    """The bytes of a PackedFile in place (`PackedFile.data` makes a copy of them), or None."""
    try:
        d = layout()
        if d is None: return None
        p = pf.as_pointer(); n = C.c_int.from_address(p + _field(d, 'PackedFile', 'size', size=4)).value; a = C.c_void_p.from_address(p + _field(d, 'PackedFile', '*data', size=8)).value
        return (C.c_ubyte * n).from_address(a) if a and n > 0 and n == pf.size else None
    except Exception: return None


def loop_tangents(me, nl):
    """After `me.calc_tangents()`: tangent and bitangent sign of every corner as a view of Blender's own layer, (corners, 4) float32,
    or None. `loops.foreach_get('tangent')` goes through one call per corner; this is the array behind it. The view dies with
    `me.free_tangents()`: copy what is needed first. Sixteen corners are compared with what `MeshLoop.tangent` returns."""
    try:
        d = layout()
        if d is None or nl <= 0 or len(me.loops) != nl: return None
        data = me.as_pointer() + _field(d, 'Mesh', 'corner_data', 'ldata'); size = sum(f[2] for f in d['CustomDataLayer'].values())
        layers = C.c_void_p.from_address(data + _field(d, 'CustomData', '*layers', size=8)).value; count = C.c_int.from_address(data + _field(d, 'CustomData', 'totlayer', size=4)).value
        o_type, o_data = _field(d, 'CustomDataLayer', 'type', size=4), _field(d, 'CustomDataLayer', '*data', size=8)
        if not layers or not 0 < count < 4096: return None
        found = [C.c_void_p.from_address(layers + k * size + o_data).value for k in range(count) if C.c_int.from_address(layers + k * size + o_type).value == CD_TANGENT]
        if len(found) != 1 or not found[0]: return None
        t = _floats(found[0], nl * 4).reshape(nl, 4); loops = me.loops
        for i in sorted({k * (nl - 1) // 15 for k in range(16)}):
            if t[i, :3].tobytes() != np.array(loops[i].tangent, np.float32).tobytes() or t[i, 3] != np.float32(loops[i].bitangent_sign): return None
        return t
    except Exception: return None
