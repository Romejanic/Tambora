// Curves and point clouds: conversion of ray and raster hits to (segment, u, h), analytic surface, ray against sphere. Included by surface.glsl.
// The triangles a ray meets are only a carrier: position across the strand comes from them, the normal from the round fibre of the true radius.
// Hit convention: see MESH_FIBRES in shared/types.h.
#ifndef TB_FIBRE_GLSL
#define TB_FIBRE_GLSL
struct Fibre { vec3 C, T, E; float r, dr; }; // object space: centre, tangent, segment vector, radius, radius change along the segment
uint segRing(Mesh m, uint prim) { return U32(m.idx + 12ul * triNo(m, prim)).v; }
CurveVtx ringAt(Mesh m, uint i) { return CurveRef(m.curve + 20ul * i).c; }
vec3 ringPos(Mesh m, uint i, float time) { vec3 p = V3(m.pos + 12ul * i).v; return time > 0.0 && (m.flags & MESH_HAS_MOTION) != 0u ? mix(p, V3(m.posNext + 12ul * i).v, time) : p; }
Fibre fibreAt(Mesh m, uint prim, float u, float time) {
    uint i = segRing(m, prim); CurveVtx a = ringAt(m, i), b = ringAt(m, i + 1u); vec3 p = ringPos(m, i, time), q = ringPos(m, i + 1u, time); Fibre f; f.E = q - p; f.C = p + f.E * u; f.r = mix(a.radius, b.radius, u); f.dr = b.radius - a.radius;
    vec3 T = mix(unpackN(a.tangent), unpackN(b.tangent), u); if (time > 0.0 && (m.flags & MESH_HAS_MOTION) != 0u) T += safeNormalize(f.E, T) - safeNormalize(ringPos(m, i + 1u, 0.0) - ringPos(m, i, 0.0), T); // moving strands: the chord's rotation turns the tangent
    f.T = safeNormalize(T, vec3(0, 0, 1)); return f;
}
// Half width of the carrier polygon towards S, in units of its corner radius. Hits are measured against it so that h always spans -1 to 1: measured against the
// corners or the true radius, the bright rim of hair is lost or doubled, by an amount that jumps with the number of sides
float polygonHalf(CurveVtx c, vec3 S, uint N) { vec3 X, Y; basis(unpackN(c.tangent), X, Y); float step = TWO_PI / float(N), a = atan(dot(S, Y), dot(S, X)) - c.frame; return max(cos(a - round(a / step) * step), 0.4); }
// BLAS triangle -> segment, barycentrics -> (u - h, h). D in world space.
void curveHit(Instance I, Mesh m, inout uint prim, inout vec2 b, vec3 D) {
    uint n = m.curveTris, j = prim % n, N = n == 4u ? 4u : n / 2u, s = j >> 1, s1 = n == 4u ? s + 2u : (s + 1u) % N; prim /= n; bool second = (j & 1u) != 0u;
    float sum = b.x + b.y, u, v; // v: weight of side s1
    if (n == 4u) { u = second ? b.x : sum; v = second ? sum : b.y; } // strips: corners (a s, b s, b s1) and (a s, b s1, a s1)
    else { u = second ? sum : b.y; v = second ? b.x : sum; }         // tubes: (a s, a s1, b s1) and (a s, b s1, b s)
    uint i = segRing(m, prim); vec3 d = vec3(0), T = vec3(0); // lateral position in units of the carrier radius
    for (uint k = 0u; k < 2u; k++) { CurveVtx c = ringAt(m, i + k); vec3 t = unpackN(c.tangent), X, Y; basis(t, X, Y); float w = k == 0u ? 1.0 - u : u, a0 = c.frame + TWO_PI * float(s) / float(N), a1 = c.frame + TWO_PI * float(s1) / float(N); T += t * w; d += w * (mix(cos(a0), cos(a1), v) * X + mix(sin(a0), sin(a1), v) * Y); }
    T = safeNormalize(T, vec3(0, 0, 1)); vec3 Y = safeNormalize(cross(T, -xfVec(I.toObject, D)), vec3(0)); float h = -dot(d, Y); vec3 S = h < 0.0 ? Y : -Y;
    h = clamp(h / mix(polygonHalf(ringAt(m, i), S, N), polygonHalf(ringAt(m, i + 1u), S, N), u), -1.0, 1.0); b = vec2(u - h, h);
}
// World width that one unit of object space radius covers, seen along D ; and the radius drawn for a strand of a given footprint (0: no widening)
float lateralScale(Instance I, vec3 T, vec3 Do) { return length(xfVec(I.toWorld, safeNormalize(cross(T, Do), vec3(0.57735)))); }
// Where a pixel's own ray meets the strand: closest approach to the axis, moved to the near surface for solid tubes. minR: smallest drawn radius in world units
void curveRay(Instance I, Mesh m, uint prim, vec3 O, vec3 D, float minR, out vec2 b, out float t) {
    vec3 o = xfPoint(I.toObject, O), d = xfVec(I.toObject, D); Fibre f = fibreAt(m, prim, 0.0, 0.0); vec3 w = o - f.C; float a = max(dot(f.E, f.E), 1e-30), bb = dot(f.E, d), c = dot(d, d), ed = dot(f.E, w), dw = dot(d, w), den = a * c - bb * bb;
    float u = den > 1e-9 * a * c ? clamp((c * ed - bb * dw) / den, 0.0, 1.0) : 0.5; t = (u * bb - dw) / c; float r = max(f.r + f.dr * u, 1e-12), rd = max(r, minR > 0.0 ? minR / max(lateralScale(I, f.T, d), 1e-20) : 0.0); vec3 q = o + d * t - f.C - f.E * u;
    if (m.curveTris >= 12u) { float l2 = dot(q, q), p2 = den / a; if (l2 < r * r && p2 > 1e-6 * c) { float dt = sqrt((r * r - l2) / p2); t -= dt; u = clamp(dot(f.E, o + d * t - f.C) / a, 0.0, 1.0); } }
    vec3 T = fibreAt(m, prim, u, 0.0).T, Y = safeNormalize(cross(T, -d), vec3(0)); float h = -dot(q, Y); if (m.curveTris >= 12u) { uint i = segRing(m, prim); vec3 S = h < 0.0 ? Y : -Y; rd = r * m.curveKappa * mix(polygonHalf(ringAt(m, i), S, m.curveTris / 2u), polygonHalf(ringAt(m, i + 1u), S, m.curveTris / 2u), u); } h = clamp(h / rd, -1.0, 1.0); b = vec2(u - h, h); t = max(t, 0.0);
}
// Near side of a sphere, seen from outside only (as Cycles). Haines et al. 2019, the precise form. minR > 0: at least that large (world)
bool pointHit(Instance I, Mesh m, uint prim, vec3 O, vec3 D, float tmin, float tmax, float time, float minR, out float t, out vec2 b) {
    prim = triNo(m, prim); vec3 c = ringPos(m, prim, time), o = xfPoint(I.toObject, O), d = xfVec(I.toObject, D); if (time > 0.0 && (F.flags & FR_MOTION) != 0u) { Affine inv = invAffine(instXf(I, time)); o = xfPoint(inv, O); d = xfVec(inv, D); }
    float r = F32(m.curve + 4ul * prim).v; if (minR > 0.0) r = max(r, minR / max(length(xfVec(I.toWorld, vec3(0.57735027))), 1e-20)); t = 0.0; b = vec2(0); float dd = dot(d, d); vec3 oc = o - c; float k = -dot(oc, d) / dd; vec3 q = oc + d * k; float s = r * r - dot(q, q); if (!(s >= 0.0) || !(r > 0.0)) return false;
    s = sqrt(s / dd); t = k - s; if (!(t >= tmin && t <= tmax)) return false; b = octEnc(normalize(q - d * s)); return true;
}
// Distance a ray leaving the fibre needs to get out of its own carrier geometry (the circle through the outer vertices). 0 for meshes.
float fibreExit(uint inst, uint prim, vec2 b, vec3 N, vec3 wi, float time) {
    if ((F.flags & FR_HAS_FIBRES) == 0u || inst == NONE) return 0.0; Instance I = getInst(inst); Mesh m = getMesh(I.mesh); if ((m.flags & MESH_CURVES) == 0u) return 0.0;
    Fibre f = fibreAt(m, prim, b.x + b.y, time); vec3 d = xfVec(I.toObject, wi), q = xfNormal(I.toWorld, N); q = safeNormalize(q - f.T * dot(q, f.T), vec3(0)) * f.r; vec3 p = d - f.T * dot(d, f.T);
    float a = max(dot(p, p), 1e-3 * dot(d, d)), h = dot(q, p), R = f.r * m.curveKappa * 1.02; return (sqrt(h * h + a * max(R * R - dot(q, q), 0.0)) - h) / a;
}
float fibreMinR(float depthWorld) { return F.tier < 3u ? 0.5 * (F.cam.type == CAM_ORTHO ? F.pixelSpread : F.pixelSpread * depthWorld) : 0.0; } // tiers 0 to 2 draw at least one pixel
float fibreXi(uint inst, uint id) { return fract(u01(hash2(id, inst + 1u)) + 0.6180339887498949 * float(F.sampleIndex + gStream)); } // a strand thinner than a pixel is drawn in this fraction of the samples

