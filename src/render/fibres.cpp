// Raster of curves and point clouds: vertices are pulled in curve.vert, no vertex or index buffers.
#include "renderer.h"

namespace tb {
using namespace gpu;

GfxDesc Renderer::fibreDesc(bool cloud, bool shadow, bool back, bool alpha, const std::vector<uint32_t>& spec) {
    GfxDesc d; d.vert = std::string("curve.vert") + (cloud ? shadow ? ":POINT_SHADOW" : ":POINT" : shadow ? ":SHADOW" : ""); d.depth = VK_FORMAT_D32_SFLOAT; if (!shadow) d.color = {VK_FORMAT_R32G32_UINT};
    const std::string kind = alpha ? shadow ? "SHADOW_ALPHA" : back ? "BACK" : "ALPHA" : shadow ? "SHADOW" : ""; // opaque strands need no fragment shader in a shadow map
    if (cloud) d.frag = "curve.frag:POINT" + (kind.empty() ? "" : "_" + kind); else if (kind != "SHADOW") d.frag = "curve.frag" + (kind.empty() ? "" : ":" + kind);
    d.spec = spec; return d;
}
void Renderer::drawFibres(VkCommandBuffer c, const Scene::DrawList& l, size_t i, uint32_t tile, VkDeviceAddress frame, uint32_t first, uint32_t count) {
    const auto& dr = l.draws[i]; const MeshRes& m = sc_.meshes[dr.mesh]; const bool shadow = &l == &sc_.lists[Scene::ListShadow], back = &l == &sc_.lists[Scene::ListBack], cloud = m.rec.flags & MESH_POINTS, alpha = l.alpha[i];
    GfxDesc d = fibreDesc(cloud, shadow, back, alpha, alpha ? alphaSpec() : std::vector<uint32_t>{});
    std::string key = d.vert + "|" + d.frag; for (uint32_t s : d.spec) key += "/" + std::to_string(s);
    auto& p = pipes_[key]; if (!p) p = raster(key, d);
    Push pu{}; pu.frame = frame; pu.p[0] = sc_.bRemap.addr; pu.u[0] = dr.mesh; pu.u[1] = tile; pu.u[2] = m.lod >= 6 ? m.lod : 0; bind(c, p, pu, VK_PIPELINE_BIND_POINT_GRAPHICS);
    const uint32_t per = cloud || m.lod < 6 ? 6 : 6 * m.lod, most = 0xffffffu / per * per; // long meshes in several draws, u[3] = first primitive
    for (uint64_t f = 0, n = (uint64_t)m.rec.triCount * per; f < n; f += most) { pu.u[3] = uint32_t(f / per); vkCmdPushConstants(c, g_.pipeLayout, VK_SHADER_STAGE_ALL, 0, sizeof pu, &pu); vkCmdDraw(c, (uint32_t)std::min<uint64_t>(most, n - f), count, 0, first); }
}
} // namespace tb
