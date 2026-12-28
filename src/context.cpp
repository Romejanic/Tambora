#include "context.h"
#include <cstdlib>
using namespace tb;
void tbContext::testTriangle(uint32_t w, uint32_t h, float* rgba) {
    if (!w || !h || w > 16384 || h > 16384) throw Error(Err::BadArgument, "bad size");
    Image im{}; Buffer rb{}; VkPipeline p = VK_NULL_HANDLE;
    auto clean = [&] { if (p) vkDestroyPipeline(gpu.dev, p, nullptr); gpu.destroy(im); gpu.destroy(rb); };
    try {
        im = gpu.image(w, h, VK_FORMAT_R32G32B32A32_SFLOAT, VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT, "triangle");
        rb = gpu.buffer((VkDeviceSize)w * h * 16, "triangle readback", Mem::Readback);
        p = makeGraphics(gpu, {.vert = "triangle.vert", .frag = "triangle.frag", .spec = {}, .color = {VK_FORMAT_R32G32B32A32_SFLOAT}});
        // negative self-test: leave the write undeclared so the graph emits no barrier; sync validation must object
        std::vector<Graph::Ref> uses; if (!std::getenv("TAMBORA_SELFTEST_HAZARD")) uses.push_back(Graph::r(im, Use::Color));
        graph.pass("triangle", uses, [&](VkCommandBuffer c) {
            VkRenderingAttachmentInfo a{VK_STRUCTURE_TYPE_RENDERING_ATTACHMENT_INFO}; a.imageView = im.view; a.imageLayout = VK_IMAGE_LAYOUT_GENERAL; a.loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR; a.storeOp = VK_ATTACHMENT_STORE_OP_STORE; a.clearValue.color = {{0.05f, 0.05f, 0.05f, 1}};
            VkRenderingInfo ri{VK_STRUCTURE_TYPE_RENDERING_INFO}; ri.renderArea.extent = {w, h}; ri.layerCount = 1; ri.colorAttachmentCount = 1; ri.pColorAttachments = &a;
            vkCmdBeginRendering(c, &ri); vkCmdBindPipeline(c, VK_PIPELINE_BIND_POINT_GRAPHICS, p);
            VkViewport v{0, 0, (float)w, (float)h, 0, 1}; VkRect2D s{{0, 0}, {w, h}}; vkCmdSetViewport(c, 0, 1, &v); vkCmdSetScissor(c, 0, 1, &s); vkCmdDraw(c, 3, 1, 0, 0); vkCmdEndRendering(c);
        });
        graph.pass("copy", {Graph::r(im, Use::XferR), Graph::r(rb, Use::XferW)}, [&](VkCommandBuffer c) {
            VkBufferImageCopy r{}; r.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1}; r.imageExtent = {w, h, 1}; vkCmdCopyImageToBuffer(c, im.img, VK_IMAGE_LAYOUT_GENERAL, rb.buf, 1, &r);
        });
        graph.pass("host", {Graph::r(rb, Use::Host)}, [](VkCommandBuffer) {});
        graph.execute(); gpu.read(rb, 0, rgba, (size_t)w * h * 16);
    } catch (...) { clean(); throw; }
    clean();
}
