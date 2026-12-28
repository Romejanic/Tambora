// Turns (instance, triangle, barycentrics) into ShadeData. Raster and ray hits share this path.
#ifndef TB_SURFACE_GLSL
#define TB_SURFACE_GLSL
#include "lib/shade_data.glsl"
Instance getInst(uint i) { return InstRef(F.instances + uint64_t(inTable(i, F.instLast, TBL_INST)) * 352ul).i; }
Mesh getMesh(uint i) { return MeshRef(F.meshes + uint64_t(inTable(i, F.meshLast, TBL_MESH)) * 128ul).m; }
Material getMat(uint i) { return MatRef(F.materials + uint64_t(inTable(i, F.matLast, TBL_MAT)) * 48ul).m; }
uint slotMaterial(uint at) { return U32(F.matTable + 4ul * inTable(at, F.matTableLast, TBL_SLOT)).v; }
// Instances and positions hold the pose of the running sample (src/scene/motion.cpp), so the time is not used any more
vec3 meshPos(Mesh m, uint v, float t) { return V3(m.pos + 12ul * v).v; }
Affine instXf(Instance i, float t) { return i.toWorld; }
Affine invAffine(Affine a) { // general inverse
    vec3 c0 = cross(a.r1.xyz, a.r2.xyz), c1 = cross(a.r2.xyz, a.r0.xyz), c2 = cross(a.r0.xyz, a.r1.xyz); float d = dot(a.r0.xyz, c0); d = abs(d) > 1e-30 ? 1.0 / d : 0.0;
    vec3 t = vec3(a.r0.w, a.r1.w, a.r2.w); mat3 m = mat3(c0, c1, c2) * d; // columns c0,c1,c2 = rows of inverse transposed
    Affine r; r.r0.xyz = vec3(m[0].x, m[1].x, m[2].x); r.r1.xyz = vec3(m[0].y, m[1].y, m[2].y); r.r2.xyz = vec3(m[0].z, m[1].z, m[2].z);
    r.r0.w = -dot(r.r0.xyz, t); r.r1.w = -dot(r.r1.xyz, t); r.r2.w = -dot(r.r2.xyz, t); return r;
}
uint instMaterial(Instance i, Mesh m, uint prim) { return slotMaterial(i.materialBase + (triMatWord(m, prim) & 0xffffu)); }

#include "lib/fibre.glsl"

