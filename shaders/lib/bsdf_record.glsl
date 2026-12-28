// Test double of lib/bsdf.glsl for passes/vm_test.comp: same names and signatures, but it only records what the VM passes.
// Include it before lib/vm.glsl (it takes the include guard of the real library). Principled and CL_* must stay identical to the real ones.
#ifndef TB_BSDF_GLSL
#define TB_BSDF_GLSL
#include "lib/common.glsl"
#ifndef BSDF_REF
#define BSDF_REF inout
#endif
#ifndef MAX_LOBES
#define MAX_LOBES 8
#endif
#define BSDF_REF inout // the stand-in is small, no need for a reference (see bsdf.glsl)
struct Principled {
    vec3 baseColor; float metallic, roughness, ior, alpha, diffuseRoughness, sssWeight; vec3 sssRadius; float sssScale, sssIor, sssAniso, specLevel; vec3 specTint; float anisotropic, anisoRotation;
    float transmission, dispScale, dispAbbe, coatWeight, coatRoughness, coatIor; vec3 coatTint; float sheenWeight, sheenRoughness; vec3 sheenTint; vec3 emissionColor; float emissionStrength, filmNm, filmIor; vec3 N, coatN, T;
    uint mode; float wavelength;
};
const uint CL_DIFFUSE = 0u, CL_TRANSLUCENT = 1u, CL_GLOSSY = 2u, CL_F82 = 3u, CL_CONDUCTOR = 4u, CL_GLASS = 5u, CL_REFRACT = 6u, CL_SHEEN = 7u, CL_VELVET = 8u, CL_TOON_D = 9u, CL_TOON_G = 10u, CL_HAIR_R = 11u, CL_HAIR_T = 12u, CL_CHIANG = 13u, CL_PRINCIPLED = 14u, CL_THIN = 15u;
struct Lobe { uint type; vec3 weight; Principled p; vec4 x; };
struct Bsdf {
    Lobe last; int count; vec3 sum;      // last closure and the weighted sum of all base colours: what the tests look at
    vec3 emission; vec3 transparent; float holdout;
    vec3 sssWeight, sssRadius; float sssAniso, sssIor; vec3 sssN; uint sssMethod;
    vec3 Ng, Ns; uint flags; bool entering, thin;
};
Principled principledDefault() {
    return Principled(vec3(0.8), 0.0, 0.5, 1.5, 1.0, 0.0, 0.0, vec3(1, 0.2, 0.1), 0.005, 1.4, 0.0, 0.5, vec3(1), 0.0, 0.0, 0.0, 0.0, 20.0, 0.0, 0.03, 1.5, vec3(1), 0.0, 0.5, vec3(1), vec3(1), 0.0, 0.0, 1.33, vec3(0), vec3(0), vec3(0), 3u, 0.0);
}
void bsdfInit(out Bsdf b, vec3 Ng, bool entering) {
    b.count = 0; b.sum = b.emission = b.transparent = b.sssWeight = b.sssRadius = vec3(0); b.holdout = b.sssAniso = 0.0; b.sssIor = 1.4; b.sssN = b.Ng = b.Ns = Ng; b.sssMethod = b.flags = 0u; b.entering = entering; b.thin = false;
    b.last = Lobe(NONE, vec3(0), principledDefault(), vec4(0));
}
void bsdfAddTransparent(inout Bsdf b, vec3 weight) { b.transparent += max(weight, vec3(0)); }
void bsdfAddHoldout(inout Bsdf b, float weight) { b.holdout += max(weight, 0.0); }
vec3 hairSigmaFromColor(vec3 c, float r) { vec3 s = log(max(c, vec3(1e-5))) / (((((0.245 * r + 5.574) * r - 10.73) * r + 2.532) * r - 0.215) * r + 5.969); return s * s; }
vec3 hairSigmaFromMelanin(float e, float p) { return e * vec3(0.506, 0.841, 1.653) + p * vec3(0.343, 0.733, 1.924); }
void bsdfAddSss(inout Bsdf b, vec3 weight, vec3 color, vec3 N, vec3 radius, float ior, float anisotropy, float alpha, uint method, vec3 wo) {
    b.sssWeight += weight * color; b.sssRadius = radius; b.sssIor = ior; b.sssAniso = anisotropy; b.sssN = N; b.sssMethod = method; b.sum += weight * color; b.count++;
}
void bsdfAddClosure(inout Bsdf b, uint cl, vec3 weight, Principled p, vec4 x, vec3 wo) {
    b.last = Lobe(cl, weight, p, x); b.count++; b.sum += weight * p.baseColor;
    if (cl == CL_PRINCIPLED) { b.emission += weight * p.alpha * p.emissionColor * p.emissionStrength; b.transparent += weight * (1.0 - saturate(p.alpha)); }
}
#endif