ShadeData loadFibre(uint inst, Instance I, Mesh m, uint prim, vec2 b, vec3 D, float t, float width, float time) {
    ShadeData s; Affine X = I.toWorld, inv = I.toObject; if (time > 0.0 && (F.flags & FR_MOTION) != 0u) { X = instXf(I, time); inv = invAffine(X); } vec3 E = vec3(0);
    if ((m.flags & MESH_POINTS) != 0u) { const uint k = triNo(m, prim); s.Nobj = octDec(b); s.Pobj = ringPos(m, k, time) + s.Nobj * F32(m.curve + 4ul * k).v; }
    else {
        float h = b.y; Fibre f = fibreAt(m, prim, b.x + b.y, time); vec3 wo = -xfVec(inv, D), Y, Z; basis(f.T, Y, Z); Y = safeNormalize(cross(f.T, wo), Y); Z = cross(Y, f.T); vec3 n = Z * sqrt(max(1.0 - h * h, 0.0)) - Y * h; s.Pobj = f.C + n * f.r; E = xfVec(X, f.E);
        if ((m.flags & MESH_LINEAR) != 0u) n = safeNormalize(n * length(f.E) - f.T * f.dr, n); s.Nobj = n;
    }
    s.P = xfPoint(X, s.Pobj); s.I = -D; s.Ng = safeNormalize(xfNormal(inv, s.Nobj), -D); s.N = s.Ng; s.backface = false;
    vec3 T, B; basis(s.Ng, T, B); float c = max(abs(dot(s.Ng, D)), 0.1); vec3 along = D - s.Ng * dot(D, s.Ng); along = dot(along, along) > 1e-8 ? normalize(along) : T; s.dPdx = along * (width / c); s.dPdy = cross(s.Ng, along) * width;
    float e2 = dot(E, E); e2 = e2 > 0.0 ? 1.0 / e2 : 0.0; s.dbdx = vec2(dot(s.dPdx, E) * e2, 0); s.dbdy = vec2(dot(s.dPdy, E) * e2, 0);
    s.bary = b; s.inst = inst; s.prim = prim; s.mesh = I.mesh; s.material = instMaterial(I, m, prim); s.rayLength = t; s.coneWidth = width; s.time = time; s.pathFlags = PF_CAMERA; s.depth = s.diffuseDepth = s.glossyDepth = s.transparentDepth = s.transmitDepth = 0u; s.volumeDensity = vec3(0); return s;
}
#endif
