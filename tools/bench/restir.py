"""Time ReSTIR temporal reuse with and without scene motion.

Run with TAMBORA_LIB set to the library under test. Optionally save sample
frames with --save PATH and compare a second build with --compare PATH.
Example: python tools/bench/restir.py --save /tmp/reference.npz
"""
import argparse
import os
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tests/lib'))
from rt_scenes import many_lights, place
from scenes import B, Engine, gpu_lock


def measure(mask, frames):
    w, h = 1024, 576
    with patch.dict(os.environ, TAMBORA_RESTIR=str(mask)), Engine(validation=False) as engine:
        B.call('tbSetPassTiming', engine.h, 1)
        scene = many_lights(engine, aspect=w/h, n=96)
        sphere = np.array(scene.inst[-1].matrix).reshape(3, 4)
        previous = sphere.copy()
        for moving in (False, True):
            times = []
            for k in range(50):
                scene.camera((.01*k, -4.9, 1), (0, 0, 1), 30, w/h)
                if moving:
                    transform = sphere.copy()
                    transform[0, 3] += np.sin(k/6) * .5
                    place(scene, -1, transform, previous)
                    previous = transform
                image = scene.render(w, h, tier=2, samples=1, seed=73, direct=2, indirect=3,
                                     denoiser=0, maxBounces=4, frameIndex=k, resetHistory=int(k == 0))
                if k in (4, 21, 39, 49):
                    frames[f'mask{mask}_motion{int(moving)}_frame{k}'] = image[..., :3].copy()
                if k >= 10:
                    t = {key: value[0] for key, value in scene.timings().items()}
                    times.append((t['temporal reuse'] + t.get('reused visibility', 0),
                                  t.get('partners', 0), t.get('sample duplicates', 0), sum(t.values())))
            print(mask, 'camera+object' if moving else 'camera', *(f'{x:.4f}' for x in np.median(times, axis=0)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument('--save', type=Path, help='Write sampled frames to a .npz archive')
    options.add_argument('--compare', type=Path, help='Require exact equality to saved frames')
    args = parser.parse_args()
    frames = {}
    print('mask motion temporal_ms partners_ms duplicates_ms all_passes_ms')
    with gpu_lock(exclusive=True):
        for mask in (0, 5):
            measure(mask, frames)
    if args.save:
        np.savez(args.save, **frames)
    if args.compare:
        with np.load(args.compare) as ref:
            for key, image in frames.items():
                np.testing.assert_array_equal(image, ref[key], err_msg=key)
        print(f'{len(frames)} frames match exactly')


if __name__ == '__main__':
    main()
