// Ashikhmin-Shirley glossy lobe (Glossy BSDF, distribution Ashikhmin-Shirley). Port of Cycles kernel/closure/bsdf_ashikhmin_shirley.h
// (Apache-2.0, Blender Foundation), after Ashikhmin and Shirley, "An Anisotropic Phong BRDF Model" (2000). Like Cycles: no Fresnel factor.
// Included by bsdf.glsl after the lobe frame helpers. Lobe: ab = alpha x, y (clamped to 1e-4..1), T = tangent or NONE. Roughness up to 0.12 is rendered as GGX (bsdf_closures.glsl).
#ifndef TB_BSDF_ASHIKHMIN_GLSL
#define TB_BSDF_ASHIKHMIN_GLSL
const uint LT_ASHIKHMIN = 7u;
float ashExponent(float a) { return 2.0 / (a * a) - 2.0; }
// f*|cos| and pdf; wo = towards the viewer, wi = towards the light (Cycles calls them the other way round)
vec3 evalAshikhmin(const Lobe l, vec3 wo, vec3 wi, float cosO, float cosI, out float pdf) {
    pdf = 0.0; if (cosO < 0.0 || cosI < 0.0) return vec3(0);
    vec2 a = unpackHalf2x16(l.ab); float nx = ashExponent(a.x), ny = ashExponent(a.y); cosO = max(cosO, 1e-6); cosI = max(cosI, 1e-6);
    vec3 H = normalize(wo + wi); float HdotO = max(abs(dot(H, wo)), 1e-6), HdotN = max(dot(H, l.N), 1e-6), pump = 1.0 / max(1e-6, HdotO * max(cosO, cosI)), lobe, norm;
    if (nx == ny) { lobe = pow(HdotN, nx); norm = (nx + 1.0) / (8.0 * PI); }
    else {
        vec3 X, Y; lobeFrame(l.N, l.T, X, Y); float hx = dot(H, X), hy = dot(H, Y);
        lobe = HdotN < 1.0 ? pow(HdotN, (nx * hx * hx + ny * hy * hy) / (1.0 - HdotN * HdotN)) : 1.0; norm = sqrt((nx + 1.0) * (ny + 1.0)) / (8.0 * PI);
    }
    pdf = norm * lobe / HdotO; return vec3(cosI * norm * lobe * pump);
}
void ashQuadrant(float nx, float ny, vec2 u, out float phi, out float cosT) {
    phi = atan(sqrt((nx + 1.0) / (ny + 1.0)) * tan(PI * 0.5 * u.x)); float c = cos(phi), s = sin(phi); cosT = pow(u.y, 1.0 / (nx * c * c + ny * s * s + 1.0));
}
// a direction towards the light; false below the surface
bool sampleAshikhmin(const Lobe l, vec3 wo, vec2 u, out vec3 wi) {
    wi = l.N; if (dot(l.N, wo) <= 0.0) return false;
    vec2 a = unpackHalf2x16(l.ab); float nx = ashExponent(a.x), ny = ashExponent(a.y), phi, cosT; vec3 X, Y; lobeFrame(l.N, l.T, X, Y);
    if (nx == ny) { phi = TWO_PI * u.x; cosT = pow(u.y, 1.0 / (nx + 1.0)); }
    else {
        float q = floor(min(u.x, 0.99999994) * 4.0), r = u.x * 4.0 - q; // quadrant and its own random number, as Cycles
        ashQuadrant(nx, ny, vec2(q == 1.0 || q == 3.0 ? 1.0 - r : r, u.y), phi, cosT); phi = q == 0.0 ? phi : q == 1.0 ? PI - phi : q == 2.0 ? PI + phi : TWO_PI - phi;
    }
    float sinT = ssqrt(1.0 - cosT * cosT); vec3 H = X * (sinT * cos(phi)) + Y * (sinT * sin(phi)) + l.N * cosT; float hw = dot(H, wo); if (hw < 0.0) { H = -H; hw = -hw; }
    wi = 2.0 * hw * H - wo; return dot(wi, l.N) > 0.0; // Cycles checks the geometric normal; the caller does that too
}
#endif
