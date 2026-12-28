"""bpy images -> textures.

Contract with the material compiler (docs/VM.md): 8-bit files stay 8-bit with unchanged values (format rgba8 or gray8 for single-channel linear data, `srgb` set when the file is sRGB encoded,
the sampler then decodes). Everything else becomes half float, or float when the range needs it, with premultiplied alpha: sRGB files keep their encoding
(`srgb` set, the shader decodes after alpha, as Cycles does), all other colour spaces become linear Rec.709.
Decoding runs on threads (OpenImageIO releases the GIL); bpy is only touched from the calling thread."""
import hashlib, os, re, tempfile, threading, concurrent.futures as cf
from collections import deque
import numpy as np
import bpy
from ..binding import TB_IMAGE_GRAY8
from ..util import uid
from . import dna
from .geometry import _digest

try: import zstandard as zstd  # bundled with Blender
except ImportError: zstd = None

LINEAR, SRGB = {'Linear Rec.709', 'scene_linear', 'Linear BT.709 I-D65', 'Linear'}, {'sRGB', 'sRGB OETF'}
_OIIO_EXT = {'.png', '.jpg', '.jpeg', '.exr', '.hdr', '.tif', '.tiff'}
_ocio = {}
MAX_SIZE = 16384


class ImageRef:
    """What the compiler needs to know about an uploaded image."""
    __slots__ = ('id', 'width', 'height', 'srgb', 'premultiplied', 'is_float', 'bytes', 'has_alpha', 'serial')  # serial: another number after every upload, under the same id too
    def __init__(self, id, w, h, srgb, pre, fl, nbytes, alpha, serial): self.id, self.width, self.height, self.srgb, self.premultiplied, self.is_float, self.bytes, self.has_alpha, self.serial = id, w, h, srgb, pre, fl, nbytes, alpha, serial


class Pixels:
    """Decoded image: bottom-up H x W x 4, or H x W x 1 for linear 8-bit grayscale."""
    def __init__(self, data, srgb=False, premul=False, has_alpha=None):
        self.data, self.srgb, self.premul = data, srgb, premul
        # Run this scan with the decoder on the worker thread, before serial uploads.
        self.has_alpha = has_alpha if has_alpha is not None else data.shape[2] == 4 and bool((data[..., 3] < (255 if data.dtype == np.uint8 else 1)).any())


def ocio_to_linear(rgba, space):
    """In place. False when the colour space is unknown to the active OCIO configuration."""
    try:
        p = _ocio.get(space)
        if p is None:
            import PyOpenColorIO as ocio
            path = os.environ.get('OCIO') or os.path.join(bpy.utils.system_resource('DATAFILES'), 'colormanagement', 'config.ocio')
            cfg = _ocio.get(path) or _ocio.setdefault(path, ocio.Config.CreateFromFile(path)); p = _ocio[space] = cfg.getProcessor(space, 'Linear Rec.709').getDefaultCPUProcessor()
        p.applyRGBA(rgba); return True
    except Exception: return False


def to_rgba(a, opaque):
    c = a.shape[2]
    if c == 4 and not opaque: return a
    r = np.empty((*a.shape[:2], 4), a.dtype); r[..., 3] = opaque or (255 if a.dtype == np.uint8 else 1)
    # Strided channel copies avoid a tiny three-component assignment for every pixel.
    for i in range(3): r[..., i] = a[..., i if c >= 3 else 0]
    if c == 2: r[..., 3] = a[..., 1]
    return r


def read_oiio(path):
    import OpenImageIO as oiio
    cfg = oiio.ImageSpec(); cfg.attribute('oiio:UnassociatedAlpha', 1); f = oiio.ImageInput.open(path, cfg)
    if not f: raise OSError(oiio.geterror() or f'cannot open {path}')
    try:
        s = f.spec()
        if not 1 <= s.nchannels <= 4 or s.depth > 1 or any('.' in n for n in s.channelnames): raise ValueError('layered image')
        fmt = s.format.basetype; t = oiio.UINT8 if fmt == oiio.UINT8 else oiio.HALF if fmt == oiio.HALF else oiio.FLOAT
        a = f.read_image(0, 0, 0, s.nchannels, t)
        if a is None: raise OSError(f.geterror())
        return a[::-1], path.lower().endswith(('.exr', '.hdr'))
    finally: f.close()


