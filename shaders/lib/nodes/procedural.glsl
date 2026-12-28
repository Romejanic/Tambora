// Wave, magic, checker, brick, gradient, gabor, sky, IES, blackbody, wavelength. Ported from Blender 5.3.1 Cycles:
// kernel/svm/{wave,magic,checker,brick,gradient,gabor,sky,math_util}.h, kernel/util/ies.h, kernel/tables.h, Copyright 2011-2024 Blender Foundation, Apache-2.0
// (docs/THIRD_PARTY.md). Changed: GLSL, merged variants, sky table read from the material code instead of a texture.
// Blackbody and wavelength: BSD-3-Clause, Copyright 2009-2010 Sony Pictures Imageworks Inc., et al.
#ifndef TB_NODES_PROCEDURAL
#define TB_NODES_PROCEDURAL
#include "lib/nodes/noise.glsl"
#ifndef VM_NO_NOISE_NODES
float waveTex(uint type, uint dir, uint profile, vec3 p, float dist, float detail, float dscale, float drough, float phase) {
    p = (p + 0.000001) * 0.999999; vec3 q = p; float n;
    if (type == 0u) n = dir == 0u ? p.x * 20.0 : dir == 1u ? p.y * 20.0 : dir == 2u ? p.z * 20.0 : (p.x + p.y + p.z) * 10.0;
    else { if (dir < 3u) p[dir] *= 0.0; n = length(p) * 20.0; }
    n += phase;
    if (dist != 0.0) n += dist * (noiseFractal(3u, 1u, true, vec4(q * dscale, 0), clamp(detail, 0.0, 15.0), drough, 2.0, 0.0, 0.0) * 2.0 - 1.0);
    if (profile == 0u) return 0.5 + 0.5 * sin(n - PI / 2.0);
    n /= TWO_PI; return profile == 1u ? n - floor(n) : abs(n - floor(n + 0.5)) * 2.0;
}
#endif
vec3 magicTex(vec3 p, float scale, uint n, float d) {
    p = cfmod4(vec4(p * scale, 0), TWO_PI).xyz;
    float x = sin((p.x + p.y + p.z) * 5.0), y = cos((-p.x + p.y - p.z) * 5.0), z = -cos((-p.x - p.y + p.z) * 5.0);
    if (n > 0u) { x *= d; y *= d; z *= d; y = -cos(x - y + z) * d; }
    if (n > 1u) x = cos(x - y - z) * d;
    if (n > 2u) z = sin(-x - y - z) * d;
    if (n > 3u) x = -cos(-x + y - z) * d;
    if (n > 4u) y = -sin(-x + y + z) * d;
    if (n > 5u) y = -cos(-x + y + z) * d;
    if (n > 6u) x = cos(x + y + z) * d;
    if (n > 7u) z = sin(x + y - z) * d;
    if (n > 8u) x = -cos(-x - y + z) * d;
    if (n > 9u) y = -sin(x - y + z) * d;
    vec3 r = vec3(x, y, z); if (d != 0.0) r /= d * 2.0;
    return 0.5 - r;
}
float checkerTex(vec3 p) { ivec3 i = abs(ivec3(floor((p + 0.000001) * 0.999999))) & 1; return ((i.x == i.y) == (i.z != 0)) ? 1.0 : 0.0; }
float brickNoise(uint n) { n = (n + 1013u) & 0x7fffffffu; n = (n >> 13) ^ n; return 0.5 * (float((n * (n * n * 60493u + 19990303u) + 1376312589u) & 0x7fffffffu) / 1073741824.0); }
vec2 brickTex(vec3 p, float msize, float msmooth, float bias, float bw, float rh, float offs, int offFreq, float squash, int sqFreq) { // tint, mortar
    int row = int(floor(p.y / rh)); float o = 0.0;
    if (offFreq != 0 && sqFreq != 0) { if (row - (row / sqFreq) * sqFreq == 0) bw *= squash; o = row - (row / offFreq) * offFreq != 0 ? 0.0 : bw * offs; }
    int num = int(floor((p.x + o) / bw)); float x = p.x + o - bw * float(num), y = p.y - rh * float(row);
    float tint = saturate(brickNoise(uint((row << 16) + (num & 0xffff))) + bias), d = min(min(x, y), min(bw - x, rh - y));
    return vec2(tint, d >= msize ? 0.0 : msmooth == 0.0 ? 1.0 : smooth01((1.0 - d / msize) / msmooth));
}
float gradientTex(uint type, vec3 p) {
    if (type == 0u) return saturate(p.x);
    if (type == 1u) return saturate(sqr(max(p.x, 0.0)));
    if (type == 2u) return smooth01(p.x);
    if (type == 3u) return saturate((p.x + p.y) * 0.5);
    if (type == 4u) return saturate(atan2c(p.y, p.x) / TWO_PI + 0.5);
    float r = max(0.999999 - length(p), 0.0); return type == 5u ? r * r : r;
}
#ifndef VM_NO_GABOR
vec2 gaborKernel(float d2, float ph) { float e = exp(-PI * d2) * (0.5 + 0.5 * cos(PI * d2)); return e * vec2(cos(ph), sin(ph)); }
vec3 gaborTex(uint type, vec3 p, float scale, float freq, float aniso, float ori2, vec3 ori3) { // value, phase, intensity
    float iso = 1.0 - saturate(aniso); freq = max(freq, 0.001); p *= scale; vec3 cell = floor(p), loc = p - cell; vec2 s = vec2(0); bool d3 = type == 1u;
    vec3 o3 = normalize(ori3); float inc = acos(clamp(o3.z, -1.0, 1.0)), lxy = length(o3.xy), azi = lxy > 0.0 ? (o3.y < 0.0 ? -1.0 : 1.0) * acos(clamp(o3.x / lxy, -1.0, 1.0)) : 0.0;
    for (int k = d3 ? -1 : 0; k <= (d3 ? 1 : 0); k++) for (int j = -1; j <= 1; j++) for (int i = -1; i <= 1; i++) {
        vec3 off = vec3(i, j, k), c = cell + off, q = loc - off;
        for (int n = 0; n < 8; n++) {
            float a = float(n * 3), b = a + 1.0, w = a + 2.0;
            if (d3) {
                vec3 r = q - vec3(hf4(c.x, c.y, c.z, b), hf4(c.z, c.x, b, c.y), hf4(b, c.z, c.y, c.x)); float d2 = dot(r, r); if (d2 >= 1.0) continue;
                vec3 o = o3;
                if (iso != 0.0) { vec2 t = vec2(inc, azi) + vec2(hf4(c.x, c.y, c.z, a), hf4(c.z, c.x, a, c.y)) * PI * iso; o = vec3(sin(t.x) * cos(t.y), sin(t.x) * sin(t.y), cos(t.x)); }
                s += (hf4(c.x, c.y, c.z, w) < 0.5 ? -1.0 : 1.0) * gaborKernel(d2, TWO_PI * dot(r, freq * o));
            } else {
                vec2 r = q.xy - vec2(hf3(c.x, c.y, b), hf3(b, c.x, c.y)); float d2 = dot(r, r); if (d2 >= 1.0) continue;
                float o = ori2 + (hf3(c.x, c.y, a) - 0.5) * PI * iso;
                s += (hf3(c.x, c.y, w) < 0.5 ? -1.0 : 1.0) * gaborKernel(d2, TWO_PI * dot(r, freq * vec2(cos(o), sin(o))));
            }
        }
    }
    float norm = 6.0 * sqrt(8.0 * 0.5 * (d3 ? 1.0 / (4.0 * 1.41421356) : 0.25));
    return vec3(s.y / norm * 0.5 + 0.5, (atan2c(s.y, s.x) + PI) / TWO_PI, length(s) / norm);
}
#endif
// ---- spectra ----
vec3 xyz2rgb(vec3 c) { return vec3(dot(vec3(3.2404542, -1.5371385, -0.4985314), c), dot(vec3(-0.9692660, 1.8760108, 0.0415560), c), dot(vec3(0.0556434, -0.2040259, 1.0572252), c)); }
vec3 blackbodyRGB(float t) {
    if (t >= 12000.0) return vec3(0.8262954810464208, 0.9945080501520986, 1.566307710274283);
    if (!(t >= 800.0)) return vec3(5.413294490189271, 0, 0);
    vec3 r, g; vec4 b;
    if (t >= 6365.0) { r = vec3(3.78717450e+03, 9.35907826e-06, 3.99075871e-01); g = vec3(-5.00799571e+02, -4.59832026e-06, 1.09098763e+00); b = vec4(6.72650283e-13, -2.73078809e-08, 4.24098264e-04, -7.52335691e-01); }
    else if (t >= 3315.0) { r = vec3(4.59509185e+03, 2.87495649e-05, 1.50345020e-01); g = vec3(-1.17554822e+03, -2.16378048e-05, 1.30408023e+00); b = vec4(-1.61997957e-13, -1.64216008e-08, 3.86216271e-04, -7.38077418e-01); }
    else if (t >= 1902.0) { r = vec3(4.67028036e+03, 2.91258199e-05, 1.26703442e-01); g = vec3(-1.42529332e+03, -4.01150431e-05, 1.43972784e+00); b = vec4(-1.97075738e-11, 1.75359352e-07, -2.50542825e-04, -2.22783266e-02); }
    else if (t >= 1449.0) { r = vec3(4.09461742e+03, -1.27446582e-04, 7.25731635e-01); g = vec3(-1.26571316e+03, 4.87340896e-06, 1.27054498e+00); b = vec4(-3.61460868e-11, 2.84822009e-07, -4.93211319e-04, 1.56723440e-01); }
    else if (t >= 1167.0) { r = vec3(3.34143193e+03, -4.86551192e-04, 1.76486769e+00); g = vec3(-1.02363977e+03, 1.20223470e-04, 9.36662319e-01); b = vec4(-1.40949732e-11, 1.89878968e-07, -3.56632824e-04, 9.10767778e-02); }
    else if (t >= 965.0) { r = vec3(2.48845471e+03, -1.11330907e-03, 3.22621544e+00); g = vec3(-7.55994277e+02, 3.16730098e-04, 4.78306139e-01); b = vec4(2.40430366e-11, 5.55021075e-08, -1.98503712e-04, 2.89312858e-02); }
    else { r = vec3(1.61919106e+03, -2.05010916e-03, 5.02995757e+00); g = vec3(-4.88999748e+02, 6.04330754e-04, -7.55807526e-02); b = vec4(5.96945309e-11, -4.85742887e-08, -9.70622247e-05, -4.07936148e-03); }
    float i = 1.0 / t; return max(vec3(r.x * i + r.y * t + r.z, g.x * i + g.y * t + g.z, ((b.x * t + b.y) * t + b.z) * t + b.w), vec3(0));
}
vec3 wavelengthRGB(uint64_t tab, float nm) { // tab: 81 CIE 1931 XYZ triples, 380..780 nm
    float x = (nm - 380.0) / 5.0; int i = int(x); if (!(x > -1.0) || i < 0 || i >= 80) return vec3(0);
    return max(xyz2rgb(mix(V3(tab + 12ul * i).v, V3(tab + 12ul * (i + 1)).v, x - float(i))) / 2.52, vec3(0));
}
// ---- sky ---- table: [type, data[32]...] see sky_table() in vm.py
float skyF(uint64_t t, uint i) { return F32(t + 4ul * i).v; }
float skyPerez(uint64_t t, uint o, float th, float g) { float c = cos(g); return (1.0 + skyF(t, o) * exp(skyF(t, o + 1u) / cos(th))) * (1.0 + skyF(t, o + 2u) * exp(skyF(t, o + 3u) * g) + skyF(t, o + 4u) * c * c); }
float skyHosek(uint64_t t, uint o, float th, float g) {
    float ct = cos(th), cg = cos(g), c8 = skyF(t, o + 8u), ray = cg * cg, mie = (1.0 + ray) / pow(max(1.0 + c8 * c8 - 2.0 * c8 * cg, 1e-9), 1.5);
    return (1.0 + skyF(t, o) * exp(skyF(t, o + 1u) / (ct + 0.01))) * (skyF(t, o + 2u) + skyF(t, o + 3u) * exp(skyF(t, o + 4u) * g) + skyF(t, o + 5u) * ray + skyF(t, o + 6u) * mie + skyF(t, o + 7u) * sqrt(max(ct, 0.0)));
}
vec3 skyTex(uint64_t t, vec3 dir, bool allowSun) {
    uint type = U32(t).v; float l = length(dir); vec3 d = l > 0.0 ? dir / l : vec3(0, 0, 1); float th = acos(clamp(d.z, -1.0, 1.0)), ph = atan2c(d.y, d.x);
    if (type < 2u) { // [phi theta Y x y cx[9] cy[9] cz[9]] from word 1
        float p = -ph + PI / 2.0, sp = skyF(t, 1u), st = skyF(t, 2u);
        float g = acos(clamp(sin(th) * sin(st) * cos(sp - p) + cos(th) * cos(st), -1.0, 1.0)); th = min(th, PI / 2.0 - 0.001);
        if (type == 0u) {
            float x = skyF(t, 4u) * skyPerez(t, 15u, th, g), y = skyF(t, 5u) * skyPerez(t, 24u, th, g), Y = skyF(t, 3u) * skyPerez(t, 6u, th, g);
            return max(xyz2rgb(y != 0.0 ? vec3(x / y * Y, Y, (1.0 - x - y) / y * Y) : vec3(0, Y, 0)), vec3(0));
        }
        return max(xyz2rgb(vec3(skyHosek(t, 6u, th, g) * skyF(t, 3u), skyHosek(t, 15u, th, g) * skyF(t, 4u), skyHosek(t, 24u, th, g) * skyF(t, 5u))), vec3(0)) * (TWO_PI / 683.0);
    }
    // scattering models: bottom[3] top[3] elevation rotation diameter intensity earthAngle w h, texels XYZ from word 16
    float elev = skyF(t, 7u), rot = skyF(t, 8u), dia = skyF(t, 9u), de = PI / 2.0 - th; vec3 xyz = vec3(0);
    vec3 sun = vec3(sin(elev - PI / 2.0) * cos(rot - PI / 2.0), sin(elev - PI / 2.0) * sin(rot - PI / 2.0), cos(elev - PI / 2.0));
    float ang = 2.0 * atan(length(d - sun), length(d + sun)), ha = dia * 0.5;
    if (allowSun && dia >= 0.0 && ang < ha && de > skyF(t, 11u))
        xyz = mix(V3(t + 4ul).v, V3(t + 16ul).v, (de - elev) / dia + 0.5) * skyF(t, 10u) * (1.0 - 0.6 * (1.0 - sqrt(max(1.0 - sqr(ang / ha), 0.0))));
    int w = int(U32(t + 48ul).v), h = int(U32(t + 52ul).v);
    vec2 uv = vec2(fract((-ph - PI / 2.0 + rot) / TWO_PI) * float(w) - 0.5, ((de < 0.0 ? -1.0 : 1.0) * sqrt(abs(de) * 2.0 / PI) * 0.5 + 0.5) * float(h) - 0.5);
    ivec2 i = ivec2(floor(uv)); vec2 f = uv - vec2(i); vec3 s = vec3(0);
    for (int k = 0; k < 4; k++) { ivec2 q = i + ivec2(k & 1, k >> 1); q = ivec2(clamp((q.x + w) % w, 0, w - 1), clamp(q.y, 0, h - 1)); /* a broken direction gives any number */ s += V3(t + 64ul + 12ul * uint(q.y * w + q.x)).v * ((k & 1) != 0 ? f.x : 1.0 - f.x) * ((k >> 1) != 0 ? f.y : 1.0 - f.y); }
    return max(xyz2rgb(xyz + s), vec3(0));
}
// ---- IES ---- table: h count, v count, h angles, v angles, intensities [h][v]
float cubicI(float a, float b, float c, float d, float x) { return 0.5 * (((d + 3.0 * (b - c) - a) * x + (2.0 * a - 5.0 * b + 4.0 * c - d)) * x + (c - a)) * x + b; }
float iesV(uint64_t t, int nv, bool wl, bool wh, int v, float f, int h) {
    #define IES_AT(k) F32(t + 4ul * uint(h * nv + (k))).v
    float b = IES_AT(v), c = IES_AT(v + 1), a = v > 0 ? IES_AT(v - 1) : wl ? IES_AT(1) : b, d = v + 2 < nv ? IES_AT(v + 2) : wh ? IES_AT(nv - 2) : c;
    return cubicI(a, b, c, d, f);
}
float iesTex(uint64_t t, vec3 dir) {
    dir = normalize(dir); float va = acos(clamp(-dir.z, -1.0, 1.0)), ha = atan2c(dir.x, dir.y) + PI; int nh = int(U32(t).v), nv = int(U32(t + 4ul).v);
    uint64_t H = t + 8ul, V = H + 4ul * uint(nh), D = V + 4ul * uint(nv); float vl = F32(V).v, vh = F32(V + 4ul * uint(nv - 1)).v, hl = F32(H).v, hh = F32(H + 4ul * uint(nh - 1)).v;
    if (va < vl || va >= vh || ha < hl || ha >= hh) return 0.0;
    bool wrapH = hl < 1e-7 && hh > TWO_PI - 1e-6, wl = vl < 1e-7, wh = vh > PI - 1e-6; int h = 0, v = 0;
    while (h < nh - 2 && F32(H + 4ul * uint(h + 1)).v < ha) h++;
    while (v < nv - 2 && F32(V + 4ul * uint(v + 1)).v < va) v++;
    float h0 = F32(H + 4ul * uint(h)).v, h1 = F32(H + 4ul * uint(h + 1)).v, v0 = F32(V + 4ul * uint(v)).v, v1 = F32(V + 4ul * uint(v + 1)).v, hf = (ha - h0) / (h1 - h0), vf = (va - v0) / (v1 - v0);
    float b = iesV(D, nv, wl, wh, v, vf, h), c = iesV(D, nv, wl, wh, v, vf, h + 1);
    float a = h > 0 ? iesV(D, nv, wl, wh, v, vf, h - 1) : wrapH ? iesV(D, nv, wl, wh, v, vf, nh - 2) : b, d = h + 2 < nh ? iesV(D, nv, wl, wh, v, vf, h + 2) : wrapH ? iesV(D, nv, wl, wh, v, vf, 1) : b;
    return max(cubicI(a, b, c, d, hf), 0.0);
}
#endif
