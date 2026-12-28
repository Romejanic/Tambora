"""Exercise the opt-in tier 3 wavefront, including changes of tier and sample grouping."""
import os
from pathlib import Path
import sys
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).parent / 'lib'))
from scenes import B, Engine, gpu_lock
from test_denoise import still


def check():
    w, h = 127, 95  # partial work groups, unaligned per-stream offsets
    with gpu_lock(), Engine(validation=True) as engine, patch.dict(os.environ):
        scene = still(engine)
        B.call('tbSetPassTiming', engine.h, 1)
        def render(width, step, adaptive=False):
            os.environ['TAMBORA_STREAMS'] = str(width)
            image, passes = scene.render(w, h, samples=19, step=step, seed=7, passes=(1, 4, 9, 22, 26, 27),
                                         minSamples=8, noiseThreshold=.1 if adaptive else 0.)
            if width > 1:
                waves = scene.timings()['add to film'][1]
                assert waves == scene.samples if step == 1 else waves < scene.samples
            else:
                assert 'add to film' not in scene.timings()
            assert np.isfinite(image).all() and image[..., :3].max() > 0
            np.testing.assert_allclose(engine.info().samplesPerPixel, passes[27][..., 0].mean(dtype=np.float64))
            return {0: image, **passes}

        reference = render(8, 1)
        for width, step in ((8, 0), (3, 5), (16, 0)):
            output = render(width, step)
            for p in reference:
                np.testing.assert_array_equal(reference[p], output[p], err_msg=f'pass {p}, width {width}, step {step}')
        assert np.isfinite(scene.render(w, h, tier=0, samples=2)).all()
        assert 'add to film' not in scene.timings()
        np.testing.assert_array_equal(reference[0], render(8, 0)[0])
        # Per-path sums group floating-point additions differently from direct accumulation.
        np.testing.assert_allclose(reference[0], render(1, 0)[0], rtol=2e-5, atol=1e-6)
        adaptive = render(4, 1, True)
        grouped = render(4, 0, True)
        for p in adaptive:
            np.testing.assert_array_equal(adaptive[p], grouped[p])
        assert engine.info().validationErrors == 0
        print('PASS wide wavefronts, tier changes and adaptive sample boundaries')


if __name__ == '__main__':
    check()
