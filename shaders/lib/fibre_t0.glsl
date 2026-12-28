// Tier 0: light scattered many times between strands. A groom is treated as a cloud of fibres whose density the host measured; the shadow map tells how deep the
// light had to travel through it. Reflectance and diffusion exponent follow from the strand's colour (similarity relation of a half space, van de Hulst), the
// result is spread like a diffuse surface (1/pi). Brown fur stays darker than in tier 3; a larger weight would fit it but let white hair gain energy. Without this term light hair is black where strands shade each other.
#ifndef TB_FIBRE_T0_GLSL
#define TB_FIBRE_T0_GLSL
#include "lib/shadow_map.glsl"
struct Groom { vec3 R, k; }; // colour of the groom ; attenuation per world unit. R = 0: nothing to do
Groom groomAt(const ShadeData s, BSDF_REF Bsdf b, vec3 wo) {
    Groom g = Groom(vec3(0), vec3(0)); if (!isCurve(s)) return g; Mesh m = getMesh(s.mesh); vec3 a = vec3(0); bool any = false; // a: albedo of one encounter
    for (int j = 0; j < b.count; j++) {
        Lobe l = b.lobes[j]; uint f = lobeFamily(l.type); vec3 A; any = any || f >= LT_HAIR; if (f == LT_GGX) { vec3 R, T; lobeGgxAlbedo(l, max(dot(l.N, wo), 1e-3), R, T); A = R + T; } else A = clamp(lobeAlbedo(l, wo), vec3(0), vec3(0.999));
        if (f == LT_CHIANG) { A = exp(-sqrt(lobeA(l)) * hairAlbedoScale(unpackHalf2x16(l.e).x)); vec3 q = (1.0 - A) / (1.0 + 1.4 * A); A = 1.0 - q * q; } /* this model states the colour of the whole groom */ a += l.weight * A;
    }
    if (!any) return g; vec3 q = sqrt(1.0 - clamp(a, vec3(0), vec3(0.999))); g.R = (1.0 - q) * (1.0 - 0.139 * q) / (1.0 + 1.17 * q); g.k = 1.7 * q * (m.fibreDensity / max(length(toWorldVec(s, vec3(0.57735027))), 1e-20)); return g;
}
vec3 groomLight(Groom g, uint first, uint count, vec3 P, float phase) { // radiance per unit of irradiance
    vec3 sum = vec3(0); if (count == 0u) return g.R * INV_PI; // light without shadows
    for (uint i = 0u; i < count; i++) {
        ShadowTile t = ShadowTileRef(F.shadowTiles + 96ul * (first + i)).t; vec3 p = xfPoint(t.view, P); float d = -p.z; if (t.kind == 0u && d <= t.nearZ) continue; vec2 uv = p.xy * t.proj.xy / (t.kind == 0u ? d : 1.0) * 0.5 + 0.5;
        vec2 texel = vec2(1.0) / (t.rect.x * float(textureSize(sampler2D(uTex[F.shadowAtlas], uSmp[1]), 0).x)), lo = texel * 4.5; if (any(lessThan(uv, lo)) || any(greaterThan(uv, 1.0 - lo))) continue;
        for (uint k = 0u; k < 8u; k++) { float a = 2.39996323 * float(k) + phase * TWO_PI; float z = tileDepth(t, tileFetch(t, uv + texel * 4.0 * sqrt((float(k) + 0.5) / 8.0) * vec2(cos(a), sin(a)))); sum += exp(-g.k * max(d - z, 0.0)); }
        return g.R * sum * (INV_PI / 8.0);
    }
    return vec3(0);
}
#endif
