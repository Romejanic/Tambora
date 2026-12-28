// World ambient occlusion, Fast GI approximation in "Add" mode (Cycles integrate_surface_ao with ao_additive_factor): at every surface, one ray in a
// cosine direction around the diffuse normal, up to the AO distance; when it escapes, white light times the AO factor reaches the diffuse closures.
// Include in pt_shade.comp after vm_rays.glsl. Every surface blocks the ray (Cycles lets transparent shadows through).
#ifndef TB_AO_ADD_GLSL
#define TB_AO_ADD_GLSL
void aoAdditive(uint px, Path p, BSDF_REF Bsdf b, ShadeData s, inout Rng g, uint bounces) {
    vec3 w = vec3(0), N = vec3(0);
    for (int k = 0; k < b.count; k++) { Lobe l = b.lobes[k]; if ((l.type & LF_DIFFUSE) == 0u) continue; vec3 c = l.weight * l.scale; w += c; N += l.N * abs(avg3(c)); }
    vec2 u = rand2(g); if (maxc(w) <= 0.0) return; // drawn always, so the numbers after it do not depend on the material
    N = safeNormalize(N, s.N); vec3 D = sampleCosine(u, N); if (dot(D, s.Ng) <= 0.0) return;
    Hit h; if (nodeRay(offsetOrigin(terminatorLift(s), s.Ng, D), D, 0.0, F.aoDistance, false, s.inst, h)) return;
    vec3 L = clampContribution(p.T * w * F.aoFactor, bounces > 0u); if (!finite3(L)) return; filmAdd(px, FS_COMBINED, vec4(L, 0));
    if (F.filmPasses != 0u) filmAdd(px, filmSlot(CAT_DIFFUSE, bounces > 0u), vec4(L, 0));
}
#endif
