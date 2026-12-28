"""Lights and world. Units follow docs/INTERFACES.md: energies are passed unchanged, colour carries temperature and exposure."""
from .. import binding as B
from ..util import NONE, affine, get

# gpu::LIGHT_* (shaders/shared/types.h)
CAST_SHADOW, MIS, SOFT_FALLOFF, CAUSTICS, SQUARE_SPOT, PORTAL = 1, 4, 8, 16, 32, 256
TYPES = {'POINT': 0, 'SPOT': 1, 'SUN': 4}
MIN_RADIUS = 0.0


def color(li):
    c = li.color; t = li.temperature_color if li.use_temperature else (1, 1, 1); e = 2.0 ** li.exposure
    return [c[k] * t[k] * e for k in range(3)]


def light(li, matrix, mask, light_group, program, warn, who):
    """A light portal is no lamp: the engine aims samples of the sky at it."""
    cl = getattr(li, 'cycles', None); r = B.tbLight(); r.matrix[:] = matrix; t = li.type
    r.color[:] = color(li); r.power = li.energy; r.normalize = int(li.normalize); r.flags = CAST_SHADOW * bool(li.use_shadow) | MIS * bool(get(cl, 'use_multiple_importance_sampling', True)) | CAUSTICS * bool(get(cl, 'is_caustics_light', False))
    if t == 'AREA':
        round_ = li.shape in ('DISK', 'ELLIPSE'); r.type = 3 if round_ else 2; r.sizeX = li.size; r.sizeY = li.size_y if li.shape in ('RECTANGLE', 'ELLIPSE') else li.size; r.spread = li.spread
    else:
        r.type = TYPES[t]
        if t == 'SUN': r.angle = li.angle
        else: r.radius = li.shadow_soft_size; r.flags |= SOFT_FALLOFF * bool(li.use_soft_falloff)
        if t == 'SPOT': r.spotSize, r.spotBlend = li.spot_size, li.spot_blend; r.flags |= SQUARE_SPOT * bool(li.use_square)
    r.mask, r.lightGroup, r.material, r.maxBounces = mask, light_group, program, get(cl, 'max_bounces', 1024)
    if t == 'AREA' and get(cl, 'is_portal', False): r.flags, r.power, r.material = PORTAL, 0.0, NONE
    r.factors[:] = li.diffuse_factor, li.specular_factor, li.transmission_factor, li.volume_factor
    return r


def world(w, program, hidden, warn, constant=None, light_group=NONE):
    """constant: radiance of a node tree without variation (black when it emits nothing); the program then only matters for its volume."""
    d = B.make('tbWorldDesc', material=program, strength=1.0, flags=hidden, lightGroup=light_group); d.color[:] = tuple(w.color) if w is not None and program == NONE else (0, 0, 0) if w is None else (1, 1, 1)
    if constant is not None: d.color[:] = constant[:3]
    cw = getattr(w, 'cycles', None)
    if get(cw, 'sampling_method', 'AUTOMATIC') == 'MANUAL': d.mapResolution = get(cw, 'sample_map_resolution', 0)
    if w is not None and get(w, 'light_settings.use_ambient_occlusion', False): warn.add('World ambient occlusion add mode is not supported')
    return d
