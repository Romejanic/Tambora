#!/usr/bin/env python3
"""The profile that decides what to optimize: per demo scene and quality tier, in Blender, on a warm engine:
frame time, time to first pixel, peak video memory, and where the frame goes (scene transfer, each GPU pass, time in the render
loop outside the GPU passes, writing the result). Holds the GPU alone while it runs.

  tools/bench/profile.py [scene ...] [tiers=RASTER,HYBRID,FULL,ACCUMULATE,PATH_PREVIEW] [frames=32] [pct=100] [tag=name] [reuse=1]
"frame": tier ACCUMULATE = one F12 at the file's sample count; other tiers = `frames` frames of one F12 (a still that settles).
Writes tests/results/perf/<tag>.json and .md (tag defaults to "profile"); logs and pictures in tests/out/perf/<scene>/."""
import sys, os, re, json, subprocess, pathlib, fcntl, time
os.environ.setdefault("TAMBORA_COMPILED_MATERIALS", "wait")  # warm timing: compiled materials ready, as cached shaders are (the compile is shader loading, excluded from timing)
R = pathlib.Path(__file__).resolve().parents[2]; S = R.parent / 'tools/scenes'
SCENES = dict(bmw=S / 'bmw/BMW27.blend', classroom=S / 'classroom/classroom/classroom.blend', junkshop=S / 'junkshop/junkshop/main.blend', barbershop=S / 'barbershop/barbershop_interior/main.blend')
args = sys.argv[1:]; kv = [a for a in args if '=' in a and not a.startswith('tag=')]; tag = next((a[4:] for a in args if a.startswith('tag=')), 'profile'); names = [a for a in args if a in SCENES] or list(SCENES)
locks = [] if 'reuse=1' in sys.argv else [open('/tmp/tambora_gpu.lock' + x, 'w') for x in ('.gate', '')]; [fcntl.flock(x, fcntl.LOCK_EX) for x in locks]
env = dict(os.environ, TAMBORA_SUBMIT_LOCK='', TAMBORA_TIMINGS='1'); blender = os.environ.get('BLENDER', 'blender'); rows = []
for n in names:
    out = R / 'tests/out/perf' / n; out.mkdir(parents=True, exist_ok=True)
    if 'reuse=1' in kv: log = (out / f'{tag}.log').read_text()  # the tables again from the logs of an earlier run
    else: p = subprocess.run([blender, '-b', str(SCENES[n]), '-P', str(R / 'tools/bench/prof.py'), '--', str(out), *[k for k in kv if k != 'reuse=1']], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, timeout=7200); log = p.stdout; (out / f'{tag}.log').write_text(log)
    for e in re.finditer(r'^PROFERROR (\w+) (.*)$', log, re.M): print(n, e[1], 'FAILED', e[2])
    by = {}
    for seg in log.split('PROFBEGIN ')[1:]:
        m = re.search(r'^PROF (\{.*\})$', seg, re.M)
        if not m: continue
        d = json.loads(m[1]); g = {}
        for q in re.finditer(r'\[tambora\]\[gpu\] (.+?)\s+([\d.]+) ms', seg): g[q[1].strip()] = g.get(q[1].strip(), 0) + float(q[2])
        d['gpu_ms'] = g; by.setdefault(d['tier'], {})[d['tag']] = d
    for tier, t in by.items():
        if 'frame' not in t: continue
        f = dict(t['frame']); o = t.get('one')
        if o and o['sync'] < f['sync']:  # the transfer does not depend on the sample count and is processor work that other jobs on the machine disturb: the better of the two warm renders counts
            for k in ('wall', 'engine_s'): f[k] = f.get(k, 0) - f['sync'] + o['sync']
            f['sync'] = o['sync']; f['split'] = o.get('split')
        wall = f['wall']; gpu = sum(f['gpu_ms'].values()) / 1000
        full = max(x.get('mem_frac', 0) for x in t.values())
        if full > .9: print(n, tier, f'DISTURBED: the container was at {100 * full:.0f} % of its memory limit, allocations stall there; measure again')
        costs = {'scene transfer': f['sync'], 'render loop outside GPU passes': max(f['render'] - gpu, 0), 'passes read back and written to Blender': f['write'], 'engine, other (settings, warnings, statistics)': max(f.get('engine_s', 0) - f['sync'] - f['render'] - f['write'], 0), 'engine shutdown': f.get('release_s', 0), 'Blender itself (depsgraph, colour management, saving)': max(wall - max(f.get('engine_s', 0), f['sync'] + f['render'] + f['write']) - f.get('release_s', 0), 0), **{'GPU ' + k: v / 1000 for k, v in f['gpu_ms'].items()}}
        sp = f.get('split') or {}
        if sp:
            costs.pop('scene transfer')
            for k, v in sp.items(): costs['transfer: ' + k] = v
        own = costs.pop('Blender itself (depsgraph, colour management, saving)') + costs.pop('transfer: Blender evaluating object data (modifiers, subdivision)', 0); wall_all = wall; wall = max(wall - own, 1e-6)  # Blender's own share is no cost of the engine: shown, not ranked. It is the PNG encoding at the file's setting and the subdivision Blender runs, one object after the other, when an engine first reads Object.data (any engine pays it; the GPU subdivision preference does not change it)
        top = sorted(costs.items(), key=lambda x: -x[1])[:5]
        rows.append(dict(scene=n, tier=tier, mem_frac=full, f12_s=round(wall_all, 3), blender_s=round(own, 3), res=f'{f["width"]}x{f["height"]}', samples=f['samples'], frame_s=wall, per_sample_ms=round(f['render'] / max(f['samples'], 1) * 1000, 3), first_pixel_s=t.get('one', {}).get('wall'), first_pixel_cold_s=t.get('first', {}).get('wall'),
                         vram_peak_mb=max(x['vram_peak_mb'] for x in t.values()), top=[(k, round(v, 4), round(100 * v / wall, 1)) for k, v in top], costs={k: round(v, 4) for k, v in costs.items()}))
        print(n, tier, 'frame', round(wall, 3), 's', 'top', rows[-1]['top'][:3], flush=True)
commit = subprocess.run(['git', '-C', str(R), 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True).stdout.strip()
res = dict(when=time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), commit=commit, args=kv, rows=rows); d = R / 'tests/results/perf'; d.mkdir(parents=True, exist_ok=True); (d / f'{tag}.json').write_text(json.dumps(res, indent=1))
md = [f'Profile {res["when"]}, commit {commit}, RTX 5090, Blender 5.3.1, warm engine. Frame: Accumulate = F12 at the file\'s samples; other tiers = {dict(x.split("=") for x in kv).get("frames", 32)} frames.', '',
      '| Scene | Tier | Size | Samples | Engine frame s | Blender\'s own s | ms per sample | First pixel s (warm / first use) | VRAM peak MB | Top five costs (share of the engine frame) |', '|---|---|---|---|---|---|---|---|---|---|']
for r in rows: md.append(f'| {r["scene"]} | {r["tier"]} | {r["res"]} | {r["samples"]} | {r["frame_s"]:.2f} | {r["blender_s"]:.2f} | {r["per_sample_ms"]} | {r["first_pixel_s"]} / {r["first_pixel_cold_s"]} | {r["vram_peak_mb"]} | ' + '; '.join(f'{k} {p} %' for k, v, p in r['top']) + ' |')
(d / f'{tag}.md').write_text('\n'.join(md) + '\n'); print('\n'.join(md))
