# Material VM

`addon/tambora/vm.py` compiles Blender node trees (materials, worlds, lights) to 32-bit words, `shaders/lib/vm.glsl` interprets them. Opcode numbers, operand lists and word counts live only in `shaders/shared/vm_ops.h`; `vm.py` parses that file (the add-on package must ship `vm_ops.h` next to `vm.py`, plus `vm_data.npz`).

## Encoding
One program per entry point, ends with `OP_END`. Every line of `vm_ops.h` reads `// dst | operands | imm`: number of result registers, component count of each operand, number of extra words.

- **P-form** (everything except `OP_CL_*`): word 0 = `op | dst<<8 | mode<<16 | words<<24` (words = total length); then `ceil(operands/4)` words of operand registers, one byte each, first operand in the low byte; then the **constant block**, one float per component of *every* operand in order; then the immediates.
- **C-form** (`OP_CL_*`): word 0 = `op | weight<<16 | 0xff<<24`, word 1 = `mode<<24`; then operand registers, constant block and immediates as above. Weight register 255 = weight 1. `OP_CL_PRINCIPLED` always has 10 operand words (32 operands, rest 255).
- **Operand 255** = take the value from the constant block. Constants need no register and no dispatch. Other values are the first of 1 or 3 consecutive registers.
- **Registers:** `float R[VM_REGS]`, at most 255. Operands are read before results are written, so a result may overwrite its own operands.
- **`OP_END`** has five words: the instruction and a mask of 128 bits, one per opcode that this program holds *or would hold with other values in the same sockets* (a factor that is 0 at the moment folds its Mix away; `Builder.might`). The library reads the opcodes from the code itself and adds the mask (`follow` in `src/scene/scene.cpp`); a program without it (length 1) still runs.
- **`OP_JZERO`:** mode byte = register; skips `word 1` words, counted from the next instruction, when the register is <= 0. No backward jumps.
- **Tables** are appended to the program and shared between entry points. An immediate that points to a table holds the distance in words **from itself** to the table, so a program can be placed anywhere in the code buffer and nothing has to be relocated.
- **Names** (attributes, UV maps, AOVs) are 32-bit FNV-1a hashes of the UTF-8 name. 0 = active UV map.
- **Bump:** the height subgraph is emitted three times; the coordinate sources (`OP_GEOM`, `OP_ATTR`, `OP_TEXCOORD`) carry the shift in mode bits 6-7 (0 centre, 1 along dPdx, 2 along dPdy) and the filter width as an immediate. Displacement rendered as bump ends in `OP_SETNORMAL`, before everything that reads the normal.
- **Displacement program**: runs once per vertex in `displace.comp` (attributes, normal and position of the undisplaced surface, first triangle of a shared vertex decides the material). Method "Displacement and Bump" appends the bump to the surface program: `OP_SETNORMAL` mode 1 switches the position, normal and derivatives to the undisplaced surface, mode 0 ends this and sets the bumped normal. Subsurface method 3 of the principled closure is `RANDOM_WALK_LEGACY`.
- **Closure without a normal:** takes the normal `OP_SETNORMAL` left, not the smooth one.
- **Unsupported nodes** never produce pink or black: the closest plausible value passes through and `Program.warnings` says so.

Modes (operation numbers) are the index in the lists at the top of `vm.py` (`MATH_OPS`, `VMATH_OPS`, `MIX_OPS`, ...); bit fields are documented per opcode in `vm_ops.h`.

## OP_CL_PRINCIPLED
Operands in order (offset in the constant block): BaseColor 0(3), Metallic 3, Roughness 4, IOR 5, Alpha 6, DiffuseRoughness 7, SubsurfaceWeight 8, SubsurfaceRadius 9(3), SubsurfaceScale 12, SubsurfaceIOR 13, SubsurfaceAniso 14, SpecularLevel 15, SpecularTint 16(3), Anisotropic 19, AnisoRotation 20, Transmission 21, DispersionScale 22, DispersionAbbe 23, CoatWeight 24, CoatRoughness 25, CoatIOR 26, CoatTint 27(3), SheenWeight 30, SheenRoughness 31, SheenTint 32(3), EmissionColor 35(3), EmissionStrength 38, ThinFilmThickness 39, ThinFilmIOR 40, Normal 41(3), CoatNormal 44(3), Tangent 47(3).
`mode`: bit0 multiscatter GGX, bits1-2 subsurface method (0 Burley, 1 random walk, 2 random walk skin), bit3 thin wall. A connected Thin Wall input emits the closure twice, weighted by the switch. A zero normal or tangent means "not connected".

