import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import math
tambora.register()


def subdivided(sc, adaptive=True):
    bpy.ops.mesh.primitive_cube_add(); o = bpy.context.object; bpy.ops.object.shade_smooth(); m = o.modifiers.new('s', 'SUBSURF'); m.levels = 1; m.render_levels = 2; m.use_adaptive_subdivision = adaptive; return o, m
def last_mesh(): s = recorded(); return s.meshes[int(s.instances[0]['mesh'])]


def adaptive_subdivision():
    sc = reset(); camera(sc); o, m = subdivided(sc); sc.cycles.dicing_rate = 2.; sc.cycles.max_subdivisions = 7; m.adaptive_pixel_size = 1.5; render(); d = last_mesh(); check('pixel rate = modifier x scene', d['dicing'] == (0, 3., 7), d['dicing']); check('render levels below it', len(d['pos']) == 98, len(d['pos']))
    m.adaptive_space = 'OBJECT'; m.adaptive_object_edge_length = .25; render(); d = last_mesh(); check('object space rate', d['dicing'][0] == 1 and abs(d['dicing'][1] - .5) < 1e-6, d['dicing'])
    m.use_adaptive_subdivision = False; render(); check('off unless the user enabled it', last_mesh()['dicing'] is None); m.use_adaptive_subdivision = True; m.show_render = False; render(); check('hidden modifier', last_mesh()['dicing'] is None)
    m.show_render = True; o.modifiers.new('t', 'TRIANGULATE'); render(); check('only as the last modifier', last_mesh()['dicing'] is None)


def flat_faces():
    sc = reset(); camera(sc); bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=6); o = bpy.context.object; bpy.ops.object.shade_smooth(); me = o.data; mat = [bpy.data.materials.new(n) for n in 'ab']; [me.materials.append(x) for x in mat]
    render(); check('smooth mesh needs no flags', last_mesh()['mat'] is None); n = len(me.polygons); me.polygons.foreach_set('use_smooth', [i % 3 != 0 for i in range(n)]); me.polygons.foreach_set('material_index', [i % 2 for i in range(n)]); me.update(); render(); d = last_mesh()
    tp = np.empty(len(d['idx']), np.int32); me.calc_loop_triangles(); me.loop_triangle_polygons.foreach_get('value', tp); check('bit 31 marks flat faces, slots stay', ((d['mat'] >> 31 == (tp % 3 == 0)) & ((d['mat'] & 0x7fffffff) == tp % 2)).all())


def moving_camera():
    sc = reset(); c = camera(sc); bpy.ops.mesh.primitive_cube_add(); sc.render.use_motion_blur = True; sc.render.motion_blur_shutter = 1.; c.keyframe_insert('location', frame=0); c.location.x += 4; c.keyframe_insert('location', frame=2); sc.frame_set(1); render(); q = recorded().camera
    a, b = (np.array(q[k][:]).reshape(3, 4) for k in ('matrix', 'matrixNext')); check('camera pose at shutter open and close', np.abs(a - b).max() > .5, (a[0, 3], b[0, 3]))


def options():
    from tambora import properties as P
    sc = reset(); camera(sc); bpy.ops.mesh.primitive_cube_add(); render(); check('subsurface transport by default', recorded().settings['subsurface'] == 0); sc.tambora.fast_subsurface = True; render(); check('fast subsurface option', recorded().settings['subsurface'] == 1)


run(adaptive_subdivision, flat_faces, moving_camera, options)
