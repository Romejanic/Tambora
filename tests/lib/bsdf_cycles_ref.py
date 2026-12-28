"""Runs inside Blender (started by tests/test_bsdf.py --cycles): renders the Principled spheres of the contact sheet with Cycles on the CPU.
argv after --: cases.json, environment.exr, out.npy, cell size, samples"""
import bpy, sys, json, math, os, tempfile
import numpy as np
cases, env, out, cell, spp = sys.argv[sys.argv.index('--') + 1:]; cases = json.load(open(cases)); cell = int(cell)
bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene; sc.render.engine = 'CYCLES'; cy = sc.cycles
cy.device = 'CPU'; cy.samples = int(spp); cy.use_adaptive_sampling = False; cy.use_denoising = False; cy.pixel_filter_type = 'BOX'; cy.sample_clamp_indirect = 0; cy.sample_clamp_direct = 0; cy.blur_glossy = 0; cy.caustics_reflective = cy.caustics_refractive = True
cy.max_bounces = cy.diffuse_bounces = cy.glossy_bounces = cy.transmission_bounces = cy.transparent_max_bounces = 62
r = sc.render; r.resolution_x = r.resolution_y = cell; r.resolution_percentage = 100; r.image_settings.file_format = 'OPEN_EXR'; r.image_settings.color_depth = '32'; r.image_settings.color_mode = 'RGB'
w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True; nt = w.node_tree; nt.nodes.clear(); t = nt.nodes.new('ShaderNodeTexEnvironment'); t.image = bpy.data.images.load(env); t.image.colorspace_settings.name = 'Non-Color'; t.interpolation = 'Closest'
bg, o = nt.nodes.new('ShaderNodeBackground'), nt.nodes.new('ShaderNodeOutputWorld'); nt.links.new(t.outputs[0], bg.inputs[0]); nt.links.new(bg.outputs[0], o.inputs[0]); w.cycles.sampling_method = 'NONE'  # with world light sampling Cycles itself gains up to 20% energy on rough glass in a white furnace
bpy.ops.mesh.primitive_uv_sphere_add(segments=512, ring_count=256, radius=1); ob = bpy.context.object; bpy.ops.object.shade_smooth()
cd = bpy.data.cameras.new('c'); cam = bpy.data.objects.new('c', cd); sc.collection.objects.link(cam); sc.camera = cam; cd.type = 'ORTHO'; cd.ortho_scale = 2.2; cam.location = (0, -3, 0); cam.rotation_euler = (math.pi / 2, 0, 0)
NAMES = dict(baseColor='Base Color', metallic='Metallic', roughness='Roughness', ior='IOR', diffuseRoughness='Diffuse Roughness', specLevel='Specular IOR Level', specTint='Specular Tint', anisotropic='Anisotropic', anisoRotation='Anisotropic Rotation', transmission='Transmission Weight',
             coatWeight='Coat Weight', coatRoughness='Coat Roughness', coatIor='Coat IOR', coatTint='Coat Tint', sheenWeight='Sheen Weight', sheenRoughness='Sheen Roughness', sheenTint='Sheen Tint', filmNm='Thin Film Thickness', filmIor='Thin Film IOR')
res = np.zeros((len(cases), cell, cell, 3), np.float32); tmp = os.path.join(tempfile.mkdtemp(), 'r.exr'); r.filepath = tmp
for k, c in enumerate(cases):
    if c is None: continue
    m = bpy.data.materials.new('m'); m.use_nodes = True; nt = m.node_tree; nt.nodes.clear(); p, o = nt.nodes.new('ShaderNodeBsdfPrincipled'), nt.nodes.new('ShaderNodeOutputMaterial'); nt.links.new(p.outputs[0], o.inputs['Surface']); p.distribution = 'MULTI_GGX'
    tg = nt.nodes.new('ShaderNodeTangent'); tg.direction_type = 'RADIAL'; tg.axis = 'Z'; nt.links.new(tg.outputs[0], p.inputs['Tangent'])
    for n, v in c.items():
        if n == 'mode':
            if v & 8:
                s = next((i for i in p.inputs if 'thin' in i.name.lower() and 'wall' in i.name.lower()), None); print('thin wall socket', s and s.name, [i.name for i in p.inputs] if s is None else '')
                if s is not None: s.default_value = True
                elif hasattr(p, 'thin_walled'): p.thin_walled = True
            continue
        s = p.inputs[NAMES[n]]; s.default_value = (*(v if isinstance(v, (list, tuple)) else (v,) * 3), 1) if s.type == 'RGBA' else v
    ob.data.materials.clear(); ob.data.materials.append(m); bpy.ops.render.render(write_still=True); im = bpy.data.images.load(tmp); im.colorspace_settings.name = 'Non-Color'; a = np.zeros(cell * cell * im.channels, np.float32); im.pixels.foreach_get(a); res[k] = a.reshape(cell, cell, -1)[::-1, :, :3]; bpy.data.images.remove(im)
np.save(out, res); print('CYCLES REFERENCE DONE')
