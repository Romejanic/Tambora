// Constants of the FSR 3.1 upscaler (src/render/upscale.cpp, shaders/passes/fsr3.comp). Same rules as types.h.
#ifndef TB_FSR_TYPES_H
#define TB_FSR_TYPES_H
#ifdef __cplusplus
#include "shared/types.h"
namespace tb { namespace gpu {
#endif
// Images: sampled and storage slots of each. MIP*: levels of the shading change pyramid (AMD's shaders read three of the six they make, the last one only serves the reduction: FsrFrame.aux)
const uint FI_COLOR = 0u, FI_DEPTH = 1u, FI_REACT = 2u, FI_MOTION = 3u, FI_NEAREST = 4u, FI_MASKS = 5u, FI_ACC = 6u, FI_LUMA = 8u, FI_HIST = 10u, FI_FARTHEST = 12u, FI_SHADING = 13u, FI_LOCKS = 14u, FI_FAR1 = 15u, FI_MIP = 16u, FI_UP = 19u, FI_COUNT = 21u; // ACC, LUMA, HIST, UP: two each
struct FsrFrame {
    uint64_t color, view, aux, prevDepth, alpha, alphaPrev; // color: the composed picture at render size ; view: packed half4 at the size of the view (shown), what tbReadView hands out ; aux: vec4 frame info, uint counter, 3 unused, then the last pyramid level ; alpha: transparent film only
    uvec2 render, shown;
    vec2 jitter, jitterPrev;                                // AMD's sign: opposite to Frame.jitter
    vec4 toView;                                            // depth as stored here (1 / distance) to distance, and the half sizes of the view at distance 1
    float jitterCount, tanHalfFov, deltaTime, frameIndex, exposure, sharpness; uint flags, imgMv, imgZ, imgConf;
    uint cur, pad;                                          // cur: which of two images this frame writes
    uint tex[FI_COUNT], img[FI_COUNT];
};
const uint FSR_RESET = 1u, FSR_CHANGED = 2u, FSR_ALPHA = 4u, FSR_CLEAN = 8u;
#ifdef __cplusplus
static_assert(sizeof(FsrFrame) % 8 == 0);
}}
#endif
#endif
