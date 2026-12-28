// What a scene hands over may hold numbers no one can draw: a driver divides by zero, a simulation blows up, an object is scaled to nothing. Nothing protects a graphics card
// from them: ray tracing structures may only hold matrices that can be inverted, and a broken number that ends up in an address reads memory that does not exist, for
// which the card waits until it is lost (docs/KNOWN_ISSUES.md, "hangs"). So they are taken out here, before anything is uploaded. tests/test_broken.py sends them all.
#include "scene.h"
#include <algorithm>
#include <cmath>
#include <cstring>
namespace tb {
using namespace gpu;
static bool usable(const float* p, size_t n) { int ok = 1; for (size_t i = 0; i < n; i++) ok &= std::fabs(p[i]) <= 1e18f; return ok; } // false for NaN and infinity too ; the square of 1e18 still fits in a float
bool usable(float x) { return usable(&x, 1); }

// A flat object (scale 0 along one axis, often used to flatten things) gets a millionth of its size as thickness, so that rays meet it: light, shadows and reflections.
// A line or a point stays as it is: it has no inverse, and nothing sees it.
Affine tame(Affine a) {
    using D3 = std::array<double, 3>; vec4* r = &a.r0; if (!usable(&a.r0.x, 12)) return {{0, 0, 0, 0}, {0, 0, 0, 0}, {0, 0, 0, 0}};
    auto cross = [](const D3& x, const D3& y) { return D3{x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0]}; }; auto dot = [](const D3& x, const D3& y) { return x[0] * y[0] + x[1] * y[1] + x[2] * y[2]; };
    auto axis = [&](int k) { return D3{(&r[0].x)[k], (&r[1].x)[k], (&r[2].x)[k]}; }; auto row = [&](int i) { return D3{r[i].x, r[i].y, r[i].z}; };
    const D3 X = axis(0), Y = axis(1), Z = axis(2); const double d = dot(X, cross(Y, Z)), m = std::max({dot(X, X), dot(Y, Y), dot(Z, Z)}); if (d * d > 1e-24 * m * m * m || !(m > 1e-36)) return a; // nearly every object ends here
    double F = 0, G = 0; D3 n{}, v{}; for (int k = 0; k < 3; k++) { const D3 p = cross(axis((k + 1) % 3), axis((k + 2) % 3)), q = cross(row((k + 1) % 3), row((k + 2) % 3)); if (dot(p, p) > F) { F = dot(p, p); n = p; } if (dot(q, q) > G) { G = dot(q, q); v = q; } } // n: across the flat object ; v: the direction in the object that is gone
    F = std::sqrt(F); G = std::sqrt(G); const double L = std::sqrt(m); if (!(F > 1e-12 * m) || std::fabs(d) > 1e-12 * L * F) return a;
    for (double s : {1e-6 * L, -1e-6 * L}) { Affine b = a; vec4* q = &b.r0; for (int i = 0; i < 3; i++) for (int k = 0; k < 3; k++) (&q[i].x)[k] += float(s * n[i] / F * v[k] / G); r = q; const double e = dot(axis(0), cross(axis(1), axis(2))); r = &a.r0; if ((e < 0) == (d < 0)) return b; } // not turned inside out
    return a;
}

// A triangle at a broken corner becomes a point. Its number, and with it everything stored by number, stays as it is.
bool cleanMesh(const tbMeshDesc& d, CleanMesh& o) {
    const size_t nv = d.vertCount, nt = d.triCount; if (usable(d.positions, nv * 3) && (!d.positionsNext || usable(d.positionsNext, nv * 3))) return false;
    o.d = d; o.p.assign(d.positions, d.positions + nv * 3); if (d.positionsNext) o.next.assign(d.positionsNext, d.positionsNext + nv * 3); o.ix.assign(d.indices, d.indices + nt * 3); std::vector<uint8_t> bad(nv); size_t good = nv;
    for (size_t i = 0; i < nv; i++) { bad[i] = !usable(d.positions + i * 3, 3) || (d.positionsNext && !usable(d.positionsNext + i * 3, 3)); if (!bad[i] && good == nv) good = i; o.broken += bad[i]; }
    for (size_t i = 0; i < nv; i++) if (bad[i]) for (int k = 0; k < 3; k++) { o.p[i * 3 + k] = good < nv ? d.positions[good * 3 + k] : 0; if (d.positionsNext) o.next[i * 3 + k] = good < nv ? d.positionsNext[good * 3 + k] : 0; }
    for (size_t t = 0; t < nt; t++) { uint32_t* i = &o.ix[t * 3]; if (bad[i[0]] || bad[i[1]] || bad[i[2]]) i[1] = i[2] = i[0]; }
    o.d.positions = o.p.data(); if (d.positionsNext) o.d.positionsNext = o.next.data(); o.d.indices = o.ix.data(); return true;
}

// A broken point of a strand moves to the nearest good one before it (else after it) and has no thickness ; so has a point with a negative or broken radius (Geometry Nodes can make those).
bool cleanCurves(const tbCurvesDesc& d, CleanCurves& o) {
    const size_t np = d.pointCount; auto round = [](float r) { return r >= 0 && r <= 1e18f; }; bool ok = usable(d.points, np * 3) && (!d.pointsNext || usable(d.pointsNext, np * 3)); for (size_t i = 0; i < np && ok; i++) ok = round(d.radii[i]); if (ok) return false;
    o.d = d; o.p.assign(d.points, d.points + np * 3); if (d.pointsNext) o.next.assign(d.pointsNext, d.pointsNext + np * 3); o.r.assign(d.radii, d.radii + np); for (float& r : o.r) if (!round(r)) r = 0;
    auto good = [&](size_t i) { return usable(d.points + i * 3, 3) && (!d.pointsNext || usable(d.pointsNext + i * 3, 3)); };
    for (uint32_t c = 0, n = d.shape == 3 ? d.pointCount : d.curveCount; c < n; c++) { const size_t b = d.shape == 3 ? c : d.offsets[c], e = d.shape == 3 ? c + 1 : d.offsets[c + 1]; size_t at = b; while (at < e && !good(at)) at++;
        for (size_t i = b; i < e; i++) { if (good(i)) { at = i; continue; } o.broken++; o.r[i] = 0; for (int k = 0; k < 3; k++) { o.p[i * 3 + k] = at < e ? d.points[at * 3 + k] : 0; if (d.pointsNext) o.next[i * 3 + k] = at < e ? d.pointsNext[at * 3 + k] : 0; } } }
    o.d.points = o.p.data(); if (d.pointsNext) o.d.pointsNext = o.next.data(); o.d.radii = o.r.data(); return true;
}
} // namespace tb