def read_packed(data, ext):
    """OpenImageIO has no memory reader in Python: a short-lived temporary file still beats decoding one image at a time under the GIL."""
    fd, path = tempfile.mkstemp(ext, 'tambora_')
    try:
        with os.fdopen(fd, 'wb') as f: f.write(data)
        return read_oiio(path)
    finally: os.unlink(path)


def read_imbuf(source):
    import imbuf
    ib = imbuf.load_from_buffer(source) if isinstance(source, (bytes, memoryview)) else imbuf.load(source)
    with ib.with_buffer() as b: a = np.array(b, copy=True)
    return a, ib.buffer_type == 'FLOAT'


def shrink(a, limit):
    """Halve with a box filter until the longer side fits."""
    while max(a.shape[:2]) > limit:
        h, w = max(a.shape[0] // 2, 1), max(a.shape[1] // 2, 1); sy, sx = min(a.shape[0], 2), min(a.shape[1], 2); b = a[:h * sy, :w * sx].reshape(h, sy, w, sx, a.shape[2])
        a = ((b.astype(np.uint16).sum((1, 3)) + sy * sx // 2) // (sy * sx)).astype(np.uint8) if a.dtype == np.uint8 else b.astype(np.float32).mean((1, 3)).astype(a.dtype)
    return np.ascontiguousarray(a)


def convert(a, linear, space, is_data, alpha, limit):
    """Raw file values -> Pixels, by the rules of Cycles (docs/VM.md). `linear`: the decoder delivers scene linear values (EXR, HDR, Blender float buffers).
    Straight multiplies by alpha, float images included; Premultiplied takes the values as they are; the other modes have nothing to do with alpha."""
    # Avoid expanding linear masks to four identical-size planes for transfer and sampling.
    if a.shape[2] == 1 and a.dtype == np.uint8 and (is_data or space in LINEAR):
        return Pixels(shrink(a, limit), premul=not is_data and alpha == 'PREMUL'), None
    no_alpha = a.shape[2] in (1, 3) or a.shape[2] == 4 and alpha == 'NONE'
    opaque = 255 if alpha == 'NONE' and a.dtype == np.uint8 else 1 if alpha == 'NONE' else 0; a = to_rgba(a, opaque); straight, premul = not is_data and alpha == 'STRAIGHT', not is_data and alpha == 'PREMUL'
    if a.dtype == np.uint8 and (is_data or space in LINEAR or space in SRGB): return Pixels(shrink(a, limit), srgb=not is_data and space in SRGB, premul=premul, has_alpha=False if no_alpha else None), None  # unchanged: the shader applies alpha to the encoded values
    err = None; f = a.astype(np.float32) / 255 if a.dtype == np.uint8 else a
    encoded = not is_data and space in SRGB
    if not is_data and not encoded and space not in LINEAR:  # converted without alpha
        f = np.ascontiguousarray(f, np.float32).copy(); w = np.where(f[..., 3:] > 0, f[..., 3:], 1)
        if premul: f[..., :3] /= w
        if not ocio_to_linear(f, space): err = f'Colour space "{space}" is unknown; image used as linear'
        if premul: f[..., :3] *= w
    if straight and (f[..., 3] != 1).any(): f = f.astype(np.float32); f[..., :3] *= f[..., 3:]
    f = shrink(f, limit)
    if f.dtype != np.float16 and not is_data and np.abs(f).max(initial=0) < 65504: f = f.astype(np.float16)
    elif f.dtype != np.float16: f = f.astype(np.float32, copy=False)
    return Pixels(f, encoded, straight or premul), err


class DecodeCache:
    """Keep a stable subset of losslessly compressed pixels until file load.
    FIFO eviction would miss every image on a large scene's next F12."""
    limit = 512 << 20

    def __init__(self):
        self.lock = threading.Lock()
        self.clear()

    def clear(self):
        with self.lock: self.items, self.size, self.full, self.generation = {}, 0, False, object()

    def get(self, key):
        with self.lock: entry = self.items.get(key)
        if entry is None: return
        data, shape, dtype, srgb, premul, alpha = entry
        try: a = np.frombuffer(zstd.ZstdDecompressor().decompress(data), dtype).reshape(shape)
        except (zstd.ZstdError, MemoryError): return
        return Pixels(a, srgb, premul, alpha)

    def put(self, key, px, generation):
        if self.full or px.data.nbytes > self.limit: return
        try: data = zstd.ZstdCompressor(level=1).compress(px.data)
        except (zstd.ZstdError, MemoryError): return
        cost = len(data) + 2048  # also budget for dict, key and metadata
        with self.lock:
            if generation is not self.generation or key in self.items: return
            if self.size + cost > self.limit or len(self.items) >= 4096:
                self.full = True; return
            self.items[key] = data, px.data.shape, px.data.dtype, px.srgb, px.premul, px.has_alpha
            self.size += cost


_cache = DecodeCache()


def _file_stamp(path):
    s = os.stat(path)
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def _decode(kind, src, ext, conv):
    """Cache only deterministic OIIO conversions, never Blender pixels or OCIO results."""
    generation = _cache.generation; key = None
    if zstd is not None and (conv[1] or conv[0] in LINEAR or conv[0] in SRGB):
        if kind == 'file':
            stamp = _file_stamp(src)
            with open(src, 'rb') as f: digest = hashlib.file_digest(f, 'sha256').digest()
        else: digest = hashlib.sha256(src).digest()
        key = digest, ext, conv
        hit = _cache.get(key)
        if hit is not None: return hit, None
    px, err = convert(*(read_oiio(src) if kind == 'file' else read_packed(src, ext)), *conv)
    if key is not None and not err and (kind != 'file' or _file_stamp(src) == stamp):
        _cache.put(key, px, generation)
    return px, err


def on_main_thread(fn, timeout=5.0):
    """Run fn on the main thread (needed for calls that use Blender's GPU context). None on timeout, e.g. when a script blocks the UI."""
    if threading.current_thread() is threading.main_thread() or bpy.app.background: return fn()
    done, out = threading.Event(), []
    def run():
        if not done.is_set():
            try: out.append(fn())
            finally: done.set()
    bpy.app.timers.register(run)
    ok = done.wait(timeout); done.set(); return out[0] if ok and out else None


def gpu_ready():
    """Background Blender has no GPU context until gpu.init(); image.gl_load() would crash without one."""
    if not bpy.app.background: return True
    import gpu
    try: gpu.init(); return True
    except Exception: return False


def sequence_frame(iuser, frame):
    """BKE_image_user_frame_get: scene frame -> file or movie frame."""
    n = max(iuser.frame_duration, 1); c = frame - iuser.frame_start + 1
    c = (c - 1) % n + 1 if iuser.use_cyclic else min(max(c, 1), n); return c + iuser.frame_offset


class ImageStore:
    def __init__(self, ctx, warn): self.ctx, self.warn, self.refs, self.state, self.limit, self.pending, self.sums, self.uploads = ctx, warn, {}, {}, 0, set(), {}, 0; self.packed = {}  # packed: digests of packed files, for one prefetch
    def key(self, image, iuser=None, frame=0, tile=0):
        seq = sequence_frame(iuser, frame) if iuser is not None and image.source in ('SEQUENCE', 'MOVIE') else 0
        return uid(image), seq, tile

    def _source(self, image, seq, tile):
        """('file', path) | ('bytes', data) | ('pixels', None) | ('movie', frame) | ('missing', path)"""
        if image.source in ('GENERATED', 'VIEWER') and not (image.source == 'GENERATED' and tile): return 'pixels', None
        path = bpy.path.abspath(image.filepath_raw or image.filepath, library=image.library)
        if image.source == 'MOVIE': return ('movie', seq) if image.packed_file or os.path.isfile(path) else ('missing', path)
        if image.is_dirty and image.source != 'TILED': return 'pixels', None
        if image.source == 'TILED':
            path = path.replace('<UDIM>', str(tile)).replace('<UVTILE>', f'u{(tile - 1001) % 10 + 1}_v{(tile - 1001) // 10 + 1}'); base = os.path.basename(path)
            for p in image.packed_files:
                if os.path.basename(p.filepath) == base: return 'bytes', bytes(p.packed_file.data)
        elif image.packed_file: a = dna.packed(image.packed_file); return 'bytes', bytes(image.packed_file.data) if a is None else a
        if image.source == 'SEQUENCE':
            m = list(re.finditer(r'\d+', os.path.basename(path)))
            if m: g = m[-1]; d, b = os.path.split(path); path = os.path.join(d, b[:g.start()] + str(seq).zfill(g.end() - g.start()) + b[g.end():])
        if os.path.isfile(path): return 'file', path
        return ('pixels', None) if image.has_data else ('missing', path)

    def _pixels(self, image):
        w, h = image.size; c = image.channels
        if not w or not h or not c: raise OSError('no pixels')
        had = image.has_data; a = np.empty(w * h * c, np.float32); image.pixels.foreach_get(a); a = a.reshape(h, w, c)
        if not had and not image.is_dirty: image.buffers_free()
        return (a, True) if image.is_float else ((a * 255 + .5).astype(np.uint8), False)

    def _jobs(self, requests, pool, depth):
        # Overlap copying packed bytes out of Blender with decoding, retaining only
        # a bounded number of pending images. Upload order still defines texture IDs.
        seen = set(); queue = deque()
        for image, iuser, frame in requests:
            if image is None: continue
            for tile in ([t.number for t in image.tiles] if image.source == 'TILED' else [0]):
                k = self.key(image, iuser, frame, tile)
                if k in seen: continue
                seen.add(k); kind, src, conv, st = self._meta(image, k)
                if self.state.get(k) == st: continue
                ext = os.path.splitext(src if kind == 'file' else image.filepath_raw or image.filepath)[1].lower()
                job = None
                if kind in ('file', 'bytes') and ext in _OIIO_EXT: job = pool.submit(_decode, kind, src if kind == 'file' else bytes(src), ext, conv)
                queue.append((k, image, kind, src, conv, st, job))
                if len(queue) >= depth: yield queue.popleft()
        while queue: yield queue.popleft()

    def prefetch(self, requests):
        for job in self.fetch(requests): cf.wait([job])

    def fetch(self, requests):
        """requests: (image, image_user or None, frame). Decode in parallel and upload on the calling thread. Yields the job it waits for (Exporter.steps)."""
        if not requests: return
        workers = min(16, os.cpu_count() or 4)
        pool = cf.ThreadPoolExecutor(workers)
        try:
            # the contents of packed files are looked at side by side, without a copy of them
            jobs = {}
            for image, _, _ in requests:
                if image is None or not image.packed_file or image.source in ('TILED', 'MOVIE', 'GENERATED', 'VIEWER') or uid(image) in jobs: continue
                a = dna.packed(image.packed_file)
                if a is not None: jobs[uid(image)] = pool.submit(lambda a=a: hashlib.sha256(a).digest())
            self.packed = {u: j.result() for u, j in jobs.items()}  # no turn for the window here: they read Blender's own memory
            for k, image, kind, src, conv, st, job in self._jobs(requests, pool, 2 * workers):
                px = None
                if job is not None:
                    while not job.done(): yield job
                    try: px, err = job.result()
                    except Exception: pass  # layered or damaged for OpenImageIO: Blender's own reader decides
                if px is None and kind == 'bytes': kind, src = self._source(image, k[1], k[2])  # once more: Blender may have moved the data while a job was waited for
                if px is None: px, err = self._slow(image, kind, src if kind != 'bytes' else bytes(src), conv)
                yield from self.ctx.ready()
                if err: self.warn.add(err, image.name)
                self.pending.discard(k); self.state.pop(k, None)
                if kind == 'pixels':  # cheaper to compare than to upload again
                    s = _digest(px.data), px.srgb, px.premul, px.has_alpha
                    if self.sums.get(k) == s and k in self.refs: self.state[k] = st; continue
                    self.sums.pop(k, None); self._upload(k, px); self.sums[k] = s
                else: self._upload(k, px)
                self.state[k] = st  # after success: a failed upload is repeated by the next render
        finally: pool.shutdown(cancel_futures=True)

    def _meta(self, image, k):
        kind, src = self._source(image, k[1], k[2]); cs = image.colorspace_settings
        if not cs.name and kind != 'missing': image.size[:]  # files and movies that were never opened have no colour space yet
        conv = (cs.name or 'sRGB', cs.is_data, image.alpha_mode, min(self.limit or MAX_SIZE, MAX_SIZE)); stamp = None
        if kind == 'file': stamp = _file_stamp(src)
        elif kind == 'bytes': stamp = self.packed.get(k[0]) or _digest(np.frombuffer(src, np.uint8))
        elif kind == 'movie': path = bpy.path.abspath(image.filepath_raw or image.filepath, library=image.library); stamp = path, _file_stamp(path) if os.path.isfile(path) else None
        elif kind == 'pixels': stamp = object()  # no cheap way to tell: refreshed whenever the image is requested after a change
        if kind == 'pixels' and k in self.state and k not in self.pending: return kind, src, conv, self.state[k]
        return kind, src, conv, (kind, src if kind != 'bytes' else None, conv, stamp)

    def _slow(self, image, kind, src, conv):
        try:
            if kind == 'pixels': a, linear = self._pixels(image)
            elif kind == 'movie':
                def grab():  # only gl_load seeks to a given frame
                    if not gpu_ready(): return None
                    image.gl_load(frame=src); r = self._pixels(image); image.gl_free(); image.buffers_free(); return r
                got = on_main_thread(grab)
                if got is None: got = self._pixels(image); self.warn.add('Movie texture could not be read at the render frame; another frame is shown', image.name)
                a, linear = got
            elif kind == 'missing': raise OSError('missing')
            else:
                if image.type == 'MULTILAYER': a, linear = self._pixels(image); self.warn.add('Multilayer image: the first layer is used', image.name)
                else: a, linear = read_imbuf(src)
            if linear and kind in ('pixels', 'movie'): conv = ('Linear Rec.709', *conv[1:])  # float buffers are already scene linear
            elif linear and kind in ('file', 'bytes') and not conv[1] and conv[0] not in LINEAR: conv = ('Linear Rec.709', *conv[1:])
            return convert(a, linear, *conv)
        except Exception as e:
            why = 'Image file not found' if kind == 'missing' else f'Image could not be read ({e})'
            return Pixels(np.array([[[255, 0, 255, 255]]], np.uint8), srgb=True), why + '; it is shown in magenta'

    def _upload(self, k, px):
        d = px.data; h, w = d.shape[:2]; fmt = TB_IMAGE_GRAY8 if d.shape[2] == 1 else {np.dtype(np.uint8): 0, np.dtype(np.float16): 1, np.dtype(np.float32): 2}[d.dtype]; old = self.refs.get(k); d = np.ascontiguousarray(d)
        self.uploads += 1; i = self.ctx.image(d, w, h, fmt, px.srgb and fmt == 0, id=old.id if old else None)
        self.refs[k] = ImageRef(i, w, h, px.srgb, px.premul, d.dtype != np.uint8, d.nbytes, px.has_alpha, self.uploads)

    def ref(self, image, iuser=None, frame=0, tile=0):
        k = self.key(image, iuser, frame, tile)
        if k not in self.refs: self.prefetch([(image, iuser, frame)])
        return self.refs.get(k)

    def adopt(self, old, ids):
        """Take over from the store of the last render what is still in the library. Nothing is believed: every image goes through `_meta` again."""
        for k, r in old.refs.items():
            if r.id in ids and k in old.state: self.refs[k] = r; self.state[k] = old.state[k]; self.pending.add(k)
            if k in self.refs and k in old.sums: self.sums[k] = old.sums[k]

    def trim(self, requests):
        """Before uploading: free what nobody asks for any more, so that memory never has to hold two scenes."""
        want = {self.key(im, iu, frame, t) for im, iu, frame in requests if im is not None for t in ([t.number for t in im.tiles] if im.source == 'TILED' else [0])}; self.collect(want)

    def invalidate(self, uids=None): self.pending.update(k for k in self.state if uids is None or k[0] in uids)
    def collect(self, used):
        """Free images no material refers to any more."""
        for k in [k for k in self.refs if k not in used]: self.ctx.image_remove(self.refs.pop(k).id); self.state.pop(k, None); self.sums.pop(k, None)
    def memory(self): return sum(r.bytes for r in self.refs.values())
