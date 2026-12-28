// Not part of mikktspace: the two names of TBB that it uses, on Tambora's own threads.
#pragma once
#include <algorithm>
#include <thread>
#include "core/gpu.h"
namespace tbb {
namespace this_task_arena { inline int max_concurrency() { return (int)std::clamp(std::thread::hardware_concurrency(), 1u, 16u); } }
template <class I, class F> void parallel_for(I a, I b, const F& f) {
    if (b > a) tb::parallel((size_t)(b - a), [&](size_t s, size_t e) { for (size_t i = s; i < e; i++) f((I)(a + (I)i)); }, b - a < 4096 ? 1 : 4096); // few pieces: large ones
}
}
