"""Every render pass with the real library: data passes against camera and scene geometry and against each other, light passes and light groups must add up to Combined, Cryptomatte through the compositor node, light linking."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
tambora.register()
PASSES = 'z mist position normal vector uv object_index material_index diffuse_direct diffuse_indirect diffuse_color glossy_direct glossy_indirect glossy_color transmission_direct transmission_indirect transmission_color emit environment'.split()
OBJECTS = 'Floor Glass Mirror Metal Lamp Suzanne Wall'.split(); MATERIALS = 'mFloor mGlass mMirror mMetal mLamp mPlastic mWall'.split()  # object index i + 1, material index i + 3


def material(name, index=0, **kw):
    m = bpy.data.materials.new(name); m.pass_index = index; b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    for k, v in kw.items(): b.inputs[k.replace('_', ' ')].default_value = v
    return m, b


def scene():
    sc = reset(); w = bpy.data.worlds.new('W'); sc.world = w; w.node_tree.nodes['Background'].inputs[0].default_value = (.3, .4, .6, 1); w.mist_settings.start, w.mist_settings.depth, w.mist_settings.falloff = 5, 12, 'LINEAR'; camera(sc, (5.5, -7, 4.2), (1.1, 0, .66))
    def put(op, name, m, loc, index, **kw): op(location=loc, **kw); o = bpy.context.object; o.name = name; o.data.materials.append(m); o.pass_index = index; return o
    M = bpy.ops.mesh; fl, b = material('mFloor', 3, Roughness=.6); t = fl.node_tree; c = t.nodes.new('ShaderNodeTexChecker'); c.inputs['Scale'].default_value = 8; uv = t.nodes.new('ShaderNodeUVMap'); t.links.new(uv.outputs[0], c.inputs[0]); t.links.new(c.outputs[0], b.inputs['Base Color'])
    for name, kind in (('tint', 'COLOR'), ('amount', 'VALUE')):
        o = t.nodes.new('ShaderNodeOutputAOV'); o.aov_name = name; t.links.new(c.outputs[0 if kind == 'COLOR' else 1], o.inputs[kind.title()]); a = sc.view_layers[0].aovs.add(); a.name = name; a.type = kind
    put(M.primitive_plane_add, 'Floor', fl, (0, 0, 0), 1, size=14); put(M.primitive_uv_sphere_add, 'Glass', material('mGlass', 4, Roughness=0., Transmission_Weight=1.)[0], (1.8, -1.6, .9), 2, radius=.9, segments=64, ring_count=32)
    put(M.primitive_cube_add, 'Mirror', material('mMirror', 5, Metallic=1., Roughness=0.)[0], (-2.4, 1.2, 1), 3, size=2, rotation=(0, 0, .4)); put(M.primitive_uv_sphere_add, 'Metal', material('mMetal', 6, Metallic=1., Roughness=.35, Base_Color=(.9, .6, .3, 1))[0], (2.6, 1.6, .7), 4, radius=.7, segments=64, ring_count=32)
    put(M.primitive_cube_add, 'Lamp', material('mLamp', 7, Emission_Color=(1, .5, .2, 1), Emission_Strength=3.)[0], (.2, -2.6, .3), 5, size=.6); o = put(M.primitive_monkey_add, 'Suzanne', material('mPlastic', 8, Base_Color=(.2, .5, .8, 1), Roughness=.2)[0], (0, 0, 1), 6)
    put(M.primitive_cube_add, 'Wall', material('mWall', 9, Base_Color=(.7, .3, .3, 1))[0], (-1, 5, 2), 7, size=4)
    for o in (bpy.data.objects['Glass'], bpy.data.objects['Metal'], bpy.data.objects['Suzanne']): [setattr(p, 'use_smooth', True) for p in o.data.polygons]
    o = bpy.data.objects['Suzanne']
    for f, x in ((1, 0.), (5, 1.)): o.location.x = x; o.keyframe_insert('location', index=0, frame=f)
    for n, k, loc, e, g in (('a', 'AREA', (3, -3, 5), 300, 'Key'), ('p', 'POINT', (-4, -2, 3), 150, 'Fill')): l = bpy.data.lights.new(n, k); l.energy = e; ob = add(sc, n, l, loc); ob.rotation_euler = (.5, .5, 0) if k == 'AREA' else (0, 0, 0); ob.lightgroup = g
    vl = sc.view_layers[0]; [setattr(vl, 'use_pass_' + p, True) for p in PASSES]; vl.use_pass_cryptomatte_object = vl.use_pass_cryptomatte_material = vl.use_pass_cryptomatte_asset = True; vl.pass_cryptomatte_depth = 4
    for n in ('Key', 'Fill', 'World', 'Glow'): g = vl.lightgroups.add(); g.name = n
    bpy.data.objects['Lamp'].lightgroup = 'Glow'; w.lightgroup = 'World'
    c = sc.cycles; c.use_denoising = c.use_adaptive_sampling = False; c.film_exposure = 1.5; sc.frame_set(3); r = sc.render; r.resolution_x, r.resolution_y = 320, 200; f = r.image_settings; f.media_type = 'MULTI_LAYER_IMAGE'; f.color_depth = '32'; return sc


def passes():
    from tambora import engine; sc = scene(); sc.tambora.samples = 256; b = shot(sc, 'TAMBORA', OUT / 'passes.exr'); L = sc.view_layers[0].name + '.'; print('INFO\t', engine.last); P = lambda n, ids='RGB': np.stack([b[f'{L}{n}.{i}'] for i in ids], -1)
    one = lambda n: next(b[k] for k in b if k.startswith(f'{L}{n}.')); pos, nor, uv, vec = P('Position', 'XYZ'), P('Normal', 'XYZ'), P('UV', 'UVA'), P('Vector', 'XYZW'); H, W = pos.shape[:2]; share = lambda n, ok, where, least=.99: check(f'{n} pass', where.sum() > 50 and ok[where].mean() > least, f'{ok[where].mean():.4f} of {where.sum()} pixels')
    index, mat = one('Object Index'), one('Material Index'); own = np.stack([coverage(b, L, 'CryptoObject', n) for n in OBJECTS], -1); on = lambda k: own[..., k - 1] > .999; hit = own.max(-1) > .999;  # whole pixels: most passes are averaged over the pixel
    y, x = np.mgrid[:H, :W]
    # the point seen in a pixel projects back into it, and its distances follow from it
    M = np.array(sc.camera.matrix_world.inverted()); t = np.tan(sc.camera.data.angle / 2)
    def project(p): c = p @ M[:3, :3].T + M[:3, 3]; z = np.maximum(-c[..., 2], 1e-6); return (c[..., 0] / z / t + 1) * W / 2, (1 - c[..., 1] / z / t * W / H) * H / 2, z
    px, py, z = project(pos); share('Position', np.hypot(px - x - .5, py - y - .5) < 1.6, hit); depth = one('Depth'); share('Depth', np.abs(depth - z) < .002 * z, hit); none = own.sum(-1) < 1e-3; check('Depth of the sky', depth[none].min() > 1e9, float(depth[none].min()))
    eye = np.array(sc.camera.matrix_world.translation); far = np.linalg.norm(pos - eye, axis=-1); share('Mist', np.abs(one('Mist') - np.clip((far - 5) / 12, 0, 1)) < .005, hit)
    size = np.linalg.norm(nor, axis=-1); check('Normal is never longer than 1', size.max() < 1.001, float(size.max())); share('Normal of smooth objects', np.abs(size - 1) < .01, on(1) | on(2) | on(4));  # averaged over the pixel: shorter across the edge of a cube
    share('Normal of the floor', np.abs(nor - (0, 0, 1)).max(-1) < .01, on(1)); c = pos - (1.8, -1.6, .9); share('Normal of a sphere', (nor * c).sum(-1) / .9 > .995, on(2))
    share('UV', np.abs(uv[..., :2] - (pos[..., :2] / 14 + .5)).max(-1) < .002, on(1)); check('Object Index pass', set(np.unique(np.round(index))) == set(range(8)), np.unique(np.round(index))); share('Material Index', np.abs(mat - index - 2) < .1, hit)
    move = lambda d: (lambda q: np.stack([q[0] - px, py - q[1]], -1))(project(pos + (d, 0, 0))); fc = [bpy.data.objects['Suzanne'].evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world[0][3]]
    for f in (2, 4): sc.frame_set(f); fc.append(bpy.data.objects['Suzanne'].matrix_world[0][3])
    sc.frame_set(3); want = np.concatenate([move(fc[1] - fc[0]), -move(fc[2] - fc[0])], -1); share('Vector of a moving object', np.abs(vec - want).max(-1) < .05 * np.abs(want).max(), on(6)); share('Vector at rest', np.abs(vec).max(-1) < 1e-3, hit & ~on(6))
    board = (np.floor(uv[..., 0] * 8 + 1e-6) + np.floor(uv[..., 1] * 8 + 1e-6)) % 2 > .5; amount, tint = one('amount'), P('tint'); share('AOV value', np.abs(amount - board) < .05, on(1), .95); share('AOV colour', np.abs(tint - tint[on(1) & (amount > .99)].mean(0)).max(-1) < .05, on(1) & (amount > .99)); check('AOVs are empty elsewhere', not tint[on(7)].any() and not amount[on(7)].any())
    # light: every part is where it belongs, and the sums are exact
    full, sky = on, own.sum(-1) < 1e-3; near = lambda a, v: np.abs(a - v).max(-1) < .01 * np.max(v)
    share('Environment', near(P('Environment'), np.array((.3, .4, .6)) * 1.5), sky); share('Emission', near(P('Emission'), np.array((1, .5, .2)) * 4.5), full(5)); check('Emission elsewhere', not P('Emission')[full(1)].any() and not P('Environment')[full(1)].any())
    check('Diffuse Color pass', P('Diffuse Color')[full(7)].std(0).max() < .02 and np.abs(P('Diffuse Color')[full(7)].mean(0) / (.7, .3, .3) - 1).max() < .08, P('Diffuse Color')[full(7)].mean(0)); check('Transmission Color pass', P('Transmission Color')[full(2)].mean() > .7 and not P('Transmission Color')[full(1)].any(), float(P('Transmission Color')[full(2)].mean()))
    c = P('Combined'); parts = sum((P(f'{k} Direct') + P(f'{k} Indirect')) * P(f'{k} Color') for k in ('Diffuse', 'Glossy', 'Transmission')) + P('Emission') + P('Environment'); groups = sum(P('Combined_' + n) for n in ('Key', 'Fill', 'World', 'Glow'))
    for n, v in (('light passes', parts), ('light groups', groups)): e = np.abs(v - c).max(); check(f'{n} add up to Combined', e < 1e-3 * c.max(), f'largest difference {e:.6f}, picture mean {c.mean():.4f}')
    check('every light pass has content', all(P(n).any() for n in ('Diffuse Direct', 'Diffuse Indirect', 'Glossy Direct', 'Glossy Indirect', 'Transmission Indirect', 'Combined_Key', 'Combined_Fill', 'Combined_World', 'Combined_Glow')))
    # Cryptomatte: coverages belong to the indices and fill the pixel
    for kind, names, ids in (('CryptoObject', OBJECTS, index), ('CryptoAsset', OBJECTS, index), ('CryptoMaterial', MATERIALS, mat - 2)):
        cov = np.stack([coverage(b, L, kind, n) for n in names], -1); best = cov.argmax(-1) + 1; sure = cov.max(-1) > .95; check(f'{kind}', cov.sum(-1).max() < 1.001 and (np.abs(best - ids) < .1)[sure].mean() > .99 and all((best[sure] == i + 1).any() for i in range(len(names))), f'{sure.sum()} clear pixels, {(np.abs(best - ids) < .1)[sure].mean():.4f} with the right name')
    import OpenImageIO as oiio
    tiles = [np.clip(v / max(np.percentile(v, 99), 1e-6), 0, 1) for v in (P(n) for n in ('Combined', 'Diffuse Direct', 'Diffuse Indirect', 'Diffuse Color', 'Glossy Direct', 'Glossy Indirect', 'Glossy Color', 'Transmission Direct', 'Transmission Indirect', 'Transmission Color', 'Emission', 'Environment'))]
    im = np.concatenate([np.concatenate(tiles[i:i + 4], 1) for i in (0, 4, 8)], 0) ** (1 / 2.2); o = oiio.ImageBuf(oiio.ImageSpec(im.shape[1], im.shape[0], 3, 'uint8')); o.set_pixels(o.roi, np.ascontiguousarray(im.astype(np.float32))); o.write(str(OUT / 'passes.png'))


def volumes():
    """A glowing, scattering cube in fog: the light passes and the light groups add up with media too, and the glow is in the group of its object."""
    sc = reset(); sc.tambora.samples = 64; sc.cycles.use_denoising = sc.cycles.use_adaptive_sampling = False; sc.cycles.volume_bounces = 2; r = sc.render; r.resolution_x, r.resolution_y = 96, 64; f = r.image_settings; f.media_type = 'MULTI_LAYER_IMAGE'; f.file_format = 'OPEN_EXR_MULTILAYER'; f.color_depth = '32'; vl = sc.view_layers[0]
    camera(sc, (0, -8, 1), (1.45, 0, 0)); bpy.ops.mesh.primitive_plane_add(size=20, location=(0, 0, -1)); sc.world = w = bpy.data.worlds.new('W'); w.node_tree.nodes['Background'].inputs[0].default_value = (.1, .1, .1, 1)
    bpy.ops.mesh.primitive_cube_add(size=2); o = bpy.context.object; m = bpy.data.materials.new('fire'); t = m.node_tree; v = t.nodes.new('ShaderNodeVolumePrincipled'); v.inputs['Density'].default_value = .4; v.inputs['Emission Strength'].default_value = .5; t.links.new(v.outputs[0], next(n for n in t.nodes if n.type == 'OUTPUT_MATERIAL').inputs['Volume']); [t.links.remove(l) for l in list(t.links) if l.to_socket.name == 'Surface']; o.data.materials.append(m)
    l = bpy.data.lights.new('l', 'POINT'); l.energy = 300; l.shadow_soft_size = .2; lamp = add(sc, 'l', l, (3, -2, 3)); [vl.lightgroups.add(name=n) for n in ('fire', 'lamp', 'sky')]; o.lightgroup, lamp.lightgroup, w.lightgroup = 'fire', 'lamp', 'sky'
    for n in ('diffuse', 'glossy', 'transmission'): [setattr(vl, f'use_pass_{n}_{k}', True) for k in ('direct', 'indirect', 'color')]
    vl.use_pass_emit = vl.use_pass_environment = vl.cycles.use_pass_volume_direct = vl.cycles.use_pass_volume_indirect = True; d = shot(sc, 'TAMBORA', OUT / 'volumes.exr'); g = lambda n: np.stack([d[f'{vl.name}.{n}.{c}'] for c in 'RGB'], -1); c = g('Combined')
    parts = sum((g(f'{n} Direct') + g(f'{n} Indirect')) * g(f'{n} Color') for n in ('Diffuse', 'Glossy', 'Transmission')) + g('Volume Direct') + g('Volume Indirect') + g('Emission') + g('Environment'); groups = {n: g('Combined_' + n) for n in ('fire', 'lamp', 'sky')}
    for n, v in (('light passes', parts), ('light groups', sum(groups.values()))): e = np.abs(v - c).max(); check(f'{n} add up to Combined with volumes', e < 1e-3 * c.max(), f'largest difference {e:.6f}, picture mean {c.mean():.4f}')
    check('every group has light with volumes', min(v.mean() for v in groups.values()) > 1e-3, {k: round(float(v.mean()), 4) for k, v in groups.items()})


def coverage(d, L, kind, name):
    """Share of every pixel that belongs to `name`, decoded like any Cryptomatte reader does."""
    from tambora.util import murmur3
    h = np.array([murmur3(name)], np.uint32); e = h >> 23 & 255; h = np.where((e == 0) | (e == 255), h ^ (1 << 23), h).astype(np.uint32).view(np.float32)[0]
    return sum(np.where(d[f'{L}{kind}{i:02d}.{c}'] == h, d[f'{L}{kind}{i:02d}.{w}'], 0) for i in range(2) for c, w in ('rg', 'ba'))


def compositor():
    """Blender's own Cryptomatte node must find our objects: once in the render result, once in the saved file (which needs the header fields)."""
    sc = scene(); sc.tambora.samples = 32; d = shot(sc, 'TAMBORA', OUT / 'crypto.exr'); L = sc.view_layers[0].name + '.'; g = bpy.data.node_groups.new('C', 'CompositorNodeTree'); g.interface.new_socket('Image', in_out='OUTPUT', socket_type='NodeSocketColor')
    n = g.nodes.new('CompositorNodeCryptomatteV2'); o = g.nodes.new('NodeGroupOutput'); g.links.new(n.outputs['Matte'], o.inputs[0]); sc.compositing_node_group = g; f = sc.render.image_settings; f.media_type = 'IMAGE'; f.file_format = 'OPEN_EXR'; f.color_depth = '32'; sc.render.use_compositing = True
    for source in ('RENDER', 'IMAGE'):
        n.source = source
        if source == 'RENDER': n.scene = sc
        else: im = bpy.data.images.load(str(OUT / 'crypto.exr')); im.source = 'FILE'; n.image = im
        for layer, names in (('CryptoObject', ('Suzanne', 'Metal')), ('CryptoMaterial', ('mGlass',))):
            n.layer_name = L + layer
            for name in names:
                n.matte_id = name; c = shot(sc, 'TAMBORA', OUT / 'matte.exr'); m = c[next(k for k in c if k.split('.')[-1] in ('R', 'V', 'Y'))]; want = coverage(d, L, layer, name); check(f'Cryptomatte node, {source}: {name}', want.any() and np.abs(m - want).max() < .02, f'mean {m.mean():.4f}, pass {want.mean():.4f}, largest difference {np.abs(m - want).max():.4f}')
    # The picture before the denoiser, with "Denoising Data" off: Cycles offers it whenever it denoises, and files mix it back in (Lone Monk came out white where the socket was dead)
    sc.tambora.samples = 4; vl = sc.view_layers[0]; vl.cycles.denoising_store_passes = False; q = {}
    for on in (True, False):
        sc.cycles.use_denoising = on; vl.update_render_passes(); g.nodes.remove(n); n = g.nodes.new('CompositorNodeRLayers'); there = [s.name for s in n.outputs if s.enabled]
        for name in ('Image', 'Noisy Image') if on else ('Image',): g.links.new(n.outputs[name], o.inputs[0]); c = shot(sc, 'TAMBORA', OUT / 'noisy.exr'); q[name, on] = c['G'].astype(np.float64)
        q[on] = 'Noisy Image' in there
    grain = lambda a: float(np.abs(np.diff(a, axis=1)).mean()); a, b_, c = q['Image', True], q['Noisy Image', True], q['Image', False]
    check('Noisy Image in the compositor: there as in Cycles, and the picture before the denoiser', q[True] and not q[False] and np.abs(b_ - c).max() < 1e-3 and grain(b_) > grain(a) * 1.2, (q[True], q[False], float(np.abs(b_ - c).max()), grain(b_), grain(a)))


