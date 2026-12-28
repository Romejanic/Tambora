import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import math, time
tambora.register()
D = OUT / 'data'; D.mkdir(exist_ok=True)


def image_files():
    import OpenImageIO as oiio
    rng = np.random.default_rng(5); H, W = 24, 40; u8 = rng.integers(0, 256, (H, W, 4), np.uint8); u8[..., 3] = np.maximum(u8[..., 3], 8); f32 = rng.random((H, W, 4)).astype(np.float32) * 3; f32[..., 3] = .5; f32[..., :3] *= .5
    def w(name, a, fmt, straight=True):
        b = oiio.ImageBuf(oiio.ImageSpec(W, H, a.shape[2], fmt))
        if straight and a.shape[2] == 4: b.specmod().attribute('oiio:UnassociatedAlpha', 1)
        b.set_pixels(oiio.ROI(0, W, 0, H, 0, 1, 0, a.shape[2]), np.ascontiguousarray(a)); assert b.write(str(D / name)); return str(D / name)
    f8 = u8.astype(np.float32) / 255; w('a8.png', f8, 'uint8'); w('a16.png', f8, 'uint16'); w('f.exr', f32, 'half', False); w('f32.exr', f32, 'float', False); w('g.png', f8[..., :1], 'uint8'); w('u.1001.png', f8, 'uint8'); w('u.1012.png', f8[::-1], 'uint8'); [w(f's{i:03d}.png', np.full((H, W, 3), i / 10, np.float32), 'uint8') for i in range(1, 6)]; return u8, f32


