// Motion blur: every accumulated frame has one shutter time. The instance table, the positions and normals of deforming meshes and their BLASes are brought to that time,
// so raster, shadow maps and rays all see the same sharp pose and no shader interpolates anything.
#include "core/shaders.h"
#include "scene.h"
#include <algorithm>
#include <cmath>
#include <cstring>
namespace tb {
using namespace gpu;
struct Push { uint64_t frame = 0, p[10] = {}; uint32_t u[8] = {}; };
using D3x3 = std::array<std::array<double, 3>, 3>;
// Strands and points keep their own interpolation (lib/fibre.glsl, buildFibreBlas)
static bool deforms(const MeshRes& m) { return m.alive && (m.rec.flags & MESH_HAS_MOTION) && !(m.rec.flags & MESH_FIBRES); }
static double det(const D3x3& m) { return m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0]) + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]); }
// M = R S with R the closest rotation (Higham's iteration) and S symmetric ; false for collapsed matrices
static bool polar(const D3x3& M, D3x3& R, D3x3& S) {
    const double d0 = det(M); double n = 0; for (auto& r : M) for (double x : r) n += x * x; n = std::sqrt(n / 3); if (!(n > 0) || !std::isfinite(n) || std::fabs(d0) < 1e-9 * n * n * n) return false;
    const double s = d0 < 0 ? -1 / n : 1 / n; R = M; for (auto& r : R) for (double& x : r) x *= s;
    for (int it = 0; it < 64; it++) {
        const double d = det(R); D3x3 Q; double e = 0; for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) { const int a = (i + 1) % 3, b = (i + 2) % 3, u = (j + 1) % 3, v = (j + 2) % 3; Q[i][j] = 0.5 * (R[i][j] + (R[a][u] * R[b][v] - R[a][v] * R[b][u]) / d); e += std::fabs(Q[i][j] - R[i][j]); }
        R = Q; if (e < 1e-14) break;
    }
    for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) { S[i][j] = 0; for (int k = 0; k < 3; k++) S[i][j] += R[k][i] * M[k][j]; } return true;
}
static std::array<double, 4> quat(const D3x3& m) {
    std::array<double, 4> q; const double t = m[0][0] + m[1][1] + m[2][2]; int i = 0; if (m[1][1] > m[0][0]) i = 1; if (m[2][2] > m[i][i]) i = 2;
    if (t > 0) { const double s = 2 * std::sqrt(t + 1); q = {s / 4, (m[2][1] - m[1][2]) / s, (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s}; }
    else { const int j = (i + 1) % 3, k = (i + 2) % 3; const double s = 2 * std::sqrt(std::max(1 + m[i][i] - m[j][j] - m[k][k], 1e-300)); q[0] = (m[k][j] - m[j][k]) / s; q[1 + i] = s / 4; q[1 + j] = (m[j][i] + m[i][j]) / s; q[1 + k] = (m[k][i] + m[i][k]) / s; }
    return q;
}
Mover::Mover(const Affine& a, const Affine& b) {
    const Affine* m[2] = {&a, &b}; D3x3 R; std::array<double, 4> q[2];
    for (int k = 0; k < 2; k++) { const vec4* r = &m[k]->r0; D3x3 M; for (int i = 0; i < 3; i++) { for (int j = 0; j < 3; j++) M[i][j] = (&r[i].x)[j]; T[k][i] = r[i].w; } L[k] = M; rigid = rigid && polar(M, R, S[k]); if (rigid) q[k] = quat(R); sign[k] = det(M) < 0; }
    if (!rigid || sign[0] != sign[1]) { rigid = false; return; }
    double d = 0; for (int i = 0; i < 4; i++) d += q[0][i] * q[1][i]; if (d < 0) for (double& x : q[1]) x = -x; angle = std::acos(std::clamp(std::fabs(d), 0.0, 1.0)); q0 = q[0]; q1 = q[1];
}
Affine Mover::at(double t) const {
    double M[3][3]; Affine o; vec4* r = &o.r0;
    if (rigid) {
        const double s = std::sin(angle), a = s > 1e-6 ? std::sin((1 - t) * angle) / s : 1 - t, b = s > 1e-6 ? std::sin(t * angle) / s : t; double q[4], l = 0; for (int i = 0; i < 4; i++) { q[i] = a * q0[i] + b * q1[i]; l += q[i] * q[i]; } l = 1 / std::sqrt(l); for (double& x : q) x *= l;
        const double w = q[0], x = q[1], y = q[2], z = q[3], R[3][3] = {{1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)}, {2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)}, {2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)}};
        for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) { M[i][j] = 0; for (int k = 0; k < 3; k++) M[i][j] += R[i][k] * (S[0][k][j] * (1 - t) + S[1][k][j] * t); }
    } else for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) M[i][j] = L[0][i][j] * (1 - t) + L[1][i][j] * t;
    for (int i = 0; i < 3; i++) r[i] = {(float)M[i][0], (float)M[i][1], (float)M[i][2], (float)(T[0][i] * (1 - t) + T[1][i] * t)}; return tame(o); // on the way from one side to the mirrored one it is flat for a moment
}

