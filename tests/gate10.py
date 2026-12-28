"""Gate 10: frame time and video memory per scene and tier (tests/results/phase10/timings.json, shown on the website), and running out of memory inside Blender gives a message,
not a crash. The thorough memory tests are in test_memory.py. `gate10.py bmw` runs one scene only and leaves the table alone."""
import sys, pathlib, subprocess; sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
from harness import *
S = ROOT.parent / 'tools/scenes'; BLENDER = os.environ.get('BLENDER') or next(map(str, (ROOT.parent / 'tools').glob('blender/blender-*/blender'))); SCENES = dict(bmw=('BMW27', S / 'bmw/BMW27.blend'), classroom=('Classroom', S / 'classroom/classroom/classroom.blend'), junkshop=('Junk Shop', S / 'junkshop/junkshop/main.blend'), barbershop=('Barbershop', S / 'barbershop/barbershop_interior/main.blend'))
def main():
    only = [a for a in sys.argv[1:] if a in SCENES] or list(SCENES); g = Gate(10, 2 * len(only) + ('bmw' in only)); D = OUT / 'gate10'; D.mkdir(parents=True, exist_ok=True); rows = []
    for k in only: # one at a time: four of them together fill the video memory when others work too
        j = D / f'{k}.json'; j.unlink(missing_ok=True); p = subprocess.Popen([BLENDER, '-b', '--disable-autoexec', str(SCENES[k][1]), '-P', str(ROOT / 'tests/lib/blend_timing.py'), '--', str(j), SCENES[k][0], '0:16', '3:32'] + ['oom'] * (k == 'bmw'), stdout=open(D / f'{k}.log', 'w'), stderr=subprocess.STDOUT)
        def one():
            try: p.wait(timeout=900)
            finally: p.kill()
            j = D / f'{k}.json'; r = json.loads(j.read_text()) if j.exists() else dict(rows=[], oom=None); rows.extend(r['rows'])
            for t in r['rows']: g.check(f"{t['scene']}, tier {t['tier']}: renders, time and memory recorded", not t['error'] and t['ms_frame'] > 0 and t['vram_mb'] > 0, f"{t['ms_frame']:.1f} ms per sample, {t['vram_mb']} MB, {t['total_s']:.0f} s in all {t['error']} " + ', '.join(f'{a} {b:.2f}' for a, b in list(t['passes'].items())[:4]))
            if not r['rows']: g.check(f'{SCENES[k][0]} renders', False, (D / f'{k}.log').read_text(errors='replace')[-400:])
            if r['oom']: g.check('out of memory in Blender: a clear message, and the next render works', 'memory' in r['oom']['message'] and r['oom']['again'] == 'ok' and p.returncode == 0, r['oom'])
        g.run(SCENES[k][0], one)
    if len(only) == len(SCENES): d = RESULTS / 'phase10'; d.mkdir(parents=True, exist_ok=True); (d / 'timings.json').write_text(json.dumps([{a: b for a, b in r.items() if a not in ('passes', 'error')} for r in rows], indent=1))
    return g.finish()
if __name__ == '__main__': sys.exit(not main())
