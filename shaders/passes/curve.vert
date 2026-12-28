#version 460
// Strands as ribbons that face the viewer (or the light), wide ones as the same tubes the BLAS holds ; point clouds as quads around the sphere's outline.
// VARIANT SHADOW -DSHADOW=1
// VARIANT POINT -DPOINT=1
// VARIANT POINT_SHADOW -DPOINT=1 -DSHADOW=1
#include "lib/camera.glsl"
#include "lib/surface.glsl"
// pc.p[0]: instance remap table ; pc.u[0]: mesh id ; pc.u[1] shadow tile ; pc.u[2] tube sides or 0 ; pc.u[3] first primitive
layout(location = 0) flat out uint vInst;
layout(location = 1) flat out uint vPrim;
layout(location = 2) out vec3 vP;
layout(location = 3) flat out float vMinR; // smallest drawn radius, world
#ifdef SHADOW
layout(buffer_reference, scalar, buffer_reference_align = 4) readonly buffer TileRef { ShadowTile t; };
ShadowTile tl;
vec3 eyePos() { return -(tl.view.r0.xyz * tl.view.r0.w + tl.view.r1.xyz * tl.view.r1.w + tl.view.r2.xyz * tl.view.r2.w); } // the view matrix is rigid
bool parallel() { return tl.kind != 0u; }
vec3 axis() { return -tl.view.r2.xyz; }
float minRadius(vec3 P) { return 0.5 * tl.texelWorld * (tl.kind == 0u ? max(-xfPoint(tl.view, P).z, tl.nearZ) : 1.0); }
void project(vec3 P) { vec3 p = xfPoint(tl.view, P); gl_Position = tl.kind == 0u ? vec4(p.xy * tl.proj.xy, tl.nearZ, -p.z) : vec4(p.xy * tl.proj.xy, (tl.farZ + p.z) / (tl.farZ - tl.nearZ), 1.0); }
#else
vec3 eyePos() { return vec3(F.cam.toWorld.r0.w, F.cam.toWorld.r1.w, F.cam.toWorld.r2.w); }
bool parallel() { return F.cam.type == CAM_ORTHO; }
vec3 axis() { return normalize(xfVec(F.cam.toWorld, vec3(0, 0, -1))); }
float minRadius(vec3 P) { return fibreMinR(abs(xfPoint(F.worldToCam, P).z)); }
void project(vec3 P) { gl_Position = camProject(P, F.worldToCam, F.cam.frustum, F.jitter); }
#endif
void cull() { gl_Position = vec4(2, 2, 2, 1); vP = vec3(0); vMinR = 0.0; }
struct Ring { vec3 P, T, Do; float r, rd; }; // world centre ; object tangent and view direction ; object radius, drawn radius
Ring ringOf(Instance I, Mesh m, uint i) {
    CurveVtx c = ringAt(m, i); vec3 p = V3(m.pos + 12ul * i).v; Ring g; g.P = xfPoint(I.toWorld, p); g.T = unpackN(c.tangent); g.Do = xfVec(I.toObject, parallel() ? axis() : g.P - eyePos()); g.r = c.radius; float w = minRadius(g.P); g.rd = w > 0.0 ? max(g.r, w / max(lateralScale(I, g.T, g.Do), 1e-20)) : g.r; return g;
}
void main() {
    vInst = U32(pc.p[0] + 4ul * gl_InstanceIndex).v; Instance I = getInst(vInst); Mesh m = getMesh(pc.u[0]); uint N = pc.u[2], per = N == 0u ? 6u : 6u * N, v = uint(gl_VertexIndex) % per; vPrim = pc.u[3] + uint(gl_VertexIndex) / per;
#ifdef SHADOW
    tl = TileRef(F.shadowTiles + 96ul * pc.u[1]).t;
#endif
    const uint E6[6] = uint[6](0u, 1u, 1u, 0u, 1u, 0u), S6[6] = uint[6](0u, 0u, 1u, 0u, 1u, 1u); uint e = E6[v % 6u], sd = S6[v % 6u];
#ifdef POINT
    const uint k = triNo(m, vPrim); vec3 c = V3(m.pos + 12ul * k).v, Pc = xfPoint(I.toWorld, c), Do = xfVec(I.toObject, parallel() ? axis() : Pc - eyePos()), X, Y; float r = F32(m.curve + 4ul * k).v, w = minRadius(Pc), sc = length(xfVec(I.toWorld, vec3(0.57735027))), rd = w > 0.0 ? max(r, w / max(sc, 1e-20)) : r;
    if (!(r > 0.0) || (rd > r && sqr(r / rd) <= fibreXi(vInst, vPrim))) { cull(); return; } // the missing area is made up over the samples
    float d2 = dot(Do, Do); vMinR = w; if (!parallel()) { if (d2 <= rd * rd * 1.0001) { cull(); return; } rd *= sqrt(d2 / (d2 - rd * rd)); } // outline of the sphere in perspective ; from inside it is invisible
    basis(normalize(Do), X, Y); vP = xfPoint(I.toWorld, c + X * (rd * 1.001 * (e == 0u ? -1.0 : 1.0)) + Y * (rd * 1.001 * (sd == 0u ? -1.0 : 1.0))); project(vP);
#else
    uint ri = segRing(m, vPrim); vMinR = 0.0;
    if (N != 0u) { // two triangles per side, as curve_tess.comp builds them
        uint j = (v / 6u + sd) % N; CurveVtx c = ringAt(m, ri + e); vec3 X, Y; basis(unpackN(c.tangent), X, Y); float a = c.frame + TWO_PI * float(j) / float(N); vP = xfPoint(I.toWorld, V3(m.pos + 12ul * (ri + e)).v + (X * cos(a) + Y * sin(a)) * (c.radius * m.curveKappa)); project(vP); return;
    }
    Ring g = ringOf(I, m, ri + e); float q = g.rd > 0.0 ? g.r / g.rd : 0.0;
    if (g.rd > g.r) { // thinner than a pixel: one pixel wide in a fraction r / rd of the samples ; a strand that tapers below the threshold ends there
        float xi = fibreXi(vInst, ringAt(m, ri).curve); if (q <= xi) { Ring o = ringOf(I, m, ri + 1u - e); float qo = o.rd > 0.0 ? o.r / o.rd : 0.0; if (qo <= xi) { cull(); return; } float k = (xi - q) / (qo - q); g.P = mix(g.P, o.P, k); g.T = normalize(mix(g.T, o.T, k)); g.Do = mix(g.Do, o.Do, k); g.rd = mix(g.rd, o.rd, k); }
    }
    vec3 side = safeNormalize(cross(g.T, g.Do), vec3(0)); vP = g.P + xfVec(I.toWorld, side * (g.rd * (sd == 0u ? -1.0 : 1.0))); project(vP);
#endif
}
