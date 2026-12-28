// What AMD's FSR 3.1 upscaler (third_party/ffx_fsr3, MIT licence) asks of an engine: its constants, reads and writes, answered from Tambora's bindless images and
// buffer addresses. The names and what each function returns follow ffx_fsr3upscaler_callbacks_glsl.h of FidelityFX SDK 1.1.4,
// Copyright (C) 2024 Advanced Micro Devices, Inc., MIT licence (third_party/ffx_fsr3/LICENSE.txt). Reads outside a picture are clamped to its edge.
#ifndef TB_FSR3_CALLBACKS_GLSL
#define TB_FSR3_CALLBACKS_GLSL
#define FFX_GPU 1
#define FFX_GLSL 1
#define FFX_FSR3UPSCALER_OPTION_HDR_COLOR_INPUT 1
#define FFX_FSR3UPSCALER_OPTION_LOW_RESOLUTION_MOTION_VECTORS 1
#define FFX_FSR3UPSCALER_OPTION_JITTERED_MOTION_VECTORS 0
#define FFX_FSR3UPSCALER_OPTION_INVERTED_DEPTH 1
#define FFX_FSR3UPSCALER_OPTION_UPSAMPLE_USE_LANCZOS_TYPE 2
#define FFX_FSR3UPSCALER_OPTION_REPROJECT_USE_LANCZOS_TYPE 0
#define FFX_FSR3UPSCALER_OPTION_UPSAMPLE_SAMPLERS_USE_DATA_HALF 0
#define FFX_FSR3UPSCALER_OPTION_ACCUMULATE_SAMPLERS_USE_DATA_HALF 0
#define FFX_FSR3UPSCALER_OPTION_REPROJECT_SAMPLERS_USE_DATA_HALF 0
#define FFX_FSR3UPSCALER_OPTION_POSTPROCESSLOCKSTATUS_SAMPLERS_USE_DATA_HALF 0
#include "ffx_core.h"

FfxInt32x2 RenderSize() { return ivec2(FSR.render); }
FfxInt32x2 PreviousFrameRenderSize() { return ivec2(FSR.render); } // another size starts a new history
FfxInt32x2 MaxRenderSize() { return ivec2(FSR.render); }
FfxInt32x2 UpscaleSize() { return ivec2(FSR.shown); }
FfxInt32x2 PreviousFrameUpscaleSize() { return ivec2(FSR.shown); }
FfxInt32x2 MaxUpscaleSize() { return ivec2(FSR.shown); }
FfxFloat32x2 Jitter() { return FSR.jitter; }
FfxFloat32x2 PreviousFrameJitter() { return FSR.jitterPrev; }
FfxFloat32x4 DeviceToViewSpaceTransformFactors() { return FSR.toView; }
FfxFloat32x2 MotionVectorScale() { return vec2(1); }
FfxFloat32x2 DownscaleFactor() { return vec2(FSR.render) / vec2(FSR.shown); }
FfxFloat32x2 MotionVectorJitterCancellation() { return vec2(0); }
FfxFloat32 TanHalfFoV() { return FSR.tanHalfFov; }
FfxFloat32 JitterSequenceLength() { return FSR.jitterCount; }
FfxFloat32 DeltaTime() { return FSR.deltaTime; }
FfxFloat32 DeltaPreExposure() { return 1.0; }
FfxFloat32 ViewSpaceToMetersFactor() { return 1.0; }
FfxFloat32 FrameIndex() { return FSR.frameIndex; }
FfxFloat32 VelocityFactor() { return 1.0; } // these: AMD's defaults. Less than 1 keeps more of the history in motion: it blurs more than it calms
FfxFloat32 AccumulationAddedPerFrame() { return 1.0 / 3.0; }
FfxFloat32 MinDisocclusionAccumulation() { return -1.0 / 3.0; }
FfxFloat32 Exposure() { return FSR.exposure; }                  // the film exposure: scenes here are lit for the screen, an automatic exposure would only move
FfxUInt32x4 RCASConfig() { return uvec4(floatBitsToUint(FSR.sharpness), packHalf2x16(vec2(FSR.sharpness)), 0, 0); }

