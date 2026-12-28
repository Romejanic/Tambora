#!/usr/bin/env python3
"""How steady an animation render is: flicker between frames, trails behind what moves, and the time a frame takes.

  tools/bench/flicker.py [classroom] [sharp] [toys] [cut] [barbershop] [toyscut] [setups=default,temporal,reblur,relax,builtin] [frames=16] [size=960x540] [tier=FULL] [ref=512] [tag=name]
  tools/bench/flicker.py media ANIM BEFORE AFTER [out=folder] [names=a|b] [name=file]     side-by-side video and contact sheet of two set-ups that were measured

The animations are made by a script (flicker_scene.py): `classroom` = the Classroom demo file with a slow camera move, `toys` = a small room
built from nothing with a rolling ball, a bending pole (a mesh that changes shape) and a travelling lamp, `cut` = Classroom with two cameras
bound to markers, the cut in the middle, `sharp` = `classroom` without the camera's depth of field, `toyscut` = `toys` with a second camera, `toyscam` = `toys` where only the camera moves. Each is rendered as Render Animation does, once per set-up, plus a reference: the same tier at `ref`
samples per frame with the Vector, Depth and Object Index passes.

A set-up is a denoiser name, optionally with settings: `reblur:samples=8,persistent=1,t.light_cache=0` (t.<name> = a scene.tambora setting).
`default` leaves everything as a user gets it who only presses Render Animation.

Numbers per set-up, on display values (the picture scaled so that the reference has a mean of 0.18, x / (1 + x), gamma 2.2, times 255):
  s/frame   what the engine spends per frame (transfer, render, passes to Blender), median without the first frame; wall = with Blender's part
  flicker   frame N-1 is moved onto frame N with the true motion of the reference (Vector pass), pixels that were hidden or belong to a mesh
            that changes shape are left out, and the mean absolute difference is taken; the same number of the reference is subtracted, so
            that light that really changes does not count. 0 = as steady as the reference
  boil      the same on the error against the reference: |(I - R)(N) - (I - R)(N-1) moved|. Does not reward a picture for being soft
  ghost     mean absolute error against the reference in the band that an object or the camera uncovered in the last three frames
  error     mean absolute error against the reference everywhere (bias, blur, light that lags behind)
  sharp     mean gradient of the picture divided by that of the reference: below 1 is softer, above 1 is noise or ringing
Results: tests/results/flicker/<tag>.json, frames in tests/out/flicker/<anim>/<set-up>/."""
import sys, os, re, json, subprocess, pathlib, fcntl, time, shutil
import numpy as np
R = pathlib.Path(__file__).resolve().parents[2]; S = R.parent / 'tools/scenes'; OUT = R / 'tests/out/flicker'
CLASSROOM = S / 'classroom/classroom/classroom.blend'; FILES = dict(classroom=CLASSROOM, sharp=CLASSROOM, cut=CLASSROOM, toys=None, toyscut=None, toyscam=None, barbershop=S / 'barbershop/barbershop_interior/main.blend')
DEFORM_INDEX = 7


# rendering --------------------------------------------------------------------------------------------------------------------
def label(setup): return re.sub(r'[^\w.=-]+', '_', setup)

