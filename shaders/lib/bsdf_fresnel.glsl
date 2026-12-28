// Fresnel terms, thin film interference and lookup tables for bsdf.glsl.
// Formulas and parameterisation adapted from Cycles (Blender 5.3.1) intern/cycles/kernel/closure/bsdf_util.h and bsdf_microfacet.h,
// Copyright Blender Foundation and Sony Pictures Imageworks, Apache-2.0 / BSD-3-Clause (docs/THIRD_PARTY.md).
// Changes: GLSL, vectorised over colour channels, own table layout.
#ifndef TB_BSDF_FRESNEL_GLSL
#define TB_BSDF_FRESNEL_GLSL
#include "lib/common.glsl"
#include "shared/lut_layout.h"
vec4 saturate4(vec4 v) { return clamp(v, vec4(0), vec4(1)); }
float ssqrt(float x) { return sqrt(max(x, 0.0)); }
float avg3(vec3 v) { return (v.x + v.y + v.z) * (1.0 / 3.0); }
float pow5(float x) { float a = x * x; return a * a * x; }
float f0FromIor(float n) { return sqr((n - 1.0) / (n + 1.0)); }
float iorFromF0(float f0) { float s = sqrt(clamp(f0, 0.0, 0.99)); return (1.0 + s) / (1.0 - s); }

// --- tables ---
struct Axis { uint i; float t; };
Axis lutAxis(float x) { float s = saturate(x) * float(LUT_N - 1u); uint i = min(uint(s), LUT_N - 2u); return Axis(i, s - float(i)); }
vec4 lutV4(uint o) { return V4(F.luts + 4ul * o).v; }
vec2 lutV2(uint o) { return V2(F.luts + 4ul * o).v; }
float lutF(uint o) { return F32(F.luts + 4ul * o).v; }
vec3 lutGgx(float rough, float mu) { // E, s5, s6
    Axis x = lutAxis(rough), y = lutAxis(ssqrt(mu)); uint o = LUT_GGX + 4u * (y.i * LUT_N + x.i), r = 4u * LUT_N;
    return mix(mix(lutV4(o), lutV4(o + 4u), x.t), mix(lutV4(o + r), lutV4(o + r + 4u), x.t), y.t).xyz;
}
float lutIorAxis(float ior) { return sqrt(abs((ior - 1.0) / (ior + 1.0))); }
vec2 lutGlass(float rough, float mu, float ior) { // E, s
    Axis x = lutAxis(rough), y = lutAxis(ssqrt(mu)), z = lutAxis(lutIorAxis(ior)); vec2 v[2];
    uint o = LUT_GLASS + 2u * ((((ior < 1.0 ? LUT_N : 0u) + z.i) * LUT_N + y.i) * LUT_N + x.i), r = 2u * LUT_N, s = r * LUT_N;
    for (uint k = 0u; k < 2u; k++) { uint p = o + k * s; v[k] = mix(mix(lutV2(p), lutV2(p + 2u), x.t), mix(lutV2(p + r), lutV2(p + r + 2u), x.t), y.t); }
    return mix(v[0], v[1], z.t);
}
float lutEavg(float rough) { Axis x = lutAxis(rough); vec2 v = lutV2(LUT_EAVG + x.i); return mix(v.x, v.y, x.t); }
float lutGlassEavg(float rough, float ior) {
    Axis x = lutAxis(rough), z = lutAxis(lutIorAxis(ior)); uint o = LUT_GLASS_EAVG + ((ior < 1.0 ? LUT_N : 0u) + z.i) * LUT_N + x.i;
    vec2 a = lutV2(o), b = lutV2(o + LUT_N); return mix(mix(a.x, a.y, x.t), mix(b.x, b.y, x.t), z.t);
}
float lutAniso(bool glass, float ax, float ay, vec3 o, float ior) { // E of white anisotropic GGX or glass, o = view direction in the lobe frame
    uvec4 N = glass ? uvec4(LUT_GN, LUT_GN, LUT_GQ, LUT_GP) : uvec4(LUT_AN, LUT_AN, LUT_AQ, LUT_AP); float hi = max(ax, ay), cp = abs(ax >= ay ? o.x : o.y) * inversesqrt(max(dot(o.xy, o.xy), 1e-12)), sum = 0.0;
    vec4 x = saturate4(vec4(sqrt(hi), sqrt(max(o.z, 0.0)), sqrt(min(ax, ay) / hi), cp)) * vec4(N - 1u); uvec4 i = min(uvec4(x), N - 2u); x -= vec4(i);
    float z = saturate(lutIorAxis(ior)) * float(LUT_GZ - 1u); uint zi = min(uint(z), LUT_GZ - 2u), base = glass ? LUT_ANISOG + ((ior < 1.0 ? LUT_GZ : 0u) + zi) * N.w * N.z * N.y * N.x : LUT_ANISO; z -= float(zi);
    for (uint k = 0u; k < (glass ? 16u : 8u); k++) {
        uvec4 d = (uvec4(k) >> uvec4(0, 1, 2, 3)) & 1u; vec4 w = mix(1.0 - vec4(x.yzw, z), vec4(x.yzw, z), vec4(d)); if (!glass) w.w = 1.0;
        vec2 v = lutV2(base + ((((d.w * N.w + i.w + d.z) * N.z + i.z + d.y) * N.y) + i.y + d.x) * N.x + i.x); sum += w.x * w.y * w.z * w.w * mix(v.x, v.y, x.x);
    }
    return sum;
}
vec3 lutSheen(float c, float rough) { // LTC a, b, albedo
    Axis x = lutAxis(c), y = lutAxis(rough); vec3 v;
    for (uint k = 0u; k < 3u; k++) { uint o = LUT_SHEEN + (k * LUT_N + y.i) * LUT_N + x.i; vec2 a = lutV2(o), b = lutV2(o + LUT_N); v[k] = mix(mix(a.x, a.y, x.t), mix(b.x, b.y, x.t), y.t); }
    return v;
}

