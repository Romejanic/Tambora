// AMD FidelityFX Super Resolution 3.1, upscaler only, for the 3D view: the picture is rendered smaller, and what the frames before showed fills in the pixels between.
// Runs in place of the temporal antialiasing (rt_taa.comp) and on every graphics card. This file does what ffx_fsr3upscaler.cpp of FidelityFX SDK 1.1.4 does
// (textures, constants, order of the passes; Copyright (C) 2024 Advanced Micro Devices, Inc., MIT licence, third_party/ffx_fsr3/LICENSE.txt) with Tambora's own graph, shader
// store and bindless textures; AMD's shaders are used unchanged (shaders/passes/fsr3.comp).
#include "render/renderer.h"
#include "render/upscale.h"
#include <cmath>
#include <cstdlib>
#include <cstring>
namespace tb {
using namespace gpu;
void Upscaler::create(Gpu& g, uint32_t w_, uint32_t h_, uint32_t W_, uint32_t H_, bool alpha_) {
    release(g); w = w_; h = h_; W = W_; H = H_; alpha = alpha_; const uint32_t hw = (w + 1) / 2, hh = (h + 1) / 2; const VkFormat F4 = VK_FORMAT_R16G16B16A16_SFLOAT, F2 = VK_FORMAT_R16G16_SFLOAT, F1 = VK_FORMAT_R16_SFLOAT, U1 = VK_FORMAT_R8_UNORM, D = VK_FORMAT_R32_SFLOAT;
    struct Def { VkFormat f; uint32_t w, h; const char* name; };
    const Def def[FI_COUNT] = {{F4, w, h, "upscaler: colour"}, {D, w, h, "upscaler: depth"}, {U1, w, h, "upscaler: changed light"}, {F2, w, h, "upscaler: motion"}, {D, w, h, "upscaler: nearest depth"}, {VK_FORMAT_R8G8B8A8_UNORM, w, h, "upscaler: masks"},
        {U1, w, h, "upscaler: accumulation"}, {U1, w, h, "upscaler: accumulation"}, {F1, w, h, "upscaler: brightness"}, {F1, w, h, "upscaler: brightness"}, {F4, w, h, "upscaler: brightness history"}, {F4, w, h, "upscaler: brightness history"},
        {F1, w, h, "upscaler: farthest depth"}, {U1, hw, hh, "upscaler: shading change"}, {U1, W, H, "upscaler: new locks"}, {F1, hw, hh, "upscaler: farthest depth, half size"},
        {F2, hw, hh, "upscaler: pyramid"}, {F2, (hw + 1) / 2, (hh + 1) / 2, "upscaler: pyramid"}, {F2, (hw + 3) / 4, (hh + 3) / 4, "upscaler: pyramid"}, {F4, W, H, "upscaler: picture"}, {F4, W, H, "upscaler: picture"}};
    try {
        for (uint32_t k = 0; k < FI_COUNT; k++) {
            img[k] = g.image(def[k].w, def[k].h, def[k].f, VK_IMAGE_USAGE_STORAGE_BIT | VK_IMAGE_USAGE_SAMPLED_BIT, def[k].name); tex[k] = slot[k] = ~0u;
            tex[k] = g.addTexture(img[k]); slot[k] = g.addStorageImage(img[k]);
        }
        frame = g.buffer(sizeof(FsrFrame), "upscaler constants", Mem::Upload); view = g.buffer(VkDeviceSize(W) * H * 8, "upscaled picture"); aux = g.buffer(32 + 8ull * ((w + 63) / 64) * ((h + 63) / 64), "upscaler: frame info"); prevDepth = g.buffer(4ull * w * h, "upscaler: depth moved back");
        if (alpha) for (auto& b : cover) b = g.buffer(4ull * W * H, "upscaler: coverage");
        g.submit([&](VkCommandBuffer c) {
            const VkClearColorValue zero{}; const VkImageSubresourceRange all{VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1};
            Gpu::barrierAll(c); for (auto& i : img) vkCmdClearColorImage(c, i.img, VK_IMAGE_LAYOUT_GENERAL, &zero, 1, &all); for (Buffer* b : {&view, &aux, &prevDepth, &cover[0], &cover[1]}) if (*b) vkCmdFillBuffer(c, b->buf, 0, VK_WHOLE_SIZE, 0); Gpu::barrierAll(c); });
    } catch (...) { release(g); throw; }
    fresh = true;
}
void Upscaler::release(Gpu& g) {
    for (uint32_t k = 0; k < FI_COUNT; k++) if (img[k]) { if (tex[k] != ~0u) g.removeTexture(tex[k], false); if (slot[k] != ~0u) g.removeStorageImage(slot[k]); g.destroy(img[k]); }
    for (Buffer* b : {&frame, &view, &aux, &prevDepth, &cover[0], &cover[1]}) g.destroy(*b); w = h = W = H = 0; fresh = true;
}

void Renderer::rtUpscale(bool changed) {
    RtState& S = *rt_; Upscaler& U = S.up; const uint32_t W = set_.outputWidth, H = set_.outputHeight; const bool alpha = f_.flags & FR_TRANSPARENT_FILM; // rtLive() made sure of the size
    if (U.w != w_ || U.h != h_ || U.W != W || U.H != H || U.alpha != alpha) U.create(g_, w_, h_, W, H, alpha);
    const bool reset = U.fresh || S.age == 0; if (reset) { U.frames = 0; U.phases = float(Upscaler::phaseCount(w_, W)); U.jitterPrev = {-f_.jitter.x, -f_.jitter.y}; } U.fresh = false;
    static const char* sharpEnv = std::getenv("TAMBORA_FSR_SHARPNESS"); /* 0 to 1, for measurements */ const float sharp = sharpEnv ? (float)std::atof(sharpEnv) : set_.upscaleSharpness;
    FsrFrame q{}; q.color = S.color.addr; q.view = U.view.addr; q.aux = U.aux.addr; q.prevDepth = U.prevDepth.addr; q.alpha = U.cover[U.turn].addr; q.alphaPrev = U.cover[U.turn ^ 1].addr;
    q.render = {w_, h_}; q.shown = {W, H}; q.jitter = {-f_.jitter.x, -f_.jitter.y}; q.jitterPrev = U.jitterPrev; const vec4 fr = f_.cam.frustum; const float hx = std::abs(fr.y - fr.x) / 2, hy = std::abs(fr.w - fr.z) / 2;
    q.toView = {-1e-9f, 1, hx, hy}; q.jitterCount = U.phases; q.tanHalfFov = hx; q.deltaTime = 1.f / 30; q.frameIndex = float(U.frames); q.exposure = f_.exposure; q.sharpness = std::exp2(-(2 - 2 * std::min(sharp, 1.f))); // FsrRcasCon
    q.flags = (reset ? FSR_RESET : 0) | (changed ? FSR_CHANGED : 0) | (alpha ? FSR_ALPHA : 0) | (std::getenv("TAMBORA_FSR_RAW") ? 0 : FSR_CLEAN) /* for measurements */; q.imgMv = S.slot[RtState::Mv]; q.imgZ = S.slot[RtState::Z]; q.imgConf = S.slot[RtState::Conf]; q.cur = U.turn; std::memcpy(q.tex, U.tex, sizeof q.tex); std::memcpy(q.img, U.slot, sizeof q.img);
    std::memcpy(U.frame.mapped, &q, sizeof q); Push pu{}; pu.p[0] = U.frame.addr; const uint32_t now = U.turn, was = now ^ 1;
    // reads and writes by image: k reads, ~k writes
    auto pass = [&](const char* name, const char* sh, uint32_t gx, uint32_t gy, std::initializer_list<uint32_t> images, std::initializer_list<Graph::Ref> buffers) {
        std::vector<Graph::Ref> u(buffers); for (uint32_t k : images) { const bool out = k >= FI_COUNT; u.push_back(Graph::r(U.img[out ? ~k : k], out ? Use::CompW : Use::CompR)); }; const VkPipeline p = pipe(sh);
        gr_.pass(name, std::move(u), [=, this](VkCommandBuffer c) { bind(c, p, pu); vkCmdDispatch(c, gx, gy, 1); });
    };
    auto R = [](const Buffer& b, Use u) { return Graph::r(b, u); }; auto I = [&](int k) { return Graph::r(S.img[k], Use::CompR); }; const uint32_t rx = (w_ + 7) / 8, ry = (h_ + 7) / 8, ox = (W + 7) / 8, oy = (H + 7) / 8, tx = (w_ + 63) / 64, ty = (h_ + 63) / 64;
    const uint32_t acc = FI_ACC + now, accOld = FI_ACC + was, luma = FI_LUMA + now, lumaOld = FI_LUMA + was, hist = FI_HIST + now, histOld = FI_HIST + was, up = FI_UP + now, upOld = FI_UP + was;
    pass("upscale: inputs", "fsr3.comp", rx, ry, {~FI_COLOR, ~FI_DEPTH, ~FI_REACT, ~acc, ~accOld, ~luma, ~lumaOld, ~hist, ~histOld}, {R(S.color, Use::CompR), I(RtState::Z), I(RtState::Conf), R(U.prevDepth, Use::CompW), R(U.aux, Use::CompRW)});
    pass("upscale: prepare", "fsr3.comp:PREPARE", rx, ry, {FI_COLOR, FI_DEPTH, ~FI_MOTION, ~FI_NEAREST, ~FI_FARTHEST, ~luma}, {I(RtState::Mv), R(U.prevDepth, Use::CompRW)});
    pass("upscale: brightness", "fsr3.comp:LUMA", tx, ty, {luma, FI_FARTHEST, ~FI_FAR1}, {R(U.aux, Use::CompRW)});
    pass("upscale: pyramid", "fsr3.comp:PYRAMID", tx, ty, {luma, lumaOld, FI_MOTION, ~FI_MIP, ~(FI_MIP + 1), ~(FI_MIP + 2)}, {R(U.aux, Use::CompRW)});
    pass("upscale: shading change", "fsr3.comp:SHADING", ((w_ + 1) / 2 + 7) / 8, ((h_ + 1) / 2 + 7) / 8, {FI_MIP, FI_MIP + 1, FI_MIP + 2, ~FI_SHADING}, {});
    pass("upscale: reactivity", "fsr3.comp:REACT", rx, ry, {FI_MOTION, FI_NEAREST, FI_REACT, accOld, FI_SHADING, luma, ~FI_MASKS, ~FI_LOCKS, ~acc}, {R(U.prevDepth, Use::CompR)});
    pass("upscale: instability", "fsr3.comp:INSTABILITY", rx, ry, {FI_MASKS, FI_MOTION, histOld, FI_FAR1, luma, ~hist, ~FI_FARTHEST}, {R(U.aux, Use::CompR)});
    if (alpha) pass("upscale: coverage", "fsr3.comp:ALPHA", ox, oy, {FI_MOTION}, {R(S.color, Use::CompR), R(U.cover[was], Use::CompR), R(U.cover[now], Use::CompW)});
    const Graph::Ref cover = R(alpha ? U.cover[now] : U.aux, Use::CompR);
    pass("upscale: accumulate", sharp > 0 ? "fsr3.comp:ACCUMULATE_SHARP" : "fsr3.comp:ACCUMULATE", ox, oy, {FI_MASKS, FI_MOTION, upOld, FI_FAR1, luma, FI_FARTHEST, FI_COLOR, ~up, ~FI_LOCKS}, {cover, R(U.view, Use::CompW)});
    if (sharp > 0) pass("upscale: sharpen", "fsr3.comp:SHARPEN", (W + 15) / 16, (H + 15) / 16, {up}, {cover, R(U.view, Use::CompW)});
    U.turn ^= 1; U.frames++; U.jitterPrev = q.jitter;
}
} // namespace tb
