"""Test harness: engine access, EXR/PNG output, contact sheets, gate bookkeeping, GPU lock."""
import sys, os, json, time, zlib, struct, fcntl, pathlib, contextlib, traceback
import numpy as np
from PIL import Image, ImageDraw
ROOT = pathlib.Path(__file__).resolve().parents[2]
os.environ.setdefault('TAMBORA_SUBMIT_LOCK', '/tmp/tambora_gpu.lock')
os.environ.setdefault('TAMBORA_STAND_INS', '0') # a general shader variant standing in for one still compiling changes a few pixels a little: renders compared here must not depend on what is cached
os.environ.setdefault('TAMBORA_SHADER_CACHE_MB', '20000') # several versions share the cache here; users get 4 GB
sys.path.insert(0, str(ROOT / 'addon'))
from tambora import binding as B
import ctypes as C
OIDN = next(iter((ROOT.parent / 'tools/oidn').glob('*linux')), None)
if OIDN: os.environ.setdefault('TAMBORA_OIDN', str(OIDN)) # the add-on package carries its own copy
OUT = ROOT / 'tests/out'; RESULTS = ROOT / 'tests/results'

GPU_LOCK = '/tmp/tambora_gpu.lock'; _held = []
@contextlib.contextmanager
def gpu_lock(exclusive=False):
    """One GPU, one lock. Normally the engine itself holds it, shared and only while a submission runs (TAMBORA_SUBMIT_LOCK, inherited by Blender), so
    scripts of several worktrees run side by side. exclusive=True keeps everyone else out for the whole block: use it for wall-clock timings and nothing else."""
    if not exclusive: os.environ.setdefault('TAMBORA_SUBMIT_LOCK', '' if _held else GPU_LOCK); yield; return
    if os.environ.get('TAMBORA_SUBMIT_LOCK') == '': yield; return # a parent (run.py --exclusive) or an outer block holds it already
    f = [open(GPU_LOCK + '.gate', 'w'), open(GPU_LOCK, 'w')]; old = os.environ.get('TAMBORA_SUBMIT_LOCK', GPU_LOCK); [fcntl.flock(x, fcntl.LOCK_EX) for x in f]; os.environ['TAMBORA_SUBMIT_LOCK'] = ''; _held.append(f)
    try: yield
    finally: _held.pop(); os.environ['TAMBORA_SUBMIT_LOCK'] = old; [x.close() for x in f]
def gpu_yield(after=0.): """Kept for older scripts; nothing to do since the lock is only held during submissions."""

def write_exr(path, img):
    """float32 ZIP scanline EXR, img = HxWxC (1,3,4), top-down rows."""
    img = np.asarray(img, np.float32); img = img[..., None] if img.ndim == 2 else img
    h, w, c = img.shape; names = {1: 'Y', 3: 'BGR', 4: 'ABGR'}[c]; order = {1: [0], 3: [2, 1, 0], 4: [3, 2, 1, 0]}[c]
    at = lambda n, t, v: n.encode() + b'\0' + t.encode() + b'\0' + struct.pack('<i', len(v)) + v
    ch = b''.join(n.encode() + b'\0' + struct.pack('<iBBBBii', 2, 0, 0, 0, 0, 1, 1) for n in names) + b'\0'
    box = struct.pack('<4i', 0, 0, w - 1, h - 1)
    hdr = struct.pack('<ii', 20000630, 2) + at('channels', 'chlist', ch) + at('compression', 'compression', b'\x03') + at('dataWindow', 'box2i', box) + at('displayWindow', 'box2i', box) + at('lineOrder', 'lineOrder', b'\0') + at('pixelAspectRatio', 'float', struct.pack('<f', 1)) + at('screenWindowCenter', 'v2f', struct.pack('<2f', 0, 0)) + at('screenWindowWidth', 'float', struct.pack('<f', 1)) + b'\0'
    blocks = []
    for y in range(0, h, 16):
        raw = np.frombuffer(img[y:y + 16][..., order].transpose(0, 2, 1).astype('<f4').tobytes(), np.uint8)
        p = np.concatenate([raw[0::2], raw[1::2]]).astype(np.int16); d = p.copy(); d[1:] = p[1:] - p[:-1] + 128
        z = zlib.compress((d & 255).astype(np.uint8).tobytes(), 4)
        if len(z) >= raw.size: z = raw.tobytes()
        blocks.append(struct.pack('<ii', y, len(z)) + z)
    off, pos = [], len(hdr) + 8 * len(blocks)
    for b in blocks: off.append(pos); pos += len(b)
    pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(path).write_bytes(hdr + struct.pack(f'<{len(off)}Q', *off) + b''.join(blocks))

