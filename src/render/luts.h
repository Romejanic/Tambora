// BSDF lookup tables: baked once per context on the GPU, then bound through Frame.luts. Layout: shaders/shared/lut_layout.h.
#pragma once
#include "core/gpu.h"
#include "core/graph.h"
namespace tb {
struct Luts {
    static Buffer bake(Gpu& g, Graph& graph); // caller owns the buffer (Gpu::destroy)
};
} // namespace tb
