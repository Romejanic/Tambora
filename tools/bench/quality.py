#!/usr/bin/env python3
"""Quality lock for speed work: the pictures of two profile runs side by side.

  tools/bench/quality.py snapshot NAME          keep the pictures of the last tools/bench/profile.py run as NAME
  tools/bench/quality.py compare BEFORE AFTER   contact sheet tests/results/perf/sheet_BEFORE_AFTER.png and a table

Per scene and tier: before, after, their difference times 8, and numbers on 8-bit display values: mean and largest difference, noise
(mean absolute difference to a 3x3 median: new noise raises it) and detail (variance of the Laplacian of a 5x5 blurred picture: lost
detail lowers it). Seeds are fixed, so a change that does not touch sampling gives identical pictures; one that does must stay within
noise and is looked at by eye on the sheet. A row is flagged when noise rises by more than 5 % or detail falls by more than 5 %."""
import sys, pathlib, shutil, json, numpy as np
from PIL import Image, ImageDraw, ImageFilter
R = pathlib.Path(__file__).resolve().parents[2]; P = R / 'tests/out/perf'; SNAP = P / 'snap'
def snapshot(name):
    for f in P.glob('*/*_frame.png'):
        if f.parent.name != 'snap': d = SNAP / name; d.mkdir(parents=True, exist_ok=True); shutil.copy2(f, d / f'{f.parent.name}__{f.name}')
    print('kept', len(list((SNAP / name).glob('*.png'))), 'pictures as', name)
def noise(im): g = im.convert('L'); return float(np.abs(np.asarray(g, np.float32) - np.asarray(g.filter(ImageFilter.MedianFilter(3)), np.float32)).mean())
def detail(im):
    g = np.asarray(im.convert('L').filter(ImageFilter.GaussianBlur(2)), np.float32); l = 4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]; return float(l.var())
def compare(a, b):
    rows, tiles = [], []
    for fa in sorted((SNAP / a).glob('*.png')):
        fb = SNAP / b / fa.name
        if not fb.exists(): continue
        A, B = Image.open(fa).convert('RGB'), Image.open(fb).convert('RGB')
        if A.size != B.size: rows.append(dict(name=fa.stem, flag='size differs')); continue
        x, y = np.asarray(A, np.float32), np.asarray(B, np.float32); d = np.abs(x - y); na, nb, da, db = noise(A), noise(B), detail(A), detail(B)
        flag = ('noise up ' if nb > na * 1.05 + .01 else '') + ('detail down' if db < da * .95 - .01 else '')
        rows.append(dict(name=fa.stem.replace('_frame', ''), mean=round(float(d.mean()), 4), max=int(d.max()), noise=(round(na, 3), round(nb, 3)), detail=(round(da, 2), round(db, 2)), flag=flag.strip()))
        w = 420; h = round(w * A.size[1] / A.size[0]); D = Image.fromarray(np.clip(d * 8, 0, 255).astype(np.uint8)); t = Image.new('RGB', (3 * w + 8, h + 16), (24, 24, 24))
        for i, im in enumerate((A, B, D)): t.paste(im.resize((w, h), Image.LANCZOS), (i * (w + 4), 16))
        ImageDraw.Draw(t).text((2, 2), f'{rows[-1]["name"]}: {a} | {b} | difference x8   mean {rows[-1]["mean"]} max {rows[-1]["max"]} {flag}', fill=(255, 120, 120) if flag else (220, 220, 220)); tiles.append(t)
    if tiles:
        cols = 2; W = tiles[0].size[0]; hs = [t.size[1] for t in tiles]; rowh = [max(hs[i:i + cols]) for i in range(0, len(tiles), cols)]; sheet = Image.new('RGB', (cols * W + 8, sum(rowh) + 4 * len(rowh)), (0, 0, 0)); yy = 0
        for i, t in enumerate(tiles):
            sheet.paste(t, ((i % cols) * (W + 8), yy))
            if i % cols == cols - 1: yy += rowh[i // cols] + 4
        out = R / 'tests/results/perf'; out.mkdir(parents=True, exist_ok=True); sheet.save(out / f'sheet_{a}_{b}.png'); (out / f'sheet_{a}_{b}.json').write_text(json.dumps(rows, indent=1))
    print(f'| picture | mean diff | max diff | noise {a} / {b} | detail {a} / {b} | flag |\n|---|---|---|---|---|---|')
    for r in rows: print(f'| {r["name"]} | {r.get("mean")} | {r.get("max")} | {r.get("noise")} | {r.get("detail")} | {r.get("flag")} |')
    bad = [r['name'] for r in rows if r.get('flag')]; print('FLAGGED:', bad if bad else 'none'); return not bad
if __name__ == '__main__':
    if sys.argv[1] == 'snapshot': snapshot(sys.argv[2])
    else: sys.exit(0 if compare(sys.argv[2], sys.argv[3]) else 1)
