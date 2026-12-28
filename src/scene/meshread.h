// Blender's meshes read natively: see tbReadMesh in tambora.h
#pragma once
#include "tambora.h"

namespace tb {
void readMesh(const tbReadMeshDesc& d, tbReadMeshOut& out);
void freeMesh(void* handle);
}
