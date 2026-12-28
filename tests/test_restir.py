"""Check ReSTIR pass selection, still replay and moving camera history on odd-sized images."""
import os
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).parent / 'lib'))
from rt_scenes import many_lights, place
from scenes import B, Engine, gpu_lock


def check():
    w, h = 131, 99
    # Light lists and the still light cache can change the order of floating point sums.
    env = dict(TAMBORA_LIGHT_LISTS='0', TAMBORA_STILL_CACHE='0', TAMBORA_HALF_LIGHT='0')
    with patch.dict(os.environ, env), gpu_lock(), Engine(validation=True) as engine:
        os.environ.pop('TAMBORA_NO_REPLAY', None)
        B.call('tbSetPassTiming', engine.h, 1)
        scene = many_lights(engine, aspect=w / h, n=24)

        def draw(mask, samples, *, history=False, flags=False, direct=2, **kw):
            if flags:
                os.environ.pop('TAMBORA_RESTIR', None)
                kw['flags'] = 6 | ((mask & 1) << 26) | ((mask & 4) << 25)
            else:
                os.environ['TAMBORA_RESTIR'] = str(mask)
            if direct != 2:
                mask = 0
            image = scene.render(w, h, tier=2, samples=samples, seed=73, direct=direct, indirect=3,
                                 denoiser=0, maxBounces=4, **kw)
            assert image.shape == (h, w, 4) and np.isfinite(image).all(), (mask, kw)
            assert image[..., :3].mean() > 1e-5, (mask, kw)
            timings = scene.timings()
            expected = {'resampled shading': samples, 'partners': samples if mask & 1 else 0,
                        'temporal reuse': int(history), 'reused visibility': 0, 'sample duplicates': int(history and bool(mask & 4))}
            actual = {name: timings.get(name, (0, 0))[1] for name in expected}
            assert actual == expected, (mask, kw, actual, expected)
            assert engine.info().validationErrors == 0, (mask, kw)
            return image

        # Eight samples select still accumulation. The temporal flag has no effect here.
        still = {mask: draw(mask, 8) for mask in (0, 1, 4, 5)}
        assert not np.array_equal(still[0], still[1]), 'spatial partners did not affect any samples'
        with patch.dict(os.environ, TAMBORA_NO_REPLAY='1'):
            without_replay = draw(5, 8)
        for actual, reference in ((still[4], still[0]), (still[5], still[1]), (without_replay, still[5])):
            np.testing.assert_allclose(actual, reference, rtol=0, atol=2e-4 * float(reference.max()))

        np.testing.assert_array_equal(draw(1, 8, flags=True), still[1])
        np.testing.assert_array_equal(draw(5, 8, direct=1), draw(0, 8, direct=1))

        # Move the camera, then a sphere with a stationary camera. Consecutive live
        # frames produce and consume duplication maps, including after re-enabling bit 4.
        sphere = np.array(scene.inst[-1].matrix).reshape(3, 4)
        moved = sphere.copy()
        moved[0, 3] += .08
        steps = [(5, 0.), (5, .04), (5, .08), (5, .08), (0, .12), (4, .16), (4, .20),
                 (1, .24), (5, .28), (5, .32), (5, .36)]
        for index, (mask, x) in enumerate(steps):
            reset = index in (0, 8)
            if index == 9: w, h = 157, 113  # resizing must also drop the previous reservoirs
            if index == 3: place(scene, -1, moved, sphere)
            if index == 4: place(scene, -1, moved)
            scene.camera((x, -4.9, 1), (0, 0, 1), 30, w / h)
            draw(mask, 1, frameIndex=index, resetHistory=int(reset), history=not reset and index != 9)
            if index == 3: assert 'history confidence' in scene.timings()
        # At half resolution the table addresses blocks. Odd frame dimensions
        # leave a partial row and column, with one representative per block.
        with patch.dict(os.environ, TAMBORA_HALF_LIGHT='1'):
            w, h = 263, 259
            for index in range(3):
                draw(5, 1, flags=True, frameIndex=index, resetHistory=int(index == 0), history=index > 0)
                assert 'half resolution light: the others' in scene.timings()
    print('PASS ReSTIR masks, still replay, camera motion and history resets')


if __name__ == '__main__':
    check()
