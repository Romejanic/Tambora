#include "scene/meshread.h"
#include "core/gpu.h"
#include <algorithm>
#include <array>
#include <atomic>
#include <cfloat>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <cstring>
#include <memory>
#include <vector>
typedef unsigned int uint;
#define LIKELY(x) (x)
#define UNLIKELY(x) (x)
#define WITH_TBB // tbb/parallel_for.h beside it is ours
#include "mikktspace.hh"
#undef WITH_TBB
#undef LIKELY
#undef UNLIKELY

namespace tb {
namespace {
struct V3 { float x = 0, y = 0, z = 0; };
inline V3 operator-(V3 a, V3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline V3 operator+(V3 a, V3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline V3 operator*(V3 a, float f) { return {a.x * f, a.y * f, a.z * f}; }
inline float dot(V3 a, V3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline V3 cross(V3 a, V3 b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
inline V3 unit(V3 v) { const float l = dot(v, v); if (!(l > 1e-35f)) return {}; const float s = std::sqrt(l); return {v.x / s, v.y / s, v.z / s}; } // Blender's: tiny ones become zero
inline V3 unitOr(V3 v) { return v * (1.f / std::max(std::sqrt(dot(v, v)), 1e-20f)); }
inline float angle(float x) { // Blender's safe_acos_approx
    const float f = std::fabs(x), m = f < 1.f ? 1.f - (1.f - f) : 1.f, a = std::sqrt(1.f - m) * (1.5707963267f + m * (-0.213300989f + m * (0.077980478f + m * -0.02164095f)));
    return x < 0.f ? 3.14159265358979f - a : a;
}

struct Clock { // TAMBORA_READ_TIMES=1: where the time goes, at exit
    static constexpr const char* names[7] = {"check", "triangles", "normals", "attributes", "tangents", "rest", "pointiness, extent"};
    double sum[7] = {}; bool on = std::getenv("TAMBORA_READ_TIMES") != nullptr;
    ~Clock() { if (on) for (int i = 0; i < 7; i++) std::printf("READ %-20s %.3f s\n", names[i], sum[i]); }
} clock_;
struct Lap { std::chrono::steady_clock::time_point t = std::chrono::steady_clock::now(); void operator()(int i) { const auto n = std::chrono::steady_clock::now(); clock_.sum[i] += std::chrono::duration<double>(n - t).count(); t = n; } };
struct ReadMesh {
    std::vector<std::unique_ptr<RawVec<float>>> floats; std::vector<std::unique_ptr<RawVec<uint32_t>>> ints; std::vector<tbReadArray> attributes, tangents;
    RawVec<float>& f(size_t n) { floats.push_back(std::make_unique<RawVec<float>>(n)); return *floats.back(); }
    RawVec<uint32_t>& u(size_t n) { ints.push_back(std::make_unique<RawVec<uint32_t>>(n)); return *ints.back(); }
};

struct Work {
    uint32_t nv = 0, nf = 0, nc = 0; const V3* pos = nullptr; const int32_t *cv = nullptr, *faces = nullptr; bool ngons = false;
    uint32_t first(uint32_t f) const { return (uint32_t)faces[f]; }
    uint32_t tri(uint32_t f) const { return first(f) - 2 * f; }
    template <class F> void each(const F& f, size_t grain = 4096) const { parallel(nf, [&](size_t a, size_t b) { for (uint32_t i = (uint32_t)a; i < b; i++) f(i, first(i), first(i + 1)); }, grain); }
};
// f(v0, v1) on several threads: each goes through the whole mesh and does what concerns its own vertices, so that sums always run in the order of the faces
template <class F> void byVertex(const Work& w, const F& f) { const size_t k = std::clamp<size_t>(w.nc / 65536, 1, 16); parallel(k, [&](size_t a, size_t b) { for (size_t i = a; i < b; i++) f((uint32_t)((uint64_t)w.nv * i / k), (uint32_t)((uint64_t)w.nv * (i + 1) / k)); }, 1); }

void faceNormals(const Work& w, RawVec<V3>& out) {
    out.resize(w.nf);
    w.each([&](uint32_t f, uint32_t a, uint32_t b) {
        V3 n, p = w.pos[w.cv[b - 1]]; for (uint32_t c = a; c < b; c++) { const V3 q = w.pos[w.cv[c]]; n.x += (p.y - q.y) * (p.z + q.z); n.y += (p.z - q.z) * (p.x + q.x); n.z += (p.x - q.x) * (p.y + q.y); p = q; }
        const float l = dot(n, n); out[f] = l > 1e-35f ? n * (1.f / std::sqrt(l)) : V3{0, 0, 1};
    });
}
void vertexNormals(const Work& w, const RawVec<V3>& face, RawVec<V3>& out) {
    out.resize(w.nv);
    byVertex(w, [&](uint32_t v0, uint32_t v1) {
        std::vector<uint8_t> used(v1 - v0, 0); std::fill(out.begin() + v0, out.begin() + v1, V3{});
        for (uint32_t f = 0; f < w.nf; f++) {
            const uint32_t a = w.first(f), b = w.first(f + 1);
            for (uint32_t c = a; c < b; c++) {
                const uint32_t v = (uint32_t)w.cv[c]; if (v - v0 >= v1 - v0) continue;
                const V3 p = w.pos[v], d0 = unit(w.pos[w.cv[c == a ? b - 1 : c - 1]] - p), d1 = unit(w.pos[w.cv[c + 1 == b ? a : c + 1]] - p); out[v] = out[v] + face[f] * angle(dot(d0, d1)); used[v - v0] = 1;
            }
        }
        for (uint32_t v = v0; v < v1; v++) out[v] = unit(used[v - v0] ? out[v] : w.pos[v]);
    });
}
// Around every vertex the corners between two sharp edges have one normal. sharp(c): the edge from corner c to the next one
template <class S> void cornerNormals(const Work& w, const RawVec<V3>& face, const uint8_t* flat, const S& sharp, RawVec<V3>& out) {
    out.resize(w.nc);
    byVertex(w, [&](uint32_t v0, uint32_t v1) {
        struct At { uint32_t c, f; }; struct Info { uint32_t c, f; uint32_t prev, next; }; // prev, next: places in `other`
        struct Edge { int32_t a = -1, b = -1; uint8_t state = 0, towards = 0; };           // 0 not met, 1 one corner, 2 two corners, 3 sharp
        std::vector<uint32_t> start(v1 - v0 + 1, 0); for (uint32_t c = 0; c < w.nc; c++) if (const uint32_t v = (uint32_t)w.cv[c] - v0; v < v1 - v0) start[v + 1]++;
        for (size_t i = 1; i < start.size(); i++) start[i] += start[i - 1];
        std::vector<At> at(start.back()); { std::vector<uint32_t> k(start.begin(), start.end() - 1); for (uint32_t f = 0; f < w.nf; f++) for (uint32_t c = w.first(f), e = w.first(f + 1); c < e; c++) if (const uint32_t v = (uint32_t)w.cv[c] - v0; v < v1 - v0) at[k[v]++] = {c, f}; }
        std::vector<Info> info; std::vector<int32_t> other; std::vector<Edge> edge; std::vector<V3> dir; std::vector<uint8_t> seen; std::vector<uint32_t> fan; std::vector<std::pair<int32_t, uint32_t>> ends;
        for (uint32_t v = v0; v < v1; v++) {
            const uint32_t n = start[v - v0 + 1] - start[v - v0]; if (!n) continue;
            const At* t = at.data() + start[v - v0]; const V3 p = w.pos[v]; info.clear(); other.clear(); ends.clear();
            if (n > 32) for (uint32_t i = 0; i < n; i++) { const uint32_t a = w.first(t[i].f), b = w.first(t[i].f + 1), c = t[i].c; ends.push_back({w.cv[c == a ? b - 1 : c - 1], 0}); ends.push_back({w.cv[c + 1 == b ? a : c + 1], 0}); } // many faces: looked up in order
            if (n > 32) { std::sort(ends.begin(), ends.end()); ends.erase(std::unique(ends.begin(), ends.end()), ends.end()); for (auto& e : ends) other.push_back(e.first); }
            const auto place = [&](int32_t o) {
                if (n > 32) return (uint32_t)(std::lower_bound(other.begin(), other.end(), o) - other.begin());
                for (uint32_t i = 0; i < other.size(); i++) if (other[i] == o) return i;
                other.push_back(o); return (uint32_t)other.size() - 1;
            };
            for (uint32_t i = 0; i < n; i++) { const uint32_t a = w.first(t[i].f), b = w.first(t[i].f + 1), c = t[i].c, q = place(w.cv[c == a ? b - 1 : c - 1]), r = place(w.cv[c + 1 == b ? a : c + 1]); info.push_back({c, t[i].f, q, r}); }
            edge.assign(other.size(), {}); dir.clear(); for (const int32_t o : other) dir.push_back(unit(w.pos[o] - p));
            for (uint32_t i = 0; i < n; i++) {
                const Info& q = info[i]; if (flat && flat[q.f]) { edge[q.prev].state = edge[q.next].state = 3; continue; }
                const auto add = [&](uint32_t e, uint32_t c, bool towards) {
                    Edge& x = edge[e];
                    if (x.state == 0) { if (sharp(c)) x.state = 3; else { x.state = 1; x.a = (int32_t)i; x.towards = towards; } }
                    else if (x.state == 1 && x.towards != towards) { x.state = 2; x.b = (int32_t)i; }
                    else x.state = 3;
                };
                add(q.prev, q.c == w.first(q.f) ? w.first(q.f + 1) - 1 : q.c - 1, true); add(q.next, q.c, false);
            }
            seen.assign(n, 0);
            for (uint32_t s = 0; s < n; s++) {
                if (seen[s]) continue;
                fan.assign(1, s); bool round = false; const auto over = [&](uint32_t e, uint32_t i) { return (uint32_t)(edge[e].a == (int32_t)i ? edge[e].b : edge[e].a); };
                for (uint32_t i = s, e = info[i].next; edge[e].state == 2;) { i = over(e, i); if (i == s) { round = true; break; } fan.push_back(i); e = info[i].next; }
                std::reverse(fan.begin(), fan.end());
                if (round) std::rotate(fan.begin(), std::min_element(fan.begin(), fan.end()), fan.end()); // the smallest corner first
                else for (uint32_t i = s, e = info[i].prev; edge[e].state == 2;) { i = over(e, i); fan.push_back(i); e = info[i].prev; }
                V3 sum; if (fan.size() == 1) sum = face[info[s].f]; else { for (const uint32_t i : fan) sum = sum + face[info[i].f] * angle(dot(dir[info[i].prev], dir[info[i].next])); sum = unit(sum); }
                for (const uint32_t i : fan) { out[info[i].c] = sum; seen[i] = 1; }
            }
        }
    });
}

struct TangentMesh { // what mikktspace asks for
    const Work& w; const V3 *face, *vert, *corner; const float* uv; float* out;
    uint GetNumFaces() const { return w.nf; }
    uint GetNumVerticesOfFace(uint f) const { return w.first(f + 1) - w.first(f); }
    mikk::float3 GetPosition(uint f, uint i) const { return mikk::float3(&w.pos[w.cv[w.first(f) + i]].x); }
    mikk::float3 GetTexCoord(uint f, uint i) const { const float* p = uv + 2 * (size_t)(w.first(f) + i); return {p[0], p[1], 1.f}; }
    mikk::float3 GetNormal(uint f, uint i) const { const uint c = w.first(f) + i; return mikk::float3(&(corner ? corner[c] : vert ? vert[w.cv[c]] : face[f]).x); }
    void SetTangentSpace(uint f, uint i, mikk::float3 t, bool same) { float* p = out + 4 * (size_t)(w.first(f) + i); p[0] = t.x; p[1] = t.y; p[2] = t.z; p[3] = same ? 1.f : -1.f; }
    bool has_uv() const { return true; }
};
// Meshes with larger faces have no tangents in Blender. Angle weighted ones, shared by the corners of triangles with the same vertex, UV, normal and handedness (the rules of mikktspace without its order)
void smoothTangents(const Work& w, uint32_t nt, const int32_t* tl, const uint32_t* idx, const float* uv, const float* normals, float* out) {
    struct Key { float u, v; int32_t n[3], s; bool operator==(const Key&) const = default; }; const size_t n = 3 * (size_t)nt; RawVec<Key> key(n); RawVec<V3> part(n);
    parallel(nt, [&](size_t a, size_t b) {
        for (size_t t = a; t < b; t++) {
            V3 p[3]; float st[3][2]; for (int k = 0; k < 3; k++) { p[k] = w.pos[idx[3 * t + k]]; const float* q = uv + 2 * (size_t)tl[3 * t + k]; st[k][0] = q[0]; st[k][1] = q[1]; }
            const V3 e1 = p[1] - p[0], e2 = p[2] - p[0]; const float x1 = st[1][0] - st[0][0], y1 = st[1][1] - st[0][1], x2 = st[2][0] - st[0][0], y2 = st[2][1] - st[0][1], sg = x1 * y2 - x2 * y1 < 0 ? -1.f : 1.f;
            const V3 T = unitOr((e1 * y2 - e2 * y1) * sg), fn = unitOr(cross(e1, e2));
            for (int k = 0; k < 3; k++) {
                const size_t c = 3 * t + k; const V3 N = normals ? V3{normals[3 * c], normals[3 * c + 1], normals[3 * c + 2]} : fn;
                const float ang = std::acos(std::clamp(dot(unitOr(p[(k + 1) % 3] - p[k]), unitOr(p[(k + 2) % 3] - p[k])), -1.f, 1.f)); part[c] = unitOr(T - N * dot(T, N)) * ang;
                key[c] = {st[k][0], st[k][1], {(int32_t)std::nearbyint(N.x * 4096), (int32_t)std::nearbyint(N.y * 4096), (int32_t)std::nearbyint(N.z * 4096)}, (int32_t)sg};
            }
        }
    }, 4096);
    const size_t k = std::clamp<size_t>(n / 65536, 1, 16);
    parallel(k, [&](size_t i0, size_t i1) { for (size_t i = i0; i < i1; i++) {
        const uint32_t v0 = (uint32_t)((uint64_t)w.nv * i / k), v1 = (uint32_t)((uint64_t)w.nv * (i + 1) / k); std::vector<uint32_t> start(v1 - v0 + 1, 0);
        for (size_t c = 0; c < n; c++) if (idx[c] - v0 < v1 - v0) start[idx[c] - v0 + 1]++;
        for (size_t j = 1; j < start.size(); j++) start[j] += start[j - 1];
        std::vector<uint32_t> of(start.back()), next(start.begin(), start.end() - 1); for (size_t c = 0; c < n; c++) if (idx[c] - v0 < v1 - v0) of[next[idx[c] - v0]++] = (uint32_t)c;
        struct Sum { uint32_t c; double x, y, z; }; std::vector<Sum> sums; std::vector<uint32_t> in;
        const auto less = [&](uint32_t a, uint32_t b) { const int r = std::memcmp(&key[a], &key[b], sizeof(Key)); return r ? r < 0 : a < b; };
        for (uint32_t v = 0; v < v1 - v0; v++) {
            uint32_t *a = of.data() + start[v], *b = of.data() + start[v + 1]; const bool many = b - a > 64; if (many) std::sort(a, b, less); // many corners: equal ones side by side
            sums.clear(); in.clear();
            for (uint32_t* p = a; p < b; p++) {
                size_t j = many && !sums.empty() ? sums.size() - 1 : 0; while (j < sums.size() && !(key[sums[j].c] == key[*p])) j++;
                if (j == sums.size()) sums.push_back({*p, 0, 0, 0});
                sums[j].x += part[*p].x; sums[j].y += part[*p].y; sums[j].z += part[*p].z; in.push_back((uint32_t)j);
            }
            for (uint32_t* p = a; p < b; p++) { const Sum& s = sums[in[p - a]]; const double l = 1 / std::max(std::sqrt(s.x * s.x + s.y * s.y + s.z * s.z), 1e-20); float* o = out + 4 * (size_t)*p; o[0] = (float)(s.x * l); o[1] = (float)(s.y * l); o[2] = (float)(s.z * l); o[3] = (float)key[*p].s; }
        }
    } }, 1);
}

float linear(float byte) { static const std::vector<float> table = [] { std::vector<float> t(256); for (int i = 0; i < 256; i++) { const float c = (float)i * (1.f / 255.f); t[i] = c < 0.04045f ? c * (1.f / 12.92f) : std::pow((c + 0.055f) * (1.f / 1.055f), 2.4f); } return t; }(); return table[(int)std::clamp(byte, 0.f, 255.f)]; }
float islandNumber(uint32_t x) { // Cycles' hash_uint_to_float
    const auto rot = [](uint32_t v, int k) { return (v << k) | (v >> (32 - k)); }; uint32_t a = 0xdeadbeefu + (1u << 2) + 13u, b = a, c = a; a += x;
    c ^= b; c -= rot(b, 14); a ^= c; a -= rot(c, 11); b ^= a; b -= rot(a, 25); c ^= b; c -= rot(b, 16); a ^= c; a -= rot(c, 4); b ^= a; b -= rot(a, 14); c ^= b; c -= rot(b, 24); return (float)(c * (1.0 / 0xffffffffu));
}
[[noreturn]] void bad(const char* what) { throw Error(Err::BadArgument, what); }
void require(tbResult r) { if (r) throw Error((Err)r, tbLastError()); }
}

void freeMesh(void* handle) { delete (ReadMesh*)handle; }

void readMesh(const tbReadMeshDesc& d, tbReadMeshOut& out) {
    static std::atomic<uint32_t> readers{0}; struct Share { uint32_t was = threadLimit; Share() { threadLimit = std::clamp(32u / ++readers, 2u, 32u); } ~Share() { readers--; threadLimit = was; } } share; // several meshes at once: fewer threads for each
    { const uint32_t s = out.structSize; std::memset((void*)&out, 0, sizeof out); out.structSize = s; }
    Lap lap;
    if (!d.vertCount || !d.faceCount || !d.positions || !d.faces || !d.cornerVerts) bad("a mesh without faces");
    if ((d.edgeCount && !d.edges) || (d.attributeCount && !d.attributes) || (d.sharpEdges && !d.cornerEdges)) bad("null pointer");
    if (d.faces[0] != 0 || (uint32_t)d.faces[d.faceCount] != d.cornerCount) bad("the faces do not cover the corners");
    std::atomic<uint32_t> wrong{0}, large{0};
    parallel(d.faceCount, [&](size_t a, size_t b) { uint32_t w = 0, l = 0; for (size_t f = a; f < b; f++) { const int64_t n = (int64_t)d.faces[f + 1] - d.faces[f]; w |= n < 3; l |= n > 4; } if (w) wrong |= 1; if (l) large |= 1; }, 1 << 16);
    parallel(d.cornerCount, [&](size_t a, size_t b) { uint32_t w = 0; for (size_t c = a; c < b; c++) w |= ((uint32_t)d.cornerVerts[c] >= d.vertCount) | (d.cornerEdges && (uint32_t)d.cornerEdges[c] >= d.edgeCount); if (w) wrong |= 1; }, 1 << 16);
    if (wrong) bad("the mesh is not valid");
    lap(0);
    auto own = std::make_unique<ReadMesh>(); Work w; const V3* rest = nullptr; RawVec<V3> restCoarse;
    if (d.rest) {
        restCoarse.resize(d.vertCount); const float *l = d.restLoc, *s = d.restSize;
        parallel(d.vertCount, [&](size_t a, size_t b) { for (size_t v = a; v < b; v++) restCoarse[v] = {l[0] + d.rest[3 * v] * s[0], l[1] + d.rest[3 * v + 1] * s[1], l[2] + d.rest[3 * v + 2] * s[2]}; }, 1 << 16);
        rest = restCoarse.data();
    }
    if (large && !d.triCorners) bad("faces with more than four corners need their triangles");
    auto& p = own->f(3 * (size_t)d.vertCount); copyBig(p.data(), d.positions, p.size() * 4); w.nv = d.vertCount; w.nf = d.faceCount; w.nc = d.cornerCount; w.pos = (const V3*)p.data(); w.cv = d.cornerVerts; w.faces = d.faces; w.ngons = large;
    lap(0);
    if ((uint64_t)w.nc * 3 > 0xfffffff0u) bad("the mesh is too large");
    const uint32_t nt = w.nc - 2 * w.nf; const size_t ni = 3 * (size_t)nt; RawVec<int32_t> tl(ni); auto& idx = own->u(ni); std::atomic<uint32_t> outside{0};
    w.each([&](uint32_t f, uint32_t a, uint32_t b) {
        int32_t* t = tl.data() + 3 * (size_t)w.tri(f); const int32_t c = (int32_t)a; const uint32_t n = b - a;
        if (n == 3) { t[0] = c; t[1] = c + 1; t[2] = c + 2; }
        else if (n == 4) {
            const V3 p = w.pos[w.cv[a]], q = w.pos[w.cv[a + 1]] - p, r = w.pos[w.cv[a + 2]] - p, s = w.pos[w.cv[a + 3]] - p; const bool flip = dot(cross(q, r), cross(s, r)) > 0; // the other diagonal where this one lies outside of the face
            t[0] = c; t[1] = c + 1; t[2] = flip ? c + 3 : c + 2; t[3] = flip ? c + 1 : c; t[4] = c + 2; t[5] = c + 3;
        } else for (uint32_t i = 0; i < 3 * (n - 2); i++) { const int32_t x = d.triCorners[3 * (size_t)w.tri(f) + i]; if ((uint32_t)x >= w.nc) { outside = 1; t[i] = 0; } else t[i] = x; }
        for (uint32_t i = 0; i < 3 * (n - 2); i++) idx[3 * (size_t)w.tri(f) + i] = (uint32_t)w.cv[t[i]];
    });
    if (outside) bad("triangles outside of the mesh");

    lap(1);
    // Normals
    const uint8_t *flatFace = (const uint8_t*)d.sharpFaces, *sharpEdge = (const uint8_t*)d.sharpEdges;
    bool someFlat = false, allFlat = flatFace != nullptr, someEdge = false, allEdge = sharpEdge != nullptr;
    if (flatFace) for (uint32_t f = 0; f < d.faceCount; f++) { someFlat |= flatFace[f] != 0; allFlat &= flatFace[f] != 0; }
    if (sharpEdge) for (uint32_t e = 0; e < d.edgeCount; e++) { someEdge |= sharpEdge[e] != 0; allEdge &= sharpEdge[e] != 0; }
    RawVec<V3> faceN, vertN, cornerN; const V3 *vn = nullptr, *cn = (const V3*)d.cornerNormals; bool tangents = false; for (uint32_t i = 0; i < d.attributeCount; i++) tangents |= (d.attributes[i].flags & 3) == 3;
    const bool flat = (d.flags & 1) || (!cn && (allFlat || allEdge)); if (!cn || (d.flags & 2)) faceNormals(w, faceN);
    if (!flat && !cn) {
        if (someFlat || someEdge) {
            cornerNormals(w, faceN, someFlat ? flatFace : nullptr, [&](uint32_t c) { return someEdge && sharpEdge[d.cornerEdges[c]]; }, cornerN); cn = cornerN.data();
        } else { vertexNormals(w, faceN, vertN); vn = vertN.data(); }
    }
    const float* triN = nullptr;
    if (!flat) { auto& n = own->f(3 * ni); V3* o = (V3*)n.data(); parallel(ni, [&](size_t a, size_t b) { for (size_t i = a; i < b; i++) o[i] = cn ? cn[tl[i]] : vn[idx[i]]; }, 1 << 14); triN = n.data(); }

    lap(2);
    // Material and flat shading per triangle
    bool other = false; if (d.materials) for (uint32_t f = 0; f < d.faceCount && !other; f++) other = d.materials[f] != 0;
    const bool mark = !flat && someFlat;
    if (other || mark) {
        auto& m = own->u(nt); std::atomic<uint32_t> any{0};
        w.each([&](uint32_t f, uint32_t a, uint32_t b) {
            uint32_t v = other ? (uint32_t)std::max(d.materials[f], 0) : 0u; bool fl = mark && flatFace[f];
            if (fl && d.cornerNormals) { V3 n; for (uint32_t c = a; c < b; c++) n = n + cn[c]; n = unit(n); for (uint32_t c = a; c < b; c++) { const V3 e = cn[c] - n; fl &= !(std::max({std::fabs(e.x), std::fabs(e.y), std::fabs(e.z)}) > 2e-3f); } } // custom normals win over the flag
            if (fl) { v |= 1u << 31; if (!any.load(std::memory_order_relaxed)) any = 1; }
            std::fill_n(m.data() + w.tri(f), b - a - 2, v);
        });
        if (other || any) out.triMaterial = m.data();
    }

    // Attributes
    own->attributes.assign(d.attributeCount, {}); own->tangents.assign(d.attributeCount, {});
    for (uint32_t i = 0; i < d.attributeCount; i++) {
        const tbReadAttribute& a = d.attributes[i]; if (!a.data || a.type > 9 || a.domain > 2) bad("an attribute of an unknown kind");
        const uint32_t k = a.type < 4 ? a.type + 1 : a.type == 7 ? 4 : a.type > 7 ? 2 : 1, n = a.domain == 0 ? d.vertCount : a.domain == 1 ? d.cornerCount : d.faceCount, one = a.flags & 4; const float* v = (const float*)a.data; RawVec<float> made;
        if (a.type > 3 || one) {
            made.resize((size_t)n * k); const auto fill = [&](const auto* p) { parallel(n, [&](size_t s, size_t e) { for (size_t j = s; j < e; j++) for (uint32_t c = 0; c < k; c++) made[j * k + c] = (float)p[(one ? 0 : j * k) + c]; }, 1 << 15); };
            switch (a.type) { case 4: case 8: fill((const int32_t*)a.data); break; case 5: fill((const int8_t*)a.data); break; case 6: fill((const uint8_t*)a.data); break; case 7: fill((const uint8_t*)a.data); break; case 9: fill((const int16_t*)a.data); break; default: fill((const float*)a.data); }
            v = made.data();
        }
        const bool colour = a.type == 7; const size_t rows = a.domain == 0 ? w.nv : a.domain == 1 ? ni : nt; auto& o = own->f(rows * k); const auto put = [&](size_t to, size_t from) { float* q = o.data() + to * k; const float* p = v + from * k; if (colour) { for (int c = 0; c < 3; c++) q[c] = linear(p[c]); q[3] = p[3] * (1.f / 255.f); } else for (uint32_t c = 0; c < k; c++) q[c] = p[c]; };
        if (a.domain == 0) parallel(rows, [&](size_t s, size_t e) { for (size_t j = s; j < e; j++) put(j, j); }, 1 << 15);
        else if (a.domain == 1) parallel(rows, [&](size_t s, size_t e) { for (size_t j = s; j < e; j++) put(j, (size_t)tl[j]); }, 1 << 14);
        else w.each([&](uint32_t f, uint32_t s, uint32_t e) { for (uint32_t t = w.tri(f); t < w.tri(f) + (e - s - 2); t++) put(t, f); });
        own->attributes[i] = {o.data(), rows, k, a.domain};
        lap(3);
        if ((a.flags & 3) != 3 || a.domain != 1 || k != 2) continue;
        auto& t = own->f(4 * ni); own->tangents[i] = {t.data(), ni, 4, 1};
        if (w.ngons) { smoothTangents(w, nt, tl.data(), idx.data(), v, triN, t.data()); lap(4); continue; }
        if (faceN.empty()) faceNormals(w, faceN);
        RawVec<float> c(4 * (size_t)w.nc); TangentMesh m{w, faceN.data(), flat ? nullptr : vn, flat ? nullptr : cn, v, c.data()}; mikk::Mikktspace<TangentMesh>(m).genTangSpace();
        parallel(ni, [&](size_t s, size_t e) { for (size_t j = s; j < e; j++) std::memcpy(t.data() + 4 * j, c.data() + 4 * (size_t)tl[j], 16); }, 1 << 14);
    }

    lap(4);
    // The undeformed shape, where it is another one
    if (rest) {
        std::atomic<uint32_t> invalid{0}, differs{0}; RawVec<float>* r = &own->f(3 * (size_t)w.nv); V3* o = (V3*)r->data(); const auto fin = [](V3 p) { return std::isfinite(p.x) && std::isfinite(p.y) && std::isfinite(p.z); };
        parallel(w.nv, [&](size_t a, size_t b) {
            uint32_t bad = 0, off = 0; const auto far = [](float u, float p) { return !(std::fabs(u - p) <= 1e-6f + 1e-5f * std::fabs(p)); };
            for (size_t v = a; v < b; v++) { const V3 p = w.pos[v]; V3 u = rest[v]; if (!fin(u)) { bad = 1; u = {std::isfinite(p.x) ? p.x : 0, std::isfinite(p.y) ? p.y : 0, std::isfinite(p.z) ? p.z : 0}; } o[v] = u; off |= far(u.x, p.x) | far(u.y, p.y) | far(u.z, p.z); }
            if (bad) invalid = 1; if (off) differs = 1;
        }, 1 << 15);
        if (invalid) out.flags |= 4;
        if (differs) out.rest = r->data();
    }
    lap(5);
    if (d.flags & 2) {
        if (vertN.empty()) { if (d.cornerNormals) bad("pointiness with custom normals"); vertexNormals(w, faceN, vertN); }
        auto& o = own->f(w.nv); require(tbMeshPointiness(&w.pos->x, &vertN[0].x, w.nv, d.edges, d.edgeCount, o.data())); out.pointiness = o.data();
    }
    if (d.flags & 4) { std::vector<uint32_t> root(w.nv); require(tbMeshIslands(d.edges, d.edgeCount, w.nv, root.data())); auto& o = own->f(nt); parallel(nt, [&](size_t a, size_t b) { for (size_t t = a; t < b; t++) o[t] = islandNumber(root[idx[3 * t]]); }, 1 << 15); out.island = o.data(); }

    // Extent, and numbers that are none
    { const size_t k = std::clamp<size_t>(w.nv / 65536, 1, 16); std::vector<std::array<float, 7>> part(k); const float big = FLT_MAX;
      parallel(k, [&](size_t a, size_t b) { for (size_t i = a; i < b; i++) { std::array<float, 7> r = {big, big, big, -big, -big, -big, 0}; float s = 0; for (size_t v = (uint64_t)w.nv * i / k; v < (uint64_t)w.nv * (i + 1) / k; v++) { const float* p = &w.pos[v].x; for (int c = 0; c < 3; c++) { r[c] = std::min(r[c], p[c]); r[3 + c] = std::max(r[3 + c], p[c]); s += p[c] * 0.f; } } r[6] = s; part[i] = r; } }, 1);
      float s = 0; for (int c = 0; c < 3; c++) { out.lo[c] = big; out.hi[c] = -big; for (const auto& r : part) { out.lo[c] = std::min(out.lo[c], r[c]); out.hi[c] = std::max(out.hi[c], r[3 + c]); s += r[6]; } } if (!(s == 0.f)) out.flags |= 1; }
    if (triN) { std::atomic<uint32_t> odd{0}; parallel(3 * ni, [&](size_t a, size_t b) { float s = 0; for (size_t i = a; i < b; i++) s += triN[i] * 0.f; if (!(s == 0.f)) odd = 1; }, 1 << 17); if (odd) out.flags |= 2; }
    lap(6);
    out.vertCount = w.nv; out.triCount = nt; out.positions = &w.pos->x; out.indices = idx.data(); out.normals = triN; out.attributes = own->attributes.data(); out.tangents = own->tangents.data(); out.handle = own.release();
}
}
