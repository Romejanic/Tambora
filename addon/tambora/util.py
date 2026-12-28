"""Small shared helpers: warnings, hashes, matrices, ids."""
import functools, zlib
import numpy as np

NONE = 0xffffffff


class Warnings:
    """Collects everything the exporter could not honour. Each distinct message is kept once, with a count and a few examples."""
    def __init__(self): self.items = {}; self.notes = set()
    def note(self, message): self.add(message); self.notes.add(message)  # what the library says about this render: nothing that is not supported
    def add(self, message, who=''):
        n, names = self.items.setdefault(message, [0, []])
        self.items[message][0] = n + 1
        if who and who not in names and len(names) < 4: names.append(who)
    def lines(self):
        out = []
        for msg, (n, names) in self.items.items():
            where = f' ({", ".join(names)}{", ..." if n > len(names) and names else ""})' if names else ''
            out.append(msg + where)
        return out
    def merge(self, other):
        self.notes |= other.notes
        for m, (n, names) in other.items.items():
            mine = self.items.setdefault(m, [0, []]); mine[0] += n; mine[1].extend([x for x in names if x not in mine[1]][:4 - len(mine[1])])
    def __len__(self): return len(self.items)


@functools.lru_cache(maxsize=65536)
def fnv1a(s):
    h = 2166136261
    for b in s.encode('utf-8'): h = ((h ^ b) * 16777619) & 0xffffffff
    return h


def hash_uints(x, y=None):
    """Cycles hash_uint_to_float / hash_uint2_to_float of arrays."""
    U = np.uint32; rot = lambda v, k: (v << U(k)) | (v >> U(32 - k)); n = 1 if y is None else 2
    with np.errstate(over='ignore'):
        a = np.full(len(x), 0xdeadbeef + (n << 2) + 13, U); b = a.copy(); c = a.copy(); a = a + x.astype(U)
        if y is not None: b = b + y.astype(U)
        c ^= b; c -= rot(b, 14); a ^= c; a -= rot(c, 11); b ^= a; b -= rot(a, 25); c ^= b; c -= rot(b, 16); a ^= c; a -= rot(c, 4); b ^= a; b -= rot(a, 14); c ^= b; c -= rot(b, 24)
    return (c * (1 / 0xffffffff)).astype(np.float32)


def murmur3(name):
    """MurmurHash3_32, seed 0, of the UTF-8 name: the hash the Cryptomatte specification asks for."""
    data = name.encode('utf-8'); M = 0xffffffff; h = 0; n = len(data)
    for i in range(0, n & ~3, 4):
        k = int.from_bytes(data[i:i + 4], 'little') * 0xcc9e2d51 & M; k = (k << 15 | k >> 17) & M; h ^= k * 0x1b873593 & M
        h = (h << 13 | h >> 19) & M; h = (h * 5 + 0xe6546b64) & M
    tail = data[n & ~3:]
    if tail:
        k = int.from_bytes(tail, 'little') * 0xcc9e2d51 & M; k = (k << 15 | k >> 17) & M; h ^= k * 0x1b873593 & M
    h ^= n; h ^= h >> 16; h = h * 0x85ebca6b & M; h ^= h >> 13; h = h * 0xc2b2ae35 & M; return h ^ h >> 16


def crypto_id(name):
    """The hash as Cryptomatte stores it: the bits are read as a float, so exponents that mean zero, infinity or NaN are avoided (manifests keep the plain hash)."""
    h = murmur3(name); e = h >> 23 & 255; return h ^ 1 << 23 if e in (0, 255) else h


def hash_int_2d(kx, ky=0):
    """BLI_hash_int_2d / Cycles hash_uint2 (Jenkins lookup3 final), vectorised over uint32 arrays."""
    u = np.uint32; rot = lambda x, k: (x << u(k)) | (x >> u(32 - k))
    with np.errstate(over='ignore'):
        kx = np.atleast_1d(np.asarray(kx, np.int64) & 0xffffffff).astype(u); ky = u(ky & 0xffffffff)
        a = np.full(kx.shape, (0xdeadbeef + (2 << 2) + 13) & 0xffffffff, u); b = a + ky; c = a.copy(); a = a + kx
        c ^= b; c -= rot(b, 14); a ^= c; a -= rot(c, 11); b ^= a; b -= rot(a, 25); c ^= b; c -= rot(b, 16)
        a ^= c; a -= rot(c, 4); b ^= a; b -= rot(a, 14); c ^= b; c -= rot(b, 24)
    return c


@functools.lru_cache(maxsize=65536)
def name_random_id(name):
    """Object Info > Random for an object that is not an instance (Blender hashes the name)."""
    i = 0
    for ch in name.encode('utf-8'): i = (i * 37 + (ch if ch < 128 else ch | 0xffffff00)) & 0xffffffff
    return int(hash_int_2d(i)[0])


def affine(m):
    """mathutils 4x4 -> 12 floats, row-major 3x4."""
    return [*m[0], *m[1], *m[2]]


def uid(id_data):
    """Session-wide stable id of a data-block. 0 for data that only exists in the depsgraph (geometry nodes output)."""
    o = getattr(id_data, 'original', None)
    return o.session_uid if o is not None else id_data.session_uid


def checksum(*arrays):
    c = 1
    for a in arrays:
        if a is None: c = zlib.crc32(b'-', c); continue
        a = np.ascontiguousarray(a); c = zlib.crc32(str((a.shape, a.dtype.str)).encode(), c); c = zlib.crc32(a.reshape(-1).view(np.uint8), c) if a.size else c
    return c


def get(obj, path, default=None):
    """Defensive attribute read for data owned by other add-ons: get(scene, 'cycles.samples', 128)."""
    for p in path.split('.'):
        obj = getattr(obj, p, None)
        if obj is None: return default
    return obj

def animated(owner, *paths):
    """Is a setting under one of these paths keyframed or driven?"""
    ad = owner.animation_data
    if ad is None: return False
    actions = [a for a in (ad.action, *(s.action for t in ad.nla_tracks for s in t.strips)) if a]; curves = [*ad.drivers, *(c for a in actions for l in a.layers for s in l.strips for b in s.channelbags for c in b.fcurves)]
    return any(c.data_path.startswith(paths) for c in curves)
