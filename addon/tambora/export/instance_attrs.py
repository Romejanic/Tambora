"""Values of Attribute nodes of type Object and Instancer, one row per instance: BKE_object_dupli_find_rgba_attribute for whole scenes at once.
Python cannot ask Blender for the attribute of a dupli, but GeometrySet.instances_pointcloud() has the attributes and persistent_id says which point made it."""
import numpy as np
from .geometry import attribute, read
END = 0x7fffffff  # filler behind the last level of a persistent id
GEOMETRY_TYPE = {'MESH': 'mesh', 'VOLUME': 'volume', 'CURVES': 'curves', 'CURVE': 'curves', 'FONT': 'curves', 'POINTCLOUD': 'pointcloud', 'GREASEPENCIL': 'grease_pencil'}


def column_name(name, kind): return ('@object:' if kind == 1 else '@instancer:') + name


def prop(o, name):
    """Custom property or RNA path -> 4 floats as Blender converts them, or None."""
    if o is None: return None
    try: v = o[name] if name in o.keys() else o.path_resolve(name)
    except (ValueError, KeyError, TypeError): return None
    if isinstance(v, (bool, int, float)): return (v, v, v, 1)
    try: v = np.array(v, np.float32)
    except (TypeError, ValueError): return None
    return (*v, *(0, 0, 0, 1)[len(v):]) if v.ndim == 1 and 0 < len(v) <= 4 else None


def rgba(v):
    """n x components -> n x 4"""
    n, c = v.shape; return np.concatenate([np.repeat(v, 3, 1) if c == 1 else v, np.tile(np.array((0, 0, 0, 1), np.float32)[max(c, 3 * (c == 1)):], (n, 1))], 1) if c < 4 else v


def rows_of(pc, ids):
    """Point index for every dupli id. Points without an id attribute count from 0; a repeated id was replaced by a random one, then order decides."""
    n = len(pc.points); a = pc.attributes.get('id')
    if a is None or len(a.data) != n: return np.where((ids >= 0) & (ids < n), ids, -1)
    u, first = np.unique(read(a.data, 'value', n, np.int32), return_index=True); k = np.searchsorted(u, ids).clip(0, len(u) - 1); hit = u[k] == ids; out = np.where(hit, first[k], -1)
    if len(u) < n and not hit.all():
        again = np.setdiff1d(np.arange(n), first); _, at, inv = np.unique(ids[~hit], return_index=True, return_inverse=True); order = np.argsort(np.argsort(at))[inv.reshape(-1)]; out[~hit] = np.where(order < len(again), again[np.minimum(order, len(again) - 1)], -1)
    return out


def members(coll, render):
    """Objects of a collection in Blender's order (its own, then those of the child collections, each once) -> {object: visible}"""
    out = {}; hide = 'hide_render' if render else 'hide_viewport'
    def walk(c, hidden):
        hidden = hidden or getattr(c, hide)
        for o in c.objects: out[o] = out.get(o, False) or not hidden
        for k in c.children: walk(k, hidden)
    walk(coll, False); return {o: v and not getattr(o, hide) for o, v in out.items()}


def descend(ob, ids, cur, rows, names, out, render):
    """The instances object `ob` makes itself: a collection instance or a geometry set, in the order of Blender's get_dupli_generator."""
    if ob.type == 'EMPTY' and ob.instance_type == 'COLLECTION' and ob.instance_collection and not ob.modifiers:
        obs = list(members(ob.instance_collection, render)); h = ids[rows, cur]
        for k in np.unique(h[cur > 0]):
            s = (cur > 0) & (h == k)
            if 0 <= k < len(obs): descend(obs[k], ids, cur[s] - 1, rows[s], names, out, render)
        return
    try: geo = ob.evaluated_geometry()
    except RuntimeError: return  # a type without geometry
    spread(geo, ob, ob.type, ids, cur, rows, names, out, render)


