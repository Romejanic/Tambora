#version 460
// VARIANT SHADOW -DSHADOW=1
// VARIANT CLUSTER -DSHADOW=1 -DCLUSTER=1
// VARIANT SHADOWA -DSHADOW=1 -DCLUSTER=1 -DCORNERS=1
// VARIANT LIST -DLIST=1
#include "lib/camera.glsl"
#include "lib/surface.glsl"
// pc.p[0]: instance remap table ; pc.u[0]: mesh id. Index buffer bound per mesh, so gl_VertexIndex is the mesh vertex.
// LIST: only the triangles cam_cull.comp left over, one draw per instance: gl_InstanceIndex is its slot ; pc.p[1] slots ; pc.p[2] the triangles
// SHADOW: pc.u[1] shadow tile. One indirect draw per triangle cluster, gl_InstanceIndex is the instance. CORNERS: no index buffer, gl_VertexIndex is the corner; that tells the fragment test the triangle.
layout(location = 0) flat out uint vInst;
layout(location = 1) out vec3 vP;
#ifdef LIST
layout(location = 2) flat out uint vPrim;
#endif
#ifdef SHADOW
#ifdef CORNERS
layout(location = 2) flat out uint vPrim; // of the first corner, which is the provoking one
#endif
layout(buffer_reference, scalar, buffer_reference_align = 4) readonly buffer TileRef { ShadowTile t; };
#endif
void main() {
#ifdef SHADOW
#ifdef CLUSTER
    uint v = gl_VertexIndex; vInst = gl_InstanceIndex;
    Instance I = getInst(vInst); Mesh m = getMesh(I.mesh);
#ifdef CORNERS
    vPrim = v / 3u; v = U32(m.idx + 4ul * min(v, 3u * m.triCount - 1u)).v;
#endif
    vP = xfPoint(I.toWorld, meshPos(m, v, 0.0));
#else
    vInst = U32(pc.p[0] + 4ul * gl_InstanceIndex).v;
    vP = xfPoint(getInst(vInst).toWorld, meshPos(getMesh(pc.u[0]), gl_VertexIndex, 0.0));
#endif
    ShadowTile t = TileRef(F.shadowTiles + 96ul * pc.u[1]).t; vec3 p = xfPoint(t.view, vP);
    gl_Position = t.kind == 0u ? vec4(p.xy * t.proj.xy, t.nearZ, -p.z) : vec4(p.xy * t.proj.xy, (t.farZ + p.z) / (t.farZ - t.nearZ), 1.0);
#else
#ifdef LIST
    vInst = U32(pc.p[1] + 16ul * gl_InstanceIndex).v; vPrim = U32(pc.p[2] + 4ul * (gl_VertexIndex / 3u)).v; Instance I = getInst(vInst); Mesh m = getMesh(I.mesh); uint v = triIdx(m, vPrim)[gl_VertexIndex % 3u];
#else
    vInst = U32(pc.p[0] + 4ul * gl_InstanceIndex).v; Instance I = getInst(vInst); Mesh m = getMesh(pc.u[0]); uint v = gl_VertexIndex;
#endif
    vP = xfPoint(I.toWorld, meshPos(m, v, 0.0));
    gl_Position = camProject(vP, F.worldToCam, F.cam.frustum, F.jitter);
#endif
}
