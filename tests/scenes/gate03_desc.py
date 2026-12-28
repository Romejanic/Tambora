"""Gate 3 scene, described once. Used by the .blend builder (inside Blender) and by the standalone renderer."""
import math, numpy as np
def T(x=0, y=0, z=0, s=1., rx=0, ry=0, rz=0):
    s = np.broadcast_to(s, 3); M = np.eye(4); c, d = math.cos, math.sin; rx, ry, rz = map(math.radians, (rx, ry, rz))
    M[:3, :3] = np.array([[c(rz), -d(rz), 0], [d(rz), c(rz), 0], [0, 0, 1]]) @ np.array([[c(ry), 0, d(ry)], [0, 1, 0], [-d(ry), 0, c(ry)]]) @ np.array([[1, 0, 0], [0, c(rx), -d(rx)], [0, d(rx), c(rx)]]) @ np.diag(s); M[:3, 3] = (x, y, z); return M
def sphere(n=24):
    """UV sphere with shared vertices, poles as triangles."""
    v = [(0, 0, 1)] + [(math.sin(a) * math.cos(b), math.sin(a) * math.sin(b), math.cos(a)) for a in (math.pi * i / n for i in range(1, n)) for b in (math.pi * j / n for j in range(2 * n))] + [(0, 0, -1)]; m = 2 * n; at = lambda i, j: 1 + (i - 1) * m + j % m; f = []
    for j in range(m):
        f += [(0, at(1, j), at(1, j + 1)), (len(v) - 1, at(n - 1, j + 1), at(n - 1, j))]
        for i in range(1, n - 1): f += [(at(i, j), at(i + 1, j), at(i + 1, j + 1)), (at(i, j), at(i + 1, j + 1), at(i, j + 1))]
    return np.array(v, np.float32), np.array(f, np.int32)
def plane(s): return np.array([[-s, -s, 0], [s, -s, 0], [s, s, 0], [-s, s, 0]], np.float32), np.array([[0, 1, 2], [0, 2, 3]], np.int32)
def cube():
    v = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], np.float32); q = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]; return v, np.array([t for a, b, c, d in q for t in ((a, b, c), (a, c, d))], np.int32)
W, H = 480, 320
MESHES = dict(floor=(plane(12), False), ball=(sphere(), True), cube=(cube(), False)) # (geometry, smooth)
MATERIALS = dict(floor=dict(base=(.4, .4, .42), roughness=.5), red=dict(base=(.8, .1, .08), roughness=.35), gold=dict(base=(.9, .6, .25), metallic=1, roughness=.2), glass=dict(base=(1, 1, 1), transmission=1, roughness=0), glow=dict(base=(0, 0, 0), emission=(1, .5, .2), emission_strength=6), half=dict(base=(.1, .3, .8), roughness=.6, alpha=.5))
OBJECTS = [('floor', 'floor', T()), ('ball', 'red', T(-2.4, 0, 1)), ('ball', 'gold', T(0, .8, 1)), ('ball', 'glass', T(2.3, -.4, 1)), ('cube', 'glow', T(-.9, -2, .3, .3, rz=25)), ('cube', 'half', T(.9, -2.1, .55, (.5, .3, .55), rz=-20)), ('cube', 'red', T(4.3, 2, .8, .8, rz=40))]
LIGHTS = [('rect', dict(M=T(-4, -4, 6, rx=35, ry=-32), power=500., size=(2., 1.)), ), ('point', dict(M=T(4, -4, 4), power=200., radius=.3, color=(1, .8, .6)), ), ('spot', dict(M=T(0, 5, 6, rx=-35), power=600., radius=.1, spot=(.9, .3)), ), ('sun', dict(M=T(0, 0, 5, rx=40, ry=20), power=.8, angle=.05), )]
WORLD = (.25, .33, .5)
EYE, AT, FOV = (.6, -8.4, 4.2), (.3, 0, .7), 40.
SETTINGS = dict(aoDistance=3., aoFactor=1., maxBounces=12, diffuseBounces=4, glossyBounces=4, transmissionBounces=12, transparentBounces=8, clampIndirect=10., filterGlossy=1., filterWidth=1.5, glassShadows=1) # glassShadows: the add-on's default (tinted shadows), so that both sides render the same
