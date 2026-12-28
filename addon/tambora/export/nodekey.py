"""Key of everything the material compiler (vm.py) reads from a material, world or light: several times cheaper than compiling it.

Every F12 evaluates the scene into new data-blocks and Blender keeps no dependable note of what is different from the last time, so the contents decide,
as they do for meshes. The key holds all properties a node type has of its own, not a list of those the compiler is known to use: a node that gains an
option is covered. Where the program depends on more than that (text and IES files, scene values, loops that Blender expands) there is no key and the
material is compiled. Pixels are not in it: MaterialStore compares the textures themselves. tests/addon/t_nodekey.py changes every property and socket of
every shader node and checks that no program changes without its key."""
import ctypes as C, hashlib, marshal
from operator import attrgetter
import bpy
from .. import binding as B, vm
from ..util import uid
from . import dna

SCALAR = {'BOOLEAN', 'INT', 'FLOAT', 'STRING', 'ENUM'}
OUTSIDE = getattr(vm, 'INLINE', set()) | {'ShaderNodeScript', 'ShaderNodeTexIES', 'GeometryNodeInputSceneTime'}
NODE = {p.identifier for p in bpy.types.Node.bl_rna.properties} - {'mute', 'name'}  # place, colour and labels in the editor; sockets and links are read apart
SKIP = {'rna_type', 'color_mapping', 'users', 'tag', 'session_uid', 'name_full', 'execution_time'}  # color_mapping: legacy textures only, not supported by the compiler ; execution_time: of a modifier


class NoKey(Exception): """The program depends on more than can be told from here."""


def _array(v):
    if isinstance(v, (set, frozenset)): return tuple(sorted(v))
    v = tuple(v); return v if not v or isinstance(v[0], (int, float)) else tuple(tuple(x) for x in v)


class Plan:
    """How to read one RNA type: the plain values in one call, then arrays, structs and collections."""
    def __init__(self, rna, skip=frozenset(), deep=True):
        plain, self.arrays, self.deep = [], [], []
        for p in rna.properties:
            n = p.identifier
            if n in skip or n in SKIP: continue
            if p.type in SCALAR: (self.arrays if getattr(p, 'is_array', False) or getattr(p, 'is_enum_flag', False) else plain).append(n)
            elif deep: self.deep.append((n, p.type == 'COLLECTION'))
        self.name = rna.identifier; self.plain = attrgetter(*plain) if plain else lambda o: None


