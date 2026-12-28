// Participating media: media stack, boundary walk, coefficients, bounds grids.
// A medium is a VolumeInst index. A path carries the set of media around it (16 x 16 bit, 0xffff = free). Boundaries are found by a ray query against
// F.vtlas, which holds only objects with a volume. Entering and leaving are idempotent, and the last crossing before a point alone decides whether
// the point is inside a closed mesh; so each walk starts a little before the ray origin, which makes it immune to origin offsets and coplanar faces.
#ifndef TB_VOLUME_GLSL
#define TB_VOLUME_GLSL
#include "lib/surface.glsl"
layout(buffer_reference, scalar, buffer_reference_align = 8) buffer VolRef { VolumeInst v; };
layout(buffer_reference, scalar, buffer_reference_align = 8) readonly buffer VolGridRef { VolumeGrid g; };
VolRef volRef(uint i) { return VolRef(F.volumes + 128ul * inTable(i, F.volumeLast, TBL_VOLUME)); }
const uint HIT_SCATTERED = 0xfffffffeu; // HitRec.inst: the path scattered in a medium before it reached the hit
const float T_INF = 1e30;
float em1(float x) { return x < 1e-3 ? x * (1.0 - 0.5 * x) : 1.0 - exp(-x); } // 1 - exp(-x)
vec3 em1v(vec3 x) { return vec3(em1(x.x), em1(x.y), em1(x.z)); }
vec3 em1Over(vec3 s, float d) { vec3 r; for (int c = 0; c < 3; c++) r[c] = s[c] * d < 1e-6 ? min(d, 1e8) : em1(s[c] * d) / s[c]; return r; } // integral of exp(-s t) over [0, d]
float avg3v(vec3 v) { return (v.x + v.y + v.z) / 3.0; }

// --- media stack ---
const uint MST = 16u; const uint64_t SZ_STACK = 32ul;
uint gSt[8]; uint gN; // packed pairs, dense in [0, gN)
uint stGet(uint i) { return (gSt[i >> 1] >> ((i & 1u) * 16u)) & 0xffffu; }
void stSet(uint i, uint v) { uint s = (i & 1u) * 16u; gSt[i >> 1] = (gSt[i >> 1] & ~(0xffffu << s)) | (v << s); }
void stClear() { for (uint i = 0u; i < 8u; i++) gSt[i] = 0xffffffffu; gN = 0u; }
void stLoad(uint64_t a) { gN = 0u; for (uint i = 0u; i < 8u; i++) { uint v = U32(a + 4ul * i).v; gSt[i] = v; gN += ((v & 0xffffu) != 0xffffu ? 1u : 0u) + ((v >> 16) != 0xffffu ? 1u : 0u); } }
void stStore(uint64_t a) { for (uint i = 0u; i < 8u; i++) RwU32(a + 4ul * i).v = gSt[i]; }
void stCross(uint e, bool enter) {
    uint at = gN; for (uint i = 0u; i < gN; i++) if (stGet(i) == e) { at = i; break; }
    if (enter) { if (at == gN && gN < MST) { stSet(gN, e); gN++; } } else if (at < gN) { gN--; stSet(at, stGet(gN)); stSet(gN, 0xffffu); }
}
// which medium does triangle `prim` of `inst` bound? NONE: none
uint volOf(uint inst, uint prim) {
    Instance I = getInst(inst); if (I.volumeMat == NONE) return NONE; uint e = I.volumeMat + (triMatWord(getMesh(I.mesh), prim) & 0xffffu); return volRef(e).v.pc == NONE ? NONE : volRef(e).v.canon;
}