void Scene::freeGeo(MeshRes& m) { freeBlas(m.blas); g.destroy(m.geo); g.destroy(m.live); g.destroy(m.extra); g.destroy(m.was); }

// Second set of arrays for a mesh whose geometry changes after upload: positions | corner normals | adjacency (offsets, corners)
void Scene::makeLive(MeshRes& m) {
    if (m.live) return; const size_t nv = m.rec.vertCount, nc = size_t(m.rec.triCount) * 3; std::vector<uint32_t> ix(nc), adj(nv + 1 + nc); up.flush(); g.read(m.geo, m.idxOff, ix.data(), nc * 4);
    for (uint32_t v : ix) adj[v + 1]++; for (size_t v = 0; v < nv; v++) adj[v + 1] += adj[v]; std::vector<uint32_t> at(adj.begin(), adj.begin() + nv); for (size_t c = 0; c < nc; c++) adj[nv + 1 + at[ix[c]]++] = (uint32_t)c;
    const size_t oN = (nv * 12 + 15) & ~size_t(15), oA = (oN + nc * 4 + 15) & ~size_t(15); m.live = g.buffer(oA + adj.size() * 4, "live mesh", Mem::Device, g.caps.rayQuery ? VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_BUILD_INPUT_READ_ONLY_BIT_KHR : 0);
    g.write(m.live, oA, adj.data(), adj.size() * 4); m.basePos = m.rec.pos; m.adj = m.live.addr + oA; m.rec.pos = m.live.addr; m.rec.nrm = m.live.addr + oN;
    { const size_t nt = m.rec.triCount; std::vector<uint32_t> tm(nt); g.read(m.geo, m.triMatOff, tm.data(), nt * 4); bool ch = false; for (uint32_t& t : tm) if ((t >> 17 & 1) && !(t >> 16 & 1)) { t |= 1u << 16; ch = true; } if (ch) g.write(m.geo, m.triMatOff, tm.data(), nt * 4); } // smooth faces that were plane at upload may bend now
    // extra: displaced positions at open and close (moving meshes), attribute records
    const size_t oR = m.displaceKey && (m.rec.flags & MESH_HAS_MOTION) ? (nv * 24 + 15) & ~size_t(15) : 0; std::vector<Attr> rec(m.attrCount); if (m.attrCount) g.read(m.geo, m.attrOff, rec.data(), rec.size() * sizeof(Attr)); const uint64_t P = m.geo.addr + m.posOff;
    if (!m.ownRest) rec.push_back({ATTR_REST, 0, 3, 0, P}); if (m.displaceKey) { rec.push_back({ATTR_UNDISPLACED, 0, 3, 0, P}); rec.push_back({ATTR_UNDISPLACED_N, 1, 1, 0, m.baseNrm}); }
    m.extra = g.buffer(oR + rec.size() * sizeof(Attr) + 16, "live mesh extra"); g.write(m.extra, oR, rec.data(), rec.size() * sizeof(Attr)); m.rec.attrs = m.extra.addr + oR; m.rec.attrCount = (uint32_t)rec.size(); m.rec.flags |= MESH_REST;
}
static void dispatch64(Gpu& g, VkCommandBuffer c, VkPipeline p, Push pu, uint32_t n) { // linear index = x + y * 65536
    vkCmdBindPipeline(c, VK_PIPELINE_BIND_POINT_COMPUTE, p); vkCmdBindDescriptorSets(c, VK_PIPELINE_BIND_POINT_COMPUTE, g.pipeLayout, 0, 1, &g.set, 0, nullptr); pu.u[1] = n; vkCmdPushConstants(c, g.pipeLayout, VK_SHADER_STAGE_ALL, 0, sizeof pu, &pu); const uint32_t k = (n + 63) / 64; vkCmdDispatch(c, std::min(k, 1024u), (k + 1023) / 1024, 1);
}
VkPipeline Scene::pipe(const std::string& sh) { auto& p = pipes_[sh]; if (!p) { const auto d = PipeDesc::compute(sh); g.shaders->check(d); p = g.shaders->get(d); } return p; }
void Scene::recordNormals(VkCommandBuffer c, const MeshRes& m, VkDeviceAddress pos) { Push p{}; p.p[0] = pos; p.p[1] = m.rec.idx; p.p[2] = m.baseNrm; p.p[3] = m.rec.nrm; p.p[4] = m.adj; p.p[5] = m.rec.triMat; p.u[3] = m.rec.vertCount; dispatch64(g, c, pipe("mesh_live.comp:NORMALS"), p, m.rec.triCount); }
void Scene::recordDeform(VkCommandBuffer c, float t) {
    bool any = false; for (auto& m : meshes) if (deforms(m)) { Push p{}; p.p[0] = m.basePos; p.p[1] = m.rec.posNext; p.p[2] = m.rec.pos; std::memcpy(&p.u[0], &t, 4); dispatch64(g, c, pipe("mesh_live.comp"), p, m.rec.vertCount); any = true; }
    if (!any) return; Gpu::barrierAll(c); for (auto& m : meshes) if (deforms(m)) recordNormals(c, m, m.rec.pos); Gpu::barrierAll(c);
}
// BLAS of deforming meshes: refit while the shape stays similar, else a fast rebuild
void Scene::recordRefit(VkCommandBuffer c) {
    const VkDeviceSize al = g.caps.scratchAlign; std::vector<MeshRes*> ms; for (auto& m : meshes) if (deforms(m) && m.blas.as) ms.push_back(&m); if (ms.empty()) return;
    const VkDeviceAddress base = (bRefit_.addr + al - 1) & ~(al - 1), end = bRefit_.addr + bRefit_.size; std::vector<VkAccelerationStructureGeometryKHR> geo(ms.size()); std::vector<VkAccelerationStructureBuildRangeInfoKHR> rg(ms.size());
    for (size_t i = 0; i < ms.size();) { std::vector<VkAccelerationStructureBuildGeometryInfoKHR> bi; std::vector<const VkAccelerationStructureBuildRangeInfoKHR*> ri; VkDeviceAddress a = base;
        for (; i < ms.size() && (bi.empty() || a + ms[i]->scratch <= end); i++) { MeshRes& m = *ms[i]; geo[i] = blasGeometry(m); rg[i] = {m.rec.triCount, 0, 0, 0}; auto b = blasInfo(m, geo[i]); if (m.refit) { b.mode = VK_BUILD_ACCELERATION_STRUCTURE_MODE_UPDATE_KHR; b.srcAccelerationStructure = m.blas.as; } b.dstAccelerationStructure = m.blas.as; b.scratchData.deviceAddress = a; a += m.scratch; bi.push_back(b); ri.push_back(&rg[i]); }
        vkCmdBuildAccelerationStructuresKHR(c, (uint32_t)bi.size(), bi.data(), ri.data()); Gpu::barrierAll(c); }
    recordObjectTlases(c, true); Gpu::barrierAll(c);
}
// Positions at mid-shutter, for the first BLAS build (the pose refits stay closest to)
void Scene::prepareMotion() {
    bool any = false; for (auto& m : meshes) if (deforms(m) && m.blasDirty) { makeLive(m); any = true; } if (any) { g.submit([&](VkCommandBuffer c) { Gpu::barrierAll(c); recordDeform(c, 0.5f); }); poseTime_ = 0.5f; }
}
void Scene::findMovers() {
    movers.clear(); moverIds_.clear(); for (uint32_t i = 0; i < insts.size(); i++) if (std::memcmp(&insts[i].toWorld, &insts[i].toWorldNext, sizeof(Affine))) { movers.emplace_back(insts[i].toWorld, insts[i].toWorldNext); moverIds_.push_back(i); } poseTime_ = -1; // forces recordPose: the table was just uploaded with the open pose
    VkDeviceSize sum = 0, top = 0; for (auto& m : meshes) if (deforms(m)) { sum += m.scratch; top = std::max(top, m.scratch); } const VkDeviceSize want = top ? std::max(top, std::min<VkDeviceSize>(sum, 256ull << 20)) + g.caps.scratchAlign : 0; if (want > bRefit_.size) { g.destroy(bRefit_); bRefit_ = g.buffer(want, "BLAS refit scratch"); }
}
// Uploads and records everything that depends on the shutter time, except the TLAS ; call inside the submission that builds it
void Scene::recordPose(VkCommandBuffer c, float t) {
    if (!movers.empty()) {
        const VkDeviceSize need = movers.size() * 96; if (bPose_.size < need) { g.destroy(bPose_); bPose_ = g.buffer(need, "poses", Mem::Upload); } std::vector<Affine> v(movers.size() * 2); std::vector<VkBufferCopy> k(movers.size());
        for (size_t i = 0; i < movers.size(); i++) { v[i * 2] = movers[i].at(t); v[i * 2 + 1] = inverse(v[i * 2]); k[i] = {i * 96, moverIds_[i] * sizeof(Instance), 96}; } g.write(bPose_, 0, v.data(), need); vkCmdCopyBuffer(c, bPose_.buf, bInst.buf, (uint32_t)k.size(), k.data()); Gpu::barrierAll(c);
    }
    recordDeform(c, t); if (g.caps.rayQuery) recordRefit(c); poseTime_ = t;
}
} // namespace tb