def tonemap(img, exposure=0.0):
    """Display transform for sheets: soft shoulder + sRGB. NaN/Inf turn magenta so they cannot hide."""
    x = np.asarray(img, np.float32)[..., :3] * 2.0 ** exposure; bad = ~np.isfinite(x).all(-1)
    x = np.clip(np.nan_to_num(x, posinf=0, neginf=0), 0, None)
    x = np.where(x <= 0.6, x, 0.6 + 0.4 * (1 - np.exp(-(x - 0.6) / 0.4)))
    x = np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(np.maximum(x, 1e-8), 1 / 2.4) - 0.055); x[bad] = (1, 0, 1)
    return (np.clip(x, 0, 1) * 255 + 0.5).astype(np.uint8)

def sheet(path, items, cols=3, caption='', exposure=0.0, cell=None):
    """items: [(label, HxWx3 float linear | uint8)]"""
    ims = [(l, Image.fromarray(i if i.dtype == np.uint8 else tonemap(i, exposure))) for l, i in items]
    if cell: ims = [(l, i.resize(cell, Image.LANCZOS)) for l, i in ims]
    cw, chh = max(i.width for _, i in ims), max(i.height for _, i in ims); rows = -(-len(ims) // cols)
    S = Image.new('RGB', (cols * (cw + 6) + 6, rows * (chh + 22) + 6), (28, 30, 32)); d = ImageDraw.Draw(S)
    for k, (l, i) in enumerate(ims):
        x, y = 6 + (k % cols) * (cw + 6), 6 + (k // cols) * (chh + 22); S.paste(i, (x, y + 16)); d.text((x, y + 1), l, fill=(235, 235, 230))
    path = pathlib.Path(path); path.parent.mkdir(parents=True, exist_ok=True); S.save(path)
    if caption: path.with_suffix('.txt').write_text(caption)
    return path

class Engine:
    """Thin owner of a tbContext."""
    def __init__(self, validation=True, no_rt=False):
        self.h = C.c_void_p(); cache = ROOT / os.environ.get('TAMBORA_TEST_CACHE', '.cache/pipelines'); cache.mkdir(parents=True, exist_ok=True); self._cache = str(cache).encode()
        ci = B.make('tbCreateInfo', validation=int(validation), forceNoRayTracing=int(no_rt), device=-1, cacheDir=self._cache)
        B.call('tbCreate', C.byref(ci), C.byref(self.h))
    def info(self):
        i = B.make('tbInfo'); B.call('tbGetInfo', self.h, C.byref(i)); return i
    def notes(self):
        n = C.c_uint32(4096); b = C.create_string_buffer(4096); B.call('tbGetNotes', self.h, b, C.byref(n)); return b.value.decode().split('\n') if b.value else []
    def close(self):
        if self.h: B.lib().tbDestroy(self.h); self.h = None
    def __enter__(self): return self
    def __exit__(self, *a): self.close()

class Gate:
    """Collects named checks; a gate passes only when every check passed, nothing raised, and at least `expect` checks ran
    (so a crash that skips checks can never read as a pass)."""
    def __init__(self, phase, expect): self.phase, self.checks, self.expect = phase, [], expect; self.t = time.time()
    def check(self, name, ok, detail=''): self.checks.append((name, bool(ok), str(detail))); print(('PASS ' if ok else 'FAIL ') + name, detail, f'[{time.time() - self.t:.0f} s]', flush=True); return bool(ok)
    def run(self, name, fn):
        try: fn()
        except Exception as e: traceback.print_exc(); self.check(name, False, f'{type(e).__name__}: {e}')
    def finish(self):
        if len(self.checks) < self.expect: self.check('all checks ran', False, f'{len(self.checks)} of {self.expect}')
        ok = bool(self.checks) and all(c[1] for c in self.checks); d = RESULTS / (f'phase{self.phase:02d}' if isinstance(self.phase, int) else self.phase); d.mkdir(parents=True, exist_ok=True)
        (d / 'gate.json').write_text(json.dumps(dict(phase=self.phase, passed=ok, seconds=round(time.time() - self.t, 1), checks=[dict(name=n, ok=o, detail=t) for n, o, t in self.checks]), indent=1))
        print(f'GATE {self.phase}: {"PASS" if ok else "FAIL"} ({sum(c[1] for c in self.checks)}/{len(self.checks)})'); return ok
