"""A warm Vulkan device must release all scene allocations, including bindless slots."""
import ctypes as C
import pathlib
import sys
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from scenes import B, Engine, Scene, gpu_lock, T, quad, sphere
from test_denoise import still


def shadow_transmission(engine):
    # Look down beside the blocker at the shadow from an off-axis point lamp.
    # Alternate opaque and alpha scenes, forcing the same device to change
    # the specialization used for ray traversal and shadow transmittance.
    def measure(alpha):
        s = Scene(engine)
        s.add(s.mesh(*quad(4)), s.material(base=(1, 1, 1), specular=0))
        if alpha:
            s.add(s.mesh(*quad(.52)), s.material(alpha=alpha), T(1, 0, 1))
        s.world((0, 0, 0))
        s.camera((0, 0, 4), (0, 0, 0), 6, 1, up=(0, 1, 0))
        s.light('point', T(2, 0, 2), radius=.01)
        frame = s.render(32, 32, samples=8, maxBounces=0)
        B.call('tbResetScene', engine.h)
        return float(frame[..., :3].mean())

    lit, opaque, half, again = [measure(a) for a in (0, 1, .5, 1)]
    assert lit > .01 and opaque < .01 * lit and again == opaque, (lit, opaque, again)
    assert .49 < half / lit < .51, (half, lit)


def deep_shadows(engine):
    """Cross the shader's six-hit batch boundary without losing any alpha layers."""
    def measure(layers, opaque=False):
        s = Scene(engine)
        s.add(s.mesh(*quad(4)), s.material(base=(1, 1, 1), specular=0))
        pane = s.mesh(*quad(.52))
        # Include real glass out of shot to select the transmission shader.
        s.add(pane, s.material(transmission=1., roughness=0.), T(4, 0, 1))
        alpha = s.material(alpha=.125)
        for i in range(layers):
            z = .7 + .045 * i
            s.add(pane, alpha, T(z, 0, z))
        if opaque:
            s.add(pane, s.material(), T(1.5, 0, 1.5))
        s.world((0, 0, 0))
        s.camera((0, 0, 4), (0, 0, 0), 6, 1, up=(0, 1, 0))
        s.light('point', T(2, 0, 2), radius=.01)
        frame = s.render(32, 32, samples=8, maxBounces=0, glassShadows=1)
        B.call('tbResetScene', engine.h)
        return float(frame[..., :3].mean())

    lit = measure(0)
    assert lit > .01
    for n in (1, 6, 7, 13):
        np.testing.assert_allclose(measure(n) / lit, .875 ** n, rtol=.01)
    assert measure(13, opaque=True) < lit * .001


def recycled(engine, base):
    """tbRecycleScene: named meshes and textures live on under their old ids, everything else goes; the picture is that of a new scene."""
    texture = np.random.default_rng(3).integers(0, 255, (64, 64, 4), np.uint8)

    def build(mesh=None, image=None):
        s = Scene(engine); image = s.image(texture) if image is None else image; mesh = s.mesh(*quad(2), uv=np.array([[0, 0], [1, 0], [1, 1], [0, 1]], np.float32)) if mesh is None else mesh
        s.add(mesh, s.material(texture=image, specular=0)); s.add(mesh, s.material(base=(.9, .1, .1), specular=0), T(.5, .2, 1, s=.3)); s.world((.5, .5, .5)); s.camera((0, 0, 4), (0, 0, 0), 40, 1, up=(0, 1, 0))
        s.light('point', T(2, 0, 2), radius=.1, color=(60, 60, 60)); return s, mesh, image, s.render(64, 64, samples=4).copy()

    def recycle(meshes, images):
        a, b = np.array(meshes, np.uint32), np.array(images, np.uint32); B.call('tbRecycleScene', engine.h, a.ctypes.data_as(U32), len(a), b.ctypes.data_as(U32), len(b)); return a.tolist(), b.tolist()
    U32 = C.POINTER(C.c_uint32); gone = 0xffffffff
    _, mesh, image, want = build(); held = None
    for _ in range(4):
        assert recycle([mesh, 999, mesh], [image, 999]) == ([mesh, gone, gone], [image, gone])  # unknown and repeated ids are refused
        left = engine.info().vramAllocated; assert left > base and held in (None, left), (base, held, left); held = left
        _, _, _, got = build(mesh, image); np.testing.assert_array_equal(want, got)
    assert recycle([mesh], []) == ([mesh], [])  # the texture's place is free again
    _, _, other, got = build(mesh); np.testing.assert_array_equal(want, got)
    assert recycle([mesh], [other]) == ([mesh], [other])
    assert recycle([mesh], [other]) == ([gone], [gone])  # a scene that was never finished hands nothing on
    assert engine.info().vramAllocated == base
    _, mesh, image, got = build(); np.testing.assert_array_equal(want, got); recycle([mesh], [image])
    B.call('tbResetScene', engine.h); assert engine.info().vramAllocated == base