## Tables
- **Ramp:** count x rgba. **Curves:** count x rgb over [min, max]. **Object matrix:** 12 floats, world to object, row-major 3x4. **CIE:** 81 x XYZ.
- **UDIM:** `count, (tile number, image word)...`. **IES:** `h count, v count, h angles, v angles (radians), intensity[h][v]`.
- **Image word:** `texture id (16) | sampler<<16 (3) | decode sRGB in the shader<<19 | alpha op<<20 (0 none 1 multiply 2 divide) | cubic<<22 | clip<<23 | opaque<<24 | the sampler decodes sRGB<<25`. Each UDIM tile entry is a complete image word.
- **Sky:** word 0 = type. 0 Preetham / 1 Hosek-Wilkie: `phi, theta, radiance[3], config[3][9]`. 2 (single and multiple scattering): `sun bottom XYZ, sun top XYZ, elevation, rotation, angular diameter (-1 = no disc), intensity, -horizon angle, w, h, 0, 0`, then w x h XYZ texels, row 0 at the bottom. Default 256 x 128 = 384 KB of code.

## Program (what the exporter gets)
`compile_material(material)`, `compile_world(world)`, `compile_light(light)`; all take optional `image_slot` and `scene`. `None` compiles Blender's default surface. A light without nodes, or whose nodes only emit 1, has no surface program.
- `code`; `pcSurface`, `pcAlpha`, `pcVolume`, `pcDisplace` (offset or None; also `entries`); `flags` (`MAT_*`); `maxLobes`; `ior`; `registers`; `families` (OR over the scene for `VM_FAMILIES`); `uses_rays` (AO, bevel, raycast); `emission` (constant emitted radiance or None); `warnings`; `aovs`; `ies`; `volume_attributes`; `time_dependent`.
- `images`: `(image, image_user, word[, tile])`: the low 16 bits of `code[word]` receive the texture id. With `image_slot(image, image_user, colorspace, interpolation, extension, projection) -> (slot or [(tile, slot)...], flags)` the list stays empty; flags: 1 decode sRGB in the shader, 2 texture is premultiplied, 4 opaque.
- `objects`: `(object, word)`: `code[word:word + 12]` holds the world-to-object matrix; refresh it when the object moves.
- `attributes`: `(name, kind)`, kind 0 geometry 1 object 2 instancer. Names with a meaning: `''` active colour attribute (exported as `.active_color`), `.generated` Generated coordinates are used (export `.orco`, rest positions in object space, when the mesh is deformed), `<uv map>.tangent` (`.tangent` for the active map): MikkTSpace tangent xyz + sign per corner, optional, the triangle's UV gradient is used without it. `@pointiness` and `@island` are optional floats (Geometry node). Point Info reads `position` and `radius` as point attributes.
- Object and Instancer attributes (kind 1, 2) are looked up as `@object:name` / `@instancer:name` in a table with one row per instance (`tbInstanceAttributes`, `export/instance_attrs.py`), meshes stay shared. A name the table lacks is searched on the mesh.
- `volume_attributes`: grids the volume program reads (Principled Volume always lists its density attribute). `MAT_HOMOGENEOUS_VOLUME` only describes the material: an object that has one of the listed grids is heterogeneous.

Upload rules the compiler assumes (they reproduce Cycles, which applies alpha to the encoded colour and decodes sRGB last):
- 8-bit sRGB, linear and data images: **pixels unchanged** for every alpha mode. sRGB is either decoded by the sampler (filters linear values, slightly softer than Cycles at texel scale) or, with resolver flag 1 and a UNORM format, by the shader (exactly Cycles).
- 16-bit and float images marked sRGB: the encoded values as float with resolver flag 1; the shader decodes. All other colour spaces: linear Rec.709. For both, alpha mode Straight multiplies the colour by alpha **also for float images**; Premultiplied, Channel Packed and None leave it alone.
- UDIM: negative coordinates truncate towards tile 1001, missing tiles are magenta, as is an image node without an image or with a missing file (as in Cycles).

## Entry points of vm.glsl
`vmSurface(pc, sd, b)`, `vmAlpha(pc, sd) -> transparency rgb`, `vmVolume(pc, sd) -> VolumeCoeffs {sigmaA, sigmaS, emission, phase, p0, p1}`, `vmDisplace(pc, sd) -> world offset`, `vmBackground(pc, sd)`, `vmLight(pc, sd) -> radiance`. Every call inlines the interpreter: use one per shader. World and light programs are surface programs that only emit, so `vmSurface` + `b.emission` works for them as well.

What the caller fills in `ShadeData` beyond surfaces:
- **World:** `inst = prim = mesh = NONE`, `N = I = -direction`.
- **Light:** `inst = mesh = NONE`, `prim` = light id, `bary` = position on the light (Parametric, UV), `Pobj` = position and `Nobj` = normalized direction from the light to the receiver, both in the **light's object space** (gobos through Texture Coordinate Normal/Object, IES profiles), `rayLength` = distance.
- **depth** is the bounce count; the VM adds the extra bounce that Cycles reports for worlds, lights and shadow rays.

