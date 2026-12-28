// Adaptive subdivision: every edge gets a segment count from its own length, edge points are made once per edge and shared,
// so neighbours with different rates cannot crack. Surface between the vertices: PN triangles (Vlachos et al. 2001), straight across sharp edges.
#include "dicing.h"
#include "scene.h"
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstring>
#include <map>
#include <thread>
namespace tb {
namespace {
struct V { double x = 0, y = 0, z = 0; };
V operator+(V a, V b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
V operator-(V a, V b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
V operator*(V a, double s) { return {a.x * s, a.y * s, a.z * s}; }
double dot(V a, V b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
V at(const float* p, uint32_t i) { return {p[3ull * i], p[3ull * i + 1], p[3ull * i + 2]}; }
V xf(const float* m, V p) { return {m[0] * p.x + m[1] * p.y + m[2] * p.z + m[3], m[4] * p.x + m[5] * p.y + m[6] * p.z + m[7], m[8] * p.x + m[9] * p.y + m[10] * p.z + m[11]}; }
void put(std::vector<float>& o, size_t i, V v) { o[3 * i] = (float)v.x; o[3 * i + 1] = (float)v.y; o[3 * i + 2] = (float)v.z; }

struct Edge { uint32_t a, b, n = 1, first = 0, corner = 0; bool sharp = true; }; // a < b ; corner: one triangle corner whose edge this is (normals of smooth edges)
// Points of one triangle pattern: kind 0..2 corner, 3..5 edge (index from corner k to k + 1), 6 inside
struct Pattern { struct P { uint8_t kind; uint32_t i; double w[3]; }; std::vector<P> p; std::vector<uint32_t> t; uint32_t inner = 0; };
Pattern make(const uint32_t n[3]) {
    Pattern r; for (int k = 0; k < 3; k++) { Pattern::P p{(uint8_t)k, 0, {}}; p.w[k] = 1; r.p.push_back(p); } uint32_t eb[3];
    for (int k = 0; k < 3; k++) { eb[k] = (uint32_t)r.p.size(); for (uint32_t i = 1; i < n[k]; i++) { Pattern::P p{(uint8_t)(3 + k), i, {}}; p.w[(k + 1) % 3] = double(i) / n[k]; p.w[k] = 1 - p.w[(k + 1) % 3]; r.p.push_back(p); } }
    auto outer = [&](int k, uint32_t i) { return i == 0 ? (uint32_t)k : i == n[k] ? (uint32_t)(k + 1) % 3 : eb[k] + i - 1; };
    const bool even = n[0] == n[1] && n[1] == n[2]; const uint32_t m = even ? n[0] : std::max(3u, (n[0] + n[1] + n[2] + 1) / 3), base = (uint32_t)r.p.size();
    // inside points (a, b, c) / m with a, b, c >= 1, rows of constant c
    std::vector<uint32_t> row(m + 1); for (uint32_t c = 1; c + 2 <= m; c++) { row[c] = (uint32_t)r.p.size(); for (uint32_t b = 1; b + c < m; b++) { Pattern::P p{6, r.inner++, {double(m - b - c) / m, double(b) / m, double(c) / m}}; r.p.push_back(p); } }
    auto in = [&](uint32_t b, uint32_t c) { return row[c] + b - 1; }; (void)base;
    if (even) { // regular grid
        auto id = [&](uint32_t b, uint32_t c) -> uint32_t { const uint32_t a = m - b - c; if (c == 0) return outer(0, b); if (a == 0) return outer(1, c); if (b == 0) return outer(2, m - c); return in(b, c); };
        for (uint32_t c = 0; c < m; c++) for (uint32_t b = 0; b + c < m; b++) { r.t.insert(r.t.end(), {id(b, c), id(b + 1, c), id(b, c + 1)}); if (b + c + 1 < m) r.t.insert(r.t.end(), {id(b + 1, c), id(b + 1, c + 1), id(b, c + 1)}); } return r;
    }
    const uint32_t M = m - 3; for (uint32_t c = 0; c < M; c++) for (uint32_t b = 0; b + c < M; b++) { r.t.insert(r.t.end(), {in(b + 1, c + 1), in(b + 2, c + 1), in(b + 1, c + 2)}); if (b + c + 1 < M) r.t.insert(r.t.end(), {in(b + 2, c + 1), in(b + 2, c + 2), in(b + 1, c + 2)}); }
    for (int k = 0; k < 3; k++) { // strip between the outer edge and the inner triangle
        auto inner = [&](uint32_t j) { return k == 0 ? in(1 + j, 1) : k == 1 ? in(1 + M - j, 1 + j) : in(1, 1 + M - j); };
        for (uint32_t i = 0, j = 0; i < n[k] || j < M;) if (j == M || (i < n[k] && uint64_t(2 * i + 1) * M <= uint64_t(2 * j + 1) * n[k])) { r.t.insert(r.t.end(), {outer(k, i), outer(k, i + 1), inner(j)}); i++; } else { r.t.insert(r.t.end(), {outer(k, i), inner(j + 1), inner(j)}); j++; }
    }
    return r;
}
uint64_t triangles(const uint32_t n[3]) { if (n[0] == n[1] && n[1] == n[2]) return uint64_t(n[0]) * n[0]; const uint64_t M = std::max(3u, (n[0] + n[1] + n[2] + 1) / 3) - 3; return M * M + 3 * M + n[0] + n[1] + n[2]; }
} // namespace

bool dice(const tbMeshDesc& d, Diced& o) {
    const tbDicing& q = *d.dicing; if (q.structSize != sizeof q || !(q.rate > 0)) throw Error(Err::BadArgument, "bad dicing settings"); const uint32_t nt = d.triCount, nv = d.vertCount;
    // edges
    std::vector<std::pair<uint64_t, uint32_t>> ek(size_t(nt) * 3); for (uint32_t c = 0; c < nt * 3; c++) { const uint32_t a = d.indices[c], b = d.indices[c - c % 3 + (c + 1) % 3]; ek[c] = {uint64_t(std::min(a, b)) << 32 | std::max(a, b), c}; } std::sort(ek.begin(), ek.end());
    std::vector<uint32_t> ce(ek.size()); std::vector<Edge> E; auto nrm = [&](uint32_t c) { return d.cornerNormals + 3ull * c; }; auto next = [](uint32_t c) { return c - c % 3 + (c + 1) % 3; };
    for (size_t i = 0; i < ek.size();) { // an edge is smooth when every triangle at it has the same two normals
        Edge e; e.a = uint32_t(ek[i].first >> 32); e.b = uint32_t(ek[i].first); e.corner = ek[i].second; e.sharp = !d.cornerNormals; auto ends = [&](uint32_t c) { const bool f = d.indices[c] == e.a; return std::pair{nrm(f ? c : next(c)), nrm(f ? next(c) : c)}; }; size_t j = i;
        for (; j < ek.size() && ek[j].first == ek[i].first; j++) { ce[ek[j].second] = (uint32_t)E.size(); if (!e.sharp && j > i) { auto [a0, b0] = ends(e.corner); auto [a1, b1] = ends(ek[j].second); for (int k = 0; k < 3; k++) e.sharp |= std::fabs(a0[k] - a1[k]) > 1e-4f || std::fabs(b0[k] - b1[k]) > 1e-4f; } }
        E.push_back(e); i = j;
    }
    // rates
    const double cap = std::min(1024.0, std::pow(2.0, std::min(q.maxSubdivisions, 10u))), fw = q.frustum[1] - q.frustum[0], fh = q.frustum[3] - q.frustum[2]; std::vector<float> want(E.size());
    parallel(E.size(), [&](size_t i0, size_t i1) { for (size_t i = i0; i < i1; i++) {
        V a = at(d.positions, E[i].a), b = at(d.positions, E[i].b); if (q.space == 1) { want[i] = float(std::sqrt(dot(b - a, b - a)) / q.rate); continue; }
        a = xf(q.worldToCamera, xf(q.matrix, a)); b = xf(q.worldToCamera, xf(q.matrix, b)); const V m = (a + b) * 0.5; const double z = std::max(-m.z, 1e-6), dist = std::sqrt(dot(m, m)); double px, out = 0; // px: size of a pixel there
        if (q.cameraType <= 1) { px = (q.cameraType == 1 ? fw : std::max(z, dist * 0.05) * fw) / q.width; const double s = q.cameraType == 1 ? 1 : z, u = (m.x / s - q.frustum[0]) / fw, v = (m.y / s - q.frustum[2]) / fh; out = std::max({0.0, -u, u - 1, -v, v - 1}); if (m.z > 0) out = 1; } else px = dist * 6.2831853 / q.width;
        want[i] = float(std::sqrt(dot(b - a, b - a)) / std::max(px * q.rate * (1 + (std::max(q.offscreenScale, 1.f) - 1) * std::min(out, 1.0)), 1e-12)); } });
    const uint64_t budget = q.maxTriangles ? q.maxTriangles : 16000000; double scale = 1; uint64_t total = 0;
    for (int it = 0; it < 8; it++) {
        for (size_t i = 0; i < E.size(); i++) { const double w = std::isfinite(want[i]) ? std::ceil(want[i] * scale - 1e-4) : 1; E[i].n = (uint32_t)std::clamp(w, 1.0, cap); }
        total = 0; for (uint32_t t = 0; t < nt; t++) { const uint32_t n[3] = {E[ce[3 * t]].n, E[ce[3 * t + 1]].n, E[ce[3 * t + 2]].n}; total += triangles(n); } if (total <= budget) break; scale *= std::sqrt(double(budget) / double(total)) * 0.98;
    }
    if (scale < 1) logf("adaptive subdivision: dicing rate reduced by %.2f to stay below %llu triangles", 1 / scale, (unsigned long long)budget); if (total == nt) return false;
    // numbering: old vertices, edge points, inside points
    std::map<std::array<uint32_t, 3>, Pattern> pats; std::vector<const Pattern*> pt(nt); std::vector<uint32_t> v0(nt); std::vector<uint64_t> t0(nt); uint64_t vs = nv, ts = 0;
    for (auto& e : E) { e.first = (uint32_t)vs; vs += e.n - 1; }
    for (uint32_t t = 0; t < nt; t++) { const std::array<uint32_t, 3> n = {E[ce[3 * t]].n, E[ce[3 * t + 1]].n, E[ce[3 * t + 2]].n}; auto i = pats.find(n); if (i == pats.end()) i = pats.emplace(n, make(n.data())).first; pt[t] = &i->second; v0[t] = (uint32_t)vs; t0[t] = ts; vs += pt[t]->inner; ts += pt[t]->t.size() / 3; }
    if (vs > 0xfffffff0ull || ts > 0x40000000ull) throw Error(Err::OutOfMemory, "adaptive subdivision makes too many triangles");
    o.pos.resize(vs * 3); std::memcpy(o.pos.data(), d.positions, nv * 12ull); if (d.positionsNext) { o.next.resize(vs * 3); std::memcpy(o.next.data(), d.positionsNext, nv * 12ull); } o.idx.resize(ts * 3); o.mat.resize(ts); if (d.cornerNormals) o.nrm.resize(ts * 9);
    o.attr.resize(d.attributeCount); for (uint32_t a = 0; a < d.attributeCount; a++) { const auto& s = d.attributes[a]; const size_t n = s.domain == 0 ? vs : s.domain == 1 ? ts * 3 : s.domain == 2 ? ts : 1; o.attr[a].resize(n * s.components); if (s.domain == 0) std::memcpy(o.attr[a].data(), s.data, 4ull * nv * s.components); if (s.domain == 3) std::memcpy(o.attr[a].data(), s.data, 4ull * s.components); }
    // control points at 1/3 from a and from b
    auto ctrl = [&](const Edge& e, V& ca, V& cb) { const V a = at(d.positions, e.a), b = at(d.positions, e.b); ca = (a * 2 + b) * (1.0 / 3); cb = (b * 2 + a) * (1.0 / 3); if (e.sharp) return; const bool f = d.indices[e.corner] == e.a; const V na = at(nrm(f ? e.corner : next(e.corner)), 0), nb = at(nrm(f ? next(e.corner) : e.corner), 0); ca = ca - na * (dot(b - a, na) / 3); cb = cb - nb * (dot(a - b, nb) / 3); };
    parallel(E.size(), [&](size_t i0, size_t i1) { for (size_t i = i0; i < i1; i++) { const Edge& e = E[i]; if (e.n < 2) continue; V ca, cb; ctrl(e, ca, cb); const V a = at(d.positions, e.a), b = at(d.positions, e.b);
        for (uint32_t k = 1; k < e.n; k++) { const double t = double(k) / e.n, s = 1 - t; const size_t v = e.first + k - 1; const V p = a * (s * s * s) + ca * (3 * s * s * t) + cb * (3 * s * t * t) + b * (t * t * t); put(o.pos, v, p); if (d.positionsNext) put(o.next, v, at(d.positionsNext, e.a) * s + at(d.positionsNext, e.b) * t + (p - a * s - b * t));
            for (uint32_t q = 0; q < d.attributeCount; q++) if (const auto& A = d.attributes[q]; A.domain == 0) for (uint32_t c = 0; c < A.components; c++) o.attr[q][v * A.components + c] = float(A.data[size_t(e.a) * A.components + c] * s + A.data[size_t(e.b) * A.components + c] * t); } } });
    parallel(nt, [&](size_t i0, size_t i1) { for (size_t t = i0; t < i1; t++) {
        const Pattern& P = *pt[t]; const uint32_t* ix = d.indices + 3 * t; const Edge* e[3]; V c[3][2], pos[3], sum, cor; for (int k = 0; k < 3; k++) { e[k] = &E[ce[3 * t + k]]; const bool f = ix[k] == e[k]->a; ctrl(*e[k], c[k][f ? 0 : 1], c[k][f ? 1 : 0]); pos[k] = at(d.positions, ix[k]); sum = sum + c[k][0] + c[k][1]; cor = cor + pos[k]; }
        const V mid = sum * (0.25) - cor * (1.0 / 6); // PN centre control point: E + (E - V) / 2
        auto global = [&](const Pattern::P& p) -> uint32_t { if (p.kind < 3) return ix[p.kind]; if (p.kind == 6) return v0[t] + p.i; const Edge& g = *e[p.kind - 3]; return g.first + (ix[p.kind - 3] == g.a ? p.i : g.n - p.i) - 1; };
        for (const auto& p : P.p) if (p.kind == 6) { const double u = p.w[0], v = p.w[1], w = p.w[2]; const V r = pos[0] * (u * u * u) + pos[1] * (v * v * v) + pos[2] * (w * w * w) + (c[0][0] * (u * u * v) + c[0][1] * (u * v * v) + c[1][0] * (v * v * w) + c[1][1] * (v * w * w) + c[2][0] * (w * w * u) + c[2][1] * (w * u * u)) * 3 + mid * (6 * u * v * w); const size_t id = v0[t] + p.i; put(o.pos, id, r);
            if (d.positionsNext) put(o.next, id, at(d.positionsNext, ix[0]) * u + at(d.positionsNext, ix[1]) * v + at(d.positionsNext, ix[2]) * w + (r - pos[0] * u - pos[1] * v - pos[2] * w));
            for (uint32_t q = 0; q < d.attributeCount; q++) if (const auto& A = d.attributes[q]; A.domain == 0) for (uint32_t k = 0; k < A.components; k++) o.attr[q][id * A.components + k] = float(A.data[size_t(ix[0]) * A.components + k] * u + A.data[size_t(ix[1]) * A.components + k] * v + A.data[size_t(ix[2]) * A.components + k] * w); }
        // values at corners ; edge points interpolate from the lower vertex, so both sides of a smooth edge get the same bits
        auto corner = [&](const Pattern::P& p, const float* src, uint32_t n, double* r) { const float* s[3] = {src + (3 * t) * n, src + (3 * t + 1) * n, src + (3 * t + 2) * n}; if (p.kind >= 3 && p.kind < 6) { const int k = p.kind - 3, l = (k + 1) % 3; const Edge& g = *e[k]; const bool f = ix[k] == g.a; const double x = double(f ? p.i : g.n - p.i) / g.n; for (uint32_t q = 0; q < n; q++) r[q] = double(s[f ? k : l][q]) * (1 - x) + double(s[f ? l : k][q]) * x; } else for (uint32_t q = 0; q < n; q++) r[q] = s[0][q] * p.w[0] + s[1][q] * p.w[1] + s[2][q] * p.w[2]; };
        for (size_t j = 0; j < P.t.size(); j++) { const auto& p = P.p[P.t[j]]; const size_t at_ = t0[t] * 3 + j; o.idx[at_] = global(p); double r[4]; if (j % 3 == 0) o.mat[at_ / 3] = d.triMaterial ? d.triMaterial[t] : 0;
            if (d.cornerNormals) { corner(p, d.cornerNormals, 3, r); const double l = std::sqrt(r[0] * r[0] + r[1] * r[1] + r[2] * r[2]); for (int k = 0; k < 3; k++) o.nrm[at_ * 3 + k] = l > 1e-12 ? float(r[k] / l) : d.cornerNormals[9 * t + k]; }
            for (uint32_t q = 0; q < d.attributeCount; q++) { const auto& A = d.attributes[q]; if (A.domain == 1) { corner(p, A.data, A.components, r); for (uint32_t k = 0; k < A.components; k++) o.attr[q][at_ * A.components + k] = (float)r[k]; } else if (A.domain == 2 && j % 3 == 0) for (uint32_t k = 0; k < A.components; k++) o.attr[q][at_ / 3 * A.components + k] = A.data[t * A.components + k]; } }
    } });
    o.attrs.assign(d.attributes, d.attributes + d.attributeCount); for (uint32_t a = 0; a < d.attributeCount; a++) o.attrs[a].data = o.attr[a].data();
    o.desc = d; o.desc.dicing = nullptr; o.desc.vertCount = (uint32_t)vs; o.desc.triCount = (uint32_t)ts; o.desc.positions = o.pos.data(); o.desc.positionsNext = d.positionsNext ? o.next.data() : nullptr; o.desc.indices = o.idx.data(); o.desc.cornerNormals = d.cornerNormals ? o.nrm.data() : nullptr; o.desc.triMaterial = o.mat.data(); o.desc.attributes = o.attrs.data(); return true;
}
} // namespace tb
