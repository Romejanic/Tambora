// Specialization constants shared by every shader that runs material programs; values from Scene::specOf, in this order: registers, families, lobes, BSDF features,
// alpha programs exist (lib/vm_entry.glsl), opcodes 0-31, 32-63, 64-95, 96-127 (lib/vm.glsl).
#ifndef TB_SPEC_GLSL
#define TB_SPEC_GLSL
#include "shared/vm_ops.h"
#define VM_SPEC_REGS 0
#define VM_SPEC_FAMILIES 1
#ifndef MAX_LOBES
layout(constant_id = 2) const uint SC_LOBES = 8u;
#define MAX_LOBES SC_LOBES
#endif
layout(constant_id = 3) const uint SC_BSDF_FEATURES = BF_ALL | BF_PORTALS;
#define BSDF_FEATURES SC_BSDF_FEATURES
#endif
