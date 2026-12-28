// Shared by the passes that decide what tier 0 draws into its shadow maps.
#ifndef TB_SHADOW_CULL_GLSL
#define TB_SHADOW_CULL_GLSL
#include "lib/surface.glsl"
layout(buffer_reference, scalar, buffer_reference_align = 4) readonly buffer TileRef { ShadowTile t; };
layout(buffer_reference, scalar, buffer_reference_align = 4) coherent buffer MaskRef { uint v; };
struct ClusterBox { vec3 lo, hi; };
layout(buffer_reference, scalar, buffer_reference_align = 4) buffer BoxRef { ClusterBox b; };
struct ShadowChunk { uint inst, box, firstTri, tris, perCluster, alpha, index; }; // up to 64 neighbouring clusters of one instance ; box: index of the first one's bounds ; index: first triangle in the common index buffer
layout(buffer_reference, scalar, buffer_reference_align = 4) readonly buffer ChunkRef { ShadowChunk c; };
// Receiver mask of a tile: 32 x 32 cells with the largest depth (as float bits) of a visible surface in them, 0 = none, followed by its mip levels
const uint RECV_N = 32u, RECV_WORDS = 1365u;
uint recvLevel(uint l) { return (4096u - (4096u >> (2u * l))) / 3u; }
uint64_t recvCell(uint64_t base, uint tile, uint l, uvec2 c) { return base + 4ul * (tile * RECV_WORDS + recvLevel(l) + c.y * (RECV_N >> l) + c.x); }
ShadowTile tileAt(uint i) { return TileRef(F.shadowTiles + 96ul * i).t; }
#endif
