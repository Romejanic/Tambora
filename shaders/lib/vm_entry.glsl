// Glue between the VM and the tracing/lighting code. Include before lib/trace.glsl.
#ifndef TB_VM_ENTRY_GLSL
#define TB_VM_ENTRY_GLSL
#define VM_NO_CLOSURES 1
#define VM_NO_RAYS 1
#define VM_SPEC_REGS 0
#define VM_SPEC_FAMILIES 1
#include "lib/surface.glsl"
#include "lib/vm.glsl"
// Tracing needs only alpha programs. For opaque scenes the driver can
// eliminate the interpreter, even for procedural geometry candidates.
layout(constant_id = 4) const bool SC_TRACE_ALPHA = true;
// Straight-through transmittance of a triangle for any-hit style tests; 0 = opaque
vec3 alphaProgram(uint inst, uint prim, vec2 b, vec3 D, float t, float width, uint flags) {
    if (!SC_TRACE_ALPHA) return vec3(0);
    Instance I = getInst(inst); Mesh m = getMesh(I.mesh); Material M = getMat(instMaterial(I, m, prim));
    if (M.pcAlpha == NONE) return vec3(0);
    ShadeData s = loadSurface(inst, prim, b, D, t, width, F.shutterTime); s.pathFlags = flags; return clamp(vmAlpha(M.pcAlpha, s), vec3(0), vec3(1));
}
bool alphaPresent(uint inst, uint prim) { if (!SC_TRACE_ALPHA) return false; Instance I = getInst(inst); return getMat(instMaterial(I, getMesh(I.mesh), prim)).pcAlpha != NONE; }
#define ALPHA_PROGRAM(inst, prim, b, D, t, width, flags) alphaProgram(inst, prim, b, D, t, width, flags)
#define ALPHA_PRESENT(inst, prim) alphaPresent(inst, prim)
#endif