def images():
    from tambora import engine
    sc = reset(); camera(sc); u8, f32 = image_files(); up = u8[::-1]; L = bpy.data.images.load; ims = {}
    ims['png8'] = L(str(D / 'a8.png')); ims['data'] = L(str(D / 'a8.png'), check_existing=False); ims['data'].colorspace_settings.name = 'Non-Color'; ims['p16'] = L(str(D / 'a16.png')); ims['exr'] = L(str(D / 'f.exr')); ims['f32'] = L(str(D / 'f32.exr')); ims['grey'] = L(str(D / 'g.png'))
    ims['mask'] = L(str(D / 'g.png'), check_existing=False); ims['mask'].colorspace_settings.name = 'Non-Color'
    ims['agx'] = L(str(D / 'a8.png'), check_existing=False); ims['agx'].colorspace_settings.name = 'AgX Base sRGB'; ims['packed'] = L(str(D / 'a8.png'), check_existing=False); ims['packed'].pack(); ims['gen'] = bpy.data.images.new('gen', 8, 4); g = np.random.default_rng(1).integers(0, 256, (4, 8, 4)).astype(np.float32) / 255; ims['gen'].pixels.foreach_set(g.ravel())
    ims['genf'] = bpy.data.images.new('genf', 8, 4, float_buffer=True); gf = g * 5; ims['genf'].pixels.foreach_set(gf.ravel().astype(np.float32)); ims['missing'] = L(str(D / 'a8.png'), check_existing=False); ims['missing'].filepath = str(D / 'nope.png'); ims['seq'] = L(str(D / 's001.png')); ims['seq'].source = 'SEQUENCE'
    ims['noalpha'] = L(str(D / 'a8.png'), check_existing=False); ims['noalpha'].alpha_mode = 'NONE'; ims['udim'] = L(str(D / 'u.1001.png'), check_existing=False); ims['udim'].source = 'TILED'; ims['udim'].filepath = str(D / 'u.<UDIM>.png'); ims['udim'].reload(); bpy.ops.mesh.primitive_cube_add(); ob = bpy.context.object; order = {}
    for k, im in ims.items():
        im.name = k; m = bpy.data.materials.new('T_' + k); n = m.node_tree.nodes.new('ShaderNodeTexImage'); n.image = im; ob.data.materials.append(m); order[k] = len(ob.data.materials) - 1
        if k == 'seq': n.image_user.frame_duration = 5; n.image_user.frame_start = 1; n.image_user.use_auto_refresh = True
    sc.frame_set(3); st = render(); s = recorded(); a = s.instances[0]; mat = lambda k: s.materials[int(s.table[a['materialOffset'] + order[k]])]; tex = lambda k: s.images[int(mat(k)['code'][-1]) & 0xffff]
    T = {k: tex(k) for k in ims}; px = lambda k: T[k]['data'][0].astype(np.float32); lin = lambda x: np.where(x <= .04045, x / 12.92, ((x + .055) / 1.055) ** 2.4); fa = up.astype(np.float32) / 255; pre = np.concatenate([lin(fa[..., :3]) * fa[..., 3:], fa[..., 3:]], 2)
    check('8-bit stays 8-bit, sRGB flag, bottom-up', T['png8']['format'] == 0 and T['png8']['srgb'] == 1 and (T['png8']['data'][0] == up).all() and T['data']['srgb'] == 0 and (T['data']['data'][0] == up).all())
    enc = np.concatenate([fa[..., :3] * fa[..., 3:], fa[..., 3:]], 2); check('16-bit PNG: sRGB encoded, premultiplied half', T['p16']['format'] == 1 and T['p16']['srgb'] == 0 and np.allclose(px('p16'), enc, atol=1e-3), np.abs(px('p16') - enc).max()); check('EXR half and float', T['exr']['format'] == 1 and np.allclose(px('exr'), f32[::-1], atol=2e-3) and np.allclose(px('f32'), f32[::-1], atol=2e-3), np.abs(px('exr') - f32[::-1]).max())
    check('linear grey stays one byte per texel', T['mask']['format'] == 5 and not T['mask']['srgb'] and np.array_equal(T['mask']['data'][0], up[..., :1]))
    check('grey becomes rgb', (T['grey']['data'][0] == np.stack([up[..., 0]] * 3 + [np.full(up.shape[:2], 255)], -1)).all()); check('packed equals file', (T['packed']['data'] == T['png8']['data']).all() and T['packed']['srgb'] == 1); check('generated', np.allclose(px('gen') / 255, g, atol=1e-6) and np.allclose(px('genf'), np.concatenate([gf[..., :3] * gf[..., 3:], gf[..., 3:]], 2), atol=2e-2))
    b = ims['agx']; bpix = np.empty(up.size, np.float32); check('other colour space converted', T['agx']['format'] == 1 and not np.allclose(px('agx'), pre, atol=.02)); check('missing file is magenta, as in Blender', T['missing']['width'] == 1 and (T['missing']['data'][0, 0, 0] == (255, 0, 255, 255)).all(), T['missing']['data'].ravel()[:4])
    check('sequence frame', abs(px('seq')[0, 0, 0] / 255 - .3) < .01, px('seq')[0, 0, 0] / 255); check('alpha none', (T['noalpha']['data'][..., 3] == 255).all() and (T['noalpha']['data'][0, ..., :3] == up[..., :3]).all()); check('UDIM tiles uploaded', sum((i['data'][0] == up[::-1]).all() for i in s.images.values() if i['data'].shape == (1, 24, 40, 4) and i['format'] == 0) >= 1, len(s.images))
    sc.frame_set(5); render(); s = recorded(); a = s.instances[0]; check('sequence advances', abs(tex('seq')['data'][0, 0, 0, 0] / 255 - .5) < .01)
    sc.render.use_simplify = True; sc.cycles.texture_limit_render = '128'; big = bpy.data.images.new('big', 600, 300); big.pixels.foreach_set(np.full(600 * 300 * 4, .5, np.float32)); n = ob.data.materials[order['gen']].node_tree.nodes[-1]; [setattr(x, 'image', big) for x in ob.data.materials[order['gen']].node_tree.nodes if x.type == 'TEX_IMAGE']; render(); s = recorded(); a = s.instances[0]; t = tex('gen'); check('simplify texture limit', (t['width'], t['height']) == (75, 37) and abs(int(t['data'][0, 5, 5, 0]) - 128) < 2, (t['width'], t['height']))


def image_cache():
    from unittest.mock import patch
    from tambora.export import images as I
    if I.zstd is None: return
    raw, _ = image_files(); a = (D / 'u.1001.png').read_bytes(); b = (D / 'u.1012.png').read_bytes()
    f = D / 'replace.png'; f.write_bytes(a); stamp = f.stat().st_mtime_ns
    conv = ('sRGB', False, 'STRAIGHT', 1024)
    def decode(src, c=conv): return I._decode('bytes' if isinstance(src, bytes) else 'file', src, '.png', c)[0]
    with patch.object(I, '_cache', I.DecodeCache()) as cache, patch.object(I, 'read_oiio', wraps=I.read_oiio) as reads:
        fresh = decode(a); hit = decode(a)
        check('packed texture decoded once', reads.call_count == 1 and np.array_equal(fresh.data, hit.data) and hit.srgb and hit.has_alpha)
        check('packed content invalidates pixels', np.array_equal(decode(b).data, raw))
        opaque = decode(a, ('Non-Color', True, 'NONE', 20))
        check('image conversion options invalidate pixels', not opaque.srgb and not opaque.has_alpha and opaque.data.shape == (12, 20, 4))
        cache.clear(); old = decode(str(f)); f.write_bytes(b); os.utime(f, ns=(stamp, stamp))
        check('replacing a file with its old timestamp invalidates pixels', np.array_equal(old.data, raw[::-1]) and np.array_equal(decode(str(f)).data, raw))
        cache.clear(); decode(a); cache.limit = cache.size; decode(b); calls = reads.call_count; decode(a)
        check('full decode cache keeps a stable subset', cache.size <= cache.limit and len(cache.items) == 1 and calls == reads.call_count)
        cache.clear(); check('decode cache clear releases buffers', not cache.items and not cache.size)


