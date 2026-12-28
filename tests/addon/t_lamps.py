"""Lamps with node programs: Light Falloff and colour by direction against the geometry of lamp and floor; lamp choice under a clamp."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
tambora.register()


def scene():
    sc = reset(); sc.tambora.samples = 256; sc.cycles.use_denoising = sc.cycles.use_adaptive_sampling = False; sc.world = bpy.data.worlds.new('W'); sc.world.node_tree.nodes['Background'].inputs[0].default_value = (0, 0, 0, 1); camera(sc, (0, 0, 12), (0, 0, 0)); bpy.ops.mesh.primitive_plane_add(size=20)
    r = sc.render; r.resolution_x, r.resolution_y = 96, 64; f = r.image_settings; f.media_type = 'IMAGE'; f.file_format = 'OPEN_EXR'; f.color_depth = '32'; return sc


def lamp(sc, kind, at, energy, output=None, smooth=0., strength=1., gradient=False):
    l = bpy.data.lights.new('l', kind); l.energy = energy
    if kind == 'AREA': l.size = 1
    else: l.shadow_soft_size = .2
    if output or gradient:
        l.use_nodes = True; t = l.node_tree; e = next(n for n in t.nodes if n.type == 'EMISSION')
        if output: n = t.nodes.new('ShaderNodeLightFalloff'); n.inputs['Strength'].default_value = strength; n.inputs['Smooth'].default_value = smooth; t.links.new(n.outputs[output], e.inputs['Strength'])
        if gradient: g = t.nodes.new('ShaderNodeNewGeometry'); a = t.nodes.new('ShaderNodeVectorMath'); a.operation = 'ABSOLUTE'; t.links.new(g.outputs['Incoming'], a.inputs[0]); t.links.new(a.outputs[0], e.inputs['Color'])
    return add(sc, 'l', l, at)


def image(sc, engine): d = shot(sc, engine, OUT / 'lamp.exr'); return np.stack([d[next(k for k in d if k.split('.')[-1] == c)] for c in 'RGB'], -1)
def blocks(a): H, W = a.shape[0] // 8 * 8, a.shape[1] // 8 * 8; return a[:H, :W].reshape(H // 8, 8, W // 8, 8, 3).mean((1, 3))


def programs():
    """Each program against the same lamp without nodes: the quotient is the node value, averaged over the lamp as the floor sees it."""
    sc = scene(); cam = sc.camera; W, H = 96, 64; t = np.tan(cam.data.angle / 2); x, y = np.meshgrid((np.arange(W) + .5) / W * 2 - 1, (1 - (np.arange(H) + .5) / H * 2) * H / W); floor = np.stack([x * 12 * t, y * 12 * t, np.zeros_like(x)], -1)
    q = (np.arange(16) + .5) / 16 - .5; u, v = (a.ravel() for a in np.meshgrid(q, q))
    for kind in ('POINT', 'AREA', 'SPOT'):
        at = np.stack([u, v, np.full_like(u, 3)], -1) if kind == 'AREA' else np.array([[0, 0, 3.]]); d = floor[..., None, :] - at; l = np.linalg.norm(d, axis=-1); w = (3 / l) ** 2 / l ** 2; w /= w.sum(-1, keepdims=True); got = {}
        cases = {'plain': (None, 0, False), 'quadratic': ('Quadratic', 0., False), 'linear': ('Linear', 0., False), 'constant': ('Constant', 0., False), 'smooth': ('Quadratic', 4., False), 'colour by direction': (None, 0, True)}
        want = {'quadratic': 1 + 0 * l, 'linear': l, 'constant': l * l, 'smooth': l * l / (4 + l * l)}; want = {k: (f * w).sum(-1)[..., None].repeat(3, -1) for k, f in want.items()}; want['colour by direction'] = (np.abs(d) / l[..., None] * w[..., None]).sum(-2)
        for n, (o, sm, g) in cases.items():
            for x in [x for x in sc.objects if x.type == 'LIGHT']: bpy.data.objects.remove(x)
            lamp(sc, kind, (0, 0, 3), 100, o, sm, gradient=g); got[n] = image(sc, 'TAMBORA')
        base = blocks(got['plain']); lit = base[..., 1] > .2 * base[..., 1].max()
        for n, f in want.items(): e = np.abs(blocks(got[n]) - blocks(f * got['plain']))[lit] / base[lit]; check(f'{kind.lower()} lamp, nodes: {n}', e.max() < .025 * f.max(), f'largest error {e.max():.4f} of {f.max():.3f}, {lit.sum()} blocks')


def choice():
    """A lamp of 1 W multiplied by 600 in its nodes among lamps without nodes must be picked by its real brightness: otherwise its samples are rare and huge, and a clamp eats its light (Classroom)."""
    sc = scene(); lamp(sc, 'AREA', (-3, 0, 2), 1, 'Quadratic', 0., 600.); out = []
    for i in range(6): lamp(sc, 'POINT', (3, i - 3, 2), 60)
    for c in (0., 30.): sc.cycles.sample_clamp_direct = c; out.append(blocks(image(sc, 'TAMBORA'))[:, :4])
    a, b = out; check('lamps are chosen by the brightness of their nodes', abs(b.mean() / a.mean() - 1) < .01, f'mean {b.mean():.4f} with a clamp far above the picture, {a.mean():.4f} without')


run(programs, choice)
