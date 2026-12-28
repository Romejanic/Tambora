"""Quality (FULL) against the reference tier: lamps with nodes, and the features the resampled route gets from several passes (real library).
Speed (HYBRID) and Ultra Speed (ULTRA): their samples, and a mirror and a rough ball as bright as in the reference."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
tambora.register()


def world(sc, v=0.0): w = sc.world = bpy.data.worlds.new('W'); w.use_nodes = True; n = next(n for n in w.node_tree.nodes if n.type == 'BACKGROUND'); n.inputs[0].default_value = (v, v, v, 1); return w

def scene(sss=False):
    sc = reset(); camera(sc); world(sc, .05); bpy.ops.mesh.primitive_plane_add(size=20); floor = bpy.context.object; bpy.ops.mesh.primitive_uv_sphere_add(radius=1.5, location=(0, 0, 1.5)); ball = bpy.context.object
    if sss: m = bpy.data.materials.new('S'); m.use_nodes = True; p = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'); p.inputs['Subsurface Weight'].default_value = 1; p.inputs['Subsurface Scale'].default_value = 1; ball.data.materials.append(m)
    l = bpy.data.lights.new('L', 'AREA'); l.energy = 800; l.size = 2; add(sc, 'L', l, (0, 0, 8)); l.use_nodes = True; e = next(n for n in l.node_tree.nodes if n.type == 'EMISSION'); e.inputs['Strength'].default_value = 2.5
    return sc, floor, ball, sc.view_layers[0]

def both(sc, name, samples=32):
    r = {}; sc.tambora.samples = samples; sc.tambora.denoiser = 'NONE'; f = sc.render.image_settings; f.media_type = 'MULTI_LAYER_IMAGE'; f.file_format = 'OPEN_EXR_MULTILAYER'; f.color_depth = '32'; sc.cycles.use_adaptive_sampling = False
    for t in ('FULL', 'ACCUMULATE'): sc.tambora.tier = t; r[t] = shot(sc, 'TAMBORA', OUT / f'tier_{name}_{t}.exr')
    return r['FULL'], r['ACCUMULATE']

def pick(d, what): k = [n for n in d if what in n]; assert k, (what, sorted(d)); return np.stack([d[n] for n in sorted(k)])

def tiles(x): h, w = x.shape[-2] // 8 * 8, x.shape[-1] // 8 * 8; return x[..., :h, :w].reshape(*x.shape[:-2], h // 8, 8, w // 8, 8).mean((-3, -1))

def alike(name, f, a, what, tol=.03, spot=.12):
    """Mean within `tol`, every 8 x 8 tile within `spot` of its own brightness, or of the picture's mean if that is more."""
    x, y = pick(f, what), pick(a, what); m = np.abs(y).mean(); q = x.mean() / y.mean(); t, u = tiles(x), tiles(y); d = (np.abs(t - u) / np.maximum(np.abs(u), m)).max()
    check(f'Full and the reference agree: {name}', m > 1e-4 and abs(q - 1) < tol and d < spot, f'ratio of means {q:.4f}, worst tile {d:.3f}')

def lamp_nodes(): alike('a lamp with nodes', *both(scene()[0], 'lamp', 256), 'Combined')

def catcher():
    sc, floor, _, vl = scene(); floor.is_shadow_catcher = True; sc.render.film_transparent = True; vl.cycles.use_pass_shadow_catcher = True; f, a = both(sc, 'catcher', 256)
    alike('shadow on a catcher, alpha', f, a, 'Combined.A'); alike('picture over a catcher', f, a, 'Combined'); alike('the Shadow Catcher pass', f, a, 'Shadow Catcher')

