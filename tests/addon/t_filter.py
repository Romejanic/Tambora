"""Pixel filter: the response to a straight edge, against the definition of the filter. A white half plane on black, slightly tilted, scans the edge through every sub-pixel position."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
tambora.register()


def edge(sc, engine):
    """-> brightness over the signed distance from the edge in pixels, in bins of 0.1, and the number of pixels in each."""
    d = shot(sc, engine, OUT / 'filter.exr'); v = d[next(k for k in d if k.split('.')[-1] == 'R')]; H, W = v.shape
    y, x = np.mgrid[:H, :W]; s = ((x + .5 - W / 2) * np.cos(.1) + (H / 2 - y - .5) * np.sin(.1)).ravel(); v = v.ravel() / np.median(v[v > v.max() * .9]); i = np.digitize(s, BINS)
    return np.array([v[i == k].mean() for k in range(1, len(BINS))])


BINS = np.arange(-4, 4.01, .1)


def expected(kind, width):
    """The same curve from the definition: the filter of Cycles (Gaussian cut at 3 x width, Blackman-Harris at 2 x width) is separable, the edge is tilted by 0.1 rad."""
    g = lambda w: (np.arange(-400, 400) + .5) * .01; x = g(0); sup = width * {'BOX': 1, 'GAUSSIAN': 3, 'BLACKMAN_HARRIS': 2}[kind]; u = 2 * np.pi * (x / sup + .5); inside = np.abs(x) < sup / 2
    f = np.where(inside, {'BOX': np.ones_like(x), 'GAUSSIAN': np.exp(-2 * (6 * x / sup) ** 2), 'BLACKMAN_HARRIS': .35875 - .48829 * np.cos(u) + .14128 * np.cos(2 * u) - .01168 * np.cos(3 * u)}[kind], 0); f /= f.sum()
    p = (x[:, None] * np.cos(.1) + x[None] * np.sin(.1)).ravel(); h, _ = np.histogram(p, np.arange(-6, 6.001, .01), weights=(f[:, None] * f[None]).ravel()); c = np.cumsum(h); at = np.arange(-6, 6.001, .01)[1:]
    return np.array([np.interp(np.linspace(a, a + .1, 11), at, c).mean() for a in BINS[:-1]])


def filters():
    sc = reset(); w = bpy.data.worlds.new('W'); sc.world = w; w.node_tree.nodes['Background'].inputs[0].default_value = (0, 0, 0, 1); c = camera(sc, (0, 0, 10), (0, 0, 0)); c.data.type = 'ORTHO'; c.data.ortho_scale = 2
    m = bpy.data.materials.new('e'); t = m.node_tree; t.nodes.clear(); e = t.nodes.new('ShaderNodeEmission'); o = t.nodes.new('ShaderNodeOutputMaterial'); t.links.new(e.outputs[0], o.inputs[0])
    bpy.ops.mesh.primitive_plane_add(size=20, location=(10 * np.cos(.1), 10 * np.sin(.1), 0), rotation=(0, 0, .1)); bpy.context.object.data.materials.append(m)
    r = sc.render; r.resolution_x = r.resolution_y = 64; f = r.image_settings; f.media_type = 'IMAGE'; f.file_format = 'OPEN_EXR'; f.color_depth = '32'; sc.tambora.samples = 1024; sc.cycles.use_denoising = False
    cases = ('BLACKMAN_HARRIS', 1.5), ('BLACKMAN_HARRIS', 3.), ('GAUSSIAN', 1.5), ('BOX', 1.)
    for k in cases: sc.cycles.pixel_filter_type, sc.cycles.filter_width = k; e = np.abs(edge(sc, 'TAMBORA') - expected(*k)).max(); check(f'pixel filter {k[0]} {k[1]}', e < .01, f'largest distance from the analytic edge {e:.4f}')


run(filters)
