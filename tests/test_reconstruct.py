"""Run the Vulkan path preview checks with validation enabled."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent / 'lib'))
from scenes import Engine, Scene, gpu_lock
from test_denoise import cut, still, relerr


def check():
    w, h = 192, 144
    with gpu_lock(), Engine() as e:
        s = still(e)
        ref = s.render(w, h, samples=256)
        raw = s.render(w, h, samples=1)
        def frame(index, seed=0, reset=False):
            return s.render(w, h, samples=1, denoiser=7, frameIndex=index, seed=seed, resetHistory=int(reset))

        first = frame(0)
        assert np.array_equal(raw, s.read(26, w, h))
        assert np.array_equal(first, s.read(0, w, h))
        for i in range(1, 16):
            last = frame(i, seed=7919 * i)
        errors = [relerr(a, ref) for a in (raw, first, last)]
        print('Relative error for raw, single and accumulated preview', errors)
        assert errors[2] < errors[1] < errors[0]
        assert np.array_equal(frame(16, reset=True), first)
        assert np.array_equal(frame(19), first)
        assert not np.array_equal(frame(20, seed=1), frame(21, seed=1, reset=True))
        # Invalidating a look must also invalidate the history.
        s.world((.5, .4, .3), .5)
        changed = frame(22)
        assert np.array_equal(changed, frame(23, reset=True))
        s.lights[0].power *= .25
        relit = frame(24)
        assert not np.array_equal(relit, changed)
        assert np.array_equal(relit, frame(25, reset=True))
        # Switch size and enable adaptive sampling and extra passes.
        img, passes = s.render(127, 97, samples=8, step=3, denoiser=7, passes=(1, 2, 5, 26),
                               noiseThreshold=.1, minSamples=4, frameIndex=26)
        assert np.isfinite(img).all() and all(np.isfinite(a).all() for a in passes.values())
        s = Scene(e)
        cut(s)
        img = s.render(w, h, samples=2, flags=7, denoiser=7)
        raw = s.read(26, w, h)
        empty = raw[:, :, 3] == 0
        assert np.array_equal(img[:, :, 3], raw[:, :, 3])
        assert empty.any() and not img[empty].any()
        assert e.info().validationErrors == 0
    print('PASS path reconstruction')


if __name__ == '__main__':
    check()
