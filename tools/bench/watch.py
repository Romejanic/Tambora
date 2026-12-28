"""Compare final renders, then tune moving-camera preview against a separate time budget.

Run after sourcing env.sh. Pass --watch to repeat only after a changed native build
or add-on. Output stays in tests/out/goal. Create tests/out/goal/STOP to exit after
the active Blender invocation. Only use --watch in a trusted local checkout.
"""
import argparse
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import time

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
LIB = Path(os.environ.get('TAMBORA_LIB', ROOT / 'build/tambora.so')).resolve()
SCENES = {'classroom': 'classroom/classroom/classroom.blend', 'bmw': 'bmw/BMW27.blend',
          'junkshop': 'junkshop/junkshop/main.blend', 'barbershop': 'barbershop/barbershop_interior/main.blend'}
OUT = ROOT / 'tests/out/goal'
STOP = OUT / 'STOP'
GOAL = 100
CLASSROOM_SECONDS = 3.0
CLASSROOM_SETTINGS = (1920, 1080, 300)


def snapshot():
    return [(str(path), path.stat().st_mtime_ns, path.stat().st_size) for path in
            [LIB, *sorted((ROOT / 'addon/tambora').rglob('*.py'))]]


def worker(scene, folder, label, script, *args):
    log = folder / (label + '.log')
    cmd = [os.environ.get('BLENDER', 'blender'), '-b', '--disable-autoexec',
           str(ROOT.parent / 'tools/scenes' / SCENES[scene]), '--python-exit-code', '1',
           '-P', str(ROOT / 'tools/bench' / script), '--', *args]
    env = dict(os.environ, TAMBORA_LIB=str(LIB),
               TAMBORA_SUBMIT_LOCK='', TAMBORA_CACHE=str(ROOT / '.cache/pipelines'))
    if script == 'f12.py':
        env['TAMBORA_TIMINGS'] = '1'
    else:
        env.pop('TAMBORA_TIMINGS', None)
    with contextlib.ExitStack() as stack:
        for suffix in ('.gate', ''):
            f = stack.enter_context(open('/tmp/tambora_gpu.lock' + suffix, 'a'))
            fcntl.flock(f, fcntl.LOCK_EX)
        if STOP.exists():
            raise SystemExit
        print(scene, label, flush=True)
        with log.open('w') as handle:
            subprocess.run(cmd, env=env, stdout=handle, stderr=subprocess.STDOUT, check=True, timeout=900)
    return log.read_text(errors='replace')


def f12(scene, folder, engine, lights=()):
    options = ['lights=' + ','.join(map(str, lights))] if lights else []
    log = worker(scene, folder, engine.lower(), 'f12.py', engine, str(folder), 'n=2', *options)
    times = [float(t) for t in re.findall(r'^F12 \w+ run \d+ ([\d.]+)', log, re.M)]
    if len(times) != 2:
        raise RuntimeError(f'Incomplete {engine} measurement')
    settings = re.search(r'^SETTINGS \w+ (\d+) (\d+) samples (\d+)', log, re.M)
    if not settings:
        raise RuntimeError(f'Missing {engine} settings')
    return times, tuple(map(int, settings.groups()))


def final_progress(scene, settings, warm_log, seconds, cycles):
    """Use the actual completed sample count. Never time a cancelled render as a win."""
    stages = re.findall(r'^Tambora: .*?; sync ([\d.]+) s, render ([\d.]+) s, (\d+) samples$', warm_log, re.M)
    if not stages or seconds <= 0 or cycles <= 0:
        raise ValueError('Incomplete warm F12 measurement')
    samples = [int(s[2]) for s in stages]
    if any(n != settings[2] for n in samples):
        raise ValueError(f'Expected {settings[2]} samples per layer, got {samples}')
    sync = sum(float(s[0]) for s in stages)
    render = sum(float(s[1]) for s in stages)
    metrics = dict(sync_seconds=round(sync, 3), render_seconds=round(render, 3),
                   other_seconds=round(seconds - sync - render, 3),
                   goal_met=seconds <= cycles / GOAL)
    if scene == 'classroom':
        if settings != CLASSROOM_SETTINGS:
            raise ValueError('Classroom resolution or sample count changed')
        metrics.update(milestone_seconds=CLASSROOM_SECONDS, milestone_met=seconds < CLASSROOM_SECONDS)
    return metrics


def compare(path, reference):
    with Image.open(path) as image:
        rgb = np.array(image.convert('RGB'), np.float32)
    if rgb.shape != reference.shape:
        raise ValueError('Reference and render sizes differ')
    diff = (rgb - reference) / 255.
    return dict(mae=float(np.abs(diff).mean()), rmse=float(np.sqrt(np.square(diff).mean())))


