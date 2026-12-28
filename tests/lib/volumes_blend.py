"""Runs inside Blender: blender -b -P volumes_blend.py -- make DIR   builds the test scenes (smoke and fire, OpenVDB object, geometry nodes volume, world fog)
                        blender -b x.blend -P volumes_blend.py -- cycles OUT SAMPLES   renders one with Cycles on the CPU as the reference (.npy, .png)"""
import bpy, sys, math, pathlib, time, json
import numpy as np
a = sys.argv[sys.argv.index('--') + 1:]
def cam(sc, eye, target, lens=50):
    from mathutils import Vector
    c = bpy.data.objects.new('Cam', bpy.data.cameras.new('Cam')); c.location = eye; c.rotation_euler = (Vector(target) - Vector(eye)).to_track_quat('-Z', 'Y').to_euler(); c.data.lens = lens; sc.collection.objects.link(c); sc.camera = c
def mat(name, sh=None, vol=None, **kw):
    m = bpy.data.materials.new(name); t = m.node_tree; t.nodes.clear(); o = t.nodes.new('ShaderNodeOutputMaterial')
    for kind, sock in ((sh, 'Surface'), (vol, 'Volume')):
        if not kind: continue
        n = t.nodes.new(kind); t.links.new(n.outputs[0], o.inputs[sock])
        for k, v in kw.items():
            if k in n.inputs: n.inputs[k].default_value = v
    return m
def lamp(sc, kind, loc, target, energy, **kw):
    from mathutils import Vector
    l = bpy.data.lights.new('L', kind); l.energy = energy
    for k, v in kw.items(): setattr(l, k, v)
    o = bpy.data.objects.new('L', l); o.location = loc; o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler(); sc.collection.objects.link(o)
def start(world=(.05, .06, .08), strength=1.):
    bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene; sc.render.resolution_x, sc.render.resolution_y = 480, 360; sc.view_settings.view_transform = 'Standard'; w = bpy.data.worlds.new('W'); sc.world = w; t = w.node_tree; t.nodes.clear(); b = t.nodes.new('ShaderNodeBackground'); o = t.nodes.new('ShaderNodeOutputWorld'); t.links.new(b.outputs[0], o.inputs[0]); b.inputs[0].default_value = (*world, 1); b.inputs[1].default_value = strength; return sc
