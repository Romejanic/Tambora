#version 460
// VARIANT ALPHA -DALPHA=1
// VARIANT BACK -DALPHA=1 -DNO_REFRACT=1
// VARIANT SHADOW -DALPHA=1 -DNO_REFRACT=1 -DSHADOW=1
// VARIANT CLUSTER -DALPHA=1 -DNO_REFRACT=1 -DSHADOW=1 -DCORNERS=1
// VARIANT GLASS -DSHADOW=1 -DGLASS=1
// VARIANT LIST -DCORNERS=1
// VARIANT LIST_ALPHA -DCORNERS=1 -DALPHA=1
// GLASS: light that a refractive occluder lets through, multiplied into the tint atlas; alpha keeps the occluder nearest to the light
#ifdef GLASS
#define VM_NO_RAYS 1
#include "lib/spec.glsl"
#include "lib/surface.glsl"
#include "lib/vm.glsl"
#include "lib/glass.glsl"
layout(buffer_reference, scalar, buffer_reference_align = 4) readonly buffer TileRef { ShadowTile t; };
layout(location = 0) out vec4 oTint;
#endif
#ifdef ALPHA
#include "lib/vm_entry.glsl"
#endif
#include "lib/camera.glsl"
#include "lib/surface.glsl"
layout(location = 0) flat in uint vInst;
layout(location = 1) in vec3 vP;
#ifdef CORNERS
layout(location = 2) flat in uint vPrim;
#define PRIM vPrim
#else
#define PRIM uint(gl_PrimitiveID)
#endif
#ifndef SHADOW
layout(location = 0) out uvec2 oVis;
#endif
vec2 triBary(Instance I, Mesh m, uint prim, out vec3 n) { // barycentrics of vP
    uvec3 ix = triIdx(m, prim); vec3 a = xfPoint(I.toWorld, V3(m.pos + 12ul * ix.x).v), e1 = xfPoint(I.toWorld, V3(m.pos + 12ul * ix.y).v) - a, e2 = xfPoint(I.toWorld, V3(m.pos + 12ul * ix.z).v) - a, d = vP - a; n = cross(e1, e2); float A = dot(n, n); if (A <= 0.0) discard;
    return clamp(vec2(dot(cross(d, e2), n), dot(cross(e1, d), n)) / A, vec2(0), vec2(1));
}
void main() {
#ifdef GLASS
    Instance I = getInst(vInst); Mesh m = getMesh(I.mesh); uint prim = uint(gl_PrimitiveID); Material M = getMat(instMaterial(I, m, prim)); if ((M.flags & MAT_REFRACTS) == 0u || M.pcSurface == NONE) discard;
    ShadowTile t = TileRef(F.shadowTiles + 96ul * pc.u[1]).t; mat3 R = mat3(t.view.r0.xyz, t.view.r1.xyz, t.view.r2.xyz); vec3 eye = -(R * vec3(t.view.r0.w, t.view.r1.w, t.view.r2.w)), D = t.kind == 0u ? normalize(vP - eye) : -t.view.r2.xyz, n; vec2 b = triBary(I, m, prim, n); // columns of R = rows of the view rotation
    ShadeData s = loadSurface(vInst, prim, b, D, length(vP - eye), t.texelWorld * (t.kind == 0u ? length(vP - eye) : 1.0), 0.0); s.pathFlags = PF_SHADOW;
    Bsdf f; bsdfInit(f, s.Ng, true); f.Ns = s.N; f.flags |= BFL_THIN_TRANSPARENT; vmSurface(M.pcSurface, s, f); glassToTransparent(f, -D); oTint = vec4(saturate3(f.transparent), gl_FragCoord.z); return;
#endif
#ifdef ALPHA
    // Same program and the same stochastic rule as traceClosest; the other frames of the accumulation resolve the pattern.
    Instance I = getInst(vInst); Mesh m = getMesh(I.mesh); uint prim = PRIM; Material M = getMat(instMaterial(I, m, prim));
#ifdef NO_REFRACT
#ifdef SHADOW
    if ((F.flags & FR_GLASS_OPAQUE) == 0u) // tinted shadows come from the GLASS variant
#endif
    if ((M.flags & MAT_REFRACTS) != 0u) discard;
#endif
    if ((M.flags & MAT_HAS_ALPHA) != 0u) {
        vec3 n; vec2 b = triBary(I, m, prim, n); vec3 D = vP - vec3(F.cam.toWorld.r0.w, F.cam.toWorld.r1.w, F.cam.toWorld.r2.w); float t = length(D);
#ifdef SHADOW
        const uint pf = PF_SHADOW; D = normalize(n);
#else
        const uint pf = PF_CAMERA; D = F.cam.type == CAM_ORTHO ? normalize(xfVec(F.cam.toWorld, vec3(0, 0, -1))) : D / t;
#endif
        vec3 tr = ALPHA_PROGRAM(vInst, prim, b, D, t, F.pixelSpread * t, pf); float k = (tr.x + tr.y + tr.z) / 3.0; bool grey = maxc(tr) - minc(tr) <= 0.02;
#ifdef SHADOW
        grey = true;
#endif
#ifndef SHADOW
        if ((F.flags & FR_ALPHA_KEPT) != 0u) { if (k >= ((F.flags & FR_FINE_RELIEF) != 0u ? 0.9999 : 0.99)) discard; grey = false; }
#endif
        if (grey && k > 0.0) { Rng g = rngInit(uvec2(gl_FragCoord.xy), F.sampleIndex, F.seed ^ (vInst * 31u + prim), 64u); if (rand1(g) < k) discard; }
    }
#endif
#ifndef SHADOW
    oVis = uvec2(vInst + 1u, PRIM);
#endif
}