Compile-time switches (define before including): `VM_NO_CLOSURES` (alpha, volume, displacement shaders; does not need bsdf.glsl), `VM_EMISSION_ONLY`, `VM_NO_RAYS`, `VM_NO_NOISE_NODES`, `VM_NO_GABOR`, `VM_VOLUME_ATTR(hash, missing, sd)`, `VM_AOV(hash, color, value)`; see the head of `vm.glsl`.
Without `VM_NO_RAYS` the includer defines `VmHit vmTraceHook(uint kind, vec3 P, vec3 N, vec3 dir, float dist, uint samples, uint flags, const ShadeData sd)` (kinds `VM_RAY_AO`, `VM_RAY_BEVEL`, `VM_RAY_CAST`).

Specialization constants (ids in the kernels; the test kernel has them from 20 on, see the head of `vm.glsl`): `VM_REGS` (largest `Program.registers`, rounded up to a multiple of 32), `VM_FAMILIES` (OR of `Program.families`; `VF_*` in `vm.glsl`, `VF` in `vm.py`) and `VM_OPS0..3`, one bit per opcode (`VO(op)`; every case of the interpreter is in such an `if`). A program run with a missing family or opcode reads stale registers, so never pass less than the union.
**Which opcodes a kernel gets** (`Scene::specOf`): those that can run from the entry points this kernel calls, found by walking each program from its entry (`reachOf`): surfaces, alpha, the surfaces behind tinted shadows, volumes, displacement. A kernel that only asks for transparency therefore holds no closures and none of the nodes that only the surface needs, and compiles about four times faster. The add-on knows which opcodes a file uses; the first edit that brings in another one asks for all of them once (`tbShadersFloor`), so that building a material does not compile again with every new kind of node.

The renderer uses the low 14 bits of `Program.families` for VM node families. Bit 15 indicates that bit 14 and bits 16–31 carry complete feature information. Bit 14 requests general noise evaluation. It can be left clear when every Noise Texture uses normalized 3D fBM with zero distortion. Bits 16–31 describe all optional BSDF features used by the program (`BF_*` in `vm_ops.h`). A linked input keeps its feature enabled unless the compiler folds it to zero. The renderer enables general noise and all BSDF features for a program without bit 15 before computing the scene union, including when mixing older and newer programs.

## BSDF calls
The VM needs exactly this from `shaders/lib/bsdf.glsl`. `shaders/lib/bsdf_record.glsl` is the test double with the same interface; `vm_test.comp` includes it before `vm.glsl` and keeps working with the real library in place. Keep `Principled` and `CL_*` identical in both.
```glsl
void bsdfInit(out Bsdf b, vec3 Ng, bool entering);
Principled principledDefault();
void bsdfAddClosure(inout Bsdf b, uint cl, vec3 weight, Principled p, vec4 x, vec3 wo);  // one call site for every closure except the ones below
void bsdfAddSss(inout Bsdf b, vec3 weight, vec3 color, vec3 N, vec3 radius, float ior, float anisotropy, float alpha, uint method, vec3 wo);
void bsdfAddTransparent(inout Bsdf b, vec3 weight);
void bsdfAddHoldout(inout Bsdf b, float weight);
vec3 hairSigmaFromColor(vec3 color, float radialRoughness);
vec3 hairSigmaFromMelanin(float eumelanin, float pheomelanin);
```
plus `b.emission`, `struct Principled` and the constants `CL_DIFFUSE, CL_TRANSLUCENT, CL_GLOSSY, CL_F82, CL_CONDUCTOR, CL_GLASS, CL_REFRACT, CL_SHEEN, CL_VELVET, CL_TOON_D, CL_TOON_G, CL_HAIR_R, CL_HAIR_T, CL_CHIANG, CL_PRINCIPLED`. Use of `p` and `x` per closure:

| closure | p | x |
|---|---|---|
| DIFFUSE, TRANSLUCENT | baseColor, roughness, N | |
| GLOSSY, GLASS, REFRACT | baseColor, roughness, anisotropic, anisoRotation, N, T, mode bit0 multiscatter; ior, filmNm, filmIor | |
| F82 / CONDUCTOR | as GLOSSY; baseColor = base colour / n, specTint = edge tint / k; filmNm, filmIor | |
| SHEEN, VELVET | baseColor, roughness, N | |
| TOON_D, TOON_G | baseColor, N | size, smooth |
| HAIR_R, HAIR_T | baseColor, roughness (u), T along the fibre | roughness v, offset |
| CHIANG | baseColor = absorption, roughness, ior, T | radial roughness, offset, h, coat |
| PRINCIPLED | everything, mode as above | |

## Test bench
`tbTestVm` (`include/tambora.h`, `src/vm_test.cpp`, `shaders/passes/vm_test.comp`) runs one program over an image of a small brute-force traced mesh. `tests/test_vm_blender.py` runs inside Blender and compares every node and mode with Cycles, every closure parameter with its socket value (run kind 6, seven recorded values per run selected by `depth`) and, with `--scenes a.blend ...`, compiles and runs all programs of real files; `tests/vm_sheets.py` draws the contact sheets in `tests/results/vm/`.
