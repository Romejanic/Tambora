"""The one command before a merge: every suite once, in parallel. `run.py` = all but the large scenes (gate10, gate11: by name), `run.py hair lights` = suites whose name contains a word, `MEMORY=rt_gbuf.comp run.py --memory hair` = with every memory access of the named shaders checked on the card.
Prints one line per suite plus every failed check; full logs in tests/out/run/. While working on a feature, run only that feature's suite."""
import sys, os, time, pathlib, subprocess, fcntl
R = pathlib.Path(__file__).resolve().parent; L = R / 'out/run'; L.mkdir(parents=True, exist_ok=True); PAR = int(os.environ.get('PAR', 5)); LIMIT = 3600  # seconds ; after a change of the library the driver compiles every shader again: 800 s in test_sampling alone
slow = ['test_regress', 'gate02', 'gate03']; suites = sorted([p.stem for p in (*R.glob('gate*.py'), *R.glob('test_*.py'))], key=lambda s: (slow.index(s) if s in slow else 9, s)); LONG = ('gate10', 'gate11'); words = [a for a in sys.argv[1:] if not a.startswith('--')]; todo = [s for s in suites if (s not in LONG if not words else any(w in s for w in words))]
PARTS = {'test_matx': ('motion', 'displace', 'glass sss', 'lamps media catcher blender')}  # one suite, several processes: test_matx makes 188 material shaders one after the other, 3400 s in one piece ; together every section, each once
todo = [f'{s} {q}'.strip() for s in todo for q in PARTS.get(s, ('',))]
if '--memory' in sys.argv: # the validation layer checks every memory access and texture number on the card and names the instruction; a bad one is skipped instead of stopping the card, and the suite fails. MEMORY=pt_shade.comp,rt_* names the shaders: the driver compiles the checks into them, up to 9 minutes for each of the big ones and more for pt_shade.comp (docs/INTERFACES.md)
    if not os.environ.get('MEMORY'): sys.exit('--memory needs MEMORY=shader[:VARIANT][,shader...], see docs/INTERFACES.md')
    f = L / 'vk_layer_settings.txt'; k = 'khronos_validation.gpuav_'; f.write_text(f'{k}enable = true\n{k}safe_mode = true\n{k}buffers_validation = false\n' + f"{k}select_instrumented_shaders = true\n{k}shaders_to_instrument = {os.environ['MEMORY'].replace(':', '*')}\n")  # the layer splits the list at colons as well
    os.environ |= dict(VK_LAYER_SETTINGS_PATH=str(f), TAMBORA_TEST_CACHE='.cache/memory', TAMBORA_CACHE=str(R.parent / '.cache/memory')); LIMIT = 4 * 3600
if '--exclusive' in sys.argv: locks = [open('/tmp/tambora_gpu.lock' + x, 'w') for x in ('.gate', '')]; [fcntl.flock(x, fcntl.LOCK_EX) for x in locks]; os.environ['TAMBORA_SUBMIT_LOCK'] = '' # the lead's merge runs: the whole GPU for a few minutes
run, bad, t0 = {}, [], time.time()
while todo or run:
    while todo and len(run) < PAR: s = todo.pop(0); run[s] = (subprocess.Popen([sys.executable, str(R / f'{s.split()[0]}.py'), *s.split()[1:]], cwd=R.parent, stdout=open(L / f"{s.replace(' ', '_')}.log", 'w'), stderr=subprocess.STDOUT), time.time())
    time.sleep(.2)
    for s, (p, t) in list(run.items()):
        if p.poll() is None and time.time() - t > LIMIT: p.kill(); p.wait()
        if p.poll() is None: continue
        del run[s]; out = (L / f"{s.replace(' ', '_')}.log").read_text(errors='replace').splitlines(); ok = p.returncode == 0 and not any(l.startswith('GATE') and ': FAIL' in l for l in out); bad += [] if ok else [s]
        print(f"{'ok  ' if ok else 'FAIL'} {s:38} {time.time() - t:5.0f} s  {sum(l.startswith(('PASS', 'ok ')) for l in out)} checks", *([] if ok else [l[:300] for l in out if l.startswith('FAIL')] or out[-5:]), sep='\n     ' if not ok else '', flush=True)
print(f"{'ALL PASS' if not bad else 'FAILED: ' + ', '.join(bad)} in {time.time() - t0:.0f} s"); sys.exit(bool(bad))
