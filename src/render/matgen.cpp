#include "render/matgen.h"
#include "core/graph.h"
#include "shared/vm_ops.h"
#include <algorithm>
#include <cstdio>
#include <cctype>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <map>
#include <mutex>

namespace tb {
using namespace gpu;

namespace {
// A case body of vmRun cut into text and operand reads (A1, A3, IM, IF, vmTable, opr) with literal arguments; vO and vK as offsets from ip
struct Piece { std::string text; int kind = -1; uint32_t i = 0, k = 0; }; // kind -1: text ; 0 A1, 1 A3, 2 IM, 3 IF, 4 vmTable, 5 opr, 6 vmC.w[ip + i]
struct Body { std::vector<Piece> pieces; bool known = false; uint32_t o = 0, c = 0; }; // known: vO = ip + o and vK = vO + c wherever the body sets them
static bool num(const char*& p, uint32_t& v) { const char* q = p; while (*q == ' ') q++; if (*q < '0' || *q > '9') return false; v = 0; while (*q >= '0' && *q <= '9') v = v * 10 + uint32_t(*q++ - '0'); if (*q != 'u') return false; p = q + 1; while (*p == ' ') p++; return true; }
static bool lit(const char*& p, const char* s) { const size_t n = std::strlen(s); if (std::strncmp(p, s, n)) return false; p += n; return true; }
static const Body& bodyOf(uint32_t op) {
    static std::mutex m; static std::map<uint32_t, Body> cache; std::lock_guard<std::mutex> l(m); auto it = cache.find(op); if (it != cache.end()) return it->second;
    Body& b = cache[op]; const char* t = vmCaseBody(op); if (!t) return b;
    static const char* names[6] = {"A1(", "A3(", "IM(", "IF(", "vmTable(", "opr("}; bool ok = true, seenO = false, seenK = false; std::string text;
    for (const char* p = t; *p;) {
        const bool start = p == t || !(std::isalnum((unsigned char)p[-1]) || p[-1] == '_');
        if (start && lit(p, "vO = ip + ")) { uint32_t v; text += "vO = ip + "; const char* q = p; if (num(q, v) && *q == ';' && (!seenO || v == b.o)) { b.o = v; seenO = true; } else ok = false; continue; }
        if (start && lit(p, "vK = vO + ")) { text += "vK = vO + "; const char* q = p; uint32_t v; bool got = false;
            if (lit(q, "( (") && num(q, v) && lit(q, ") + 3u) / 4u") && *q == ';') { v = (v + 3) / 4; got = true; } else { q = p; if (num(q, v) && *q == ';') got = true; }
            if (got && (!seenK || v == b.c)) { b.c = v; seenK = true; } else ok = false; continue; }
        if (start && lit(p, "vmC.w[ip + ")) { uint32_t i; const char* q = p; if (num(q, i) && *q == ']') { b.pieces.push_back({text, -1}); text.clear(); b.pieces.push_back({"", 6, i, i}); p = q + 1; } else { text += "vmC.w[ip + "; ok = false; } continue; }
        if (start) { bool renamed = false; for (const char* const* r : {(const char* const[]){"W1(", "F1("}, (const char* const[]){"W3(", "F3("}, (const char* const[]){"W4(", "F4("}, (const char* const[]){"vmRead(", "fRead("}})
            if (lit(p, r[0])) { text += r[1]; renamed = true; break; } if (renamed) continue; } // the fixed registers (shaders/lib/vm.glsl, VM_COMPILED)
        int kind = -1; if (start) for (int n = 0; n < 6; n++) if (!std::strncmp(p, names[n], std::strlen(names[n]))) { kind = n; break; }
        if (kind >= 0) {
            const char* q = p + std::strlen(names[kind]); uint32_t i = 0, k = 0; const bool two = kind <= 1;
            if (num(q, i) && (!two || (*q == ',' && num(++q, k))) && *q == ')') { b.pieces.push_back({text, -1}); text.clear(); b.pieces.push_back({"", kind, i, two ? k : i}); p = q + 1; continue; }
        }
        text += *p++;
    }
    b.pieces.push_back({text, -1}); b.known = ok && seenO && seenK; return b;
}

struct Gen {
    const std::vector<uint32_t>& code; const std::vector<bool>* loose = nullptr; std::vector<uint8_t>* use = nullptr; std::string out, why; uint32_t steps = 0, count = 0, reads = 0; // reads: operand reads that could not be written in (such a program stays with the interpreter)
    static uint32_t length(uint32_t w0) { // words of the instruction; C-form sizes = the table in vmStep (shaders/lib/vm.glsl)
        static const uint32_t sz[21] = {10, 16, 20, 11, 9, 6, 10, 11, 13, 25, 17, 7, 7, 2, 62, 7, 9, 25, 15, 2, 22};
        const uint32_t op = w0 & 255u; return op >= OP_CL_DIFFUSE && op <= OP_CL_METALLIC ? sz[op - OP_CL_DIFFUSE] : w0 >> 24;
    }
    uint32_t word(uint32_t a) const { if (use && a < code.size()) (*use)[a] = 1; return a < code.size() ? code[a] : 0u; }
    // The body with this instruction's register numbers, opcode, modes and integer immediates written in (they choose code). A float constant
    // stays hidden from the compilers behind an XOR with pc.u[7] (0): the interpreter loads its constants from the code buffer, and a constant
    // the compiler can see is folded with others and changes how multiplies and adds are fused: the pictures would differ in the last digits.
    // Loading them instead costs 9 ms of 74 in Classroom's G-buffer, the XOR 1.4 ms. Only `loose` ones, which change from frame to frame, are loaded: written in, every new
    // strength of an animated light would be another program (change 94)
    std::string f(uint32_t a) const {
        if (a < code.size() && use && !(*use)[a]) (*use)[a] = 2;
        char h[48]; if (loose && a < loose->size() && (*loose)[a]) std::snprintf(h, sizeof h, "uintBitsToFloat(vmC.w[%uu])", a); else std::snprintf(h, sizeof h, "uintBitsToFloat(0x%xu ^ pc.u[7])", a < code.size() ? code[a] : 0u); return h;
    }
    std::string u(uint32_t a) const { char h[16]; std::snprintf(h, sizeof h, "0x%xu", word(a)); return h; }
    void paste(uint32_t ip, const Body& b) {
        const uint32_t vO = ip + b.o, vK = vO + b.c;
        for (const Piece& x : b.pieces) {
            if (x.kind < 0) { out += x.text; continue; }
            if (x.kind == 6) { out += u(ip + x.i); continue; } // closure modes
            if (!b.known) { static const char* n[6] = {"A1(", "A3(", "IM(", "IF(", "vmTable(", "opr("}; out += n[x.kind] + std::to_string(x.i) + "u" + (x.kind <= 1 ? ", " + std::to_string(x.k) + "u" : std::string()) + ")"; reads++; continue; }
            const uint32_t r = (word(vO + (x.i >> 2)) >> ((x.i & 3u) * 8u)) & 255u, at = vK + x.k; char s[160];
            switch (x.kind) {
            case 0: if (r == 255u) out += f(at); else out += "fRead(" + std::to_string(r) + "u)"; break;
            case 1: if (r == 255u) out += "vec3(" + f(at) + ", " + f(at + 1) + ", " + f(at + 2) + ")"; else { std::snprintf(s, sizeof s, "vec3(fRead(%uu), fRead(%uu), fRead(%uu))", r, r + 1, r + 2); out += s; } break;
            case 2: out += u(vK + x.i); break;
            case 3: out += f(vK + x.i); break;
            case 4: { const uint32_t a = vK + x.i; std::snprintf(s, sizeof s, "(uint64_t(vmC) + %lluul)", 4ull * uint64_t(uint32_t(a + word(a)))); out += s; } break;
            default: out += std::to_string(r) + "u"; break;
            }
        }
    }
    // Instructions from `from` to `to` (exclusive; ~0u: up to OP_END). false: the program is not one this compiler understands
    bool emit(uint32_t from, uint32_t to, int depth) {
        if (depth > 64) { why = "jumps nested too deep"; return false; }
        for (uint32_t ip = from; to == ~0u || ip < to;) {
            if (ip >= code.size() || ++steps > (1u << 20)) { why = "program runs past the code"; return false; }
            const uint32_t w0 = word(ip), op = w0 & 255u, n = length(w0);
            if (op == OP_END) { out += "return;\n"; return true; } // the rest of a block never runs; its length does not matter (the interpreter stops)
            if (n == 0 || ip + n > code.size()) { why = "bad instruction length"; return false; }
            const uint32_t next = ip + n; char b[200];
            if (op == OP_JZERO || op == OP_COARSE) {
                const uint32_t skip = word(ip + 1), end = next + skip; if (to != ~0u && end > to) { why = "jump leaves its block"; return false; }
                if (op == OP_JZERO) std::snprintf(b, sizeof b, "if (!(fRead(%uu) <= 0.0)) {\n", (w0 >> 16) & 255u); else std::snprintf(b, sizeof b, "if ((b.flags & BFL_COARSE) == 0u) {\n");
                out += b; if (!emit(next, end, depth + 1)) return false; out += "}\n"; ip = end; continue;
            }
            const Body& body = bodyOf(op); if (body.pieces.empty()) { why = "opcode " + std::to_string(op) + " has no body"; return false; }
            std::snprintf(b, sizeof b, "{ uint ip = %uu, w0 = 0x%xu, op = %uu, d = %uu, mode = %uu, next = %uu; do {", ip, w0, op, (w0 >> 8) & 255u, (w0 >> 16) & 255u, next);
            out += b; paste(ip, body); out += "} while (false); }\n"; ip = next; count++;
            if (to != ~0u && ip > to) { why = "instruction crosses the end of a block"; return false; }
        }
        return true;
    }
};
} // namespace

namespace {
// Estimated seconds of the driver's compile of one part from the characters of its programs' text: 1.8 s for the shader and its one
// bsdfAddClosure, and 6 s more at 126 000 characters, growing with the 1.5th power (fitted to 75 parts of 1 to 34 programs of Classroom,
// Barbershop, Junk Shop and BMW, cold, 4 at a time: within about 30 %). A closure instruction that is not its program's last
// inlines another bsdfAddClosure, whose size grows with the BSDF features of the specialisation: counted as 6000 characters per feature
// (all 7: 44 one-closure programs took 250 s with a call each, 3.8 s with one call). About 100 000 characters per part costs least per program
static thread_local double gFeatures = 0;
double partSeconds(double chars) { return 1.8 + 6.0 * std::pow(chars / 126000.0, 1.5); }
double partChars() { const char* e = std::getenv("TAMBORA_MATGEN_PART"); return e ? std::atof(e) : 100000.0; }
bool minInstructions() { const char* e = std::getenv("TAMBORA_MATGEN_MIN"); return !e || std::atoi(e) != 0; } // 0: MatTarget's floor and least off, for tests
const std::string kAdd = "if (cl != NONE && w > 0.0) bsdfAddClosure(b, cl, vec3(w), p, x, sd.I);";
std::string partBody(const std::vector<std::pair<uint32_t, const std::string*>>& progs) {
    std::string fns, sw; char h[200];
    for (auto& [pc, text] : progs) {
        std::snprintf(h, sizeof h, "void vmMat_%u(inout ShadeData sd, BSDF_REF Bsdf b) {\n", pc); fns += h; fns += *text; fns += "}\n";
        std::snprintf(h, sizeof h, "case %uu: vmMat_%u(sd, b); break;\n", pc, pc); sw += h;
    }
    // A program's last closure instruction leaves its bsdfAddClosure to the one call after the switch: nothing after it adds to b (only
    // closure instructions do; SETNORMAL changes sd, whose I and N the closure took along), so the picture is the same. Inlined once per
    // closure it made the driver's compile 65 times longer (44 Principled programs with all BSDF features: 250 s, 3.8 s with one call)
    return "#ifndef BSDF_REF // the text around this was preprocessed already (lib/bsdf.glsl)\n#define BSDF_REF spirv_by_reference inout\n#endif\n"
           "uint vmCl; vec3 vmCw, vmCi; Principled vmCp; vec4 vmCx;\n" + fns + "void vmCompiled(uint prog_, inout ShadeData sd, BSDF_REF Bsdf b) {\n" + vmStartBody() +
           "\nvmCl = NONE;\nswitch (prog_) {\n" + sw + "default: vmBad = 1000u; break;\n" + // the programs left out run in the interpreter's pipeline
           "}\nif (vmCl != NONE) bsdfAddClosure(b, vmCl, vmCw, vmCp, vmCx, vmCi);\n"
           "b.Ns = sd.N; b.emission += vmEmis; if (maxc(vmTransp) > 0.0) bsdfAddTransparent(b, vmTransp); if (vmHold > 0.0) bsdfAddHoldout(b, vmHold);\n}\n"; // = vmSurface
}
} // namespace

std::vector<uint8_t> materialWords(const std::vector<uint32_t>& code, const std::vector<uint32_t>& programs) {
    std::vector<uint8_t> use(code.size(), 0); Gen g{code}; g.use = &use; for (uint32_t pc : programs) if (pc != ~0u) { g.out.clear(); g.steps = 0; g.emit(pc, ~0u, 0); } return use;
}
MatGen generateMaterials(const std::vector<uint32_t>& code, const std::vector<MatTarget>& targets, double budget, uint32_t features, const std::vector<bool>* loose) {
    MatGen r; gFeatures = double(__builtin_popcount(features)); struct One { bool ok = false; std::string text; uint32_t count = 0; double chars = 0; }; std::map<uint32_t, One> progs; Gen g{code, loose};
    for (auto& t : targets) for (auto& ps : t.keyPrograms) for (uint32_t pc : ps) {
        if (pc == ~0u || progs.count(pc)) continue;
        One& o = progs[pc]; g.out.clear(); g.steps = 0; const uint32_t c0 = g.count, r0 = g.reads;
        if (!g.emit(pc, ~0u, 0) || g.reads != r0) continue; // a program this compiler does not understand stays with the interpreter
        const size_t k = g.out.rfind(kAdd); if (k != std::string::npos) g.out.replace(k, kAdd.size(), "vmCl = cl != NONE && w > 0.0 ? cl : NONE; vmCw = vec3(w); vmCp = p; vmCx = x; vmCi = sd.I;");
        uint32_t inl = 0; for (size_t at = g.out.find(kAdd); at != std::string::npos; at = g.out.find(kAdd, at + 1)) inl++;
        o.ok = true; o.text = std::move(g.out); o.count = g.count - c0; o.chars = double(o.text.size()) + 6000.0 * gFeatures * inl;
    }
    // the units are sort keys of a shader: a key runs compiled when all the programs of its materials are in one part of that shader,
    // and those whose programs are a few instructions stay with the interpreter, which runs them as fast
    struct Key { uint32_t t, k; std::vector<uint32_t> ps; double chars = 0, w = 0, n = 0; }; std::vector<Key> keys;
    for (uint32_t t = 0; t < targets.size(); t++) for (uint32_t k = 0; k < targets[t].keyPrograms.size(); k++) {
        Key x{t, k}; bool ok = true; for (uint32_t pc : targets[t].keyPrograms[k]) if (pc != ~0u) { auto it = progs.find(pc); if (it == progs.end() || !it->second.ok) ok = false; else if (std::find(x.ps.begin(), x.ps.end(), pc) == x.ps.end()) { x.ps.push_back(pc); x.chars += it->second.chars; x.n += it->second.count; } }
        const auto& wt = targets[t].weight; if (ok && !x.ps.empty() && (!minInstructions() || x.n >= targets[t].least)) { x.w = (k < wt.size() ? wt[k] : 1.0) * x.n * targets[t].gain; if (x.w > 0) keys.push_back(std::move(x)); }
    }
    if (keys.empty()) { r.why = progs.empty() ? "no surface programs" : "no program worth compiling"; return r; }
    // most entries times instructions first, over all shaders (the time an instruction saves is about the same everywhere), packed into
    // parts of bounded size per shader, within the budget for all
    std::stable_sort(keys.begin(), keys.end(), [](const Key& a, const Key& b) { return a.w > b.w; });
    const double kPartChars = partChars();
    struct Part { uint32_t t; std::vector<uint32_t> keys, ps; double chars = 0; }; std::vector<Part> parts;
    auto cost = [&](uint32_t t, double chars) { return partSeconds(chars) + targets[t].base; };
    for (std::vector<bool> out(targets.size(), false);;) { // packed again without a shader under its floor: its budget goes to the others
        parts.clear(); std::vector<int> cur(targets.size(), -1), count(targets.size(), 0); double spent = 0;
        for (const Key& x : keys) {
            if (out[x.t]) continue;
            auto add = [&](const Part& p) { double c = 0; for (uint32_t pc : x.ps) if (std::find(p.ps.begin(), p.ps.end(), pc) == p.ps.end()) c += progs[pc].chars; return c; };
            Part* p = cur[x.t] < 0 ? nullptr : &parts[cur[x.t]]; double more = p ? add(*p) : x.chars;
            if (!p || (p->chars + more > kPartChars && !p->ps.empty())) { const double t = cost(x.t, x.chars); if ((budget > 0 && spent + t > budget) || count[x.t] >= int(kMatParts)) continue; cur[x.t] = int(parts.size()); count[x.t]++; parts.push_back({x.t}); p = &parts.back(); more = x.chars; spent += t; }
            else { const double t = partSeconds(p->chars + more) - partSeconds(p->chars); if (budget > 0 && spent + t > budget) continue; spent += t; }
            p->keys.push_back(x.k); p->chars += more; for (uint32_t pc : x.ps) if (std::find(p->ps.begin(), p->ps.end(), pc) == p->ps.end()) p->ps.push_back(pc);
        }
        // splitting a pass costs about 40 us a frame (the table of the parts' entries, a second dispatch), more than a few compiled instructions
        // save in a short pass: BMW's 3 programs of 59 instructions made its G-buffer 12 % slower; Junk Shop's 377 instructions 10 % faster
        if (!minInstructions()) break;
        std::vector<uint32_t> n(targets.size(), 0); std::vector<bool> has(targets.size(), false); for (Part& p : parts) { has[p.t] = true; for (uint32_t pc : p.ps) n[p.t] += progs[pc].count; }
        bool again = false; for (uint32_t t = 0; t < targets.size(); t++) if (has[t] && n[t] < targets[t].floor) { out[t] = true; again = true; }
        if (!again) break;
    }
    std::map<uint32_t, bool> used;
    for (Part& p : parts) {
        std::vector<std::pair<uint32_t, const std::string*>> v; std::sort(p.ps.begin(), p.ps.end());
        for (uint32_t pc : p.ps) { v.push_back({pc, &progs[pc].text}); r.instructions += progs[pc].count; if (!used[pc]) { used[pc] = true; r.programs++; } }
        MatPart m; m.target = p.t; m.body = partBody(v); m.keys = p.keys; std::sort(m.keys.begin(), m.keys.end()); m.programs = p.ps; m.seconds = cost(p.t, p.chars); r.seconds += m.seconds; r.parts.push_back(std::move(m));
    }
    for (auto& [pc, o] : progs) if (!used[pc]) r.left++;
    if (r.parts.empty()) { r.why = "no program within the budget, or too few instructions to gain"; return r; }
    r.ok = true; return r;
}

static bool replaceOnce(std::string& s, const std::string& a, const std::string& b) { const size_t at = s.find(a); if (at == std::string::npos || s.find(a, at + 1) != std::string::npos) return false; s.replace(at, a.size(), b); return true; }
std::string materialSource(const std::string& base, const MatPart& m, uint32_t regs) {
    const char* t = findSource(base); if (!t || m.body.empty()) return {}; std::string s = t;
    if (!replaceOnce(s, "const uint VM_COMPILED_REGS = 256u;", "const uint VM_COMPILED_REGS = " + std::to_string(std::clamp(regs, 1u, 256u)) + "u;") || !replaceOnce(s, "const uint VM_COMPILED_BODY = 0u;", m.body)) return {};
    return s;
}
} // namespace tb
