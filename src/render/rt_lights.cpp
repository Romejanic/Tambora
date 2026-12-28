// Tiers 1 and 2: light lists per 8 x 8 tile (shaders/lib/rt_tiles.glsl) and lighting at half resolution (shaders/lib/rt_lowres.glsl), both after
// Unreal's MegaLights. Called from rtSample (realtime.cpp).
#include "renderer.h"
#include "realtime.h"
#include <cstdlib>
#include <cstring>

namespace tb {
using namespace gpu;
static int envSwitch(const char* n) { const char* e = std::getenv(n); return e && *e ? *e == '1' : -1; } // 1 or 0 for measurements, read at every frame
static uint32_t envNum(const char* n, uint32_t d) { const char* e = std::getenv(n); return e && *e ? (uint32_t)std::atoi(e) : d; }

// Lists help where many lights compete; with one light, or "all lights" (direct 0), there is nothing to choose
bool Renderer::rtLists(uint32_t direct) const { const int e = envSwitch("TAMBORA_LIGHT_LISTS"); return (e >= 0 ? e == 1 : (set_.flags & RTS_LISTS) != 0) && direct != 0 && f_.aliasCount > 1 && f_.lightCandidates >= 2; }
// A setting, off by default, for real-time frames (viewport, real-time F12) only. Accumulated stills keep full-resolution lighting: there the lit
// pixels' samples are shared by their neighbours, the noise comes in clumps, and Open Image Denoise leaves it (Classroom, 32 frames denoised: error
// .0365 against .0213 for Full at the same time; even Full at 8 frames, the samples Half lights itself, gives .0248; lights_comparison/README.txt).
// TAMBORA_HALF_LIGHT=1 still forces it on stills to measure them; light passes, AOVs, light groups or shadow catchers then keep full resolution.
bool Renderer::rtLowres() const {
    const bool live = rt_ && rt_->live; const int e = envSwitch("TAMBORA_HALF_LIGHT"); if (e == 0 || (e < 0 && (!live || !(set_.flags & RTS_HALF_LIGHT)))) return false;
    const bool split = (set_.passMask & ((1u << TB_PASS_AO) - (1u << TB_PASS_DIFF_DIR))) || f_.aovCount || f_.lightGroupCount; // depth, normals, object ids and the like are fine; subsurface walks start in rt_gbuf for every pixel and go to the film themselves
    return live || (!split && !sc_.hasCatcher);
}

void Renderer::rtLightsSetup(RtFrame& rf, bool lists, bool fresh) {
    RtState& S = *rt_; const VkDeviceSize n = (VkDeviceSize)w_ * h_;
    if (S.low) { rf.flags |= RTF_LOWRES; if (!S.live) { if (S.litLow.size < n * 32) { g_.destroy(S.litLow); S.litLow = g_.buffer(n * 32, "resampled light (stills)"); } rf.lit = S.litLow.addr; } } // the light of the lit pixels, for the others
    if (!lists) { S.tw = S.th = 0; return; } // re-enabling lists must start from fresh samples
    const uint32_t tw = (w_ + 7) / 8, th = (h_ + 7) / 8; if (S.tw != tw || S.th != th || !S.tiles || S.tileOf.size < n * 4) { g_.destroy(S.tiles); g_.destroy(S.tileOf); S.tiles = g_.buffer((VkDeviceSize)tw * th * 96 * 4, "light lists"); S.tileOf = g_.buffer(n * 4, "light list of each pixel"); S.tw = tw; S.th = th; fresh = true; }
    rf.flags |= RTF_LISTS | (fresh ? RTF_LISTS_NEW : 0); rf.tiles = S.tiles.addr; rf.tileOf = S.tileOf.addr; rf.tilesX = tw;
    // Half the candidates from the table of all lights, half from the list. Lights not on the list keep a fifth of their resampling target
    // (any positive target leaves the estimate unbiased; tests/test_light_lists.py). Measured 21 Dec 2026, raw error at 32 frames, global share
    // / target factor 13/64 0.2, 32/64 1, 32/64 0.2: 500 lamps direct light .0188 .0224 .0188; Classroom .0481 (mean -0.2 %) .0533 .0484.
    rf.tileCap = std::clamp(envNum("TAMBORA_LIST_CAP", 32), 1u, 32u);
    rf.tileGlobal = std::min(envNum("TAMBORA_LIST_GLOBAL", 32), 63u);
    const char* hid = std::getenv("TAMBORA_LIST_HIDDEN");
    const float value = hid && *hid ? (float)std::atof(hid) : .2f;
    const float hidden = value > 0.f && value <= 1.f ? value : .2f;
    std::memcpy(&rf.tileHidden, &hidden, 4);
}

// mode 0 after the G-buffer: pixels without an alike lit neighbour are lit after all ; mode 1 after the shading: the others take their neighbours' light
void Renderer::rtLowresPass(uint32_t mode) {
    RtState& S = *rt_; auto R = [](const Buffer& b, Use u) { return Graph::r(b, u); }; const uint32_t cur = S.live ? S.flip : 0; Push p{}; p.u[0] = mode;
    if (mode == 0) { p.p[3] = counters_.addr; p.p[4] = S.qG.addr; full("half resolution light: who is lit", "rt_lowres.comp", p, {R(S.surf[cur], Use::CompRW), R(S.gbuf, Use::CompR), R(counters_, Use::CompRW), R(S.qG, Use::CompW), R(S.rays, Use::CompR)}); return; }
    std::vector<Graph::Ref> u = {R(S.surf[cur], Use::CompR), R(S.gbuf, Use::CompR), R(S.live ? S.lit : S.litLow, Use::CompRW)}; if (!S.live) u.push_back(R(film_, Use::CompRW)); if (dims()) u.push_back(R(S.medT, Use::CompR));
    const int mean = envSwitch("TAMBORA_HALF_MEAN"); p.u[1] = mean >= 0 ? uint32_t(mean) : uint32_t(!S.live); /* stills: weighted mean of the alike lit pixels (less noise, measured); live: one of them, the temporal filter averages */ full("half resolution light: the others", "rt_lowres.comp", p, u);
}

void Renderer::rtTilesBuild() {
    RtState& S = *rt_; auto R = [](const Buffer& b, Use u) { return Graph::r(b, u); }; const uint32_t cur = S.live ? S.flip : 0; Push p{};
    std::vector<Graph::Ref> refs = {R(S.surf[cur], Use::CompR), R(S.di[cur], Use::CompR), R(S.vis, Use::CompR), R(S.tiles, Use::CompRW)};
    if (S.pick) refs.push_back(R(S.pick, Use::CompR)); // partners chosen by rt_quads
    full("light lists", "rt_tiles.comp", p, refs);
}
} // namespace tb
