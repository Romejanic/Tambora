// What a shadow request adds to the film once its visibility V is known: pt_shadow.comp, and pt_shade.comp in loop mode (rtDeep), which traces
// the shadow rays of its paths itself. Include after lib/path.glsl and lib/lights.glsl.
#ifndef TB_SHADOW_FILM_GLSL
#define TB_SHADOW_FILM_GLSL
void shadowFilm(ShadowReq r, vec3 V) {
    if (maxc(V) <= 0.0) return;
    uint cat = r.cat & 7u, route = r.cat >> 14 & 3u; if (cat == CAT_AO) { filmAdd(r.pixel, FS_AO, vec4(r.L * V, 0)); return; }
    bool indirect = (r.cat & 8u) != 0u; vec3 L = clampContribution(r.L * V, indirect); filmBeauty(r.pixel, route, vec4(L, 0)); if (F.lightGroupCount > 0u && route == 0u) filmGroup(r.pixel, lightGroupOf(r.light & 0x7fffffffu), L);
    if (F.shineSlot != NONE && route == 0u && cat != CAT_VOLUME && cat != CAT_TRANS) { if (!indirect) { float k = maxc(r.L * V) > 0.0 ? maxc(L) / maxc(r.L * V) : 1.0; filmShine(r.pixel, max(L - r.Ldiff * V * k, vec3(0))); } else if (cat == CAT_GLOSSY) filmShine(r.pixel, L); }
    if (F.filmPasses != 0u && route == 0u) {
        if (indirect) filmAdd(r.pixel, cat == CAT_GLOSSY ? FS_GLOSS_IND : cat == CAT_TRANS ? FS_TRANS_IND : cat == CAT_VOLUME ? FS_VOL_IND : FS_DIFF_IND, vec4(L, 0));
        else if (cat == CAT_VOLUME) filmAdd(r.pixel, FS_VOL_DIR, vec4(L, 0));
        else { float k = maxc(r.L * V) > 0.0 ? maxc(L) / maxc(r.L * V) : 1.0; vec3 d = r.Ldiff * V * k; filmAdd(r.pixel, FS_DIFF_DIR, vec4(d, 0)); filmAdd(r.pixel, cat == CAT_TRANS ? FS_TRANS_DIR : FS_GLOSS_DIR, vec4(max(L - d, vec3(0)), 0)); }
    }
}
#endif