def render(anim, setup, common, fresh=True):
    """One Blender start per animation and set-up, holding the GPU for that long only. -> folder with the frames and frames.json"""
    name, _, opts = setup.partition(':'); d = OUT / anim / label(setup); args = dict(common, anim=anim, setup=name, out=str(d)); args.update(o.split('=', 1) for o in opts.split(',') if o)
    if not fresh and (d / 'frames.json').exists() and json.loads((d / 'frames.json').read_text()).get('args') == args: return d
    shutil.rmtree(d, ignore_errors=True); d.mkdir(parents=True)
    env = {k[2:]: v.replace('+', ',').replace(':', '=') for k, v in args.items() if k.startswith('e.')}  # e.NAME=a:1+b:2 sets the variable NAME to a=1,b=2 for this set-up (measurement switches of the library)
    cmd = [os.environ.get('BLENDER', 'blender'), '-b', *([str(FILES[anim])] if FILES[anim] else ['--factory-startup']), '-P', str(R / 'tools/bench/flicker_scene.py'), '--', *[f'{k}={v}' for k, v in args.items() if not k.startswith('e.')]]
    with open('/tmp/tambora_gpu.lock.gate', 'w') as a, open('/tmp/tambora_gpu.lock', 'w') as b:
        fcntl.flock(a, fcntl.LOCK_EX); fcntl.flock(b, fcntl.LOCK_EX); t = time.time()
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=dict(os.environ, TAMBORA_SUBMIT_LOCK='', **env), timeout=900)
    (d / 'log.txt').write_text(p.stdout); frames = [json.loads(m[1]) for m in re.finditer(r'^FLICKFRAME (\{.*\})$', p.stdout, re.M)]
    if 'FLICKDONE' not in p.stdout or not frames: raise RuntimeError(f'{anim} {setup}: render failed, see {d / "log.txt"}\n' + p.stdout[-1500:])
    (d / 'frames.json').write_text(json.dumps(dict(args=args, frames=frames, held=round(time.time() - t, 1)))); print(f'  rendered {anim} {setup}: {len(frames)} frames, GPU held {time.time() - t:.0f} s', flush=True); return d


# pictures ---------------------------------------------------------------------------------------------------------------------
def exr(path):
    """-> {pass name: array (H, W, channels)}, rows top to bottom as in the file. A plain file has the one pass 'Combined'. Blender writes each pass as a part."""
    import OpenEXR
    with OpenEXR.File(str(path), separate_channels=True) as f: ch = {n: np.array(c.pixels, np.float32) for p in f.parts for n, c in p.channels.items()}
    groups = {}; order = lambda c: 'RGBAXYZWUV'.index(c.split('.')[-1]) if c.split('.')[-1] in 'RGBAXYZWUV' else 99
    for c in ch: p = c.split('.'); groups.setdefault(p[-2] if len(p) > 1 else 'Combined', []).append(c)
    return {g: np.stack([ch[c] for c in sorted(cs, key=order)], -1) for g, cs in groups.items()}

def frames_of(d): return sorted(d.glob('frame_*.exr'))

def display(x, scale): x = np.maximum(np.nan_to_num(x[..., :3]), 0) * scale; return (x / (1 + x)) ** (1 / 2.2) * 255

def bilinear(a, x, y):
    """a (H, W, C) at float pixel centres x, y (array coordinates). Outside: clamped."""
    H, W = a.shape[:2]; x = np.clip(x, 0, W - 1); y = np.clip(y, 0, H - 1); x0 = np.minimum(x.astype(np.int32), W - 2); y0 = np.minimum(y.astype(np.int32), H - 2); fx = (x - x0)[..., None]; fy = (y - y0)[..., None]
    return (a[y0, x0] * (1 - fx) + a[y0, x0 + 1] * fx) * (1 - fy) + (a[y0 + 1, x0] * (1 - fx) + a[y0 + 1, x0 + 1] * fx) * fy

def grow(m, n):
    for _ in range(n): q = np.pad(m, 1); m = q[1:-1, 1:-1] | q[:-2, 1:-1] | q[2:, 1:-1] | q[1:-1, :-2] | q[1:-1, 2:]
    return m

