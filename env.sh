# source me: tool paths + validation layer for tests
TB_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TB_SDK="$TB_ROOT/../tools/sdk/1.4.370.0/x86_64"
export TB_ROOT TB_SDK VK_LAYER_PATH="$TB_SDK/share/vulkan/explicit_layer.d"
export VK_ICD_FILENAMES=/etc/vulkan/icd.d/nvidia_icd.json
export PATH="$TB_SDK/bin:$PATH" PY=/venv/main/bin/python BLENDER="$TB_ROOT/tools/blender16"
export TAMBORA_OIDN3=${TAMBORA_OIDN3:-$(readlink -f "$TB_ROOT/../tools/oidn3/linux/libOpenImageDenoise3.so")}  # packages have it beside the library (tools/package_win.py)
export TAMBORA_SHADER_CACHE_MB=20000  # several versions share the cache here; users get 4 GB
export __GL_SHADER_DISK_CACHE_SIZE=${__GL_SHADER_DISK_CACHE_SIZE:-8589934592}  # the driver's own store (NVIDIA, Linux): with the usual 1 GB the test suites push each other's shaders out, and every run compiles them again
