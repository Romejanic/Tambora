"""The 3D view never waits for a shader: Blender's window stands still for as long as one of its calls takes, and the driver compiles for seconds, up to a minute per shader.
Cold caches, files that were cut off, files that the driver refuses, files that another Blender cleared away: every call returns at once, and the picture comes when the shaders are ready.
Runs in a process of its own per state, because the driver remembers what it compiled. test_view_waits.py [state cache]"""
import os, pathlib, shutil, subprocess, sys, tempfile, time; sys.path.insert(0, str(pathlib.Path(__file__).parent / 'lib'))
MOST = 1.  # s for one call. The compiles behind it take many times as long
STATES = ('empty', 'good', 'cut', 'swapped', 'cleared')
RTS_LATER, RTS_NO_WAIT = 1 << 30, 1 << 31


def scene(e):
    s = Scene(e); s.world((.3, .35, .4), 1.); s.light('rect', T(1, -2, 4), power=200., size=(1, 1)); s.light('point', T(-2, -2, 3), power=100., radius=.1); s.camera((0, -7, 2.5), (0, 0, .8), 45, 1., lens_radius=.05)
    s.add(s.mesh(*quad(6)), s.material()); ball = s.mesh(*sphere(24)[:2])
    for x, m in ((-2, s.material(base=(.8, .3, .2), roughness=.3)), (0, s.material(transmission=1., roughness=0.)), (2, s.material(base=(.2, .7, .3), alpha=.5)), (4, s.material(sss=1, sss_scale=.2)), (-4, s.emission(strength=5.))): s.add(ball, m, T(x, 1.5, 1))
    s.add(s.mesh(*box(.6)), s.volume(scatter=(1, 1, 1), absorb=(.1, .1, .1)), T(0, -1, 1)); s.add(s.curves(np.random.default_rng(1).random((64, 3)), np.arange(0, 65, 4), .02), s.material(), T(1, -2, 1)); s.commit(); return s


def work(state, cache):
    """-> lines 'VIEW tier calls longest seconds until the picture, results 7, mean'"""
    clear = state == 'cleared'
    with Engine(validation=False) as e:
        s = scene(e); files = list(pathlib.Path(cache).rglob('*.bin'))
        for tier in (2, 1, 0, 3):
            live = tier in (1, 2); st = s.settings(256, 256, tier=tier, samples=32, hasDof=1, denoiser=11 if live else 0, resetHistory=1, **(dict(antialiasing=2, outputWidth=512, outputHeight=512, upscaleSharpness=.2) if live else {})); st.flags |= RTS_LATER * live | RTS_NO_WAIT
            t0 = time.time(); calls, missed, slow = 0, 0, (0., '')
            def call(name, *a):
                nonlocal calls, slow; t = time.time(); r = getattr(B.lib(), name)(*a); slow = max(slow, (time.time() - t, name)); calls += 1; return r
            while time.time() - t0 < 600:
                n = C.c_uint32(); assert call('tbPrepareView', e.h, C.byref(st), C.byref(n)) == 0, B.lib().tbLastError()
                if clear and files: # known to be there by now, or so the library thinks
                    for f in files: f.unlink(missing_ok=True)
                    files = []
                if n.value: time.sleep(.03); continue
                r = call('tbRenderBegin', e.h, C.byref(st)) or call('tbRenderSamples', e.h, C.c_uint32(1), C.byref(n))
                if r == 7: missed += 1; print('missing:', B.lib().tbLastError().decode(), flush=True); time.sleep(.03); continue
                assert r == 0, B.lib().tbLastError(); call('tbRenderEnd', e.h); break
            a = s.view(512, 512) if live else s.read(0, 256, 256); print('VIEW', tier, calls, f'{slow[0]:.3f}', slow[1], f'{time.time() - t0:.1f}', missed, f'{float(np.nan_to_num(a[..., :3]).mean()):.4f}', flush=True)


