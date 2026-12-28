"""Tables that material programs carry along: sky models, IES profiles, CIE curves. numpy only, no bpy.

Ported to Python from Blender 5.3 (see docs/THIRD_PARTY.md): intern/sky/source/{sky_single_scattering,sky_hosek}.cpp (Apache-2.0, BSD-3-Clause
Copyright 2012-2013 Lukas Hosek and Alexander Wilkie), sky_multiple_scattering.cpp (MIT, Copyright 2022 Fernando Garcia Linan, 2025 Blender Authors),
intern/cycles/scene/shader_nodes.cpp and util/ies.cpp (Apache-2.0, Copyright Blender Foundation). Vectorised; the table is 256 x 128 instead of a texture."""
import os, re
import numpy as np

PI = np.pi
F32 = np.float32
_data = None


def data():
    global _data
    if _data is None:
        with np.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'vm_data.npz')) as z: _data = {k: z[k] for k in z.files}
    return _data


def words(*parts):
    """Concatenates ints (as uint32) and float arrays (as bits) into one word array."""
    return np.concatenate([np.array([p], np.uint32) if isinstance(p, (int, np.integer)) else np.asarray(p, F32).reshape(-1).view(np.uint32) for p in parts])


def cie_table(): return words(data()['cie'])


# --- sky: analytic models ---------------------------------------------------------------------------------------------
def _perez(l, th, g): return (1 + l[0] * np.exp(l[1] / np.cos(th))) * (1 + l[2] * np.exp(l[3] * g) + l[4] * np.cos(g) ** 2)

def sky_preetham(d, T):
    d = np.asarray(d, float); d = d / max(np.linalg.norm(d), 1e-20); th, phi = np.arccos(np.clip(d[2], -1, 1)), np.arctan2(d[0], d[1])
    chi = (4 / 9 - T / 120) * (PI - 2 * th); v3 = np.array([th ** 3, th ** 2, th, 1])
    Y = ((4.0453 * T - 4.9710) * np.tan(chi) - .2155 * T + 2.4192) * .06
    x = v3 @ [.00166, -.00375, .00209, 0] * T * T + v3 @ [-.02903, .06377, -.03202, .00394] * T + v3 @ [.11693, -.21196, .06052, .25886]
    y = v3 @ [.00275, -.00610, .00317, 0] * T * T + v3 @ [-.04214, .08970, -.04153, .00516] * T + v3 @ [.15346, -.26756, .06670, .26688]
    c = [np.array(k) @ [T, 1] for k in (((.1787, -1.4630), (-.3554, .4275), (-.0227, 5.3251), (.1206, -2.5771), (-.0670, .3703)),
                                        ((-.0193, -.2592), (-.0665, .0008), (-.0004, .2125), (-.0641, -.8989), (-.0033, .0452)),
                                        ((-.0167, -.2608), (-.0950, .0092), (-.0079, .2102), (-.0441, -1.6537), (-.0109, .0529)))]
    r = [v / _perez(k, 0, th) for v, k in zip((Y, x, y), c)]
    return words(0, [phi, th, *r], *[np.pad(k, (0, 4)) for k in c])

def sky_hosek(d, T, albedo):
    d = np.asarray(d, float); d = d / max(np.linalg.norm(d), 1e-20); th, phi = np.clip(np.arccos(np.clip(d[2], -1, 1)), 0, PI / 2), np.arctan2(d[0], d[1])
    T = min(max(T, 1.0), 10.0); it = int(T); tr = T - it; e = ((PI / 2 - th) / (PI / 2)) ** (1 / 3)  # the data starts at turbidity 1
    b = np.array([1, 5, 10, 10, 5, 1]) * (1 - e) ** np.arange(5, -1, -1) * e ** np.arange(6); D = data(); w = {}
    for a, wa in ((0, 1 - albedo), (1, albedo)):
        w[a, it - 1] = wa * (1 - tr)
        if it < 10: w[a, it] = wa * tr
    cfg = sum(k * np.einsum('e,cek->ck', b, D['hosek'][:, a, t].astype(float)) for (a, t), k in w.items()); rad = sum(k * D['hosek_rad'][:, a, t].astype(float) @ b for (a, t), k in w.items())
    return words(1, [phi, th, *rad], cfg)