#ifdef VOL_WALK
#extension GL_EXT_ray_query : require
// --- boundary walk: crossings in order of (t, instance, primitive), fetched in batches ---
const uint WB = 8u, WALK_MAX = 4096u, WALK_BATCHES = 32u;
vec3 wO, wD; float wEnd, wBack; float wT[WB]; uint wI[WB], wP[WB]; uint wN, wAt, wBatch; float wLT; uint wLI, wLP; bool wMore;
float volEps(vec3 P) { return max(max(maxc(abs(P)), 1.0) * 6e-7, F.sceneRadius * 1e-6); } // = offsetOrigin
bool wLess(float t, uint i, uint p, float t2, uint i2, uint p2) { return t != t2 ? t < t2 : i != i2 ? i < i2 : p < p2; }
void walkInit(vec3 O, vec3 D, float t0, float t1) { // crossings in (t0 - margin, t1)
    wBack = 200.0 * volEps(O + D * min(t0, 1e6)); wO = O - D * wBack; wD = D; wEnd = min(t1, T_INF) + wBack; wN = wAt = wBatch = 0u; wLT = t0; wLI = wLP = 0u; wMore = F.vtlas != 0ul && finite3(wO) && finite3(wD) && dot(D, D) > 0.5 && wEnd > t0; 
}
void walkFetch() {
    wN = wAt = 0u; wMore = wMore && wBatch < WALK_BATCHES; if (!wMore) return; bool first = wBatch == 0u; wBatch++; uint n = 0u; bool over = false;
    rayQueryEXT q; rayQueryInitializeEXT(q, accelerationStructureEXT(F.vtlas), gl_RayFlagsNoOpaqueEXT, 255u, wO, first ? wLT : wLT * (1.0 - 1e-6), wD, wEnd);
    while (rayQueryProceedEXT(q)) {
        if (++n > WALK_MAX) { rayQueryTerminateEXT(q); break; }
        float t = rayQueryGetIntersectionTEXT(q, false); uint i = rayQueryGetIntersectionInstanceCustomIndexEXT(q, false), p = rayQueryGetIntersectionPrimitiveIndexEXT(q, false) | (rayQueryGetIntersectionFrontFaceEXT(q, false) ? 0x80000000u : 0u);
        if (!first && !wLess(wLT, wLI, wLP, t, i, p)) continue;
        if (wN == WB) { over = true; if (!wLess(t, i, p, wT[WB - 1u], wI[WB - 1u], wP[WB - 1u])) continue; wN--; }
        uint k = wN; for (; k > 0u && wLess(t, i, p, wT[k - 1u], wI[k - 1u], wP[k - 1u]); k--) { wT[k] = wT[k - 1u]; wI[k] = wI[k - 1u]; wP[k] = wP[k - 1u]; }
        wT[k] = t; wI[k] = i; wP[k] = p; wN++;
    }
    wMore = over; if (wN > 0u) { wLT = wT[wN - 1u]; wLI = wI[wN - 1u]; wLP = wP[wN - 1u]; }
}
// Next crossing; t is measured from the O given to walkInit. Call it from one place: the query is inlined.
bool walkNext(out float t, out uint e, out bool enter) {
    if (wAt >= wN) walkFetch(); if (wAt >= wN) return false;
    t = wT[wAt] - wBack; e = volOf(wI[wAt], wP[wAt] & 0x7fffffffu); enter = (wP[wAt] & 0x80000000u) != 0u; // facing is decided in object space, so mirrored instances need no care
    wAt++; return true;
}
#endif

// --- coefficients ---
#ifdef VOL_EVAL
uint gVolGrid, gVolGrids;
vec3 gVolRnd = vec3(0); uint gVolOne = 0u; // Principled Volume grids read from one random voxel of the filter instead of the filtered value: 1 all, 2 only the temperature
vec4 volAttr(uint h, vec4 missing, vec3 Pobj, bool one);
#define VM_NO_CLOSURES 1
#define VM_NO_RAYS 1
#define VM_SPEC_REGS 0
#define VM_SPEC_FAMILIES 1
#define VM_VOLUME_ATTR(hash, missing, sd) volAttr(hash, missing, (sd).Pobj, false)
#define VM_VOLUME_ATTR_CL(hash, missing, sd, temp) volAttr(hash, missing, (sd).Pobj, gVolOne == 1u || (temp && gVolOne == 2u))
#include "lib/vm.glsl"
// Grids are filtered linearly and empty outside. `one`: like Cycles, density, colour and temperature come from the same random voxel, so emission is averaged and not temperature (smooth flame edges)
vec4 volAttr(uint h, vec4 missing, vec3 Pobj, bool one) {
    for (uint i = 0u; i < gVolGrids; i++) { VolumeGrid g = VolGridRef(F.volumeGrids + 64ul * inTable(gVolGrid + i, F.gridLast, TBL_GRID)).g; g.tex = inTable(g.tex, MAX_TEX3D - 1u, TBL_TEX3D); if (g.name != h) continue; vec3 uv = xfPoint(g.toUv, Pobj); if (one) { vec3 dim = vec3(textureSize(nonuniformEXT(sampler3D(uTex3D[nonuniformEXT(g.tex)], uSmp[4])), 0)); uv = (floor(uv * dim - 0.5 + gVolRnd) + 0.5) / dim; } vec4 v = textureLod(nonuniformEXT(sampler3D(uTex3D[nonuniformEXT(g.tex)], uSmp[4])), uv, 0.0); return g.components == 1u ? vec4(v.xxx, 1) : vec4(v.rgb, g.components == 4u ? v.a : 1.0); }
    return missing;
}
// Runs the volume program of medium e at P (world) / Pobj (object space). Contains the interpreter: one call site per shader.
VolumeCoeffs volEval(uint e, vec3 P, vec3 Pobj, vec3 D, uint pathFlags, uint depth) {
    VolumeInst v = volRef(e).v; gVolGrid = v.firstGrid; gVolGrids = v.gridCount; ShadeData s; s.P = P; s.Pobj = Pobj; s.N = s.Ng = s.I = -D; s.Nobj = vec3(0, 0, 1); s.dPdx = s.dPdy = vec3(0); s.bary = s.dbdx = s.dbdy = vec2(0);
    s.inst = v.inst; s.prim = 0u; s.mesh = v.inst == NONE ? NONE : getInst(v.inst).mesh; s.material = v.material; s.backface = false; s.time = F.shutterTime; s.volumeDensity = vec3(0); s.rayLength = 0.0; s.coneWidth = 0.0;
    s.pathFlags = pathFlags; s.depth = depth; s.diffuseDepth = s.glossyDepth = s.transparentDepth = s.transmitDepth = 0u;
    VolumeCoeffs c = vmVolume(v.pc, s); c.sigmaA = max(c.sigmaA, vec3(0)) * v.scale; c.sigmaS = max(c.sigmaS, vec3(0)) * v.scale; c.emission = max(c.emission, vec3(0)) * v.scale;
    if (!finite3(c.sigmaA)) c.sigmaA = vec3(0); if (!finite3(c.sigmaS)) c.sigmaS = vec3(0); if (!finite3(c.emission)) c.emission = vec3(0); return c;
}
#endif