def stills(cache):
    """Final renders wait for their shaders before tbRenderBegin (engine.py), where they can be stopped. What compiles later is not on the list: 'STILL tier passes waited longest'"""
    with Engine(validation=False) as e:
        s = scene(e)
        for tier in (3, 2, 1, 0):
            for many in (False, True):
                st = s.settings(128, 128, tier=tier, samples=9, hasDof=1, denoiser=2, resetHistory=1, **(dict(passMask=0x3ffffffe, cryptoLevels=2, noiseThreshold=.01) if many else {})); t0 = time.time(); n = C.c_uint32(1)
                while n.value: assert B.lib().tbPrepareView(e.h, C.byref(st), C.byref(n)) == 0, B.lib().tbLastError(); time.sleep(.03)
                t1 = time.time(); print('THEN', flush=True); longest = 0
                for name, a in (('tbRenderBegin', (C.byref(st),)), ('tbRenderSamples', (C.c_uint32(9), C.byref(n))), ('tbRenderEnd', ())):
                    t = time.time(); r = getattr(B.lib(), name)(e.h, *a); assert r == 0, (name, B.lib().tbLastError()); longest = max(longest, time.time() - t)
                read = 0
                for p in range(32 if many else 1):
                    a = np.zeros((128, 128, 4), np.float32); read += B.lib().tbReadPass(e.h, C.c_uint32(p), C.c_uint32(4), a.ctypes.data_as(C.c_void_p)) == 0
                print('WAIT', flush=True); print('STILL', tier, read, f'{t1 - t0:.1f}', f'{longest:.2f}', flush=True)


def main():
    from harness import Gate
    g = Gate('view_waits', len(STATES) + 3); ref = {}
    with tempfile.TemporaryDirectory(prefix='tambora_waits_') as d:
        for state in STATES:
            cache = f'{d}/{state}'
            if state != 'empty': shutil.copytree(f'{d}/empty', cache)
            files = sorted(pathlib.Path(cache).rglob('*.bin')) if state != 'empty' else []
            if state == 'cut': [f.write_bytes(f.read_bytes()[:len(f.read_bytes()) // 2]) for f in files]
            if state == 'swapped': data = [f.read_bytes() for f in files]; [f.write_bytes(b) for f, b in zip(files, data[1:] + data[:1])]  # sound files, but of another shader
            env = dict(os.environ, TAMBORA_TEST_CACHE=cache, __GL_SHADER_DISK_CACHE_PATH=f'{d}/driver_{state}', TAMBORA_STAND_INS='1', TAMBORA_COMPILED_MATERIALS='0'); pathlib.Path(env['__GL_SHADER_DISK_CACHE_PATH']).mkdir(); t0 = time.time()
            p = subprocess.run([sys.executable, __file__, state, cache], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env); views = [l.split()[1:] for l in p.stdout.splitlines() if l.startswith('VIEW ')]; (OUT / 'run').mkdir(parents=True, exist_ok=True); (OUT / f'run/view_waits_{state}.txt').write_text(p.stdout)
            took = {v[0]: float(v[4]) for v in views}; worst = max(((float(v[2]), v[3], 'tier ' + v[0]) for v in views), default=(99, 'nothing ran', p.stdout[-300:]))
            g.check(f'{state} files: no call of the view takes long', len(views) == 4 and worst[0] < MOST, f'longest {worst}, the pictures came after {took} s, {time.time() - t0:.0f} s in all'); ref[state] = {v[0]: float(v[6]) for v in views}
            if state == 'empty':  # the driver takes only files with its own ID, and has two of them: one for Blender with a window, one for Blender without
                ids = {(f.parent.name[-32:], f.read_bytes()[40:56].hex()) for f in pathlib.Path(cache).rglob('*.bin') if f.parent.parent.name == 'shaders'}; g.check('a folder holds the shader files of one driver ID', len(ids) == 1 and all(a == b for a, b in ids), ids)
            if state == 'empty': missing = sorted({l for l in p.stdout.splitlines() if l.startswith('missing:')}); g.check('the shaders of a view are known before it draws', len(views) == 4 and not missing, missing[:9])
        cache = f'{d}/stills'; env = dict(os.environ, TAMBORA_TEST_CACHE=cache, __GL_SHADER_DISK_CACHE_PATH=f'{d}/driver_stills', TAMBORA_STAND_INS='1', TAMBORA_COMPILED_MATERIALS='0'); pathlib.Path(env['__GL_SHADER_DISK_CACHE_PATH']).mkdir()
        p = subprocess.run([sys.executable, __file__, 'stills', cache], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env); (OUT / 'run/view_waits_stills.txt').write_text(p.stdout); late, then = [], False
        for l in p.stdout.splitlines():
            then = l == 'THEN' or then and l != 'WAIT'
            if then and 'compiled ' in l and 'in the background' not in l: late.append(l.split('compiled ')[1])
        rows = [l.split()[1:] for l in p.stdout.splitlines() if l.startswith('STILL ')]; g.check('a final render has its shaders before it begins', len(rows) == 8 and not [l for l in late if float(l.split()[-2]) > .3], (rows, late, '' if rows else p.stdout[-300:]))
    sys.exit(not g.finish())


from scenes import *
if __name__ == '__main__': main() if len(sys.argv) < 2 else stills(sys.argv[2]) if sys.argv[1] == 'stills' else work(*sys.argv[1:])
