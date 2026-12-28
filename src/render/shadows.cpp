// Tier 0 shadow maps. Meshes are split into clusters of neighbouring triangles; the GPU decides per tile which clusters matter to a visible pixel and draws only those:
// in the view, not between texel centres, in front of a visible receiver, and not behind the large clusters drawn first (occlusion).
#include "renderer.h"
#include <algorithm>

namespace tb {
using namespace gpu;
namespace {
struct Chunk { uint32_t inst, box, firstTri, tris, perCluster, alpha, index; }; // as in shadow_cull.glsl
constexpr uint32_t kMaskWords = 1365, kMaxTiles = 64, kMaxClusters = 1u << 18, kStrandRun = 256; // kStrandRun: strand segments per cluster
} // namespace

// Chunk list and cluster bounds of everything that casts shadows; rebuilt when the draw lists change.
void Renderer::shadowClusters() {
    const auto& l = sc_.lists[Scene::ListShadow]; if (clusterVersion_ == sc_.listVersion) return;
    { // strands: runs of neighbouring segments per instance, culled like triangle clusters and drawn by curve.vert with one indirect draw per run
        std::vector<Chunk> ch; fslots_.clear(); fTotal_ = 0; uint32_t boxes = 0; std::vector<std::pair<uint32_t, uint32_t>> jobs; // mesh, first box
        for (uint32_t i = 0; i < l.draws.size(); i++) {
            const auto& d = l.draws[i]; const MeshRes& m = sc_.meshes[d.mesh]; const uint32_t segs = m.rec.triCount, c = (segs + kStrandRun - 1) / kStrandRun; if ((m.rec.flags & MESH_FIBRES) != MESH_CURVES || !c) continue;
            FibreSlot f{i, d.mesh, (uint32_t)ch.size(), 0, d.count * c, fTotal_, boxes}; jobs.push_back({d.mesh, boxes});
            for (uint32_t j = 0; j < d.count; j++) for (uint32_t k = 0; k < c; k += 64) ch.push_back({sc_.remap[d.first + j], boxes + k, k * kStrandRun, std::min(segs - k * kStrandRun, 64 * kStrandRun), kStrandRun, 0, d.first + j});
            f.chunks = (uint32_t)ch.size() - f.firstChunk; fTotal_ += f.cap; boxes += c; fslots_.push_back(f);
        }
        if (!ch.empty()) {
            auto fit = [&](Buffer& b, VkDeviceSize s, const char* nm) { if (b.size < s) { g_.destroy(b); b = g_.buffer(s, nm); } };
            fit(fchunks_, ch.size() * sizeof(Chunk), "strand chunks"); fit(fboxes_, boxes * 24ull, "strand bounds"); sc_.up.write(fchunks_, 0, ch.data(), ch.size() * sizeof(Chunk)); sc_.up.flush();
            Push pu{}; pu.frame = frameAddr(); pu.p[1] = fboxes_.addr; pu.u[3] = kStrandRun; const VkPipeline p = pipe("shadow_cull.comp:FBOXES"); std::vector<uint32_t> counts; for (auto& f : fslots_) counts.push_back(f.cap / l.draws[f.draw].count);
            gr_.pass("cluster bounds", {Graph::r(fboxes_, Use::CompW)}, [=, this](VkCommandBuffer c) { bind(c, p, pu); Push q = pu; for (size_t j = 0; j < jobs.size(); j++) { q.u[0] = jobs[j].first; q.u[1] = jobs[j].second; q.u[2] = counts[j]; vkCmdPushConstants(c, g_.pipeLayout, VK_SHADER_STAGE_ALL, 0, sizeof q, &q); vkCmdDispatch(c, (counts[j] + 31) / 32, 1, 1); } });
        }
    }
    uint32_t per = 128; uint64_t n = 0; for (;; per *= 2) { n = 0; for (auto& d : l.draws) if (!(sc_.meshes[d.mesh].rec.flags & MESH_FIBRES)) n += (uint64_t)d.count * ((sc_.meshes[d.mesh].rec.triCount + per - 1) / per); if (n <= std::max<uint64_t>(kMaxClusters, sc_.insts.size()) || per >= 1u << 16) break; }
    std::vector<Chunk> ch[2]; struct Job { uint32_t mesh, box, count, index; VkDeviceAddress open, close; }; std::vector<Job> jobs; uint32_t boxes = 0, tri = 0; clusters_[0] = clusters_[1] = 0;
    for (auto& d : l.draws) {
        if (sc_.meshes[d.mesh].rec.flags & MESH_FIBRES) continue; // strands and points: drawn by their own pipelines, see rasterShadows
        const uint32_t tris = sc_.meshes[d.mesh].rec.triCount, c = (tris + per - 1) / per; if (!c) continue; const MeshRes& mr = sc_.meshes[d.mesh]; const bool live = (mr.rec.flags & MESH_HAS_MOTION) && mr.basePos && mr.rec.posNext; jobs.push_back({d.mesh, boxes, c, tri, live ? mr.basePos : 0, live ? mr.rec.posNext : 0}); // a deforming mesh moves between its poses at shutter open and close
        for (uint32_t i = 0; i < d.count; i++) { const uint32_t id = sc_.remap[d.first + i], a = (sc_.insts[id].flags & (INST_HAS_ALPHA | INST_HAS_REFRACT)) != 0; clusters_[a] += c; for (uint32_t k = 0; k < c; k += 64) ch[a].push_back({id, boxes + k, k * per, std::min(tris - k * per, 64 * per), per, a, tri + k * per}); }
        boxes += c; tri += tris;
    }
    ch[0].insert(ch[0].end(), ch[1].begin(), ch[1].end()); chunkCount_ = (uint32_t)ch[0].size(); if (!chunkCount_) { clusterVersion_ = sc_.listVersion; return; }
    auto fit = [&](Buffer& b, VkDeviceSize s, const char* nm, VkBufferUsageFlags u = 0) { if (b.size < s) { g_.destroy(b); b = g_.buffer(s, nm, Mem::Device, u); } };
    fit(chunks_, chunkCount_ * sizeof(Chunk), "shadow chunks"); fit(boxes_, boxes * 24ull, "cluster bounds"); fit(shadowIdx_, tri * 12ull, "shadow indices", VK_BUFFER_USAGE_INDEX_BUFFER_BIT); sc_.up.write(chunks_, 0, ch[0].data(), chunkCount_ * sizeof(Chunk)); sc_.up.flush();
    Push pu{}; pu.frame = frameAddr(); pu.p[1] = boxes_.addr; pu.p[2] = shadowIdx_.addr; pu.u[3] = per; const VkPipeline p = pipe("shadow_cull.comp:BOXES");
    gr_.pass("cluster bounds", {Graph::r(boxes_, Use::CompW), Graph::r(shadowIdx_, Use::CompW)}, [=, this, jobs = std::move(jobs)](VkCommandBuffer c) { bind(c, p, pu); Push q = pu; for (auto& j : jobs) { q.u[0] = j.mesh; q.u[1] = j.box; q.u[2] = j.count; q.u[4] = j.index; q.p[3] = j.open; q.p[4] = j.close; vkCmdPushConstants(c, g_.pipeLayout, VK_SHADER_STAGE_ALL, 0, sizeof q, &q); vkCmdDispatch(c, (j.count + 31) / 32, 1, 1); } });
    clusterVersion_ = sc_.listVersion;
}

// After the visibility passes: hits_ and, with glass, hits1_ say where shadows are looked up.
void Renderer::rasterShadows(bool back) {
    if (!tileCount_) return; shadowClusters(); const uint32_t tiles = tileCount_, per = clusters_[0] + clusters_[1], opaqueMax = clusters_[0], alphaMax = clusters_[1], chunks = chunkCount_; const VkDeviceAddress frame = frameAddr();
    auto fit = [&](Buffer& b, VkDeviceSize s, const char* nm, VkBufferUsageFlags u = 0) { if (b.size < s) { g_.destroy(b); b = g_.buffer(s, nm, Mem::Device, u); } };
    fit(recv_, kMaxTiles * kMaskWords * 4, "shadow receivers"); fit(drawCounts_, kMaxTiles * 8, "shadow draw counts", VK_BUFFER_USAGE_INDIRECT_BUFFER_BIT); fit(draws_, std::max<VkDeviceSize>((VkDeviceSize)per * tiles * 20, 20), "shadow draws", VK_BUFFER_USAGE_INDIRECT_BUFFER_BIT);
    // strands drawn as clusters this frame: curve.vert takes the first segment from the vertex number, which must stay below 2^24 (as in drawFibres)
    struct Strands { uint32_t slot, mesh, vs, sides; bool alpha; }; std::vector<Strands> fs; const auto& sl = sc_.lists[Scene::ListShadow]; std::vector<uint8_t> fib(sl.draws.size()); bool anyFib = false;
    for (size_t i = 0; i < fib.size(); i++) anyFib |= fib[i] = (sc_.meshes[sl.draws[i].mesh].rec.flags & MESH_FIBRES) != 0;
    for (uint32_t k = 0; k < fslots_.size() && !std::getenv("TAMBORA_NO_STRAND_CLUSTERS"); k++) { const auto& f = fslots_[k]; const MeshRes& m = sc_.meshes[f.mesh]; const uint32_t vs = m.lod < 6 ? 6 : 6 * m.lod; if ((uint64_t)m.rec.triCount * vs > 0xffffffu) continue; fs.push_back({k, f.mesh, vs, m.lod >= 6 ? m.lod : 0, sl.alpha[f.draw] != 0}); fib[f.draw] = 0; }
    anyFib = std::find(fib.begin(), fib.end(), 1) != fib.end(); const uint32_t slots = (uint32_t)fslots_.size(), ftotal = fTotal_;
    if (!fs.empty()) { fit(fcounts_, kMaxTiles * slots * 4, "strand draw counts", VK_BUFFER_USAGE_INDIRECT_BUFFER_BIT); fit(fdraws_, (VkDeviceSize)ftotal * tiles * 20, "strand draws", VK_BUFFER_USAGE_INDIRECT_BUFFER_BIT); }
    gr_.pass("shadow receivers", {Graph::r(recv_, Use::XferW), Graph::r(drawCounts_, Use::XferW)}, [=, this](VkCommandBuffer c) { vkCmdFillBuffer(c, recv_.buf, 0, VK_WHOLE_SIZE, 0); vkCmdFillBuffer(c, drawCounts_.buf, 0, VK_WHOLE_SIZE, 0); });
    if (!fs.empty()) gr_.pass("shadow receivers", {Graph::r(fcounts_, Use::XferW)}, [=, this](VkCommandBuffer c) { vkCmdFillBuffer(c, fcounts_.buf, 0, VK_WHOLE_SIZE, 0); });
    {
        Push pm{}; pm.p[0] = hits_.addr; pm.p[1] = back ? hits1_.addr : 0; pm.p[2] = recv_.addr; std::vector<Graph::Ref> u = {Graph::r(hits_, Use::CompR), Graph::r(recv_, Use::CompRW)}; if (back) u.push_back(Graph::r(hits1_, Use::CompR)); full("shadow receivers", "t0_receivers.comp", pm, u);
        pm.frame = frame; const VkPipeline p = pipe("t0_receivers.comp:MIPS"); gr_.pass("shadow receivers", {Graph::r(recv_, Use::CompRW)}, [=, this](VkCommandBuffer c) { bind(c, p, pm); vkCmdDispatch(c, tiles, 1, 1); });
    }
    // Occlusion inside each view: the large opaque clusters are drawn first, the minimum depth of the result per block of texels (hzb_) then
    // drops every other cluster that lies wholly behind it. Such a cluster cannot change the map, so it is the same map, drawn with fewer triangles.
    const bool occl = chunks && !std::getenv("TAMBORA_NO_SHADOW_OCCLUSION"); const uint32_t res = tileRes_; std::vector<uint32_t> lv; // lv: cells per side of each level, the first 4 x 4 texels
    for (uint32_t n = (res + 3) / 4; occl; n = (n + 1) / 2) { lv.push_back(n); if (n == 1) break; }
    const uint32_t thr = 2048; // occluders: opaque clusters whose bounds cover this many texels (flat from 256 to 8192 in Junk Shop and Barbershop)
    uint32_t words = 0; for (uint32_t n : lv) words += n * n; if (occl) fit(hzb_, (VkDeviceSize)words * tiles * 4, "shadow occluders");
    auto cull = [&, frame](uint32_t phase) { // 0 all, 1 occluders, 2 the rest against hzb_
        Push pc{}; pc.frame = frame; pc.p[0] = chunks_.addr; pc.p[1] = boxes_.addr; pc.p[2] = recv_.addr; pc.p[3] = draws_.addr; pc.p[4] = drawCounts_.addr; pc.p[5] = phase == 2 ? hzb_.addr : 0; pc.u[1] = per; pc.u[2] = opaqueMax; pc.u[3] = f_.t0Flags & 2 ? 3 : 1; /* the soft filter reaches 0.08 of a tile */ pc.u[4] = phase; pc.u[5] = (uint32_t)lv.size() | thr << 8; pc.u[6] = words; pc.u[7] = res; const VkPipeline p = pipe("shadow_cull.comp");
        std::vector<Graph::Ref> u = {Graph::r(boxes_, Use::CompR), Graph::r(recv_, Use::CompR), Graph::r(draws_, Use::CompW), Graph::r(drawCounts_, Use::CompRW)}; if (phase == 2) u.push_back(Graph::r(hzb_, Use::CompR));
        if (chunks) gr_.pass("shadow cull", std::move(u), [=, this](VkCommandBuffer c) { bind(c, p, pc); Push q = pc; for (uint32_t k = 0; k < chunks; k += 65535) { q.u[0] = k; vkCmdPushConstants(c, g_.pipeLayout, VK_SHADER_STAGE_ALL, 0, sizeof q, &q); vkCmdDispatch(c, std::min(chunks - k, 65535u), tiles, 1); } });
        if (phase == 1 || fs.empty()) return; // strands are never occluders
        Push pf = pc; pf.p[0] = fchunks_.addr; pf.p[1] = fboxes_.addr; pf.p[3] = fdraws_.addr; pf.p[4] = fcounts_.addr; pf.u[1] = ftotal; const VkPipeline pp = pipe("shadow_cull.comp:FIBRE");
        std::vector<Graph::Ref> v = {Graph::r(fboxes_, Use::CompR), Graph::r(recv_, Use::CompR), Graph::r(fdraws_, Use::CompW), Graph::r(fcounts_, Use::CompRW)}; if (phase == 2) v.push_back(Graph::r(hzb_, Use::CompR));
        gr_.pass("shadow cull", std::move(v), [=, this](VkCommandBuffer c) { bind(c, pp, pf);
            for (const auto& f : fs) { const FibreSlot& s = fslots_[f.slot]; Push q = pf; q.u[2] = s.offset; q.p[6] = f.slot | (uint64_t)slots << 32; q.p[7] = f.vs;
                for (uint32_t k = 0; k < s.chunks; k += 65535) { q.u[0] = s.firstChunk + k; vkCmdPushConstants(c, g_.pipeLayout, VK_SHADER_STAGE_ALL, 0, sizeof q, &q); vkCmdDispatch(c, std::min(s.chunks - k, 65535u), tiles, 1); } } });
    };
    GfxDesc d = shadowDesc(3, {}); auto& po = pipes_["shadowCluster"]; if (!po) po = raster("shadowCluster", d);
    d = shadowDesc(4, alphaSpec()); std::string ka = "shadowClusterA"; for (uint32_t v : d.spec) ka += "/" + std::to_string(v); auto& pa = pipes_[ka]; if (!pa && alphaMax) pa = raster(ka, d); const VkPipeline o = po, a = pa;
    std::vector<VkPipeline> fp; for (const auto& f : fs) { GfxDesc g = fibreDesc(false, true, false, f.alpha, f.alpha ? alphaSpec() : std::vector<uint32_t>{}); std::string key = g.vert + "|" + g.frag; for (uint32_t v : g.spec) key += "/" + std::to_string(v); auto& p = pipes_[key]; if (!p) p = raster(key, g); fp.push_back(p); }
    const auto fibres = std::make_shared<const std::vector<std::vector<Run>>>(anyFib ? tileRuns(sl, true, nullptr, nullptr, &fib) : std::vector<std::vector<Run>>());
    auto draw = [&, frame](bool clear, bool last) {
        std::vector<Graph::Ref> u = {Graph::r(atlas_, Use::Depth), Graph::r(draws_, Use::Indirect), Graph::r(shadowIdx_, Use::GfxR), Graph::r(drawCounts_, Use::Indirect)}; if (last && !fs.empty()) { u.push_back(Graph::r(fdraws_, Use::Indirect)); u.push_back(Graph::r(fcounts_, Use::Indirect)); }
        gr_.pass("shadow maps", std::move(u), [=, this](VkCommandBuffer c) {
            VkRenderingAttachmentInfo z{VK_STRUCTURE_TYPE_RENDERING_ATTACHMENT_INFO}; z.imageView = atlas_.view; z.imageLayout = VK_IMAGE_LAYOUT_GENERAL; z.loadOp = clear ? VK_ATTACHMENT_LOAD_OP_CLEAR : VK_ATTACHMENT_LOAD_OP_LOAD; z.storeOp = VK_ATTACHMENT_STORE_OP_STORE;
            VkRenderingInfo ri{VK_STRUCTURE_TYPE_RENDERING_INFO}; ri.renderArea.extent = {tileGrid_ * tileRes_, tileGrid_ * tileRes_}; ri.layerCount = 1; ri.pDepthAttachment = &z; vkCmdBeginRendering(c, &ri); Push pu{}; pu.frame = frame;
            for (uint32_t k = 0; k < 2; k++) if (const uint32_t most = k ? alphaMax : opaqueMax; most && chunks) { // all opaque tiles first: one pipeline change
                bind(c, k ? a : o, pu, VK_PIPELINE_BIND_POINT_GRAPHICS); if (!k) vkCmdBindIndexBuffer(c, shadowIdx_.buf, 0, VK_INDEX_TYPE_UINT32);
                for (uint32_t t = 0; t < tiles; t++) {
                    const int x = int(t % tileGrid_ * tileRes_), y = int(t / tileGrid_ * tileRes_); VkViewport v{(float)x, (float)y, (float)tileRes_, (float)tileRes_, 0, 1}; VkRect2D s{{x, y}, {tileRes_, tileRes_}}; vkCmdSetViewport(c, 0, 1, &v); vkCmdSetScissor(c, 0, 1, &s);
                    pu.u[1] = t; vkCmdPushConstants(c, g_.pipeLayout, VK_SHADER_STAGE_ALL, 0, sizeof pu, &pu); (k ? vkCmdDrawIndirectCount : vkCmdDrawIndexedIndirectCount)(c, draws_.buf, ((VkDeviceSize)t * per + (k ? opaqueMax : 0)) * 20, drawCounts_.buf, t * 8 + k * 4, most, 20);
                }
            }
            if (last) for (size_t j = 0; j < fs.size(); j++) { // strand clusters
                const auto& f = fs[j]; Push q{}; q.frame = frame; q.p[0] = sc_.bRemap.addr; q.u[0] = f.mesh; q.u[2] = f.sides; bind(c, fp[j], q, VK_PIPELINE_BIND_POINT_GRAPHICS); const FibreSlot& s = fslots_[f.slot];
                for (uint32_t t = 0; t < tiles; t++) {
                    const int x = int(t % tileGrid_ * tileRes_), y = int(t / tileGrid_ * tileRes_); VkViewport v{(float)x, (float)y, (float)tileRes_, (float)tileRes_, 0, 1}; VkRect2D r{{x, y}, {tileRes_, tileRes_}}; vkCmdSetViewport(c, 0, 1, &v); vkCmdSetScissor(c, 0, 1, &r);
                    q.u[1] = t; vkCmdPushConstants(c, g_.pipeLayout, VK_SHADER_STAGE_ALL, 0, sizeof q, &q); vkCmdDrawIndirectCount(c, fdraws_.buf, ((VkDeviceSize)t * ftotal + s.offset) * 20, fcounts_.buf, ((VkDeviceSize)t * slots + f.slot) * 4, s.cap, 20);
                }
            }
            if (last && !fibres->empty()) for (uint32_t t = 0; t < tiles; t++) { // strands and points: whole instances, as tier0.cpp draws them
                const int x = int(t % tileGrid_ * tileRes_), y = int(t / tileGrid_ * tileRes_); VkViewport v{(float)x, (float)y, (float)tileRes_, (float)tileRes_, 0, 1}; VkRect2D s{{x, y}, {tileRes_, tileRes_}}; vkCmdSetViewport(c, 0, 1, &v); vkCmdSetScissor(c, 0, 1, &s);
                drawList(c, sc_.lists[Scene::ListShadow], VK_NULL_HANDLE, VK_NULL_HANDLE, t, frame, 0, &(*fibres)[t]);
            }
            vkCmdEndRendering(c);
        });
    };
    cull(occl ? 1 : 0);
    draw(true, !occl);
    if (occl) {
        Push ph{}; ph.frame = frame; ph.p[0] = hzb_.addr; ph.u[1] = res; ph.u[2] = words; ph.u[3] = tileGrid_; const VkPipeline p0 = pipe("shadow_hzb.comp"), p1 = pipe("shadow_hzb.comp:REDUCE");
        for (uint32_t l = 0, off = 0; l < lv.size(); off += lv[l] * lv[l], l++) {
            Push q = ph; q.u[0] = l; q.u[4] = off; q.u[5] = lv[l]; q.u[6] = l ? off - lv[l - 1] * lv[l - 1] : 0; q.u[7] = l ? lv[l - 1] : 0; const VkPipeline p = l ? p1 : p0; const uint32_t g = (lv[l] + 7) / 8;
            std::vector<Graph::Ref> u = {Graph::r(hzb_, l ? Use::CompRW : Use::CompW)}; if (!l) u.push_back(Graph::r(atlas_, Use::CompR));
            gr_.pass("shadow occluders", std::move(u), [=, this](VkCommandBuffer c) { bind(c, p, q); vkCmdDispatch(c, g, g, tiles); });
        }
        gr_.pass("shadow cull", {Graph::r(drawCounts_, Use::XferW)}, [=, this](VkCommandBuffer c) { vkCmdFillBuffer(c, drawCounts_.buf, 0, VK_WHOLE_SIZE, 0); });
        cull(2); draw(false, true);
    }
    glassTint();
}
void Renderer::freeShadows() { for (Buffer* b : {&chunks_, &boxes_, &shadowIdx_, &recv_, &draws_, &drawCounts_, &hzb_, &fchunks_, &fboxes_, &fdraws_, &fcounts_}) g_.destroy(*b); clusterVersion_ = 0; }
} // namespace tb
