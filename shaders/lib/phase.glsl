// Phase functions of the volume closures: value (= sampling density) and cosine sampling. c = cosine between the old and the new travel direction.
// Ported from Blender Cycles, intern/cycles/kernel/closure/volume_util.h (Apache-2.0, Blender Foundation). draineSample goes back to the HLSL of
// Jendersie & d'Eon 2023, "An Approximate Mie Scattering Function for Fog and Cloud Rendering" (NVIDIA); see docs/THIRD_PARTY.md.
#ifndef TB_PHASE_GLSL
#define TB_PHASE_GLSL
#include "lib/common.glsl"
const uint PH_HG = 0u, PH_FF = 1u, PH_DRAINE = 2u, PH_RAYLEIGH = 3u, PH_MIE = 4u;
const float INV_4PI = 0.0795774715459477;
float phClampG(float g) { return clamp(g, -0.999, 0.999); }
float hgPhase(float c, float g) { float k = 1.0 + g * (g - 2.0 * c); return abs(g) < 1e-3 ? INV_4PI : (1.0 - g * g) * INV_4PI / (k * sqrt(max(k, 1e-12))); }
float hgSample(float g, float u) { float c = 1.0 - 2.0 * u; if (abs(g) < 1e-3) return c; float k = (1.0 - g * g) / (1.0 - g * c); return (1.0 + g * g - k * k) / (2.0 * g); }
float rayleighPhase(float c) { return 0.1875 * INV_PI * (1.0 + c * c); }
float cbrtPos(float x) { return pow(max(x, 1e-30), 1.0 / 3.0); }
float rayleighSample(float u) { float a = 2.0 - 4.0 * u, k = -cbrtPos(sqrt(1.0 + a * a) + a); return k - 1.0 / k; }
float drainePhase(float c, float g, float al) {
    if (abs(g) < 1e-3 && al > 0.999 && al < 1.001) return rayleighPhase(c); if (abs(al) < 1e-3) return hgPhase(c, g);
    float g2 = g * g, k = 1.0 + g2 - 2.0 * g * c; return (1.0 - g2) * (1.0 + al * c * c) * INV_4PI / ((1.0 + al * (1.0 + 2.0 * g2) / 3.0) * k * sqrt(max(k, 1e-12)));
}
float draineSample(float g, float al, float u) {
    if (abs(al) < 1e-3) return hgSample(g, u);
    if (abs(g) < 1e-2) { float ia = 1.0 / al, b = (3.0 + al) * ia * (0.5 - u), q = sqrt(b * b + ia * ia * ia), k = b >= 0.0 ? -cbrtPos(b + q) : -ia / cbrtPos(q - b); return k - ia / k; } // second form: no cancellation
    float g2 = g * g, g3 = g * g2, g4 = g2 * g2, g6 = g2 * g4, p2 = sqr(1.0 + g2), T1a = al * (g4 - 1.0), T1a3 = T1a * T1a * T1a, T2 = -1296.0 * (g2 - 1.0) * (al - al * g2) * T1a * (4.0 * g2 + al * p2);
    float T9 = 2.0 + g2 + g3 * (1.0 + 2.0 * g2) * (2.0 * u - 1.0), T3 = 3.0 * g2 * (1.0 + g * (2.0 * u - 1.0)) + al * T9, T4a = 432.0 * T1a3 + T2 + 432.0 * (al * (1.0 - g2)) * T3 * T3, T10 = al * (2.0 * g4 - g2 - g6), T4b = 144.0 * T10;
    float T4 = T4a + sqrt(max(-4.0 * T4b * T4b * T4b + T4a * T4a, 0.0)), i3 = 1.0 / cbrtPos(T4), CB2 = 1.25992104989487, T8 = 48.0 * CB2 * T10, T6 = (2.0 * T1a + T8 * i3 + 1.0 / (3.0 * CB2 * i3)) / (al * (1.0 - g2));
    float T5 = 6.0 * (1.0 + g2) + T6, T7 = 6.0 * (1.0 + g2) - (8.0 * T3) / (al * (g2 - 1.0) * sqrt(max(T5, 1e-12))) - T6; return (1.0 + g2 - 0.25 * sqr(sqrt(max(T7, 0.0)) - sqrt(max(T5, 0.0)))) / (2.0 * g);
}
// Fournier-Forand: coefficients (ior, v, pf) from the backscatter fraction B
vec3 ffCoeffs(float ior, float B) { ior = max(ior, 1.001); B = clamp(B, 1e-5, 0.499); float k = 3.0 * sqr(ior - 1.0), d90 = 2.0 / k, d180 = 4.0 / k, v = -log(2.0 * B * (d90 - 1.0) + 1.0) / log(d90); return vec3(ior, v, (pow(d180, -v) - 1.0) / (d180 - 1.0)); }
float ffImpl(float c, float d, float dv, float v, float s2, float pf) {
    float md = 1.0 - d, mv = 1.0 - dv, r; if (abs(md) < 1e-3) r = v * ((v - 1.0) - (v + 1.0) / s2) * INV_PI / 8.0 + v * (v + 1.0) * md * (2.0 * (v - 1.0) - (2.0 * v + 1.0) / s2) * INV_PI / 24.0;
    else r = (v * md - mv + (d * mv - v * md) / s2) * INV_4PI / (md * md * dv); return r + pf * (3.0 * c * c - 1.0);
}
float ffPhase(float c, vec3 q) { if (abs(c) >= 1.0) return 0.0; float s2 = 0.5 * (1.0 - c), d = 4.0 * s2 / (3.0 * sqr(q.x - 1.0)); return max(ffImpl(c, d, pow(d, q.y), q.y, s2, q.z * INV_PI / 16.0), 0.0); }
float ffSample(float u, vec3 q) {
    float c = 0.64278760968, v = q.y, pf = q.z * INV_PI / 16.0;
    for (int i = 0; i < 20; i++) {
        float s2 = 0.5 * (1.0 - c), d = 4.0 * s2 / (3.0 * sqr(q.x - 1.0)), dv = pow(d, v), md = 1.0 - d, mv = 1.0 - dv, cdf = abs(md) < 1e-3 ? 1.0 + v * (1.0 - s2) * (1.0 - 0.5 * (v + 1.0) * md) : (1.0 - dv * d - mv * s2) / (md * dv);
        cdf += q.z / 8.0 * c * (1.0 - c * c); float n = c + (cdf - u) / (TWO_PI * ffImpl(c, d, dv, v, s2, pf)); if (n >= 1.0) n = max(0.5 * (c + 1.0), 0.99); if (!(n > -1.0)) n = 0.5 * (c - 1.0); if (abs(c - n) < 1e-6) return n; c = n;
    }
    return c;
}
// Mie fit: mix(HG(g.x), Draine(g.y, al), w)
void miePars(float d, out vec2 g, out float al, out float w) {
    d = max(d, 1e-4);
    if (d <= 0.1) { g = vec2(13.8 * d * d, 1.1456 * d * sin(9.29044 * d)); al = 250.0; w = 0.252977 - 312.983 * pow(d, 4.3); }
    else if (d < 1.5) { float l = log(d), a = (l - 0.238604) * (l + 1.00667), b = 0.507522 - 0.15677 * l, c = 1.19692 * cos(a / b) + 1.37932 * l + 0.0625835; g = vec2(0.862 - 0.143 * l * l, 0.379685 * cos(c) + 0.344213); al = 250.0; w = 0.146209 * cos(3.38707 * l + 2.11193) + 0.316072 + 0.0778917 * l; }
    else if (d < 5.0) { float l = log(d), ll = log(l); g = vec2(0.0604931 * ll + 0.940256, 0.500411 - 0.081287 / (-2.0 * l + tan(l) + 1.27551)); al = 7.30354 * l + 6.31675; w = 0.026914 * (l - cos(5.68947 * (ll - 0.0292149))) + 0.3764; }
    else { g = vec2(exp(-0.0990567 / (d - 1.67154)), exp(-2.20679 / (d + 3.91029) - 0.428934)); al = exp(3.62489 - 8.29288 / (d + 5.52825)); w = exp(-0.599085 / (d - 0.641583) - 0.665888); }
}
float phaseEval(uint ph, vec2 p, float c) {
    if (ph == PH_HG) return hgPhase(c, phClampG(p.x)); if (ph == PH_RAYLEIGH) return rayleighPhase(c); if (ph == PH_DRAINE) return drainePhase(c, phClampG(p.x), p.y); if (ph == PH_FF) return ffPhase(c, ffCoeffs(p.x, abs(p.y)));
    vec2 g; float al, w; miePars(p.x, g, al, w); return mix(hgPhase(c, g.x), drainePhase(c, g.y, al), w);
}
float phaseSample(uint ph, vec2 p, float u) { // cosine
    float c; if (ph == PH_HG) c = hgSample(phClampG(p.x), u); else if (ph == PH_RAYLEIGH) c = rayleighSample(u); else if (ph == PH_DRAINE) c = draineSample(phClampG(p.x), p.y, u); else if (ph == PH_FF) c = ffSample(u, ffCoeffs(p.x, abs(p.y)));
    else { vec2 g; float al, w; miePars(p.x, g, al, w); c = u < w ? draineSample(g.y, al, u / w) : hgSample(g.x, (u - w) / (1.0 - w)); }
    return clamp(c, -1.0, 1.0);
}
vec3 phaseDir(vec3 D, float c, float u) { vec3 t, b; basis(D, t, b); float s = sqrt(max(0.0, 1.0 - c * c)), p = TWO_PI * u; return normalize(D * c + (t * cos(p) + b * sin(p)) * s); }
#endif
