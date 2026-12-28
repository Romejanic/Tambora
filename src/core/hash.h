// XXH64 (Yann Collet's xxHash, 64-bit variant, as specified in xxhash's doc/xxhash_spec.md): a fast non-cryptographic hash, here for keys of
// unchanged data. Written from the specification; tests/test_hash.py checks it against the reference values.
#pragma once
#include <cstdint>
#include <cstring>
#include <cstddef>

namespace tb {
namespace xxh {
constexpr uint64_t P1 = 0x9E3779B185EBCA87ull, P2 = 0xC2B2AE3D27D4EB4Full, P3 = 0x165667B19E3779F9ull, P4 = 0x85EBCA77C2B2AE63ull, P5 = 0x27D4EB2F165667C5ull;
inline uint64_t rotl(uint64_t x, int r) { return (x << r) | (x >> (64 - r)); }
inline uint64_t read64(const unsigned char* p) { uint64_t v; std::memcpy(&v, p, 8); return v; } // little endian machines only (x86-64, arm64)
inline uint32_t read32(const unsigned char* p) { uint32_t v; std::memcpy(&v, p, 4); return v; }
inline uint64_t round(uint64_t acc, uint64_t in) { acc += in * P2; acc = rotl(acc, 31); return acc * P1; }
inline uint64_t merge(uint64_t acc, uint64_t v) { acc ^= round(0, v); return acc * P1 + P4; }
} // namespace xxh

inline uint64_t xxh64(const void* data, size_t len, uint64_t seed = 0) {
    using namespace xxh; const unsigned char* p = (const unsigned char*)data; const unsigned char* const end = p + len; uint64_t h;
    if (len >= 32) {
        uint64_t v1 = seed + P1 + P2, v2 = seed + P2, v3 = seed, v4 = seed - P1; const unsigned char* const limit = end - 32;
        do { v1 = round(v1, read64(p)); v2 = round(v2, read64(p + 8)); v3 = round(v3, read64(p + 16)); v4 = round(v4, read64(p + 24)); p += 32; } while (p <= limit);
        h = rotl(v1, 1) + rotl(v2, 7) + rotl(v3, 12) + rotl(v4, 18); h = merge(h, v1); h = merge(h, v2); h = merge(h, v3); h = merge(h, v4);
    } else h = seed + P5;
    h += (uint64_t)len;
    for (; p + 8 <= end; p += 8) { h ^= round(0, read64(p)); h = rotl(h, 27) * P1 + P4; }
    if (p + 4 <= end) { h ^= (uint64_t)read32(p) * P1; h = rotl(h, 23) * P2 + P3; p += 4; }
    for (; p < end; p++) { h ^= (*p) * P5; h = rotl(h, 11) * P1; }
    h ^= h >> 33; h *= P2; h ^= h >> 29; h *= P3; h ^= h >> 32; return h;
}
} // namespace tb
