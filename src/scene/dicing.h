#pragma once
#include "core/gpu.h"
#include "tambora.h"
#include <array>
#include <functional>
#include <vector>
namespace tb {
struct Diced { tbMeshDesc desc{}; std::vector<float> pos, next, nrm; std::vector<uint32_t> idx, mat; std::vector<std::vector<float>> attr; std::vector<tbAttribute> attrs; }; // owns the arrays desc points to
bool dice(const tbMeshDesc& d, Diced& out); // false: the mesh is fine enough already
}
