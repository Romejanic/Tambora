"""Preview Animation: the frame range as a video, each frame rendered as the 3D viewport would (real time: one ray traced step on top of the frames before).
The scene's own render settings are changed while it runs and put back afterwards, also when it is cancelled, fails, or the file is saved meanwhile.
Where the graphics card can encode video, the library writes the file (Job.direct) and Blender only keeps the loop going, with a small picture of each frame; elsewhere Blender writes it.
Fast Animation (class Final): a final render of the frame range, as Render Animation does it, with the quickest settings that hold still; put back in the same way."""
import contextlib, os, pathlib, shutil, tempfile, time, types
import bpy
import numpy as np
from bpy.app.handlers import persistent
from .util import animated

STEPS, SETTLE = 2, 16  # samples per frame; for a frame that has nothing to build on (the first one, and after a cut)
FINE = (('tambora.tier', 'ULTRA'), ('tambora.animation', 'GATHER'), ('tambora.denoiser', 'AUTO'))  # Quality Fine: shared light, then Open Image Denoise
VIDEO = (('image_settings.media_type', 'VIDEO'), ('image_settings.file_format', 'FFMPEG'), ('image_settings.color_mode', 'RGB'), ('ffmpeg.format', 'MPEG4'), ('ffmpeg.codec', 'H264'), ('ffmpeg.constant_rate_factor', 'HIGH'), ('ffmpeg.ffmpeg_preset', 'REALTIME'), ('ffmpeg.audio_codec', 'AAC'))
FAST = (('use_motion_blur', False), ('use_compositing', False), ('use_sequencer', False), ('use_multiview', False), ('use_persistent_data', True), ('use_file_extension', True), ('use_overwrite', True), ('use_lock_interface', True))
QUICK = (('tambora.tier', 'ULTRA'), ('tambora.animation', 'STEADY'), ('tambora.denoiser', 'AUTO'), ('tambora.samples', 0), ('use_persistent_data', True))  # Fast Animation: Denoise Over Time, 8 samples and more where something changes
KEEP = 'image_settings.media_type', 'image_settings.file_format', 'image_settings.color_mode', 'image_settings.color_depth'  # in this order: each decides what the next one may be
SMALL, TABLE = 480, 64  # longer side of the picture in Blender's render window while the library writes the video; entries of the colour table along a side
DISPLAYS = 'sRGB', 'Rec.1886'  # the video is marked as BT.709, as Blender's own is for these
job = None  # the running preview or Fast Animation
broken = None  # why the library's video failed in the middle of one: the next previews are Blender's
last = {}  # path, frames and seconds of the last one


