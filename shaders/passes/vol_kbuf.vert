#version 460
// Boundaries of the media for tier 0, drawn at half resolution through the pixel centres the march uses this frame
#include "lib/camera.glsl"
#include "lib/surface.glsl"
#include "lib/volume_upsample.glsl"
layout(location = 0) flat out uint vInst;
void main() { vInst = U32(pc.p[0] + 4ul * gl_InstanceIndex).v; vec3 P = xfPoint(getInst(vInst).toWorld, meshPos(getMesh(pc.u[0]), gl_VertexIndex, 0.0)); gl_Position = camProject(P, F.worldToCam, F.cam.frustum, F.jitter + vec2(volHalfPixel(ivec2(0))) - 0.5); }
