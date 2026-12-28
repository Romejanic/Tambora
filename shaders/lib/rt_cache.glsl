// World-space cache of indirect light: hash grid keyed by position, dominant normal axis and level of detail.
#ifndef TB_RT_CACHE_GLSL
#define TB_RT_CACHE_GLSL
#include "lib/reservoir.glsl"
layout(buffer_reference, scalar, buffer_reference_align = 4) buffer CellRef { CacheCell c; };
#define CELL(i) CellRef(RT.cache + 24ul * uint64_t(i)).c
#define CELLACC(i, k) RwU32(RT.cacheAcc + 16ul * uint64_t(i) + 4ul * (k)).v
float cellSize(vec3 P) { float px = F.cam.type == CAM_ORTHO ? F.pixelSpread : F.pixelSpread * length(P - vec3(F.cam.toWorld.r0.w, F.cam.toWorld.r1.w, F.cam.toWorld.r2.w)); return exp2(ceil(log2(max(px * RT.cellPx, 1e-6)))); }
uint cellFind(vec3 P, vec3 N, float size, bool insert) {
    vec3 a = abs(N); uint ax = a.x >= a.y && a.x >= a.z ? (N.x < 0.0 ? 1u : 0u) : a.y >= a.z ? (N.y < 0.0 ? 3u : 2u) : (N.z < 0.0 ? 5u : 4u); ivec3 q = ivec3(floor((P + N * size * 0.01) / size)); uint e = floatBitsToUint(size) >> 23;
    uint h = hash2(hash2(uint(q.x), uint(q.y)), hash2(uint(q.z), ax | e << 3)), key = hash2(hash2(uint(q.z) ^ 0x5bd1e995u, uint(q.x)), hash2(uint(q.y), ax | e << 3)) | 1u, at = h & RT.cacheMask & ~7u;
    for (uint k = 0u; k < 8u; k++) { uint v = CELL(at + k).key; if (v == key) return at + k; if (v != 0u || !insert) continue; v = atomicCompSwap(CELL(at + k).key, 0u, key); if (v == 0u || v == key) return at + k; }
    return NONE;
}
// Indirect radiance around P; the lookup is jittered inside the tangent plane, so cell borders dissolve into noise the filter removes
bool cacheReadN(vec3 P, vec3 N, vec2 u, float least, out vec3 B) { // least: samples a cell needs
    float s = cellSize(P); vec3 t, b; basis(N, t, b); B = vec3(0);
    for (uint k = 0u; k < 2u; k++) { uint i = cellFind(k == 0u ? P + (t * (u.x - 0.5) + b * (u.y - 0.5)) * s : P, N, s, false); if (i == NONE || CELL(i).n <= 0.0 || CELL(i).n < least) continue; B = unpackC(CELL(i).B); CELL(i).idle = 0u; return true; }
    return false;
}
bool cacheRead(vec3 P, vec3 N, vec2 u, out vec3 B) { return cacheReadN(P, N, u, 0.0, B); }
#endif
