// GGX microfacet building blocks in the local frame (z = shading normal, v.z > 0).
// VNDF sampling: spherical caps (Dupuy & Benyoub 2023); for pure reflection the bounded variant (Tokuyoshi & Eto 2023), which rejects fewer samples below the horizon.
#ifndef TB_BSDF_GGX_GLSL
#define TB_BSDF_GGX_GLSL
#include "lib/common.glsl"
float ggxD(vec3 h, float ax, float ay) { vec3 t = vec3(h.x / ax, h.y / ay, h.z); float l = dot(t, t); return 1.0 / (PI * ax * ay * l * l); } // uses h.xy, so it stays accurate for tiny alpha
float ggxLen(vec3 v, float ax, float ay) { return length(vec3(ax * v.x, ay * v.y, v.z)); } // Lambda(v) = (ggxLen/|v.z| - 1) / 2
float ggxBoundK(vec3 v, float ax, float ay) { float a = min(min(ax, ay), 1.0), s = 1.0 + length(v.xy), a2 = a * a, s2 = s * s; return (1.0 - a2) * s2 / (s2 + a2 * v.z * v.z); }
// returns the half vector; k = 1 samples all visible normals, k = ggxBoundK() only (a superset of) those that reflect above the horizon
vec3 ggxSampleVndf(vec3 v, float ax, float ay, float k, vec2 u) {
    vec3 s = normalize(vec3(ax * v.x, ay * v.y, v.z)); float b = k * s.z, z = (1.0 - u.y) * (1.0 + b) - b, r = sqrt(max(0.0, 1.0 - z * z)), p = TWO_PI * u.x;
    vec3 h = s + vec3(r * cos(p), r * sin(p), z); return normalize(vec3(ax * h.x, ay * h.y, max(h.z, 1e-7)));
}
// cos-weighted G2 / (4 cos cos) style term without divisions by cosines: |l.z| / (2 (lenV |l.z| + lenL v.z))
float ggxVis(float lenV, float lenL, float cv, float cl) { return 0.5 * cl / max(lenV * cl + lenL * cv, 1e-20); }
// G2/G1(v): weight of a VNDF sample
float ggxG2G1(float lenV, float lenL, float cv, float cl) { return cl * (cv + lenV) / max(lenV * cl + lenL * cv, 1e-20); }
#endif
