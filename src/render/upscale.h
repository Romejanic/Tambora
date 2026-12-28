// Textures and history of the FSR 3.1 upscaler (upscale.cpp)
#pragma once
#include "core/gpu.h"
#include "shared/fsr_types.h"
namespace tb {
struct Upscaler {
    uint32_t w = 0, h = 0, W = 0, H = 0, turn = 0, frames = 0; bool fresh = true, alpha = false; float phases = 0; gpu::vec2 jitterPrev{}; // render size, shown size ; frames: since the history began
    Image img[gpu::FI_COUNT]; uint32_t tex[gpu::FI_COUNT], slot[gpu::FI_COUNT]; Buffer frame, view, aux, prevDepth, cover[2]; // cover: coverage of a transparent film at the shown size
    static uint32_t phaseCount(uint32_t w, uint32_t W) { const float r = float(W) / float(w); return std::max(uint32_t(8 * r * r), 8u); } // jittered positions before they repeat: AMD's ffxFsr3UpscalerGetJitterPhaseCount
    void create(Gpu& g, uint32_t w, uint32_t h, uint32_t W, uint32_t H, bool alpha); void release(Gpu& g);
};
}
