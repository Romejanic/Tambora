// Half resolution volume result -> full resolution. Every frame the march follows another pixel of each 2x2 block, so the average covers all pixels.
#ifndef TB_VOLUME_UPSAMPLE_GLSL
#define TB_VOLUME_UPSAMPLE_GLSL
#include "lib/common.glsl"
struct VolHalf { vec3 L, T, E; float t, W; }; // scattered light, transmittance, emission, distance to the surface (1e30: none), share of the ray's light that media scatter
const uint64_t SZ_VOLHALF = 44ul;
layout(buffer_reference, scalar, buffer_reference_align = 4) buffer VolHalfRef { VolHalf h; };
ivec2 volHalfSize() { return ivec2((F.width + 1u) / 2u, (F.height + 1u) / 2u); }
ivec2 volHalfPixel(ivec2 h) { uint k = (F.sampleIndex + F.seed) & 3u; return min(2 * h + ivec2(k == 1u || k == 3u ? 1 : 0, k == 1u || k == 2u ? 1 : 0), ivec2(F.width, F.height) - 1); }
VolHalf volUpsample(uint64_t buf, ivec2 px, float t, out float off) { // off: relative depth difference to the most similar neighbour
    off = 1e30; ivec2 sz = volHalfSize(), o = volHalfPixel(ivec2(0)), q = px - o, b = ivec2(q.x < 0 ? -1 : q.x / 2, q.y < 0 ? -1 : q.y / 2); vec2 f = vec2(q - 2 * b) * 0.5; VolHalf r = VolHalf(vec3(0), vec3(0), vec3(0), t, 0.0); float W = 0.0;
    for (int k = 0; k < 4; k++) {
        ivec2 c = ivec2(k & 1, k >> 1); vec2 g = mix(1.0 - f, f, vec2(c)); if (g.x * g.y <= 0.0) continue; ivec2 h = clamp(b + c, ivec2(0), sz - 1); VolHalf v = VolHalfRef(buf + SZ_VOLHALF * uint(h.y * sz.x + h.x)).h;
        float d = min(abs(v.t - t) / min(v.t, t), 1e6), w = g.x * g.y / (1e-4 + sqr(d * 20.0)); off = min(off, d); r.L += w * v.L; r.T += w * v.T; r.E += w * v.E; r.W += w * v.W; W += w;
    }
    r.L /= W; r.T /= W; r.E /= W; r.W /= W; return r;
}
#endif
