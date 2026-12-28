// tbTestBsdf: runs shaders/passes/bsdf_test.comp. Used by tests/test_bsdf.py only.
#include "context.h"
#include "render/luts.h"
#include "shared/lut_layout.h"
#include "shared/types.h"
#include <algorithm>
#include <chrono>
#include <cstring>
using namespace tb;

void tbContext::testBsdf(uint32_t mode, const void* cases, uint32_t count, uint32_t samples, uint32_t w, uint32_t h, uint32_t cols, uint32_t seed, float* out, uint32_t words, float* ms) {
    constexpr uint32_t kCase = 256, kGroups = 16, kBatch = 32; // mode 0: 16 groups x 64 invocations x samples per case
    static const char* kShader[] = {"bsdf_test.comp:INTEGRATE", "bsdf_test.comp:FUZZ", "bsdf_test.comp:RECIPROCITY", "bsdf_test.comp:IMAGE", "", "bsdf_test.comp:IMAGE"};
    const uint64_t need = mode == 0 ? uint64_t(count) * 800 : mode == 1 ? 32 : mode == 2 ? uint64_t(count) * 4 : mode == 3 || mode == 5 ? uint64_t(w) * h * 4 : gpu::LUT_SIZE;
    if (mode > 5 || words < need || need == 0 || ((mode == 3 || mode == 5) && (cols == 0 || w / cols == 0))) throw Error(Err::BadArgument, "bad test arguments");
    if (mode == 0 && !gpu.caps.atomicFloat) throw Error(Err::NoDevice, "test needs float atomics");
    auto now = [] { return std::chrono::steady_clock::now(); }; auto since = [&](auto t) { return std::chrono::duration<float, std::milli>(now() - t).count(); };
    auto gpuMs = [&](const char* n) { for (auto& t : graph.timings()) if (t.name == n) return (float)t.ms; return 0.f; };
    Buffer luts{}, frame{}, in{}, res{}; VkPipeline p = VK_NULL_HANDLE;
    auto clean = [&] { if (p) vkDestroyPipeline(gpu.dev, p, nullptr); gpu.destroy(luts); gpu.destroy(frame); gpu.destroy(in); gpu.destroy(res); };
    try {
        graph.resetTimings(); auto t0 = now(); luts = Luts::bake(gpu, graph); ms[3] = since(t0); ms[2] = gpuMs("bake luts");
        if (mode == 4) { gpu.read(luts, 0, out, gpu::LUT_SIZE * 4); ms[0] = ms[1] = 0; clean(); return; }
        gpu::Frame f{}; f.luts = luts.addr; f.seed = seed; frame = gpu.uploadBytes(&f, sizeof f, "test frame"); in = gpu.uploadBytes(cases && count ? cases : &f, cases && count ? size_t(count) * kCase : 16, "bsdf cases");
        res = gpu.buffer(words * 4ull, "bsdf results"); t0 = now(); p = makeCompute(gpu, kShader[mode]); ms[1] = since(t0);
        struct Push { uint64_t frame, p[10]; uint32_t u[8]; } pc{}; pc.frame = frame.addr; pc.p[0] = in.addr; pc.p[1] = res.addr;
        graph.pass("clear", {Graph::r(res, Use::XferW)}, [&](VkCommandBuffer c) { vkCmdFillBuffer(c, res.buf, 0, VK_WHOLE_SIZE, 0); });
        auto run = [&](uint32_t first, uint32_t n, uint32_t spp, uint32_t sd, uint32_t gx, uint32_t gy) {
            graph.pass("bsdf test", {Graph::r(in, Use::CompR), Graph::r(luts, Use::CompR), Graph::r(res, Use::CompRW)}, [&, first, n, spp, sd, gx, gy](VkCommandBuffer c) {
                vkCmdBindPipeline(c, VK_PIPELINE_BIND_POINT_COMPUTE, p); vkCmdBindDescriptorSets(c, VK_PIPELINE_BIND_POINT_COMPUTE, gpu.pipeLayout, 0, 1, &gpu.set, 0, nullptr);
                const uint32_t u[8] = {mode, first, n, spp, w, h, cols, sd}; std::memcpy(pc.u, u, sizeof u); vkCmdPushConstants(c, gpu.pipeLayout, VK_SHADER_STAGE_ALL, 0, sizeof pc, &pc); vkCmdDispatch(c, gx, gy, 1);
            });
            graph.execute(); // one submission per batch keeps the GPU responsive for others
        };
        if (mode == 0 || mode == 2) for (uint32_t i = 0; i < count; i += kBatch) { uint32_t n = std::min(kBatch, count - i); run(i, n, samples, seed, kGroups, n); }
        else if (mode == 1) run(0, 0, samples, seed, 4096, 1);
        else for (uint32_t s = 0; s < samples; s += 64) run(0, count, std::min(64u, samples - s), seed + s, (w * h + 63) / 64, 1);
        ms[0] = gpuMs("bsdf test"); gpu.read(res, 0, out, words * 4ull);
    } catch (...) { clean(); throw; }
    clean();
}
