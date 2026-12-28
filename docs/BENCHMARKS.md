# Benchmarks

RTX 5090, 1920 pixels wide. Each cell shows the time Cycles needs for the same quality, then Tambora's time.

## Quality tier

| Scene | Blender's default settings: Cycles / Tambora | | Scene kept in memory: Cycles / Tambora | |
|---|---|---|---|---|
| Barbershop (interior) | 15.5 s / 2.8 s | **5.6x faster** | 4.5 s / 1.3 s | **3.5x faster** |
| Classroom (interior) | 3.1 s / 0.99 s | **3.2x faster** | 1.2 s / 0.74 s | **1.7x faster** |
| Flat (interior) | 24.2 s / 21.0 s | **1.2x faster** | 2.5 s / 1.8 s | **1.3x faster** |
| BMW (car) | 1.9 s / 0.60 s | **3.2x faster** | 0.48 s / 0.54 s | 1.1x slower |
| Showroom (car) | 2.1 s / 1.0 s | **2.1x faster** | 0.72 s / 0.66 s | **1.1x faster** |
| Lone Monk (outdoor) | 9.1 s / 2.4 s | **3.8x faster** | 1.8 s / 0.98 s | **1.8x faster** |
| Pavilion (outdoor) | 2.7 s / 1.4 s | **1.9x faster** | 0.82 s / 1.1 s | 1.3x slower |

## Speed tier

| Scene | Blender's default settings: Cycles / Tambora | | Scene kept in memory: Cycles / Tambora | |
|---|---|---|---|---|
| Barbershop (interior) | 13.3 s / 1.8 s | **7.5x faster** | 2.3 s / 0.49 s | **4.7x faster** |
| Classroom (interior) | 2.7 s / 0.58 s | **4.7x faster** | 0.78 s / 0.41 s | **1.9x faster** |
| Flat (interior) | 23.0 s / 19.8 s | **1.2x faster** | 1.3 s / 0.75 s | **1.7x faster** |
| BMW (car) | 1.7 s / 0.33 s | **5.2x faster** | 0.30 s / 0.28 s | **1.1x faster** |
| Showroom (car) | 1.8 s / 0.76 s | **2.4x faster** | 0.43 s / 0.37 s | **1.2x faster** |
| Lone Monk (outdoor) | 8.0 s / 1.6 s | **4.9x faster** | 0.68 s / 0.41 s | **1.7x faster** |
| Pavilion (outdoor) | 2.4 s / 0.83 s | **2.9x faster** | 0.49 s / 0.45 s | **1.1x faster** |

The Speed tier is a little softer in fine texture than the Quality tier, so it is compared with Cycles at that lower quality.

## Animation

A 22-second Full HD flight through the flat (660 frames) took 7 minutes 47 seconds, about 0.7 seconds a frame.

Seconds a frame in Full HD, scene kept in memory, pictures saved as PNG:

| Scene | Cycles, as the file is set | Tambora, Quality tier | Fast Animation |
|---|---|---|---|
| Lone Monk | 79.23 s (4096 samples, adaptive) | 1.20 s | 0.57 s |
| Barbershop | 31.01 s (800 samples) | 1.46 s | 0.54 s |
| Pavilion | 9.62 s (1000 samples) | 0.99 s | 0.37 s |
| Flat | 8.30 s (576 samples, adaptive) | 1.53 s | 0.51 s |
| Classroom | 3.01 s (300 samples) | 0.64 s | 0.29 s |
| Junk Shop | 2.22 s (240 samples) | 0.71 s | 0.30 s |

This table does **not** compare equal quality: Cycles uses the samples stored in each file, Fast Animation uses 8 to 32 and trades some fine detail for speed. Middle values of a few frames from the same camera flight (3 for Cycles and the Quality tier, 32 for Fast Animation). The chart in the README multiplies these times by 1,440 frames and leaves out Lone Monk, whose 4096 samples would hide all other bars.

**Viewport:** 36 frames a second in the Barbershop with the camera moving, 3D view of 2098 x 1264 pixels, Speed tier, upscaling on. **Preview Animation:** 624 Full HD frames from several scenes in 33 seconds, scenes prepared and already loaded.

## Where Cycles is better

- **Some scenes when they stay in memory.** Quality tier: Cycles is faster in BMW (1.1x), Pavilion (1.3x).
- **The first render after opening a file.** Cycles was faster in every scene we timed, for example 17.9 s against 23.3 s in Barbershop.
- **Physically exact pictures.** Light through glass is simplified, and some scenes come out slightly brighter or darker than in Cycles.

## How it was measured

- Time from pressing render to the saved PNG, after warm-up renders, middle of three runs. Nothing in the scene changes between them, so neither
  engine has to go through it again.
- **Same quality** means the same remaining error after denoising. Each engine is measured against its own clean picture with 4096 samples, so neither is punished for looking
  slightly different. Cycles' time is read off between measured sample counts, with or without adaptive sampling, whichever is faster.
- Both engines use Open Image Denoise 2.5 on the graphics card, which runs on CUDA on NVIDIA cards. The viewport and Fast Animation use Open Image Denoise 3 on Vulkan. Cycles uses OptiX, its fastest setting on this card.
- **Blender's default settings:** "Persistent Data" is off, so Cycles loads the scene again for every render. Tambora keeps meshes and textures on the card by default.
- **Scene kept in memory:** "Persistent Data" is on for both.
- "Fast GI", a shortcut saved in the flat's file, is off in both. With it on, Cycles is about 1.3 times faster in that scene.
