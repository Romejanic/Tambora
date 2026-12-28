#version 460
// VARIANT ALPHA -DALPHA=1
// VARIANT BACK -DALPHA=1 -DNO_REFRACT=1
// VARIANT SHADOW_ALPHA -DALPHA=1 -DNO_REFRACT=1 -DSHADOW=1
// VARIANT POINT -DPOINT=1
// VARIANT POINT_ALPHA -DPOINT=1 -DALPHA=1
// VARIANT POINT_BACK -DPOINT=1 -DALPHA=1 -DNO_REFRACT=1
// VARIANT POINT_SHADOW -DPOINT=1 -DSHADOW=1
// VARIANT POINT_SHADOW_ALPHA -DPOINT=1 -DALPHA=1 -DNO_REFRACT=1 -DSHADOW=1
#ifdef ALPHA
#include "lib/vm_entry.glsl"
#endif
#include "lib/camera.glsl"
#include "lib/surface.glsl"
layout(location = 0) flat in uint vInst;
layout(location = 1) flat in uint vPrim;
layout(location = 2) in vec3 vP;
layout(location = 3) flat in float vMinR;
#ifndef SHADOW
layout(location = 0) out uvec2 oVis;
#else
layout(buffer_reference, scalar, buffer_reference_align = 4) readonly buffer TileRef { ShadowTile t; };
#endif
void main() {
#if defined(ALPHA) || defined(POINT)
    Instance I = getInst(vInst); Mesh m = getMesh(I.mesh); vec3 O, D; vec2 b; float t;
#ifdef SHADOW
    ShadowTile tl = TileRef(F.shadowTiles + 96ul * pc.u[1]).t; if (tl.kind == 0u) { O = -(tl.view.r0.xyz * tl.view.r0.w + tl.view.r1.xyz * tl.view.r1.w + tl.view.r2.xyz * tl.view.r2.w); D = normalize(vP - O); } else { D = -tl.view.r2.xyz; O = vP - D * 2.0 * (tl.farZ - tl.nearZ); }
#else
    CamRay r = camRay(gl_FragCoord.xy + F.jitter, vec2(0.5), 0.0); O = r.O; D = r.D;
#endif
#ifdef POINT
    if (!pointHit(I, m, vPrim, O, D, 0.0, 1e30, 0.0, vMinR, t, b)) discard;
#ifdef SHADOW
    vec3 p = xfPoint(tl.view, O + D * t); gl_FragDepth = tl.kind == 0u ? tl.nearZ / max(-p.z, 1e-20) : (tl.farZ + p.z) / (tl.farZ - tl.nearZ);
#else
    vec4 c = camProject(O + D * t, F.worldToCam, F.cam.frustum, F.jitter); gl_FragDepth = c.z / c.w;
#endif
#else
    curveRay(I, m, vPrim, O, D, vMinR, b, t);
#endif
#endif
#ifdef ALPHA
    Material M = getMat(instMaterial(I, m, vPrim));
#ifdef NO_REFRACT
    if ((M.flags & MAT_REFRACTS) != 0u) discard;
#endif
    if ((M.flags & MAT_HAS_ALPHA) != 0u) {
#ifdef SHADOW
        const uint pf = PF_SHADOW;
#else
        const uint pf = PF_CAMERA;
#endif
        vec3 tr = ALPHA_PROGRAM(vInst, vPrim, b, D, t, F.pixelSpread * t, pf); float k = (tr.x + tr.y + tr.z) / 3.0; bool grey = maxc(tr) - minc(tr) <= 0.02;
#ifdef SHADOW
        grey = true;
#endif
        if (grey && k > 0.0) { Rng g = rngInit(uvec2(gl_FragCoord.xy), F.sampleIndex, F.seed ^ (vInst * 31u + vPrim), 64u); if (rand1(g) < k) discard; }
    }
#endif
#ifndef SHADOW
    oVis = uvec2(vInst + 1u, vPrim);
#endif
}
