#include "render/renderer.h"
#include <algorithm>

namespace tb {
// Advance history once per completed frame. The normal render passes always refer
// to the original film. Path and resolve scratch are idle until the next sample.
void Renderer::reconstruct() {
    const bool reuse = validHistory_ && set_.resetHistory != 1 && lastFrame_ + 1 == set_.frameIndex &&
                       sc_.look == lastLook_ && sc_.lampRevision == lastLampRevision_ &&
                       f_.cam.type <= gpu::CAM_ORTHO && !(f_.flags & gpu::FR_MOTION);
    validHistory_ = false;
    for (auto& b : history_) if (!b) b = g_.buffer(VkDeviceSize(w_) * h_ * 64, "path history");
    Push p{};
    p.p[0] = history_[0].addr;
    p.p[1] = history_[1].addr;
    p.u[1] = done_;
    p.u[2] = reuse;
    std::vector<Graph::Ref> inputs = {Graph::r(film_, Use::CompRW), Graph::r(history_[1], Use::CompW)};
    if (reuse) inputs.push_back(Graph::r(history_[0], Use::CompR));
    if (adapt_) inputs.push_back(Graph::r(adapt_, Use::CompR));
    full("path reprojection", "pt_reconstruct.comp", p, std::move(inputs));
    Buffer *in = &paths_, *out = &resolve_;
    for (uint32_t step = 1; step <= 8; step *= 2) {
        p.u[0] = step;
        p.p[2] = in->addr;
        p.p[3] = out->addr;
        full("path filter", "pt_reconstruct.comp", p, {
            Graph::r(history_[1], step == 8 ? Use::CompRW : Use::CompR), Graph::r(*in, Use::CompR),
            Graph::r(step == 8 ? film_ : *out, Use::CompRW)});
        std::swap(in, out);
    }
    gr_.execute();
    std::swap(history_[0], history_[1]);
    lastFrame_ = set_.frameIndex;
    lastLook_ = sc_.look;
    lastLampRevision_ = sc_.lampRevision;
    filtered_ = true;
    validHistory_ = f_.cam.type <= gpu::CAM_ORTHO && !(f_.flags & gpu::FR_MOTION);
}
} // namespace tb