# --- sky: atmosphere, single scattering -------------------------------------------------------------------------------
_IRR = np.array([1.457568, 1.565963, 1.651484, 1.714962, 1.757980, 1.782564, 1.790951, 1.785416, 1.768156, 1.741221, 1.706471, 1.665561, 1.619934, 1.570836, 1.519323, 1.466285, 1.412459, 1.358450, 1.304749, 1.251750, 1.199760])
_RAY = np.array([5.424820e-05, 4.418550e-05, 3.635152e-05, 3.017929e-05, 2.526320e-05, 2.130859e-05, 1.809838e-05, 1.547057e-05, 1.330285e-05, 1.150185e-05, 9.995574e-06, 8.727980e-06, 7.655137e-06, 6.742172e-06, 5.961341e-06, 5.290346e-06, 4.711157e-06, 4.209105e-06, 3.772184e-06, 3.390513e-06, 3.055915e-06])
_OZO = np.array([3.251268e-09, 5.853954e-09, 1.977191e-08, 7.309569e-08, 2.008456e-07, 4.038396e-07, 6.355134e-07, 9.670704e-07, 1.547974e-06, 2.090386e-06, 2.461281e-06, 2.735513e-06, 2.151259e-06, 1.590518e-06, 1.123562e-06, 7.352755e-07, 4.645013e-07, 3.309608e-07, 2.251261e-07, 1.487913e-07, 1.682862e-07])
_CMF = np.array([[.001368, .000039, .00645], [.01431, .000396, .06785], [.13438, .004, .6456], [.34828, .023, 1.74706], [.2908, .06, 1.6692], [.09564, .13902, .81295], [.0049, .323, .272], [.06327, .71, .07825], [.2904, .954, .0203], [.5945, .995, .0039], [.9163, .87, .00165],
                 [1.0622, .631, .0008], [.85445, .381, .00019], [.4479, .175, .00002], [.1649, .061, 0], [.04677, .017, 0], [.011359, .004102, 0], [.002899, .001047, 0], [.00069, .000249, 0], [.000166, .00006, 0], [.0000415, .000015, 0]]) * 20.0
_MIE, _G, _RE, _RA = 2e-5, .76, 6360e3, 6420e3
_QN = np.array([.006811185292, .03614807107, .09004346519, .1706680068, .2818362161, .4303406404, .6296271457, .9145252695])
_QW = np.array([.01750893642, .04135477391, .06678839063, .09507698807, .1283416365, .1707430204, .2327233347, .3562490486])

def _density(h): return np.stack([np.exp(-h / 8e3), np.exp(-h / 1.2e3), np.maximum(0, 1 - np.abs(h - 25e3) / 15e3)], -1)
def _geo(lat, lon): return np.stack(np.broadcast_arrays(np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)), -1)
def _exit(P, D): b = (P * D).sum(-1); return -b + np.sqrt(b * b - (P * P).sum(-1) + _RA ** 2)
def _optical(P, D):
    L = _exit(P, D); q = P[..., None, :] + _QN[:, None] * (L[..., None, None] * D[..., None, :]); return (_density(np.linalg.norm(q, axis=-1) - _RE) * _QW[:, None]).sum(-2) * L[..., None]

