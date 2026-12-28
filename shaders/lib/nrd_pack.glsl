// Copyright (c) 2022, NVIDIA CORPORATION. All rights reserved.
//
// NVIDIA CORPORATION and its licensors retain all intellectual property and proprietary rights in and to this software, related documentation
// and any modifications thereto. Any use, reproduction, disclosure or distribution of this software and related documentation without an express
// license agreement from NVIDIA CORPORATION is strictly prohibited.
//
// This software contains source code provided by NVIDIA Corporation.
// GLSL port of the input and output packing of NRD 4.18.1 (Shaders/NRD.hlsli), only what RELAX and REBLUR diffuse + specular need. Must match the library's
// NRD_NORMAL_ENCODING 2 (R10G10B10A2) and NRD_ROUGHNESS_ENCODING 1 (linear).
#ifndef TB_NRD_PACK_GLSL
#define TB_NRD_PACK_GLSL
#include "lib/common.glsl"
vec4 nrdPackNormalRoughness(vec3 n, float roughness, float material) {
    n /= abs(n.x) + abs(n.y) + abs(n.z); vec3 r; r.y = n.y * 0.5 + 0.5; r.x = n.x * 0.5 + r.y; r.y -= n.x * 0.5; roughness = max(roughness, 1.5 / 512.0); r.z = (n.z < 0.0 ? -roughness : roughness) * 0.5 + 0.5; return vec4(r, saturate(material / 3.0));
}
vec4 nrdUnpackNormalRoughness(vec4 p) { float t = p.z * 2.0 - 1.0; vec3 r = vec3(p.x - p.y, p.x + p.y - 1.0, t < 0.0 ? -1.0 : 1.0); r.z *= 1.0 - abs(r.x) - abs(r.y); return vec4(safeNormalize(r, vec3(0, 0, 1)), abs(t)); }
vec3 nrdToYCoCg(vec3 c) { return vec3(dot(c, vec3(0.25, 0.5, 0.25)), dot(c, vec3(0.5, 0.0, -0.5)), dot(c, vec3(-0.25, 0.5, -0.25))); }
vec3 nrdFromYCoCg(vec3 c) { float t = c.x - c.z; return max(vec3(t + c.y, c.x + c.z, t - c.y), vec3(0)); }
// REBLUR stores hit distances relative to a length that grows with depth and roughness; k = ReblurHitDistanceParameters
float nrdNormHitDist(float hit, float viewZ, vec3 k, float roughness) { float f = (1.0 - exp2(-200.0 * roughness * roughness)) * pow(saturate(roughness), 0.5); return saturate(hit / ((k.x + abs(viewZ) * k.y) * mix(k.z, 1.0, f))); }
#endif
