// Scene input nodes: geometry, attributes, coordinates, object/hair/particle info, normals, bump, displacement, wireframe, Fresnel.
// Behaviour ported to GLSL from Blender 5.3.1 Cycles kernel/svm/{geometry,attribute,tex_coord,light_path,camera,vector_transform,normal,fresnel,displace,wireframe}.h,
// kernel/geom/*.h, kernel/closure/bsdf_util.h, Copyright 2011-2025 Blender Foundation, Apache-2.0 (docs/THIRD_PARTY.md).
// Wireframe and Fresnel: BSD-3-Clause, Copyright 2009-2010 Sony Pictures Imageworks Inc., et al.
#ifndef TB_NODES_INPUTS
#define TB_NODES_INPUTS
#include "lib/surface.glsl"
#include "lib/nodes/math.glsl"
#include "lib/nodes/noise.glsl"
#define VM_INST(s) InstRef(F.instances)[inTable((s).inst, F.instLast, TBL_INST)].i
#define VM_MESH(s) MeshRef(F.meshes)[inTable((s).mesh, F.meshLast, TBL_MESH)].m
// Object transforms. Without an instance (world, light programs) object space is whatever the caller put in Pobj/Nobj.
vec3 toObjPoint(const ShadeData s, vec3 p) { return s.inst == NONE ? p : xfPoint(VM_INST(s).toObject, p); }
vec3 toObjVec(const ShadeData s, vec3 v) { return s.inst == NONE ? v : xfVec(VM_INST(s).toObject, v); }
vec3 toObjNormal(const ShadeData s, vec3 n) { return s.inst == NONE ? n : safeNormalize(xfNormal(VM_INST(s).toWorld, n), n); }
vec3 toWorldVec(const ShadeData s, vec3 v) { return s.inst == NONE ? v : xfVec(VM_INST(s).toWorld, v); }
vec3 toWorldPoint(const ShadeData s, vec3 p) { return s.inst == NONE ? p : xfPoint(VM_INST(s).toWorld, p); }
vec3 toWorldNormal(const ShadeData s, vec3 n) { return s.inst == NONE ? n : safeNormalize(xfNormal(VM_INST(s).toObject, n), n); }
// Cycles' camera space looks along +Z; Blender's camera matrix along -Z. The matrix is rigid, so its inverse is the transpose.
vec3 toCamVec(vec3 v) { return vec3(dot(vec3(F.cam.toWorld.r0.x, F.cam.toWorld.r1.x, F.cam.toWorld.r2.x), v), dot(vec3(F.cam.toWorld.r0.y, F.cam.toWorld.r1.y, F.cam.toWorld.r2.y), v), -dot(vec3(F.cam.toWorld.r0.z, F.cam.toWorld.r1.z, F.cam.toWorld.r2.z), v)); }
vec3 camPos() { return vec3(F.cam.toWorld.r0.w, F.cam.toWorld.r1.w, F.cam.toWorld.r2.w); }
vec3 toCamPoint(vec3 p) { return toCamVec(p - camPos()); }
vec3 fromCamVec(vec3 v) { return xfVec(F.cam.toWorld, vec3(v.xy, -v.z)); }

