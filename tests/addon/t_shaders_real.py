"""Shader preparation with the real library, in an empty cache of its own: after the scene was prepared, F12 waits for no compile; after an
edit that needs a new variant, a pause and the preparation, the next F12 waits for none either; renders ask for nothing the general set misses."""
import sys, os, time, tempfile, shutil
CACHE = tempfile.mkdtemp(prefix='tambora_shaders_'); os.environ['TAMBORA_CACHE'] = CACHE; os.environ['__GL_SHADER_DISK_CACHE'] = '0'; os.environ['TAMBORA_SHADER_CHECK'] = '1'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import ctypes as C
from tambora import shaders, context, binding as B

tambora.register()


def status():
    c = context.Context(); st = shaders._status(c); c.close(); return st


def scene():
    sc = reset(); sc.tambora.tier = 'FULL'; sc.tambora.samples = 16; sc.tambora.denoiser = 'NONE'; camera(sc)
    m = bpy.data.materials.new('M'); m.use_nodes = True; o = add(sc, 'Cube', bpy.data.meshes.new('Cube'))
    import bmesh; b = bmesh.new(); bmesh.ops.create_cube(b, size=2); b.to_mesh(o.data); o.data.materials.append(m)
    l = add(sc, 'Lamp', bpy.data.lights.new('Lamp', 'POINT'), (3, -3, 4)); l.data.energy = 500; bpy.context.view_layer.update(); return sc, m


def prepared(what):
    """Waits for the queue, then F12. -> compiles the render waited for, seconds of the render"""
    t = time.perf_counter(); ok = shaders.wait(1200); prep = time.perf_counter() - t
    w0 = status().waited; t = time.perf_counter(); render(); took = time.perf_counter() - t; st = status()
    print(f'INFO\t{what}: preparation {prep:.1f} s, F12 {took:.2f} s, {st.waited - w0} compiles waited for, outside the general set {st.outside}', flush=True)
    return ok, st.waited - w0, st


def main():
    sc, m = scene(); shaders.prepare_scene(sc, bpy.context.view_layer); ok, waited, st = prepared('scene prepared')
    check('the queue empties', ok)
    check('F12 after preparing the scene waits for no compile', waited == 0, waited)
    check('the renders asked for no pipeline outside the general set', st.outside == 0, st.outside)
    t = m.node_tree; v = t.nodes.new('ShaderNodeTexGabor'); t.links.new(v.outputs['Value'], t.nodes['Principled BSDF'].inputs['Roughness'])
    bpy.context.view_layer.update(); check('the edit was noticed (depsgraph handler)', bool(shaders.S.dirty), shaders.S.dirty)
    shaders.S.last_edit = time.monotonic() - 1; shaders._settle()  # what the timer does after the pause
    print(f'INFO\tthe edit took {shaders.S.spent[-1][0] if shaders.S.spent else 0:.1f} ms on the main thread and queued {"something" if shaders.S.spent and shaders.S.spent[-1][1] else "nothing"}', flush=True)
    ok, waited, st = prepared('after an edit that needs a new variant')
    check('an edit that needs a new variant: the next F12 waits for no compile', ok and waited == 0, waited)
    check('still nothing outside the general set', st.outside == 0, st.outside)
    print(f'INFO\tcache {st.diskFiles} files before, written since {st.diskBytes / 2**20:.1f} MB', flush=True)


try: run(main)
finally: shutil.rmtree(CACHE, ignore_errors=True)
