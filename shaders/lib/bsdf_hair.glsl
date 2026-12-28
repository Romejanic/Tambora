// Hair scattering. Chiang et al. 2015 ("A practical and controllable hair and fur model") and the classic Marschner-style lobes of the Hair BSDF node.
// Adapted from Cycles (Blender 5.3.1) kernel/closure/bsdf_principled_hair_chiang.h (Apache-2.0) and bsdf_hair.h (BSD-3-Clause), see docs/THIRD_PARTY.md.
// Changes: GLSL; longitudinal term rewritten to avoid cancellation at low roughness; the R lobe is sampled with its own (coat) variance so the pdf is exact.
#ifndef TB_BSDF_HAIR_GLSL
#define TB_BSDF_HAIR_GLSL
#include "lib/bsdf_fresnel.glsl"
float cosSin(float s) { return ssqrt(1.0 - s * s); }
float logistic(float x, float s) { float v = exp(-abs(x) / s); return v / (s * sqr(1.0 + v)); }
float logisticCdf(float x, float s) { return 1.0 / (1.0 + exp(min(-x / s, 80.0))); }
// log(I0(x)) - x
float logI0e(float x) {
    if (x > 12.0) return 0.5 * (1.0 / (8.0 * x) - log(TWO_PI) - log(x));
    float y = 0.25 * x * x, t = 1.0, s = 1.0; for (int i = 1; i < 24 && t > 1e-8 * s; i++) { t *= y / float(i * i); s += t; } return log(s) - x;
}
// longitudinal scattering Mp; the exponent is written as cos(ti + to) - 1 so that 1/v (up to 2e6) never cancels
float hairMp(float si, float ci, float so, float co, float v) {
    float cs = ci * co - si * so, ss = si * co + ci * so, e = cs > 0.0 ? -ss * ss / (1.0 + cs) : cs - 1.0; // cos(sum) - 1
    return exp(min(logI0e(ci * co / v) + e / v - log(v) - log(1.0 - exp(-2.0 / v)), 80.0)); // 1/(2 v sinh(1/v)) = exp(-1/v) / (v (1 - exp(-2/v)))
}
float hairNp(float phi, float s) { phi -= TWO_PI * floor((phi + PI) / TWO_PI); return logistic(phi, s) / max(1.0 - 2.0 * logisticCdf(-PI, s), 1e-6); }
struct Chiang { vec3 A[4]; float q[4]; vec2 ang[4]; float var[4]; float gO, gT, s; }; // attenuation, selection probability, tilted (sin, cos) of wo, variance per lobe
Chiang chiangSetup(float so, vec3 sigma, float ior, float h, float tilt, float v, float v0, float s) {
    Chiang c; float co = cosSin(so), st = so / ior, ct = cosSin(st), sg = clamp(h, -1.0, 1.0), sgt = clamp(sg * co / sqrt(max(ior * ior - so * so, 1e-6)), -1.0, 1.0);
    c.gO = asin(sg); c.gT = asin(sgt); c.s = s; vec3 T = exp(-sigma * (2.0 * cosSin(sgt) / max(ct, 1e-3))); float f = fresnelDielectric(co * cosSin(sg), ior);
    c.A[0] = vec3(f); c.A[1] = sqr(1.0 - f) * T; c.A[2] = c.A[1] * T * f; c.A[3] = c.A[2] * T * f / max(1.0 - T * f, vec3(1e-6));
    float t = 0.0; for (int i = 0; i < 4; i++) { c.q[i] = avg3(c.A[i]); t += c.q[i]; } for (int i = 0; i < 4; i++) c.q[i] /= max(t, 1e-20);
    float s1 = sin(tilt), c1 = cosSin(s1), s2 = 2.0 * s1 * c1, c2 = c1 * c1 - s1 * s1, s4 = 2.0 * s2 * c2, c4 = c2 * c2 - s2 * s2;
    c.ang[0] = vec2(so * c2 - co * s2, abs(co * c2 + so * s2)); c.ang[1] = vec2(so * c1 + co * s1, abs(co * c1 - so * s1)); c.ang[2] = vec2(so * c4 + co * s4, abs(co * c4 - so * s4)); c.ang[3] = vec2(so, co);
    c.var[0] = v0; c.var[1] = 0.25 * v; c.var[2] = 4.0 * v; c.var[3] = 4.0 * v; return c;
}
float chiangPhi(Chiang c, int p) { return 2.0 * float(p) * c.gT - 2.0 * c.gO + float(p) * PI; }
vec3 chiangEval(Chiang c, float si, float phi, out float pdf) { // includes |cos|
    vec3 f = vec3(0); pdf = 0.0; float ci = cosSin(si);
    for (int p = 0; p < 4; p++) { float m = hairMp(si, ci, c.ang[p].x, c.ang[p].y, c.var[p]) * (p < 3 ? hairNp(phi - chiangPhi(c, p), c.s) : 1.0 / TWO_PI); f += c.A[p] * m; pdf += c.q[p] * m; }
    return f;
}
void chiangSample(Chiang c, vec3 u, out float si, out float phi) {
    int p = 0; float r = u.z; for (; p < 3; p++) { if (r < c.q[p]) break; r -= c.q[p]; }
    r = clamp(r / max(c.q[p], 1e-20), 1e-6, 1.0); float v = c.var[p], a = log(r + (1.0 - r) * exp(-2.0 / v)), k = 1.0 + v * a; // cosine of the angle to the mean direction
    float sk = ssqrt(-v * a * (1.0 + k)); // sqrt(1 - k^2) without cancellation
    si = clamp(-k * c.ang[p].x + sk * cos(TWO_PI * u.y) * c.ang[p].y, -1.0, 1.0);
    if (p == 3) { phi = TWO_PI * u.x; return; }
    float cdf = logisticCdf(-PI, c.s), w = clamp(u.x * (1.0 - 2.0 * cdf) + cdf, 1e-7, 1.0 - 1e-7); phi = chiangPhi(c, p) + clamp(-c.s * log(1.0 / w - 1.0), -PI, PI);
}
// roughness remaps (sqrt of the longitudinal variance, azimuthal logistic scale)
float hairBetaM(float b) { float b2 = b * b, b4 = b2 * b2, b8 = b4 * b4; return 0.726 * b + 0.812 * b2 + 3.7 * b8 * b8 * b4; }
float hairBetaN(float b) { float b2 = b * b, b4 = b2 * b2, b8 = b4 * b4; return (0.265 * b + 1.194 * b2 + 5.372 * b8 * b8 * b4 * b2) * 0.62665707; }
float hairAlbedoScale(float b) { return ((((0.245 * b + 5.574) * b - 10.73) * b + 2.532) * b - 0.215) * b + 5.969; }
vec3 hairSigmaFromColor(vec3 color, float radialRoughness) { vec3 s = log(max(color, vec3(1e-5))) / hairAlbedoScale(radialRoughness); return s * s; }
vec3 hairSigmaFromMelanin(float eumelanin, float pheomelanin) { return eumelanin * vec3(0.506, 0.841, 1.653) + pheomelanin * vec3(0.343, 0.733, 1.924); }