def movies():
    """A video whose red level encodes the frame number, written by this engine through the recording library."""
    sc = reset(); c = camera(sc); f = lib(); o_ = f.tbReadPass; sc.frame_start, sc.frame_end = 1, 8; r = sc.render; r.resolution_x, r.resolution_y = 64, 32; r.image_settings.media_type = 'VIDEO'; r.ffmpeg.format = 'MPEG4'; r.ffmpeg.codec = 'H264'; r.ffmpeg.constant_rate_factor = 'LOSSLESS'; r.ffmpeg.gopsize = 4; r.filepath = str(D / 'movie.mp4'); sc.view_settings.view_transform = 'Standard'
    import ctypes as C
    def fill(h, p, ch, out): a = np.zeros((32, 64, 4), np.float32); a[..., 0] = (sc.frame_current / 10) ** 2.2; a[..., 3] = 1; C.memmove(getattr(out, 'value', out), a.ctypes.data, a.nbytes); return 0
    f.tbReadPass = fill; bpy.ops.render.render(animation=True); f.tbReadPass = o_; sc = reset(); camera(sc); im = bpy.data.images.load(str(D / 'movie.mp4')); m = bpy.data.materials.new('M'); n = m.node_tree.nodes.new('ShaderNodeTexImage'); n.image = im; u = n.image_user; u.frame_duration = 8; u.frame_start = 11; u.use_auto_refresh = True; bpy.ops.mesh.primitive_cube_add(); bpy.context.object.data.materials.append(m); got = []
    for fr in (12, 15, 18, 40): sc.frame_set(fr); render(); got.append(float(list(recorded().images.values())[-1]['data'][0, 16, 32, 0]) / 255)
    check('movie texture follows the frame', im.source == 'MOVIE' and np.allclose(got, [.2, .5, .8, .8], atol=.04), got)


def geometry_nodes():
    sc = reset(); camera(sc); bpy.ops.mesh.primitive_grid_add(x_subdivisions=9, y_subdivisions=9); o = bpy.context.object; o.name = 'GN'; ng = bpy.data.node_groups.new('g', 'GeometryNodeTree'); [ng.interface.new_socket('Geometry', in_out=x, socket_type='NodeSocketGeometry') for x in ('INPUT', 'OUTPUT')]; N, K = ng.nodes, ng.links
    gi, go, iop, cone, sm, j, m2p, line, circ, c2m, rp = (N.new(x) for x in ('NodeGroupInput', 'NodeGroupOutput', 'GeometryNodeInstanceOnPoints', 'GeometryNodeMeshCone', 'GeometryNodeSetMaterial', 'GeometryNodeJoinGeometry', 'GeometryNodeMeshToPoints', 'GeometryNodeCurvePrimitiveLine', 'GeometryNodeCurvePrimitiveCircle', 'GeometryNodeCurveToMesh', 'GeometryNodeSetPosition'))
    mat = bpy.data.materials.new('GM'); mat.pass_index = 3; sm.inputs['Material'].default_value = mat; K.new(gi.outputs[0], iop.inputs['Points']); K.new(cone.outputs[0], sm.inputs[0]); K.new(sm.outputs[0], iop.inputs['Instance']); K.new(gi.outputs[0], m2p.inputs[0]); rp.inputs['Offset'].default_value = (0, 0, 5); K.new(line.outputs[0], c2m.inputs[0]); K.new(circ.outputs[0], c2m.inputs[1]); K.new(c2m.outputs[0], rp.inputs[0]); [K.new(x.outputs[0], j.inputs[0]) for x in (iop, m2p, rp)]; K.new(j.outputs[0], go.inputs[0]); o.modifiers.new('gn', 'NODES').node_group = ng
    st = render(); s = recorded(); i = by_name(s, 'GN'); a = s.instances[i]; inst = a[(a['flags'] & 8) > 0]; kinds = [s.meshes[int(x['mesh'])]['kind'] for x in a]
    check('geometry nodes: instances, points, mesh', len(a) == len(o.data.vertices) + 2, len(a)); cm = [x for x in a if s.materials[int(s.table[x['materialOffset'] + x['materialCount'] - 1])]['passIndex'] == 3]; check('geometry nodes: shared mesh and material', len(cm) == len(o.data.vertices) and len({int(x['mesh']) for x in cm}) == 1, len(cm)); check('geometry nodes: random ids differ', len(np.unique(np.array([x['random'] for x in cm]))) > 75)