// --- heterogeneous media of the current interval: rays in bounds-grid space ---
const uint MAX_HET = 6u;
uint hE[MAX_HET]; vec3 hO[MAX_HET], hD[MAX_HET]; uint hN;
vec3 cA, cS, cE; // sums over the homogeneous media of the current stack
Affine volToObject(uint inst) { if (inst == NONE) return Affine(vec4(1, 0, 0, 0), vec4(0, 1, 0, 0), vec4(0, 0, 1, 0)); return getInst(inst).toObject; } // the table holds the pose of the running sample
void volSetup(vec3 O, vec3 D) { // splits the stack
    hN = 0u; cA = cS = cE = vec3(0);
    for (uint i = 0u; i < gN; i++) {
        uint e = stGet(i); VolumeInst v = volRef(e).v; if ((v.flags & VOL_HETERO) == 0u) { cA += v.sigmaA; cS += v.sigmaS; cE += v.emission; continue; }
        if (hN == MAX_HET) continue; Affine m = volToObject(v.inst); hE[hN] = e; hO[hN] = (xfPoint(m, O) - v.lo) * v.cells; hD[hN] = xfVec(m, D) * v.cells; hN++;
    }
}
// Address of the cell at c. In whole numbers once more: what clamp makes of a NaN is up to the card
uint64_t volCellAt(VolumeInst v, vec3 c) { uvec3 n = uvec3(v.resX, v.resY, v.resZ), u = min(uvec3(c), n - 1u); return v.bounds + 16ul * uint64_t(u.x + n.x * (u.y + n.y * u.z)); }
// Bounds of the heterogeneous media at distance t (scalar over the colour channels) and the distance where they change
vec2 volCell(float t, float tEnd, out float tx) {
    vec2 b = vec2(0); tx = tEnd; float nudge = max(t, 1.0) * 4e-7;
    for (uint k = 0u; k < hN; k++) {
        VolumeInst v = volRef(hE[k]).v; vec3 res = vec3(v.resX, v.resY, v.resZ), o = hO[k], d = hD[k], p = o + d * (t + nudge);
        if ((v.flags & VOL_WORLD) != 0u && (minc(p) < 0.0 || minc(res - p) < 0.0)) { // outside the world grid: one large cell up to the grid
            vec3 i = 1.0 / mix(d, vec3(1e-20), lessThan(abs(d), vec3(1e-20))), a = -o * i, c = (res - o) * i; float n = maxc(min(a, c)), f = minc(max(a, c)); b += vec2(0, v.maxAll); if (n < f && n > t) tx = min(tx, n + nudge); continue;
        }
        vec3 c = clamp(floor(p), vec3(0), res - 1.0); b += V2(volCellAt(v, c)).v;
        for (int a = 0; a < 3; a++) if (abs(d[a]) > 1e-12) { float q = (c[a] + (d[a] > 0.0 ? 1.0 : 0.0) - o[a]) / d[a]; if (q > t + nudge) tx = min(tx, q); }
    }
    tx = min(max(tx, t + nudge), tEnd); return b;
}
#endif
