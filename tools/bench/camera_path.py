"""Blender worker for the moving-camera benchmark. See watch.py."""
import json
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'addon'))
import tambora
from tambora.sequence import CameraSequence


def save_image(arr, filename):
    h, w, _ = arr.shape
    image = bpy.data.images.new('Sequence comparison', width=w, height=h, alpha=True, float_buffer=True)
    try:
        image.alpha_mode = 'PREMUL'
        image.pixels.foreach_set(arr.ravel())
        image.save_render(str(filename), scene=bpy.context.scene)
    finally:
        bpy.data.images.remove(image)


def benchmark(out, samples, frames=24, warm=8):
    sc = bpy.context.scene
    r = sc.render
    r.engine = 'TAMBORA'
    sc.tambora.tier = 'PATH_PREVIEW'
    sc.tambora.samples = samples
    r.image_settings.file_format = 'PNG'
    out.mkdir(exist_ok=True, parents=True)
    start = time.perf_counter()
    times = []
    with CameraSequence() as seq:
        setup = time.perf_counter() - start
        base = seq.matrix_world
        for i in range(-warm, frames):
            # End at the exact scene camera for image comparisons.
            pose = base @ Matrix.Rotation((i - frames + 1) * .0008, 4, 'Y')
            t = time.perf_counter()
            arr = seq.render(pose)
            elapsed = (time.perf_counter() - t) * 1000.
            if i == -warm:
                first = arr
            if i >= 0:
                times.append(elapsed)
    if not np.isfinite(arr).all() or not arr[:, :, :3].any() or np.array_equal(first, arr):
        raise RuntimeError('Invalid or unchanged sequence')
    save_image(arr, out / f'preview_{samples}.png')
    record = dict(samples=samples, width=arr.shape[1], height=arr.shape[0], capture_seconds=setup,
                  warmup=warm, frame_ms=times, median_ms=float(np.median(times)), p95_ms=float(np.percentile(times, 95)))
    (out / f'preview_{samples}.json').write_text(json.dumps(record, indent=2) + '\n')
    print('SEQUENCE', samples, 'spp', record['median_ms'], record['p95_ms'], flush=True)


if __name__ == '__main__':
    tambora.register()
    folder, *counts = sys.argv[sys.argv.index('--') + 1:]
    for n in counts or ['1']:
        benchmark(Path(folder), int(n))