vec2 shiftBary(const ShadeData s, uint shift, float fw) { return shift == 0u ? s.bary : s.bary + (shift == 1u ? s.dbdx : s.dbdy) * fw; }
vec3 shiftP(const ShadeData s, uint shift, float fw) { return shift == 0u ? vec3(0) : (shift == 1u ? s.dPdx : s.dPdy) * fw; }
vec3 generatedAt(const ShadeData s, vec3 pobj) { MeshRef m = MeshRef(F.meshes)[inTable(s.mesh, F.meshLast, TBL_MESH)]; if ((m.m.flags & MESH_CURVES) != 0u) { uint c = CurveRef(m.m.curve + 20ul * triIdx(m.m, s.prim).x).c.curve; pobj = V3(m.m.pos + 12ul * U32(m.m.curve + 20ul * m.m.vertCount + 8ul * c + 4ul).v).v; } /* hair: the root, for the whole strand */ return (pobj - m.m.orcoLoc) / mix(m.m.orcoSize, vec3(1), equal(m.m.orcoSize, vec3(0))) * 0.5 + 0.5; }
// Rest position in object space: the exporter's ".orco" attribute (deformed meshes), else the surface point
vec3 orcoPoint(const ShadeData s, uint shift, float fw) {
    Attr a; if ((VM_MESH(s).flags & MESH_REST) != 0u && findAttr(VM_MESH(s), ATTR_REST, a)) return fetchAttrAt(a, VM_MESH(s), s.prim, shiftBary(s, shift, fw)).xyz;
    return shift == 0u ? s.Pobj : s.Pobj + toObjVec(s, shiftP(s, shift, fw));
}
// Strand parameters at the hit, object space. len and first ring of a curve follow the ring table
struct CurvePoint { vec3 tangent; float intercept, radius, random, len; uint first; };
CurvePoint curveAt(const ShadeData s, Mesh m) {
    uint i = triIdx(m, s.prim).x; float u = s.bary.x + s.bary.y; CurveVtx a = CurveRef(m.curve + 20ul * i).c, b = CurveRef(m.curve + 20ul * i + 20ul).c; CurvePoint r; Fibre f = fibreAt(m, s.prim, u, s.time); r.tangent = f.T; r.radius = f.r; r.intercept = mix(a.intercept, b.intercept, u);
    uint64_t c = m.curve + 20ul * m.vertCount + 8ul * a.curve; r.random = uincl(jhash2(a.curve, 0u)); r.len = F32(c).v; r.first = U32(c + 4ul).v; return r;
}
bool isCurve(const ShadeData s) { return s.mesh != NONE && (VM_MESH(s).flags & MESH_CURVES) != 0u; }

