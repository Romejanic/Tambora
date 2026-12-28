// Grey transparency was already decided stochastically by whoever produced this hit (traceClosest, vis.frag: same rule), so the
// closures are renormalised to the opaque part. Coloured transparency stays a closure. Include after bsdf.glsl.
#ifndef TB_ALPHA_RESOLVE_GLSL
#define TB_ALPHA_RESOLVE_GLSL
bool alphaIsGrey(vec3 t) { return maxc(t) - minc(t) <= 0.02 && maxc(t) > 0.0; }
bool alphaKept(uint inst) { return (F.flags & FR_ALPHA_KEPT) != 0u && (getMesh(getInst(inst).mesh).flags & MESH_CURVES) == 0u; } // what the camera sees was not decided by chance (vis.frag); strands still are
void resolveAlpha(BSDF_REF Bsdf b) {
    vec3 t = b.transparent; if (!alphaIsGrey(t)) return; float k = 1.0 / max(1.0 - (t.x + t.y + t.z) / 3.0, 1e-3); b.transparent = vec3(0);
    for (int i = 0; i < b.count; i++) { b.lobes[i].weight *= k; b.lobes[i].pick *= k; } b.pickSum *= k; b.emission *= k; b.sssWeight *= k; b.holdout = min(b.holdout * k, 1.0);
}
#endif
