#include "render/luts.h"
#include "shared/lut_layout.h"
#include "shared/types.h"
#include <algorithm>
#include <cmath>
#include <cstring>
#include <vector>
namespace tb {
static const float kSheen[] = {
#include "render/sheen_ltc.inc"
};
static_assert(sizeof kSheen == 3 * gpu::LUT_N * gpu::LUT_N * 4 && gpu::LUT_SHEEN + 3 * gpu::LUT_N * gpu::LUT_N == gpu::LUT_FILM && gpu::LUT_FILM + 6 * gpu::LUT_FILM_N == gpu::LUT_ANISO && gpu::LUT_ANISO + gpu::LUT_AN * gpu::LUT_AN * gpu::LUT_AQ * gpu::LUT_AP == gpu::LUT_ANISOG && gpu::LUT_ANISOG + 2 * gpu::LUT_GZ * gpu::LUT_GP * gpu::LUT_GQ * gpu::LUT_GN * gpu::LUT_GN == gpu::LUT_SIZE);

static const float kCmf[81][3] = {
#include "render/cie_cmf.inc"
};
// Fourier transform of the linear Rec.709 matching functions over the phase w = 2 pi OPD (flat spectrum in wavelength, normalised to 1 at w = 0, as Cycles).
// On the CPU: 512 x 400 terms take a few milliseconds, while the driver needed 14 s to compile the same loop in a shader.
static std::vector<float> filmTable() {
    static const double M[3][3] = {{3.2404542, -1.5371385, -0.4985314}, {-0.9692660, 1.8760108, 0.0415560}, {0.0556434, -0.2040259, 1.0572252}};
    constexpr int kSteps = 400; std::vector<double> rgb(kSteps * 3), inv(kSteps); double n[3] = {};
    for (int i = 0; i < kSteps; i++) {
        double x = (i + 0.5) * 80.0 / kSteps; int j = std::min(int(x), 79); double f = x - j, c[3]; inv[i] = 1.0 / (380.0 + 5.0 * x);
        for (int k = 0; k < 3; k++) c[k] = kCmf[j][k] * (1 - f) + kCmf[j + 1][k] * f;
        for (int k = 0; k < 3; k++) n[k] += rgb[i * 3 + k] = M[k][0] * c[0] + M[k][1] * c[1] + M[k][2] * c[2];
    }
    std::vector<float> t(6 * gpu::LUT_FILM_N);
    for (uint32_t e = 0; e < gpu::LUT_FILM_N; e++) {
        double w = 60000.0 * e / (gpu::LUT_FILM_N - 1), re[3] = {}, im[3] = {};
        for (int i = 0; i < kSteps; i++) { double c = std::cos(w * inv[i]), s = std::sin(w * inv[i]); for (int k = 0; k < 3; k++) { re[k] += rgb[i * 3 + k] * c; im[k] -= rgb[i * 3 + k] * s; } }
        for (int k = 0; k < 3; k++) { t[6 * e + 2 * k] = float(re[k] / n[k]); t[6 * e + 2 * k + 1] = float(im[k] / n[k]); }
    }
    return t;
}

Buffer Luts::bake(Gpu& g, Graph& graph) {
    using namespace gpu;
    struct Push { uint64_t frame, p[10]; uint u[8]; } pc{};
    struct Job { uint cells, samples; } jobs[] = {{LUT_N * LUT_N, 4096}, {2 * LUT_N * LUT_N * LUT_N, 1024}, {2 * LUT_N * LUT_N + LUT_N, 16384}, {LUT_AN * LUT_AN * LUT_AQ * LUT_AP, 2048}, {2 * LUT_GZ * LUT_GP * LUT_GQ * LUT_GN * LUT_GN, 1024}};
    Buffer b = g.buffer(LUT_SIZE * 4, "bsdf luts"); VkPipeline p = VK_NULL_HANDLE;
    try {
        p = makeCompute(g, "bake_luts.comp"); g.write(b, LUT_SHEEN * 4, kSheen, sizeof kSheen); auto film = filmTable(); g.write(b, LUT_FILM * 4, film.data(), film.size() * 4); pc.p[0] = b.addr;
        graph.pass("bake luts", {Graph::r(b, Use::CompW)}, [&](VkCommandBuffer c) { // jobs write disjoint ranges: no barrier between them
            vkCmdBindPipeline(c, VK_PIPELINE_BIND_POINT_COMPUTE, p); vkCmdBindDescriptorSets(c, VK_PIPELINE_BIND_POINT_COMPUTE, g.pipeLayout, 0, 1, &g.set, 0, nullptr);
            for (uint j = 0; j < 5; j++) { pc.u[0] = j; pc.u[1] = jobs[j].samples; pc.u[2] = 0; vkCmdPushConstants(c, g.pipeLayout, VK_SHADER_STAGE_ALL, 0, sizeof pc, &pc); vkCmdDispatch(c, (jobs[j].cells + 63) / 64, 1, 1); }
        });
        graph.execute();
    } catch (...) { if (p) vkDestroyPipeline(g.dev, p, nullptr); g.destroy(b); throw; }
    vkDestroyPipeline(g.dev, p, nullptr); return b;
}
} // namespace tb