// Classic lobes: angles relative to the tangent T. dphi = azimuth between wi and wo. Returns the density over solid angle (f*|cos| = pdf).
float hairAngle(float s) { return asin(clamp(s, -1.0, 1.0)); }
float hairClassicPdf(bool trans, float tr, float ti, float dphi, float r1, float r2, float offset) {
    float ci = cos(ti); if (ci < 1e-3) return 0.0;
    float a = atan(((PI * 0.5 + tr) * 0.5 - offset) / r1), b = atan(((-PI * 0.5 + tr) * 0.5 - offset) / r1), t = (ti + tr) * 0.5 - offset, th = r1 / (2.0 * (t * t + r1 * r1) * max(a - b, 1e-6) * ci);
    if (trans) { float p = PI - dphi; if (p > PI * 0.5) return 0.0; return th * r2 / (2.0 * atan(PI * 0.5 / r2) * (p * p + r2 * r2)); }
    float x = dphi / r2; return x >= PI || dphi > PI * 0.5 ? 0.0 : th * cos(x * 0.5) * 0.25 / r2;
}
void hairClassicSample(bool trans, float tr, float r1, float r2, float offset, vec2 u, out float ti, out float phi) {
    float a = atan(((PI * 0.5 + tr) * 0.5 - offset) / r1), b = atan(((-PI * 0.5 + tr) * 0.5 - offset) / r1);
    ti = 2.0 * (r1 * tan(u.x * (a - b) + b) + offset) - tr;
    phi = trans ? PI + r2 * tan(2.0 * atan(PI * 0.5 / r2) * (u.y - 0.5)) : 2.0 * asin(clamp(1.0 - 2.0 * u.y, -1.0, 1.0)) * r2;
}
#endif
