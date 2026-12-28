"""What the library computes for a mesh without a context, against the same rules written with NumPy (addon/tambora/fake_lib.py): connected parts, pointiness. No GPU.
The rules themselves are compared with Cycles in tests/addon/t_data.py."""
import ctypes as C, os, pathlib, sys, time
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / 'tests/lib'))
from harness import B  # makes `tambora` importable outside Blender
from tambora import fake_lib
LIB = C.CDLL(os.environ.get('TAMBORA_LIB') or str(ROOT / 'build' / ('tambora.dll' if sys.platform == 'win32' else 'tambora.so'))); LIB.tbLastError.restype = C.c_char_p; FAKE = fake_lib.FakeLib()
F32, I32 = np.float32, np.int32


def grid(n, rng, rough=.3):
    x, y = np.meshgrid(np.arange(n), np.arange(n)); p = np.stack([x, y, rng.random((n, n)) * rough], -1).reshape(-1, 3).astype(F32); i = np.arange(n * n).reshape(n, n)
    return p, np.concatenate([np.stack([i[:, :-1], i[:, 1:]], -1).reshape(-1, 2), np.stack([i[:-1], i[1:]], -1).reshape(-1, 2), np.stack([i[:-1, :-1], i[1:, 1:]], -1).reshape(-1, 2)]).astype(I32)


def split(p, e):
    """Every edge with vertices of its own, as a mesh where all edges are split."""
    return p[e.reshape(-1)], np.arange(2 * len(e), dtype=I32).reshape(-1, 2)


def arrays(p, e, n): return np.ascontiguousarray(p, F32), np.ascontiguousarray(n, F32), np.ascontiguousarray(e, I32)
def pointer(a): return C.c_void_p(a.ctypes.data)


def pointiness(lib, p, e, n):
    p, n, e = arrays(p, e, n); out = np.full(len(p), -1, F32)
    r = lib(pointer(p), pointer(n), C.c_uint32(len(p)), pointer(e), C.c_uint64(len(e)), pointer(out)); return (r or 0), out


def main():
    rng = np.random.default_rng(3); unit = lambda v: v / np.linalg.norm(v, axis=1, keepdims=True); real, rule = LIB.tbMeshPointiness, FAKE._tbMeshPointiness; cases = {}
    p, e = grid(40, rng); n = unit(rng.random(p.shape) - .5); cases['a grid'] = p, e, n
    cases['every edge with vertices of its own'] = *split(p, e), n[e.reshape(-1)]
    q = p.copy(); q[::7] = q[3]; cases['many vertices in one place'] = q, e, n
    cases['edges twice and the other way round'] = p, np.concatenate([e, e[::-1, ::-1], e[:50]]), n
    cases['edges from a vertex to itself'] = p, np.concatenate([e, np.repeat(np.arange(99), 2).reshape(-1, 2)]), n
    z = p.copy(); z[:, 2] = np.where(rng.random(len(p)) < .5, 0., -0.); cases['zero and minus zero'] = np.concatenate([z, -z * [-1, -1, 1]]), np.concatenate([e, e + len(z)]), np.concatenate([n, n])
    cases['points and edges anywhere'] = rng.integers(0, 6, (3000, 3)), rng.integers(0, 3000, (9000, 2)), unit(rng.random((3000, 3)) - .5)
    cases['no normals'] = p, e, n * 0; cases['no edges'] = p, e[:0], n; cases['one vertex'] = p[:1], e[:0], n[:1]; cases['nothing'] = p[:0], e[:0], n[:0]
    for name, c in cases.items():
        (r, a), (_, b) = pointiness(real, *c), pointiness(rule, *c); d = np.abs(a - b).max(initial=0); assert r == 0 and d < 2e-7, (name, r, d)
        i, j = (np.full(len(c[0]), 7, np.uint32) for _ in range(2)); E = np.ascontiguousarray(c[1], I32); q = lambda o: (pointer(E), C.c_uint64(len(E)), C.c_uint32(len(o)), pointer(o)); assert LIB.tbMeshIslands(*q(i)) == 0; FAKE._tbMeshIslands(*q(j)); assert (i == j).all(), name
    print(f'PASS pointiness and connected parts equal the rule, {len(cases)} meshes')
    for bad in (float('nan'), float('inf'), -float('inf'), 3e38):
        q = p.copy(); q[5] = bad; q[77, 1] = bad; m = n.copy(); m[8] = bad; r, a = pointiness(real, q, e, m); assert r == 0, bad; far = np.ones(len(p), bool); far[np.unique(e[np.isin(e, np.unique(e[np.isin(e, (5, 77, 8)).any(1)])).any(1)])] = False; far[np.unique(e[np.isin(e, np.nonzero(~far)[0]).any(1)])] = False
        assert np.isfinite(a[far]).all() and far.sum() > 1000, bad
    print('PASS broken numbers stay with the vertices around them')
    for x in (len(p), -1): w = e.copy(); w[9, 1] = x; assert pointiness(real, p, w, n)[0] != 0
    assert real(None, None, C.c_uint32(3), None, C.c_uint64(0), None) != 0
    print('PASS edges outside the mesh and missing arrays are refused')
    p, e = grid(1000, rng); n = np.tile(np.array([[0, 0, 1]], F32), (len(p), 1)); t = time.perf_counter(); assert pointiness(real, p, e, n)[0] == 0; print(f'INFO pointiness of {len(p)} vertices in {time.perf_counter() - t:.3f} s')


if __name__ == '__main__': main()
