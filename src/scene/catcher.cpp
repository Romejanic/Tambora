// Second TLAS for shadow catchers: the same instance list (shaders index instances by position) with every other object switched off; lamps stay.
#include "scene.h"
namespace tb {
void Scene::freeCatcherTlas() { if (catcherTlas_) vkDestroyAccelerationStructureKHR(g.dev, catcherTlas_, nullptr); catcherTlas_ = VK_NULL_HANDLE; catcherTlasAddr = 0; for (Buffer* b : {&bCatchInst_, &bCatchTlas_, &bCatchScratch_}) g.destroy(*b); }
void Scene::buildCatcherTlas(std::vector<VkAccelerationStructureInstanceKHR> v, uint32_t n) { // after recordPose: the BLASes already have their shape at this time
    for (size_t i = 0; i < insts.size(); i++) if (!(insts[i].flags & gpu::INST_SHADOW_CATCHER)) { v[i].mask = 0; v[i].accelerationStructureReference = 0; }
    const VkDeviceSize bytes = v.size() * sizeof v[0]; if (bCatchInst_.size < bytes) freeCatcherTlas(); if (!bCatchInst_) bCatchInst_ = g.buffer(bytes, "catcher instances", Mem::Upload, VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_BUILD_INPUT_READ_ONLY_BIT_KHR); g.write(bCatchInst_, 0, v.data(), bytes);
    VkAccelerationStructureGeometryKHR geo{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_GEOMETRY_KHR}; geo.geometryType = VK_GEOMETRY_TYPE_INSTANCES_KHR; geo.geometry.instances = {VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_GEOMETRY_INSTANCES_DATA_KHR}; geo.geometry.instances.data.deviceAddress = bCatchInst_.addr;
    VkAccelerationStructureBuildGeometryInfoKHR b{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_BUILD_GEOMETRY_INFO_KHR}; b.type = VK_ACCELERATION_STRUCTURE_TYPE_TOP_LEVEL_KHR; b.flags = VK_BUILD_ACCELERATION_STRUCTURE_PREFER_FAST_TRACE_BIT_KHR; b.geometryCount = 1; b.pGeometries = &geo;
    const uint32_t cap = uint32_t(bCatchInst_.size / sizeof v[0]); VkAccelerationStructureBuildSizesInfoKHR sz{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_BUILD_SIZES_INFO_KHR}; vkGetAccelerationStructureBuildSizesKHR(g.dev, VK_ACCELERATION_STRUCTURE_BUILD_TYPE_DEVICE_KHR, &b, &cap, &sz); const VkDeviceSize al = g.caps.scratchAlign;
    if (!catcherTlas_) {
        bCatchTlas_ = g.buffer(sz.accelerationStructureSize, "catcher TLAS", Mem::Device, VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_STORAGE_BIT_KHR); bCatchScratch_ = g.buffer(sz.buildScratchSize + al, "catcher TLAS scratch"); VkAccelerationStructureCreateInfoKHR ci{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_CREATE_INFO_KHR}; ci.buffer = bCatchTlas_.buf; ci.size = sz.accelerationStructureSize; ci.type = b.type;
        VKC(vkCreateAccelerationStructureKHR(g.dev, &ci, nullptr, &catcherTlas_)); VkAccelerationStructureDeviceAddressInfoKHR ai{VK_STRUCTURE_TYPE_ACCELERATION_STRUCTURE_DEVICE_ADDRESS_INFO_KHR, nullptr, catcherTlas_}; catcherTlasAddr = vkGetAccelerationStructureDeviceAddressKHR(g.dev, &ai);
    }
    b.dstAccelerationStructure = catcherTlas_; b.scratchData.deviceAddress = (bCatchScratch_.addr + al - 1) & ~(al - 1); const VkAccelerationStructureBuildRangeInfoKHR rg{n, 0, 0, 0}; const VkAccelerationStructureBuildRangeInfoKHR* pr = &rg;
    g.submit([&](VkCommandBuffer c) { Gpu::barrierAll(c); vkCmdBuildAccelerationStructuresKHR(c, 1, &b, &pr); Gpu::barrierAll(c); });
}
} // namespace tb