class Native:
    """Nodes, sockets and links of a tree hashed in place by the library (tbNodeTreeKey) instead of one RNA call per value. The struct layouts are Blender's own
    (dna.layout). A node with settings of its own beyond four numbers, with a data-block or with custom properties is named and read through RNA as before.
    What the number of a socket type stands for is compared with RNA the first time that type is met."""
    MOST = 4096
    TYPES = {0: ('VALUE', 'bNodeSocketValueFloat'), 1: ('VECTOR', 'bNodeSocketValueVector'), 2: ('RGBA', 'bNodeSocketValueRGBA'), 3: ('SHADER', None), 4: ('BOOLEAN', 'bNodeSocketValueBoolean'), 6: ('INT', 'bNodeSocketValueInt'), 7: ('STRING', 'bNodeSocketValueString'), 14: ('ROTATION', 'bNodeSocketValueRotation')}
    VALUE = {'VALUE': C.c_float, 'VECTOR': C.c_float, 'RGBA': C.c_float, 'ROTATION': C.c_float, 'INT': C.c_int32, 'BOOLEAN': C.c_bool}

    def __init__(self):
        f = dna._field; d = dna.layout(); self.call = B.lib().tbNodeTreeKey; self.call.restype = C.c_int32; self.layout_ = d
        if d is None: raise KeyError('no layout')
        off = [f(d, 'bNodeTree', 'nodes', size=16), f(d, 'bNodeTree', 'links', size=16), f(d, 'bNode', 'inputs', size=16), f(d, 'bNode', 'outputs', size=16), f(d, 'bNode', 'name', size=64), f(d, 'bNode', 'flag', size=4), f(d, 'bNode', 'idname', size=64), f(d, 'bNode', 'custom1', size=2),
               *(f(d, 'bNode', n, size=8) for n in ('*id', '*storage', '*prop', '*system_properties')), f(d, 'bNodeSocket', 'identifier', size=64), f(d, 'bNodeSocket', 'name', size=64), f(d, 'bNodeSocket', 'type', size=2), f(d, 'bNodeSocket', 'flag', size=2), f(d, 'bNodeSocket', '*default_value', size=8),
               f(d, 'bNodeLink', '*fromsock', size=8), f(d, 'bNodeLink', '*tosock', size=8), f(d, 'bNodeLink', 'flag', size=4)]
        if any(f(d, s, '*next', size=8) for s in ('bNode', 'bNodeSocket', 'bNodeLink')) or f(d, 'ListBase', '*first', size=8) or [f(d, 'bNode', n) - off[7] for n in ('custom2', 'custom3', 'custom4')] != [2, 4, 8]: raise KeyError('lists')
        size = [0] * 16
        for k, (name, struct) in self.TYPES.items():
            if name == 'STRING': size[k] = 0x80000000 + f(d, struct, 'value', size=1024)
            elif struct:
                if any(n.startswith(('*', '(')) for n in d[struct]): raise KeyError(struct)  # a pointer says nothing about what it points to
                size[k] = sum(x[2] for x in d[struct].values())
        self.at_type, self.at_value = off[14], off[16]; self.layout = (C.c_uint32 * 36)(*off, *size); self.outside = b''.join(n.encode() + b'\0' for n in sorted(OUTSIDE)) + b'\0'
        self.known = 0

    @classmethod
    def buffers(cls): return (C.c_uint8 * 16)(), (C.c_uint32 * cls.MOST)(), C.c_uint32(), C.c_uint32()

    def tree(self, t, out):
        """out: `buffers()` of the caller's own, a render and a viewport ask at the same time. (16 bytes, places of the nodes to read through RNA), or None: read all of it that way."""
        key, special, count, met = out
        if self.call(self.layout, self.outside, C.c_void_p(t.as_pointer()), key, special, C.c_uint32(self.MOST), C.byref(count), C.byref(met)) or count.value == 0xffffffff: return None
        if met.value & ~self.known: self.compare(t)
        return bytes(key), special[:count.value]

    def compare(self, t):
        for n in t.nodes:
            for s in (*n.inputs, *n.outputs):
                p = s.as_pointer(); k = C.c_int16.from_address(p + self.at_type).value
                if not 0 <= k < 16 or self.known >> k & 1: continue
                name, struct = self.TYPES.get(k, (None, None)); v = C.c_void_p.from_address(p + self.at_value).value
                if s.type != name or bool(v) != bool(struct): raise KeyError(s.type)
                if struct:
                    a = v + self.layout_[struct]['value' if name != 'ROTATION' else 'value_euler'][0]; x = s.default_value
                    if name == 'STRING': same = C.string_at(a).decode('utf-8', 'replace') == x
                    else: x = tuple(x) if hasattr(x, '__len__') else (x,); same = tuple((self.VALUE[name] * len(x)).from_address(a)) == x
                    if not same: raise KeyError(name)
                self.known |= 1 << k


