"""Runs inside Blender (started by tests/test_matx.py blender): the same scenes through Cycles (CPU) or through the add-on.
argv after --: CYCLES | TAMBORA, samples, size factor, out.npz"""
import bpy, sys, os, math, pathlib, tempfile
import numpy as np
engine, samples, K, out = sys.argv[sys.argv.index('--') + 1:]; K = int(K); res = {}; tmp = os.path.join(tempfile.mkdtemp(), 'r.exr')
if engine == 'TAMBORA': sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / 'addon')); import tambora; tambora.register()
def base(w=320, h=240, eye=(0, -6, 2.5), rot=(math.radians(68), 0, 0), floor=True):
    bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene; r = sc.render; r.resolution_x, r.resolution_y, r.resolution_percentage = w, h, 100 * K; r.image_settings.file_format = 'OPEN_EXR'; r.image_settings.color_depth = '32'; r.image_settings.color_mode = 'RGBA'; r.filepath = tmp
    c = sc.cycles; c.samples = int(samples); c.use_adaptive_sampling = c.use_denoising = False; c.pixel_filter_type = 'BOX'; c.sample_clamp_indirect = 0; c.max_bounces = 8; c.device = 'CPU'
    W = bpy.data.worlds.new('w'); sc.world = W; W.use_nodes = True; next(n for n in W.node_tree.nodes if n.type == 'BACKGROUND').inputs[0].default_value = (.3, .35, .45, 1)
    cam = bpy.data.objects.new('c', bpy.data.cameras.new('c')); cam.location = eye; cam.rotation_euler = rot; cam.data.lens = 50; sc.collection.objects.link(cam); sc.camera = cam
    l = bpy.data.lights.new('s', 'SUN'); l.energy = 3; l.angle = .05; lo = bpy.data.objects.new('s', l); lo.rotation_euler = (.7, 0, .7); sc.collection.objects.link(lo)
    if floor: bpy.ops.mesh.primitive_plane_add(size=30, location=(0, 0, -1)); bpy.context.object.data.materials.append(mat('floor', (.5, .5, .5)))
    return sc, cam
def mat(name, color, **kw):
    m = bpy.data.materials.new(name); m.use_nodes = True; b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'); b.inputs['Base Color'].default_value = (*color, 1)
    for k, v in kw.items(): b.inputs[k.replace('_', ' ')].default_value = v
    return m
def displaced(method, scale=3., height=.3):
    m = mat('d', (.7, .55, .35), Roughness=.45); nt = m.node_tree; o = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL'); t, d = nt.nodes.new('ShaderNodeTexNoise'), nt.nodes.new('ShaderNodeDisplacement'); t.inputs['Scale'].default_value = scale; t.inputs['Detail'].default_value = 3; d.inputs['Scale'].default_value = height
    nt.links.new(next(x for x in t.outputs if x.name in ('Fac', 'Factor') and x.enabled), d.inputs['Height']); nt.links.new(d.outputs[0], o.inputs['Displacement']); m.displacement_method = method; return m
def bumped(scale=3., height=.3): # the same height through a Bump node
    m = mat('q', (.7, .55, .35), Roughness=.45); nt = m.node_tree; b = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'); t, u = nt.nodes.new('ShaderNodeTexNoise'), nt.nodes.new('ShaderNodeBump'); t.inputs['Scale'].default_value = scale; t.inputs['Detail'].default_value = 3; u.inputs['Distance'].default_value = height; u.inputs['Strength'].default_value = 1
    nt.links.new(next(x for x in t.outputs if x.name in ('Fac', 'Factor') and x.enabled), u.inputs['Height']); nt.links.new(u.outputs[0], b.inputs['Normal']); return m
def ball(m, loc=(0, 0, 0), sub=6, r=1.): bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=sub, radius=r, location=loc); o = bpy.context.object; bpy.ops.object.shade_smooth(); o.data.materials.append(m); return o
def key(o, path, a, b): setattr(o, path, a); o.keyframe_insert(path, frame=0); setattr(o, path, b); o.keyframe_insert(path, frame=2)
def linear():
    for a in bpy.data.actions:
        for c in (a.fcurves if hasattr(a, 'fcurves') else [c for l in a.layers for s in l.strips for b in s.channelbags for c in b.fcurves]):
            for k in c.keyframe_points: k.interpolation = 'LINEAR'
def shot(name, sc):
    sc.render.engine = engine; bpy.ops.render.render(write_still=True); im = bpy.data.images.load(tmp); im.colorspace_settings.name = 'Non-Color'; w, h = im.size; a = np.empty(w * h * im.channels, np.float32); im.pixels.foreach_get(a); res[name] = a.reshape(h // K, K, w // K, K, -1).mean((1, 3))[::-1]; bpy.data.images.remove(im); print('SHOT', name, flush=True)
    if engine == 'TAMBORA': from tambora import engine as E; print('INFO', name, {k: E.last.get(k) for k in ('warnings', 'triangles')}, flush=True)
sc, _ = base(); ball(mat('p', (.7, .55, .35), Roughness=.45)); shot('no displacement', sc)
sc, _ = base(); ball(bumped()); shot('bump node', sc)
for method in ('BUMP', 'DISPLACEMENT', 'BOTH'): sc, _ = base(); ball(displaced(method), sub=6 if method != 'BOTH' else 4); shot(f'displacement method {method}', sc)
sc, _ = base(); bpy.ops.mesh.primitive_cube_add(size=2); o = bpy.context.object; o.rotation_euler = (.3, 0, .5); bpy.ops.object.shade_smooth(); o.data.materials.append(displaced('DISPLACEMENT', 4., .25)); m = o.modifiers.new('s', 'SUBSURF'); m.levels = m.render_levels = 2; m.use_adaptive_subdivision = True; shot('adaptive subdivision', sc)
sc, cam = base(); sc.render.use_motion_blur = True; sc.render.motion_blur_shutter = 1.; sc.render.motion_blur_position = 'CENTER'; sc.frame_set(1); bpy.ops.mesh.primitive_cube_add(size=1.4); o = bpy.context.object; o.data.materials.append(mat('a', (.8, .25, .1))); key(o, 'rotation_euler', (0, 0, 0), (0, .4, 1.6)); key(o, 'location', (-1.5, 0, 0), (.5, 0, .4)); linear(); sc.frame_set(1); shot('moving object', sc)
sc, cam = base(); sc.render.use_motion_blur = True; sc.render.motion_blur_shutter = 1.; ball(mat('a', (.8, .25, .1)), sub=4); key(cam, 'location', (-.5, -6, 2.5), (.5, -6, 2.5)); linear(); sc.frame_set(1); shot('moving camera', sc)
sc, _ = base(); sc.render.film_transparent = True; next(o for o in bpy.data.objects if o.name.startswith('Plane')).is_shadow_catcher = True; ball(mat('a', (.8, .25, .1)), sub=5); shot('shadow catcher', sc)
sc, _ = base(floor=False); sc.render.film_transparent = True; sc.cycles.film_transparent_glass = True; ball(mat('g', (.4, .9, .6), Transmission_Weight=1., Roughness=0., IOR=1.45), sub=5); shot('film transparent glass', sc)
sc, _ = base(); ball(mat('s', (.8, .4, .25), Subsurface_Weight=1., Subsurface_Radius=(1., .4, .2), Subsurface_Scale=.3), sub=5); shot('subsurface', sc)
np.savez(out, **res); print('MATX BLENDER DONE')