def groups():
    sc, _, ball, vl = scene(); s2 = bpy.data.lights.new('P', 'POINT'); s2.energy = 300; s2.color = (1, .3, .1); o2 = add(sc, 'P', s2, (-4, -3, 2)); bpy.ops.mesh.primitive_plane_add(size=1, location=(3, 0, 3)); e = bpy.context.object
    m = bpy.data.materials.new('E'); m.use_nodes = True; p = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'); p.inputs['Emission Color'].default_value = (.2, .4, 1, 1); p.inputs['Emission Strength'].default_value = 20; e.data.materials.append(m)
    names = ('Key', 'Side', 'Mesh', 'Sky'); [vl.lightgroups.add(name=n) for n in names]; bpy.data.objects['L'].lightgroup, o2.lightgroup, e.lightgroup, sc.world.lightgroup = names; f, a = both(sc, 'groups', 1024)
    for n in names: alike(f'light group {n}', f, a, f'Combined_{n}', spot=.4 if n == 'Mesh' else .12)  # a small emitter: the tiles still carry noise
    rgb = lambda d, w: np.stack([next(v for k, v in d.items() if f'{w}.{c}' in k) for c in 'RGB']); t, c = sum(rgb(f, f'Combined_{n}') for n in names), rgb(f, 'Combined'); check('the light groups of Full add up to its picture', np.abs(t - c).max() < .02 * c.mean() + .01 * c.max(), f'largest difference {np.abs(t - c).max():.4f}, mean {c.mean():.4f}')

def subsurface(): alike('subsurface scattering', *both(scene(sss=True)[0], 'sss', 256), 'Combined')

def passes(): sc, _, _, vl = scene(); vl.use_pass_ambient_occlusion = vl.use_pass_normal = True; f, a = both(sc, 'passes', 256); alike('Ambient Occlusion pass', f, a, 'Ambient Occlusion'); alike('Normal pass', f, a, 'Normal')

def linking():
    sc, floor, ball, _ = scene(); c = bpy.data.collections.new('Only'); c.objects.link(floor); bpy.data.objects['L'].light_linking.receiver_collection = c; f, a = both(sc, 'linking', 256); alike('light linking', f, a, 'Combined')
    d = bpy.data.collections.new('Blockers'); d.objects.link(floor); bpy.data.objects['L'].light_linking.blocker_collection = d; f, a = both(sc, 'blockers', 256); alike('shadow linking', f, a, 'Combined')


def faster():
    from tambora import engine
    from tambora.properties import build
    sc, _, ball, vl = scene(); T = sc.tambora; m = bpy.data.materials.new('M'); m.use_nodes = True; p = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'); p.inputs['Metallic'].default_value = 1; p.inputs['Roughness'].default_value = .02; ball.data.materials.append(m)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=(2.6, 0, 1)); f, a = both(sc, 'mirror', 256); T.denoiser = 'NONE'
    T.tier = 'HYBRID'; alike('Speed at 256 samples, mirror ball', shot(sc, 'TAMBORA', OUT / 'tier_mirror_HYBRID.exr'), a, 'Combined'); T.denoiser = 'AUTO'; T.samples = 0; names = {i.identifier: i.name for i in T.bl_rna.properties['tier'].enum_items}
    check('the tiers are called Quality, Speed and Ultra Speed', [names[k] for k in ('FULL', 'HYBRID', 'ULTRA')] == ['Quality', 'Speed', 'Ultra Speed'], names)
    for t, n in (('FULL', 32), ('HYBRID', 8), ('ULTRA', 4)):
        T.tier = t; x = shot(sc, 'TAMBORA', OUT / f'tier_default_{t}.exr'); check(f'{names[t]} takes {n} samples', engine.last['samples'] == n, engine.last['samples']); u, v = pick(x, 'Combined'), pick(a, 'Combined'); q = u.mean() / v.mean(); check(f'{names[t]} as set up: as bright as the reference', abs(q - 1) < .03 and np.isfinite(u).all(), f'ratio of means {q:.4f}')
    T.tier = T.preview_tier = 'ULTRA'; T.denoiser = 'NONE'; s = build(sc, vl, 64, 64); check('Ultra Speed without a denoiser stays a final render', s.samples == 8 and s.denoiser == 0, (s.samples, s.denoiser))
    s = build(sc, vl, 64, 64, viewport=True); check('Ultra Speed in the viewport: tier 1, light at half resolution', s.tier == 1 and s.flags >> 29 & 1, (s.tier, hex(s.flags))); T.preview_tier = 'HYBRID'; check('Speed in the viewport keeps full resolution light', not build(sc, vl, 64, 64, viewport=True).flags >> 29 & 1)


run(faster, lamp_nodes, subsurface, catcher, groups, passes, linking)