def particles():
    sc = reset(); camera(sc); bpy.ops.mesh.primitive_cube_add(); d = bpy.context.object; d.name = 'Dupli'; d.hide_render = False; bpy.ops.mesh.primitive_plane_add(size=4); e = bpy.context.object; e.name = 'Emit'; e.show_instancer_for_render = False; e.modifiers.new('p', 'PARTICLE_SYSTEM'); st = e.particle_systems[0].settings; st.count = 100; st.frame_end = 10; st.lifetime = 50; st.render_type = 'OBJECT'; st.instance_object = d; st.particle_size = .1
    [sc.frame_set(f) for f in range(1, 13)]; render(); s = recorded(); a = s.instances[by_name(s, 'Dupli')]; p = a[(a['flags'] & 8) > 0]; ps = e.evaluated_get(bpy.context.evaluated_depsgraph_get()).particle_systems[0].particles; k = int(p[5]['particleIndex'])
    check('particle instances', len(p) == 100 and len(by_name(s, 'Emit')) == 0, (len(p), len(by_name(s, 'Emit')))); check('particle info', sorted(p['particleIndex'].tolist()) == list(range(100)) and np.allclose(p[5]['particleLoc'], ps[k].location[:], atol=1e-4) and abs(p[5]['particleAge'] - (12 - ps[k].birth_time)) < 1e-3 and (p['particleLifetime'] == 50).all() and len(np.unique(p['particleRandom'])) == 100, (p[5]['particleLoc'], ps[k].location[:]))


def curve_types():
    sc = reset(); camera(sc); h = bpy.data.hair_curves.new('B'); h.add_curves([3, 4]); h.set_types(type='BEZIER', indices=[0]); t = h.attributes.get('curve_type'); P = np.array([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 0, 1), (0, 0, 2), (0, 0, 3), (0, 0, 4)], np.float32); h.position_data.foreach_set('vector', P.ravel())
    for n, o in (('handle_left', (-.3, 0, 0)), ('handle_right', (.3, 0, 0))): a = h.attributes.get(n) or h.attributes.new(n, 'FLOAT_VECTOR', 'POINT'); a.data.foreach_set('vector', (P + np.array(o, np.float32)).ravel())
    c = h.attributes.get('cyclic') or h.attributes.new('cyclic', 'BOOLEAN', 'CURVE'); c.data.foreach_set('value', [True, False]); w = h.attributes.new('w', 'FLOAT', 'CURVE'); w.data.foreach_set('value', [1., 2.]); m = bpy.data.materials.new('H'); x = m.node_tree.nodes.new('ShaderNodeAttribute'); x.attribute_name = 'w'; h.materials.append(m); add(sc, 'Bez', h); render(); s = recorded(); m = s.meshes[int(s.instances[0]['mesh'])]; off = m['offsets']; p = m['pos']
    # Cycles ignores Bezier handles and the cyclic flag
    check('Bezier and cyclic curves keep their control points', off.tolist() == [0, 3, 7] and np.allclose(p, P) and m['attrs']['w'][1].ravel().tolist() == [1, 2] and m['shape'] == 1, (off.tolist(), m['shape']))


