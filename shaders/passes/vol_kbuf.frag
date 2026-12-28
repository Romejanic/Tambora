#version 460
// Appends (distance, medium, side) to the crossing list of the pixel. p[1]: counters, then VK_MAX records of 8 bytes per half resolution pixel
#include "lib/camera.glsl"
#include "lib/volume.glsl"
#include "lib/volume_upsample.glsl"
layout(location = 0) flat in uint vInst;
void main() {
    uint prim = uint(gl_PrimitiveID), e = volOf(vInst, prim); if (e == NONE) discard; ivec2 h = ivec2(gl_FragCoord.xy), sz = volHalfSize(); if (h.x >= sz.x || h.y >= sz.y) discard;
    CamRay r = camRay(vec2(volHalfPixel(h)) + 0.5 + F.jitter, vec2(0.5), 0.0); Instance I = getInst(vInst); Mesh m = getMesh(I.mesh); uvec3 ix = triIdx(m, prim); vec3 a = xfPoint(I.toWorld, meshPos(m, ix.x, 0.0)), n = cross(xfPoint(I.toWorld, meshPos(m, ix.y, 0.0)) - a, xfPoint(I.toWorld, meshPos(m, ix.z, 0.0)) - a);
    if ((I.flags & INST_NEGATIVE_SCALE) != 0u) n = -n; float c = dot(n, r.D); if (abs(c) <= 0.0) discard; float t = dot(a - r.O, n) / c; uint i = uint(h.y * sz.x + h.x), k = atomicAdd(RwU32(pc.p[1] + 4ul * i).v, 1u); if (k >= 12u) return;
    uint64_t q = pc.p[1] + 4ul * uint(sz.x * sz.y) + 8ul * (uint64_t(i) * 12ul + k); RwF32(q).v = t; RwU32(q + 4ul).v = e | (c < 0.0 ? 0x80000000u : 0u);
}
