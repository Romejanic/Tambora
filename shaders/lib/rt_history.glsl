// Where a point was in the previous frame
#ifndef TB_RT_HISTORY_GLSL
#define TB_RT_HISTORY_GLSL
#include "lib/camera.glsl"
#include "lib/reservoir.glsl"
bool sameAffine(Affine a, Affine b) { return (RT.flags & RTF_SETTLED) != 0u || (a.r0 == b.r0 && a.r1 == b.r1 && a.r2 == b.r2); } // SETTLED: the history is of this very scene state (a final render makes several frames per picture)
bool moved(uint inst) { if (inst >= F.instanceCount) return false; Instance I = getInst(inst); return !sameAffine(I.toWorld, I.toWorldPrev); }
vec3 prevPoint(uint inst, vec3 P) { if (inst >= F.instanceCount) return P; Instance I = getInst(inst); return sameAffine(I.toWorld, I.toWorldPrev) ? P : xfPoint(I.toWorldPrev, xfPoint(I.toObject, P)); }
vec3 prevDir(uint inst, vec3 n) { if (inst >= F.instanceCount) return n; Instance I = getInst(inst); return sameAffine(I.toWorld, I.toWorldPrev) ? n : safeNormalize(xfVec(I.toWorldPrev, xfVec(I.toObject, n)), n); } // rigid motion
// Meshes that bend: rt_gbuf knows the triangle, and writes down where its point was in the picture before
layout(buffer_reference, scalar, buffer_reference_align = 8) readonly buffer PoseRef { Pose p; };
layout(buffer_reference, scalar, buffer_reference_align = 8) buffer StepRef { uvec2 v; };
bool reposed(uint inst) { return RT.steps != 0ul && inst < F.instanceCount && getMesh(getInst(inst).mesh).reshaped > RT.reshaped; }
vec4 stepAt(uint i) { uvec2 v = StepRef(RT.steps + 8ul * uint64_t(i)).v; return vec4(unpackHalf2x16(v.x), unpackHalf2x16(v.y)); }
bool poseKnown(uint i, uint inst) { return reposed(inst) && stepAt(i).w > 0.0; }
// Hair has other rings as soon as a strand bends more or less: the place along the strand finds the point again
vec3 strandAt(Pose o, uint strand, float at) {
    strand = inTable(strand, o.strands - 1u, TBL_STRAND); uint64_t heads = o.curve + 20ul * uint64_t(o.rings) + 4ul; uint lo = U32(heads + 8ul * uint64_t(strand)).v, hi = (strand + 1u < o.strands ? U32(heads + 8ul * uint64_t(strand + 1u)).v : o.rings) - 1u, last = hi;
    while (lo + 1u < hi) { uint k = (lo + hi) / 2u; if (CurveRef(o.curve + 20ul * uint64_t(k)).c.intercept <= at) lo = k; else hi = k; }
    hi = min(lo + 1u, last); float a = CurveRef(o.curve + 20ul * uint64_t(lo)).c.intercept, b = CurveRef(o.curve + 20ul * uint64_t(hi)).c.intercept; return mix(V3(o.pos + 12ul * uint64_t(lo)).v, V3(o.pos + 12ul * uint64_t(hi)).v, b > a ? saturate((at - a) / (b - a)) : 0.0);
}
void stepWrite(uint i, uint inst, uint prim, vec2 bary, vec3 P) {
    if (!reposed(inst)) return; Instance I = getInst(inst); Mesh m = getMesh(I.mesh); Pose o = PoseRef(RT.poses + 24ul * uint64_t(I.mesh)).p; vec4 d = vec4(0);
    if (o.pos != 0ul) {
        uvec3 ix = triIdx(m, prim);
        if ((m.flags & MESH_CURVES) != 0u) { float u = saturate(bary.x + bary.y); CurveVtx a = CurveRef(m.curve + 20ul * uint64_t(ix.x)).c, b = CurveRef(m.curve + 20ul * uint64_t(ix.y)).c; d.xyz = xfPoint(I.toWorldPrev, strandAt(o, a.curve, mix(a.intercept, b.intercept, u))) - xfPoint(I.toWorld, mix(V3(m.pos + 12ul * ix.x).v, V3(m.pos + 12ul * ix.y).v, u)); }
        else if ((m.flags & MESH_POINTS) != 0u) d.xyz = xfPoint(I.toWorldPrev, V3(o.pos + 12ul * ix.x).v) - xfPoint(I.toWorld, V3(m.pos + 12ul * ix.x).v);
        else d.xyz = xfPoint(I.toWorldPrev, (1.0 - bary.x - bary.y) * V3(o.pos + 12ul * ix.x).v + bary.x * V3(o.pos + 12ul * ix.y).v + bary.y * V3(o.pos + 12ul * ix.z).v) - P;
        d = finite3(d.xyz) ? vec4(d.xyz, 1) : vec4(0);
    }
    StepRef(RT.steps + 8ul * uint64_t(i)).v = uvec2(packHalf2x16(d.xy), packHalf2x16(d.zw));
}
vec3 prevPlace(uint i, Surf s) { if (reposed(s.inst)) { vec4 d = stepAt(i); if (d.w > 0.0) return s.P + d.xyz; } return prevPoint(s.inst, s.P); }
// a point of the previous world moved along with its instance into the current one
vec3 carry(uint inst, vec3 P) {
    if (inst >= F.instanceCount) return P; Instance I = getInst(inst); if (sameAffine(I.toWorld, I.toWorldPrev)) return P; Affine a = I.toWorldPrev; vec3 c0 = cross(a.r1.xyz, a.r2.xyz), c1 = cross(a.r2.xyz, a.r0.xyz), c2 = cross(a.r0.xyz, a.r1.xyz); float d = dot(a.r0.xyz, c0);
    if (!(abs(d) > 1e-30)) return P; vec3 t = P - vec3(a.r0.w, a.r1.w, a.r2.w); return xfPoint(I.toWorld, (c0 * t.x + c1 * t.y + c2 * t.z) / d);
}
vec2 prevPixel(vec3 Pp, out float z) { z = -xfPoint(F.worldToCamPrev, Pp).z; vec4 c = camProject(Pp, F.worldToCamPrev, F.cam.frustumPrev, vec2(0)); return c.w <= 0.0 ? vec2(-1e9) : (c.xy / c.w * 0.5 + 0.5) * vec2(F.width, F.height); }
vec3 woPrev(Surf s) { return F.cam.type == CAM_ORTHO ? vec3(F.cam.toWorldPrev.r0.z, F.cam.toWorldPrev.r1.z, F.cam.toWorldPrev.r2.z) : safeNormalize(vec3(F.cam.toWorldPrev.r0.w, F.cam.toWorldPrev.r1.w, F.cam.toWorldPrev.r2.w) - s.P, unpackN(s.Ng)); }
#endif
