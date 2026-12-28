"""Camera-only renders from a snapshot of Blender's evaluated final render scene.

Use on Blender's main thread. The context manager renders the initial frame through
Blender, then keeps the native scene. Later calls change only the camera transform.
"""
import copy
import threading

import bpy

from . import binding as B
from .export.camera import rigid


_pending = None


def _capture(scene, session, settings):
    """Called after a successful final render. Transfer ownership away from the engine."""
    job = _pending
    if job is None or job._uid != scene.session_uid or job._session is not None:
        return False
    st = B.make('tbSettings')
    # Copy numeric configuration only. AOV pointers are owned by the render callback.
    for key, _ in settings._fields_:
        if key not in ('aovHashes', 'aovCount', 'aovValueMask', 'cryptoLevels', 'lightGroupCount', 'passMask'):
            setattr(st, key, getattr(settings, key))
    st.passMask = 1
    job._settings = st
    job._seed = st.seed
    job._view = session.exporter.view
    job._session = session
    return True


class CameraSequence:
    """A frozen scene. render(matrix_world) returns a new linear RGBA float array, bottom row first.

    Call render(..., cut=True) at a discontinuous camera cut. Exit the context and
    capture again after edits to lighting, materials, geometry or lens settings.
    """
    def __init__(self):
        self._session = None
        self._frame = 0

    def __enter__(self):
        global _pending
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError('Capture the scene on the Blender main thread')
        if _pending is not None or self._session is not None or bpy.app.is_job_running('RENDER'):
            raise RuntimeError('A render is already active')
        scene = bpy.context.scene
        if scene.render.engine != 'TAMBORA' or scene.tambora.tier != 'PATH_PREVIEW':
            raise ValueError('Select Tambora and Path Preview in Render Properties')
        if scene.render.use_motion_blur or scene.render.use_multiview or sum(v.use for v in scene.view_layers) != 1:
            raise ValueError('CameraSequence needs one enabled view layer, one view and motion blur off')
        self._uid = scene.session_uid
        self._frame = 0
        _pending = self
        try:
            result = bpy.ops.render.render(write_still=False)
            if 'FINISHED' not in result or self._session is None:
                raise RuntimeError('The initial Tambora render did not complete')
        except BaseException:
            self.close()
            raise
        finally:
            _pending = None
        return self

    @property
    def matrix_world(self):
        return self._view.matrix.copy()

    def render(self, matrix_world, *, cut=False):
        if threading.current_thread() is not threading.main_thread() or self._session is None:
            raise RuntimeError('Use an active CameraSequence on the Blender main thread')
        s, st = self._session, self._settings
        view = copy.copy(self._view)
        view.matrix = rigid(matrix_world)
        s.exporter.move_camera(view)
        st.resetHistory = int(cut or not self._frame)
        st.frameIndex = self._frame
        st.seed = (self._seed + 7919 * self._frame) & 0xffffffff
        s.ctx.begin(st)
        s.ctx.samples(st.samples)
        s.ctx.end()
        pixels = s.ctx.read(B.TB_PASS_COMBINED, st.width, st.height, 4)
        self._frame += 1
        return pixels.reshape(st.height, st.width, 4)

    def close(self):
        if self._session is not None:
            self._session.close()
            self._session = None

    def __exit__(self, *exc):
        self.close()
