// Final-frame denoiser: Intel Open Image Denoise, loaded at run time. The engine works without it.
#pragma once
#include "core/gpu.h"
namespace tb {
class Denoiser {
public:
    explicit Denoiser(Gpu& g) : g_(g) {}
    ~Denoiser();
    bool available(std::string* why = nullptr); // loads the library on first use
    // Filters `rgba` (premultiplied, HDR) in place; alpha is untouched. Images are w*h*4 floats. High quality filters the albedo and normal images first; `fast`
    // takes them as they are. Runs on the GPU Vulkan uses when Open Image Denoise supports it and memory allows, else on the CPU. False: not done, `why` says what happened.
    // slow: why the graphics card did not do it although it could have (no memory left, an error)
    bool run(uint32_t w, uint32_t h, std::vector<float>& rgba, const std::vector<float>& albedo, const std::vector<float>& normal, bool fast, std::string& why, std::string* slow = nullptr);
    // The same without a detour through the processor: `m` holds colour, albedo, normal and room for the result, each w*h vec4. Only when sharing() says yes.
    bool sharing();
    bool runShared(uint32_t w, uint32_t h, Gpu::Exported& m, bool fast, std::string& why);
    void take(Denoiser& old); // the open device outlives a scene: opening one costs about 100 ms
    bool tight() const { return tight_; } // the last picture failed for lack of GPU memory
    void rest();              // after use: lets go of the device when GPU memory is short
    const std::string& device() const { return name_; }
private:
    Gpu& g_; void* dev_ = nullptr; bool cpu_ = false, tight_ = false; std::string error_, name_;
    bool open(bool cpu); void close();
    bool filter(uint32_t w, uint32_t h, std::vector<float>* rgba, const std::vector<float>* albedo, const std::vector<float>* normal, Gpu::Exported* shared, bool fast, std::string& why);
};
} // namespace tb
