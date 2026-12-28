"""Gate 9 scene, built inside Blender: 100 frames with a moving camera part, rotating and orbiting objects, textures, glass, metal, a glowing object and a flickering-prone thin grid.
blender -b --factory-startup -P tests/scenes/anim.py -- OUTDIR TIER SAMPLES W H"""
import bpy, sys, os, math, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / 'addon')); out, tier, spp, W, H = sys.argv[sys.argv.index('--') + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True); import tambora; tambora.register(); sc = bpy.context.scene; r = sc.render; r.engine = 'TAMBORA'; r.resolution_x, r.resolution_y = int(W), int(H); sc.tambora.tier = tier; sc.tambora.samples = int(spp); sc.frame_start, sc.frame_end = 1, 100
def mat(name, color, **kw):
    m = bpy.data.materials.new(name); m.use_nodes = True; b = m.node_tree.nodes['Principled BSDF']; b.inputs['Base Color'].default_value = (*color, 1)
    for k, v in kw.items(): b.inputs[k.replace('_', ' ')].default_value = v
    return m, b
def add(op, m, **kw): getattr(bpy.ops.mesh, op)(**kw); o = bpy.context.object; o.data.materials.append(m); return o
def keys(o, path, frames):
    for f, v in frames: setattr(o, path, v); o.keyframe_insert(path, frame=f)
def linear(o):
    a = o.animation_data.action
    for layer in a.layers:
        for s in layer.strips:
            for bag in s.channelbags:
                for c in bag.fcurves:
                    for k in c.keyframe_points: k.interpolation = 'LINEAR'
m, b = mat('floor', (.5, .5, .5), Roughness=.4); t = m.node_tree; c = t.nodes.new('ShaderNodeTexChecker'); c.inputs['Scale'].default_value = 12; c.inputs['Color1'].default_value = (.7, .65, .6, 1); c.inputs['Color2'].default_value = (.12, .16, .25, 1); co = t.nodes.new('ShaderNodeTexCoord'); t.links.new(co.outputs['UV'], c.inputs['Vector']); t.links.new(c.outputs['Color'], b.inputs['Base Color'])
add('primitive_plane_add', m, size=14); wall = add('primitive_plane_add', mat('wall', (.6, .25, .2), Roughness=.8)[0], size=14, location=(0, 4, 5), rotation=(math.pi / 2, 0, 0))
g = add('primitive_uv_sphere_add', mat('glass', (.9, 1, .95), Roughness=0, Transmission_Weight=1)[0], radius=.8, location=(-2, 0, .8), segments=48, ring_count=24); bpy.ops.object.shade_smooth()
s = add('primitive_uv_sphere_add', mat('metal', (.95, .75, .35), Metallic=1, Roughness=.25)[0], radius=.6, location=(1.5, -1, .6), segments=48, ring_count=24); bpy.ops.object.shade_smooth(); keys(s, 'location', [(1, (3, -1.5, .6)), (100, (-.2, -1.5, .6))]); linear(s)
cu = add('primitive_cube_add', mat('cube', (.2, .5, .8), Roughness=.5)[0], size=1.1, location=(1.4, 1.5, .9)); keys(cu, 'rotation_euler', [(1, (.3, .2, 0)), (100, (.3, .2, math.pi))]); linear(cu)
for i in range(14): add('primitive_cylinder_add', mat('bar', (.8, .8, .8), Roughness=.6)[0] if i == 0 else bpy.data.materials['bar'], radius=.02, depth=2, location=(-1 + i * .16, 2.8, 1))
e, eb = mat('glow', (0, 0, 0)); eb.inputs['Emission Color'].default_value = (1, .5, .2, 1); eb.inputs['Emission Strength'].default_value = 12; add('primitive_ico_sphere_add', e, radius=.15, location=(.3, .6, 1.7), subdivisions=3)
l = bpy.data.lights.new('key', 'AREA'); l.energy, l.size = 500, 2; o = bpy.data.objects.new('key', l); o.location = (3, -4, 6); o.rotation_euler = (.65, 0, .6); sc.collection.objects.link(o)
w = bpy.data.worlds.new('w'); w.use_nodes = True; n = next(x for x in w.node_tree.nodes if x.type == 'BACKGROUND') if w.node_tree.nodes else w.node_tree.nodes.new('ShaderNodeBackground'); n.inputs[0].default_value = (.35, .45, .6, 1); n.inputs[1].default_value = .4; sc.world = w
cam = bpy.data.cameras.new('cam'); cam.lens = 32; co = bpy.data.objects.new('cam', cam); co.location = (0, -8, 2.6); co.rotation_euler = (1.36, 0, 0); sc.collection.objects.link(co); sc.camera = co
keys(co, 'location', [(50, (0, -8, 2.6)), (100, (1.2, -7.6, 2.8))])  # first half: still camera (flicker in still regions shows); second half: slow move
r.image_settings.file_format = 'OPEN_EXR'; r.image_settings.color_depth = '16'; r.use_persistent_data = True; r.filepath = os.path.join(out, 'f_'); bpy.ops.render.render(animation=True)
import numpy as np; a = np.empty((100, int(H), int(W), 3), np.float32)
for f in range(100):
    p = os.path.join(out, f'f_{f + 1:04d}.exr'); im = bpy.data.images.load(p); im.colorspace_settings.name = 'Non-Color'; x = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(x); a[f] = x.reshape(int(H), int(W), -1)[::-1, :, :3]; bpy.data.images.remove(im); os.remove(p)
np.save(os.path.join(out, 'frames.npy'), a); print('ANIMDONE', flush=True)