// --- Fresnel. c = cosine on the incident side, eta = n_transmitted / n_incident ---
// squared cosine on the transmitted side, <= 0: total reflection. Written so that it does not cancel to 0 for eta near 1 at grazing angles.
float refractCos2(float c, float eta) { return ((eta - 1.0) * (eta + 1.0) + c * c) / (eta * eta); }
float fresnelDielectric(float c, float eta) {
    c = abs(c); float g2 = (eta - 1.0) * (eta + 1.0) + c * c; if (g2 <= 0.0) return 1.0;
    float g = sqrt(g2), a = (g - c) / (g + c), b = (c * (g + c) - 1.0) / (c * (g - c) + 1.0); return min(0.5 * a * a * (1.0 + b * b), 1.0);
}
float fresnelDielectricAvg(float eta) { return eta < 1.0 ? 0.997118 + eta * (0.1014 - eta * (0.965241 + eta * 0.130607)) : (eta - 1.0) / (4.08567 + 1.00071 * eta); } // Kulla & Conty 2017 fit
const float F82_S5 = 0.46266435; // (6/7)^5
vec3 f82B(vec3 f0, vec3 f82) { return (mix(f0, vec3(1), F82_S5) - f82) * (7.0 / (F82_S5 * 6.0 / 7.0)); }
vec3 fresnelF82(float c, vec3 f0, vec3 b) { float s = saturate(1.0 - c), s5 = pow5(s); return saturate3(mix(f0, vec3(1), s5) - b * (c * s5 * s)); }
vec3 fresnelF82Avg(vec3 f0, vec3 b) { return saturate3(mix(f0, vec3(1), 1.0 / 21.0) - b * (1.0 / 126.0)); }
vec3 vsafediv(vec3 a, vec3 b) { return a / max(b, vec3(1e-20)); }
// reflectances of both polarisations at a conductor n + ik seen from a medium of index n1
void conductorPol(float c, float n1, vec3 n, vec3 k, out vec3 Rs, out vec3 Rp, out vec3 u, out vec3 v) {
    vec3 n2 = n * n, k2 = k * k, t1 = n2 - k2 - n1 * n1 * (1.0 - c * c), nk = 2.0 * n * k, t2 = sqrt(t1 * t1 + nk * nk);
    u = sqrt(max(0.5 * (t2 + t1), vec3(0))); v = sqrt(max(0.5 * (t2 - t1), vec3(0))); vec3 v2 = v * v, a = n1 * c - u, b = n1 * c + u;
    Rs = vsafediv(a * a + v2, b * b + v2); vec3 t3 = (n2 - k2) * c, t4 = nk * c; a = t3 - n1 * u; b = t3 + n1 * u; vec3 d = t4 - n1 * v, e = t4 + n1 * v;
    Rp = vsafediv(a * a + d * d, b * b + e * e);
}
vec3 fresnelConductor(float c, vec3 n, vec3 k) { vec3 s, p, u, v; conductorPol(c, 1.0, n, k, s, p, u, v); return saturate3(0.5 * (s + p)); }
vec3 fresnelConductorAvg(vec3 n, vec3 k) { vec3 f0 = fresnelConductor(1.0, n, k); return fresnelF82Avg(f0, f82B(f0, fresnelConductor(1.0 / 7.0, n, k))); }

