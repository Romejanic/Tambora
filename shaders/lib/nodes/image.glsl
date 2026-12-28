// Image and environment texture nodes. Projections, box blending and mip selection ported to GLSL from Blender 5.3.1 Cycles kernel/svm/image.h,
// kernel/util/image_2d.h and kernel/camera/projection.h, Copyright 2011-2025 Blender Foundation, Apache-2.0 (docs/THIRD_PARTY.md).
// Image word: texture id (16) | sampler<<16 (3) | decode sRGB<<19 | alpha op<<20 (2: 0 none 1 multiply 2 divide) | cubic<<22 | clip<<23 | opaque<<24 | the sampler decodes sRGB<<25
// Environment projections: BSD-3-Clause, Copyright 2009-2010 Sony Pictures Imageworks Inc., et al.
#ifndef TB_NODES_IMAGE
#define TB_NODES_IMAGE
#include "lib/nodes/math.glsl"
vec3 srgbDecode(vec3 c) { return mix(c / 12.92, pow(max((c + 0.055) / 1.055, vec3(0)), vec3(2.4)), greaterThan(c, vec3(0.04045))); }
vec3 srgbEncode(vec3 c) { return mix(c * 12.92, 1.055 * pow(max(c, vec3(0)), vec3(1.0 / 2.4)) - 0.055, greaterThan(c, vec3(0.0031308))); }
vec4 imgTap(uint w, vec2 uv, float lod, vec2 s) { // s: size in texels
    uint id = inTable(w & 0xffffu, MAX_TEX - 1u, TBL_TEX), smp = (w >> 16) & 7u; vec4 c = textureLod(nonuniformEXT(sampler2D(uTex[nonuniformEXT(id)], uSmp[nonuniformEXT(smp)])), uv, lod); if ((w & (1u << 24)) != 0u) c.a = 1.0;
    // Cycles applies alpha to the encoded colour and decodes sRGB at the very end. Colours already decoded by the sampler (bit 25) go back for that.
    if (((w >> 20) & 3u) == 1u && c.a != 1.0) c.rgb = (w & (1u << 25)) != 0u ? srgbDecode(srgbEncode(c.rgb) * c.a) : c.rgb * c.a;
    if ((w & (1u << 23)) != 0u) { // clip: texels outside are zero. With a clamped sampler this is a separable coverage factor
        vec2 p = uv * s, k = (smp & 1u) != 0u ? vec2(greaterThanEqual(p, vec2(0))) * vec2(lessThan(p, s)) : clamp(p + 0.5, 0.0, 1.0) * clamp(s - p + 0.5, 0.0, 1.0); c *= k.x * k.y;
    }
    return c;
}
vec4 imgFetch(uint w, vec2 uv, vec2 gu, vec2 gv) { // gu, gv: screen derivatives of u and v
    uint id = inTable(w & 0xffffu, MAX_TEX - 1u, TBL_TEX); vec4 c;
    vec2 sz = vec2(textureSize(nonuniformEXT(sampler2D(uTex[nonuniformEXT(id)], uSmp[0])), 0)); float du = dot(gu, gu) * sz.x * sz.x, dv = dot(gv, gv) * sz.y * sz.y;
    float lod = max(0.5 * log2(max(max(min(du, dv), max(du, dv) / 256.0), 1e-12)) + F.textureLodBias, 0.0); // stretched footprints keep detail, at most 16:1
    if ((w & (1u << 22)) != 0u) { // cubic B-spline from four bilinear taps
        float l = floor(lod); vec2 s = max(floor(sz / exp2(l)), vec2(1)), p = uv * s - 0.5, i = floor(p), f = p - i, f2 = f * f, f3 = f2 * f;
        vec2 w0 = (1.0 - f) * (1.0 - f) * (1.0 - f) / 6.0, w1 = (4.0 - 6.0 * f2 + 3.0 * f3) / 6.0, w3 = f3 / 6.0, g0 = w0 + w1, g1 = 1.0 - g0, h0 = (i - 0.5 + w1 / g0) / s, h1 = (i + 1.5 + w3 / g1) / s;
        c = (imgTap(w, h0, l, s) * g0.x + imgTap(w, vec2(h1.x, h0.y), l, s) * g1.x) * g0.y + (imgTap(w, vec2(h0.x, h1.y), l, s) * g0.x + imgTap(w, h1, l, s) * g1.x) * g1.y;
    } else c = imgTap(w, uv, lod, sz / exp2(lod));
    uint al = (w >> 20) & 3u;
    bool dec = (w & (1u << 19)) != 0u; if (al == 2u && c.a != 1.0 && c.a != 0.0) { if ((w & (1u << 25)) != 0u) { c.rgb = srgbEncode(c.rgb); dec = true; } c.rgb /= c.a; }
    if (dec) c.rgb = srgbDecode(c.rgb);
    return c;
}
// tiles = 0: plain image; else a table [count, (tile number, image word)...]. Outside of every tile: magenta, as in Cycles and EEVEE.
vec4 imgUdim(uint w, uint64_t tiles, vec2 uv, vec2 gu, vec2 gv) {
    if (tiles == 0ul) return imgFetch(w, uv, gu, gv);
    vec2 t = trunc(uv); if (t.x < 0.0 || t.x >= 10.0 || t.y < 0.0) return vec4(1, 0, 1, 1);
    uint n = U32(tiles).v, want = 1001u + uint(t.x) + 10u * uint(t.y);
    for (uint k = 0u; k < n; k++) if (U32(tiles + 4ul + 8ul * k).v == want) return imgFetch(U32(tiles + 8ul + 8ul * k).v, uv - t, gu, gv);
    return vec4(1, 0, 1, 1);
}
vec2 mapSphere(vec3 p) { float l = length(p); return l > 0.0 ? vec2((p.x == 0.0 && p.y == 0.0) ? 0.0 : 0.5 - atan(p.x, p.y) / TWO_PI, 1.0 - acos(clamp(p.z / l, -1.0, 1.0)) / PI) : vec2(0); }
vec2 mapTube(vec3 p) { float l = length(p.xy); return l > 0.0 ? vec2((1.0 - atan(p.x / l, p.y / l) / PI) * 0.5, (p.z + 1.0) * 0.5) : vec2(0); }
vec3 boxWeights(vec3 n, float blend) { // n: |object normal| with sum 1
    vec3 w = vec3(0); float lim = 0.5 * (1.0 + blend);
    if (n.x > lim * (n.x + n.y) && n.x > lim * (n.x + n.z)) w.x = 1.0;
    else if (n.y > lim * (n.x + n.y) && n.y > lim * (n.y + n.z)) w.y = 1.0;
    else if (n.z > lim * (n.x + n.z) && n.z > lim * (n.y + n.z)) w.z = 1.0;
    else if (blend > 0.0) {
        float e = 0.5 * (1.0 - blend);
        if (n.z < (1.0 - lim) * (n.y + n.x)) { w.x = saturate((n.x / (n.x + n.y) - e) / blend); w.y = 1.0 - w.x; }
        else if (n.x < (1.0 - lim) * (n.y + n.z)) { w.y = saturate((n.y / (n.y + n.z) - e) / blend); w.z = 1.0 - w.y; }
        else if (n.y < (1.0 - lim) * (n.x + n.z)) { w.x = saturate((n.x / (n.x + n.z) - e) / blend); w.z = 1.0 - w.x; }
        else w = ((2.0 - lim) * n + (lim - 1.0)) / (2.0 * lim - 1.0);
    } else w.x = 1.0;
    return w;
}
vec4 imageTex(uint proj, uint w, uint64_t tiles, float blend, vec3 p, vec2 gu, vec2 gv, vec3 nObj) {
    if (proj == 1u) {
        vec3 a = abs(nObj), k = boxWeights(a / max(a.x + a.y + a.z, 1e-20), blend); vec4 c = vec4(0);
        for (int i = 0; i < 3; i++) if (k[i] > 0.0) {
            vec2 uv = i == 0 ? vec2(nObj.x < 0.0 ? 1.0 - p.y : p.y, p.z) : i == 1 ? vec2(nObj.y > 0.0 ? 1.0 - p.x : p.x, p.z) : vec2(nObj.z > 0.0 ? 1.0 - p.y : p.y, p.x);
            c += k[i] * imgUdim(w, tiles, uv, gu, gv);
        }
        return c;
    }
    if (proj == 2u) p.xy = mapSphere(p * 2.0 - 1.0); else if (proj == 3u) p.xy = mapTube(p * 2.0 - 1.0);
    return imgUdim(w, tiles, p.xy, gu, gv);
}
vec4 envTex(uint proj, uint w, vec3 d) {
    float l = length(d); if (l == 0.0) return vec4(0); d /= l; vec2 uv;
    if (proj == 0u) uv = vec2((atan2c(d.y, d.x) - PI) / -TWO_PI, (acos(clamp(d.z, -1.0, 1.0)) - PI) / -PI);
    else { d.y -= 1.0; float q = 2.0 * sqrt(max(-0.5 * d.y, 0.0)); if (q > 0.0) d /= q; uv = 0.5 * (d.xz + 1.0); }
    return imgFetch(w, uv, vec2(0), vec2(0));
}
#endif
