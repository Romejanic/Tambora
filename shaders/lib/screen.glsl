// Screen-space helpers shared by SSAO, SSR and temporal passes (perspective and orthographic cameras only)
#ifndef TB_SCREEN_GLSL
#define TB_SCREEN_GLSL
#include "lib/camera.glsl"
#include "lib/path.glsl"
// world -> (pixel x, pixel y, view depth), without jitter
vec3 worldToPixel(vec3 Pw) { vec4 c = camProject(Pw, F.worldToCam, F.cam.frustum, F.jitter); float d = F.cam.type == CAM_ORTHO ? -xfPoint(F.worldToCam, Pw).z : c.w; return vec3((c.xy / c.w * 0.5 + 0.5) * vec2(F.width, F.height), d); }
// view depth of a hit at ray distance t seen through pixel centre px
float viewDepth(ivec2 px, float t) { if (F.cam.type == CAM_ORTHO) return t; vec2 s = mix(F.cam.frustum.xz, F.cam.frustum.yw, (vec2(px) + 0.5 + F.jitter) / vec2(F.width, F.height)); return t * inversesqrt(1.0 + dot(s, s)); }
HitRec hitAt(uint64_t buf, ivec2 px) { return HitBuf(buf + SZ_HIT * uint64_t(px.y * int(F.width) + px.x)).h; }
float depthAt(uint64_t buf, ivec2 px) { float t = F32(buf + SZ_HIT * uint64_t(px.y * int(F.width) + px.x)).v; return t < 0.0 ? 1e30 : viewDepth(px, t); }
vec3 pixelToWorld(ivec2 px, float t) { CamRay r = camRay(vec2(px) + 0.5 + F.jitter, vec2(0.5), 0.0); return r.O + r.D * t; }
float ign(vec2 p) { return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715)))); } // Jimenez 2014 interleaved gradient noise
// prefiltered environment lookup
vec3 envPreLoad(ivec2 p, uint l) { p.x = p.x & int(ENV_PRE_W - 1u); p.y = clamp(p.y, 0, int(ENV_PRE_H) - 1); return V4(F.envPre + 16ul * ((l * ENV_PRE_H + uint(p.y)) * ENV_PRE_W + uint(p.x))).v.rgb; }
vec3 envPreLevel(vec3 d, uint l) { vec2 x = vec2(-atan(d.y, d.x) / TWO_PI + 0.5, asin(clamp(d.z, -1.0, 1.0)) / PI + 0.5) * vec2(ENV_PRE_W, ENV_PRE_H) - 0.5; ivec2 i = ivec2(floor(x)); vec2 f = x - vec2(i); return mix(mix(envPreLoad(i, l), envPreLoad(i + ivec2(1, 0), l), f.x), mix(envPreLoad(i + ivec2(0, 1), l), envPreLoad(i + ivec2(1, 1), l), f.x), f.y); }
vec3 envBase(vec3 d) { return textureLod(sampler2D(uTex[F.envTex], uSmp[0]), vec2(-atan(d.y, d.x) / TWO_PI + 0.5, asin(clamp(d.z, -1.0, 1.0)) / PI + 0.5), 0.0).rgb; }
vec3 envSpecular(vec3 d, float rough) {
    if ((F.flags & FR_ENV_CONST) != 0u) return F.envAverage; float l = saturate(rough) * float(ENV_PRE_LEVELS - 1u); uint i = min(uint(l), ENV_PRE_LEVELS - 2u); float f = l - float(i);
    vec3 lo = i == 0u ? envBase(d) : envPreLevel(d, i); return mix(lo, envPreLevel(d, i + 1u), f);
}
vec3 envDiffuse(vec3 n) { vec4 c[9] = F.envSH; return max(0.282095 * c[0].rgb + 0.488603 * (n.y * c[1].rgb + n.z * c[2].rgb + n.x * c[3].rgb) + 1.092548 * (n.x * n.y * c[4].rgb + n.y * n.z * c[5].rgb + n.x * n.z * c[7].rgb) + 0.315392 * (3.0 * n.z * n.z - 1.0) * c[6].rgb + 0.546274 * (n.x * n.x - n.y * n.y) * c[8].rgb, vec3(0)); }
#endif