ivec2 fsrHalf() { return ivec2(FSR.render + 1u) / 2; }
uvec2 fsrTiles() { return (FSR.render + 63u) / 64u; }
FfxUInt32 MipCount() { return uint(min(floor(log2(float(max(FSR.render.x, FSR.render.y)))), 12.0)); } // ffxSpdSetup
FfxUInt32 NumWorkGroups() { return fsrTiles().x * fsrTiles().y; }
FfxUInt32x2 WorkGroupOffset() { return uvec2(0); }
FfxUInt32x2 SPD_RenderSize() { return FSR.render; }

vec4 fsrFetch(uint k, ivec2 p, ivec2 size) { return texelFetch(sampler2D(uTex[FSR.tex[k]], uSmp[3]), clamp(p, ivec2(0), size - 1), 0); }
vec4 fsrSample(uint k, vec2 uv) { return textureLod(sampler2D(uTex[FSR.tex[k]], uSmp[2]), uv, 0.0); }
void fsrStore(uint k, ivec2 p, vec4 v) { imageStore(uImg[FSR.img[k]], p, v); } // outside the image: no effect
uint fsrCur(uint k) { return k + FSR.cur; }
uint fsrOld(uint k) { return k + 1u - FSR.cur; }

FfxFloat32 LoadInputDepth(FfxInt32x2 p) { return fsrFetch(FI_DEPTH, p, RenderSize()).r; }
FfxFloat32x3 LoadInputColor(FfxInt32x2 p) { return fsrFetch(FI_COLOR, p, RenderSize()).rgb; }
FfxFloat32x3 SampleInputColor(FfxFloat32x2 uv) { return fsrSample(FI_COLOR, uv).rgb; }
FfxFloat32x2 LoadInputMotionVector(FfxInt32x2 p) { return imageLoad(uImg[FSR.imgMv], clamp(p, ivec2(0), RenderSize() - 1)).xy; }
FfxFloat32 LoadReactiveMask(FfxInt32x2 p) { return fsrFetch(FI_REACT, p, RenderSize()).r; }
FfxInt32x2 GetReactiveMaskResourceDimensions() { return RenderSize(); }
FfxFloat32 SampleReactiveMask(FfxFloat32x2 uv) { return fsrSample(FI_REACT, uv).r; }
FfxFloat32 LoadTransparencyAndCompositionMask(FfxUInt32x2 p) { return 0.0; } // everything in the picture has depth and motion, or none at all
FfxInt32x2 GetTransparencyAndCompositionMaskResourceDimensions() { return RenderSize(); }
FfxFloat32 SampleTransparencyAndCompositionMask(FfxFloat32x2 uv) { return 0.0; }

FfxFloat32x4 LoadHistory(FfxInt32x2 p) { return fsrFetch(fsrOld(FI_UP), p, UpscaleSize()); }
FfxFloat32x4 SampleHistory(FfxFloat32x2 uv) { return fsrSample(fsrOld(FI_UP), uv); }
void StoreReprojectedHistory(FfxInt32x2 p, FfxFloat32x4 v) { fsrStore(fsrCur(FI_UP), p, v); }
void StoreInternalColorAndWeight(FfxInt32x2 p, FfxFloat32x4 v) { fsrStore(fsrCur(FI_UP), p, v); }
FfxFloat32x4 LoadRCAS_Input(FfxInt32x2 p) { return fsrFetch(fsrCur(FI_UP), p, UpscaleSize()); }
FfxFloat32x3 SampleRCAS_Input(FfxFloat32x2 uv) { return fsrSample(fsrCur(FI_UP), uv).rgb; }
void StoreUpscaledOutput(FfxInt32x2 p, FfxFloat32x3 c) { // the finished picture, packed for Blender's half float texture (film_resolve.comp:VIEW)
    if (any(greaterThanEqual(uvec2(p), FSR.shown))) return; uint64_t i = uint64_t(uint(p.y)) * FSR.shown.x + uint(p.x);
    c = clamp(c * FSR.exposure, vec3(0), vec3(65504)); if (any(isnan(c)) || any(isinf(c))) c = vec3(0);
    float a = (FSR.flags & FSR_ALPHA) != 0u ? clamp(FsrF32(FSR.alpha + 4ul * i).v, 0.0, 1.0) : 1.0; FsrUv2(FSR.view + 8ul * i).v = uvec2(packHalf2x16(c.rg), packHalf2x16(vec2(c.b, a)));
}