def floor(z=0., col=(.5, .5, .5, 1)): bpy.ops.mesh.primitive_plane_add(size=30, location=(0, 0, z)); bpy.context.object.data.materials.append(mat('Floor', 'ShaderNodeBsdfDiffuse', Color=col))
if a[0] == 'make':
    D = pathlib.Path(a[1]).resolve(); D.mkdir(parents=True, exist_ok=True); save = lambda n: bpy.ops.wm.save_as_mainfile(filepath=str(D / (n + '.blend')))
    import openvdb as vdb
    # a cloud: fractal noise in a ball, with a Principled Volume and a sun
    n = 96; rng = np.random.default_rng(4); z, y, x = np.mgrid[0:n, 0:n, 0:n] / (n - 1) * 2 - 1; f = np.zeros((n, n, n)); from numpy.fft import fftn, ifftn, fftfreq
    k = np.sqrt(sum(q * q for q in np.meshgrid(*(fftfreq(n) * n,) * 3))); k[0, 0, 0] = 1; f = ifftn(fftn(rng.standard_normal((n, n, n))) * k ** -2.6 * (k > 1.5)).real; f /= f.std(); d = np.clip(1.1 - 1.5 * np.sqrt(x * x + y * y + z * z) + .35 * f, 0, 1).astype(np.float32)
    g = vdb.FloatGrid(); g.copyFromArray(d, ijk=(-n // 2,) * 3, tolerance=1e-4); g.name = 'density'; g.transform = vdb.createLinearTransform(2.4 / n); vdb.write(str(D / 'cloud.vdb'), grids=[g])
    sc = start((.25, .4, .7), 1.); floor(); bpy.ops.object.volume_import(filepath=str(D / 'cloud.vdb')); v = bpy.context.object; v.location = (0, 0, 1.6); v.rotation_euler = (.2, .1, .5); v.data.materials.append(mat('Cloud', vol='ShaderNodeVolumePrincipled', Density=12., Anisotropy=.3)); v.data.materials[0].node_tree.nodes['Principled Volume'].inputs['Color'].default_value = (.95, .95, .95, 1)
    lamp(sc, 'SUN', (0, 0, 5), (3, 2, 2), 4., angle=.02); cam(sc, (0, -7, 1.8), (0, 0, 1.3)); sc.cycles.volume_bounces = 4; save('vdb')
    # geometry nodes: volume cube, density from a noise field, no file behind it
    sc = start((.3, .3, .3), 1.); floor(); me = bpy.data.meshes.new('GN'); ob = bpy.data.objects.new('GN', me); sc.collection.objects.link(ob); t = bpy.data.node_groups.new('G', 'GeometryNodeTree'); t.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    vc = t.nodes.new('GeometryNodeVolumeCube'); ns = t.nodes.new('ShaderNodeTexNoise'); mr = t.nodes.new('ShaderNodeMapRange'); sm = t.nodes.new('GeometryNodeSetMaterial'); o = t.nodes.new('NodeGroupOutput'); ns.inputs['Scale'].default_value = 2.; mr.inputs['From Min'].default_value = .5; mr.inputs['From Max'].default_value = .65
    for q in ('Resolution X', 'Resolution Y', 'Resolution Z'): vc.inputs[q].default_value = 48
    sm.inputs['Material'].default_value = mat('Red', vol='ShaderNodeVolumePrincipled', Density=6., Color=(.9, .35, .2, 1)); t.links.new(ns.outputs[0], mr.inputs['Value']); t.links.new(mr.outputs[0], vc.inputs['Density']); t.links.new(vc.outputs[0], sm.inputs['Geometry']); t.links.new(sm.outputs[0], o.inputs[0]); ob.modifiers.new('g', 'NODES').node_group = t; ob.location = (0, 0, 1.1)
    lamp(sc, 'AREA', (2.5, -2, 4), (0, 0, 1), 300., size=1.); cam(sc, (1.5, -6, 2.4), (0, 0, 1)); save('geonodes')
    # world fog with spot lights, a sphere in one cone
    sc = start((0, 0, 0), 0.); w = sc.world.node_tree; vs = w.nodes.new('ShaderNodeVolumeScatter'); vs.inputs['Density'].default_value = .08; vs.inputs['Anisotropy'].default_value = .2; w.links.new(vs.outputs[0], next(q for q in w.nodes if q.type == 'OUTPUT_WORLD').inputs['Volume']); floor(); bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=.45, location=(-1.2, 0, 1.6)); bpy.ops.object.shade_smooth(); bpy.context.object.data.materials.append(mat('Ball', 'ShaderNodeBsdfDiffuse', Color=(.8, .2, .1, 1)))
    lamp(sc, 'SPOT', (-1.2, 0, 4.5), (-1.2, 0, 0), 900., spot_size=.6, spot_blend=.15, shadow_soft_size=.03); lamp(sc, 'SPOT', (2.8, .5, 4), (1, 0, 0), 700., spot_size=.45, spot_blend=.3, shadow_soft_size=.03, color=(.4, .6, 1)); cam(sc, (0, -8.5, 2), (0, 0, 1.9), 42); save('fog')
    # smoke and fire
    sc = start((.03, .04, .06), 1.); floor(); bpy.ops.mesh.primitive_uv_sphere_add(radius=.35, location=(0, 0, .6)); fl = bpy.context.object; fl.hide_render = True; m = fl.modifiers.new('f', 'FLUID'); m.fluid_type = 'FLOW'; s = m.flow_settings; s.flow_type = 'BOTH'; s.flow_behavior = 'INFLOW'; s.fuel_amount = 1.2
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 2.05)); dm = bpy.context.object; dm.scale = (2.4, 2.4, 4); m = dm.modifiers.new('f', 'FLUID'); m.fluid_type = 'DOMAIN'; s = m.domain_settings; s.domain_type = 'GAS'; s.resolution_max = 64; s.cache_directory = str(D / 'fluid'); s.cache_type = 'ALL'; s.cache_frame_start, s.cache_frame_end = 1, 24; s.use_adaptive_domain = False
    dm.data.materials.append(mat('Fire', vol='ShaderNodeVolumePrincipled', Density=8., Color=(.4, .4, .4, 1))); p = dm.data.materials[0].node_tree.nodes['Principled Volume']; p.inputs['Blackbody Intensity'].default_value = 1.; lamp(sc, 'AREA', (3, -2, 4), (0, 0, 2), 250., size=1.); cam(sc, (0, -8.5, 2.2), (0, 0, 1.9)); sc.frame_end = 24; save('fire')
    with bpy.context.temp_override(object=dm, active_object=dm): print('bake', bpy.ops.fluid.bake_all())
    sc.frame_set(24); ds = dm.evaluated_get(bpy.context.evaluated_depsgraph_get()).modifiers[0].domain_settings; print('flame', max(ds.flame_grid) if len(ds.flame_grid) else None, 'density', max(ds.density_grid) if len(ds.density_grid) else None, tuple(ds.domain_resolution)); save('fire')
else:
    sc = bpy.context.scene; r = sc.render; r.engine = 'CYCLES'; c = sc.cycles; c.device = 'CPU'; c.samples = int(a[2]); c.use_denoising = c.use_adaptive_sampling = False; r.threads_mode = 'FIXED'; r.threads = 48
    im = r.image_settings; im.file_format = 'OPEN_EXR'; im.color_depth = '32'; r.filepath = a[1] + '.exr'; t = time.time(); bpy.ops.render.render(write_still=True); t = time.time() - t
    px = bpy.data.images.load(a[1] + '.exr'); v = np.empty(len(px.pixels), np.float32); px.pixels.foreach_get(v); np.save(a[1] + '.npy', v.reshape(px.size[1], px.size[0], -1)[::-1]); json.dump(dict(seconds=t, samples=c.samples), open(a[1] + '.json', 'w'))
