#!/bin/sh
# glslang, SPIRV-Tools and SPIRV-Headers for compiled materials (CMakeLists.txt, TAMBORA_SHADERCOMP): the tag of the Vulkan SDK whose glslc builds the shaders
set -e; d=${1:-$(dirname "$0")/../../../tools/shadercomp}; mkdir -p "$d"
for r in glslang SPIRV-Tools SPIRV-Headers; do [ -d "$d/$r" ] || git -c advice.detachedHead=false clone -q --depth 1 --branch vulkan-sdk-1.4.370.0 https://github.com/KhronosGroup/$r.git "$d/$r"; done
