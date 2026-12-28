"""What makes the 3D view quick: the way a picture gets into Blender's GPU module (`Screen`), and the resolution while something moves (`Pace`)."""
import time
import numpy as np

_SRC = '''void main() { ivec2 p = ivec2(gl_GlobalInvocationID.xy), s = imageSize(img); if (any(greaterThanEqual(p, s))) return;
    int i = p.y * s.x + p.x, n = s.x * s.y; uint c = px[i]; float a = ALPHA; imageStore(img, p, vec4(vec3(c & 511u, c >> 9 & 511u, c >> 18 & 511u) * exp2(float(c >> 27) - 24.0), a)); }'''
_shader = {}  # by "has alpha"; False: no compute shaders here


def unpack_shader(alpha):
    if alpha not in _shader:
        import gpu
        try:
            s = gpu.types.GPUShaderCreateInfo(); s.storage_buf(0, 'uint', 'px[]', qualifiers={'READ'}); s.image(0, 'RGBA16F', 'FLOAT_2D', 'img', qualifiers={'WRITE'}); s.local_group_size(8, 8)
            s.compute_source(_SRC.replace('ALPHA', 'float(px[n + i / 4] >> (8 * (i % 4)) & 255u) / 255.0' if alpha else '1.0')); _shader[alpha] = gpu.shader.create_from_info(s)
        except Exception as e: print('Tambora: slow viewport transfer, no compute shader:', e, flush=True); _shader[alpha] = False
    return _shader[alpha]


def unpack(words, alpha, w, h):
    """The packed picture as half floats, rows bottom-up: what the kernel above writes to the texture."""
    c = np.frombuffer(words, np.uint32, count=w * h); out = np.ones((h * w, 4), np.float32); s = np.exp2((c >> 27).astype(np.float32) - 24)
    for k in range(3): out[:, k] = (c >> 9 * k & 511) * s
    if alpha: out[:, 3] = np.frombuffer(words, np.uint8, count=5 * w * h)[4 * w * h:] / 255
    return out.reshape(h, w, 4).astype(np.float16)


class Screen:
    """The picture on its way to the screen. Blender's module only fills new textures, from 32 bit floats. A storage buffer can be written again and again:
    Blender reads the library's packed picture in place (4 bytes a pixel, 5 with a transparent film), and a small kernel unpacks it. The texture and storage buffer survive redraws at the same size."""
    def __init__(self): self.size = self.store = self.texture = None

    def fetch(self, ctx, w, h, keep=False):
        """Puts the finished picture into `texture`. keep: also returns it, as half floats."""
        import gpu
        if self.size and self.size[:2] != (w, h): self.texture = self.store = self.size = None
        if hasattr(gpu.types, 'GPUStorageBuf') and all(_shader.values()):
            words, alpha = ctx.view_packed(); sh = unpack_shader(alpha)
            if sh:
                try:
                    if self.store is None or self.size != (w, h, alpha):
                        self.store = gpu.types.GPUStorageBuf(words)
                        self.texture = gpu.types.GPUTexture((w, h), format='RGBA16F'); self.size = w, h, alpha
                    else:
                        self.store.update(words)
                    sh.bind()
                    sh.storage_block('px', self.store)
                    sh.image('img', self.texture)
                    gpu.compute.dispatch(sh, (w + 7) // 8, (h + 7) // 8, 1)
                    return unpack(words, alpha, w, h) if keep else None
                except (AttributeError, RuntimeError, TypeError, ValueError) as error:
                    _shader[alpha] = False
                    self.store = None
                    print('Tambora: using the viewport texture fallback:', error, flush=True)
        half = ctx.view_picture()[1]
        data = gpu.types.Buffer('FLOAT', w * h * 4, half.astype(np.float32).reshape(-1))
        self.texture = gpu.types.GPUTexture((w, h), format='RGBA16F', data=data); self.size = w, h, None
        return half.copy() if keep else None


class Pace:
    """Resolution of the 3D view while the camera or the scene moves: as high as 60 frames a second allow. The sharp picture comes back once the view rests.
    Measured times per step are remembered; steps not tried yet are guessed as if all time went into pixels (shadow maps and fixed costs make that pessimistic)."""
    STEPS = 1., .71, .5, .35
    TARGET, REST = .015, .15  # seconds per frame for the library's part; seconds without a change before the view counts as resting

    def __init__(self): self.step = 0; self.moved = -1.; self.seen = None; self.times = {}; self.tier = None

    def guess(self, j):
        if j in self.times: return self.times[j]
        i = min(self.times, key=lambda i: abs(i - j)); return self.times[i] * (self.STEPS[j] / self.STEPS[i]) ** 2

    def scale(self, changed, tier, enabled=True):
        """Call once per redraw."""
        if self.tier != tier:
            self.tier, self.step, self.seen = tier, 0, None
            self.times.clear()
        now = time.perf_counter()
        if changed: self.moved = now
        if not enabled or tier in (1, 2) or now - self.moved > self.REST: return 1.  # the real time tiers build on their last picture: same size
        if self.seen is not None:
            t, k = self.seen; self.seen = None; self.times[k] = t if k not in self.times else .6 * self.times[k] + .4 * t; n = len(self.STEPS) if tier else 3; j = self.step
            if self.guess(j) > self.TARGET * 1.2 or j and self.guess(j - 1) < self.TARGET * .9:  # else stay: every change of size costs a frame
                ok = [i for i in range(n) if self.guess(i) <= self.TARGET]; j = ok[0] if ok else min(range(n), key=lambda i: self.guess(i) * (1 + .3 * i))  # none fast enough: lower only where it pays
            self.step = j
        return self.STEPS[self.step]

    def took(self, seconds, scale): self.seen = seconds, self.STEPS.index(scale) if scale in self.STEPS else 0  # one sample including the transfer

    @property
    def resting(self): return time.perf_counter() - self.moved > self.REST
