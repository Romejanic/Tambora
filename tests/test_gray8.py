"""Check the linear mask texture path against a four-channel Vulkan upload."""
import ctypes as C
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent / 'lib'))
from scenes import B, Engine, Scene, NONE, gpu_lock
from test_memory import uvquad


def check():
    with gpu_lock(), Engine() as engine:
        s = Scene(engine)
        mask = np.random.default_rng(123).integers(0, 256, size=(256, 256), dtype=np.uint8)
        rgba = np.repeat(mask[:, :, None], 4, axis=2)
        rgba[:, :, 3] = 255
        slot = C.c_uint32(s.image(rgba, mips=1))
        v, f, uv = uvquad(2)
        s.add(s.mesh(v, f, uv=uv), s.material(texture=slot.value))
        s.camera((0, -2, 5), (0, 0, 0))
        s.world((1., 1., 1.))
        def albedo():
            return s.render(96, 72, samples=1, passes=[24])[1][24][..., :3]
        ref = albedo()
        assert ref.std() > .01
        desc = B.make('tbImageDesc', format=B.TB_IMAGE_GRAY8, width=256, height=256, depth=1,
                      mips=1, data=mask.ctypes.data)
        B.call('tbImage', engine.h, C.byref(desc), C.byref(slot))
        assert slot.value != NONE
        got = albedo()
        print('Maximum albedo difference', np.abs(ref - got).max())
        assert np.array_equal(ref, got)
        assert engine.info().validationErrors == 0
    print('PASS gray8 texture')


if __name__ == '__main__':
    check()