def _single(w, h, elev, alt, air, aer, ozo):
    alt = min(max(alt, 1.0), 59999.0); hh, hw = h // 2, w // 2; sun = _geo(elev, 0.0); scale = np.array([air, aer, ozo])
    y, x = (np.arange(h) + .5) / h - .5 / 256, (np.arange(hw) + .5) / w - .5 / 512  # Cycles stores row i of 256 at texel centre i + 0.5; keep that offset at this resolution
    lat = PI / 2 * np.maximum(y[hh:] * 2 - 1, 0) ** 2; lon = 2 * PI * x - PI; D = _geo(lat[:, None], lon[None, :]); O = np.array([0, 0, _RE + alt])
    mu = D @ sun; ph_r = 3 / (16 * PI) * (1 + mu * mu); ph_m = 3 * (1 - _G ** 2) * (1 + mu * mu) / (8 * PI * (2 + _G ** 2) * (1 + _G ** 2 - 2 * _G * mu) ** 1.5)
    seg = _exit(np.broadcast_to(O, D.shape), D) / 32; od = np.zeros((*D.shape[:2], 3)); L = np.zeros((*D.shape[:2], 21)); ext = np.stack([_RAY, np.full(21, 1.11 * _MIE), _OZO]); S = np.broadcast_to(sun, D.shape)
    for i in range(32):
        P = O + D * (seg * (i + .5))[..., None]; de = _density(np.linalg.norm(P, axis=-1) - _RE) * scale; od += seg[..., None] * de
        b = P @ sun; hit = (sun[2] < 0) & (b * b - (P * P).sum(-1) + _RE ** 2 >= 0); tot = od + _optical(P, S) * scale
        L += np.where(hit, 0, seg)[..., None] * np.exp(-tot @ ext) * ((ph_r * de[..., 0])[..., None] * _RAY + (ph_m * de[..., 1])[..., None] * _MIE) * _IRR
    up = L @ _CMF; up = np.concatenate([up, up[:, ::-1]], 1); lz = np.sin(PI / 2 * (y[:hh] * 2 - 1) ** 2); fade = np.where(lz < .4, (1 - lz * 2.5) ** 3, 0)
    return np.concatenate([fade[:, None, None] * up[:1], up])

def _single_sun(elev, dia, alt, air, aer):
    alt = min(max(alt, 1.0), 59999.0); sa = 2 * PI * (1 - np.cos(dia / 2)); out = []
    if elev + dia / 2 <= 0: return np.zeros((2, 3))
    for e in (elev - dia / 2, elev + dia / 2):
        o = _optical(np.array([0, 0, _RE + alt]), _geo(max(e, 0.0), 0.0)); out.append((_IRR * np.exp(-(_RAY * o[0] * air + 1.11 * _MIE * o[1] * aer)) / sa) @ _CMF)
    return np.array(out)


# --- sky: atmosphere, multiple scattering (4 wavelengths) -------------------------------------------------------------
_E, _AT = 6371.0, 100.0
_SUN4 = np.array([1.679, 1.828, 1.986, 1.307]); _MOL = np.array([6.605e-3, 1.067e-2, 1.842e-2, 3.156e-2]); _OZ4 = np.array([3.472e-25, 3.914e-25, 1.349e-25, 11.03e-27]) * 334.5
_AA, _AS = np.array([2.8722e-24, 4.6168e-24, 7.9706e-24, 1.3578e-23]), np.array([1.5908e-22, 1.7711e-22, 2.0942e-22, 2.4033e-22])
_XYZ4 = np.array([[53.386917738, 22.981337507, 0], [43.904844466, 71.347795700, .102506868], [1.613727825, 18.422960591, 31.742921188], [20.762668674, 2.361421352, 110.480096433]])

