// Attributes that differ per instance (Attribute node, types Object and Instancer). Meshes stay shared; the shader finds the row by instance index.
#include "scene/scene.h"
#include <cstring>
namespace tb {
uint32_t fnv1a(const char* s); // scene.cpp

// Layout: name hashes, padded to 16 bytes, then rows of `names` vec4
void Scene::setInstanceAttributes(const char* const* names, uint32_t nn, const float* v, uint32_t n) {
    if (nn > 64) throw Error(Err::BadArgument, "more than 64 instance attributes");
    if (nn && n && !v) throw Error(Err::BadArgument, "instance attributes without values");
    const size_t head = (nn + 3) / 4 * 4, words = 4ull * nn * n; std::vector<uint32_t> d(nn ? head + words : 0);
    for (uint32_t i = 0; i < nn; i++) d[i] = fnv1a(names[i]);
    if (words) std::memcpy(d.data() + head, v, words * 4);
    attrData_ = std::move(d); attrCols_ = nn; attrRows_ = n; attrDirty_ = true; version++;
}
void Scene::commitInstanceAttributes() {
    if (attrCols_) replace(bInstAttr_, attrData_.data(), attrData_.size() * 4, "instance attributes");
    lightDirty_ = true; attrDirty_ = false; attrData_ = {}; // emission may depend on them
}
} // namespace tb
