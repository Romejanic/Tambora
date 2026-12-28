# Building Tambora

Most people do not need this: ready-made zips are on the [download page](https://github.com/ZDisket/Tambora/releases/latest).

## Linux

You need CMake 3.24, Ninja, a C++20 compiler, Python 3, git, Blender 5.3, and the [Vulkan SDK](https://vulkan.lunarg.com/sdk/home) 1.4.370.0.

```sh
git clone https://github.com/ZDisket/Tambora
cd Tambora
sh tools/shaderbuild/get_shadercomp.sh      # fetches the shader compiler sources into ../tools
cmake -B build -G Ninja -DTAMBORA_SDK=/path/to/vulkansdk/1.4.370.0/x86_64
ninja -C build
python3 tools/package.py --lib build/tambora.so --blender /path/to/blender
```

This writes `dist/tambora.zip`. Install it as the [README](../README.md#install) describes.

## Open Image Denoise 3

The denoiser of the 3D view and of animations comes from [its own project](https://github.com/ZDisket/oidn3-vulkan). Without it, Tambora uses simpler ones.
The easiest way to get it is from a ready-made zip: copy its folder `lib/oidn3` beside your `tambora.so`. You can also point the variable `TAMBORA_OIDN3` at `libOpenImageDenoise3.so`.

## NRD

Cards without fast cooperative matrices use NVIDIA's [NRD](https://github.com/NVIDIA-RTX/NRD) 4.18 in the 3D view and in Preview Animation. It is a separate library, `libNRD.so` or `NRD.dll`, beside Tambora's own, and a second build of it, `libNRD-noquads.so` or `NRD-noquads.dll` (`NRD_SUPPORTS_QUAD_INTRINSICS=OFF`), for drivers without `VK_KHR_compute_shader_derivatives`; the ready-made zips have both. Without it, a simple built-in filter takes over.

## Windows

The Windows library is cross-compiled on Linux with MinGW-w64, see `cmake/`.
