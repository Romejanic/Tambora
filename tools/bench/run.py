#!/usr/bin/env python3
"""Speed against Cycles: the time of a warm F12 render (scene transfer, sampling, denoising, saving) of the unmodified demo scenes
at their own settings, Tambora against Cycles with OptiX on the same GPU. The first render of each Blender start loads kernels and
shaders and is left out, on both sides. Holds the GPU alone while it runs.

  tools/bench/run.py [scene ...] [--tambora-only] [key=value ...]     key=value goes to tools/bench/f12.py (pct=50, budget=CYCLES, tag=name: keeps pictures and numbers as <name>_<i>.png and <name>.json)
Writes tests/results/bench/f12.json and f12.md, pictures in tests/out/bench/."""
import sys, os, re, json, subprocess, pathlib, fcntl, time
R = pathlib.Path(__file__).resolve().parents[2]; S = R.parent / 'tools/scenes'
SCENES = dict(bmw=S / 'bmw/BMW27.blend', classroom=S / 'classroom/classroom/classroom.blend', junkshop=S / 'junkshop/junkshop/main.blend', barbershop=S / 'barbershop/barbershop_interior/main.blend')
args = sys.argv[1:]; kv = [a for a in args if '=' in a]; tag = next((a[4:] for a in kv if a.startswith('tag=')), None); names = [a for a in args if a in SCENES] or list(SCENES); engines = ['TAMBORA'] if '--tambora-only' in args else ['TAMBORA', 'CYCLES']
locks = [open('/tmp/tambora_gpu.lock' + x, 'w') for x in ('.gate', '')]; [fcntl.flock(x, fcntl.LOCK_EX) for x in locks]
env = dict(os.environ, TAMBORA_SUBMIT_LOCK='', TAMBORA_TIMINGS='1'); blender = os.environ.get('BLENDER', 'blender'); rows = []
for n in names:
    row = dict(scene=n); out = R / 'tests/out/bench' / n; out.mkdir(parents=True, exist_ok=True)
    for e in engines:
        p = subprocess.run([blender, '-b', str(SCENES[n]), '-P', str(R / 'tools/bench/f12.py'), '--', e, str(out), *kv], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, timeout=3600); log = p.stdout; (out / f'{e.lower()}.log').write_text(log)
        runs = list(re.finditer(r'^F12 \w+ run \d+ ([\d.]+)', log, re.M))
        t = [float(m[1]) for m in runs]; k = e.lower()
        if len(t) < 2: row[k] = None; print(n, e, 'FAILED', log[-400:]); continue
        best = min(range(1, len(t)), key=t.__getitem__)
        row[k] = t[best]; row[k + '_first'] = t[0]; m = re.search(r'^SETTINGS \w+ (\d+) (\d+) samples (\d+) adaptive (\w+) ([\d.]+) denoise (\w+)', log, re.M)
        if m: row.update(res=f'{m[1]}x{m[2]}', samples=int(m[3]), adaptive=m[4] == 'True', denoise=m[6] == 'True')
        if e == 'TAMBORA':
            # Use the same warm render for wall time, exporter and GPU counters.
            row['warm_run'] = best
            measured = log[runs[best - 1].end():runs[best].start()]
            s = [(float(m[1]), float(m[2]), int(m[3]), float(m[4])) for m in re.finditer(r'sync ([\d.]+) s, render ([\d.]+) s, (\d+) samples, ([\d.]+) per pixel', measured)]
            if s: row.update(sync=s[-1][0], render=s[-1][1], taken=s[-1][2], per_pixel=s[-1][3], other=round(t[best] - s[-1][0] - s[-1][1], 3))  # render: sampling and denoising ; taken: most samples of a pixel
            g = {}
            for m in re.finditer(r'\[tambora\]\[gpu\] (.+?)\s+([\d.]+) ms', measured): g[m[1].strip()] = g.get(m[1].strip(), 0) + float(m[2])
            row['gpu_ms'] = {k2: round(v) for k2, v in sorted(g.items(), key=lambda x: -x[1])}
            row['denoise_s'] = round(g.get('denoise', 0) / 1000, 3); row['cpu_denoiser'] = 'using the CPU' in log or 'Open Image Denoise CPU' in log
        print(n, e, t, flush=True)
    rows.append(row)
    if tag: (out / f'{tag}.json').write_text(json.dumps(row, indent=1))
commit = subprocess.run(['git', '-C', str(R), 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True).stdout.strip()
res = dict(when=time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), commit=commit, args=kv, rows=rows)
if set(names) == set(SCENES) and not kv:
    d = R / 'tests/results/bench'; d.mkdir(parents=True, exist_ok=True); (d / 'f12.json').write_text(json.dumps(res, indent=1))
    md = [f'Warm F12 render, seconds, {res["when"]}, commit {commit}. First render of a Blender start left out on both sides.', '', '| Scene | Size | Samples | Cycles OptiX | Tambora | Tambora / Cycles | transfer | sampling | rest |', '|---|---|---|---|---|---|---|---|---|']
    for r in rows: md.append(f'| {r["scene"]} | {r.get("res")} | {r.get("samples")} | {r.get("cycles")} | {r.get("tambora")} | {round(r["tambora"] / r["cycles"], 2) if r.get("tambora") and r.get("cycles") else ""} | {r.get("sync")} | {r.get("render")} | {r.get("other")} |')
    (d / 'f12.md').write_text('\n'.join(md) + '\n')
print(json.dumps(res, indent=1))
