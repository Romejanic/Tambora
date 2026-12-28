// Inputs of curve_tess.comp, shared by C++ (src/scene/curves.cpp) and GLSL. Scalar layout.
#ifndef TB_CURVE_TYPES_H
#define TB_CURVE_TYPES_H
#include "shared/types.h"
#ifdef __cplusplus
namespace tb { namespace gpu {
#endif
struct CurveTess {
    uint64_t points, pointsNext, radii;       // control points: vec3, vec3 (0 = static), float
    uint64_t firstRing, curveOf, offsets;     // uint per control point: its first ring, its curve ; uint[curves + 1]: first control point of each curve
    uint64_t intercept, materials;            // float per control point ; uint per curve (0 = slot 0)
    uint64_t idx, pos, posNext, triMat, curve; // outputs, see Mesh
    uint64_t verts, inds;                     // build input: vec3 or VkAabbPositionsKHR ; uint[3] per triangle
    uint pointCount, curveCount, ringCount, segCount;
    uint linear, sides; float kappa, time;    // sides 0: two crossed strips
};
const uint CURVE_CAP = 3u;                    // extra rings of a round end (thick linear)
#ifdef __cplusplus
}}
#endif
#endif
