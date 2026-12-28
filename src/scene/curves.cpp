// Hair, curves and point clouds. The host counts rings and chord lengths, curve_tess.comp does the rest: centre line table, tubes or crossed strips
// for the BLAS, sphere boxes. The triangles only live during the build (except for moving fibres, whose BLAS is refitted per shutter time).
//
#include "scene.h"
#include "shared/curve_types.h"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <limits>

namespace tb {
using namespace gpu;
namespace {
struct Push { uint64_t frame, p[10]; uint32_t u[8]; };
struct V { double x, y, z; };
V at(const float* p) { return {p[0], p[1], p[2]}; }
double len(V a) { return std::sqrt(a.x * a.x + a.y * a.y + a.z * a.z); }
V sub(V a, V b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
const VkBufferUsageFlags kBuildInput = VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_BUILD_INPUT_READ_ONLY_BIT_KHR;
float kappa(uint32_t n) { const double a = 3.14159265358979 / n; return float(a / std::sin(a)); } // mean width of a regular n-gon = 2 r (Cauchy: perimeter / pi)
struct Temp { // buffers that must go on every exit path
    Gpu& g; std::vector<Buffer> b; ~Temp() { for (auto& x : b) g.destroy(x); }
    Buffer add(VkDeviceSize n, const char* name, VkBufferUsageFlags u = 0) { b.push_back(g.buffer(n, name, Mem::Device, u)); return b.back(); }
    Buffer put(const void* d, size_t n, const char* name) { Buffer x = add(std::max<size_t>(n, 4), name); if (n) g.write(x, 0, d, n); return x; }
};
// Projected fibre area per volume of the space the strands occupy (cells of a coarse grid they pass through): the extinction of the groom seen as a cloud
float groomDensity(const tbCurvesDesc& d, const float* lo, const float* hi) {
    const int N = 48; std::vector<uint8_t> cell(size_t(N) * N * N); double ext = 0, area = 0; for (int k = 0; k < 3; k++) ext = std::max(ext, double(hi[k]) - lo[k]); if (!(ext > 0)) return 0; const double q = N / (ext * 1.0001);
    for (uint32_t c = 0; c < d.curveCount; c++) for (uint32_t i = d.offsets[c]; i + 1 < d.offsets[c + 1]; i++) {
        const float *a = d.points + 3ull * i, *b = a + 3; const double L = len(sub(at(b), at(a))); area += (d.radii[i] + d.radii[i + 1]) * L; const int n = (int)std::clamp(std::ceil(L * q), 1.0, 2.0 * N);
        for (int s = 0; s <= n; s++) { int x[3]; for (int k = 0; k < 3; k++) x[k] = std::clamp(int((a[k] + (b[k] - a[k]) * double(s) / n - lo[k]) * q), 0, N - 1); cell[(size_t(x[2]) * N + x[1]) * N + x[0]] = 1; }
    }
    size_t used = 0; for (uint8_t v : cell) used += v; return float(area * 0.785398 * q * q * q / std::max<size_t>(used, 1));
}
std::string mb(double v) { return std::to_string(uint64_t(v / 1048576.0 + 0.5)) + " MB"; }
} // namespace

// 64 invocations per group, rows of 1024 groups (the 65535 limit)
void Scene::tess(const char* shader, const CurveTess& c, uint32_t n, uint32_t mode, uint64_t src, uint64_t dst, uint32_t comps) {
    if (!n) return; Buffer cb = g.uploadBytes(&c, sizeof c, "curve tessellation"); Push pu{}; pu.p[0] = cb.addr; pu.p[1] = src; pu.p[2] = dst; pu.u[0] = comps; pu.u[1] = mode; const uint32_t grp = (n + 63) / 64;
    try { runCompute(shader, &pu, sizeof pu, std::min(grp, 1024u), (grp + 1023) / 1024, 1); } catch (...) { g.destroy(cb); throw; } g.destroy(cb);
}

uint32_t Scene::setCurves(const tbCurvesDesc& d, uint32_t id) {
    const bool cloud = d.shape == 3, linear = d.shape == 2; const uint32_t np = d.pointCount, nc = cloud ? 0 : d.curveCount;
    if (d.shape > 3 || !np || !d.points || !d.radii || (!cloud && (!nc || !d.offsets))) throw Error(Err::BadArgument, "empty or malformed curves");
    if (!cloud) { if (d.offsets[0] != 0 || d.offsets[nc] != np) throw Error(Err::BadArgument, "curve offsets do not cover the points"); for (uint32_t c = 0; c < nc; c++) if (d.offsets[c + 1] < d.offsets[c] || d.offsets[c + 1] > np) throw Error(Err::BadArgument, "curve offsets must increase"); }
    { CleanCurves c; if (cleanCurves(d, c)) { if (c.broken) g.note(std::to_string(c.broken) + " points of hair, curves or a point cloud have no valid position (NaN or infinite). They are left out."); return setCurves(c.d, id); } }
    for (uint32_t a = 0; a < d.attributeCount; a++) { const auto& t = d.attributes[a]; if ((t.domain != 0 && t.domain != 3 && (t.domain != 2 || cloud)) || t.components < 1 || t.components > 4 || !t.data || !t.name) throw Error(Err::BadArgument, "bad curve attribute"); }

    std::vector<uint32_t> first, curveOf; std::vector<float> icpt; struct Strand { float length; uint32_t first; }; std::vector<Strand> strand(nc); uint64_t rings = np, segs = cloud ? np : 0; float rMax = 0; for (uint32_t i = 0; i < np; i++) rMax = std::max(rMax, d.radii[i]);
    if (!cloud) {
        first.resize(np); curveOf.resize(np); icpt.resize(np);
        // pieces per span: large grooms stay small, single strands get smooth ; fewer if the BLAS (about 4 x 60 bytes a piece before compaction) would exceed one allocation
        for (uint32_t most = np > 200000 ? 8 : 32;; most /= 2) { rings = 0; for (uint32_t c = 0; c < nc; c++) {
            const uint32_t b = d.offsets[c], e = d.offsets[c + 1], n = e - b; double L = 0; for (uint32_t i = b; i < e; i++) { if (i > b) L += len(sub(at(d.points + 3ull * i), at(d.points + 3ull * i - 3))); icpt[i] = (float)L; curveOf[i] = c; }
            strand[c] = {(float)L, (uint32_t)rings}; if (L > 0) for (uint32_t i = b; i < e; i++) icpt[i] = float(icpt[i] / L); if (!n) continue; const uint32_t cap = linear && n > 1 ? CURVE_CAP : 0;
            for (uint32_t i = b; i < e; i++) {
                first[i] = (uint32_t)rings; uint32_t k = 1;
                if (!linear && i + 1 < e) { // chord error of a cubic piece: max |p''| / (8 k^2) <= tolerance
                    double M = 0, tol = std::max(0.1 * std::min(d.radii[i], d.radii[i + 1]), 5e-4 * L);
                    for (int pass = 0; pass < (d.pointsNext ? 2 : 1); pass++) { const float* P = pass ? d.pointsNext : d.points; const V p0 = at(P + 3ull * (i > b ? i - 1 : i)), p1 = at(P + 3ull * i), p2 = at(P + 3ull * (i + 1)), p3 = at(P + 3ull * (i + 2 < e ? i + 2 : i + 1));
                        auto comb = [&](double a, double c2, double f, double h) { return len({a * p0.x + c2 * p1.x + f * p2.x + h * p3.x, a * p0.y + c2 * p1.y + f * p2.y + h * p3.y, a * p0.z + c2 * p1.z + f * p2.z + h * p3.z}); }; M = std::max({M, comb(2, -5, 4, -1), comb(-1, 4, -5, 2)}); }
                    const double q = tol > 0 ? std::sqrt(M / (8 * tol)) : 1; k = q > 1 ? (uint32_t)std::min(std::ceil(q), (double)most) : 1;
                }
                rings += k + (i == b ? cap : 0) + (i + 1 == e ? cap : 0);
            }
        } if (most == 1 || !g.caps.rayQuery || rings * 240 <= g.caps.maxAlloc) break; }
        uint64_t empty = 0; for (uint32_t c = 0; c < nc; c++) empty += d.offsets[c + 1] == d.offsets[c]; if (empty) throw Error(Err::BadArgument, "curves without points"); segs = rings - nc;
    }
    if (rings > (1ull << 29) || segs > (1ull << 27)) throw Error(Err::BadArgument, "too many curve segments in one object (" + std::to_string(segs) + ", limit 134 million)");
    uint64_t shape = 14695981039346656037ull ^ ((uint64_t)np << 32 | nc); if (keepStrands) for (size_t i = 0; i < 3ull * np; i++) { uint32_t v; std::memcpy(&v, d.points + i, 4); shape = (shape ^ v) * 1099511628211ull; }
    id = freeSlot(meshes, id); MeshRes& m = meshes[id]; Buffer was; uint64_t wasPos = 0, wasCurve = 0; uint32_t wasRings = 0, stamp = m.alive ? m.rec.reshaped : 0; // the same strands in a new pose, as in setMesh
    if (keepStrands && m.alive && m.shape != shape) { stamp = (uint32_t)posed + 1;
        if (m.geo && m.strands == nc && (cloud ? (m.rec.flags & MESH_POINTS) && m.rec.vertCount == np : (m.rec.flags & MESH_CURVES) != 0)) { if (m.rec.reshaped > poseSeen) { was = m.was; wasPos = m.wasPos; wasCurve = m.wasCurve; wasRings = m.wasRings; m.was = Buffer{}; } else { was = m.geo; wasPos = m.rec.pos; wasCurve = m.rec.curve; wasRings = m.rec.vertCount; m.geo = Buffer{}; } }
        posed++; }
    if (m.alive) freeGeo(m); m = MeshRes{}; m.shape = shape; m.strands = nc; m.was = was; m.wasPos = wasPos; m.wasCurve = wasCurve; m.wasRings = wasRings; meshDirty_ = instDirty_ = true; version++;
    // layout: idx | pos | posNext | triMat | CurveVtx, lengths (clouds: radii) | attribute records | attribute data
    size_t o = 0; auto place = [&](size_t bytes) { const size_t a = o; o = (o + bytes + 15) & ~size_t(15); return a; };
    const size_t oIdx = place(12 * segs), oPos = place(12 * rings), oNext = d.pointsNext ? place(12 * rings) : oPos, oMat = place(4 * segs), oCurve = place(cloud ? 4 * rings : 20 * rings + 8ull * nc), oRec = place(d.attributeCount * sizeof(Attr));
    std::vector<size_t> oAttr(d.attributeCount); auto domCount = [&](uint32_t dom) -> uint64_t { return dom == 0 ? rings : dom == 2 ? nc : 1; };
    for (uint32_t a = 0; a < d.attributeCount; a++) oAttr[a] = place(domCount(d.attributes[a].domain) * d.attributes[a].components * 4);
    const std::string what = cloud ? "point cloud of " + std::to_string(np) + " points" : "hair of " + std::to_string(nc) + " strands, " + std::to_string(segs) + " segments";
    try {
        m.geo = g.buffer(o, what.c_str()); const uint64_t B = m.geo.addr;
        std::vector<Attr> rec(d.attributeCount); m.rec.uvAttr = ~0u; const uint32_t act = d.activeUV ? fnv1a(d.activeUV) : 0;
        for (uint32_t a = 0; a < d.attributeCount; a++) { const auto& t = d.attributes[a]; rec[a] = {fnv1a(t.name), t.domain == 2 ? 4u : t.domain, t.components, 0, B + oAttr[a]}; if (act && rec[a].name == act) m.rec.uvAttr = a; if (cloud || t.domain != 0) up.write(m.geo, oAttr[a], t.data, domCount(t.domain) * t.components * 4); }
        up.write(m.geo, oRec, rec.data(), rec.size() * sizeof(Attr));
        auto& r = m.rec; r.idx = B + oIdx; r.pos = B + oPos; r.posNext = B + oNext; r.nrm = 0; r.triMat = B + oMat; r.curve = B + oCurve; r.attrs = B + oRec; r.attrCount = d.attributeCount; r.triCount = (uint32_t)segs; r.vertCount = (uint32_t)rings;
        r.flags = (cloud ? MESH_POINTS : MESH_CURVES) | (linear ? MESH_LINEAR : 0) | (d.pointsNext ? MESH_HAS_MOTION : 0); r.curveTris = 4; r.curveKappa = cloud ? 1.f : kappa(4); r.orcoLoc = {d.texspaceLoc[0], d.texspaceLoc[1], d.texspaceLoc[2]}; r.orcoSize = {d.texspaceSize[0], d.texspaceSize[1], d.texspaceSize[2]};
        if (cloud) {
            std::vector<uint32_t> ix(3ull * np), tm(np); for (uint32_t i = 0; i < np; i++) { ix[3ull * i] = ix[3ull * i + 1] = ix[3ull * i + 2] = i; tm[i] = d.curveMaterial ? std::min(d.curveMaterial[i], 0xffffu) : 0; }
            up.write(m.geo, oIdx, ix.data(), ix.size() * 4); up.write(m.geo, oPos, d.points, 12ull * np); if (d.pointsNext) up.write(m.geo, oNext, d.pointsNext, 12ull * np); up.write(m.geo, oMat, tm.data(), 4ull * np); up.write(m.geo, oCurve, d.radii, 4ull * np);
        } else {
            up.write(m.geo, oCurve + 20 * rings, strand.data(), 8ull * nc); up.flush(); Temp t{g, {}}; CurveTess c{};
            c.points = t.put(d.points, 12ull * np, "curve points").addr; c.pointsNext = d.pointsNext ? t.put(d.pointsNext, 12ull * np, "curve points, shutter close").addr : 0; c.radii = t.put(d.radii, 4ull * np, "curve radii").addr; c.firstRing = t.put(first.data(), 4ull * np, "curve ring table").addr; c.curveOf = t.put(curveOf.data(), 4ull * np, "curve ids").addr;
            c.offsets = t.put(d.offsets, 4ull * (nc + 1), "curve offsets").addr; c.intercept = t.put(icpt.data(), 4ull * np, "curve intercepts").addr; c.materials = d.curveMaterial ? t.put(d.curveMaterial, 4ull * nc, "curve materials").addr : 0;
            c.idx = r.idx; c.pos = r.pos; c.posNext = r.posNext; c.triMat = r.triMat; c.curve = r.curve; c.pointCount = np; c.curveCount = nc; c.ringCount = (uint32_t)rings; c.segCount = (uint32_t)segs; c.linear = linear;
            tess("curve_tess.comp", c, np); tess("curve_tess.comp:FRAME", c, nc);
            for (uint32_t a = 0; a < d.attributeCount; a++) if (d.attributes[a].domain == 0) { const auto& x = d.attributes[a]; Temp s{g, {}}; const Buffer b = s.put(x.data, 4ull * np * x.components, "curve attribute"); tess("curve_tess.comp:ATTR", c, np, 0, b.addr, B + oAttr[a], x.components); }
        }
    } catch (const Error& e) {
        freeGeo(m); m = MeshRes{};
        if (e.code == Err::OutOfMemory) throw Error(Err::OutOfMemory, "not enough GPU memory for " + what + " (" + mb((double)o) + " of tables, about " + mb(double(segs) * (cloud ? 64 : 4 * 60)) + " more for ray tracing). Use fewer children or fewer steps per strand. " + e.what());
        throw;
    }
    if (d.curveMaterial) { for (uint32_t i = 0, n = cloud ? np : nc; i < n; i++) { const uint32_t s = std::min(d.curveMaterial[i], 0xffffu); if (s >= m.slotUsed.size()) m.slotUsed.resize(s + 1); m.slotUsed[s] = 1; } } else m.slotUsed.assign(1, 1);
    for (int k = 0; k < 3; k++) { m.lo[k] = std::numeric_limits<float>::max(); m.hi[k] = -m.lo[k]; }
    for (int pass = 0; pass < (d.pointsNext ? 2 : 1); pass++) { const float* p = pass ? d.pointsNext : d.points; for (uint32_t i = 0; i < np; i++) for (int k = 0; k < 3; k++) { const float x = p[3ull * i + k], rr = cloud ? d.radii[i] : rMax; if (std::isfinite(x)) { m.lo[k] = std::min(m.lo[k], x - rr); m.hi[k] = std::max(m.hi[k], x + rr); } } }
    if (!cloud) m.rec.fibreDensity = groomDensity(d, m.lo, m.hi);
    m.alive = true; m.rec.reshaped = stamp; m.radiusMax = rMax; m.idxOff = oIdx; m.posOff = oPos; m.triMatOff = oMat; return id;
}

// Shape of the ray tracing (and raster) geometry of every curves object, from its nearest distance to the camera. True: a BLAS must be rebuilt.
bool Scene::updateFibreLod() {
    const double px = (cam.type > CAM_ORTHO ? 6.28318530718 : double(cam.frustum.y) - cam.frustum.x) / std::max(fibreWidth, 1u); auto sides = [](double rp) -> uint32_t { if (rp < 1) return 0; const double q = 3.14159265358979 / std::acos(1 - 0.25 / rp); return q <= 6 ? 6 : q <= 12 ? 12 : q <= 20 ? 20 : 32; }; // silhouette error below a quarter pixel
    hasFibres = false; for (auto& m : meshes) if (m.alive && (m.rec.flags & MESH_FIBRES)) { m.lodWant = m.lodKeep = 0; hasFibres = true; } if (!hasFibres) return false;
    for (const auto& in : insts) {
        MeshRes& m = meshes[in.mesh]; if (!(m.rec.flags & MESH_CURVES)) continue; const vec4* r = &in.toWorld.r0; double s = 0, d2 = 0; const double e[3] = {cam.toWorld.r0.w, cam.toWorld.r1.w, cam.toWorld.r2.w};
        for (int k = 0; k < 3; k++) s = std::max(s, std::sqrt((double)(&r[0].x)[k] * (&r[0].x)[k] + (double)(&r[1].x)[k] * (&r[1].x)[k] + (double)(&r[2].x)[k] * (&r[2].x)[k]));
        for (int k = 0; k < 3; k++) { double c = r[k].w, h = 0; const double row[3] = {r[k].x, r[k].y, r[k].z}; for (int j = 0; j < 3; j++) { c += row[j] * 0.5 * ((double)m.lo[j] + m.hi[j]); h += std::fabs(row[j]) * 0.5 * ((double)m.hi[j] - m.lo[j]); } const double q = std::max(std::fabs(e[k] - c) - h, 0.0); d2 += q * q; }
        const double rp = m.radiusMax * s / std::max(px * (cam.type == CAM_ORTHO ? 1.0 : std::max(std::sqrt(d2), (double)cam.nearClip)), 1e-30); uint32_t n = sides(rp), keep = sides(rp * 1.3);
        bool alpha = false; for (uint32_t k = 0; k < m.slotUsed.size(); k++) if (m.slotUsed[k] && in.materialBase + k < matTable_.size()) alpha |= !!(mats[matTable_[in.materialBase + k]].flags & MAT_HAS_ALPHA); if (alpha) { n = std::max(n, 3u); keep = std::max(keep, 3u); } // a convex tube with culled back faces meets a ray once, strips up to twice
        m.lodWant = std::max(m.lodWant, n); m.lodKeep = std::max(m.lodKeep, keep);
    }
    bool dirty = false;
    for (auto& m : meshes) if (m.alive && (m.rec.flags & MESH_CURVES)) { if (m.lodSet && !m.carried && m.lod > m.lodWant && m.lod <= m.lodKeep) m.lodWant = m.lod; m.carried = false; /* hysteresis on the way out */ while (m.lodWant > 3 && uint64_t(m.rec.triCount) * m.lodWant * 2 > (48ull << 20)) m.lodWant = m.lodWant > 20 ? 20 : m.lodWant > 12 ? 12 : m.lodWant > 6 ? 6 : 3; if (m.lodWant == m.lod && m.lodSet) continue; m.lod = m.lodWant; m.lodSet = true; m.blasDirty = dirty = true; m.rec.curveTris = m.lod ? 2 * m.lod : 4; m.rec.curveKappa = kappa(m.lod ? m.lod : 4); }
    return dirty;
}

// Triangles or boxes -> BLAS. time < 0: first build ; otherwise refit of a moving object at that shutter time.
void Scene::buildFibreBlas(MeshRes& m, float time) {
    if (!g.caps.rayQuery || !m.rec.triCount) { m.blasDirty = false; return; }
    const bool cloud = m.rec.flags & MESH_POINTS, moving = m.rec.flags & MESH_HAS_MOTION, refit = time >= 0 && m.blas.as; const uint32_t N = m.lod ? m.lod : 4, prims = cloud ? m.rec.triCount : m.rec.triCount * m.rec.curveTris, verts = cloud ? 0 : m.rec.vertCount * N;
    const VkDeviceSize vb = cloud ? 24ull * prims : 12ull * verts, ib = cloud ? 0 : 12ull * prims; if (!refit) freeBlas(m.blas);
    Blas nb; Buffer scratch; try {
        Buffer& in = m.blas.input; if (!in) in = g.buffer(vb + ib, cloud ? "point boxes" : "hair triangles", Mem::Device, kBuildInput);
        CurveTess c{}; c.idx = m.rec.idx; c.pos = m.rec.pos; c.posNext = m.rec.posNext; c.curve = m.rec.curve; c.verts = in.addr; c.inds = in.addr + vb; c.ringCount = c.pointCount = m.rec.vertCount; c.segCount = m.rec.triCount; c.sides = m.lod; c.kappa = m.rec.curveKappa; c.time = std::max(time, 0.f);
        tess("curve_tess.comp:BUILD", c, m.rec.vertCount, cloud ? 2 : 0); if (!cloud && !refit) tess("curve_tess.comp:BUILD", c, m.rec.triCount, 1);
        VkAccelerationStructureGeometryKHR geo{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_GEOMETRY_KHR}; geo.flags = VK_GEOMETRY_NO_DUPLICATE_ANY_HIT_INVOCATION_BIT_KHR;
        if (cloud) { geo.geometryType = VK_GEOMETRY_TYPE_AABBS_KHR; geo.geometry.aabbs = {VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_GEOMETRY_AABBS_DATA_KHR}; geo.geometry.aabbs.data.deviceAddress = in.addr; geo.geometry.aabbs.stride = 24; }
        else { geo.geometryType = VK_GEOMETRY_TYPE_TRIANGLES_KHR; auto& t = geo.geometry.triangles; t = {VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_GEOMETRY_TRIANGLES_DATA_KHR}; t.vertexFormat = VK_FORMAT_R32G32B32_SFLOAT; t.vertexData.deviceAddress = in.addr; t.vertexStride = 12; t.maxVertex = verts - 1; t.indexType = VK_INDEX_TYPE_UINT32; t.indexData.deviceAddress = in.addr + vb; }
        VkAccelerationStructureBuildGeometryInfoKHR b{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_BUILD_GEOMETRY_INFO_KHR}; b.type = VK_ACCELERATION_STRUCTURE_TYPE_BOTTOM_LEVEL_KHR; b.geometryCount = 1; b.pGeometries = &geo; b.mode = refit ? VK_BUILD_ACCELERATION_STRUCTURE_MODE_UPDATE_KHR : VK_BUILD_ACCELERATION_STRUCTURE_MODE_BUILD_KHR;
        b.flags = VK_BUILD_ACCELERATION_STRUCTURE_PREFER_FAST_TRACE_BIT_KHR | (moving ? VK_BUILD_ACCELERATION_STRUCTURE_ALLOW_UPDATE_BIT_KHR : VK_BUILD_ACCELERATION_STRUCTURE_ALLOW_COMPACTION_BIT_KHR);
        VkAccelerationStructureBuildSizesInfoKHR sz{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_BUILD_SIZES_INFO_KHR}; vkGetAccelerationStructureBuildSizesKHR(g.dev, VK_ACCELERATION_STRUCTURE_BUILD_TYPE_DEVICE_KHR, &b, &prims, &sz); const VkDeviceSize al = g.caps.scratchAlign;
        auto create = [&](Blas& x, VkDeviceSize size) { x.buf = g.buffer(size, "hair BLAS", Mem::Device, VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_STORAGE_BIT_KHR); VkAccelerationStructureCreateInfoKHR ci{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_CREATE_INFO_KHR}; ci.buffer = x.buf.buf; ci.size = size; ci.type = b.type; VKC(vkCreateAccelerationStructureKHR(g.dev, &ci, nullptr, &x.as)); VkAccelerationStructureDeviceAddressInfoKHR ai{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_DEVICE_ADDRESS_INFO_KHR, nullptr, x.as}; x.addr = vkGetAccelerationStructureDeviceAddressKHR(g.dev, &ai); };
        if (!refit) create(m.blas, sz.accelerationStructureSize);
        scratch = g.buffer((refit ? sz.updateScratchSize : sz.buildScratchSize) + al, "hair BLAS scratch"); b.srcAccelerationStructure = refit ? m.blas.as : VK_NULL_HANDLE; b.dstAccelerationStructure = m.blas.as; b.scratchData.deviceAddress = (scratch.addr + al - 1) & ~(al - 1);
        const VkAccelerationStructureBuildRangeInfoKHR rg{prims, 0, 0, 0}, *pr = &rg; VkQueryPool qp = VK_NULL_HANDLE; VkQueryPoolCreateInfo qi{VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO}; qi.queryType = VK_QUERY_TYPE_ACCELERATION_STRUCTURE_COMPACTED_SIZE_KHR; qi.queryCount = 1; if (!moving) VKC(vkCreateQueryPool(g.dev, &qi, nullptr, &qp));
        try {
            g.submit([&](VkCommandBuffer cb) { Gpu::barrierAll(cb); if (qp) vkCmdResetQueryPool(cb, qp, 0, 1); vkCmdBuildAccelerationStructuresKHR(cb, 1, &b, &pr); Gpu::barrierAll(cb); if (qp) vkCmdWriteAccelerationStructuresPropertiesKHR(cb, 1, &m.blas.as, VK_QUERY_TYPE_ACCELERATION_STRUCTURE_COMPACTED_SIZE_KHR, qp, 0); Gpu::barrierAll(cb); });
            g.destroy(scratch); if (!moving) g.destroy(in); VkDeviceSize cs = 0;
            if (qp && vkGetQueryPoolResults(g.dev, qp, 0, 1, 8, &cs, 8, VK_QUERY_RESULT_64_BIT | VK_QUERY_RESULT_WAIT_BIT) == VK_SUCCESS && cs && cs < m.blas.buf.size * 9 / 10) {
                bool ok = true; try { create(nb, cs); } catch (const Error& e) { if (e.code != Err::OutOfMemory) throw; ok = false; freeBlas(nb); } // no room for the copy: keep the uncompacted one
                if (ok) { g.submit([&](VkCommandBuffer cb) { Gpu::barrierAll(cb); VkCopyAccelerationStructureInfoKHR ci{VK_STRUCTURE_TYPE_COPY_ACCELERATION_STRUCTURE_INFO_KHR, nullptr, m.blas.as, nb.as, VK_COPY_ACCELERATION_STRUCTURE_MODE_COMPACT_KHR}; vkCmdCopyAccelerationStructureKHR(cb, &ci); Gpu::barrierAll(cb); }); freeBlas(m.blas); m.blas = nb; nb = Blas{}; }
            }
        } catch (...) { if (qp) vkDestroyQueryPool(g.dev, qp, nullptr); throw; } if (qp) vkDestroyQueryPool(g.dev, qp, nullptr);
    } catch (const Error& e) {
        if (g.lost) throw; g.destroy(scratch); freeBlas(nb); freeBlas(m.blas); m.blasDirty = true;
        if (e.code == Err::OutOfMemory) throw Error(Err::OutOfMemory, std::string("not enough GPU memory to ray trace ") + (cloud ? "a point cloud of " + std::to_string(prims) + " points" : "hair of " + std::to_string(m.rec.triCount) + " segments (" + std::to_string(prims) + " triangles)") + ". Use fewer children or fewer steps per strand, or the raster tier on a card without ray tracing. " + e.what());
        throw;
    }
    m.blasDirty = false;
}

} // namespace tb