def linking():
    """Receiver and blocker collections: an object outside the receivers looks as if the lamp were off, the others as if nothing were linked; blockers as if only they cast shadows."""
    sc = reset(); w = bpy.data.worlds.new('W'); sc.world = w; w.node_tree.nodes['Background'].inputs[0].default_value = (.05, .05, .05, 1); camera(sc, (0, -9, 6), (.95, 0, 0)); M = bpy.ops.mesh
    def put(op, name, loc, color, **kw): op(location=loc, **kw); o = bpy.context.object; o.name = name; o.data.materials.append(material('m' + name, Base_Color=(*color, 1), Roughness=.5)[0]); return o
    floor = put(M.primitive_plane_add, 'Floor', (0, 0, 0), (.6, .6, .6), size=14); a = put(M.primitive_cube_add, 'A', (-2, 0, 1), (.8, .3, .3), size=1.4); b = put(M.primitive_cube_add, 'B', (2, 0, 1), (.3, .8, .3), size=1.4); m = put(M.primitive_cube_add, 'M', (0, 2.5, 1.2), (.9, .9, .9), size=2); m.data.materials[0].node_tree.nodes['Principled BSDF'].inputs['Metallic'].default_value = 1; m.data.materials[0].node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value = .3
    src = bpy.data.collections.new('Inst'); o = bpy.data.objects.new('S', a.data); src.objects.link(o); e = bpy.data.objects.new('E', None); e.instance_type = 'COLLECTION'; e.instance_collection = src; e.location = (0, -2.2, .7); e.scale = (.5, .5, .5); sc.collection.objects.link(e)
    for n, loc, en in (('L', (-3, -3, 5), 500), ('R', (4, -3, 4), 300)): l = bpy.data.lights.new(n, 'AREA'); l.energy = en; l.size = 1; x = add(sc, n, l, loc); x.rotation_euler = (-x.location).to_track_quat('-Z', 'Y').to_euler()
    L, R = bpy.data.objects['L'], bpy.data.objects['R']; c = sc.cycles; sc.tambora.samples = 256; c.use_denoising = c.use_adaptive_sampling = False; r = sc.render; r.resolution_x, r.resolution_y = 240, 160; level = 0; f = r.image_settings; f.media_type = 'IMAGE'; f.file_format = 'OPEN_EXR'; f.color_depth = '32'; shown = []
    def coll(inc=(), exc=(), child=()):
        c = bpy.data.collections.new('C'); [c.objects.link(o) for o in (*inc, *exc)]
        for o, k in zip(c.objects, c.collection_objects): k.light_linking.link_state = 'EXCLUDE' if o in exc else 'INCLUDE'
        if child: d = bpy.data.collections.new('D'); [d.objects.link(o) for o in child]; c.children.link(d)
        return c
    vl = sc.view_layers[0]; vl.use_pass_diffuse_direct = vl.use_pass_object_index = True; f.media_type = 'MULTI_LAYER_IMAGE'; objs = [floor, a, b, o]
    for i, x in enumerate(objs): x.pass_index = i + 1
    def image(rec=None, blk=None, left=True, right=True, cast=None):
        L.light_linking.receiver_collection, L.light_linking.blocker_collection = rec, blk; L.hide_render, R.hide_render = not left, not right
        for x in (*objs, m): x.visible_shadow = cast is None or x in cast
        d = shot(sc, 'TAMBORA', OUT / 'link.exr'); n = vl.name + '.Diffuse Direct.'; shown.append(np.stack([d[f'{vl.name}.Combined.{i}'] for i in 'RGB'], -1)); return d[n + 'G'], next(d[q] for q in d if 'Object Index' in q)
    off, ids = image(); right, _ = image(left=False); inner = lambda p: np.all([np.roll(p, (i, j), (0, 1)) for i in (-2, 0, 2) for j in (-2, 0, 2)], 0); pure = [inner(np.abs(ids - i - 1) < .01) for i in range(4)]  # the index is one sample: edge pixels also contain the neighbour
    def same(name, got, want): e = [abs(got[p].mean() - w[p].mean()) / off[p].mean() for p, w in zip(pure, want)]; check(f'light linking: {name}', max(e) < .015 and min(p.sum() for p in pure) > 50, f'difference on floor, A, B, instance: {np.round(e, 4)}')
    for name, c, lit in (('receivers include', coll([a, floor]), (1, 1, 0, 0)), ('receivers exclude', coll(exc=[floor, e]), (0, 1, 1, 0)), ('nested', coll(child=[b, m]), (0, 0, 1, 0)), ('empty', coll(), (1, 1, 1, 1))): same(name, image(c)[0], [off if v else right for v in lit])
    for name, c, cast in (('blockers include', coll([b]), [b]), ('blockers exclude', coll(exc=[a]), [floor, b, o, m])): same(name, image(None, c, right=False)[0], [image(right=False, cast=cast)[0]] * 4)
    import OpenImageIO as oiio
    im = np.concatenate([np.concatenate(shown[i:i + 2], 1) for i in range(0, 10, 2)], 0); im = np.clip(im / np.percentile(im, 99), 0, 1) ** (1 / 2.2); o = oiio.ImageBuf(oiio.ImageSpec(im.shape[1], im.shape[0], 3, 'uint8')); o.set_pixels(o.roi, np.ascontiguousarray(im.astype(np.float32))); o.write(str(OUT / 'linking.png'))


