"""Gate 3: Blender bridge. A scripted background render of a .blend matches the standalone render; thousands of instances load."""
import sys, pathlib, subprocess, os, json; R = pathlib.Path(__file__).parent; sys.path[:0] = [str(R / 'lib'), str(R / 'scenes')]
from scenes import *
import gate03_desc as D
DIR = RESULTS / 'phase03'; O = OUT / 'gate03'; O.mkdir(parents=True, exist_ok=True); BL = os.environ['BLENDER']; N = 512
def blender(*a, timeout=900, validation=1): p = subprocess.run([BL, '-b', *map(str, a)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout, env=dict(os.environ, TAMBORA_VALIDATION=str(validation))); return p.stdout.decode('utf8', 'replace')
def through_blender(blend, name, tier, n, **kw):
    log = blender('--factory-startup', blend, '-P', R / 'lib/blend_render.py', '--', O / name, tier, n, 100, 'denoiser=NONE', **kw); (O / f'{name}.log').write_text(log); return np.load(O / f'{name}.npy'), json.loads((O / f'{name}.json').read_text()), log
def standalone(e, tier, n):
    s = Scene(e); m = {k: s.mesh(*g, normals=(g[0] / np.linalg.norm(g[0], axis=1, keepdims=True)) if sm else None) for k, (g, sm) in D.MESHES.items()}; t = {k: s.material(**kw) for k, kw in D.MATERIALS.items()}
    for a, b, M in D.OBJECTS: s.add(m[a], t[b], M)
    for k, kw in D.LIGHTS: s.light(k, **kw)
    s.world(D.WORLD, 1.); s.camera(D.EYE, D.AT, D.FOV, D.W / D.H); return s.render(D.W, D.H, tier=tier, samples=n, **D.SETTINGS)
def lum(a): return a[..., :3] @ np.array([.2126, .7152, .0722], np.float32)
def blocks(a, k=8): h, w = a.shape[0] // k * k, a.shape[1] // k * k; return a[:h, :w, :3].reshape(h // k, k, w // k, k, 3).mean((1, 3))
with gpu_lock():
    g = Gate(3, 12); rows = []
    log = blender('--factory-startup', '-P', R / 'scenes/build_gate03.py', '--', O / 'gate03.blend', O / 'instances.blend'); g.check('test files written by plain Blender', (O / 'gate03.blend').exists() and (O / 'instances.blend').exists() and 'Error' not in log, log[-300:] if 'Error' in log else '')
    def match():
        with Engine() as e:
            for tier, n in ((3, N), (0, 64)):
                a = standalone(e, tier, n); b, info, log = through_blender(O / 'gate03.blend', f'bridge_t{tier}', tier, n); d = np.abs(blocks(a) - blocks(b)).max(-1) / np.maximum(lum(blocks(a)), .05); rows.extend([(f'standalone, tier {tier}, {n}', a), (f'Blender background render, tier {tier}, {n}', b), ('difference x 10', np.abs(a - b)[..., :3] * 10)])
                g.check(f'tier {tier}: mean brightness matches', abs(lum(a).mean() / lum(b).mean() - 1) < .003, f'{lum(a).mean():.5f} {lum(b).mean():.5f}')
                g.check(f'tier {tier}: images match (8x8 blocks)', np.median(d) < .004 and np.percentile(d, 99) < .04, f'median {np.median(d):.5f} p99 {np.percentile(d, 99):.4f} max {d.max():.4f}')
                g.check(f'tier {tier}: Blender log clean', 'VALIDATION' not in log.upper().replace('TAMBORA_VALIDATION', '') and 'Traceback' not in log and info['warnings'] == 0, f"warnings {info['warnings']}, {info['instances']} instances, {info['lights']} lights")
            g.check('validation clean (standalone)', e.info().validationErrors == 0)
        sheet(DIR / 'bridge.png', rows, 3, 'Gate 3: the same scene through the raw API and through a .blend file.')
    g.run('match', match)
    def instances():
        
        b, info, log = through_blender(O / 'instances.blend', 'instances', 3, 128)
        with gpu_lock(exclusive=True): times = through_blender(O / 'instances.blend', 'instances_time', 3, 1, validation=0)[1] # as users have it: the validation layers add 1.2 s to the pipelines made meanwhile
        g.check('9100 instances arrive', info['instances'] == 9101, info['instances']); g.check('instances share 4 or fewer meshes', info['meshes'] <= 4, info['meshes']); g.check('sync under 1.7 s', times['sync_seconds'] < 1.7, f"sync {times['sync_seconds']:.2f} s, render {times['render_seconds']:.2f} s")
        g.check('image finite and lit', np.isfinite(b).all() and lum(b).min() > .001 and 'Traceback' not in log, f'min {lum(b).min():.4f} mean {lum(b).mean():.3f}'); sheet(DIR / 'instances.png', [(f"{info['instances']} instances, {info['instanced_triangles']:,} triangles, 128 samples", b)], 1, 'Linked objects, collection instances and vertex instances in one file.')
    g.run('instances', instances); ok = g.finish()
sys.exit(0 if ok else 1)