def volumes():
    import openvdb as vdb
    sc = reset(); camera(sc); a = np.random.default_rng(0).random((6, 7, 8)).astype(np.float32) + .1; g = vdb.FloatGrid(); g.copyFromArray(a, ijk=(2, 3, 4)); g.name = 'density'; g.transform = vdb.createLinearTransform(.25); t = vdb.FloatGrid(); t.copyFromArray(a[1:4], ijk=(3, 3, 4)); t.transform = vdb.createLinearTransform(.25); t.name = 'unused'; f = str(D / 'v.vdb'); vdb.write(f, grids=[g, t]); bpy.ops.object.volume_import(filepath=f); v = bpy.context.object; v.name = 'Vol'; m = bpy.data.materials.new('V'); nt = m.node_tree; pv = nt.nodes.new('ShaderNodeVolumePrincipled'); v.data.materials.append(m)
    render(); s = recorded(); i = by_name(s, 'Vol'); ms = s.meshes[int(s.instances[i[0]]['mesh'])]; gr = ms['grids']; im = s.images[gr[0][1]]; lo, hi = ms['pos'].min(0), ms['pos'].max(0); bb = np.array([c[:] for c in v.evaluated_get(bpy.context.evaluated_depsgraph_get()).bound_box]); ok = len(gr) == 1 and gr[0][0] == 'density' and im['data'].shape == (8, 7, 6, 1) and np.allclose(im['data'][..., 0], a.transpose(2, 1, 0))
    # world position of voxel (i, j, k) -> texture coordinate of its centre
    q = np.array([(2 + 1) * .25, (3 + 2) * .25, (4 + 5) * .25, 1]); check('OpenVDB grid, axis order', ok, (gr[0][0], im['data'].shape)); check('OpenVDB transform', np.allclose(gr[0][2] @ q, [1.5 / 6, 2.5 / 7, 5.5 / 8], atol=1e-6), gr[0][2] @ q); check('OpenVDB bounds: one voxel around the outermost centres (filtering fades out there), at most one voxel outside the bounds of Blender (whole 8^3 leaves), as in Cycles', np.allclose(lo, (.25, .5, .75), atol=1e-5) and np.allclose(hi, (2, 2.5, 3), atol=1e-5) and (lo >= bb.min(0) - .25 - 1e-5).all() and (hi <= bb.max(0) + .25 + 1e-5).all(), (lo, hi, bb.min(0), bb.max(0)))
    # gas simulation
    sc = reset(); camera(sc); bpy.ops.mesh.primitive_uv_sphere_add(radius=.5); fl = bpy.context.object; fl.modifiers.new('f', 'FLUID').fluid_type = 'FLOW'; fl.modifiers[0].flow_settings.flow_behavior = 'INFLOW'; fl.location = (1, 0, -1); bpy.ops.mesh.primitive_cube_add(size=2, scale=(2, 2, 3)); dom = bpy.context.object; dom.name = 'Domain'; dom.modifiers.new('f', 'FLUID').fluid_type = 'DOMAIN'; ds = dom.modifiers[0].domain_settings; ds.domain_type = 'GAS'; ds.resolution_max = 24; ds.cache_directory = str(D / 'cache'); m = bpy.data.materials.new('S'); m.node_tree.nodes.new('ShaderNodeVolumePrincipled'); dom.data.materials.append(m)
    for f_ in range(1, 5): sc.frame_set(f_)
    render(); s = recorded(); ms = s.meshes[int(s.instances[by_name(s, 'Domain')[0]]['mesh'])]; gr = ms['grids']
    if check('smoke grid exported', len(gr) == 1 and gr[0][0] == 'density', [x[0] for x in gr]):
        d = s.images[gr[0][1]]['data'][..., 0]; z, y, x = np.unravel_index(np.argmax(d), d.shape); M = np.eye(4); M[:3] = gr[0][2]; w = np.array(dom.matrix_world) @ np.linalg.inv(M) @ np.array([*(np.array([x, y, z]) + .5) / d.shape[::-1], 1]); check('smoke sits at its source', d.max() > 0 and np.linalg.norm(w[:2] - (1, 0)) < .7 and -1.7 < w[2] < .5, (d.shape, w, d.max())); e = M[:3, :3] @ np.zeros(3) + M[:3, 3]; c0, c1 = (M @ (*ms['pos'].min(0), 1))[:3], (M @ (*ms['pos'].max(0), 1))[:3]; check('smoke grid fills the domain', np.allclose(c0, 0, atol=1e-5) and np.allclose(c1, 1, atol=1e-5), (c0, c1))


