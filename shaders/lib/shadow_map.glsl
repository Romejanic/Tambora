// Shadow atlas lookup for tier 0. Depths are reversed: 1 at the near plane.
#ifndef TB_SHADOW_MAP_GLSL
#define TB_SHADOW_MAP_GLSL
#include "lib/common.glsl"
layout(buffer_reference, scalar, buffer_reference_align = 4) readonly buffer ShadowTileRef { ShadowTile t; };
float tileDepth(ShadowTile t, float z) { return z <= 0.0 ? 1e30 : t.kind == 0u ? t.nearZ / z : t.farZ - z * (t.farZ - t.nearZ); } // stored value -> view depth
float tileFetch(ShadowTile t, vec2 uv) { return texelFetch(sampler2D(uTex[F.shadowAtlas], uSmp[1]), ivec2((uv * t.rect.xy + t.rect.zw) * float(textureSize(sampler2D(uTex[F.shadowAtlas], uSmp[1]), 0).x)), 0).r; }
// Fraction of light arriving. phase: per pixel rotation ; radius: penumbra radius of the light (world units, or tan half angle for ortho tiles); 0 = filter one texel only
float shadowLookup(uint first, uint count, vec3 P, vec3 Ng, vec3 L, float phase, float radius) {
    for (uint i = 0u; i < count; i++) {
        ShadowTile t = ShadowTileRef(F.shadowTiles + 96ul * (first + i)).t; vec3 p = xfPoint(t.view, P); float d = -p.z; float tx = t.texelWorld * (t.kind == 0u ? max(d, t.nearZ) : 1.0);
        float sl = clamp(1.0 - abs(dot(Ng, L)), 0.0, 1.0); p = xfPoint(t.view, P + (dot(Ng, L) < 0.0 ? -Ng : Ng) * tx * (1.0 + 2.0 * sl)); d = -p.z; if (t.kind == 0u && d <= t.nearZ) { if (count == 1u) return 1.0; continue; }
        vec2 ndc = p.xy * t.proj.xy / (t.kind == 0u ? d : 1.0), texel = vec2(1.0) / (t.rect.x * float(textureSize(sampler2D(uTex[F.shadowAtlas], uSmp[1]), 0).x)); vec2 uv = ndc * 0.5 + 0.5, lo = texel * 2.5; if (any(lessThan(uv, lo)) || any(greaterThan(uv, 1.0 - lo))) continue;
        float eps = tx * (1.0 + 1.5 * sl); vec2 r = texel * 1.25; uint n = 4u;
        if (radius > 0.0) { // percentage closer soft shadows
            vec2 sr = min(t.kind == 0u ? vec2(radius / max(d, 1e-4)) * t.proj.xy * 0.5 : vec2(radius * 0.25 * (t.farZ - t.nearZ)) * t.proj.xy * 0.5, vec2(0.08)); float bs = 0.0, bn = 0.0;
            for (uint k = 0u; k < 12u; k++) { float a = 2.39996323 * float(k) + phase * TWO_PI; vec2 q = clamp(uv + sr * sqrt((float(k) + 0.5) / 12.0) * vec2(cos(a), sin(a)), lo, 1.0 - lo); float z = tileDepth(t, tileFetch(t, q)); if (z < d - eps * 2.0) { bs += z; bn += 1.0; } }
            if (bn == 0.0) return 1.0; float bz = bs / bn, w = t.kind == 0u ? radius * (d - bz) / max(bz, 1e-4) / max(d, 1e-4) : radius * (d - bz); r = clamp(vec2(w) * t.proj.xy * 0.5, texel * 1.25, vec2(0.08)); n = 20u; eps *= 1.0 + maxc(vec3(r / texel, 0)) * 0.25;
        }
        float s = 0.0; for (uint k = 0u; k < n; k++) { float a = 2.39996323 * float(k) + phase * TWO_PI; vec2 q = clamp(uv + r * sqrt((float(k) + 0.5) / float(n)) * vec2(cos(a), sin(a)), texel, 1.0 - texel); s += tileDepth(t, tileFetch(t, q)) < d - eps ? 0.0 : 1.0; }
        return s / float(n);
    }
    return 1.0; // outside every tile
}
// Colour that refractive occluders leave of the light (product over all of them, applied behind the one nearest to the light). Same bias and filter as above.
vec3 glassLookup(uint first, uint count, vec3 P, vec3 Ng, vec3 L, float phase, float radius) {
    if (F.glassAtlas == 0u) return vec3(1); float res = float(textureSize(sampler2D(uTex[F.glassAtlas - 1u], uSmp[1]), 0).x);
    for (uint i = 0u; i < count; i++) {
        ShadowTile t = ShadowTileRef(F.shadowTiles + 96ul * (first + i)).t; vec3 p = xfPoint(t.view, P); float d = -p.z, tx = t.texelWorld * float(textureSize(sampler2D(uTex[F.shadowAtlas], uSmp[1]), 0).x) / res * (t.kind == 0u ? max(d, t.nearZ) : 1.0); if (t.kind == 0u && d <= t.nearZ) { if (count == 1u) return vec3(1); continue; }
        vec2 uv = p.xy * t.proj.xy / (t.kind == 0u ? d : 1.0) * 0.5 + 0.5, texel = vec2(1.0) / (t.rect.x * res); if (any(lessThan(uv, texel)) || any(greaterThan(uv, 1.0 - texel))) continue;
        float eps = max(tx * (2.0 + 3.0 * clamp(1.0 - abs(dot(Ng, L)), 0.0, 1.0)), d * 2e-3); // half float depth
        vec2 r = max(texel * 1.25, radius > 0.0 && t.kind == 0u ? min(vec2(radius / max(d, 1e-4)) * t.proj.xy * 0.25, vec2(0.04)) : vec2(0)); vec3 s = vec3(0);
        for (uint k = 0u; k < 8u; k++) { float a = 2.39996323 * float(k) + phase * TWO_PI; vec2 q = clamp(uv + r * sqrt((float(k) + 0.5) / 8.0) * vec2(cos(a), sin(a)), texel, 1.0 - texel); vec4 c = texelFetch(sampler2D(uTex[F.glassAtlas - 1u], uSmp[1]), ivec2((q * t.rect.xy + t.rect.zw) * res), 0); s += c.a > 0.0 && tileDepth(t, c.a) < d - eps ? c.rgb : vec3(1); }
        return s / 8.0;
    }
    return vec3(1);
}
#endif
