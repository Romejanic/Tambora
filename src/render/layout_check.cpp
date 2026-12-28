// Compile-time guards for the strides used in shaders/lib/surface.glsl and lights.glsl (scalar layout).
#include <cstddef>
#include "shared/types.h"
#include <cstddef>
using namespace tb::gpu;
static_assert(sizeof(Instance) == 352, "update getInst stride");
static_assert(sizeof(Mesh) == 128, "update getMesh stride");
static_assert(sizeof(Material) == 48, "update getMat stride");
static_assert(sizeof(Light) == 128, "update getLight stride");
static_assert(sizeof(Attr) == 24); static_assert(sizeof(EmTri) == 32); static_assert(sizeof(AliasEntry) == 16); static_assert(sizeof(CurveVtx) == 20);
static_assert(sizeof(Frame) % 8 == 0); static_assert(offsetof(Frame, catcherPaths) == offsetof(Frame, catcherSlot) + 8);
static_assert(sizeof(T0Light) == 64); static_assert(sizeof(T0Sss) == 48); static_assert(sizeof(SsrReq) == 64); static_assert(sizeof(ShadowTile) == 96);
static_assert(sizeof(VolumeInst) == 128 + 0 && offsetof(VolumeInst, bounds) % 8 == 0, "update getVol stride"); static_assert(sizeof(VolumeGrid) == 64); static_assert(sizeof(VolumeCell) == 16);
