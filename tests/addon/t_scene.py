import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import hashlib
tambora.register()
args = sys.argv[sys.argv.index('--') + 1:]; path = args[0]; name = args[1]


def export():
    """Export an untouched .blend through the recording library; the file is opened read-only and never saved."""
    h = hashlib.md5(open(path, 'rb').read()).hexdigest(); bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False); sc = bpy.context.scene; orig = sc.render.engine; sc.render.engine = 'TAMBORA'; sc.tambora.samples = 1; sc.render.use_compositing = sc.render.use_sequencer = False
    cy = sc.cycles; print(f'INFO\t{name}: engine {orig}, {sc.render.resolution_x}x{sc.render.resolution_y}@{sc.render.resolution_percentage}%, Cycles samples {cy.samples}, objects {len(bpy.data.objects)}, motion blur {sc.render.use_motion_blur}')
    st = render(); s = recorded(); from tambora import fake_lib
    check(f'{name}: exported without errors', st.get('instances', 0) > 0 and not fake_lib.instance.history, fake_lib.instance.history[:3] or f'{st["instances"]} instances, {st["meshes"]} meshes, {st["triangles"]} unique / {st["instanced_triangles"]} instanced triangles, {st["lights"]} lights, {st["materials"]} materials, {st["images"]} images ({st["image_bytes"] / 2**20:.0f} MB)')
    print(f'INFO\t{name}: sync {st["sync_seconds"]:.2f} s (walk {st["walk"]:.2f}, materials and images {st["compile"]:.2f}, geometry {st["geometry"]:.2f}, rest {st["finish"]:.2f}); {st["warnings"]} warnings')
    # every renderable mesh object of the render depsgraph must be there, at the right place (evaluated by Blender itself)
    from tambora.util import crypto_id; a = s.instances; dg = bpy.context.evaluated_depsgraph_get(); miss = []; off = []; n = 0
    for o in dg.objects:
        if o.type != 'MESH' or o.hide_render or any(m.type in ('NODES', 'PARTICLE_SYSTEM', 'FLUID') or m.show_render != m.show_viewport or m.type in ('SUBSURF', 'MULTIRES', 'ARRAY', 'MIRROR') for m in o.modifiers) or not len(o.data.polygons) or o.instance_type != 'NONE': continue
        if not any(not c.hide_render for c in o.original.users_collection): continue
        i = np.nonzero(a['cryptoObject'] == crypto_id(o.name))[0]; n += 1
        if not len(i): miss.append(o.name); continue
        d = min(np.abs(a[j]['matrix'].reshape(3, 4) - np.array(o.matrix_world)[:3]).max() for j in i)
        if d > 1e-3: off.append((o.name, d))
        if len(i) == 1 and not sc.render.use_motion_blur:
            c = np.array([o.matrix_world @ v.co for v in o.data.vertices]); lo, hi = bounds(s, i[0])
            if not (np.allclose(lo, c.min(0), atol=1e-3) and np.allclose(hi, c.max(0), atol=1e-3)): off.append((o.name, 'bounds'))
    check(f'{name}: objects present and placed', not off and n > 0, f'{n} objects compared, {len(miss)} absent {miss[:4]}, {off[:3]}'); c = s.camera; P = np.array(sc.camera.evaluated_get(dg).calc_matrix_camera(dg, x=sc.render.resolution_x, y=sc.render.resolution_y, scale_x=sc.render.pixel_aspect_x, scale_y=sc.render.pixel_aspect_y)); f = c['frustum']; check(f'{name}: camera', c['type'] != 0 or np.allclose(((P[0, 2] - 1) / P[0, 0], (P[0, 2] + 1) / P[0, 0], (P[1, 2] - 1) / P[1, 1], (P[1, 2] + 1) / P[1, 1]), f, atol=1e-4), f)
    t = render(); check(f'{name}: second render', t['instances'] == st['instances'], f'sync {t["sync_seconds"]:.2f} s'); check(f'{name}: file untouched', hashlib.md5(open(path, 'rb').read()).hexdigest() == h)


run(export)
