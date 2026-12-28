// Transmittance of all media between a point and a light without ray queries (tier 0). Boxes and the world are exact; other homogeneous objects use the
// occupancy of their cells, heterogeneous ones the mean extinction of their cells, both at a few jittered points.
#ifndef TB_VOLUME_SHADOW_GLSL
#define TB_VOLUME_SHADOW_GLSL
#include "lib/volume.glsl"
layout(buffer_reference, scalar, buffer_reference_align = 4) readonly buffer VolCellRef { VolumeCell c; };
vec4 volMean(VolumeInst v, vec3 p) { // trilinear; p in cells: mean extinction, occupancy
    vec3 res = vec3(v.resX, v.resY, v.resZ); p -= 0.5; vec3 b = floor(p), f = p - b; vec4 r = vec4(0);
    for (uint k = 0u; k < 8u; k++) { uvec3 o = uvec3(k & 1u, (k >> 1) & 1u, k >> 2); VolumeCell c = VolCellRef(volCellAt(v, clamp(b + vec3(o), vec3(0), res - 1.0))).c; vec3 w = mix(1.0 - f, f, vec3(o)); r += w.x * w.y * w.z * vec4(unpackHalf2x16(c.meanRG), unpackHalf2x16(c.meanBO)); }
    return r;
}
vec3 volShadow(vec3 P, vec3 wi, float dist, float jitter, uint taps) {
    vec3 tau = vec3(0); uint n = min(F.volumeCount, 64u);
    for (uint e = 0u; e < n; e++) {
        VolumeInst v = volRef(e).v; if (v.pc == NONE || v.canon != e) continue; vec3 st = v.sigmaA + v.sigmaS; if ((v.flags & (VOL_WORLD | VOL_HETERO)) == VOL_WORLD) { tau += st * min(dist, 1e20); continue; }
        vec3 o = P, d = wi; if (v.inst != NONE) { Affine m = getInst(v.inst).toObject; o = xfPoint(m, P); d = xfVec(m, wi); } o = (o - v.lo) * v.cells; d *= v.cells; vec3 res = vec3(v.resX, v.resY, v.resZ);
        vec3 i = 1.0 / mix(d, vec3(1e-20), lessThan(abs(d), vec3(1e-20))), a = -o * i, b = (res - o) * i; float t0 = max(maxc(min(a, b)), 0.0), t1 = min(minc(max(a, b)), dist); if (!(t1 > t0)) continue;
        if ((v.flags & VOL_HETERO) == 0u && (v.flags & VOL_BOX) != 0u) { tau += st * (t1 - t0); continue; } if (v.bounds == 0ul) continue;
        vec4 s = vec4(0); for (uint k = 0u; k < taps; k++) s += volMean(v, o + d * mix(t0, t1, (float(k) + jitter) / float(taps))); s *= (t1 - t0) / float(taps); tau += (v.flags & VOL_HETERO) != 0u ? s.rgb : st * s.a;
    }
    return exp(-tau);
}
#endif
