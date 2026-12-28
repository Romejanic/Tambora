"""End to end with the real library: TAMBORA_LIB=<path>, TAMBORA_VM=own or a folder."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
tambora.register()


def scene():
    sc = reset(); sc.view_settings.view_transform = 'Standard'; w = bpy.data.worlds.new('W'); sc.world = w; w.node_tree.nodes['Background'].inputs[0].default_value = (.3, .4, .6, 1) if 'Background' in w.node_tree.nodes else (0, 0, 0, 1); camera(sc, (5.5, -7, 4.2), (1.15, 0, .66)); r = sc.render; r.resolution_x, r.resolution_y = 320, 200
    def mat(name, color, **kw): m = bpy.data.materials.new(name); b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'); b.inputs['Base Color'].default_value = (*color, 1); [setattr(b.inputs[k.replace('_', ' ')], 'default_value', v) for k, v in kw.items()]; return m
    bpy.ops.mesh.primitive_plane_add(size=14); bpy.context.object.data.materials.append(mat('floor', (.5, .5, .5), Roughness=.6)); bpy.ops.mesh.primitive_monkey_add(location=(0, 0, 1)); o = bpy.context.object; o.modifiers.new('s', 'SUBSURF').render_levels = 2; bpy.ops.object.shade_smooth(); o.data.materials.append(mat('red', (.7, .12, .05), Roughness=.35)); bpy.ops.mesh.primitive_uv_sphere_add(location=(-2.2, 1, .8), radius=.8); bpy.ops.object.shade_smooth(); bpy.context.object.data.materials.append(mat('metal', (.9, .7, .3), Metallic=1., Roughness=.25))
    bpy.ops.mesh.primitive_cube_add(location=(2.2, .6, .6), size=1.2, rotation=(0, 0, .5)); c = bpy.context.object; m = mat('tex', (1, 1, 1)); im = bpy.data.images.new('t', 64, 64); y, x = np.mgrid[:64, :64]; px = np.ones((64, 64, 4), np.float32); px[..., 0] = x / 63; px[..., 1] = y / 63; px[..., 2] = ((x // 8 + y // 8) & 1) * .8; im.pixels.foreach_set(px.ravel()); t = m.node_tree.nodes.new('ShaderNodeTexImage'); t.image = im; m.node_tree.links.new(t.outputs[0], next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED').inputs['Base Color']); c.data.materials.append(m)
    for n, k, loc, e in (('a', 'AREA', (3, -3, 5), 300), ('p', 'POINT', (-4, -2, 3), 150), ('s', 'SPOT', (0, 0, 6), 200)): l = bpy.data.lights.new(n, k); l.energy = e; ob = add(sc, n, l, loc); ob.rotation_euler = (.5, .5, 0) if k == 'AREA' else (0, 0, 0)
    return sc


def world_without_light():
    """A world of strength 0 compiles to no program at all and must be black, not white."""
    for name, strength, want in (('zero', 0., 0.), ('constant', .5, .5 * .4)):
        sc = scene(); [bpy.data.objects.remove(o) for o in list(bpy.data.objects) if o.type in ('LIGHT', 'MESH')]; n = next(n for n in sc.world.node_tree.nodes if n.type == 'BACKGROUND'); n.inputs['Strength'].default_value = strength; n.inputs['Color'].default_value = (.4, .4, .4, 1); f = sc.render.image_settings; f.media_type = 'IMAGE'; f.file_format = 'OPEN_EXR'; f.color_depth = '32'; p = OUT / f'world_{name}.exr'; sc.render.filepath = str(p); sc.tambora.samples = 4; sc.cycles.use_denoising = False; sc.render.engine = 'TAMBORA'; bpy.ops.render.render(write_still=True); c = read_exr(p); check(f'world: {name}', np.allclose(c['G'], want, atol=1e-3), float(c['G'].mean()))



def register_count():
    """0 registers means "unknown" to the library, which then compiles every kernel for 256 registers and all node families."""
    from tambora import vm; p = vm.compile_material(None); check('a constant material says how small it is', p.registers >= 1 and p.families not in (0, 0xffffffff), (p.registers, p.families))



def without_ray_tracing():
    """A GPU without ray tracing (simulated): the render works in the raster tier and says so, in the words INSTALL.txt quotes."""
    from tambora import engine; sc = scene(); sc.tambora.force_no_rt = True; sc.tambora.samples = 4; sc.cycles.use_denoising = False; sc.render.engine = 'TAMBORA'; sc.render.filepath = str(OUT / 'no_rt.png'); got = []
    o = engine.TamboraRender._warnings; engine.TamboraRender._warnings = lambda self, w: (got.extend(w.lines()), o(self, w))[1]
    try: bpy.ops.render.render(write_still=True)
    finally: engine.TamboraRender._warnings = o
    check('without ray tracing: a picture and the warning', engine.last.get('samples') == 4 and any(engine.NO_RT in t for t in got), got)



def displacement_from_object_attribute():
    """True displacement whose height is an Object attribute (an Attribute node): the first render of a scene displaces before it uploads
    anything else, and a program that reads a table not yet on the GPU faults and hangs it (Sprite Fright, 'ground.log_bridge')."""
    def picture(lift, z, name):
        sc = reset(); camera(sc, (0, -6, 4), (.95, 0, 0)); bpy.ops.mesh.primitive_grid_add(size=3, x_subdivisions=8, y_subdivisions=8, location=(0, 0, z)); o = bpy.context.object; o['lift'] = lift
        m = bpy.data.materials.new('lifted'); m.use_nodes = True; N, L = m.node_tree.nodes, m.node_tree.links; N.clear(); out = N.new('ShaderNodeOutputMaterial'); e = N.new('ShaderNodeEmission'); L.new(e.outputs[0], out.inputs['Surface'])
        a = N.new('ShaderNodeAttribute'); a.attribute_type = 'OBJECT'; a.attribute_name = 'lift'; d = N.new('ShaderNodeDisplacement'); d.inputs['Midlevel'].default_value = 0; d.inputs['Scale'].default_value = 1
        L.new(a.outputs['Fac'], d.inputs['Height']); L.new(d.outputs[0], out.inputs['Displacement']); m.displacement_method = 'DISPLACEMENT'; o.data.materials.append(m)
        f = sc.render.image_settings; f.media_type = 'IMAGE'; f.file_format = 'OPEN_EXR'; f.color_depth = '32'; p = OUT / f'{name}.exr'; sc.render.filepath = str(p)
        sc.tambora.samples = 4; sc.cycles.use_denoising = False; sc.render.engine = 'TAMBORA'; bpy.ops.render.render(write_still=True); return read_exr(p)['G']
    lifted, moved, flat = picture(1., 0., 'lift_attr'), picture(0., 1., 'lift_moved'), picture(0., 0., 'lift_flat')
    check('displacement reads an Object attribute on the first render', float(np.abs(lifted - moved).mean()) < .02 < float(np.abs(lifted - flat).mean()), (float(np.abs(lifted - moved).mean()), float(np.abs(lifted - flat).mean())))


run(displacement_from_object_attribute, world_without_light, register_count, without_ray_tracing)
