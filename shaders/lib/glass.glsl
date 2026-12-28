// Glass shadows (our option `glass_shadows`). With "tinted", every path that has scattered diffusely sees
// glass as a filter: the transmitted part of refractive lobes becomes straight-through transparency, the reflected part stays a lobe. Shadow rays use the
// same function, so light sampling and path continuation describe the same light and their MIS weights stay valid: nothing is lost or counted twice.
// Include after bsdf.glsl. The Bsdf must be set up with entering = true on refractive materials: a straight ray inside glass has no physical direction, and the
// Fresnel loss of the real (bent) ray at the far side equals that of the outside angle.
#ifndef TB_GLASS_GLSL
#define TB_GLASS_GLSL
void glassToTransparent(BSDF_REF Bsdf b, vec3 wo) {
    int n = 0; b.pickSum = 0.0;
    for (int k = 0; k < b.count; k++) {
        Lobe l = b.lobes[k];
        if (lobeFamily(l.type) == LT_GGX && (l.type & LF_T) != 0u) {
            vec3 R, T; lobeGgxAlbedo(l, dot(l.N, wo), R, T); if ((l.type & LF_FLIP) != 0u) { T = R; R = vec3(0); } // FLIP: rough thin sheet, transmission kept as a mirrored reflection
            b.transparent += l.weight * T; if ((l.type & LF_R) == 0u) continue; l.type &= ~LF_T; l.pick = max(avg3(l.weight * R), 1e-7);
        }
        b.lobes[n] = l; n++; b.pickSum += l.pick;
    }
    b.count = n;
}
// Share of a scattered direction that later glass filters instead of bending: all of it once the path has been diffuse, else the diffuse part of f
float glassShare(uint pathFlags, uint straightFlag, vec3 diffusePart, vec3 f) { return (F.flags & FR_GLASS_TINTED) == 0u ? 0.0 : (pathFlags & straightFlag) != 0u ? 1.0 : saturate(lum(diffusePart) / max(lum(f), 1e-20)); }
#endif