// Object and Instancer attributes: one row per instance, NaN where the instance has none
bool instAttr(uint inst, uint name, out vec4 v) {
    const uint n = min(F.instAttrCols, 64u); v = vec4(0); if (inst >= F.instanceCount || F.instAttrs == 0ul) return false;
    for (uint c = 0u; c < n; c++) if (U32(F.instAttrs + 4ul * c).v == name) { v = V4(F.instAttrs + 16ul * (uint64_t((n + 3u) / 4u) + uint64_t(inst) * n + c)).v; return (floatBitsToUint(v.x) & 0x7fffffffu) <= 0x7f800000u; }
    return false;
}
vec4 attrNode(const ShadeData s, uint name, vec4 missing, uint mode, float fw) { // mode bit1: Factor output, bits 6-7 shift
    if (s.mesh == NONE) return name == 0u ? vec4(s.bary, 0, 1) : missing; // lights: UV = position on the light
    vec4 iv; if ((mode & 1u) != 0u && instAttr(s.inst, name, iv)) return iv;
    Mesh m = VM_MESH(s); Attr a; if (!findAttr(m, name, a)) return missing;
    vec4 v = fetchAttrAt(a, m, s.prim, shiftBary(s, mode >> 6, fw)); uint n = a.type & 15u; return n == 1u || (n == 2u && (mode & 2u) != 0u) ? vec4(v.xxx, 1) : v; // the Factor of a 2D attribute is its x
}
// derivative of a 2D attribute along both footprint axes: rows (du, dv)
void uvFootprint(const ShadeData s, uint name, out vec2 gu, out vec2 gv) {
    gu = gv = vec2(0); if (s.mesh == NONE) return; Mesh m = VM_MESH(s); Attr a; if (!findAttr(m, name, a)) return;
    vec2 e1, e2; attrEdges(a, m, s.prim, e1, e2);
    vec2 dx = e1 * s.dbdx.x + e2 * s.dbdx.y, dy = e1 * s.dbdy.x + e2 * s.dbdy.y; gu = vec2(dx.x, dy.x); gv = vec2(dx.y, dy.y);
}
// Smooth normal at shifted barycentrics, world space, oriented like sd.N
vec3 normalAt(const ShadeData s, uint shift, float fw) {
    if (shift == 0u || s.mesh == NONE) return s.N;
    Mesh m = VM_MESH(s); if (m.nrm == 0ul || ((triMatWord(m, s.prim) >> 16) & 1u) == 0u) return s.N;
    uint64_t na = triNrm(m, s.prim); vec2 b = shiftBary(s, shift, fw); vec3 n = unpackN(U32(na).v) * (1.0 - b.x - b.y) + unpackN(U32(na + 4ul).v) * b.x + unpackN(U32(na + 8ul).v) * b.y;
    n = toWorldNormal(s, n); return dot(n, s.N) < 0.0 ? -n : n;
}
// Geometry node tangent: along the strand, else around the object's Z axis in Generated space, else along the surface
vec3 geomTangent(const ShadeData s) {
    if (s.mesh == NONE) return vec3(0);
    Mesh m = VM_MESH(s); vec3 T;
    if ((m.flags & MESH_CURVES) != 0u && m.curve != 0ul) return safeNormalize(toWorldVec(s, curveAt(s, m).tangent), s.N);
    vec3 g = generatedAt(s, orcoPoint(s, 0u, 0.0)) - 0.5; T = toWorldNormal(s, vec3(-g.y, g.x, 0)); return nsafeNorm(cross(s.N, nsafeNorm(cross(T, s.N)))); // Cycles moves tangents like normals
}
// UV tangent with handedness in w. An attribute "<uv map>.tangent" (xyz, sign) supplied by the exporter wins; otherwise the triangle's UV gradient is used.
vec4 uvTangent(const ShadeData s, uint uvName, uint tanName) {
    if (s.mesh == NONE) return vec4(0);
    Mesh m = VM_MESH(s); Attr a; if (tanName != 0u && findAttr(m, tanName, a)) return fetchAttrAt(a, m, s.prim, s.bary);
    if (!findAttr(m, uvName, a)) return vec4(0);
    vec2 d1, d2; attrEdges(a, m, s.prim, d1, d2); float det = d1.x * d2.y - d2.x * d1.y; if (det == 0.0) return vec4(0);
    vec3 p0 = triIdxPos(m, s.prim, 0u), e1 = triIdxPos(m, s.prim, 1u) - p0, e2 = triIdxPos(m, s.prim, 2u) - p0, T = (e1 * d2.y - e2 * d1.y) * sign(det);
    vec3 n = s.Nobj; T = T - n * dot(T, n); return vec4(nsafeNorm(T), sign(det));
}
vec3 tangentNode(const ShadeData s, uint mode, uint uvName, uint tanName) {
    if (s.mesh == NONE) return vec3(0); vec3 T;
    if (mode == 3u) T = uvTangent(s, uvName, tanName).xyz;
    else { vec3 g = generatedAt(s, orcoPoint(s, 0u, 0.0)) - 0.5; T = mode == 0u ? vec3(0, -g.z, g.y) : mode == 1u ? vec3(-g.z, 0, g.x) : vec3(-g.y, g.x, 0); }
    T = toWorldNormal(s, T); return nsafeNorm(cross(s.N, nsafeNorm(cross(T, s.N))));
}
vec3 geomNode(const ShadeData s, uint kind, uint shift, float fw) {
    [[branch]] switch (kind) {
    case 0u: return s.P + shiftP(s, shift, fw);
    case 1u: return s.N;
    case 2u: return geomTangent(s);
    case 3u: return s.Ng;
    case 4u: return s.I;
    case 5u: { vec2 b = shiftBary(s, shift, fw); return s.mesh == NONE ? vec3(s.bary, 0) : vec3(1.0 - b.x - b.y, b.x, 0); }
    case 6u: return vec3(s.backface ? 1.0 : 0.0);
    }
    return -s.I;
}
vec3 windowCoord(vec3 c) { // c in camera space (+Z forward)
    vec4 f = F.cam.frustum; vec2 p;
    if (F.cam.type == CAM_PERSP) p = c.xy / (c.z != 0.0 ? c.z : 1e-8);
    else if (F.cam.type == CAM_ORTHO) p = c.xy;
    else if (F.cam.type == CAM_EQUIRECT) { float l = length(c); vec2 a = vec2(atan2c(c.x, c.z), asin(clamp(c.y / max(l, 1e-20), -1.0, 1.0))); return vec3((a.x - F.cam.pano.x) / max(F.cam.pano.y - F.cam.pano.x, 1e-6), (a.y - F.cam.pano.z) / max(F.cam.pano.w - F.cam.pano.z, 1e-6), 0); }
    else { float l = length(c.xy); p = l > 0.0 ? c.xy / l * atan(l, c.z) / (max(F.cam.pano.x, 1e-3) * 0.5) : vec2(0); } // fisheye: equidistant approximation
    return vec3((p - f.xz) / (f.yw - f.xz), 0);
}
vec3 texcoordNode(const ShadeData s, uint kind, uint64_t mat, uint shift, float fw) {
    [[branch]] switch (kind) {
    case 0u: return s.mesh == NONE ? s.Pobj : generatedAt(s, orcoPoint(s, shift, fw));
    case 1u: return s.inst == NONE ? s.Nobj : toObjNormal(s, normalAt(s, shift, fw));
    case 2u: { vec3 p = s.P + shiftP(s, shift, fw);
        if (mat != 0ul) return vec3(dot(V4(mat).v, vec4(p, 1)), dot(V4(mat + 16ul).v, vec4(p, 1)), dot(V4(mat + 32ul).v, vec4(p, 1)));
        return s.inst == NONE ? s.Pobj : s.Pobj + (shift == 0u ? vec3(0) : toObjVec(s, shiftP(s, shift, fw))); }
    case 3u: return s.inst == NONE && s.prim == NONE ? toCamVec(-s.I) : toCamPoint(s.P + shiftP(s, shift, fw)); // world: the view direction
    case 4u: return windowCoord(s.inst == NONE && s.prim == NONE ? toCamVec(-s.I) : toCamPoint(s.P + shiftP(s, shift, fw)));
    case 5u: return 2.0 * dot(s.I, s.N) * s.N - s.I;
    case 6u: return s.I;
    case 7u: return s.inst == NONE ? vec3(0) : VM_INST(s).duplOrco;
    case 8u: { if (s.inst == NONE) return vec3(0); Instance i = VM_INST(s); return vec3(i.duplUVx, i.duplUVy, 0); }
    case 9u: return s.inst == NONE ? s.Nobj : toObjNormal(s, s.I);
    }
    return vec3(0);
}
float lightPathNode(const ShadeData s, uint k) {
    const uint f = s.pathFlags;
    [[branch]] switch (k) {
    case 0u: return (f & PF_CAMERA) != 0u ? 1.0 : 0.0;
    case 1u: return (f & PF_SHADOW) != 0u ? 1.0 : 0.0;
    case 2u: return (f & PF_DIFFUSE) != 0u ? 1.0 : 0.0;
    case 3u: return (f & PF_GLOSSY) != 0u ? 1.0 : 0.0;
    case 4u: return (f & PF_SINGULAR) != 0u ? 1.0 : 0.0;
    case 5u: return (f & PF_REFLECT) != 0u ? 1.0 : 0.0;
    case 6u: return (f & PF_TRANSMIT) != 0u ? 1.0 : 0.0;
    case 7u: return (f & PF_VOLUME) != 0u ? 1.0 : 0.0;
    case 8u: return s.rayLength < 1e30 ? s.rayLength : 0.0;
    case 9u: return float(s.depth) + ((f & PF_SHADOW) != 0u || s.inst == NONE ? 1.0 : 0.0); // worlds, lights and shadow rays count as one bounce further
    case 10u: return float(s.diffuseDepth);
    case 11u: return float(s.glossyDepth);
    case 12u: return float(s.transparentDepth);
    case 13u: return float(s.transmitDepth);
    }
    return 0.0; // portal depth
}
vec4 objInfoNode(const ShadeData s, uint k) {
    if (s.inst == NONE) return vec4(0, 0, 0, k == 1u ? 1.0 : 0.0);
    if (k == 0u) return vec4(VM_INST(s).objLoc, 0);
    if (k == 1u) return VM_INST(s).color;
    if (k == 2u) return vec4(float(VM_INST(s).passObject));
    if (k == 3u) return vec4(s.material == NONE ? 0.0 : float(MatRef(F.materials)[inTable(s.material, F.matLast, TBL_MAT)].m.passIndex));
    return vec4(uintBitsToFloat(VM_INST(s).random));
}
vec3 particleNode(const ShadeData s, uint k) {
    if (s.inst == NONE) return vec3(0); Instance i = VM_INST(s); if (i.particleIndex == NONE) i.particleIndex = 0u; // as in Cycles: children, and objects no particle system places, read an empty particle 0
    return k == 0u ? vec3(float(i.particleIndex)) : k == 1u ? vec3(uincl(jhash2(i.particleIndex, 0u))) : k == 2u ? vec3(i.particleAge) : k == 3u ? vec3(i.particleLifetime) : k == 4u ? i.particleLoc : k == 5u ? vec3(i.particleSize) : k == 6u ? i.particleVel : i.particleAngVel;
}
vec3 hairNode(const ShadeData s, uint k) {
    if (!isCurve(s)) return vec3(0); if (k == 0u) return vec3(1);
    Mesh m = VM_MESH(s); if (m.curve == 0ul) return vec3(0); CurvePoint c = curveAt(s, m);
    if (k == 1u) return vec3(c.intercept); if (k == 2u) return vec3(c.len); if (k == 5u) return vec3(c.random);
    if (k == 3u) return vec3(2.0 * c.radius * length(toWorldVec(s, vec3(0.57735027))));
    vec3 T = safeNormalize(toWorldVec(s, c.tangent), s.N); return safeNormalize(-(-s.I - T * dot(T, -s.I)), s.N); // tangent normal: view direction without the strand part
}
vec3 pointNode(const ShadeData s, uint k) { // world position, world radius, random per point
    if (s.mesh == NONE) return vec3(0); Mesh m = VM_MESH(s); if ((m.flags & MESH_POINTS) == 0u) return vec3(0);
    if (k == 2u) return vec3(uincl(jhash2(s.prim, 0u))); if (k == 0u) return toWorldPoint(s, ringPos(m, triNo(m, s.prim), s.time)); return vec3(F32(m.curve + 4ul * triNo(m, s.prim)).v * length(toWorldVec(s, vec3(0.57735027))));
}
vec3 vtransform(const ShadeData s, uint type, uint from, uint to, vec3 v) {
    if (from == to) return v;
    if (from == 1u) v = type == 0u ? toWorldPoint(s, v) : type == 1u ? toWorldVec(s, v) : toWorldNormal(s, v);
    else if (from == 2u) { v = type == 0u ? fromCamVec(v) + camPos() : fromCamVec(v); if (type == 2u) v = normalize(v); }
    if (to == 1u) v = type == 0u ? toObjPoint(s, v) : type == 1u ? toObjVec(s, v) : toObjNormal(s, v);
    else if (to == 2u) { v = type == 0u ? toCamPoint(v) : toCamVec(v); if (type == 2u) v = normalize(v); }
    return v;
}
// Unconnected normal inputs arrive as zero. Connected ones are used as they are: Cycles does not normalize them here.
vec3 orNormal(const ShadeData s, vec3 n) { return all(equal(n, vec3(0))) ? s.N : n; }
float fresnelCos(float ci, float eta) { // exact dielectric reflectance, eta = inside / outside as seen by the ray
    float c = abs(ci), g = eta * eta - 1.0 + c * c; if (g <= 0.0) return 1.0; g = sqrt(g); float A = (g - c) / (g + c), B = (c * (g + c) - 1.0) / (c * (g - c) + 1.0); return 0.5 * A * A * (1.0 + B * B);
}
vec2 layerWeight(const ShadeData s, float blend, vec3 n) { // fresnel, facing
    float d = dot(s.I, n), eta = max(1.0 - blend, 1e-5); eta = s.backface ? eta : 1.0 / eta; float f = abs(d); if (blend != 0.5) { blend = clamp(blend, 0.0, 1.0 - 1e-5); f = pow(f, blend < 0.5 ? 2.0 * blend : 0.5 / (1.0 - blend)); }
    return vec2(fresnelCos(d, eta), 1.0 - f);
}
vec3 normalMapNode(const ShadeData s, uint space, bool directx, vec3 c, float strength, uint uvName, uint tanName) {
    c = 2.0 * c - 1.0; if (directx) c.y = -c.y; vec3 N; strength = max(strength, 0.0);
    if (space == 0u) {
        if (s.mesh == NONE) return s.N; vec4 t = uvTangent(s, uvName, tanName); if (dot(t.xyz, t.xyz) == 0.0) return s.N;
        vec3 n = s.Nobj, B = t.w * cross(n, t.xyz);
        if (strength != 1.0) { c.xy *= strength; c.z = mix(1.0, c.z, saturate(strength)); }
        N = safeNormalize(toWorldNormal(s, normalize(c.x * t.xyz + c.y * B + c.z * n)), s.N); return s.backface ? -N : N; // N still points out of the mesh here
    }
    if (space >= 3u) c.yz = -c.yz;
    N = (space == 1u || space == 3u) ? toWorldNormal(s, c) : nsafeNorm(c); if (s.backface) N = -N;
    return strength != 1.0 ? safeNormalize(s.N + (N - s.N) * strength, s.N) : safeNormalize(N, s.N);
}
// Puts the point on the surface as it was before true displacement (bump of materials that displace and bump)
bool enterUndisplaced(inout ShadeData s) {
    Attr a, n; if (s.mesh == NONE || !findAttr(VM_MESH(s), ATTR_UNDISPLACED, a) || !findAttr(VM_MESH(s), ATTR_UNDISPLACED_N, n)) return false;
    Mesh m = VM_MESH(s); uvec3 ix = triIdx(m, s.prim); vec3 w = vec3(1.0 - s.bary.x - s.bary.y, s.bary), p0 = V3(a.data + 12ul * ix.x).v, e1 = V3(a.data + 12ul * ix.y).v - p0, e2 = V3(a.data + 12ul * ix.z).v - p0, N = cross(e1, e2);
    s.Pobj = p0 + e1 * s.bary.x + e2 * s.bary.y; s.P = toWorldPoint(s, s.Pobj); e1 = toWorldVec(s, e1); e2 = toWorldVec(s, e2); s.dPdx = e1 * s.dbdx.x + e2 * s.dbdx.y; s.dPdy = e1 * s.dbdy.x + e2 * s.dbdy.y;
    const uint64_t na = n.data + 12ul * triNo(m, s.prim); if (((triMatWord(m, s.prim) >> 16) & 1u) != 0u) N = unpackN(U32(na).v) * w.x + unpackN(U32(na + 4ul).v) * w.y + unpackN(U32(na + 8ul).v) * w.z;
    s.Nobj = safeNormalize(N, s.Nobj); N = safeNormalize(toWorldNormal(s, s.Nobj), s.N); s.N = s.backface ? -N : N; return true;
}
vec3 bumpNode(const ShadeData s, bool invert, float strength, float dist, float fw, float h, float hx, float hy, vec3 n) {
    vec3 N = safeNormalize(n, s.N), Rx = cross(s.dPdy, N), Ry = cross(N, s.dPdx); float det = dot(s.dPdx, Rx); if (invert) dist = -dist;
    vec3 g = (hx - h) * Rx + (hy - h) * Ry, r = fw * abs(det) * N - dist * (det < 0.0 ? -1.0 : 1.0) * g; strength = max(strength, 0.0);
    r = all(equal(r, vec3(0))) ? N : normalize(r); return safeNormalize(strength * r + (1.0 - strength) * N, N);
}
vec3 displaceNode(const ShadeData s, uint mode, vec3 v, float mid, float scale, vec3 n) { // world space offset
    if (mode < 2u) {
        n = orNormal(s, n); float h = (v.x - mid) * scale;
        return mode == 1u ? n * h : toWorldVec(s, toObjNormal(s, n) * h);
    }
    v = (v - mid) * scale;
    if (mode == 2u) { // tangent space: x along the tangent, y along the normal, z along the bitangent
        vec3 N = s.Nobj; vec4 t = uvTangent(s, 0u, 0xbed78436u /* ".tangent" */); vec3 T = t.xyz; if (dot(T, T) == 0.0) { T = s.mesh != NONE ? toObjVec(s, geomTangent(s)) : vec3(1, 0, 0); T = safeNormalize(T, vec3(1, 0, 0)); t.w = 1.0; }
        v = T * v.x + N * v.y + t.w * nsafeNorm(cross(N, T)) * v.z;
    }
    return mode == 4u ? v : toWorldVec(s, v);
}
float wireframeNode(const ShadeData s, float size, bool pixel) {
    if (s.mesh == NONE) return 0.0; Mesh m = VM_MESH(s); if ((m.flags & MESH_FIBRES) != 0u) return 0.0;
    if (pixel) { vec3 w = -s.I; size *= 0.5 * (length(s.dPdx - w * dot(s.dPdx, w)) + length(s.dPdy - w * dot(s.dPdy, w))); } size *= 0.5;
    vec3 c[3]; for (uint k = 0u; k < 3u; k++) c[k] = toWorldPoint(s, triIdxPos(m, s.prim, k));
    for (int k = 0; k < 3; k++) { vec3 e = normalize(c[(k + 1) % 3] - c[k]), q = cross(e, s.P - c[k]); if (dot(q, q) < size * size) return 1.0; }
    return 0.0;
}
float falloffNode(const ShadeData s, uint k, float strength, float smoothing) {
    float l = s.rayLength; if (!(l < 1e30) || l < 0.0) return strength; // distant light
    if (k == 1u) strength *= l; else if (k == 2u) strength *= l * l;
    if (smoothing > 0.0) strength *= l * l / (smoothing + l * l); return strength;
}
#endif
