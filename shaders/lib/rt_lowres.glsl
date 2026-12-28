// Lighting at half resolution (RTF_LOWRES, after the downsampled sampling of MegaLights): in each 2 x 2 block one pixel, chosen anew every frame
// (a different phase per block, all four in four frames), resamples lights, traces shadow and G rays and is shaded. The others (SF_OFF) take
// the light of an alike lit pixel nearby, divided by its albedo and multiplied by their own (rt_lowres.comp), so textures stay sharp.
// A pixel with no alike lit pixel within two pixels (thin wires, edges) is lit itself. Spatial reuse pairs blocks, temporal reuse finds
// the pixel that was lit last frame.
#ifndef TB_RT_LOWRES_GLSL
#define TB_RT_LOWRES_GLSL
#include "lib/reservoir.glsl"
bool lowres() { return (RT.flags & RTF_LOWRES) != 0u; }
uvec2 lowBlocks() { return (uvec2(F.width, F.height) + 1u) / 2u; }
uvec2 litPixel(uvec2 b, uint frame) { // the pixel of block b that is lit in `frame`
    const uvec2 o[4] = uvec2[4](uvec2(0, 0), uvec2(1, 1), uvec2(1, 0), uvec2(0, 1)); return min(2u * b + o[(frame + hash2(b.x, b.y)) & 3u], uvec2(F.width, F.height) - 1u);
}
bool lowLit(uvec2 px, uint frame) { return litPixel(px >> 1u, frame) == px; }
// Sample index of the lighting: a pixel is lit once in every four frames 4k .. 4k+3, so k numbers its lit frames without gaps. Indices that
// share their lowest bits would sit in one corner of the low-discrepancy sequence. The tail paths get it through their frame constants.
uint litIndex() { return lowres() ? F.sampleIndex >> 2 : F.sampleIndex; }
// Spatial partner k: blocks are paired as pixels are at full resolution (an involution), then each block stands for its lit pixel
int pairOfLit(ivec2 px, uint k) {
    if (!lowres()) return pairOf(px, k); uvec2 b = uvec2(px) >> 1u; if (litPixel(b, RT.frame) != uvec2(px)) return -1; // a pixel lit because nothing alike was near has no partners
    int j = pairOf(ivec2(b), k); if (j < 0) return -1; uvec2 q = uvec2(uint(j) % F.width, uint(j) / F.width); if (any(greaterThanEqual(q, lowBlocks()))) return -1;
    uvec2 p = litPixel(q, RT.frame); return int(p.y * F.width + p.x);
}
// Temporal reuse: pixel `at` of the previous frame, or the one of its block that was lit then
int litBefore(ivec2 c, int at) { if (!lowres() || (surfFlags(SURF(RT.surfPrev, at)) & SF_OFF) == 0u) return at; uvec2 p = litPixel(uvec2(c) >> 1u, RT.frame - 1u); return int(p.y * F.width + p.x); }
// How much a lit pixel b at offset d may lend its light to a, 0: not at all. Same surface: normals and the plane agree.
float lowWeight(Surf a, Surf b, vec2 d) {
    uint fa = surfFlags(a), fb = surfFlags(b); if ((fb & SF_VALID) == 0u || ((fa ^ fb) & (SF_TRANSMITS | SF_GI | SF_LIT)) != 0u) return 0.0;
    float n = dot(unpackN(a.N), unpackN(b.N)), g = dot(unpackN(a.Ng), unpackN(b.Ng)), z = abs(dot(unpackN(a.Ng), b.P - a.P)) / max(0.01 * a.t, 1e-6); if (n < 0.9 || g < 0.8 || z > 1.0) return 0.0;
    return exp(-0.5 * dot(d, d)) * sqr(sqr(n)) * (1.0 - z * z) + 1e-6;
}
#endif
