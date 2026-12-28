#include "vm_test.h"
#include "shared/types.h"
#include <chrono>
#include <cmath>
#include <cstring>
namespace tb {
using namespace gpu;
static uint32_t fnv1a(const char* s) { uint32_t h = 2166136261u; for (; *s; s++) { h ^= (uint8_t)*s; h *= 16777619u; } return h; }
static uint32_t packOct(const float* n) {
    float x = n[0], y = n[1], z = n[2], l = std::fabs(x) + std::fabs(y) + std::fabs(z); if (!(l > 1e-20f)) { x = y = 0; z = l = 1; }
    x /= l; y /= l; if (z < 0) { float a = (1 - std::fabs(y)) * (x >= 0 ? 1.f : -1.f), b = (1 - std::fabs(x)) * (y >= 0 ? 1.f : -1.f); x = a; y = b; }
    auto q = [](float v) { return (uint32_t)(uint16_t)(int16_t)std::lround(std::fmin(std::fmax(v, -1.f), 1.f) * 32767.f); }; return q(x) | q(y) << 16;
}
static Affine inverse(const Affine& a) {
    const float *r = &a.r0.x, *s = &a.r1.x, *t = &a.r2.x; float c0[3] = {s[1] * t[2] - s[2] * t[1], s[2] * t[0] - s[0] * t[2], s[0] * t[1] - s[1] * t[0]}, c1[3] = {t[1] * r[2] - t[2] * r[1], t[2] * r[0] - t[0] * r[2], t[0] * r[1] - t[1] * r[0]},
          c2[3] = {r[1] * s[2] - r[2] * s[1], r[2] * s[0] - r[0] * s[2], r[0] * s[1] - r[1] * s[0]}, d = r[0] * c0[0] + r[1] * c0[1] + r[2] * c0[2]; d = d != 0 ? 1 / d : 0;
    Affine o; float* rows[3] = {&o.r0.x, &o.r1.x, &o.r2.x}; for (int k = 0; k < 3; k++) { rows[k][0] = c0[k] * d; rows[k][1] = c1[k] * d; rows[k][2] = c2[k] * d; rows[k][3] = -(rows[k][0] * r[3] + rows[k][1] * s[3] + rows[k][2] * t[3]); } return o;
}
static Affine affine(const float* m) { Affine a; std::memcpy(&a, m, sizeof a); return a; }

void VmTest::run(tbVmTest& d) {
    if (!d.width || !d.height || (uint64_t)d.width * d.height > (1u << 24) || !d.code || !d.codeWords || d.pc >= d.codeWords || !d.camera || !d.out || (d.imageCount && !d.images)) throw Error(Err::BadArgument, "bad VM test");
    std::vector<Buffer> bufs; std::vector<Image> ims; std::vector<uint32_t> slots;
    auto clean = [&] { for (auto s : slots) g.removeTexture(s, false); for (auto& i : ims) g.destroy(i); for (auto& b : bufs) g.destroy(b); };
    auto put = [&](const void* p, size_t n, const char* name) { bufs.push_back(g.uploadBytes(p, n, name)); return bufs.back().addr; };
    try {
        std::vector<uint32_t> code(d.code, d.code + d.codeWords); Frame f{};
        for (uint32_t i = 0; i < d.imageCount; i++) { // code[imageWords[i]] receives the texture slot, as the exporter does it
            static const VkFormat fmt[3][2] = {{VK_FORMAT_R8G8B8A8_UNORM, VK_FORMAT_R8G8B8A8_SRGB}, {VK_FORMAT_R16G16B16A16_SFLOAT, VK_FORMAT_R16G16B16A16_SFLOAT}, {VK_FORMAT_R32G32B32A32_SFLOAT, VK_FORMAT_R32G32B32A32_SFLOAT}}; static const size_t bpp[3] = {4, 8, 16};
            const tbImageDesc& q = ((const tbImageDesc*)d.images)[i]; if (q.format > 2 || !q.width || !q.height || !q.data || d.imageWords[i] >= code.size()) throw Error(Err::BadArgument, "bad test image");
            uint32_t mips = 1; if (q.mips) while ((std::max(q.width, q.height) >> mips) != 0) mips++;
            ims.push_back(g.image(q.width, q.height, fmt[q.format][q.srgb ? 1 : 0], VK_IMAGE_USAGE_SAMPLED_BIT, "vm test", mips)); g.writeImage(ims.back(), q.data, (size_t)q.width * q.height * bpp[q.format], bpp[q.format], mips > 1);
            slots.push_back(g.addTexture(ims.back())); uint32_t& w = code[d.imageWords[i]]; w = (w & 0xffff0000u) | slots.back();
        }
        f.code = put(code.data(), code.size() * 4, "vm code"); f.codeLast = (uint32_t)code.size() - 1; f.checks = g.checks.addr;
        uint32_t tris = 0;
        if (d.mesh && d.instance) {
            const tbMeshDesc& m = *d.mesh; const tbInstance& in = *d.instance; if (!m.positions || !m.indices || !m.triCount || m.triCount > 20000 || m.structSize != sizeof m) throw Error(Err::BadArgument, "bad test mesh");
            tris = m.triCount; std::vector<uint32_t> nrm(tris * 3), mat(tris);
            for (uint32_t t = 0; t < tris; t++) {
                bool smooth = false;
                for (int k = 0; k < 3; k++) { if (m.indices[3 * t + k] >= m.vertCount) throw Error(Err::BadArgument, "mesh index out of range"); nrm[3 * t + k] = packOct(m.cornerNormals ? m.cornerNormals + 9 * t + 3 * k : in.matrix); smooth |= nrm[3 * t + k] != nrm[3 * t]; }
                mat[t] = smooth && m.cornerNormals ? 1u << 16 : 0;
            }
            Mesh r{}; r.idx = put(m.indices, tris * 12ull, "idx"); r.pos = r.posNext = put(m.positions, m.vertCount * 12ull, "pos"); r.nrm = put(nrm.data(), nrm.size() * 4, "nrm"); r.triMat = put(mat.data(), mat.size() * 4, "mat"); r.uvAttr = ~0u;
            std::vector<Attr> at(m.attributeCount); const auto* src = (const tbAttribute*)m.attributes;
            for (uint32_t a = 0; a < m.attributeCount; a++) {
                const size_t n = src[a].domain == 0 ? m.vertCount : src[a].domain == 1 ? tris * 3ull : src[a].domain == 2 ? tris : 1; if (src[a].domain > 3 || src[a].components < 1 || src[a].components > 4) throw Error(Err::BadArgument, "bad attribute");
                at[a] = {fnv1a(src[a].name), src[a].domain, src[a].components, 0, put(src[a].data, n * src[a].components * 4, "attribute")}; if (m.activeUV && !std::strcmp(m.activeUV, src[a].name)) r.uvAttr = a;
            }
            if (!at.empty()) r.attrs = put(at.data(), at.size() * sizeof(Attr), "attributes");
            r.attrCount = m.attributeCount; r.triCount = tris; r.vertCount = m.vertCount; r.orcoLoc = {m.texspaceLoc[0], m.texspaceLoc[1], m.texspaceLoc[2]}; r.orcoSize = {m.texspaceSize[0], m.texspaceSize[1], m.texspaceSize[2]}; f.meshes = put(&r, sizeof r, "mesh");
            Instance i{}; i.toWorld = i.toWorldNext = i.toWorldPrev = affine(in.matrix); i.toObject = inverse(i.toWorld); i.passObject = in.passObject; std::memcpy(&i.random, &in.random, 4); i.color = {in.color[0], in.color[1], in.color[2], in.color[3]}; i.objLoc = {in.objLoc[0], in.objLoc[1], in.objLoc[2]};
            const Affine& w = i.toWorld; const float det = w.r0.x * (w.r1.y * w.r2.z - w.r1.z * w.r2.y) - w.r0.y * (w.r1.x * w.r2.z - w.r1.z * w.r2.x) + w.r0.z * (w.r1.x * w.r2.y - w.r1.y * w.r2.x); i.flags = det < 0 ? INST_NEGATIVE_SCALE : 0; f.instances = put(&i, sizeof i, "instance");
            Material mt{}; mt.passIndex = d.passIndex; f.materials = put(&mt, sizeof mt, "material");
        } else if (d.kind != 4 && d.kind != 5) throw Error(Err::BadArgument, "this kind of VM test needs a mesh");
        f.cam.toWorld = affine(d.camera->matrix); f.cam.frustum = {d.camera->frustum[0], d.camera->frustum[1], d.camera->frustum[2], d.camera->frustum[3]}; f.cam.type = d.camera->type; f.width = d.width; f.height = d.height;
        const VkDeviceAddress frame = put(&f, sizeof f, "frame"); const size_t bytes = (size_t)d.width * d.height * 32;
        bufs.push_back(g.buffer(bytes, "vm test out")); const Buffer out = bufs.back(); bufs.push_back(g.buffer(bytes, "vm test readback", Mem::Readback)); const Buffer rb = bufs.back();
        const auto key = std::make_pair(d.registers, d.families); d.pipelineMs = 0;
        if (!pipes.count(key)) {
            std::vector<uint32_t> spec(26, ~0u); spec[20] = d.registers; spec[21] = d.families; const auto t0 = std::chrono::steady_clock::now();
            pipes[key] = makeCompute(g, "vm_test.comp", spec); d.pipelineMs = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
        }
        struct { uint64_t frame, p[10]; uint32_t u[8]; } push{}; push.frame = frame; push.p[0] = out.addr; const uint32_t u[8] = {d.width, d.height, d.kind, d.pc, d.pathFlags, d.depth, tris, 0}; std::memcpy(push.u, u, sizeof u);
        graph.resetTimings();
        graph.pass("vm test", {Graph::r(out, Use::CompW)}, [&](VkCommandBuffer c) {
            vkCmdBindPipeline(c, VK_PIPELINE_BIND_POINT_COMPUTE, pipes[key]); vkCmdBindDescriptorSets(c, VK_PIPELINE_BIND_POINT_COMPUTE, g.pipeLayout, 0, 1, &g.set, 0, nullptr);
            vkCmdPushConstants(c, g.pipeLayout, VK_SHADER_STAGE_ALL, 0, sizeof push, &push); vkCmdDispatch(c, (d.width + 7) / 8, (d.height + 7) / 8, 1);
        });
        graph.pass("copy", {Graph::r(out, Use::XferR), Graph::r(rb, Use::XferW)}, [&](VkCommandBuffer c) { VkBufferCopy r{0, 0, bytes}; vkCmdCopyBuffer(c, out.buf, rb.buf, 1, &r); });
        graph.pass("host", {Graph::r(rb, Use::Host)}, [](VkCommandBuffer) {});
        graph.execute(); d.gpuMs = 0; for (auto& t : graph.timings()) if (t.name == "vm test") d.gpuMs = t.ms;
        g.read(rb, 0, d.out, bytes);
    } catch (...) { clean(); throw; }
    clean();
}
}