class Motion:
    """Where each pixel of frame k was in frame k - 1, and whether it could be seen there. From the reference's Vector and Object Index passes."""
    def __init__(self, ref):
        self.passes = [exr(f) for f in frames_of(ref)]; self.rgb = [p['Combined'] for p in self.passes]; self.n = len(self.rgb); H, W = self.rgb[0].shape[:2]; self.Y, self.X = np.mgrid[:H, :W].astype(np.float32)
        self.scale = .18 / max(float(np.mean([c[..., :3].mean() for c in self.rgb])), 1e-6); self.at = [None]; self.valid = [None]
        cams = [f.get('camera') for f in json.loads((ref / 'frames.json').read_text())['frames']] if (ref / 'frames.json').exists() else []; self.cuts = {k for k in range(1, len(cams)) if cams[k] != cams[k - 1]}  # another camera is a cut, also where both see the same room
        for k in range(1, self.n):
            v = self.passes[k]['Vector']; pv = self.passes[k - 1]['Vector']; x = self.X + v[..., 0]; y = self.Y - v[..., 1]  # Vector: previous pixel minus this one, rows bottom-up; the file has them top-down
            inside = (x >= 0) & (x <= W - 1) & (y >= 0) & (y <= H - 1); xi = np.clip(np.rint(x), 0, W - 1).astype(np.int32); yi = np.clip(np.rint(y), 0, H - 1).astype(np.int32)
            bx = x - pv[yi, xi, 2] - self.X; by = y + pv[yi, xi, 3] - self.Y; ok = inside & (bx * bx + by * by < 1.5 ** 2)  # there and back again: Vector.zw of the earlier frame is that pixel minus where it goes next
            idx, pidx = (next((p[n] for n in ('Object Index', 'IndexOB') if n in p), None) for p in self.passes[k - 1:k + 1][::-1])
            if idx is not None: ok &= ~grow(idx[..., 0] == DEFORM_INDEX, 2) & ~grow(pidx[..., 0] == DEFORM_INDEX, 2)[yi, xi] & (idx[..., 0] == pidx[yi, xi, 0])
            if ok.mean() < .3: self.cuts.add(k)  # a cut: nothing can be followed
            self.at.append((x, y)); self.valid.append(ok)
        self.band = []
        for k in range(self.n):  # uncovered in this frame or the two before
            b = np.zeros((H, W), bool)
            for j in range(max(k - 2, 1), k + 1):
                if j not in self.cuts: b |= grow(~self.valid[j], 2)
            self.band.append(b)
    def back(self, a, k): return bilinear(a, *self.at[k])

def measure(d, m, raw=None):
    """raw: the frames as linear arrays instead of a folder (experiments that filter frames after the fact)."""
    fr = raw if raw is not None else [exr(f)['Combined'] for f in frames_of(d)]
    if len(fr) != m.n: raise RuntimeError(f'{d}: {len(fr)} frames, the reference has {m.n}')
    I = [display(f, m.scale) for f in fr]; Rf = [display(c, m.scale) for c in m.rgb]; fl, rf, bo, gh, er, sh, per = [], [], [], [], [], [], []
    grad = lambda a: float(np.abs(np.diff(a, axis=0)).mean() + np.abs(np.diff(a, axis=1)).mean())
    for k in range(m.n):
        e = np.abs(I[k] - Rf[k]).mean(-1); er.append(float(e.mean())); sh.append(grad(I[k]) / max(grad(Rf[k]), 1e-6))
        if k and k not in m.cuts:
            if m.band[k].any(): gh.append(float(e[m.band[k]].mean()))
            v = m.valid[k]; a = np.abs(I[k] - m.back(I[k - 1], k)).mean(-1)[v].mean(); b = np.abs(Rf[k] - m.back(Rf[k - 1], k)).mean(-1)[v].mean(); c = np.abs((I[k] - Rf[k]) - m.back(I[k - 1] - Rf[k - 1], k)).mean(-1)[v].mean()
            fl.append(float(a)); rf.append(float(b)); bo.append(float(c)); per.append(round(float(a - b), 3))
    after = [er[k] for k in m.cuts]  # the first frame after a cut has nothing to build on
    return dict(flicker=float(np.mean(fl) - np.mean(rf)), flicker_raw=float(np.mean(fl)), reference_raw=float(np.mean(rf)), boil=float(np.mean(bo)), ghost=float(np.mean(gh)) if gh else 0., error=float(np.mean(er)), sharp=float(np.mean(sh)), error_after_cut=after, per_frame=per)

def timing(d):
    j = json.loads((d / 'frames.json').read_text()); f = j['frames']; eng = [x['sync'] + x['render'] + x['write'] for x in f]; warm = eng[1:] or eng
    return dict(seconds=float(np.median(warm)), wall=float(np.median([x['wall'] for x in f][1:] or [f[0]['wall']])), first=eng[0], sync=float(np.median([x['sync'] for x in f][1:] or [f[0]['sync']])), samples=[x['samples'] for x in f], reset=[x.get('reset') for x in f])


