"""The checks of tools/package_win.py must be able to fail: planted faults, no GPU, no Wine. A dry run of the script itself is `python tools/package_win.py`."""
import pathlib, shutil, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'tests/lib')]
import package_win as W
fails = []

def expect(name, want, fn):
    W.checks.clear(); fn(); got = W.checks[-1]; ok = got[1] == want; print('PASS' if ok else 'FAIL', name, got[2][:160]); fails.extend([] if ok else [name])

with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d); f = d / 'a.py'
    for name, want, text in (('clean module', True, '"""Uses /tmp in words only."""\nimport os\nopen("x", "rb"); open("y", encoding="utf-8")\n'), ('fork', False, 'import os\nos.fork()\n'), ('fcntl', False, 'def f():\n    import fcntl\n'), ('Linux path', False, 'p = "/tmp/cache"\n'),
                             ('open without encoding', False, 'open("x").read()\n'), ('read_text without encoding', False, 'import pathlib\npathlib.Path("x").read_text()\n'), ('signal', False, 'import signal\nsignal.SIGKILL\n')): f.write_text(text); expect(name, want, lambda: W.scan_python(d))
    (d / 'blender.crt').mkdir(); o = W.TOOLS / 'oidn/oidn-2.5.1.x64.windows/bin'
    if o.is_dir():
        for n in ('msvcp140.dll', 'vcruntime140.dll', 'vcruntime140_1.dll'): (d / 'blender.crt' / n).touch()
        cpu = [o / n for n in ('OpenImageDenoise_device_cpu.dll', 'OpenImageDenoise_core.dll', 'tbb12.dll')]; expect('complete set of libraries', True, lambda: W.check_imports(cpu, d)); expect('missing tbb12.dll', False, lambda: W.check_imports(cpu[:2], d)); expect('missing C runtime', False, lambda: ((d / 'blender.crt/msvcp140.dll').unlink(), W.check_imports(cpu, d)))
    (d / 'x.dll').write_bytes(b'MZ'); expect('damaged library', False, lambda: W.check_imports([d / 'x.dll'], d))
import tomllib, zipfile
G = W.install_guide  # the packager must actually use the validated guide
for script in (W.CHECK, W.FROM_DISK, W.CONFIGURE, W.WINDOW):
    compile(script, '<windows-package-check>', 'exec')

with tempfile.TemporaryDirectory() as tmp:
    base = pathlib.Path(tmp)
    stage = base / 'tambora'
    (stage / 'lib').mkdir(parents=True)
    shutil.copy2(ROOT / 'addon/tambora/blender_manifest.toml', stage)
    for n in ('__init__.py', 'shaders.py', 'tambora.h', 'vm_ops.h', 'lib/tambora.dll', 'lib/NRD.dll', 'lib/OpenImageDenoise.dll'):
        (stage / n).write_bytes(n.encode())
    archive = base / W.EXT_ZIP
    build = lambda: W.windows_extension(stage, archive, {'NRD/LICENSE.txt': ROOT / 'LICENSE'})
    expect('Windows extension', True, build)
    with zipfile.ZipFile(archive) as z:
        assert tomllib.loads(z.read('blender_manifest.toml').decode())['platforms'] == ['windows-x64']
        assert z.read('licenses/NRD/LICENSE.txt') == (ROOT / 'LICENSE').read_bytes()
        assert {n: z.read(n) for n in z.namelist()} == {p.relative_to(stage).as_posix(): p.read_bytes() for p in stage.rglob('*') if p.is_file()}
    (stage / 'shaders.py').unlink()
    expect('missing shader preparation module', False, build)

folder = pathlib.PureWindowsPath('Z:/Jörg Müller/Blender/5.3/extensions/system/tambora')
config = folder.parents[3] / 'portable/config'
installed = dict(folder=str(folder), dll=str(folder / 'lib/tambora.dll'), cache=str(config / 'tambora_cache'), config=str(config),
                 shader_preferences=True, shader_operator=True, missing=[])
for fault in ({}, {'dll': 'Z:/build-win/tambora.dll'}, {'missing': ['tbShadersPlan']}, {'shader_operator': False}, {'cache': 'Z:/other'}):
    W.checks.clear()
    W.check_install(installed | fault, folder)
    if all(ok for _, ok, _ in W.checks) == bool(fault): fails.append(f'installed path validation {fault}')

with zipfile.ZipFile(W.TOOLS / f'dl/{W.TOP}.zip') as z: names = z.namelist() + [W.EXT_ZIP, 'INSTALL.txt', f'{W.TOP}/portable/config/userpref.blend', f'{W.TOP}/tambora-licenses/LICENSE.txt'] + [f'{G.EXT}/{n}' for n in ('ui.py', 'properties.py', 'shaders.py', 'preview.py')] + [f'{W.TOP}/{n}' for n in W.SPEED_TEST]; files = {n: z.read(n).decode('utf-8', 'replace') for n in names if n.startswith(f'{W.TOP}/5.3/scripts/') and n.endswith('.py') and ('bl_ui/' in n or 'bl_pkg/' in n)}
files |= {f'{G.EXT}/{n}': (W.ROOT / 'addon/tambora' / n).read_text('utf-8') for n in ('ui.py', 'properties.py', 'shaders.py', 'preview.py')}; read = lambda n: files.get(n, ''); good = G.text('0' * 64, 1.4, W.EXT_ZIP)
for name, want, text, nm in (('the guide as written', True, good, names), ('empty guide', False, ' ', names), ('a file the package lacks', False, good + 'Run `blender_turbo.exe`.', names), ('a menu without proof', False, good + 'Use File > Magic.', names),
                             ('a menu whose code changed', False, good, names), ('the extension zip is missing', False, good, [n for n in names if n != W.EXT_ZIP])):
    rd = (lambda n: read(n).replace('text="Render Image"', 'text="Render"')) if 'changed' in name else read
    W.checks.clear(); expect(name, want, lambda: W.check('guide', not G.check(text, nm, rd), '; '.join(G.check(text, nm, rd))))
print(f'{len(fails)} failed'); sys.exit(bool(fails))