class NodeKeys:
    """Keys of one evaluation of the scene: node groups are read once, however many materials use them."""
    plans, sockets = {}, {}  # by RNA type: those do not change during a session (forget() for add-ons that register their own)
    native = None  # Native, or False when this Blender or library cannot do that

    def __init__(self):
        self.trees = {}; self.out = Native.buffers()
        if self.native is None:
            try: NodeKeys.native = Native()
            except (AttributeError, KeyError, OSError): NodeKeys.native = False

    @classmethod
    def forget(cls): cls.plans.clear(); cls.sockets.clear()

    def get(self, block):
        """32 bytes, or None: compile."""
        try:
            c = getattr(block, 'cycles', None); t = getattr(block, 'node_tree', None)
            return hashlib.sha256(marshal.dumps((self.struct(block, deep=False), c and self.struct(c, deep=False), t and self.tree(t)), 2)).digest()  # 2: later versions mark shared objects, which are not the same every time
        except (NoKey, ValueError): return None  # ValueError: a kind of value marshal does not know

    def struct(self, o, skip=frozenset(), deep=True, depth=0):
        t = type(o); p = self.plans.get((t, deep))
        if p is None: p = self.plans[t, deep] = Plan(o.bl_rna, skip, deep)
        if depth > 4: raise NoKey
        out = [p.name, p.plain(o), [_array(getattr(o, n)) for n in p.arrays]]
        for n, many in p.deep:
            v = getattr(o, n); out.append([self.struct(x, depth=depth + 1) for x in v] if many else v if v is None else self.id(v) if isinstance(v, bpy.types.ID) else self.struct(v, depth=depth + 1))
        return out

    def id(self, v):
        if isinstance(v, bpy.types.NodeTree): return self.tree(v)
        if isinstance(v, bpy.types.Object): return 'object', uid(v), v.name, v.is_evaluated, _array(v.matrix_world)
        if isinstance(v, bpy.types.Image):  # nothing that makes Blender load the file
            c = v.colorspace_settings; return 'image', uid(v), v.source, v.alpha_mode, v.filepath_raw, c.name, c.is_data, v.packed_file is not None, [x.number for x in v.tiles] if v.source == 'TILED' else 0
        raise NoKey

    def socket(self, s):
        t = type(s); p = self.sockets.get(t)
        if p is None:
            d = s.bl_rna.properties.get('default_value'); names = ['identifier', 'name', 'type', 'enabled', 'is_unavailable']
            kind = 0 if d is None else 1 if d.type not in SCALAR else 2 if getattr(d, 'is_array', False) else 3
            p = self.sockets[t] = attrgetter(*names, *['default_value'] * (kind > 1)), kind
        read, kind = p
        if kind == 2: *a, v = read(s); return (*a, *v)
        return read(s) if kind != 1 else (*read(s), uid(s.default_value) if s.default_value is not None else 0)

    def tree(self, t):
        """Digest of a node tree and of the groups below it."""
        k = t.as_pointer(); d = self.trees.get(k, self)
        if d is None: raise NoKey  # a group inside itself, or known to have no key
        if d is not self: return d
        self.trees[k] = None; lib = t.library; found = None; native = self.native
        if native:
            try: found = native.tree(t, self.out)
            except (KeyError, ValueError): NodeKeys.native = False  # not the layout it seemed to be
        if found:
            key, special = found; out = []; nodes = list(t.nodes) if special else ()
            for i in special:
                n = nodes[i]
                if n.bl_idname == 'ShaderNodeAttribute' and n.attribute_type == 'VIEW_LAYER': raise NoKey
                out.append(self.struct(n, NODE))
            self.trees[k] = d = hashlib.sha256(marshal.dumps((lib and lib.filepath, key, out), 2)).digest(); return d
        where = {}; out = []; socket = self.socket
        for n in t.nodes:
            kind = n.bl_idname
            if kind in OUTSIDE or kind == 'ShaderNodeAttribute' and n.attribute_type == 'VIEW_LAYER': raise NoKey
            row = [kind, self.struct(n, NODE)]
            for group in (n.inputs, n.outputs):
                for s in group: where[s.as_pointer()] = len(where); row.append(socket(s))
            if n.mute: row.append([(where[l.from_socket.as_pointer()], where[l.to_socket.as_pointer()]) for l in n.internal_links])
            out.append(row)
        links = [(where.get(l.from_socket.as_pointer(), -1), where.get(l.to_socket.as_pointer(), -1), l.is_muted, l.is_valid) for l in t.links]
        self.trees[k] = d = hashlib.sha256(marshal.dumps((lib and lib.filepath, out, links), 2)).digest(); return d