# media ------------------------------------------------------------------------------------------------------------------------
def media(anim, before, after, out, names=None, name=None):
    """Side-by-side video `before | after`, a contact sheet with the place that flickers most enlarged, and the difference between neighbouring frames."""
    from PIL import Image, ImageDraw, ImageFont
    out = pathlib.Path(out); out.mkdir(parents=True, exist_ok=True); name = name or anim; m = Motion(OUT / anim / 'ref'); sets = [label(before), label(after)]; names = names or sets
    seq = [[display(exr(f)['Combined'], m.scale) for f in frames_of(OUT / anim / s)] for s in sets]; H, W = seq[0][0].shape[:2]
    try: font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 20); small = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 15)
    except OSError: font = small = ImageFont.load_default()
    def img(a): return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    def tag(im, text, f=font):
        d = ImageDraw.Draw(im); w = d.textlength(text, font=f); d.rectangle((0, 0, w + 14, f.size + 10), fill=(0, 0, 0)); d.text((7, 4), text, fill=(255, 255, 255), font=f); return im
    def row(k):
        im = Image.new('RGB', (2 * W + 4, H), (255, 255, 255))
        for j in (0, 1): im.paste(tag(img(seq[j][k]), f'{names[j]}   frame {k + 1}'), (j * (W + 4), 0))
        return im
    tmp = out / f'_{name}_frames'; shutil.rmtree(tmp, ignore_errors=True); tmp.mkdir()
    for k in range(m.n): row(k).save(tmp / f'{k:04d}.png')
    # where it flickers most: 64 px tiles of the motion-compensated difference of `before`, summed over the frames
    diff = [np.zeros((H, W), np.float32) for _ in sets]
    for j in (0, 1):
        for k in range(1, m.n):
            if k not in m.cuts: diff[j] += np.where(m.valid[k], np.abs(seq[j][k] - m.back(seq[j][k - 1], k)).mean(-1) - np.abs(display(m.rgb[k], m.scale) - m.back(display(m.rgb[k - 1], m.scale), k)).mean(-1), 0)
    T = 96; tiles = np.maximum(diff[0], diff[1])[:H // T * T, :W // T * T].reshape(H // T, T, W // T, T).mean((1, 3)); ty, tx = np.unravel_index(np.argmax(tiles), tiles.shape); y0, x0 = ty * T, tx * T
    video = out / f'{name}.mp4'; loops = 4; fps = 8
    lst = tmp / 'list.txt'; lst.write_text(''.join(f"file '{tmp / f'{k:04d}.png'}'\nduration {1 / fps}\n" for _ in range(loops) for k in range(m.n)))
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', str(lst), '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2', '-r', str(fps), '-c:v', 'libx264', '-crf', '12', '-preset', 'slow', '-pix_fmt', 'yuv420p', str(video)], check=True)
    # the crop, enlarged four times, as its own video: this is where the eye should look
    Z = 4; ctmp = tmp / 'crop'; ctmp.mkdir()
    def crop(j, k): return img(seq[j][k][y0:y0 + T, x0:x0 + T]).resize((T * Z, T * Z), Image.NEAREST)
    for k in range(m.n):
        im = Image.new('RGB', (2 * T * Z + 4, T * Z), (255, 255, 255))
        for j in (0, 1): im.paste(tag(crop(j, k), names[j], small), (j * (T * Z + 4), 0))
        im.save(ctmp / f'{k:04d}.png')
    lst.write_text(''.join(f"file '{ctmp / f'{k:04d}.png'}'\nduration {1 / fps}\n" for _ in range(loops) for k in range(m.n)))
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', str(lst), '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2', '-r', str(fps), '-c:v', 'libx264', '-crf', '10', '-preset', 'slow', '-pix_fmt', 'yuv420p', str(out / f'{name}_worst_flicker_enlarged.mp4')], check=True)
    # contact sheet: three frames of each, the crop of four neighbouring frames, and the flicker map (difference to the frame before, times 8)
    pick = [0, m.n // 2, m.n - 1]; sw = W // 2; sh_ = H // 2; ks = [k for k in range(1, m.n) if k not in m.cuts][-4:]; cw = T * 2
    sheet = Image.new('RGB', (3 * sw + 3 * 4 + 4 * cw + 3 * 4 + sw + 4, 2 * sh_ + 4 + 30), (255, 255, 255)); d = ImageDraw.Draw(sheet)
    d.text((6, 4), f'{anim}: top = {names[0]}, bottom = {names[1]}.   Left: frames {", ".join(str(k + 1) for k in pick)}.   Middle: the tile that flickers most in either (white frame), frames {ks[0] + 1} to {ks[-1] + 1}, enlarged.   Right: change between neighbouring frames after following the motion, x8.', fill=(0, 0, 0), font=small)
    for j in (0, 1):
        y = 30 + j * (sh_ + 4)
        for c, k in enumerate(pick):
            im = img(seq[j][k]).resize((sw, sh_), Image.LANCZOS); ImageDraw.Draw(im).rectangle((x0 // 2, y0 // 2, (x0 + T) // 2, (y0 + T) // 2), outline=(255, 255, 255)); sheet.paste(tag(im, f'{names[j]}  f{k + 1}', small), (c * (sw + 4), y))
        for c, k in enumerate(ks): sheet.paste(img(seq[j][k][y0:y0 + T, x0:x0 + T]).resize((cw, cw), Image.NEAREST), (3 * (sw + 4) + c * (cw + 4), y))
        fm = np.clip(diff[j] / max(len(ks), 1) / (m.n - 1) * len(ks) * 8, 0, 255); sheet.paste(tag(img(np.repeat(fm[..., None], 3, -1)).resize((sw, sh_), Image.BILINEAR), 'flicker x8', small), (3 * (sw + 4) + 4 * (cw + 4), y))
    sheet.save(out / f'{name}_contact_sheet.png'); shutil.rmtree(tmp, ignore_errors=True); print('wrote', video, 'and the sheet; worst tile at', (x0, y0)); return video


# main -------------------------------------------------------------------------------------------------------------------------
def table(rows):
    out = ['| animation | set-up | s/frame | wall s | first s | samples | flicker | boil | ghost | error | sharp |', '|---|---|---|---|---|---|---|---|---|---|---|']
    for r in rows: out.append(f"| {r['anim']} | {r['setup']} | {r['seconds']:.2f} | {r['wall']:.2f} | {r['first']:.2f} | {r['samples'][-1]} | {r['flicker']:.2f} | {r['boil']:.2f} | {r['ghost']:.2f} | {r['error']:.2f} | {r['sharp']:.3f} |")
    return '\n'.join(out)

def main():
    args = sys.argv[1:]
    if args and args[0] == 'media': kw = dict(a.split('=', 1) for a in args[4:]); media(args[1], args[2], args[3], kw.get('out', OUT / 'media'), kw['names'].split('|') if 'names' in kw else None, kw.get('name')); return
    kv = dict(a.split('=', 1) for a in args if '=' in a and ':' not in a.split('=')[0]); anims = [a for a in args if a in FILES] or ['toys']; tag = kv.pop('tag', 'flicker'); setups = kv.pop('setups', 'default,temporal,reblur,relax,builtin').split(';' if ';' in kv.get('setups', '') else ',')
    setups = [s for s in re.split(r',(?=[a-z]+(?::|,|$))', ','.join(setups)) if s]; ref = kv.pop('ref', '512'); fresh = kv.pop('fresh', '1') == '1'; common = {k: kv[k] for k in ('frames', 'size', 'tier') if k in kv}; rows = []
    for a in anims:
        rd = render(a, 'ref', dict(common, samples=ref, persistent=1), fresh=False); m = Motion(rd); print(f'{a}: reference of {m.n} frames, cuts before frame {sorted(k + 1 for k in m.cuts)}, pixels followed {np.mean([v.mean() for v in m.valid[1:]]):.2f}', flush=True)
        for s in setups:
            d = render(a, s, common, fresh); r = dict(anim=a, setup=s, **timing(d), **measure(d, m)); rows.append(r); print(table([r]).splitlines()[-1], flush=True)
    d = R / 'tests/results/flicker'; d.mkdir(parents=True, exist_ok=True); commit = subprocess.run(['git', '-C', str(R), 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True).stdout.strip()
    (d / f'{tag}.json').write_text(json.dumps(dict(when=time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), commit=commit, args=args, rows=rows), indent=1)); t = table(rows); (d / f'{tag}.md').write_text(t + '\n'); print(t)

if __name__ == '__main__': main()
