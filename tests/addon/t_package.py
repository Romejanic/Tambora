"""Builds the extension, installs it into an empty user folder and enables it, as a user would."""
import sys, os, pathlib, subprocess, traceback
import bpy
ROOT = pathlib.Path(__file__).resolve().parents[2]
def check(name, ok, detail=''): print(f'CHECK\t{"PASS" if ok else "FAIL"}\t{name}\t{str(detail)[:400]}'.replace('\n', ' '), flush=True)


def main():
    import importlib
    out = ROOT / 'tests/out/addon/tambora.zip'; sys.path.insert(0, str(ROOT / 'tools')); package = importlib.import_module('package'); real = os.environ.get('TAMBORA_LIB', ''); libs = [p for p in (real, str(ROOT / 'build/tambora.so')) if os.path.isfile(p)][:1]
    package.build(out, libs, bpy.app.binary_path); import zipfile; names = {n.split('/', 1)[-1] if n.startswith('tambora/') else n for n in zipfile.ZipFile(out).namelist()}; check('package contents', {'blender_manifest.toml', '__init__.py', 'tambora.h', 'vm_ops.h', 'engine.py', 'export/__init__.py'} <= names and not any('fake' in n or '__pycache__' in n for n in names), len(names))
    check('install', bpy.ops.extensions.package_install_files(filepath=str(out), repo='user_default', enable_on_install=True) == {'FINISHED'}); mod = next((k for k in sys.modules if k.startswith('bl_ext.') and k.endswith('.tambora')), None); check('enabled as an extension', mod is not None and hasattr(bpy.types.Scene, 'tambora'), mod)
    B = importlib.import_module(mod + '.binding'); folder = pathlib.Path(sys.modules[mod].__file__).parent; check('the header comes from the package', pathlib.Path(B._find('tambora.h')).parent == folder and ROOT not in folder.parents or str(ROOT / '.cache') in str(folder), folder)
    if (folder / 'vm.py').is_file(): vm = importlib.import_module(mod + '.vm'); check('material compiler loads', len(vm.compile_material(None).code) > 10)
    if libs: os.environ.pop('TAMBORA_LIB', None); check('the library comes from the package', pathlib.Path(B.library_path()).parent == folder / 'lib', B.library_path())
    bpy.context.scene.render.engine = 'TAMBORA'; check('engine selectable', bpy.context.scene.render.engine == 'TAMBORA'); import addon_utils; addon_utils.disable(mod); check('disable', not hasattr(bpy.types.Scene, 'tambora')); bpy.ops.extensions.package_uninstall(repo_index=[r.module for r in bpy.context.preferences.extensions.repos].index('user_default'), pkg_id='tambora')


try: main()
except (Exception, SystemExit) as e: traceback.print_exc(); check('package script', False, f'{type(e).__name__}: {e}')
print('CHECK\tDONE\t\t', flush=True)