class Job:
    preview = True
    def __init__(self, scene):
        r = scene.render; self.uid, self.saved, self.finished, self.frames, self.start = scene.session_uid, None, False, 0, time.perf_counter()
        name = pathlib.Path(bpy.data.filepath).stem or 'untitled'; folder = os.path.dirname(bpy.path.abspath(r.filepath)) or bpy.app.tempdir
        self.base = os.path.join(folder, f'{name}_preview_'); self.video = f'{self.base}{scene.frame_start:04d}-{scene.frame_end:04d}.mp4'
        self.size = tuple(max(int(v * r.resolution_percentage / 100) // 2 * 2, 4) for v in (r.resolution_x, r.resolution_y))  # H.264 takes even sizes only
        k = min(1., SMALL / max(self.size)); self.small = tuple(max(round(v * k / 2) * 2, 4) for v in self.size)
        self.ctx = self.temp = None; self.direct = None  # what tbVideoOpen needs, if the library writes the video
        try: self.direct = self.prepare(scene); self.apply(scene)
        except Exception: self.clean(); raise

    def prepare(self, scene):
        why = unsuited(scene) or broken
        if not why:
            r = scene.render; k = 1000 if abs(r.fps_base * 1000 - round(r.fps_base * 1000)) < .01 else 100000
            d = dict(width=self.size[0], height=self.size[1], smallWidth=self.small[0], smallHeight=self.small[1], fpsNum=r.fps * k, fpsDen=max(round(r.fps_base * k), 1) * scene.frame_step)
            from . import context, engine
            try:
                s = engine.open_session('final', scene)
                try: s.ctx.video_test(**d)
                finally: context.release('final', s)  # the render takes it from there
                self.temp = tempfile.mkdtemp(prefix='tambora_preview_', dir=bpy.app.tempdir or None); return dict(d, table=look(scene, self.temp), sound=sound(scene, self.temp))
            except Exception as e: why = str(e)
        print(f'Tambora: Blender writes the preview video, which is slower: {why}', flush=True); return None

    def write(self, ctx):
        """The finished picture of a frame into the video; from the render thread. -> the small one, as half floats"""
        global broken
        try:
            if self.ctx is None: os.makedirs(os.path.dirname(self.video), exist_ok=True); ctx.video_open(self.video, **self.direct); self.ctx = ctx
            elif ctx is not self.ctx: raise RuntimeError('the graphics card was started again in the middle of the preview')
            a = ctx.video_frame()
        except Exception as e:
            if self.frames and 'video file' not in str(e) or 'encod' in str(e): broken = f'writing it on the graphics card failed before ({e})'  # not for a full disk or a folder that cannot be written
            raise
        self.frames += 1; return a

    def close(self):
        ctx, self.ctx = self.ctx, None
        try:
            if ctx is not None: ctx.video_close()  # (a context that is gone has finished its video itself)
        except Exception as e: print(f'Tambora: the end of the preview video is missing: {e}', flush=True)
        self.clean()

    def clean(self):
        if self.temp: shutil.rmtree(self.temp, ignore_errors=True); self.temp = None

    @staticmethod
    def at(scene, path): *a, name = path.split('.'); r = scene.render; return (scene.tambora if a == ['tambora'] else getattr(r, a[0]) if a else r), name

    def apply(self, scene):
        size = self.small if self.direct else self.size; new = [*FAST, *((*FINE, ('tambora.samples', scene.tambora.animation_samples)) if scene.tambora.animation_quality == 'FINE' else ()), *VIDEO, ('filepath', os.path.join(self.temp, 'small_') if self.direct else self.base)]
        self.put(scene, (*new, *([('ffmpeg.audio_codec', 'NONE')] if self.direct else ()), ('resolution_x', size[0]), ('resolution_y', size[1]), ('resolution_percentage', 100)), KEEP)

    def put(self, scene, new, first=()):
        self.saved = [(p, getattr(*self.at(scene, p))) for p in dict.fromkeys((*first, *(p for p, _ in new)))]
        try:
            for p, v in new: setattr(*self.at(scene, p), v)
        except Exception: self.restore(scene); raise

    def restore(self, scene):
        saved, self.saved = self.saved, None
        for p, v in saved or ():
            try: setattr(*self.at(scene, p), v)
            except (TypeError, AttributeError) as e: print(f'Tambora: could not put back {p} = {v!r}: {e}', flush=True)


class Final(Job):
    """Fast Animation: the scene's own output, size, motion blur and compositing."""
    preview = False
    def __init__(self, scene): self.uid, self.saved = scene.session_uid, None; self.apply(scene)
    def apply(self, scene): self.put(scene, QUICK)
    def close(self): pass


def unsuited(scene):
    """What only Blender's own writer does, or None."""
    r = scene.render
    if r.use_border and (r.border_min_x, r.border_min_y, r.border_max_x, r.border_max_y) != (0, 0, 1, 1): return 'a render region is set'  # one of the whole picture is none
    if r.pixel_aspect_x != r.pixel_aspect_y: return 'the pixels are not square'
    if r.use_stamp: return 'metadata is burned into the picture'
    if len([v for v in scene.view_layers if v.use]) != 1: return 'there are several view layers'
    if r.use_freestyle: return 'Freestyle draws lines'
    if scene.display_settings.display_device not in DISPLAYS: return f'the display is {scene.display_settings.display_device}'
    if animated(scene, 'view_settings', 'display_settings', 'render.image_settings'): return 'the colour management is animated'


@contextlib.contextmanager
def output(scene, **new):
    """Other image settings for a moment."""
    s = scene.render.image_settings; old = {k: getattr(s, k) for k in ('media_type', 'file_format', 'color_mode', 'color_depth', 'compression')}
    try:
        for k, v in new.items(): setattr(s, k, v)
        yield
    finally:
        for k, v in old.items(): setattr(s, k, v)

def look(scene, folder):
    """What Blender's colour management makes of scene colours: a table for tbVideoOpen, from a picture that Blender saves."""
    n = TABLE; q = ((512. * 4096 + 1) ** (np.arange(n) / (n - 1)) - 1) / 4096; a = np.ones((n, n, n, 4), np.float32); a[..., 0] = q; a[..., 1] = q[:, None]; a[..., 2] = q[:, None, None]; path = os.path.join(folder, 'look.png')
    im = bpy.data.images.new('Tambora look', n * n, n, float_buffer=True)  # in scene colours, whatever the working space is
    try:
        im.pixels.foreach_set(a.ravel())
        with output(scene, media_type='IMAGE', file_format='PNG', color_mode='RGB', color_depth='16', compression=0): im.save_render(path, scene=scene)
    finally: bpy.data.images.remove(im)
    im = bpy.data.images.load(path)
    try: im.colorspace_settings.name = 'Non-Color'; im.pixels.foreach_get(b := np.empty(n ** 3 * 4, np.float32))
    finally: bpy.data.images.remove(im)
    return np.ascontiguousarray(b.reshape(n, n, n, 4)[..., :3])

def sound(scene, folder):
    """The scene's sound over the frame range as an AAC file, or None if it has none."""
    se = scene.sequence_editor
    if not any(o.type == 'SPEAKER' for o in scene.objects) and not (se and any(s.type in ('SOUND', 'SCENE') for s in se.strips_all)): return None
    f = scene.render.ffmpeg; path = os.path.join(folder, 'sound.aac')
    try:
        with bpy.context.temp_override(scene=scene): bpy.ops.sound.mixdown(filepath=path, check_existing=False, container='AAC', codec='AAC', format='F32', mixrate=f.audio_mixrate, bitrate=f.audio_bitrate, channels=f.audio_channels)
        return path if os.path.getsize(path) else None
    except Exception as e: print(f'Tambora: the preview has no sound: {e}', flush=True); return None


def running(scene): return job is not None and job.preview and job.uid == scene.session_uid
def scene_of(j): return next((s for s in bpy.data.scenes if s.session_uid == j.uid), None)


def finish():
    """Puts the settings back. On the main thread, once the render is over."""
    global job
    j, job = job, None
    if j is None: return
    j.close(); s = scene_of(j)
    if s is not None: j.restore(s)
    if not j.preview: return
    last.clear(); last.update(path=j.video, frames=j.frames, seconds=time.perf_counter() - j.start)
    if j.frames: print(f'Tambora: preview of {j.frames} frames in {last["seconds"]:.1f} s: {j.video}', flush=True)


def _later():  # Blender calls the render handlers before the job has really ended
    if job is None: return None
    if bpy.app.is_job_running('RENDER'): return .1
    finish(); [a.tag_redraw() for w in bpy.context.window_manager.windows for a in w.screen.areas if a.type == 'PROPERTIES']; return None

@persistent
def _ended(scene, *_):
    if job is not None and not bpy.app.background and not bpy.app.timers.is_registered(_later): bpy.app.timers.register(_later, first_interval=.1)
@persistent
def _save_pre(*_):
    if job is not None and (s := scene_of(job)) is not None: job.restore(s)
@persistent
def _save_post(*_):
    if job is not None and (s := scene_of(job)) is not None and job.saved is None: job.apply(s)
@persistent
def _load_pre(*_):
    global job
    if job is not None: job.close()
    job = None


class _Animation:
    make, extra = Job, {}
    @classmethod
    def poll(cls, context): return context.scene.render.engine == 'TAMBORA' and context.scene.camera is not None and job is None and not bpy.app.is_job_running('RENDER')
    def done(self): pass

    def execute(self, context):
        global job
        job = self.make(context.scene)
        try: r = bpy.ops.render.render(animation=True, scene=context.scene.name)
        finally: finish()
        self.done(); return r

    def invoke(self, context, event):
        global job
        if bpy.app.background: return self.execute(context)
        job = self.make(context.scene)
        try: r = bpy.ops.render.render('INVOKE_DEFAULT', animation=True, scene=context.scene.name, **self.extra)
        except Exception: finish(); raise
        if 'RUNNING_MODAL' not in r: finish()
        return {'FINISHED'} if 'RUNNING_MODAL' in r else r


class TAMBORA_OT_fast_animation(_Animation, bpy.types.Operator):
    bl_idname = 'tambora.fast_animation'; bl_label = 'Fast Animation'; make, extra = Final, dict(use_viewport=True)
    bl_description = 'Render Animation with the fastest settings for a finished film: Ultra Speed, 8 samples a frame and up to 32 where the light changes or something comes into view, noise removed with the help of the frames before, and Persistent Data. Output, resolution, motion blur and compositing are those of the scene; your render settings stay as they are'


class TAMBORA_OT_preview_animation(_Animation, bpy.types.Operator):
    bl_idname = 'tambora.preview_animation'; bl_label = 'Preview Animation'
    bl_description = 'Render the frame range to a video as fast as the viewport: ray traced lighting that builds up from frame to frame (Quality Fine: slower, close to a final render). For checking timing, camera and light, not for final use: it can flicker, fast motion can trail, and there is no motion blur or compositing. The video goes next to the render output; your render settings stay as they are'
    def done(self): self.report({'INFO'}, f'Preview: {last["path"]}')


class TAMBORA_OT_preview_play(bpy.types.Operator):
    bl_idname = 'tambora.preview_play'; bl_label = 'Play Preview'; bl_description = 'Open the last preview video'
    @classmethod
    def poll(cls, context): return job is None and os.path.exists(last.get('path', ''))
    def execute(self, context): return bpy.ops.wm.path_open(filepath=last['path'])


class _Beside:
    """The layout of Blender's Render menu, with Fast Animation right after Render Animation."""
    def __init__(self, layout): self.__dict__.update(real=layout, placed=False)
    def __getattr__(self, name): return getattr(self.real, name)
    def __setattr__(self, name, value): setattr(self.real, name, value)
    def operator(self, name, *a, **k):
        p = self.real.operator(name, *a, **k)
        if name == 'render.render' and k.get('icon') == 'RENDER_ANIMATION': self.place()
        return p
    def place(self):
        if not self.placed: self.real.operator('tambora.fast_animation', icon='RENDER_ANIMATION'); self.__dict__['placed'] = True

def _render_menu(self, context):
    if context.engine != 'TAMBORA': return _render_menu.was(self, context)
    l = _Beside(self.layout); _render_menu.was(types.SimpleNamespace(layout=l), context); l.place()

def _menu(self, context):
    if context.engine == 'TAMBORA': self.layout.operator('tambora.preview_animation', icon='RENDER_ANIMATION')


HANDLERS = dict(render_complete=_ended, render_cancel=_ended, save_pre=_save_pre, save_post=_save_post, save_post_fail=_save_post, load_pre=_load_pre)

def register():
    for c in (TAMBORA_OT_fast_animation, TAMBORA_OT_preview_animation, TAMBORA_OT_preview_play): bpy.utils.register_class(c)
    for k, f in HANDLERS.items(): getattr(bpy.app.handlers, k).append(f)
    bpy.types.TOPBAR_MT_render.append(_menu)  # (from here on the menu is a list of functions, Blender's own first)
    f = bpy.types.TOPBAR_MT_render.draw._draw_funcs; _render_menu.was = f[0]; f[0] = _render_menu

def unregister():
    finish(); bpy.types.TOPBAR_MT_render.remove(_menu); f = bpy.types.TOPBAR_MT_render.draw._draw_funcs
    if _render_menu in f: f[f.index(_render_menu)] = _render_menu.was
    for k, f in HANDLERS.items():
        if f in getattr(bpy.app.handlers, k): getattr(bpy.app.handlers, k).remove(f)
    for c in (TAMBORA_OT_preview_play, TAMBORA_OT_preview_animation, TAMBORA_OT_fast_animation): bpy.utils.unregister_class(c)
