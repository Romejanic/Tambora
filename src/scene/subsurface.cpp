// One small TLAS per mesh with subsurface materials: the mesh alone, in object space. Subsurface rays can then never see another object, however many there are.
#include "scene.h"
#include <cstring>
namespace tb {
static VkAccelerationStructureBuildGeometryInfoKHR info(VkAccelerationStructureGeometryKHR& geo, VkDeviceAddress inst) {
    geo = {VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_GEOMETRY_KHR}; geo.geometryType = VK_GEOMETRY_TYPE_INSTANCES_KHR; geo.geometry.instances = {VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_GEOMETRY_INSTANCES_DATA_KHR}; geo.geometry.instances.data.deviceAddress = inst;
    VkAccelerationStructureBuildGeometryInfoKHR b{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_BUILD_GEOMETRY_INFO_KHR}; b.type = VK_ACCELERATION_STRUCTURE_TYPE_TOP_LEVEL_KHR; b.flags = VK_BUILD_ACCELERATION_STRUCTURE_PREFER_FAST_TRACE_BIT_KHR; b.geometryCount = 1; b.pGeometries = &geo; return b;
}
bool Scene::objectTlases() {
    std::vector<uint32_t> ids; std::vector<VkDeviceAddress> blas; if (g.caps.rayQuery) for (uint32_t i = 0; i < meshes.size(); i++) if (meshes[i].alive && meshes[i].sss && meshes[i].rec.triCount) { ids.push_back(i); blas.push_back(meshes[i].blas.addr); }
    if (ids == objMesh_ && blas == objBlas_) return false;
    for (auto a : objTlas_) vkDestroyAccelerationStructureKHR(g.dev, a, nullptr); objTlas_.clear(); objMesh_ = ids; objBlas_ = blas; for (Buffer* b : {&bObjTlas_, &bObjInst_, &bObjScratch_}) g.destroy(*b); for (auto& m : meshes) m.rec.sssTlas = 0;
    const uint32_t n = (uint32_t)ids.size(), one = 1; if (!n) return true; const VkDeviceSize al = g.caps.scratchAlign;
    std::vector<VkAccelerationStructureInstanceKHR> v(n); for (uint32_t i = 0; i < n; i++) { auto& d = v[i]; std::memset(&d, 0, sizeof d); d.transform.matrix[0][0] = d.transform.matrix[1][1] = d.transform.matrix[2][2] = 1; d.mask = 255; d.flags = VK_GEOMETRY_INSTANCE_TRIANGLE_FACING_CULL_DISABLE_BIT_KHR; d.accelerationStructureReference = blas[i]; }
    bObjInst_ = g.uploadBytes(v.data(), n * sizeof v[0], "object TLAS instances", VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_BUILD_INPUT_READ_ONLY_BIT_KHR);
    VkAccelerationStructureGeometryKHR geo; auto b = info(geo, bObjInst_.addr); VkAccelerationStructureBuildSizesInfoKHR sz{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_BUILD_SIZES_INFO_KHR}; vkGetAccelerationStructureBuildSizesKHR(g.dev, VK_ACCELERATION_STRUCTURE_BUILD_TYPE_DEVICE_KHR, &b, &one, &sz);
    const VkDeviceSize stride = (sz.accelerationStructureSize + 255) & ~VkDeviceSize(255); bObjTlas_ = g.buffer(stride * n, "object TLAS", Mem::Device, VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_STORAGE_BIT_KHR); objScratchStride_ = (sz.buildScratchSize + al - 1) & ~(al - 1); bObjScratch_ = g.buffer(objScratchStride_ * n + al, "object TLAS scratch");
    for (uint32_t i = 0; i < n; i++) {
        VkAccelerationStructureCreateInfoKHR ci{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_CREATE_INFO_KHR}; ci.buffer = bObjTlas_.buf; ci.offset = stride * i; ci.size = sz.accelerationStructureSize; ci.type = b.type; VkAccelerationStructureKHR as; VKC(vkCreateAccelerationStructureKHR(g.dev, &ci, nullptr, &as)); objTlas_.push_back(as);
        VkAccelerationStructureDeviceAddressInfoKHR ai{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_DEVICE_ADDRESS_INFO_KHR, nullptr, as}; meshes[ids[i]].rec.sssTlas = vkGetAccelerationStructureDeviceAddressKHR(g.dev, &ai);
    }
    g.submit([&](VkCommandBuffer c) { Gpu::barrierAll(c); recordObjectTlases(c, false); Gpu::barrierAll(c); }); return true;
}
// movingOnly: after the BLAS of deforming meshes changed shape
void Scene::recordObjectTlases(VkCommandBuffer c, bool movingOnly) {
    const uint32_t n = (uint32_t)objMesh_.size(); if (!n) return; const VkDeviceSize al = g.caps.scratchAlign, base = (bObjScratch_.addr + al - 1) & ~(al - 1);
    std::vector<VkAccelerationStructureGeometryKHR> geo(n); std::vector<VkAccelerationStructureBuildGeometryInfoKHR> bi; static const VkAccelerationStructureBuildRangeInfoKHR rg{1, 0, 0, 0}; std::vector<const VkAccelerationStructureBuildRangeInfoKHR*> ri;
    for (uint32_t i = 0; i < n; i++) if (!movingOnly || (meshes[objMesh_[i]].rec.flags & gpu::MESH_HAS_MOTION)) { auto b = info(geo[i], bObjInst_.addr + i * sizeof(VkAccelerationStructureInstanceKHR)); b.dstAccelerationStructure = objTlas_[i]; b.scratchData.deviceAddress = base + objScratchStride_ * i; bi.push_back(b); ri.push_back(&rg); }
    if (!bi.empty()) vkCmdBuildAccelerationStructuresKHR(c, (uint32_t)bi.size(), bi.data(), ri.data());
}
} // namespace tb