def light_search(result, log, folder, reference, counts):
    """Keep full-resolution trial data apart from the default F12 measurement."""
    runs = []
    for part in log.split('LIGHT TRIAL ')[1:]:
        count = int(part.splitlines()[0])
        end = re.search(r'^LIGHT TIME (\d+) ([\d.]+)$', part, re.M)
        if not end or int(end[1]) != count:
            raise ValueError('Interrupted light trial')
        seconds = float(end[2])
        shape = tuple(result[k] for k in ('width', 'height', 'samples'))
        # Enforce the same completed samples for every layer as the reference.
        final_progress(result['scene'], shape, part, seconds, result['cycles_seconds'][1])
        error = compare(folder / f'lights_{count}.png', reference)
        # Ignore small wall-time changes. Both error measures must stay at
        # or below the default. The choice is a suggestion for this scene only.
        ok = (seconds <= .97 * result['tambora_seconds'][1] and
              all(v <= result['error_vs_cycles'][k] for k, v in error.items()))
        runs.append(dict(light_candidates=count, seconds=seconds, eligible=ok, **error))
    if [r['light_candidates'] for r in runs] != list(counts):
        raise ValueError('Missing light trial')
    best = min((r for r in runs if r['eligible']), key=lambda r: r['seconds'], default=None)
    return dict(trials=runs, recommended_light_candidates=best['light_candidates'] if best else None)


def measure(scene, counts, lights=()):
    folder = OUT / scene
    folder.mkdir(exist_ok=True)
    cycles, settings = f12(scene, folder, 'CYCLES')
    tambora, actual = f12(scene, folder, 'TAMBORA', lights)
    if actual != settings:
        raise ValueError('F12 resolution or sample settings changed')
    log = (folder / 'tambora.log').read_text(errors='replace')
    warm_log = log.split('LIGHT TRIAL ')[0].split('F12 TAMBORA run 0')[-1]
    gpu = {}
    for name, ms in re.findall(r'\[tambora\]\[gpu\] (.+?)\s+([\d.]+) ms', warm_log):
        gpu[name.strip()] = round(gpu.get(name.strip(), 0) + float(ms), 3)
    seconds = cycles[1] / GOAL
    with Image.open(folder / 'cycles_1.png') as image:
        ref = np.array(image.convert('RGB'), np.float32)
    result = dict(scene=scene, goal=GOAL, cycles_seconds=cycles, tambora_seconds=tambora,
                  speedup=cycles[1] / tambora[1], target_seconds=seconds,
                  error_vs_cycles=compare(folder / 'tambora_1.png', ref))
    result.update(final_progress(scene, settings, warm_log, tambora[1], cycles[1]))
    result.update(width=settings[0], height=settings[1], samples=settings[2], gpu_ms=gpu,
                  library_mtime_ns=LIB.stat().st_mtime_ns)
    if lights:
        result['light_search'] = light_search(result, log, folder, ref, lights)
        print(scene, 'suggested light candidates', result['light_search']['recommended_light_candidates'], flush=True)
    print(scene, 'warm F12', cycles[1], tambora[1], flush=True)
    worker(scene, folder, 'camera', 'camera_path.py', str(folder), *map(str, counts))
    previews = []
    for n in counts:
        entry = json.loads((folder / f'preview_{n}.json').read_text())
        entry.update(compare(folder / f'preview_{n}.png', ref))
        previews.append(entry)
    # Tune on a moving camera. A preview never satisfies the final-render goal.
    eligible = [p for p in previews if p['p95_ms'] <= seconds * 1000]
    result['preview_samples'] = min(eligible, key=lambda p: p['rmse'])['samples'] if eligible else None
    result['previews'] = previews
    result['measured_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scenes', nargs='*', default=list(SCENES))
    parser.add_argument('--watch', action='store_true')
    parser.add_argument('--samples', nargs='+', type=int, default=[1, 2, 4])
    parser.add_argument('--lights', nargs='+', type=int, default=[],
                        help='Also test these direct light candidate counts at full resolution and samples')
    args = parser.parse_args()
    if any(not 1 <= k <= 64 for k in args.lights) or len(set(args.lights)) != len(args.lights):
        parser.error('Use distinct light candidate counts from 1 to 64')
    if any(s not in SCENES for s in args.scenes) or min(args.samples) < 1:
        parser.error(f'Use positive sample counts and scenes from {list(SCENES)}')
    OUT.mkdir(exist_ok=True, parents=True)
    with (OUT / 'pid').open('a+') as pid:
        fcntl.flock(pid, fcntl.LOCK_EX | fcntl.LOCK_NB)
        pid.truncate(0)
        print(os.getpid(), file=pid, flush=True)
        last = None
        while not STOP.exists():
            try:
                current = snapshot()
                if current != last:
                    if args.watch:
                        time.sleep(5)
                        if current != snapshot():
                            continue
                    last = current
                    for scene in args.scenes:
                        try:
                            result = measure(scene, args.samples, args.lights)
                        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                            if not args.watch:
                                raise
                            (OUT / 'last_error.log').write_text(f'{time.ctime()} {scene} {exc}\n')
                            continue
                        if current != snapshot():
                            if not args.watch:
                                raise RuntimeError('Build changed while measuring')
                            break
                        out = OUT / scene / 'result.json'
                        tmp = out.with_suffix('.tmp')
                        tmp.write_text(json.dumps(result, indent=2) + '\n')
                        tmp.replace(out)
                        # Preserve final timings across builds without duplicating frame data.
                        with (OUT / 'history.jsonl').open('a') as history:
                            print(json.dumps({k: v for k, v in result.items() if k != 'previews'}), file=history)
                        print(scene, 'selected preview spp', result['preview_samples'], flush=True)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                if not args.watch:
                    raise
                (OUT / 'last_error.log').write_text(f'{time.ctime()} {exc}\n')
            if not args.watch:
                break
            time.sleep(30)


if __name__ == '__main__':
    main()