FfxFloat32x4 LoadLumaHistory(FfxInt32x2 p) { return fsrFetch(fsrOld(FI_HIST), p, RenderSize()); }
FfxFloat32x4 SampleLumaHistory(FfxFloat32x2 uv) { return fsrSample(fsrOld(FI_HIST), uv); }
void StoreLumaHistory(FfxInt32x2 p, FfxFloat32x4 v) { fsrStore(fsrCur(FI_HIST), p, v); }
FfxFloat32 SampleAccumulation(FfxFloat32x2 uv) { return fsrSample(fsrOld(FI_ACC), uv).x; }
void StoreAccumulation(FfxInt32x2 p, FfxFloat32 v) { fsrStore(fsrCur(FI_ACC), p, vec4(v, 0, 0, 0)); }
FfxFloat32 LoadShadingChange(FfxInt32x2 p) { return fsrFetch(FI_SHADING, p, fsrHalf()).x; }
FfxFloat32 SampleShadingChange(FfxFloat32x2 uv) { return fsrSample(FI_SHADING, uv * vec2(ivec2(vec2(RenderSize()) * 0.5)) / vec2(fsrHalf())).x; } // AMD's half size rounds down
void StoreShadingChange(FfxInt32x2 p, FfxFloat32 v) { fsrStore(FI_SHADING, p, vec4(v, 0, 0, 0)); }

// one image for both, one after the other, as in AMD's own driver
FfxInt32x2 GetFarthestDepthResourceDimensions() { return RenderSize(); }
FfxFloat32 LoadFarthestDepth(FfxInt32x2 p) { return fsrFetch(FI_FARTHEST, p, RenderSize()).x; }
FfxFloat32 SampleFarthestDepth(FfxFloat32x2 uv) { return fsrSample(FI_FARTHEST, uv).x; }
void StoreFarthestDepth(FfxInt32x2 p, FfxFloat32 v) { fsrStore(FI_FARTHEST, p, vec4(v, 0, 0, 0)); }
FfxFloat32 SampleLumaInstability(FfxFloat32x2 uv) { return fsrSample(FI_FARTHEST, uv).x; }
void StoreLumaInstability(FfxInt32x2 p, FfxFloat32 v) { fsrStore(FI_FARTHEST, p, vec4(v, 0, 0, 0)); }

FfxInt32x2 GetFarthestDepthMip1ResourceDimensions() { return fsrHalf(); }
FfxFloat32 LoadFarthestDepthMip1(FfxInt32x2 p) { return fsrFetch(FI_FAR1, p, fsrHalf()).x; }
FfxFloat32 SampleFarthestDepthMip1(FfxFloat32x2 uv) { return fsrSample(FI_FAR1, uv).x; }
void StoreFarthestDepthMip1(FfxInt32x2 p, FfxFloat32 v) { fsrStore(FI_FAR1, p, vec4(v, 0, 0, 0)); }
FfxFloat32 LoadCurrentLuma(FfxInt32x2 p) { return fsrFetch(fsrCur(FI_LUMA), p, RenderSize()).r; }
FfxFloat32 SampleCurrentLuma(FfxFloat32x2 uv) { return fsrSample(fsrCur(FI_LUMA), uv).r; }
void StoreCurrentLuma(FfxInt32x2 p, FfxFloat32 v) { fsrStore(fsrCur(FI_LUMA), p, vec4(v, 0, 0, 0)); }
FfxFloat32 LoadPreviousLuma(FfxInt32x2 p) { return fsrFetch(fsrOld(FI_LUMA), p, RenderSize()).r; }
FfxFloat32 SamplePreviousLuma(FfxFloat32x2 uv) { return fsrSample(fsrOld(FI_LUMA), uv).r; }
FfxFloat32 LoadNewLocks(FfxInt32x2 p) { return fsrFetch(FI_LOCKS, p, UpscaleSize()).r; }
FfxFloat32 LoadRwNewLocks(FfxInt32x2 p) { return imageLoad(uImg[FSR.img[FI_LOCKS]], clamp(p, ivec2(0), UpscaleSize() - 1)).r; }
void StoreNewLocks(FfxInt32x2 p, FfxFloat32 v) { fsrStore(FI_LOCKS, p, vec4(v, 0, 0, 0)); }

