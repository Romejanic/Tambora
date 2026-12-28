// Layout of the BSDF lookup-table buffer (Frame.luts), shared by C++ (src/render/luts.cpp), the bake shader and bsdf_fresnel.glsl.
// Every entry is a 32-bit float; offsets are counted in floats. Baked by shaders/passes/bake_luts.comp except the sheen and film blocks (written by luts.cpp).
// Axes (same parameterisation as Cycles): rough = sqrt(alpha), mu = y*y with y linear, ior: F0 = z^4 (z = ((ior-1)/(ior+1))^0.5),
// all linear over [0,1] with LUT_N entries; storage order is [z][mu][rough][channel], rough varies fastest.
#ifndef TB_LUT_LAYOUT_H
#define TB_LUT_LAYOUT_H
#ifdef __cplusplus
#include <cstdint>
namespace tb { namespace gpu { typedef uint32_t uint;
#endif
const uint LUT_N = 32u;
const uint LUT_GGX = 0u;            // [mu][rough] vec4: E = directional albedo of white GGX; s5 = mean of (1-c)^5 / E; s6 = mean of c(1-c)^6 / E; 0
const uint LUT_GLASS = 4096u;       // [side][z][mu][rough] vec2: E = albedo of white rough glass (R+T), s = (F_mean - F0)/(1 - F0) of the reflection alone; side 0: ior >= 1, side 1: 1/ior
const uint LUT_EAVG = 135168u;      // [rough] cosine average of E
const uint LUT_GLASS_EAVG = 135200u;// [side][z][rough] cosine average of glass E
const uint LUT_SHEEN = 137248u;     // [channel A,B,albedo][rough][cos] LTC fit of Zeltner et al. 2022, table from Cycles (Apache-2.0); cos is linear here
const uint LUT_FILM = 140320u;      // [i][rgb] vec2(re, im): Fourier transform of the RGB matching functions over optical path difference, i/511 = 2 pi OPD / 60000 nm
const uint LUT_FILM_N = 512u;
const uint LUT_ANISO = 143392u;     // [phi][q][mu][rough] E of anisotropic white GGX; sizes below; rough = sqrt(larger alpha), q = sqrt(smaller/larger alpha), mu = y*y, phi axis = |cos| of the azimuth from the rougher direction
const uint LUT_AN = 16u, LUT_AQ = 12u, LUT_AP = 5u; // mu and rough; q; phi
const uint LUT_ANISOG = 158752u;    // [side][z][phi][q][mu][rough] E of anisotropic white glass (R+T), axes as LUT_ANISO and LUT_GLASS
const uint LUT_GN = 12u, LUT_GQ = 8u, LUT_GP = 4u, LUT_GZ = 8u; // mu and rough; q; phi; z
const uint LUT_SIZE = 232480u;      // floats
#ifdef __cplusplus
}}
#endif
#endif
