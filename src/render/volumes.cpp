// Passes for participating media. They run only when the scene has a volume; scenes without one keep their exact pass list.
#include "renderer.h"
#include "realtime.h"
#include <algorithm>
#include <cmath>
#include <cstdlib>

namespace tb {
using namespace gpu;

void Renderer::mediumInit(const Push& pu) {
    Push p = pu; p.p[6] = stacks_.addr + sBase_ * 32; p.u[0] = sc_.hasVolume && sc_.cameraInVolume(f_.cam.lensRadius + f_.cam.nearClip * 4); full("media at the camera", "pt_medium_init.comp", p, {Graph::r(paths_, Use::CompR), Graph::r(stacks_, Use::CompW)});
}
void Renderer::mediumStacks(const Push& pu, const Buffer& queue, const Buffer& paths) {
    Push p = pu; p.p[1] = paths.addr; p.p[2] = queue.addr; p.p[6] = stacks_.addr; p.u[1] = sc_.mediaCameraOnly; indirect("media at path starts", "pt_medium_init.comp:QUEUE", p, 3, {Graph::r(queue, Use::CompR), Graph::r(paths, Use::CompR), Graph::r(stacks_, Use::CompW)});
}
void Renderer::mediumStep(const Push& pu, const Buffer& in, const Buffer& out, const Buffer& hits, const Buffer& paths, const Buffer& film) {
    Push p = pu; p.p[2] = in.addr; p.p[4] = out.addr; p.p[5] = shadow_.addr; p.p[6] = stacks_.addr; p.p[7] = stacksNee_.addr; p.u[1] = sc_.mediaCameraOnly; p.u[2] = passThrough_; static const bool marchGlow = std::getenv("TAMBORA_GLOW_MARCH") != nullptr; p.u[3] = marchGlow; // for comparisons: glowing media by collisions, as before
    indirect("volumes", "pt_volume.comp", p, 3, {Graph::r(in, Use::CompR), Graph::r(hits, Use::CompRW), Graph::r(paths, Use::CompRW), Graph::r(out, Use::CompW), Graph::r(shadow_, Use::CompW), Graph::r(film, Use::CompRW), Graph::r(stacks_, Use::CompRW), Graph::r(stacksNee_, Use::CompRW)}, volSpec());
}
void Renderer::mediumShadow(const Push& pu) {
    Push p = pu; p.p[6] = stacks_.addr; p.p[7] = stacksNee_.addr; indirect("volume shadows", "pt_vshadow.comp", p, 1, {Graph::r(shadow_, Use::CompRW), Graph::r(stacks_, Use::CompR), Graph::r(stacksNee_, Use::CompR)}, volSpec());
}

// Tiers 1 and 2, media that absorb or scatter: how much of the first surface they leave (RT.medT), their own light, and the rays they scatter on.
void Renderer::mediumSplit() {
    RtState& S = *rt_; auto R = [](const Buffer& b, Use u) { return Graph::r(b, u); }; Push p{}; p.p[0] = hits_.addr; p.p[1] = paths_.addr; p.p[3] = counters_.addr; mediumInit(p);
    p.p[4] = qB_.addr; p.p[5] = shadow_.addr; p.p[6] = stacks_.addr; p.p[7] = stacksNee_.addr; p.p[8] = S.medPaths.addr;
    full("media before the surface", "pt_volume.comp:SPLIT", p, {R(hits_, Use::CompR), R(paths_, Use::CompRW), R(qB_, Use::CompW), R(counters_, Use::CompRW), R(shadow_, Use::CompW), R(film_, Use::CompRW), R(stacks_, Use::CompRW), R(stacksNee_, Use::CompW), R(S.medPaths, Use::CompW), R(S.medT, Use::CompW)}, volSpec());
}

// Tiers 1 and 2: the media in front of the first surface, marched as in tier 0. What lies behind the first surface belongs to the paths.
void Renderer::cameraMedia() {
    tier0Volumes(); Push p{}; p.p[0] = hits_.addr; p.p[2] = volHalf_.addr; const bool rays = dims() && set_.indirect != 0; // set by tier0Volumes as well
    if (rays) { std::swap(frame_, rt_->frameGlow); passThrough_ = true; rtWavefront("fog", rt_->medPaths, qB_, 0, rt_->fog, 2, true); passThrough_ = false; std::swap(frame_, rt_->frameGlow);
        const Buffer &cur = rt_->fogHist[rt_->flip], &old = rt_->fogHist[rt_->flip ^ 1]; Push q{}; q.frame = frameAddr(); q.p[0] = rt_->fog.addr; q.p[1] = volHalf_.addr; q.p[2] = old.addr; q.p[3] = cur.addr; const VkPipeline f = pipe("rt_fog.comp");
        gr_.pass("fog light", {Graph::r(rt_->fog, Use::CompR), Graph::r(volHalf_, Use::CompR), Graph::r(old, Use::CompR), Graph::r(cur, Use::CompW)}, [=, this](VkCommandBuffer c) { bind(c, f, q); vkCmdDispatch(c, ((w_ + 1) / 2 + 7) / 8, ((h_ + 1) / 2 + 7) / 8, 1); }); p.p[5] = cur.addr; }
    if (dims()) { std::vector<Graph::Ref> u = {Graph::r(hits_, Use::CompR), Graph::r(volHalf_, Use::CompR), Graph::r(rt_->medT, Use::CompW), Graph::r(rt_->glow, Use::CompW)}; if (rays) u.push_back(Graph::r(rt_->fogHist[rt_->flip], Use::CompR)); if (tileCount_) u.push_back(Graph::r(atlas_, Use::CompR)); full("media over the picture", "t0_volume.comp:DIM", p, u, volSpec()); return; } // real time
    full("media over the picture", "t0_volume.comp:FILL", p, {Graph::r(hits_, Use::CompR), Graph::r(volHalf_, Use::CompR), Graph::r(film_, Use::CompRW)}, volSpec());
}

// Tier 0: boundaries into per-pixel crossing lists at half resolution, then the march. t0_composite lays the result over the picture.
void Renderer::tier0Volumes() {
    const uint32_t hw = (w_ + 1) / 2, hh = (h_ + 1) / 2; const VkDeviceSize n = (VkDeviceSize)hw * hh; const bool raster = f_.cam.type <= CAM_ORTHO && !(set_.tier && (f_.flags & FR_MOTION)); if (!volHalf_) volHalf_ = g_.buffer(n * 44, "volume march"); if (raster && !kbuf_) kbuf_ = g_.buffer(n * (4 + 12 * 8), "media crossings");
    if (raster) {
        gr_.pass("clear crossings", {Graph::r(kbuf_, Use::XferW)}, [=, this](VkCommandBuffer c) { vkCmdFillBuffer(c, kbuf_.buf, 0, n * 4, 0); });
        GfxDesc d = kbufDesc(); auto& po = pipes_["vol_kbuf"]; if (!po) po = Renderer::raster("vol_kbuf", d); const VkPipeline pl = po;
        const VkDeviceAddress frame = frameAddr(); if (!sc_.lists[Scene::ListVolume].draws.empty()) gr_.pass("media boundaries", {Graph::r(kbuf_, Use::GfxRW)}, [=, this](VkCommandBuffer c) {
            VkRenderingInfo ri{VK_STRUCTURE_TYPE_RENDERING_INFO}; ri.renderArea.extent = {hw, hh}; ri.layerCount = 1; vkCmdBeginRendering(c, &ri); VkViewport v{0, 0, w_ * 0.5f, h_ * 0.5f, 0, 1}; VkRect2D s{{0, 0}, {hw, hh}}; vkCmdSetViewport(c, 0, 1, &v); vkCmdSetScissor(c, 0, 1, &s);
            drawList(c, sc_.lists[Scene::ListVolume], pl, VK_NULL_HANDLE, 0, frame, kbuf_.addr); vkCmdEndRendering(c);
        });
    }
    Push p{}; p.p[0] = hits_.addr; p.p[1] = raster ? kbuf_.addr : 0; p.p[2] = volHalf_.addr; std::vector<Graph::Ref> u = {Graph::r(hits_, Use::CompR), Graph::r(volHalf_, Use::CompW)}; if (raster) u.push_back(Graph::r(kbuf_, Use::CompR)); if (tileCount_ && (!set_.tier || dims())) u.push_back(Graph::r(atlas_, Use::CompR));
    if (set_.tier && dims() && set_.indirect != 0) { p.p[3] = counters_.addr; p.p[4] = rt_->medPaths.addr; p.p[5] = qB_.addr; u.push_back(Graph::r(counters_, Use::CompRW)); u.push_back(Graph::r(rt_->medPaths, Use::CompW)); u.push_back(Graph::r(qB_, Use::CompW)); }
    full("volume march", raster ? "t0_volume.comp" : "t0_volume.comp:RQ", p, u, volSpec());
}
} // namespace tb
