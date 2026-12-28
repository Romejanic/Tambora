// Images shared with the denoiser (slots in RtFrame)
#ifndef TB_RT_IMAGES_GLSL
#define TB_RT_IMAGES_GLSL
#extension GL_EXT_shader_image_load_formatted : require
#include "lib/nrd_pack.glsl"
layout(set = 0, binding = 3) uniform image2D uImg[];
const float FAR_Z = 1e8; // pixels without a surface: outside the denoising range
const vec3 HIT_PARAMS = vec3(3.0, 0.1, 20.0); // defaults of nrd::ReblurHitDistanceParameters, in metres
#endif
