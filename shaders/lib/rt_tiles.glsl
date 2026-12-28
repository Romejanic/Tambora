// Light lists per 8 x 8 screen tile, after the "visible light lists" of Unreal's MegaLights (Narkowicz and Costa, SIGGRAPH 2025 Advances course).
// rt_tiles.comp builds them at the end of a frame from the light samples that were found unblocked there (the pixel's own and those of its
// spatial partners) plus last frame's list. The next frame, rt_di_init draws half the light candidates of a pixel from the list of its tile
// (reprojected, one of the four nearest picked at random by bilinear weights) and a fixed share from the table of all lights, so lights that
// become visible are found and every light keeps a density above zero. Candidates of both kinds are weighted with the sum of both densities
// (multiple importance resampling, balance heuristic). The resampling target of lights not on the list is scaled by RT.tileHidden.
// It defaults to one because the list can be far shorter than the set of visible lights.
// A list: up to TL_CAP lights and a pick table of 64 slots, each holding one of them; a light's density is its share of the slots.
#ifndef TB_RT_TILES_GLSL
#define TB_RT_TILES_GLSL
#include "lib/reservoir.glsl"
const uint TL_CAP = 32u, TL_SLOTS = 64u, TL_WORDS = 96u, TL_NONE = 0xffffffu;
const uint TL_IDS = 0u, TL_W = 32u, TL_PICK = 64u, TL_CNT = 80u, TL_N = 88u; // words: light ids ; weights (float) ; slot -> entry (bytes) ; slots of each entry (bytes) ; entries
uint tlWord(uint tile, uint k) { return U32(RT.tiles + 4ul * (uint64_t(tile) * TL_WORDS + k)).v; }
uint tlByte(uint tile, uint base, uint k) { return tlWord(tile, base + k / 4u) >> (8u * (k & 3u)) & 255u; }
uint tlCount(uint tile) { return min(tlWord(tile, TL_N), TL_CAP); }
float tlPdf(uint tile, uint id) { uint n = tlCount(tile); for (uint e = 0u; e < n; e++) if (tlWord(tile, TL_IDS + e) == id) return float(tlByte(tile, TL_CNT, e)) / float(TL_SLOTS); return 0.0; }

// The list a pixel draws from: tile, candidates from the whole scene (kg) and from the list (kt). K = kg + kt.
struct TilePick { uint tile, kg, kt; };
TilePick tileOfPixel(uint i, uint K) { TilePick t; uint v = U32(RT.tileOf + 4ul * uint64_t(i)).v; t.tile = v & TL_NONE; t.kg = min(v >> 24, K); t.kt = t.tile == TL_NONE ? 0u : K - t.kg; if (t.kt == 0u) { t.tile = TL_NONE; t.kg = K; } return t; }
// Expected number of candidates that pick light `id` at pixel i: K x (the light's pick density). MIS weights of the first vertex use it.
float pickCount(uint i, uint id) {
    uint K = F.lightCandidates; float g = lightPickPdf(id); if ((RT.flags & RTF_LISTS) == 0u) return g * float(K);
    TilePick t = tileOfPixel(i, K); return g * float(t.kg) + (t.kt > 0u ? float(t.kt) * tlPdf(t.tile, id) : 0.0);
}
// Candidate k of K. Strata 0 .. kg-1 come from the table of all lights, the rest from the list. cnt: the candidate's pickCount ; v: factor on its target
uint tileCandidate(TilePick t, uint k, vec2 cp, out float cnt, out float v) {
    v = 1.0;
    if (k < t.kg) { float pp; uint id = aliasPick(F.lightAlias, F.aliasCount, (float(k) + cp.x) / float(t.kg), fract(cp.y + 0.61803398875 * float(k)), pp); float pt = t.kt > 0u ? tlPdf(t.tile, id) : 1.0; cnt = pp * float(t.kg) + (t.kt > 0u ? float(t.kt) * pt : 0.0); if (pt == 0.0) v = uintBitsToFloat(RT.tileHidden); return id; }
    uint m = k - t.kg, s = min(uint((float(m) + cp.x) / float(t.kt) * float(TL_SLOTS)), TL_SLOTS - 1u), e = tlByte(t.tile, TL_PICK, s), id = tlWord(t.tile, TL_IDS + e);
    if (id >= F.aliasCount) { cnt = 0.0; return NONE; } cnt = lightPickPdf(id) * float(t.kg) + float(t.kt) * float(tlByte(t.tile, TL_CNT, e)) / float(TL_SLOTS); return id;
}
#endif