uint64_t fsrDepthAt(ivec2 p) { p = clamp(p, ivec2(0), RenderSize() - 1); return FSR.prevDepth + 4ul * (uint64_t(uint(p.y)) * FSR.render.x + uint(p.x)); }
FfxFloat32 LoadReconstructedPrevDepth(FfxInt32x2 p) { return uintBitsToFloat(FsrU32(fsrDepthAt(p)).v); }
void StoreReconstructedDepth(FfxInt32x2 p, FfxFloat32 d) { atomicMax(FsrU32(fsrDepthAt(p)).v, floatBitsToUint(d)); } // nearer is larger ; AMD's shader only stores inside the picture
void SetReconstructedDepth(FfxInt32x2 p, FfxUInt32 v) { FsrU32(fsrDepthAt(p)).v = v; }
void StoreDilatedDepth(FfxInt32x2 p, FfxFloat32 d) { fsrStore(FI_NEAREST, p, vec4(d, 0, 0, 0)); }
FfxFloat32 LoadDilatedDepth(FfxInt32x2 p) { return fsrFetch(FI_NEAREST, p, RenderSize()).r; }
FfxFloat32 SampleDilatedDepth(FfxFloat32x2 uv) { return fsrSample(FI_NEAREST, uv).r; }
void StoreDilatedMotionVector(FfxInt32x2 p, FfxFloat32x2 v) { fsrStore(FI_MOTION, p, vec4(v, 0, 0)); }
FfxFloat32x2 LoadDilatedMotionVector(FfxInt32x2 p) { return fsrFetch(FI_MOTION, p, RenderSize()).xy; }
FfxFloat32x2 SampleDilatedMotionVector(FfxFloat32x2 uv) { return fsrSample(FI_MOTION, uv).xy; }
FfxFloat32x4 SampleDilatedReactiveMasks(FfxFloat32x2 uv) { return fsrSample(FI_MASKS, uv); }
void StoreDilatedReactiveMasks(FfxInt32x2 p, FfxFloat32x4 v) { fsrStore(FI_MASKS, p, v); }
FfxFloat32 SampleLanczos2Weight(FfxFloat32 x) { return 0.0; } // only for the table variant, which is off

FfxFloat32x4 LoadFrameInfo() { return FsrV4(FSR.aux).v; }
FfxFloat32x4 FrameInfo() { return FsrV4(FSR.aux).v; }
void StoreFrameInfo(FfxFloat32x4 v) { FsrV4(FSR.aux).v = v; }
FfxInt32x2 GetSPDMipDimensions(FfxUInt32 level) { return level == 0u ? fsrHalf() : (fsrHalf() + (1 << level) - 1) >> int(level); }
FfxFloat32x2 SampleSPDMipLevel(FfxFloat32x2 uv, FfxUInt32 level) { return fsrSample(FI_MIP + level, uv * vec2(fsrHalf()) / float(1u << level) / vec2(GetSPDMipDimensions(level))).rg; }
uint64_t fsrLast(ivec2 p) { return FSR.aux + 32ul + 8ul * (uint64_t(uint(p.y)) * fsrTiles().x + uint(p.x)); }
bool fsrIn(ivec2 p) { return all(lessThan(uvec2(p), fsrTiles())); }
FfxFloat32x2 RWLoadPyramid(FfxInt32x2 p, FfxUInt32 level) { return level == 5u && fsrIn(p) ? FsrV2(fsrLast(p)).v : vec2(0); }
void StorePyramid(FfxInt32x2 p, FfxFloat32x2 v, FfxUInt32 level) { if (level < 3u) fsrStore(FI_MIP + level, p, vec4(v, 0, 0)); else if (level == 5u && fsrIn(p)) FsrV2(fsrLast(p)).v = v; }
void SPD_IncreaseAtomicCounter(inout FfxUInt32 n) { n = atomicAdd(FsrU32(FSR.aux + 16ul).v, 1u); }
void SPD_ResetAtomicCounter() { FsrU32(FSR.aux + 16ul).v = 0u; }
#endif