def emitters_recycled(engine):
    """Raster tier: a recycled scene keeps its emissive triangles, grouped emitters and light table when the GPU evaluates the same emission
    again (scene.cpp, buildLights). Each picture equals that of a scene built from nothing, also after the emitter moves or changes."""
    U32 = C.POINTER(C.c_uint32)
    def build(mesh=None, at=0., strength=4.):
        s = Scene(engine); mesh = s.mesh(*sphere(16, .3)) if mesh is None else mesh; floor = s.mesh(*quad(3))
        s.add(floor, s.material(base=(.8, .8, .8), specular=0)); s.add(mesh, s.material(base=(.2, .5, .9), specular=0), T(-.6, 0, .5))
        for k in range(5): s.add(mesh, s.emission((1, .8, .5), strength if k == 0 else 4.), T(.7 + (at if k == 0 else 0), -1 + .5 * k, .9, s=.6))  # 5 x 6 tiles: more than later samples may draw, so the emitters' powers and places choose
        s.world((.02, .02, .02)); s.camera((0, -4, 3), (0, 0, 0), 40, 1)
        s.light('point', T(-1, 1, 2), radius=.1, color=(20, 20, 20)); return mesh, s.render(64, 64, tier=0, samples=8).copy()
    def recycle(mesh): a = np.array([mesh], np.uint32); B.call('tbRecycleScene', engine.h, a.ctypes.data_as(U32), 1, None, 0); return int(a[0])
    def fresh(**kw): B.call('tbResetScene', engine.h); _, p = build(**kw); B.call('tbResetScene', engine.h); return p
    want = {k: fresh(**kw) for k, kw in (('same', {}), ('moved', {'at': -1.5}), ('brighter', {'strength': 40.}))}
    assert np.abs(want['moved'] - want['same']).max() > .01 and np.abs(want['brighter'] - want['same']).max() > .01, 'the changes show'
    mesh, got = build(); np.testing.assert_array_equal(want['same'], got)
    for k, kw in (('same', {}), ('same', {}), ('moved', {'at': -1.5}), ('moved', {'at': -1.5}), ('brighter', {'strength': 40.}), ('same', {})):
        assert recycle(mesh) == mesh; _, got = build(mesh, **kw); np.testing.assert_array_equal(want[k], got, err_msg=k)
    B.call('tbResetScene', engine.h)


def main():
    with gpu_lock(), Engine(validation=True) as engine:
        base = engine.info().vramAllocated
        grid = np.ones((2, 2, 2), np.float32)
        for i in range(5):
            scene = Scene(engine)
            slot = scene.image(np.zeros((8, 8, 4), np.uint8))
            volume = scene.grid(grid)
            if i == 0: first_slots = (slot, volume)
            assert (slot, volume) == first_slots
            B.call('tbResetScene', engine.h)
            assert engine.info().vramAllocated == base
        for i in range(3):
            B.call('tbSetPassTiming', engine.h, int(i != 1))
            scene = still(engine)
            pixels = scene.render(128, 96, samples=8)
            assert np.isfinite(pixels).all() and pixels[..., :3].max() > 0
            assert ('shade' in scene.timings()) == (i != 1)
            if i == 0: reference = pixels.copy()
            np.testing.assert_array_equal(reference, pixels)
            B.call('tbResetScene', engine.h)
            assert engine.info().vramAllocated == base
            assert not scene.timings()
        shadow_transmission(engine)
        deep_shadows(engine)
        assert engine.info().vramAllocated == base
        recycled(engine, base)
        assert engine.info().vramAllocated == base
        emitters_recycled(engine)
        assert engine.info().vramAllocated == base
        assert engine.info().validationErrors == 0
        print('PASS scene reset, assets taken over, raster emitters kept when unchanged, device allocations, image slots, timings and deterministic output')


if __name__ == '__main__':
    main()
