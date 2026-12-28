#!/usr/bin/env python3
"""Sample budgets side by side: table and contact sheet from runs of tools/bench/run.py with these tags (one scene at a time):

  tools/bench/run.py <scene> --tambora-only n=2 tag=budget_cycles tier=ACCUMULATE                        the default: the samples the file asks for
  tools/bench/run.py <scene> --tambora-only n=2 tag=budget_fast tier=ACCUMULATE budget=FAST              the fast budget, an option
  tools/bench/run.py <scene> --tambora-only n=2 tag=path_preview tier=PATH_PREVIEW       the Path Preview tier, for comparison
  tools/bench/budget.py                                                                  -> tests/results/bench/budget.md, budget.png
A setting that was not timed (Barbershop at its 800 samples holds the GPU for minutes) is shown with the picture tests/out/budget/<scene>/raw.png from
tools/bench/variants.py and without times. Cycles' own time comes from tests/results/bench/f12.json (a full run of run.py). Crops are pixel for pixel."""
import json, pathlib, subprocess, time
from PIL import Image, ImageDraw, ImageFont
R = pathlib.Path(__file__).resolve().parents[2]; O = R / 'tests/out/bench'; D = R / 'tests/results/bench'; SCENES = ('bmw', 'classroom', 'junkshop', 'barbershop')
KINDS = (('budget_cycles', 'As Cycles (default)'), ('budget_fast', 'Fast'), ('path_preview', 'Path Preview tier'))
CROPS = dict(bmw=(0, 100), classroom=(760, 380), junkshop=(700, 330), barbershop=(560, 300))  # top left corner of the 1:1 crop, where each scene is hardest
cyc = {r['scene']: r.get('cycles') for r in json.loads((D / 'f12.json').read_text())['rows']} if (D / 'f12.json').exists() else {}
F = lambda s: ImageFont.load_default(s); W, CH = 960, 360; sheet = []; md = []
def samples(r): return f"{r['per_pixel']:.0f} per pixel on average, {r['taken']} at most" if r['per_pixel'] < r['taken'] - .5 else f"{r['taken']}"
for n in SCENES:
    cells = []; x, y = CROPS[n]
    for tag, label in KINDS:
        j = O / n / f'{tag}.json'; r = json.loads(j.read_text()) if j.exists() else None
        if r and 'per_pixel' not in r: continue
        if not r and tag != 'budget_cycles': continue
        pic = O / n / f"{tag}_{r.get('warm_run', 1)}.png" if r else R / 'tests/out/budget' / n / 'raw.png'
        if not pic.exists(): continue
        im = Image.open(pic).convert('RGB'); h = W * im.height // im.width; cell = Image.new('RGB', (W, 44 + h + 6 + CH), 'white'); d = ImageDraw.Draw(cell)
        d.text((4, 2), f"{n}, {label}: {samples(r) + ' samples' if r else 'all samples of the file'}", fill=(20, 20, 20), font=F(20))
        d.text((4, 24), f"sampling {r['render'] - r['denoise_s']:.2f} s, denoising {r['denoise_s']:.2f} s, whole F12 {r['tambora']:.2f} s" if r else 'not timed here', fill=(90, 90, 90), font=F(16))
        cell.paste(im.resize((W, h), Image.LANCZOS), (0, 44)); cell.paste(im.crop((x, y, x + W, y + CH)), (0, 44 + h + 6)); cells.append(cell); cy = cyc.get(n)
        md.append(f"| {n} | {r.get('res')} | {label} | {r['per_pixel']:.0f} / {r['taken']} | {r['render'] - r['denoise_s']:.2f} | {r['denoise_s']:.2f}{' (CPU)' if r.get('cpu_denoiser') else ''} | {r['render']:.2f} | {r['tambora']:.2f} | {cy or ''} | {round(r['render'] / cy, 2) if cy else ''} |" if r else f'| {n} | | {label} | not timed here | | | | | {cyc.get(n) or ""} | |')
    if cells: sheet.append(cells)
if sheet:
    cols = max(map(len, sheet)); S = Image.new('RGB', (cols * (W + 8), sum(max(c.height for c in row) + 12 for row in sheet)), 'white'); y = 0
    for row in sheet:
        for i, c in enumerate(row): S.paste(c, (i * (W + 8), y))
        y += max(c.height for c in row) + 12
    D.mkdir(parents=True, exist_ok=True); S.save(D / 'budget.png')
commit = subprocess.run(['git', '-C', str(R), 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True).stdout.strip()
head = [f'Sample budgets of final renders: warm F12 in Blender, seconds, {time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}, commit {commit}.',
        'As Cycles is the default and takes what the file asks for (these four files: no adaptive sampling, no denoiser). Fast is the option that trades quality for speed. Path Preview is the tier of that name (4 samples and a reconstruction filter for a still).',
        'Samples: mean over the pixels / most that a pixel took. Sampling + denoising is the engine alone; whole F12 adds scene transfer and saving. Pictures: budget.png (whole picture, and a crop pixel for pixel).', '',
        '| Scene | Size | Setting | Samples | Sampling | Denoising | Sampling + denoising | Whole F12 | Cycles OptiX, whole F12 | Sampling + denoising / Cycles |', '|---|---|---|---|---|---|---|---|---|---|']
D.mkdir(parents=True, exist_ok=True)
(D / 'budget.md').write_text('\n'.join(head + md) + '\n'); print('\n'.join(head + md))
