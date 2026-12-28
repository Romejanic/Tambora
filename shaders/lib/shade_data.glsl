// Everything a material program may read about the shaded point. Filled by surface.glsl (hits), or by the world/light/volume entry points.
#ifndef TB_SHADE_DATA_GLSL
#define TB_SHADE_DATA_GLSL
#include "lib/common.glsl"
// path flags for the Light Path node (a subset mirrors Cycles' PATH_RAY_*)
const uint PF_CAMERA = 1u, PF_SHADOW = 2u, PF_DIFFUSE = 4u, PF_GLOSSY = 8u, PF_SINGULAR = 16u, PF_REFLECT = 32u, PF_TRANSMIT = 64u, PF_VOLUME = 128u;
struct ShadeData {
    vec3 P, N, Ng, I;        // world position; shading and geometric normal, both facing the viewer; I = wo (towards the viewer)
    vec3 Pobj, Nobj;         // object space position and (unflipped) shading normal
    vec3 dPdx, dPdy;         // world footprint of one pixel at P (bump, wireframe); zero when unknown
    vec2 bary, dbdx, dbdy;   // barycentrics of corners 1 and 2, and their pixel footprint
    uint inst, prim, mesh, material; // NONE for background
    bool backface;
    float rayLength, coneWidth;      // cone width = pixel footprint at P (texture LOD)
    uint pathFlags, depth, diffuseDepth, glossyDepth, transparentDepth, transmitDepth;
    float time;
    vec3 volumeDensity;      // unused by surfaces
};
uint triNo(Mesh m, uint prim) { return inTable(prim, m.triCount - 1u, TBL_PRIM); }
uvec3 triIdx(Mesh m, uint prim) { uint64_t a = m.idx + 12ul * triNo(m, prim); return uvec3(U32(a).v, U32(a + 4ul).v, U32(a + 8ul).v); }
vec3 triIdxPos(Mesh m, uint prim, uint corner) { return V3(m.pos + 12ul * U32(m.idx + 4ul * (3u * triNo(m, prim) + corner)).v).v; }
uint triMatWord(Mesh m, uint prim) { return U32(m.triMat + 4ul * triNo(m, prim)).v; }
uint64_t triNrm(Mesh m, uint prim) { return m.nrm + 12ul * triNo(m, prim); }
uvec3 attrIndices(Attr a, Mesh m, uint prim) {
    prim = triNo(m, prim);
    return a.domain == 0u ? triIdx(m, prim) : a.domain == 1u ? uvec3(3u * prim, 3u * prim + 1u, 3u * prim + 2u) : a.domain == 2u ? uvec3(prim) : a.domain == 4u ? uvec3(CurveRef(m.curve + 20ul * triIdx(m, prim).x).c.curve) : uvec3(0);
}
// A UV footprint or a tangent needs the three corners, without interpolation.
// Fetch them once, including for packed colors and non-UV attributes.
vec2 attrXY(Attr a, uint i) {
    if ((a.type & 8u) != 0u) return unpackUnorm4x8(U32(a.data + 4ul * i).v).xy;
    uint n = a.type & 7u;
    if (n == 1u) return vec2(F32(a.data + 4ul * i).v, 0);
    return V2(a.data + 4ul * (i * n)).v;
}
void attrEdges(Attr a, Mesh m, uint prim, out vec2 e1, out vec2 e2) {
    uvec3 ix = attrIndices(a, m, prim); vec2 c = attrXY(a, ix.x);
    e1 = attrXY(a, ix.y) - c; e2 = attrXY(a, ix.z) - c;
}
// Interpolated attribute, vec4 (missing components 0, alpha 1).
vec4 fetchAttrAt(Attr a, Mesh m, uint prim, vec2 b) {
    uint n = a.type & 7u; uvec3 ix = attrIndices(a, m, prim);
    vec4 r = vec4(0, 0, 0, 1); vec3 w = vec3(1.0 - b.x - b.y, b.x, b.y);
    if (a.type == 2u) return vec4(w.x * V2(a.data + 8ul * ix.x).v + w.y * V2(a.data + 8ul * ix.y).v + w.z * V2(a.data + 8ul * ix.z).v, 0, 1);
    if ((a.type & 8u) != 0u) { r = vec4(0); for (int k = 0; k < 3; k++) r += w[k] * unpackUnorm4x8(U32(a.data + 4ul * ix[k]).v); return r; }
    for (uint c = 0u; c < n; c++) { float s = 0.0; for (int k = 0; k < 3; k++) s += w[k] * F32(a.data + 4ul * (ix[k] * n + c)).v; r[c] = s; }
    return r;
}
bool findAttr(Mesh m, uint name, out Attr a) {
    if (name == 0u) { if (m.uvAttr == NONE) return false; a = AttrRef(m.attrs + 24ul * m.uvAttr).a; return true; }
    for (uint i = 0u; i < m.attrCount; i++) { a = AttrRef(m.attrs + 24ul * i).a; if (a.name == name) return true; }
    return false;
}
#endif