// D = ray direction (from viewer to surface), t = hit distance, width = cone width at the hit, spread = cone angle
ShadeData loadSurface(uint inst, uint prim, vec2 b, vec3 D, float t, float width, float time) {
    ShadeData s; Instance I = getInst(inst); Mesh m = getMesh(I.mesh); if ((m.flags & MESH_FIBRES) != 0u) return loadFibre(inst, I, m, prim, b, D, t, width, time); uvec3 ix = triIdx(m, prim);
    vec3 p0 = meshPos(m, ix.x, time), p1 = meshPos(m, ix.y, time), p2 = meshPos(m, ix.z, time); vec3 w = vec3(1.0 - b.x - b.y, b);
    Affine X = I.toWorld, inv = I.toObject;
    s.Pobj = p0 * w.x + p1 * w.y + p2 * w.z; s.P = xfPoint(X, s.Pobj);
    vec3 e1 = xfVec(X, p1 - p0), e2 = xfVec(X, p2 - p0); vec3 gn = cross(e1, e2); float gl = dot(gn, gn);
    if ((I.flags & INST_NEGATIVE_SCALE) != 0u) gn = -gn; // keep the winding's outside under mirroring
    s.Ng = gl > 0.0 ? gn * inversesqrt(gl) : -D;
    uint tm = triMatWord(m, prim); uint64_t na = triNrm(m, prim);
    vec3 no = cross(p1 - p0, p2 - p0);
    if (((tm >> 16) & 1u) != 0u) no = unpackN(U32(na).v) * w.x + unpackN(U32(na + 4ul).v) * w.y + unpackN(U32(na + 8ul).v) * w.z;
    s.Nobj = safeNormalize(no, vec3(0, 0, 1)); s.N = safeNormalize(xfNormal(inv, s.Nobj), s.Ng); 
    s.I = -D; s.backface = dot(s.Ng, D) > 0.0; if (s.backface) { s.Ng = -s.Ng; s.N = -s.N; }
    // pixel footprint: two world vectors spanning the cone's intersection with the surface plane, then barycentric derivatives
    // Looking straight at the surface D minus its part along Ng is only rounding, often along Ng itself: then any tangent will do
    vec3 T, B; basis(s.Ng, T, B); float c = max(abs(dot(s.Ng, D)), 0.1); vec3 along = D - s.Ng * dot(D, s.Ng); along = dot(along, along) > 1e-8 ? normalize(along) : T; s.dPdx = along * (width / c); s.dPdy = cross(s.Ng, along) * width;
    float d11 = dot(e1, e1), d12 = dot(e1, e2), d22 = dot(e2, e2), det = d11 * d22 - d12 * d12; det = det > 0.0 ? 1.0 / det : 0.0;
    vec2 q = vec2(dot(s.dPdx, e1), dot(s.dPdx, e2)); s.dbdx = vec2(d22 * q.x - d12 * q.y, d11 * q.y - d12 * q.x) * det; q = vec2(dot(s.dPdy, e1), dot(s.dPdy, e2)); s.dbdy = vec2(d22 * q.x - d12 * q.y, d11 * q.y - d12 * q.x) * det;
    s.bary = b; s.inst = inst; s.prim = prim; s.mesh = I.mesh; s.material = slotMaterial(I.materialBase + (tm & 0xffffu));
    s.rayLength = t; s.coneWidth = width; s.time = time; s.pathFlags = PF_CAMERA; s.depth = s.diffuseDepth = s.glossyDepth = s.transparentDepth = s.transmitDepth = 0u; s.volumeDensity = vec3(0);
    return s;
}
// Offsets a ray origin along the geometric normal, scaled to the magnitude of the coordinates (idea: Waechter & Binder; Slipstream clean_rt_ray_origin.h)
vec3 offsetOrigin(vec3 P, vec3 Ng, vec3 dir) {
    float m = max(maxc(abs(P)), 1.0); float e = max(m * 6e-7, F.sceneRadius * 1e-6); // 5 to 10 ULP of the largest coordinate
    return P + Ng * (dot(Ng, dir) >= 0.0 ? e : -e);
}
// Hanika 2021 "Hacking the shadow terminator": lifts the shadow ray origin onto the smooth surface
vec3 terminatorLift(ShadeData s) {
    Instance I = getInst(s.inst); Mesh m = getMesh(s.mesh); if (((triMatWord(m, s.prim) >> 16) & 1u) == 0u) return s.P;
    uvec3 ix = triIdx(m, s.prim); uint64_t na = triNrm(m, s.prim); vec3 w = vec3(1.0 - s.bary.x - s.bary.y, s.bary), o = vec3(0), p = s.Pobj;
    float flip = dot(xfNormal(I.toObject, s.Nobj), s.Ng) < 0.0 ? -1.0 : 1.0;
    for (int k = 0; k < 3; k++) { vec3 v = meshPos(m, ix[k], s.time), n = unpackN(U32(na + 4ul * k).v) * flip; vec3 d = p - v; o += w[k] * (d - n * min(0.0, dot(d, n))) + w[k] * v; }
    vec3 lifted = xfPoint(I.toWorld, o); return lifted;
}
// Bump from the displacement output replaces the normal Ns that light is judged against. Where only that turns a light from one side of the surface
// to the other, the surface itself is in the way (Cycles: the shadow ray is "meant to hit this surface", light/sample.h). Fibres have no such side.
bool bumpedPast(ShadeData s, vec3 Ns, vec3 wi) {
    float g = dot(s.Ng, wi); if (dot(Ns, wi) * g >= 0.0 || getMesh(s.mesh).curve != 0ul) return false;
    vec3 n = xfNormal(getInst(s.inst).toObject, s.Nobj); return dot(n, wi) * dot(n, s.Ng) * g > 0.0;
}
#endif
