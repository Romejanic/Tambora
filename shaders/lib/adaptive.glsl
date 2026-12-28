// Adaptive sampling state, one record per pixel. Samples are split into two classes that each hold whole Sobol pairs, so both halves stay well distributed
// (the split by index bits follows the sample classes of progressive multi-jittered sequences, Christensen et al. 2018, section 5).
#ifndef TB_ADAPTIVE_GLSL
#define TB_ADAPTIVE_GLSL
layout(buffer_reference, scalar, buffer_reference_align = 4) buffer AdaptRef { AdaptPx a; };
layout(buffer_reference, scalar, buffer_reference_align = 4) buffer RestRef { RestPx a; };
layout(buffer_reference, scalar, buffer_reference_align = 4) buffer RestLightRef { RestLight a; };
const uint64_t SZ_ADAPT = 20ul, SZ_REST = 28ul, SZ_REST_LIGHT = 60ul;
uint64_t restLight(uint i) { return F.rest + SZ_REST * uint64_t(F.width * F.height) + SZ_REST_LIGHT * i; }
bool sampleClass(uint k) { return (bitCount(k & 0xaaaaaaaau) & 1) == 0; }
bool restDone(uint i) { return F.rest != 0ul && RestRef(F.rest + SZ_REST * i).a.count != 0u; }
bool sharpDone(uint i) { return F.adapt != 0ul && AdaptRef(F.adapt + SZ_ADAPT * i).a.count != 0u; }
bool pixelDone(uint i) { return sharpDone(i) && (F.rest == 0ul || restDone(i)); }
// Samples behind the film value of a pixel. `total`: frames rendered so far
uint pixelSamples(uint i, uint total) { uint n = F.adapt == 0ul ? 0u : AdaptRef(F.adapt + SZ_ADAPT * i).a.count; return max(n == 0u ? total : n, 1u); }
#endif