class _Multi:
    def __init__(s, air, aer, ozo): s.k = air, aer, ozo
    def coeff(s, h):
        """(scattering molecular, scattering aerosol, extinction)"""
        h = h[..., None]; a = 1.3681e20 * (np.exp(-h / .73) + 2e6 / 1.3681e20) * s.k[1]; lh = np.log(np.maximum(h, 1e-4)); m = _MOL * np.exp(-.07771971 * np.maximum(h, 0) ** 1.16364243) * s.k[0]
        return m, _AS * a, m + (_AS + _AA) * a + _OZ4 * 3.78547397e20 * np.exp(-(lh - 3.22261) ** 2 * 5.55555555 - lh) * s.k[2]
    def transmittance(s, ct, na):
        ct, na = np.broadcast_arrays(np.asarray(ct, float), np.asarray(na, float)); st = np.sqrt(np.maximum(1 - ct * ct, 0)); r = _E + _AT * na; b = r * ct; t = -b + np.sqrt(np.maximum(b * b - r * r + (_E + _AT) ** 2, 0)); od = 0; dt = t / 64
        for i in range(64): q = (i + .5) * dt; od = od + s.coeff(np.maximum(np.sqrt((st * q) ** 2 + (r + ct * q) ** 2) - _E, 0))[2] * dt[..., None]
        return np.exp(-od)
    def lut(s): s.T = s.transmittance(np.linspace(-1, 1, 256)[None], np.linspace(0, 1, 64)[:, None]); return s
    def look(s, ct, na):
        x, y = np.clip(ct * .5 + .5, 0, 1) * 255, np.clip(na, 0, 1) * 63; x1, y1 = x.astype(int), y.astype(int); x2, y2 = np.minimum(x1 + 1, 255), np.minimum(y1 + 1, 63); fx, fy = (x - x1)[..., None], (y - y1)[..., None]
        return (s.T[y1, x1] * (1 - fx) + s.T[y1, x2] * fx) * (1 - fy) + (s.T[y2, x1] * (1 - fx) + s.T[y2, x2] * fx) * fy
    def table(s, w, h, elev, alt):
        s.lut(); alt = min(max(alt, 1.0), 99999.0) / 1000; hw = w // 2; l = (np.arange(h) + .5) / h * 2 - 1; D = _geo((np.copysign(l * l, l) * PI / 2)[:, None], (2 * PI * (np.arange(hw) + .5) / w)[None])
        c = np.cos(PI / 2 - elev); sun = np.array([-np.sqrt(max(1 - c * c, 0)), 0, c]); R = _E + alt; b = R * D[..., 2]; disc = b * b - R * R + _E ** 2; far = -b + np.sqrt(b * b - R * R + (_E + _AT) ** 2); near = -b - np.sqrt(np.maximum(disc, 0)); td = np.where((disc >= 0) & (near >= 0), near, far)
        mu = -(D @ sun); pm = 3 / (16 * PI) * (1 + mu * mu); g = .8; den = 1 + g * g + 2 * g * mu; pa = (1 - g * g) / (4 * PI * den * np.sqrt(den)); dt = td / 64; L = np.zeros((h, hw, 4)); tr = np.ones((h, hw, 4)); t1 = s.look(np.ones(1), np.zeros(1))
        for i in range(64):
            P = np.array([0, 0, R]) + D * ((i + .5) * dt)[..., None]; r = np.linalg.norm(P, axis=-1); al = np.maximum(r - _E, 0); na = al / _AT; cs = (P @ sun) / r; mo, ae, ex = s.coeff(al); ts = s.look(cs, na)
            om = 2 * PI * (1 - np.sqrt(np.maximum(1 - (_E / r) ** 2, 0))); ms = .02 * np.array([.217, .347, .594, 1]) / (1 + 5 * np.exp(-17.92 * cs))[..., None] + (om * cs)[..., None] / (4 * PI) * (.3 / PI) * s.look(cs, np.zeros_like(cs)) * t1 / s.look(np.ones_like(cs), na)
            S = _SUN4 * (mo * (pm[..., None] * ts + ms) + ae * (pa[..., None] * ts + ms)); st = np.exp(-dt[..., None] * ex); L += tr * (S - S * st) / np.maximum(ex, 1e-7); tr *= st
        x = L @ _XYZ4; return np.concatenate([x, x[:, ::-1]], 1)
    def sun(s, elev, dia, alt):
        alt = min(max(alt, 1.0), 99999.0) / 1000; sa = 2 * PI * (1 - np.cos(dia / 2)); return np.array([(_SUN4 * s.transmittance(np.cos(PI / 2 - e), alt / _AT) / sa) @ _XYZ4 for e in (elev - dia / 2, elev + dia / 2)])