def spread(geo, host, own, ids, cur, rows, names, out, render):
    """Fills out[row, name] from the instances of one geometry set and, deeper levels first, of the sets they refer to. cur: position of this level in ids;
    host: the object whose geometry this is; own: its type, None for a nested set."""
    pc = geo.instances_pointcloud()
    if pc is None or not len(rows): return
    base = 'mesh_base' if hasattr(geo, 'mesh_base') else 'mesh'  # without the last subdivision, which Blender works out as soon as anybody looks at `mesh`
    parts = sum(getattr(geo, base if p == 'mesh' else p) is not None for p in ('mesh', 'volume', 'curves', 'pointcloud', 'grease_pencil') if p != GEOMETRY_TYPE.get(own))  # real geometry beside the instances takes the first ids and adds a level
    if parts: keep = (cur > 0) & (ids[rows, cur] == parts); rows, cur = rows[keep], cur[keep] - 1
    pt = rows_of(pc, ids[rows, cur]); keep = pt >= 0; rows, cur, pt = rows[keep], cur[keep], pt[keep]; deep = cur > 0; n = len(pc.points); ref = pc.attributes.get('.reference_index')
    if deep.any() and ref is not None:
        refs = geo.instance_references(); h = read(ref.data, 'value', n, np.int32)[pt]
        for k in np.unique(h[deep]):
            r = refs[k]; s = deep & (h == k); kind = getattr(getattr(r, 'bl_rna', None), 'identifier', '')
            if kind == 'Collection':  # ids count two per visible object: itself, then the instances it makes
                obs = [o for o, v in members(r, render).items() if v and o != host]; c, q = cur[s] - 1, rows[s]; h2 = ids[q, c]
                for m in np.unique(h2[(h2 % 2 == 1) & (c > 0)]):
                    t = (h2 == m) & (c > 0)
                    if 0 < m < 2 * len(obs): descend(obs[m // 2], ids, c[t] - 1, q[t], names, out, render)
            elif kind == 'Object': descend(r, ids, cur[s] - 1, rows[s], names, out, render)
            elif r is not None: spread(r, host, None, ids, cur[s] - 1, rows[s], names, out, render)
    for j, name in names:
        a = pc.attributes.get(name); v = attribute(a, n) if a is not None else None
        if v is not None: miss = np.isnan(out[rows, j, 0]); out[rows[miss], j] = rgba(v)[pt[miss]]


def block(ob, dg):
    """The data-block of an object with its properties at this frame. Not `ob.data`: asking for that makes Blender subdivide the mesh."""
    d = ob.original.data; return ob.data if d is None or dg is None else d.evaluated_get(dg)


def table(infos, which, ids, warn, render=True, dg=None):
    """infos: records with .asked {(name, kind)}, .ob, .par (instancing object or None), .psys. which: record of every row, ids: persistent_id of every row.
    -> (column names, rows x columns x 4 floats, NaN where nothing was found)"""
    cols = sorted({a for f in infos for a in f.asked}, key=lambda a: (a[1], a[0]))
    if not cols: return [], np.zeros((len(which), 0, 4), np.float32)
    col = {a: j for j, a in enumerate(cols)}; proto = np.full((len(infos), len(cols), 4), np.nan, np.float32); first = proto.copy(); parents = {}
    for i, f in enumerate(infos):
        for a in f.asked:
            name, kind = a; j = col[a]; chain = [f.ob, block(f.ob, dg)]
            if kind == 2 and f.par is not None:
                chain.insert(0, f.par); parents.setdefault(f.par.as_pointer(), (f.par, [], {}))[2][name] = j
                if f.psys is not None and (v := prop(f.psys.settings, name)) is not None: first[i, j] = v
            v = next((v for o in chain if (v := prop(o, name)) is not None), None)
            if v is not None: proto[i, j] = v
        if any(k == 2 for _, k in f.asked) and f.par is not None: parents[f.par.as_pointer()][1].append(i)
    out = first[which]
    for par, infos_, names in parents.values():
        rows = np.nonzero(np.isin(which, infos_))[0]
        try: descend(par, ids, (ids[rows] != END).sum(1) - 1, rows, [(j, n) for n, j in names.items()], out, render)
        except (AttributeError, RuntimeError) as e: warn.add(f'Instance attributes could not be read ({e})', par.name)
    miss = np.isnan(out[..., 0]); out[miss] = proto[which][miss]; return [column_name(*a) for a in cols], out