// --- thin film: Belcour & Barla 2017, Airy summation with spectrally integrated sensitivities ---
vec2 dielectricPol(float c, float eta, out float ct, out vec2 phase) { // (s, p) reflectance; ct = signed cosine of the refracted ray
    float t = (eta - 1.0) * (eta + 1.0) + c * c; ct = 0.0; phase = vec2(1); if (t <= 0.0) return vec2(1);
    c = abs(c); ct = -sqrt(t) / eta; float rs = (c + eta * ct) / (c - eta * ct), rp = (ct + eta * c) / (eta * c - ct);
    phase = vec2(rs >= 0.0 ? 1 : -1, rp >= 0.0 ? 1 : -1); return vec2(rs * rs, rp * rp);
}
vec3 airySum(float R12, vec3 R23, vec3 re, vec3 im, vec2 S[9]) {
    float T = 1.0 - R12; vec3 R123 = R12 * R23, r = sqrt(R123), Rs = T * T * R23 / max(1.0 - R123, vec3(1e-6)), C = Rs - T, sum = Rs + R12, ar = re, ai = im;
    for (int m = 0; m < 3; m++) {
        C *= r; vec3 Sr = vec3(S[3 * m].x, S[3 * m + 1].x, S[3 * m + 2].x), Si = vec3(S[3 * m].y, S[3 * m + 1].y, S[3 * m + 2].y);
        sum += 2.0 * C * (ar * Sr + ai * Si); vec3 t = ar * re - ai * im; ai = ar * im + ai * re; ar = t;
    }
    return sum;
}
// model 0: dielectric substrate of index n.x; 1: conductor n + ik; 2: conductor phases with F82 reflectance (g = reflectance at 82 degrees)
vec3 fresnelFilm(uint model, float c, float nm, float filmIor, vec3 n, vec3 k, vec3 g) {
    if (nm < 1.0) filmIor = mix(1.0, filmIor, smoothstep(0.0, 1.0, nm));
    float ct; vec2 ph12, R12 = dielectricPol(c, filmIor, ct, ph12); if (R12.x >= 1.0 && R12.y >= 1.0) return vec3(1);
    float c2 = -ct; vec3 R23s, R23p, rs, is, rp, ip;
    if (model == 0u) {
        float ct3; vec2 ph, R = dielectricPol(c2, n.x / filmIor, ct3, ph); if (R.x >= 1.0 && R.y >= 1.0) return vec3(1);
        R23s = vec3(R.x); R23p = vec3(R.y); rs = vec3(ph.x); rp = vec3(ph.y); is = ip = vec3(0);
    } else {
        vec3 u, v; conductorPol(c2, filmIor, n, k, R23s, R23p, u, v);
        vec3 n2 = n * n, k2 = k * k, uv = u * u + v * v; float a = filmIor * c2;
        rs = a * a - uv; is = -2.0 * a * v; vec3 m = sqrt(rs * rs + is * is); rs = mix(rs / max(m, vec3(1e-20)), vec3(1), equal(m, vec3(0))); is /= max(m, vec3(1e-20));
        vec3 q = (n2 + k2) * c2; rp = q * q - filmIor * filmIor * uv; ip = 2.0 * a * (2.0 * n * k * u - (n2 - k2) * v); m = sqrt(rp * rp + ip * ip);
        rp = mix(rp / max(m, vec3(1e-20)), vec3(1), equal(m, vec3(0))); ip /= max(m, vec3(1e-20));
        if (model == 2u) { vec3 nn = n / filmIor, kk = k2 / (filmIor * filmIor), f0 = ((nn - 1.0) * (nn - 1.0) + kk) / ((nn + 1.0) * (nn + 1.0) + kk); R23s = R23p = fresnelF82(c2, f0, f82B(f0, g)); }
    }
    float x = TWO_PI * 2.0 * filmIor * nm * c2 / 60000.0 * float(LUT_FILM_N - 1u); vec2 S[9];
    for (uint m = 0u; m < 3u; m++) {
        float s = min(x * float(m + 1u), float(LUT_FILM_N - 1u)); uint i = min(uint(s), LUT_FILM_N - 2u); float t = s - float(i);
        for (uint j = 0u; j < 3u; j++) { uint o = LUT_FILM + 6u * i + 2u * j; S[3u * m + j] = mix(lutV2(o), lutV2(o + 6u), t); }
    }
    return saturate3(0.5 * (airySum(R12.x, R23s, -ph12.x * rs, -ph12.x * is, S) + airySum(R12.y, R23p, -ph12.y * rp, -ph12.y * ip, S)));
}
// n and k of a metal given by its reflectance at 0 and ~82 degrees (Gulbrandsen 2014 parameterisation, as Cycles)
void conductorFromF82(vec3 f0, vec3 g, out vec3 n, out vec3 k) {
    vec3 r = min(f0, vec3(0.999)), s = sqrt(r); n = mix((1.0 + s) / (1.0 - s), (1.0 - r) / (1.0 + r), g);
    k = sqrt(max((r * (n + 1.0) * (n + 1.0) - (n - 1.0) * (n - 1.0)) / (1.0 - r), vec3(0)));
}
#endif
