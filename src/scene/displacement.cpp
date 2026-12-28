// True displacement: vertices move once, before the BLAS is built, so raster, shadow maps and rays share the result.
#include "scene.h"
#include <algorithm>
#include <cmath>
#include <cstring>
#include <cstdio>
#include <cstdlib>
namespace tb {
using namespace gpu;
struct Push { uint64_t frame = 0, p[10] = {}; uint32_t u[8] = {}; };
static uint64_t fnv(uint64_t h, const void* d, size_t n) { for (size_t i = 0; i < n; i++) h = (h ^ ((const uint8_t*)d)[i]) * 1099511628211ull; return h; }

// Back to the arrays as uploaded
void Scene::dropLive(MeshRes& m) {
    if (!m.live) return; g.destroy(m.live); g.destroy(m.extra); m.rec.pos = m.geo.addr + m.posOff; m.rec.posNext = m.geo.addr + m.nextOff; m.rec.nrm = m.baseNrm; m.rec.attrs = m.geo.addr + m.attrOff; m.rec.attrCount = m.attrCount; m.rec.flags &= ~(MESH_REST * !m.ownRest);
}
// Displaces every mesh whose materials, instance or geometry changed since the last time. Materials are on the GPU already, instances and meshes are not.
void Scene::displaceMeshes(const Buffer& luts) {
    std::vector<uint32_t> first(meshes.size(), ~0u); bool any = false; for (auto& m : mats) any |= m.pcDisplace != ~0u; for (auto& m : meshes) any |= m.displaceKey != 0; if (!any) return;
    for (uint32_t i = (uint32_t)insts.size(); i-- > 0;) first[insts[i].mesh] = i; // an instanced mesh is displaced as its first instance asks
    struct Job { uint32_t mesh, inst; }; std::vector<Job> jobs;
    for (uint32_t i = 0; i < meshes.size(); i++) {
        MeshRes& m = meshes[i]; if (!m.alive || first[i] == ~0u || (m.rec.flags & MESH_FIBRES)) continue; const Instance& I = insts[first[i]]; uint64_t h = 1469598103934665603ull; bool d = false;
        for (uint32_t s = 0; s < m.slotUsed.size(); s++) if (m.slotUsed[s]) { const uint32_t mi = matTable_[I.materialBase + s]; if (mats[mi].pcDisplace != ~0u) { d = true; h = fnv(fnv(fnv(h, &s, 4), &matRes_[mi].stamp, 8), matRes_[mi].code.data(), matRes_[mi].code.size() * 4);
            for (uint32_t w : matRes_[mi].code) { w &= 0xffffu; if (w < images_.size() && images_[w].alive) h = fnv(h, &images_[w].stamp, 8); } } else h = fnv(h, "-", 1); } // the low half of an image word is the slot ; another word that happens to look like one costs a displacement too many, never one too few
        if (d) { h = fnv(h, &I.toWorld, sizeof(Affine)); h = fnv(h, &I.objectIndex, 4); h |= 1; } else h = 0;
        if (h == m.displaceKey) continue; m.displaceKey = h; dropLive(m); m.blasDirty = true; meshDirty_ = instDirty_ = true; version++;
        if (h) { jobs.push_back({i, first[i]}); makeLive(m); } else { std::memcpy(m.lo, m.lo0, 12); std::memcpy(m.hi, m.hi0, 12); }
    }
    if (jobs.empty()) return; up.flush();
    std::vector<gpu::Mesh> mt; for (auto& m : meshes) mt.push_back(m.rec); // programs see the mesh as it came
    for (auto& j : jobs) { MeshRes& m = meshes[j.mesh]; mt[j.mesh].pos = m.geo.addr + m.posOff; mt[j.mesh].nrm = m.baseNrm; }
    Buffer bi = g.upload(insts, "instances (displacement)"), bm = g.upload(mt, "meshes (displacement)"), bt = g.upload(matTable_, "material table (displacement)"), fb; std::vector<uint32_t> lim(jobs.size() * 6); for (size_t i = 0; i < lim.size(); i++) lim[i] = i % 6 < 3 ? ~0u : 0u; Buffer bb = g.upload(lim, "displaced bounds");
    Frame f{}; fill(f); f.luts = luts.addr; f.instances = bi.addr; f.meshes = bm.addr; f.matTable = bt.addr; fb = g.uploadBytes(&f, sizeof f, "frame (displacement)");
    for (size_t i = 0; i < jobs.size(); i++) { // a submission per mesh keeps the watchdog happy
        MeshRes& m = meshes[jobs[i].mesh]; const bool mv = m.rec.flags & MESH_HAS_MOTION; const uint32_t nv = m.rec.vertCount, k = (nv + 63) / 64; Push p{}; p.frame = fb.addr; p.p[0] = m.geo.addr + m.posOff; p.p[1] = m.geo.addr + m.nextOff; p.p[2] = mv ? m.extra.addr : m.rec.pos; p.p[3] = mv ? m.extra.addr + nv * 12ull : 0; p.p[4] = m.adj; p.p[5] = bb.addr + 24 * i; p.u[0] = jobs[i].inst; p.u[1] = nv; p.u[2] = m.cornerNormals;
        static const bool dbg = std::getenv("TAMBORA_DEBUG_DISPLACE") != nullptr; if (dbg) { std::fprintf(stderr, "[tambora][displace] mesh %u: %u vertices, %zu of %zu, materials", jobs[i].mesh, nv, i + 1, jobs.size()); { const Instance& I = insts[jobs[i].inst]; for (uint32_t s = 0; s < m.slotUsed.size(); s++) if (m.slotUsed[s]) std::fprintf(stderr, " %u", matTable_[I.materialBase + s]); } std::fprintf(stderr, "\n"); std::fflush(stderr); }
        runCompute("displace.comp", &p, sizeof p, std::min(k, 1024u), (k + 1023) / 1024, 1); if (mv) { m.basePos = p.p[2]; m.rec.posNext = p.p[3]; } else g.submit([&](VkCommandBuffer c) { Gpu::barrierAll(c); recordNormals(c, m, m.rec.pos); Gpu::barrierAll(c); });
    }
    g.read(bb, 0, lim.data(), lim.size() * 4);
    for (size_t i = 0; i < jobs.size(); i++) for (int k = 0; k < 6; k++) { const uint32_t u = lim[i * 6 + k], b = u >> 31 ? u & 0x7fffffffu : ~u; float x; std::memcpy(&x, &b, 4); (k < 3 ? meshes[jobs[i].mesh].lo[k] : meshes[jobs[i].mesh].hi[k - 3]) = x; }
    for (Buffer* b : {&bi, &bm, &bt, &fb, &bb}) g.destroy(*b);
}
} // namespace tb