def derived_attributes():
    """Pointiness against Cycles, MikkTSpace against the n-gon fallback, islands."""
    from tambora.export import geometry as G
    sc = reset(); N = 12; cam = camera(sc, (N / 2 - .5, N / 2 - .5, 20), (0, 0, 0)); cam.data.type = 'ORTHO'; cam.data.ortho_scale = N; rng = np.random.default_rng(3); me = bpy.data.meshes.new('g'); z = rng.random(N * N) * 2; me.from_pydata([(i % N, i // N, z[i]) for i in range(N * N)], [], [(i, i + 1, i + N + 1, i + N) for i in range(N * N - N) if i % N < N - 1]); ob = add(sc, 'g', me)
    ref = np.array('4838 5555 5616 4634 5654 5422 4063 5734 4660 4785 5438 5215 4504 5305 4705 4942 5140 4259 5627 5498 4593 4868 5220 4631 5348 5565 4403 5515 5168 4949 5648 4818 4396 5310 4873 5104 5025 4713 5049 4996 4865 5020 5442 4945 5372 4609 5718 4714 5047 5254 5219 4835 4439 5600 3635 5966 3991 5695 4444 4924 4942 4805 5017 4838 5455 4527 5953 4219 5514 4496 4701 4548 4871 5000 4961 5836 4253 5134 4716 4986 4814 5209 4928 4963 4759 5097 4962 4518 5696 4763 5082 5991 5219 5478 5056 4947 4816 4853 5195 4924'.split(), np.float32).reshape(10, 10) / 1e4  # Cycles 5.3.1, rendered once for this grid; EEVEE has no pointiness
    md = G.mesh(me, {'@pointiness': True, '@island': True}, None, 'g'); A = {n: v for n, _, v in md.attrs}; v = A['@pointiness'].reshape(N, N); inner = np.s_[1:-1, 1:-1]; check('pointiness equals Cycles', np.abs(ref - v[inner]).max() < 4e-3, (np.abs(ref - v[inner]).max(), np.ptp(v))); check('one island', len(np.unique(A['@island'])) == 1)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12); bpy.ops.object.shade_smooth(); o = bpy.context.object; o.data.transform(__import__('mathutils').Matrix.Diagonal((1, .6, 1.4, 1))); m1 = G.mesh(o.data, {'.tangent': True, 'UVMap.tangent': True}, None, 's'); t = [v for n, _, v in m1.attrs if n == '.tangent'][0]; f = G.smooth_tangents(m1, 'UVMap', o.data); cosine = (t[:, :3] * f[:, :3]).sum(1); check('tangents: own version against MikkTSpace', (t[:, 3] == f[:, 3]).all() and np.percentile(cosine, 5) > .999, (np.percentile(cosine, [0, 1, 5, 50]).round(5).tolist(), float((t[:, 3] == f[:, 3]).mean())))
    bpy.ops.object.select_all(action='DESELECT'); a, b = add(sc, 'i1', me.copy()), add(sc, 'i2', me.copy(), (50, 0, 0)); a.select_set(True); b.select_set(True); bpy.context.view_layer.objects.active = a; bpy.ops.object.join(); i = [v for n, _, v in G.mesh(a.data, {'@island': True}, None, 'i').attrs if n == '@island'][0][:, 0]; k = len(i) // 2; check('two islands', len(np.unique(i[:k])) == 1 == len(np.unique(i[k:])) and i[0] != i[-1])


def fast_reads():
    """Arrays taken from Blender's memory, and strand roots kept between frames, against what its Python interface answers."""
    from tambora.export import geometry as G, dna
    sc = reset(); camera(sc); rng = np.random.default_rng(7); bpy.ops.mesh.primitive_grid_add(x_subdivisions=24, y_subdivisions=24, size=4); o = bpy.context.object; me = o.data; nl = len(me.loops); check('memory layout known', dna.layout() is not None)
    c = me.color_attributes.new('Bytes', 'BYTE_COLOR', 'CORNER'); c.data.foreach_set('color_srgb', rng.random(nl * 4).astype(np.float32)); want = G.read(c.data, 'color', nl * 4, np.float32).reshape(nl, 4); got = dna.byte_colors(c.data, nl); check('byte colours equal', got is not None and got.tobytes() == want.tobytes())
    c.data.foreach_set('color_srgb', np.linspace(0, 1, nl * 4, dtype=np.float32)); want = G.read(c.data, 'color', nl * 4, np.float32).reshape(nl, 4); got = dna.byte_colors(c.data, nl); check('byte colours equal, other bytes', got is not None and got.tobytes() == want.tobytes())
    w = o.modifiers.new('w', 'WAVE'); w.height = .4; dg = bpy.context.evaluated_depsgraph_get(); e = o.evaluated_get(dg).data; nv = len(e.vertices); want = G.read(e.vertices, 'undeformed_co', nv * 3, np.float32); got = dna.rest_positions(e, nv); check('rest positions equal', got is not None and (G.read(e.vertices, 'co', nv * 3, np.float32) if isinstance(got, tuple) else got).tobytes() == want.tobytes())
    mat = bpy.data.materials.new('gen'); t = mat.node_tree; t.links.new(t.nodes.new('ShaderNodeTexCoord').outputs['Generated'], next(n for n in t.nodes if n.type == 'BSDF_PRINCIPLED').inputs['Base Color']); me.materials.append(mat); sc.frame_set(9)
    asked = []; keep = dna.rest_positions; rest = G.read(me.vertices, 'co', nv * 3, np.float32); found = {}
    for fast in (True, False):
        dna.rest_positions = (lambda *a: asked.append(keep(*a)) or asked[-1]) if fast else lambda *a: None
        try: me.update(); render(); found[fast] = next(m['attrs']['.orco'] for m in recorded().meshes.values() if '.orco' in m['attrs'])
        finally: dna.rest_positions = keep
    check('rest positions in a render', any(isinstance(x, np.ndarray) for x in asked) and found[True][-1].tobytes() == found[False][-1].tobytes() and all(np.allclose(v[-1].reshape(-1), rest, atol=1e-6) for v in found.values()), [type(x).__name__ for x in asked])
    o.modifiers.new('p', 'PARTICLE_SYSTEM'); ps = o.particle_systems[0]; q = ps.settings; q.type = 'HAIR'; q.count = 150; q.rendered_child_count = q.child_percent = 4; uv = me.uv_layers[0]
    def roots(fast):
        dg = bpy.context.evaluated_depsgraph_get(); x = o.evaluated_get(dg); p = x.particle_systems[0]; m = next(m for m in x.modifiers if m.type == 'PARTICLE_SYSTEM'); keep = dna.root_sources; n = len(p.particles), len(p.child_particles); found = keep(m, p) is not None
        if not fast: dna.root_sources = lambda *a: None
        try: r = G.strand_roots(x, m, p, {'Bytes': True}, 0, sum(n), n[0])
        finally: dna.root_sources = keep
        return [(a, v.tobytes(), b) for a, v, b in r], found, sum(n)
    seen = set()
    def step(what, change):
        change(); a, known, n = roots(True); b, _, _ = roots(True); c, _, _ = roots(False); seen.add(c[0][1]); check(f'strand roots, {what}', known and n >= 256 and len(c) == 2 and a == c and b == c, (known, n, len(c)))
    for kids in ('SIMPLE', 'INTERPOLATED'):
        for src in ('FACE', 'VERT'): step(f'{kids} on {src}', lambda: (setattr(q, 'child_type', kids), setattr(q, 'emit_from', src)))
    step('another UV map', lambda: (uv.data.foreach_set('uv', rng.random(nl * 2).astype(np.float32)), me.update())); step('other colours', lambda: (c.data.foreach_set('color_srgb', rng.random(nl * 4).astype(np.float32)), me.update())); step('another seed', lambda: setattr(ps, 'seed', 9)); step('more hair', lambda: setattr(q, 'count', 170)); step('a deformed emitter', lambda: (sc.frame_set(9), setattr(w, 'height', .9)))
    check('the edits change the roots', len(seen) >= 6, len(seen))
    # children cut by length have fewer keys: the missing ones stay at the last key of the strand instead of running to the world origin
    o.location = (40, 0, 0); w.show_render = w.show_viewport = False; q.child_type = 'SIMPLE'; q.child_length = .5; q.hair_length = .3
    for fast in (True, False):
        keep = dna.hair_paths
        if not fast: dna.hair_paths = lambda *a: None
        try: me.update(); render(); m = next(m for m in recorded().meshes.values() if m['kind'] == 'curves')
        finally: dna.hair_paths = keep
        p = m['pos'].reshape(len(m['offsets']) - 1, -1, 3); short = (p[:, -1] == p[:, -2]).all(1); r = o.data.vertices; lim = np.abs(G.read(r, 'co', nv * 3, np.float32)).max() + .7
        check(f'shorter strands end at their last key, {"caches" if fast else "RNA"}', short.any() and np.abs(p).max() < lim, (int(short.sum()), len(p), float(np.abs(p).max()), float(lim)))

def flat_custom_normals():
    # custom normals on faces marked flat are used, as in Cycles; faces whose stored normals are their own stay flat (bit 31)
    from tambora.export import geometry as G
    me = bpy.data.meshes.new('pane'); me.from_pydata([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (2, 0, 0), (2, 1, 0)], [], [(0, 1, 2, 3), (1, 4, 5, 2)]); me.shade_flat()
    n = np.tile([0., 0., 1.], (8, 1)); n[0] = (.6, 0, .8); me.normals_split_custom_set(n.tolist()); me.update()
    m = G.mesh(me, {}, type('W', (), dict(add=lambda *a: None))(), 'pane'); bent = (np.abs(m.normals.reshape(-1, 3, 3) - (0, 0, 1)) > .01).any((1, 2)); flat = m.tri_mat >> 31 if m.tri_mat is not None else np.zeros(len(bent), np.uint32)
    check('custom normals win over the flat flag of their face', bent.tolist() == [True, True, False, False] and flat.tolist() == [0, 0, 1, 1], (bent.tolist(), flat.tolist()))


def layer_filters():
    """View Layer > Filter: surfaces (meshes, text), curves (hair curves and particle hair), volumes. Lamps always stay."""
    sc = reset(); camera(sc); add(sc, 'Vol', bpy.data.volumes.new('v')); import openvdb as vdb; g = vdb.FloatGrid(); g.copyFromArray(np.ones((4, 4, 4), np.float32)); g.name = 'density'; f = str(D / 'f.vdb'); vdb.write(f, grids=[g]); bpy.data.volumes['v'].filepath = f
    h = bpy.data.hair_curves.new('h'); h.add_curves([3]); h.position_data.foreach_set('vector', [0, 0, 0, 0, 0, 1, 0, 1, 1]); add(sc, 'Hair', h); add(sc, 'Lamp', bpy.data.lights.new('l', 'POINT')); bpy.ops.object.text_add(); bpy.context.object.name = 'Text'
    bpy.ops.mesh.primitive_plane_add(); o = bpy.context.object; o.name = 'Fur'; o.modifiers.new('p', 'PARTICLE_SYSTEM'); q = o.particle_systems[0].settings; q.type = 'HAIR'; q.count = 10; vl = sc.view_layers[0]; got = {}
    for off in (None, 'use_solid', 'use_strand', 'use_volumes'):
        for k in ('use_solid', 'use_strand', 'use_volumes'): setattr(vl, k, k != off)
        render(); s = recorded(); got[off] = {n: len(by_name(s, n)) for n in ('Vol', 'Hair', 'Text', 'Fur')} | {'Lamp': len(s.lights)}
    a = {'Vol': 1, 'Hair': 1, 'Text': 1, 'Fur': 2, 'Lamp': 1}; check('view layer filters', got == {None: a, 'use_solid': a | {'Text': 0, 'Fur': 1}, 'use_strand': a | {'Hair': 0, 'Fur': 1}, 'use_volumes': a | {'Vol': 0}}, got)


def warnings_are_reported():
    from tambora import engine
    sc = reset(); camera(sc); bpy.ops.mesh.primitive_cube_add(); o = bpy.context.object; c = bpy.data.collections.new('r'); o.light_linking.receiver_collection = c; g = bpy.data.objects.new('GP', bpy.data.grease_pencils.new('gp')) if hasattr(bpy.data, 'grease_pencils') else None; sc.collection.objects.link(g) if g else None; sc.render.use_multiview = True; import io, contextlib; render(); from tambora.context import _pool
    check('unsupported features counted', engine.last['warnings'] >= 2, engine.last['warnings'])


def speed():
    sc = reset(); camera(sc); bpy.ops.mesh.primitive_grid_add(x_subdivisions=99, y_subdivisions=99, size=99); g = bpy.context.object; g.instance_type = 'VERTS'; g.show_instancer_for_render = False; bpy.ops.mesh.primitive_uv_sphere_add(); s0 = bpy.context.object; s0.parent = g; st = render(); s = recorded(); n = len(s.instances); check('10,000 instances', n == 10000 and st['seconds'] < 2, f'{n} instances in {st["seconds"] * 1e3:.0f} ms (walk {st["walk"] * 1e3:.0f})')
    x = s.instances['matrix'][:, 3]; check('instance matrices', abs(x.min() + 49.5) < 1e-3 and abs(x.max() - 49.5) < 1e-3, (x.min(), x.max()))
    sc = reset(); camera(sc); me = bpy.data.meshes.new('c'); me.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)]); [add(sc, f'o{i}', me, (i, 0, 0)) for i in range(10000)]; st = render(); check('10,000 separate objects', len(recorded().instances) == 10000 and st['seconds'] < 4, f'{st["seconds"] * 1e3:.0f} ms')
    sc = reset(); camera(sc); bpy.ops.mesh.primitive_grid_add(x_subdivisions=2000, y_subdivisions=2000); bpy.ops.object.shade_smooth(); import cProfile, pstats; pr = cProfile.Profile(); st = pr.runcall(render); pstats.Stats(pr).sort_stats('tottime').print_stats(8) if st['seconds'] > 4 else None; check('8 million triangles', st['triangles'] == 8000000 and st['seconds'] < 8, f'{st["seconds"]:.2f} s (extract {st["geometry"]:.2f})')
    sc = reset(); camera(sc); bpy.ops.mesh.primitive_plane_add(); o = bpy.context.object; o.modifiers.new('p', 'PARTICLE_SYSTEM'); q = o.particle_systems[0].settings; q.type = 'HAIR'; q.count = 1000; q.child_type = 'INTERPOLATED'; q.rendered_child_count = 100; q.render_step = 3; st = render(); check('100,000 hair strands', st['seconds'] < 10, f'{st["seconds"]:.2f} s for 900,000 keys')


run(derived_attributes, fast_reads, flat_custom_normals, images, image_cache, movies, geometry_nodes, particles, curve_types, volumes, layer_filters, warnings_are_reported, speed)
