#pragma once
#include "core/gpu.h"
#include "core/graph.h"
#include "tambora.h"
namespace tb {
// tbTestVm: runs one material program over an image of a small brute-force traced mesh (tests/test_vm_blender.py)
struct VmTest {
    Gpu& g; Graph& graph; std::map<std::pair<uint32_t, uint32_t>, VkPipeline> pipes; // by (registers, families)
    VmTest(Gpu& gpu, Graph& gr) : g(gpu), graph(gr) {}
    ~VmTest() { for (auto& p : pipes) vkDestroyPipeline(g.dev, p.second, nullptr); }
    void run(tbVmTest& d);
};
}
