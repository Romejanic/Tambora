"""tbHashBuffers: keys of unchanged mesh data (export/geometry.py Keys). Its XXH64 against values of the reference implementation (xxhash 4.1.0),
the key against the rule in tambora.h, and the cases at the edges. No GPU."""
import ctypes as C, os, pathlib, struct, sys
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
LIB = C.CDLL(os.environ.get('TAMBORA_LIB') or str(ROOT / 'build' / ('tambora.dll' if sys.platform == 'win32' else 'tambora.so'))); LIB.tbLastError.restype = C.c_char_p
M = (1 << 64) - 1; P1, P2, P3, P4, P5 = 0x9E3779B185EBCA87, 0xC2B2AE3D27D4EB4F, 0x165667B19E3779F9, 0x85EBCA77C2B2AE63, 0x27D4EB2F165667C5
DATA = bytes((i * 7 + 3) & 255 for i in range(200))
REFERENCE = {0: (0xef46db3751d8e999, 0xc4349fc93c010000), 1: (0x1f25c8d0bc1f4bb6, 0x79826bcd749d267a), 3: (0x31d2363f52e564c9, 0x78efd77575e26575), 4: (0x9bb64b7d66ee9fda, 0x6f0a6c97d68bf353),
             8: (0xdab99d95c6f90092, 0xa2f1e28437a78a1b), 31: (0xa2aa5f33cc4a6119, 0x755437271d1d0a84), 32: (0x23c3c17ef790fd97, 0xbf624b932c090428), 33: (0x50a7cfc7ba588784, 0x7aceaf1e9d34ea35),
             64: (0x0eb64b3ef6eeb01f, 0x4af341f14e3a6fc9), 100: (0xa61f8d4c170fe531, 0xf6d8f65c625abb4f), 200: (0xa6cb3c09bc829b24, 0x17e5f0aa6728f859)}  # length: (seed 0, seed 0x9e3779b97f4a7c15)
SEED2 = 0x9e3779b97f4a7c15


def xxh64(b, seed=0):
    """The specification, slowly."""
    rot = lambda x, r: ((x << r) | (x >> (64 - r))) & M
    rnd = lambda acc, x: rot((acc + x * P2) & M, 31) * P1 & M
    n, p = len(b), 0
    if n >= 32:
        v = [(seed + P1 + P2) & M, (seed + P2) & M, seed, (seed - P1) & M]
        while p + 32 <= n: v = [rnd(v[i], int.from_bytes(b[p + 8 * i:p + 8 * i + 8], 'little')) for i in range(4)]; p += 32
        h = (rot(v[0], 1) + rot(v[1], 7) + rot(v[2], 12) + rot(v[3], 18)) & M
        for x in v: h = ((h ^ rnd(0, x)) * P1 + P4) & M
    else: h = (seed + P5) & M
    h = (h + n) & M
    while p + 8 <= n: h = (rot(h ^ rnd(0, int.from_bytes(b[p:p + 8], 'little')), 27) * P1 + P4) & M; p += 8
    if p + 4 <= n: h = (rot(h ^ (int.from_bytes(b[p:p + 4], 'little') * P1 & M), 23) * P2 + P3) & M; p += 4
    while p < n: h = rot(h ^ (b[p] * P5 & M), 11) * P1 & M; p += 1
    h ^= h >> 33; h = h * P2 & M; h ^= h >> 29; h = h * P3 & M; return h ^ (h >> 32)


def rule(bufs):
    seq = b''
    for b in bufs:
        seq += struct.pack('<Q', len(b)); seq += b''.join(struct.pack('<Q', xxh64(b[o:o + (1 << 20)])) for o in range(0, len(b), 1 << 20))
    return struct.pack('<QQ', xxh64(seq), xxh64(seq, SEED2))


def keys(bufs, groups):
    arrays = [np.frombuffer(b, np.uint8) if b else np.zeros(0, np.uint8) for b in bufs]; n = len(arrays)
    P = np.array([a.ctypes.data for a in arrays] or [0], np.uint64); S = np.array([a.nbytes for a in arrays] or [0], np.uint64)
    F = np.array([0, *np.cumsum(groups)], np.uint32); out = np.zeros((len(groups), 16), np.uint8)
    r = LIB.tbHashBuffers(C.c_uint32(n), C.c_void_p(P.ctypes.data), C.c_void_p(S.ctypes.data), C.c_uint32(len(groups)), C.c_void_p(F.ctypes.data), C.c_void_p(out.ctypes.data))
    assert r == 0, LIB.tbLastError(); return [bytes(x) for x in out]


def main():
    for n, (a, b) in REFERENCE.items(): assert (xxh64(DATA[:n]), xxh64(DATA[:n], SEED2)) == (a, b), n
    print('PASS XXH64 of this test equals the reference implementation, 11 lengths, two seeds')
    rng = np.random.default_rng(7); one = lambda n: rng.integers(0, 256, n, dtype=np.uint8).tobytes()
    for sizes in ([0], [1], [7], [31], [32], [33], [255], [(1 << 20) - 1], [1 << 20], [(1 << 20) + 9], [3, 0, 40], [(2 << 20) + 1, 5]):
        bufs = [one(s) for s in sizes]; assert keys(bufs, [len(bufs)]) == [rule(bufs)], sizes
    print('PASS one group: key as tambora.h says, pieces of 1 MiB, empty buffers')
    bufs = [one(s) for s in (10, 1 << 20, 0, 999, 5, 64)]
    assert keys(bufs, [2, 0, 3, 1]) == [rule(bufs[:2]), rule([]), rule(bufs[2:5]), rule(bufs[5:])]
    print('PASS several groups, one of them empty')
    a = one(5000); b = bytearray(a); b[4321] ^= 1; c = a[:2500] + a[2500:]
    k = keys([a, bytes(b), c, a[:2500], a[2500:]], [1, 1, 1, 2]); assert k[0] != k[1] and k[0] == k[2] and k[3] != k[0], 'a bit, the split'
    print('PASS one changed bit changes the key; the same bytes in two buffers have another key than in one')
    big = [rng.random(1 << 21).astype(np.float32).tobytes() for _ in range(3)]
    assert len({keys(big, [3])[0] for _ in range(4)}) == 1
    print('PASS 24 MB: the same key from run to run (pieces on several threads)')
    F = np.array([0, 2], np.uint32); out = np.zeros(16, np.uint8); P = np.zeros(1, np.uint64); S = np.ones(1, np.uint64)
    assert LIB.tbHashBuffers(C.c_uint32(1), C.c_void_p(P.ctypes.data), C.c_void_p(S.ctypes.data), C.c_uint32(1), C.c_void_p(F.ctypes.data), C.c_void_p(out.ctypes.data)) != 0
    F[1] = 1; assert LIB.tbHashBuffers(C.c_uint32(1), C.c_void_p(P.ctypes.data), C.c_void_p(S.ctypes.data), C.c_uint32(1), C.c_void_p(F.ctypes.data), C.c_void_p(out.ctypes.data)) != 0  # null buffer
    print('PASS groups that do not cover the buffers and null buffers are refused')


if __name__ == '__main__':
    main()
