// Equiangular distance sampling (Kulla & Fajardo 2012): density along a ray proportional to 1 / distance^2 from a lamp
#ifndef TB_EQUIANGULAR_GLSL
#define TB_EQUIANGULAR_GLSL
#include "lib/common.glsl"
void spotRange(Light l, vec3 O, vec3 D, inout float a, inout float b) { // part of the ray inside the light cone
    float h = min(l.spread, 1.5533), ch = cos(h), c2 = ch * ch; vec3 A = l.pos - l.dir * (l.sizeX / max(sin(h), 1e-3)), m = O - A; float dv = dot(D, l.dir), mv = dot(m, l.dir), qa = dv * dv - c2, qb = mv * dv - c2 * dot(m, D), qc = mv * mv - c2 * dot(m, m), disc = qb * qb - qa * qc;
    if (h >= 1.55 || abs(qa) < 1e-6) return; if (disc <= 0.0) { if (qa < 0.0) b = a; return; }
    float r = sqrt(disc), t0 = (-qb - r) / qa, t1 = (-qb + r) / qa; if (t0 > t1) { float s = t0; t0 = t1; t1 = s; }
    if (qa < 0.0) { if (mv + dv * 0.5 * (t0 + t1) < 0.0) b = a; else { a = max(a, t0); b = min(b, t1); } } else if (dv > 0.0) a = max(a, t1); else b = min(b, t0);
    if (b < a) b = a;
}
#endif
