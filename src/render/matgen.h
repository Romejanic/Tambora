// Compiled materials: GLSL for the scene's surface programs, one function per program, from the same bytecode the interpreter runs.
// Each instruction becomes the interpreter's own code for its opcode (vmRun in shaders/lib/vm.glsl, cut out at build time by
// tools/shaderbuild/vmcases.py) with its operands written in: register numbers are literals, so there is no decode and no dispatch,
// and the registers are variables. Jumps (OP_JZERO, OP_COARSE) become if blocks, OP_END a return.
// The G-buffer pass runs them through a switch by program (rt_gbuf.comp:COMPILED); the interpreter stands in while they compile.
#pragma once
#include <cstdint>
#include <map>
#include <string>
#include <vector>

namespace tb {
// What the driver's compile of a shader costs grows faster than its size (Classroom's 82 programs: 167 s in one shader, 42 s in 8 of 10),
// so the programs go into several shaders ("parts") of bounded size, each dispatched on the sort keys of its materials. A part's cost is
// estimated from its text (matgen.cpp, partSeconds). At most kMatParts parts (the dispatch tables of rt_gbuf_parts.comp hold one more)
constexpr uint32_t kMatParts = 24;
struct MatPart {
    std::string body;                     // one vmMat_<pc> per program and vmCompiled(pc, sd, b), after lib/vm.glsl
    std::vector<uint32_t> keys, programs; // the sort keys it runs (each with all its programs in it), the programs (pc)
    double seconds = 0;                   // estimated compile time
    uint32_t target = 0;                  // the shader it belongs to (MatTarget)
};
// A shader that runs material programs on a queue sorted by material (rt_gbuf, pt_shade). keyPrograms[k]: the programs of sort key k
// (0..255); weight[k]: its entries in one frame (empty: 1 each), times what an instruction compiled there saves (gain); base: estimated
// seconds its part costs more than one of rt_gbuf; floor: fewer instructions in all its parts and it keeps the interpreter; least: a key with
// fewer instructions runs in the interpreter as fast (TAMBORA_MATGEN_MIN=0: no floor and no least, for tests)
struct MatTarget { std::vector<std::vector<uint32_t>> keyPrograms; std::vector<double> weight; double base = 0, gain = 1; uint32_t floor = 0, least = 0; };
struct MatGen {
    bool ok = false; std::string why;     // why: what kept it from compiling (then the interpreter runs everything)
    std::vector<MatPart> parts;
    uint32_t programs = 0, instructions = 0, left = 0; // left: programs left to the interpreter (over the budget, or not understood)
    double seconds = 0;                   // estimated compile time of all parts
};
// code: the scene's code buffer; budget: estimated seconds of compiling at most for the parts of all targets (0: no limit), the keys with
// most entries times instructions first; features: the BSDF features of the specialisation (its 4th constant), for the estimate
// loose: words of the code whose constants stay in the buffer, because they change from frame to frame
MatGen generateMaterials(const std::vector<uint32_t>& code, const std::vector<MatTarget>& targets, double budget = 0, uint32_t features = 0, const std::vector<bool>* loose = nullptr);
// What each word of the code is to the text of these programs: 0 nothing (tables, other programs), 1 it chooses the code, 2 a constant that may stay in the buffer
std::vector<uint8_t> materialWords(const std::vector<uint32_t>& code, const std::vector<uint32_t>& programs);
// The whole shader `base` (a `// SOURCE` variant, tools/shaderbuild/build.py) with these materials and `regs` registers; empty when unknown
std::string materialSource(const std::string& base, const MatPart& m, uint32_t regs);

// GLSL -> SPIR-V in the library (glslang and the SPIR-V optimiser). false: not built in (TB_MATCOMPILE) or failed, with the reason in why
bool materialCompiler();
bool compileGlsl(const std::string& glsl, std::vector<uint32_t>& spirv, std::string& why);
} // namespace tb
