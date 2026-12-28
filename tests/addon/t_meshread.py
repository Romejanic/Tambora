"""Meshes read by the library (export/meshread.py) against the reading in Python (geometry.mesh), array by array, on made-up meshes with everything a mesh can carry. Needs the real library, but no GPU."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import bmesh, gc, math
from tambora.export import geometry as G, meshread as R
TYPES = ('FLOAT', 'INT', 'INT8', 'BOOLEAN', 'FLOAT_VECTOR', 'FLOAT2', 'FLOAT_COLOR', 'BYTE_COLOR', 'QUATERNION', 'INT32_2D', 'INT16_2D')


class Notes:
    def __init__(self): self.l = []
    def add(self, text, who=None): self.l.append(text)


def make(rng, k):
    """A bent sheet with faces of three, four and more corners, and a pole; closed ones, sharp edges, custom normals, materials and attributes by chance."""
    bm = bmesh.new(); kind = k % 4
    if kind == 0: bmesh.ops.create_grid(bm, x_segments=int(rng.integers(2, 30)), y_segments=int(rng.integers(2, 30)), size=1)
    elif kind == 1: bmesh.ops.create_uvsphere(bm, u_segments=int(rng.integers(5, 60)), v_segments=int(rng.integers(4, 20)), radius=1)
    elif kind == 2: bmesh.ops.create_cone(bm, cap_ends=True, segments=int(rng.integers(5, 50)), radius1=1, radius2=.4, depth=2)
    else: bmesh.ops.create_icosphere(bm, subdivisions=int(rng.integers(1, 5)), radius=1)
    if k % 3 == 1: bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if rng.random() < .3])
    if k % 5 == 2: bmesh.ops.dissolve_edges(bm, edges=[e for e in bm.edges if len(e.link_faces) == 2 and rng.random() < .05], use_verts=False)
    if k % 7 == 3: bmesh.ops.delete(bm, geom=[f for f in bm.faces if rng.random() < .2], context='FACES_ONLY')
    for v in bm.verts: v.co += type(v.co)(rng.normal(0, .03, 3)) + type(v.co)((0, 0, .3 * math.sin(3 * v.co.x)))
    me = bpy.data.meshes.new(f'm{k}'); bm.to_mesh(me); bm.free(); nf, ne, nl, nv = len(me.polygons), len(me.edges), len(me.loops), len(me.vertices)
    if k % 6: me.polygons.foreach_set('use_smooth', np.full(nf, True) if k % 6 < 3 else rng.random(nf) < .8)
    if k % 4 > 1:
        a = me.attributes.get('sharp_edge') or me.attributes.new('sharp_edge', 'BOOLEAN', 'EDGE'); a.data.foreach_set('value', rng.random(ne) < .15)
    if k % 2: me.attributes.new('material_index', 'INT', 'FACE').data.foreach_set('value', rng.integers(0, 3, nf).astype(np.int32))
    for i in range(1 + k % 2): u = me.uv_layers.new(name=f'uv{i}'); co = np.empty(3 * nv, np.float32); me.vertices.foreach_get('co', co); cv = np.empty(nl, np.int32); me.loops.foreach_get('vertex_index', cv); st = co.reshape(-1, 3)[cv][:, :2] * (1 + i); st[rng.random(nl) < .1] += .5; u.uv.foreach_set('vector', st.reshape(-1).astype(np.float32))
    for i, t in enumerate(TYPES):
        dom = ('POINT', 'CORNER', 'FACE')[(i + k) % 3]; a = me.attributes.new(f'a_{t}', t, dom); comp, prop, dt = G._FIELD[t]; n = len(a.data) * comp
        a.data.foreach_set(prop, rng.random(n) < .5 if dt == np.bool_ else rng.integers(-100, 100, n).astype(np.int32) if dt == np.int32 else rng.random(n).astype(np.float32))
    me.attributes.new('on_edges', 'FLOAT', 'EDGE')
    if k % 5 == 4: n = rng.normal(0, .3, (nl, 3)); c = np.empty(3 * nl, np.float32); me.corner_normals.foreach_get('vector', c); n = c.reshape(-1, 3) + n * (rng.random(nl) < .3)[:, None]; me.normals_split_custom_set((n / np.linalg.norm(n, axis=1)[:, None]).tolist())
    me.update(); return me


def same(a, b, tol):
    if (a is None) != (b is None): return False
    if a is None: return True
    a, b = np.asarray(a), np.asarray(b); return a.shape == b.shape and (np.array_equal(a, b) if a.dtype.kind in 'ui' else bool((np.abs(a.astype(np.float64) - b) <= tol).all()))


def meshes(count=120):
    rng = np.random.default_rng(11); wrong = {}; left = 0; kinds = {'faces with more corners': 0, 'custom normals': 0, 'sharp edges': 0, 'flat': 0}
    for k in range(count):
        me = make(rng, k); need = {n.name: True for n in me.attributes if not n.name.startswith('.') and n.name not in ('position', 'material_index', 'sharp_edge', 'sharp_face', 'custom_normal')}; need |= {'': True, '.generated': True, '.tangent': True, 'missing': True, '@island': True}
        if not me.has_custom_normals: need['@pointiness'] = True
        kinds['faces with more corners'] += len(me.loop_triangles) > 0 and max(p.loop_total for p in me.polygons) > 4; kinds['custom normals'] += me.has_custom_normals; kinds['sharp edges'] += me.normals_domain == 'CORNER'; kinds['flat'] += me.normals_domain == 'FACE'
        j = R.prepare(me, need, True)
        if j is None: left += 1; continue
        m = j.run(); w = Notes(); q = G.mesh(me, need, w, me.name, undeformed=True); bad = [n for n, tol in (('pos', 0), ('idx', 0), ('normals', 2e-5), ('tri_mat', 0)) if not same(getattr(m, n), getattr(q, n), tol)]
        if [a[:2] for a in m.attrs] != [a[:2] for a in q.attrs]: bad.append('list of attributes')
        else: bad += [n for (n, _, a), (_, _, b) in zip(m.attrs, q.attrs) if not same(a, b, 5e-3 if n.endswith('.tangent') else 1e-4 if n == '@pointiness' else 1e-6 * max(1, float(np.abs(b).max())))]
        lo, hi = G.bounds(q.pos); bad += [n for n, ok in (('active UV map', m.active_uv == q.active_uv), ('texture space', m.tex_loc == q.tex_loc and m.tex_size == q.tex_size), ('notes', sorted(j.notes + j.late) == sorted(w.l)), ('extent', same(m.bounds[0], lo, 0) and same(m.bounds[1], hi, 0) and m.finite == (True, True))) if not ok]
        for n in bad: wrong.setdefault(n, []).append(k)
        del m
    check(f'{count} meshes read as before', not wrong and not left, f'{wrong}, not read {left}'); check('all kinds were there', all(v > 2 for v in kinds.values()), str(kinds))
    me = make(rng, 1); me.vertices[0].co.x = float('nan'); me.update(); m = R.prepare(me, {}, False).run(); check('an invalid position is noticed', not m.finite[0])
    me = bpy.data.meshes.new('one'); me.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)]); m = R.prepare(me, {'': True}, False).run(); check('a single triangle', m.idx.tolist() == [[0, 1, 2]] and len(m.pos) == 3)
    keep = m.pos; del m; gc.collect(); junk = [np.ones(1000) for _ in range(100)]; check('the arrays outlive the mesh', keep.tolist() == [[0, 0, 0], [1, 0, 0], [0, 1, 0]] and len(junk) == 100)


run(meshes)