def sky_scattering(multiple, disc, size, intensity, elev, rot, alt, air, aer, ozo, w=256, h=128):
    size = max(size, .0005); elev = np.fmod(elev, 2 * PI)  # wrap as SkyTextureNode::simplify_settings
    if abs(elev) >= PI: elev -= np.copysign(2 * PI, elev)
    if abs(elev) >= PI / 2: elev = np.copysign(PI, elev) - elev; rot += PI
    rot = 2 * PI - np.mod(rot, 2 * PI)
    if multiple: m = _Multi(air, aer, ozo); px = m.table(w, h, elev, alt); sun = m.sun(elev, size, alt)
    else: px = _single(w, h, elev, alt, air, aer, ozo); sun = _single_sun(elev, size, alt, air, aer)
    horizon = PI / 2 - np.arcsin(min(_E / (_E + alt / 1000), 1.0))
    return words(2, sun, [elev, rot, size if disc else -1.0, intensity, -horizon], w, h, 0, 0, np.maximum(px, 0))


def sky_average(table):
    """Mean radiance over the sphere (linear Rec.709 luminance), for tests and light pick estimates."""
    w, h = int(table[12]), int(table[13]); px = table[16:].view(F32).reshape(h, w, 3); l = (np.arange(h) + .5) / h * 2 - 1; e = np.copysign(l * l, l) * PI / 2; k = np.cos(e) * np.abs(l); return float((px[..., 1].mean(1) * k).sum() / k.sum())


# --- IES --------------------------------------------------------------------------------------------------------------
def ies_table(text):
    """IES text -> table, or None when the file cannot be used."""
    t = text.replace(',', ' ').replace('\r\n', '\n').replace('\r', '\n'); i = t.find('\nTILT=')
    if i < 0: return None
    try:
        if t.startswith('\nTILT=INCLUDE', i):
            n = [float(x) for x in re.findall(r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?', t[i + 13:])]; k = int(n[1]); n = n[2 + 2 * k:]
        else: n = [float(x) for x in t[t.index('\n', i + 1):].split()]
        f = n[2] * n[10] * n[11] * .0706650768394; nv, nh, typ = int(n[3]), int(n[4]), int(n[5])
        if nv < 1 or nh < 1 or typ not in (1, 2, 3) or len(n) < 13 + nv + nh + nv * nh: return None
        v = np.array(n[13:13 + nv]); h = np.array(n[13 + nv:13 + nv + nh]); I = np.array(n[13 + nv + nh:13 + nv + nh + nv * nh]).reshape(nh, nv) * f
    except (ValueError, IndexError): return None
    near = lambda a, b: abs(a - b) < 1e-4
    if typ == 2:  # type B: polar axis is horizontal
        I = I.T; h, v = v, h
        if near(h[0], 0): I = np.concatenate([I[:0:-1], I]); h = np.concatenate([90 - h[:0:-1], 90 + h])
        else: h = h + 90
        if near(v[0], 0): I = np.concatenate([I[:, :0:-1], I], 1); v = np.concatenate([90 - v[:0:-1], 90 + v])
        else: v = v + 90
    elif typ == 3:  # type A
        v = v + 90; h2, I2 = 180 - h[::-1], I[::-1]
        if near(h[0], 0): h2, I2 = np.concatenate([h2, 180 + h[1:]]), np.concatenate([I2, I[1:]])
        h, I = h2, I2
    else:
        if near(h[0], 90): h = h - 90
        if len(h) == 1: h, I = np.array([0., 360.]), np.concatenate([I, I])
        if near(h[-1], 90): h, I = np.concatenate([h, 180 - h[-2::-1]]), np.concatenate([I, I[-2::-1]])
        if near(h[-1], 180): h, I = np.concatenate([h, 360 - h[-2::-1]]), np.concatenate([I, I[-2::-1]])
        if near(h[0], 0) and not near(h[-1], 360) and (near(h[-1] - h[-2], 360 - h[-1]) or near(h[1] - h[0], 360 - h[-1])): h, I = np.append(h, 360.), np.concatenate([I, I[:1]])
    if len(v) < 2: return None
    return words(len(h), len(v), np.radians(h), np.radians(v), I)
