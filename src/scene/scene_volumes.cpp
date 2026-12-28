// Participating media on the host: table of media, bounds grids (vol_bounds.comp), acceleration structure of the volume objects.
#include "scene.h"
#include <algorithm>
#include <cmath>
#include <cstring>
#include <cstdlib>

namespace tb {
using namespace gpu;
static uint16_t halfOf(float x) { if (!(x > 6.2e-5f)) return 0; uint32_t u; std::memcpy(&u, &x, 4); return uint16_t(((u >> 13) & 0x3ff) | (((u >> 23) - 112) << 10)); } // 0..1 only

// One record per (instance, material slot) so that a crossing finds its medium from the triangle's slot; the world comes last.
void Scene::listVolumes() {
    vols.clear(); volGrids_.clear(); worldVol = ~0u;
    for (uint32_t i = 0; i < insts.size(); i++) {
        auto& in = insts[i]; in.volumeMat = ~0u; if (!(in.flags & INST_HAS_VOLUME)) continue; const MeshRes& m = meshes[in.mesh]; const uint32_t n = (uint32_t)m.slotUsed.size();
        if (vols.size() + n >= 0xffff) { logf("more than 65535 media: the rest is ignored"); in.flags &= ~INST_HAS_VOLUME; continue; }
        in.volumeMat = (uint32_t)vols.size(); const uint32_t g0 = (uint32_t)volGrids_.size(); for (auto& q : m.grids) if (kMaxTextures + q.tex < images_.size() && images_[kMaxTextures + q.tex].alive) volGrids_.push_back(q);
        float k = 1; if (m.rec.flags & MESH_OBJECT_DENSITY) { const vec4* r = &in.toWorld.r0; double s = 0; for (int a = 0; a < 3; a++) { const double q = (r[a].x + r[a].y + r[a].z) / std::sqrt(3.0); s += q * q; } k = s > 0 ? float(1 / std::sqrt(s)) : 1; } // Cycles: density per object unit along the diagonal
        for (uint32_t s = 0; s < n; s++) {
            VolumeInst v{}; v.inst = i; v.pc = ~0u; v.canon = (uint32_t)vols.size(); v.scale = k; const uint32_t mi = matTable_[in.materialBase + s]; v.material = mi;
            if (m.slotUsed[s] && (mats[mi].flags & MAT_HAS_VOLUME)) {
                v.pc = mats[mi].pcVolume; v.firstGrid = g0; v.gridCount = (uint32_t)volGrids_.size() - g0; if (!(mats[mi].flags & MAT_HOMOGENEOUS_VOLUME) || v.gridCount) v.flags = VOL_HETERO;
                for (uint32_t q = in.volumeMat; q < vols.size(); q++) if (vols[q].material == mi && vols[q].pc != ~0u) { v.canon = q; break; }
            }
            vols.push_back(v);
        }
    }
    if (world.material < mats.size() && mats[world.material].pcVolume != ~0u) {
        VolumeInst v{}; v.inst = ~0u; v.material = world.material; v.pc = mats[world.material].pcVolume; v.canon = worldVol = (uint32_t)vols.size(); v.scale = 1; v.flags = VOL_WORLD | (mats[world.material].flags & MAT_HOMOGENEOUS_VOLUME ? 0 : VOL_HETERO); vols.push_back(v);
    }
}

bool Scene::isBox(const MeshRes& m) const {
    if (m.rec.triCount != 12) return false; std::vector<vec3> p(m.rec.vertCount); g.read(m.geo, m.posOff, p.data(), p.size() * 12);
    for (auto& q : p) for (int k = 0; k < 3; k++) { const float x = (&q.x)[k], e = (m.hi[k] - m.lo[k]) * 1e-4f; if (std::fabs(x - m.lo[k]) > e && std::fabs(x - m.hi[k]) > e) return false; } return true;
}
// Fraction of every cell inside the mesh (tier 0 shadows without rays): signed crossings of one line per (y, z) column, exact along x
void Scene::occupancy(const MeshRes& m, const VolumeInst& v, VolumeCell* out) const {
    std::vector<vec3> p(m.rec.vertCount); std::vector<uint32_t> ix((size_t)m.rec.triCount * 3); g.read(m.geo, m.posOff, p.data(), p.size() * 12); g.read(m.geo, m.idxOff, ix.data(), ix.size() * 4);
    const int X = v.resX, Y = v.resY, Z = v.resZ; for (auto& q : p) for (int k = 0; k < 3; k++) (&q.x)[k] = ((&q.x)[k] - (&v.lo.x)[k]) * (&v.cells.x)[k];
    std::vector<float> frac((size_t)X * Y * Z), step((size_t)(X + 1) * Y * Z);
    for (size_t t = 0; t + 2 < ix.size(); t += 3) {
        const vec3 a = p[ix[t]], b = p[ix[t + 1]], c = p[ix[t + 2]]; const double A = (double)(b.y - a.y) * (c.z - a.z) - (double)(b.z - a.z) * (c.y - a.y); if (!(std::fabs(A) > 1e-12)) continue; const float s = A < 0 ? 1.f : -1.f; // normal against +x: the line enters
        const int y0 = std::max(0, (int)std::ceil(std::min({a.y, b.y, c.y}) - 0.5f)), y1 = std::min(Y - 1, (int)std::floor(std::max({a.y, b.y, c.y}) - 0.5f)), z0 = std::max(0, (int)std::ceil(std::min({a.z, b.z, c.z}) - 0.5f)), z1 = std::min(Z - 1, (int)std::floor(std::max({a.z, b.z, c.z}) - 0.5f));
        for (int z = z0; z <= z1; z++) for (int y = y0; y <= y1; y++) {
            const double py = y + 0.5 - a.y, pz = z + 0.5 - a.z, u = (py * (c.z - a.z) - pz * (c.y - a.y)) / A, w = ((b.y - a.y) * pz - (b.z - a.z) * py) / A; auto edge = [&](double q, double dy, double dz) { return q > 0 || (q == 0 && (dy > 0 || (dy == 0 && dz > 0))); }; // a shared edge counts once
            const double sg = A > 0 ? 1 : -1; if (!edge(u, (a.y - c.y) * sg, (a.z - c.z) * sg) || !edge(w, (b.y - a.y) * sg, (b.z - a.z) * sg) || !edge(1 - u - w, (c.y - b.y) * sg, (c.z - b.z) * sg)) continue;
            const double x = std::clamp(a.x + u * (b.x - a.x) + w * (c.x - a.x), 0.0, (double)X); const int i = std::min((int)x, X - 1); const size_t row = (size_t)z * Y + y; frac[row * X + i] += s * float(i + 1 - x); step[row * (X + 1) + i + 1] += s;
        }
    }
    for (size_t row = 0; row < (size_t)Y * Z; row++) { float in = 0; for (int x = 0; x < X; x++) { in += step[row * (X + 1) + x]; const float o = std::clamp(in + frac[row * X + x], 0.f, 1.f); out[row * X + x].meanBO = (uint32_t)(uint16_t)halfOf(o) << 16; } }
}

void Scene::bakeVolumes(const Buffer& luts) {
    for (Buffer* b : {&bVol, &bVolGrid, &bVolBounds}) g.destroy(*b); mediaExtinct = true; mediaCameraOnly = false;
    if (vols.empty()) { VolumeInst v{}; v.inst = v.pc = ~0u; VolumeGrid q{}; replace(bVol, &v, sizeof v, "media"); replace(bVolGrid, &q, sizeof q, "media grids"); return; } // no table is ever without a record
    mediaCameraOnly = std::all_of(vols.begin(), vols.end(), [&](const VolumeInst& v) { return v.pc == ~0u || (v.material < mats.size() && (mats[v.material].flags & MAT_VOLUME_CAMERA_ONLY)); });
    const float margin = [] { const char* e = std::getenv("TAMBORA_VOL_SCALE"); return e ? std::max(0.01f, (float)std::atof(e)) : 1.f; }(); const int forced = [] { const char* e = std::getenv("TAMBORA_VOL_RES"); return e ? std::atoi(e) : 0; }(); // tests vary the bounds
    std::vector<uint32_t> ref(vols.size(), ~0u); VkDeviceSize cells = 0; std::vector<VkDeviceSize> at(vols.size());
    for (size_t i = 0; i < vols.size(); i++) {
        VolumeInst& v = vols[i]; float a[3], b[3]; if (v.inst == ~0u) for (int k = 0; k < 3; k++) { const float c = (&cam.toWorld.r0)[k].w, l = std::min(lo[k], c), h = std::max(hi[k], c), e = std::max((h - l) * 0.5f, 1.f); a[k] = l - e; b[k] = h + e; } else { const MeshRes& m = meshes[insts[v.inst].mesh]; for (int k = 0; k < 3; k++) { const float e = std::max((m.hi[k] - m.lo[k]) * 1e-4f, 1e-6f * std::max(1.f, std::fabs(m.hi[k]))); a[k] = m.lo[k] - e; b[k] = m.hi[k] + e; } }
        uint32_t res[3] = {1, 1, 1};
        v.flags &= ~VOL_GLOW; if ((v.flags & VOL_HETERO) && !(v.flags & VOL_WORLD) && v.material < mats.size() && (mats[v.material].flags & MAT_VOLUME_NO_EXTINCTION)) v.flags |= VOL_GLOW; // light beams: pt_volume takes a few lookups per crossing
        if (v.inst != ~0u && v.pc != ~0u && v.canon == i && isBox(meshes[insts[v.inst].mesh])) v.flags |= VOL_BOX;
        if (v.pc != ~0u && v.canon == i && ((v.flags & VOL_HETERO) || !(v.flags & (VOL_BOX | VOL_WORLD)))) {
            float len[3], big = 0; const Affine W = v.inst == ~0u ? Affine{{1, 0, 0, 0}, {0, 1, 0, 0}, {0, 0, 1, 0}} : insts[v.inst].toWorld; for (int k = 0; k < 3; k++) { len[k] = (b[k] - a[k]) * std::sqrt((&W.r0.x)[k] * (&W.r0.x)[k] + (&W.r1.x)[k] * (&W.r1.x)[k] + (&W.r2.x)[k] * (&W.r2.x)[k]); big = std::max(big, len[k]); }
            double best = 0; for (uint32_t q = 0; q < v.gridCount; q++) { const ImageRes& im = images_[kMaxTextures + volGrids_[v.firstGrid + q].tex]; const double t = (double)im.img.w * im.img.h * im.img.d; if (t > best) { best = t; ref[i] = v.firstGrid + q; } }
            float tex[3] = {}; if (ref[i] != ~0u) { const VolumeGrid& q = volGrids_[ref[i]]; const Image& im = images_[kMaxTextures + q.tex].img; const float d[3] = {(float)im.w, (float)im.h, (float)im.d}; for (int k = 0; k < 3; k++) for (int j = 0; j < 3; j++) tex[k] += std::fabs((&(&q.toUv.r0)[j].x)[k]) * d[j] * (b[k] - a[k]); }
            const float per = std::max({tex[0], tex[1], tex[2]}) > 160 ? 8.f : 4.f; for (int k = 0; k < 3; k++) res[k] = (uint32_t)std::max(1.f, std::min(128.f, std::ceil(forced > 0 ? forced * len[k] / std::max(big, 1e-30f) : ref[i] != ~0u ? tex[k] / per : (v.inst == ~0u ? 48 : 32) * len[k] / std::max(big, 1e-30f)))); // written so that a NaN gives 128: without cells the shaders would read at address 0
            at[i] = cells; cells += (VkDeviceSize)res[0] * res[1] * res[2];
        }
        v.lo = {a[0], a[1], a[2]}; v.cells = {res[0] / (b[0] - a[0]), res[1] / (b[1] - a[1]), res[2] / (b[2] - a[2])}; v.resX = res[0]; v.resY = res[1]; v.resZ = res[2];
    }
    if (cells) { bVolBounds = g.buffer(cells * 16, "media bounds"); std::vector<VolumeCell> c(cells); const uint32_t full = 0x3c00u << 16; for (auto& q : c) q = {0, 0, 0, full};
        for (size_t i = 0; i < vols.size(); i++) { VolumeInst& v = vols[i]; if (v.pc == ~0u || v.canon != i || (!(v.flags & VOL_HETERO) && (v.flags & (VOL_BOX | VOL_WORLD)))) continue; v.bounds = bVolBounds.addr + at[i] * 16; if (!(v.flags & (VOL_BOX | VOL_WORLD))) occupancy(meshes[insts[v.inst].mesh], v, &c[at[i]]); }
        up.write(bVolBounds, 0, c.data(), cells * sizeof(VolumeCell)); }
    std::vector<VolumeGrid> vg = volGrids_; if (vg.empty()) vg.emplace_back(); replace(bVolGrid, vg.data(), vg.size() * sizeof(VolumeGrid), "media grids"); replace(bVol, vols.data(), vols.size() * sizeof(VolumeInst), "media"); up.flush();
    struct Push { uint64_t frame, p[10]; uint32_t u[8]; } pu{}; static_assert(sizeof(Push) == 120); Frame f{}; fill(f); f.luts = luts.addr; Buffer fb = g.uploadBytes(&f, sizeof f, "frame (media)"); pu.frame = fb.addr; pu.p[0] = bVol.addr; std::memcpy(&pu.u[4], &margin, 4);
    try {
        runCompute("vol_bounds.comp", &pu, sizeof pu, (uint32_t)(vols.size() + 63) / 64, 1, 1); pu.u[0] = 1;
        for (uint32_t i = 0; i < vols.size(); i++) if (vols[i].bounds && (vols[i].flags & VOL_HETERO)) {
            const VolumeInst& v = vols[i]; pu.p[1] = v.bounds; pu.u[1] = i; pu.u[3] = ref[i]; const uint32_t slab = std::max(1u, (uint32_t)(65536u / std::max(1u, v.resX * v.resY))) ; // bounded dispatches keep the watchdog happy
            for (uint32_t z = 0; z < v.resZ; z += (slab + 3) / 4 * 4) { pu.u[2] = z; runCompute("vol_bounds.comp", &pu, sizeof pu, (v.resX + 3) / 4, (v.resY + 3) / 4, (std::min(slab, v.resZ - z) + 3) / 4); }
            if (v.inst == ~0u) { std::vector<float> q((size_t)v.resX * v.resY * v.resZ * 4); g.read(bVolBounds, at[i] * 16, q.data(), q.size() * 4); float m = 0; for (size_t k = 1; k < q.size(); k += 4) if (std::isfinite(q[k])) m = std::max(m, q[k]); vols[i].maxAll = m * 1.5f; up.write(bVol, i * sizeof(VolumeInst) + offsetof(VolumeInst, maxAll), &vols[i].maxAll, 4); up.flush(); }
        }
        // Can any medium dim a ray? Media with emission alone cannot, and then the transmittance of shadow rays need not be computed.
        // Read from what the passes will use: the baked coefficients of homogeneous media and the extinction bounds of the others
        // (those bounds are raised where a medium emits, so a heterogeneous one passes only by the flag of its material).
        std::vector<VolumeInst> baked(vols.size()); g.read(bVol, 0, baked.data(), baked.size() * sizeof(VolumeInst)); bool any = false; auto zero = [](float x) { return x == 0; }; // NaN and negative values count as extinction
        for (size_t i = 0; i < baked.size() && !any; i++) { const VolumeInst& v = baked[i]; if (v.pc == ~0u || (v.material < mats.size() && (mats[v.material].flags & MAT_VOLUME_NO_EXTINCTION))) continue; // the material compiler knows programs without absorbing or scattering closures
            any = !(zero(v.sigmaA.x) && zero(v.sigmaA.y) && zero(v.sigmaA.z) && zero(v.sigmaS.x) && zero(v.sigmaS.y) && zero(v.sigmaS.z));
            if (!any && (v.flags & VOL_HETERO)) { const VolumeInst& c = baked[v.canon < baked.size() ? v.canon : i]; if (!c.bounds || !zero(c.maxAll)) { any = true; break; }
                std::vector<VolumeCell> cell((size_t)c.resX * c.resY * c.resZ); g.read(bVolBounds, c.bounds - bVolBounds.addr, cell.data(), cell.size() * sizeof(VolumeCell)); for (auto& q : cell) if (!zero(q.lo) || !zero(q.hi)) { any = true; break; } } }
        mediaExtinct = any;
    } catch (...) { g.destroy(fb); throw; } g.destroy(fb);
}

bool Scene::cameraInVolume(float pad) const { // conservative: is the camera in the bounding box of an object with a volume?
    if (cam.type == CAM_ORTHO) return true; const float c[2][3] = {{cam.toWorld.r0.w, cam.toWorld.r1.w, cam.toWorld.r2.w}, {cam.toWorldNext.r0.w, cam.toWorldNext.r1.w, cam.toWorldNext.r2.w}};
    if (hasMotion) return true; for (auto& i : insts) if (i.flags & INST_HAS_VOLUME) { float a[3] = {1e38f, 1e38f, 1e38f}, b[3] = {-1e38f, -1e38f, -1e38f}; const MeshRes& m = meshes[i.mesh];
        for (int q = 0; q < 8; q++) { const float p[3] = {q & 1 ? m.hi[0] : m.lo[0], q & 2 ? m.hi[1] : m.lo[1], q & 4 ? m.hi[2] : m.lo[2]}; const vec4* r = &i.toWorld.r0; for (int k = 0; k < 3; k++) { const float w = r[k].x * p[0] + r[k].y * p[1] + r[k].z * p[2] + r[k].w; a[k] = std::min(a[k], w); b[k] = std::max(b[k], w); } }
        for (auto& p : c) { bool in = true; for (int k = 0; k < 3; k++) in &= p[k] >= a[k] - pad && p[k] <= b[k] + pad; if (in) return true; } }
    return false;
}

void Scene::buildVolumeTlas(float time) {
    if (!g.caps.rayQuery) return; std::vector<VkAccelerationStructureInstanceKHR> v;
    for (size_t i = 0; i < insts.size(); i++) if (insts[i].volumeMat != ~0u) {
        const auto& s = insts[i]; VkAccelerationStructureInstanceKHR d{}; const Affine a = time != 0 && std::memcmp(&s.toWorld, &s.toWorldNext, sizeof(Affine)) ? Mover(s.toWorld, s.toWorldNext).at(time) : s.toWorld; if (!seen(time != 0 ? inverse(a) : s.toObject)) continue;
        std::memcpy(&d.transform, &a, 48); d.instanceCustomIndex = (uint32_t)i & 0xffffffu; d.mask = 255; d.flags = VK_GEOMETRY_INSTANCE_TRIANGLE_FACING_CULL_DISABLE_BIT_KHR | VK_GEOMETRY_INSTANCE_FORCE_NO_OPAQUE_BIT_KHR; d.accelerationStructureReference = meshes[s.mesh].blas.addr; v.push_back(d);
    }
    if (v.empty()) { vtlasAddr = 0; return; } const uint32_t n = (uint32_t)v.size();
    if (!bVtlasInst || bVtlasInst.size < n * sizeof v[0]) { g.destroy(bVtlasInst); bVtlasInst = g.buffer(n * sizeof v[0], "media TLAS instances", Mem::Upload, VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_BUILD_INPUT_READ_ONLY_BIT_KHR); } g.write(bVtlasInst, 0, v.data(), n * sizeof v[0]);
    VkAccelerationStructureGeometryKHR geo{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_GEOMETRY_KHR}; geo.geometryType = VK_GEOMETRY_TYPE_INSTANCES_KHR; geo.geometry.instances = {VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_GEOMETRY_INSTANCES_DATA_KHR}; geo.geometry.instances.data.deviceAddress = bVtlasInst.addr;
    VkAccelerationStructureBuildGeometryInfoKHR b{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_BUILD_GEOMETRY_INFO_KHR}; b.type = VK_ACCELERATION_STRUCTURE_TYPE_TOP_LEVEL_KHR; b.flags = VK_BUILD_ACCELERATION_STRUCTURE_PREFER_FAST_TRACE_BIT_KHR; b.geometryCount = 1; b.pGeometries = &geo;
    VkAccelerationStructureBuildSizesInfoKHR sz{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_BUILD_SIZES_INFO_KHR}; vkGetAccelerationStructureBuildSizesKHR(g.dev, VK_ACCELERATION_STRUCTURE_BUILD_TYPE_DEVICE_KHR, &b, &n, &sz); const VkDeviceSize al = g.caps.scratchAlign;
    if (!bVtlas || bVtlas.size < sz.accelerationStructureSize) {
        if (vtlas_) vkDestroyAccelerationStructureKHR(g.dev, vtlas_, nullptr); vtlas_ = VK_NULL_HANDLE; g.destroy(bVtlas); bVtlas = g.buffer(sz.accelerationStructureSize, "media TLAS", Mem::Device, VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_STORAGE_BIT_KHR);
        VkAccelerationStructureCreateInfoKHR ci{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_CREATE_INFO_KHR}; ci.buffer = bVtlas.buf; ci.size = sz.accelerationStructureSize; ci.type = b.type; VKC(vkCreateAccelerationStructureKHR(g.dev, &ci, nullptr, &vtlas_));
    }
    VkAccelerationStructureDeviceAddressInfoKHR ai{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_DEVICE_ADDRESS_INFO_KHR, nullptr, vtlas_}; vtlasAddr = vkGetAccelerationStructureDeviceAddressKHR(g.dev, &ai);
    if (!bVtlasScratch || bVtlasScratch.size < sz.buildScratchSize + al) { g.destroy(bVtlasScratch); bVtlasScratch = g.buffer(sz.buildScratchSize + al, "media TLAS scratch"); }
    b.dstAccelerationStructure = vtlas_; b.scratchData.deviceAddress = (bVtlasScratch.addr + al - 1) & ~(al - 1); VkAccelerationStructureBuildRangeInfoKHR rg{n, 0, 0, 0}; const VkAccelerationStructureBuildRangeInfoKHR* pr = &rg;
    g.submit([&](VkCommandBuffer c) { Gpu::barrierAll(c); vkCmdBuildAccelerationStructuresKHR(c, 1, &b, &pr); Gpu::barrierAll(c); });
}
void Scene::freeVolumes() { if (vtlas_) vkDestroyAccelerationStructureKHR(g.dev, vtlas_, nullptr); vtlas_ = VK_NULL_HANDLE; for (Buffer* b : {&bVol, &bVolGrid, &bVolBounds, &bVtlas, &bVtlasInst, &bVtlasScratch}) g.destroy(*b); }
} // namespace tb