def vectors():
    """The Vector pass of things that bend: moved by their points (geometry nodes) they must give what they give moved as objects, and what Cycles gives."""
    X = lambda f: .03 * f * f; KINDS = 'mesh', 'displaced', 'hair', 'points'
    def build(by):
        sc = reset(); camera(sc, (0, -11, 1.3), (np.pi / 2, 0, 0)); vl = sc.view_layers[0]; vl.use_pass_vector = vl.use_pass_object_index = True; r = sc.render; r.resolution_x, r.resolution_y = 320, 200; f = r.image_settings; f.media_type = 'MULTI_LAYER_IMAGE'; f.color_depth = '32'; sc.cycles.use_denoising = sc.cycles.use_adaptive_sampling = False; sc.cycles.samples = sc.tambora.samples = 64
        for i, kind in enumerate(KINDS):
            t = bpy.data.node_groups.new(kind, 'GeometryNodeTree'); t.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry'); t.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry'); N = lambda k, **kw: (n := t.nodes.new(k), [setattr(n, a, v) for a, v in kw.items()])[0]; L = lambda a, b: t.links.new(a, b)
            g = N('GeometryNodeMeshGrid'); g.inputs[0].default_value = g.inputs[1].default_value = 1.2; g.inputs[2].default_value = g.inputs[3].default_value = 24 if kind != 'hair' else 12; geo = g.outputs[0]
            if kind == 'hair': c = N('GeometryNodeCurvePrimitiveLine'); c.inputs[1].default_value = (0, 0, 1); q = N('GeometryNodeInstanceOnPoints'); L(geo, q.inputs[0]); L(c.outputs[0], q.inputs['Instance']); u = N('GeometryNodeRealizeInstances'); L(q.outputs[0], u.inputs[0]); s = N('GeometryNodeResampleCurve'); L(u.outputs[0], s.inputs[0]); rad = N('GeometryNodeSetCurveRadius'); L(s.outputs[0], rad.inputs[0]); rad.inputs['Radius'].default_value = .04; geo = rad.outputs[0]
            elif kind == 'points': q = N('GeometryNodeMeshToPoints'); L(geo, q.inputs[0]); q.inputs['Radius'].default_value = .05; geo = q.outputs[0]
            if by == 'points': # the offset follows the frame; from frame 8 on everything stands still
                tm = N('GeometryNodeInputSceneTime'); lo = N('ShaderNodeMath', operation='MINIMUM'); lo.inputs[1].default_value = 8; L(tm.outputs['Frame'], lo.inputs[0]); sq = N('ShaderNodeMath', operation='MULTIPLY'); L(lo.outputs[0], sq.inputs[0]); L(lo.outputs[0], sq.inputs[1]); k = N('ShaderNodeMath', operation='MULTIPLY'); L(sq.outputs[0], k.inputs[0]); k.inputs[1].default_value = .03
                v = N('ShaderNodeCombineXYZ'); L(k.outputs[0], v.inputs[0]); sp = N('GeometryNodeSetPosition'); L(geo, sp.inputs[0]); L(v.outputs[0], sp.inputs['Offset']); geo = sp.outputs[0]
            m = material('v' + kind)[0]
            if kind == 'displaced': m.displacement_method = 'DISPLACEMENT'; d = m.node_tree.nodes.new('ShaderNodeDisplacement'); d.inputs['Height'].default_value = 1.; d.inputs['Midlevel'].default_value = 0; d.inputs['Scale'].default_value = .3; m.node_tree.links.new(d.outputs[0], next(n for n in m.node_tree.nodes if n.type == 'OUTPUT_MATERIAL').inputs['Displacement'])
            sm = N('GeometryNodeSetMaterial'); L(geo, sm.inputs[0]); sm.inputs['Material'].default_value = m; L(sm.outputs[0], N('NodeGroupOutput').inputs[0])
            o = bpy.data.objects.new(kind, (bpy.data.hair_curves if kind == 'hair' else bpy.data.meshes).new(kind)); sc.collection.objects.link(o); o.data.materials.append(m); o.modifiers.new('n', 'NODES').node_group = t; o.pass_index = i + 1; o.location = (-3.6, 0, (-.6, .5, 1.3, 2.75)[i]); o.rotation_euler = (.5, 0, 0)
            if by == 'object':
                for q in range(0, 12): o.location.x = -3.6 + X(min(q, 8)); o.keyframe_insert('location', index=0, frame=q)
        return sc
    def look(sc, engine, name): d = shot(sc, engine, OUT / f'{name}.exr'); L = sc.view_layers[0].name + '.'; return np.stack([d[f'{L}Vector.{i}'] for i in 'XYZW'], -1), next(d[k] for k in d if k.startswith(L + 'Object Index'))
    inner = lambda p: np.all([np.roll(p, (i, j), (0, 1)) for i in (-1, 0, 1) for j in (-1, 0, 1)], 0); got = {}
    for by in ('object', 'points'):
        sc = build(by); sc.render.use_persistent_data = True
        for f in (6, 7, 8, 9, 10): sc.frame_set(f); got[by, f] = look(sc, 'TAMBORA', f'vec_{by}_{f}')
        if by == 'points': sc.frame_set(6); cyc = look(sc, 'CYCLES', 'vec_cycles')
    for f in (6, 7, 8, 9, 10):
        (a, ia), (b, ib) = got['object', f], got['points', f]
        for i, kind in enumerate(KINDS):
            on = (np.abs(ia - i - 1) < .01) & (np.abs(ib - i - 1) < .01); on = on if kind in ('hair', 'points') else inner(on); size = np.abs(a[on]).max() if on.any() else 0; e = np.abs(a - b)[on].max(-1) if on.any() else np.full(1, np.inf); check(f'Vector of {kind} moved by its points, frame {f}', on.sum() > 100 and np.percentile(e, 95) < .03 * max(size, 1) and (size > 5) == (f < 9), f'{on.sum()} pixels, difference {np.percentile(e, 95):.3f} of {size:.2f}')
    (a, ia), (b, ib) = cyc, got['points', 6]
    for i, kind in enumerate(KINDS):
        on = (np.abs(ia - i - 1) < .01) & (np.abs(ib - i - 1) < .01); on = on if kind in ('hair', 'points') else inner(on); e = np.abs(a - b)[on].max(-1) if on.any() else np.full(1, np.inf); check(f'Vector of {kind} as in Cycles', on.sum() > 100 and np.percentile(e, 90) < .5, f'{on.sum()} pixels, difference {np.percentile(e, 90):.3f} of {np.abs(a[on]).max() if on.any() else 0:.2f}')


run(*[f for f in (passes, vectors, volumes, compositor, linking) if not sys.argv[-1].startswith('only=') or sys.argv[-1] == 'only=' + f.__name__])
