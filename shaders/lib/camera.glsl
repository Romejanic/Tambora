#ifndef TB_CAMERA_GLSL
#define TB_CAMERA_GLSL
#include "lib/common.glsl"
// World position -> clip. Reversed Z, row 0 = bottom of the image, so no Y flip.
vec4 camProject(vec3 Pw, Affine w2c, vec4 fr, vec2 jitterPx) {
    vec3 p = xfPoint(w2c, Pw); float d = -p.z, n = F.cam.nearClip, f = F.cam.farClip; vec2 j = 2.0 * jitterPx / vec2(F.width, F.height);
    if (F.cam.type == CAM_ORTHO) return vec4((p.xy - fr.xz) / (fr.yw - fr.xz) * 2.0 - 1.0 - j, (f - d) / (f - n), 1.0);
    vec2 c = (p.xy - fr.xz * d) / (fr.yw - fr.xz) * 2.0 - d; return vec4(c - j * d, n * (f - d) / (f - n), d);
}
vec2 filterSample(vec2 u) { vec2 r; for (int k = 0; k < 2; k++) { float x = (0.5 - sin(asin(clamp(1.0 - 2.0 * u[k], -1.0, 1.0)) / 3.0)) * 32.0; int i = min(int(x), 31); r[k] = mix(F.filterCdf[i], F.filterCdf[i + 1], x - float(i)); } return r; }
struct CamRay { vec3 O, D; float tmin, tmax, width0, spread; };
vec2 lensSample(vec2 u) {
    if (F.cam.blades < 3u) { vec2 d = sampleDisk(u); d.x /= F.cam.apertureRatio; return d; }
    float n = float(F.cam.blades), k = floor(u.x * n); float s = sqrt(fract(u.x * n)); float a0 = TWO_PI * k / n + F.cam.bladeRot, a1 = TWO_PI * (k + 1.0) / n + F.cam.bladeRot; vec2 p = mix(vec2(cos(a0), sin(a0)), vec2(cos(a1), sin(a1)), u.y) * s; p.x /= F.cam.apertureRatio; return p;
}
// Returns tmax < 0 when the pixel lies outside the projection (fisheye corners)
CamRay camRay(vec2 px, vec2 lensU, float time) {
    Affine M = F.cam.toWorld; vec2 uv = px / vec2(F.width, F.height); CamRay r; vec4 fr = F.cam.frustum; vec2 s = mix(fr.xz, fr.yw, uv); float hpx = (fr.y - fr.x) / float(F.width);
    if (F.cam.type == CAM_PERSP) {
        vec3 d = vec3(s, -1.0), o = vec3(0); float len = length(d); d /= len;
        if (F.cam.lensRadius > 0.0) { vec2 l = lensSample(lensU) * F.cam.lensRadius; vec3 fp = d * (F.cam.focusDist * len); o = vec3(l, 0); d = normalize(fp - o); }
        float cz = max(-d.z, 1e-4); r.O = xfPoint(M, o); r.D = normalize(xfVec(M, d)); r.tmin = F.cam.nearClip / cz; r.tmax = F.cam.farClip / cz; r.width0 = 0.0; r.spread = hpx * cz; return r;
    }
    if (F.cam.type == CAM_ORTHO) { vec3 o = vec3(s, 0), d = vec3(0, 0, -1); if (F.cam.lensRadius > 0.0) { vec2 l = lensSample(lensU) * F.cam.lensRadius; vec3 fp = o + d * F.cam.focusDist; o += vec3(l, 0); d = normalize(fp - o); } r.O = xfPoint(M, o); r.D = normalize(xfVec(M, d)); r.tmin = F.cam.nearClip; r.tmax = F.cam.farClip; r.width0 = hpx; r.spread = 0.0; return r; }
    vec3 d; r.tmin = F.cam.nearClip; r.tmax = F.cam.farClip; r.width0 = 0.0; r.spread = TWO_PI / float(F.width);
    if (F.cam.type == CAM_EQUIRECT) { // pano: longitude min,max ; latitude min,max. Camera looks down -Z, +Y up
        float ph = mix(F.cam.pano.x, F.cam.pano.y, uv.x), th = mix(F.cam.pano.z, F.cam.pano.w, uv.y); d = vec3(cos(th) * sin(ph), sin(th), -cos(th) * cos(ph));
    } else { vec2 c = s; float rr = length(c), th;
        if (F.cam.type == CAM_FISHEYE_EQUIDIST) { if (rr > 1.0) { r.tmax = -1.0; r.O = vec3(0); r.D = vec3(0, 0, 1); return r; } th = rr * F.cam.pano.x * 0.5; }
        else if (F.cam.type == CAM_FISHEYE_EQUISOLID) { th = 2.0 * asin(min(rr / (2.0 * F.cam.pano.y), 1.0)); if (rr > 2.0 * F.cam.pano.y || th > F.cam.pano.x * 0.5) { r.tmax = -1.0; r.O = vec3(0); r.D = vec3(0, 0, 1); return r; } }
        else { if (rr > 1.0) { r.tmax = -1.0; r.O = vec3(0); r.D = vec3(0, 0, 1); return r; } th = 2.0 * asin(rr); }
        vec2 e = rr > 0.0 ? c / rr : vec2(0); d = vec3(e * sin(th), -cos(th)); if (F.cam.type == CAM_MIRRORBALL) d = reflect(vec3(0, 0, -1), vec3(c, sqrt(max(0.0, 1.0 - rr * rr)))); }
    r.O = xfPoint(M, vec3(0)); r.D = normalize(xfVec(M, d)); return r;
}
#endif
