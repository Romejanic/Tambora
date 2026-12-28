# The BMW benchmark car (BMW27.blend, Mike Pan) in a showroom, 15 seconds cut to an imagined 128 bpm track: 32 beats, 450 frames at 30 fps.
# SHOW_FPS=60 blender -b --disable-autoexec BMW27.blend -P showroom.py -- out.blend; the film: final.py        The nose points to -x, the ground is z = 0; the car is about 1.36 times life size.
import bpy, sys, math, random, os
from mathutils import Vector, Matrix
import numpy as np
FPS, BPM, BEATS = int(os.environ.get('SHOW_FPS', 30)), 128., 32; BEAT = FPS * 60 / BPM; N = round(BEATS * BEAT); fr = lambda b: 1 + b * BEAT  # frame of a beat
sc = bpy.context.scene; r = sc.render; ob = bpy.data.objects; rnd = random.Random(7)
for n in ('Floor', 'Light', 'carRigArrow', 'carRigOutline', '1M', 'Camera', 'Camera.001', 'Camera.002', 'Camera.003', 'Camera.004', 'Camera.005'):
    if n in ob: bpy.data.objects.remove(ob[n])
# the wheels stood on the floor of the file through constraints: placed by hand here, the front ones can be steered per shot
for k, (x, y) in enumerate(((-1.382, 1.06), (-1.382, -1.06), (2.2405, -1.023), (2.2405, 1.023)), 1):
    for n in (f'Tire{k}', f'Brake{k}'):
        o = ob[n]; o.driver_remove('constraints["Transform"].to_max_y') if o.constraints.get('Transform') else None
        for q in list(o.constraints): o.constraints.remove(q)
        o.parent = None; o.rotation_mode = 'XYZ'; o.location = (x, y if n[0] == 'T' or k < 3 else math.copysign(1.043, y), .464); o.rotation_euler = (0, 0, math.pi if y > 0 else 0); o.scale = (1, .8 if k < 3 else 1, 1)
room = bpy.data.collections.new('Showroom'); sc.collection.children.link(room)


def fcurve(idb, path, values, index=-1, first=1):  # one linear key per frame
    ad = idb.animation_data or idb.animation_data_create(); act = ad.action
    if act is None: act = bpy.data.actions.new(idb.name); ad.action = act
    fc = act.fcurve_ensure_for_datablock(idb, path, index=max(index, 0)); n = len(values); fc.keyframe_points.add(n)
    co = np.empty(2 * n); co[0::2] = np.arange(first, first + n); co[1::2] = values; fc.keyframe_points.foreach_set('co', co); fc.keyframe_points.foreach_set('interpolation', [1] * n); fc.update()


# --- materials ----------------------------------------------------------------------------------------------------------
class Mat:
    def __init__(self, name): self.m = bpy.data.materials.get(name) or bpy.data.materials.new(name); self.m.use_nodes = True; self.t = self.m.node_tree
    def wipe(self): self.t.nodes.clear(); self.out = self.add('OutputMaterial'); return self
    def add(self, kind, **kw):
        n = self.t.nodes.new('ShaderNode' + kind)
        for k, v in kw.items():
            if hasattr(n, k) and k not in n.inputs: setattr(n, k, v)
            else: n.inputs[k.replace('_', ' ')].default_value = (*v, 1) if isinstance(v, tuple) and len(v) == 3 and len(n.inputs[k.replace('_', ' ')].default_value) == 4 else v
        return n
    def link(self, a, b): self.t.links.new(a, b)


def solid(name, color, rough=.5, metal=0., coat=0., coat_rough=.03, **kw):
    M = Mat(name).wipe(); b = M.add('BsdfPrincipled', Base_Color=color, Roughness=rough, Metallic=metal, Coat_Weight=coat, Coat_Roughness=coat_rough, **kw); M.link(b.outputs[0], M.out.inputs[0]); M.b = b; return M


def glow(name, color, strength=1.):
    M = Mat(name).wipe(); e = M.add('Emission', Color=color, Strength=strength); M.link(e.outputs[0], M.out.inputs[0]); M.e = e; return M


def softbox(name, color, axes):  # bright in the middle, fading out to the edges along two axes of its bounds
    M = glow(name, color, 0.); co = M.add('TexCoord'); sp = M.add('SeparateXYZ'); M.link(co.outputs['Generated'], sp.inputs[0]); prev = None
    for a in axes:
        n = M.add('Math', operation='SUBTRACT'); n.inputs[1].default_value = .5; M.link(sp.outputs[a], n.inputs[0]); ab = M.add('Math', operation='ABSOLUTE'); M.link(n.outputs[0], ab.inputs[0]); mr = M.add('MapRange', interpolation_type='SMOOTHSTEP'); M.link(ab.outputs[0], mr.inputs['Value'])
        for i, v in (('From Min', .5), ('From Max', .12), ('To Min', 0.), ('To Max', 1.)): mr.inputs[i].default_value = v
        if prev is None: prev = mr.outputs[0]
        else: mu = M.add('Math', operation='MULTIPLY'); M.link(prev, mu.inputs[0]); M.link(mr.outputs[0], mu.inputs[1]); prev = mu.outputs[0]
    mx = M.add('MixRGB', blend_type='MULTIPLY'); mx.inputs[0].default_value = 1.; mx.inputs[1].default_value = (*color, 1); M.link(prev, mx.inputs[2]); M.link(mx.outputs[0], M.e.inputs['Color']); return M


def animate(M, values): fcurve(M.t, f'nodes["{M.e.name}"].inputs[{[i.name for i in M.e.inputs].index("Strength" if "Strength" in M.e.inputs else "Emission Strength")}].default_value', values)


paint = solid('CarShellNew', (.78, .085, .008), .48, .30, .45, .17)
if True:  # a little depth in the paint: darker where it is seen at a flat angle
    lw = paint.add('LayerWeight', Blend=.35); mx = paint.add('MixRGB'); mx.inputs[1].default_value = (.84, .095, .002, 1); mx.inputs[2].default_value = (.40, .016, .001, 1); paint.link(lw.outputs['Facing'], mx.inputs[0]); paint.link(mx.outputs[0], paint.b.inputs['Base Color'])
solid('Chrome', (.88, .89, .90), .09, 1.); solid('ChromeMatte', (.42, .43, .45), .24, 1., .6, .05); solid('BlackPlastic', (.012, .012, .013), .28, 0., .5, .08); solid('MatteBlack', (.012, .012, .012), .55)
solid('Interior', (.018, .017, .017), .55); solid('BMWBlack', (.006, .006, .007), .08); solid('BMWSilver', (.72, .73, .75), .16, 1.); solid('BMWWhite', (.8, .8, .8), .12, 0., 1.); solid('BMWBlue', (.01, .13, .55), .12, 0., 1.); solid('HeadlightChrome', (.80, .82, .85), .14, 1.); solid('Plate', (.01, .01, .011), .2, 0., .5)
G = Mat('Glass').wipe(); tr = G.add('BsdfTransparent', Color=(.34, .37, .38)); gl = G.add('BsdfGlossy', Color=(.5, .5, .5), Roughness=0.); fz = G.add('Fresnel', IOR=1.5); mx = G.add('MixShader'); G.link(fz.outputs[0], mx.inputs[0]); G.link(tr.outputs[0], mx.inputs[1]); G.link(gl.outputs[0], mx.inputs[2]); G.link(mx.outputs[0], G.out.inputs[0])
G = Mat('HeadlightGlass').wipe(); tr = G.add('BsdfTransparent', Color=(.93, .95, .96)); gl = G.add('BsdfGlossy', Color=(1., 1., 1.), Roughness=0.); fz = G.add('Fresnel', IOR=1.45); mx = G.add('MixShader'); G.link(fz.outputs[0], mx.inputs[0]); G.link(tr.outputs[0], mx.inputs[1]); G.link(gl.outputs[0], mx.inputs[2]); G.link(mx.outputs[0], G.out.inputs[0])
eyes = glow('HeadLightAngelEye', (.62, .82, 1.), 0.); bulbs = glow('HeadLightGlass', (.80, .90, 1.), 0.)
T = Mat('Tailight'); img = next(n for n in T.t.nodes if n.bl_idname == 'ShaderNodeTexImage'); tc = next(n for n in T.t.nodes if n.bl_idname == 'ShaderNodeTexCoord'); keep = [(l.from_socket.name, l.to_socket.name) for l in T.t.links if l.to_node == img]
for n in list(T.t.nodes):
    if n not in (img, tc): T.t.nodes.remove(n)
T.out = T.add('OutputMaterial'); b = T.add('BsdfPrincipled', Roughness=.25, Coat_Weight=1., Coat_Roughness=.01); T.link(img.outputs[0], b.inputs['Base Color']); T.link(img.outputs[0], b.inputs['Emission Color']); T.link(b.outputs[0], T.out.inputs[0]); T.e = b; tail = T

# --- the hall -----------------------------------------------------------------------------------------------------------
def obj(name, v, f, mats, at=(0, 0, 0), smooth=False):
    me = bpy.data.meshes.new(name); me.from_pydata([tuple(p) for p in v], [], f); [me.materials.append(getattr(m, 'm', m)) for m in (mats if isinstance(mats, (list, tuple)) else [mats])]; me.update()
    if smooth: me.shade_smooth()
    o = bpy.data.objects.new(name, me); o.location = at; room.objects.link(o); return o


def boxes(items):  # (centre, half sizes, rotation about z) ... -> one mesh
    v, f = [], []
    for c, h, a in items:
        k = len(v); ca, sa = math.cos(a), math.sin(a)
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1): x, y = sx * h[0], sy * h[1]; v.append((c[0] + ca * x - sa * y, c[1] + sa * x + ca * y, c[2] + sz * h[2]))
        f += [tuple(k + i for i in q) for q in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))]
    return v, f


CX = .56; HX, HY, TOP = 15., 10., 6.6; LOW = -.16  # half length and width of the hall, its height, the floor around the platform
floor = solid('Floor polished', (.055, .057, .062), .16, 0., 0.)
n1 = floor.add('TexNoise', Scale=.55, Detail=5., Roughness=.6); co = floor.add('TexCoord'); rp = floor.add('MapRange'); rp.inputs['From Min'].default_value, rp.inputs['From Max'].default_value, rp.inputs['To Min'].default_value, rp.inputs['To Max'].default_value = .3, .75, .07, .24
floor.link(co.outputs['Object'], n1.inputs['Vector']); floor.link(n1.outputs[0], rp.inputs['Value']); floor.link(rp.outputs[0], floor.b.inputs['Roughness'])
v = [(sx * (HX + 1), sy * (HY + 1), LOW) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]; obj('Floor', v, [(0, 1, 2, 3)], floor)
joint = solid('Joint', (.004, .004, .004), .6); obj('Joints', *boxes([((x, 0, LOW), (.006, HY, .002), 0) for x in np.arange(-HX + 1.5, HX, 3.)] + [((0, y, LOW), (HX, .006, .002), 0) for y in np.arange(-HY + 1, HY, 3.)]), joint)


def disc(name, rad, z0, z1, mat, seg=160, bevel=.0):
    p = [(math.cos(2 * math.pi * k / seg), math.sin(2 * math.pi * k / seg)) for k in range(seg)]; v = [(x * rad, y * rad, z0) for x, y in p] + [(x * rad, y * rad, z1 - bevel) for x, y in p] + [(x * (rad - bevel), y * (rad - bevel), z1) for x, y in p]; f = [(k, (k + 1) % seg, seg + (k + 1) % seg, seg + k) for k in range(seg)] + [(seg + k, seg + (k + 1) % seg, 2 * seg + (k + 1) % seg, 2 * seg + k) for k in range(seg)] + [tuple(range(2 * seg, 3 * seg))]
    return obj(name, v, f, mat, (CX, 0, 0))


def ring(name, r0, r1, z, h, mat, seg=192, at=(CX, 0, 0)):
    v, f = [], []
    for k in range(seg): a = 2 * math.pi * k / seg; c, s = math.cos(a), math.sin(a); v += [(c * r0, s * r0, z), (c * r1, s * r1, z), (c * r1, s * r1, z + h), (c * r0, s * r0, z + h)]
    for k in range(seg): a, b = 4 * k, 4 * ((k + 1) % seg); f += [(a + i, a + (i + 1) % 4, b + (i + 1) % 4, b + i) for i in range(4)]
    return obj(name, v, f, mat, at)


stage = solid('Stage', (.010, .010, .012), .10, 0., 1., .02); disc('Stage', 4.55, LOW, 0., stage, bevel=.02)
edge = glow('Stage edge', (.35, .78, 1.), 4.); ring('Stage edge', 4.555, 4.60, LOW + .045, .035, edge); inner = glow('Stage inlay', (.35, .78, 1.), 2.); ring('Stage inlay', 4.18, 4.205, -.002, .004, inner)
wall = solid('Fluted wall', (.016, .017, .020), .42, .35)
def flutes(name, a, b, z0, z1, mat, pitch=.42, depth=.09, steps=8):
    a, b = Vector(a), Vector(b); d = b - a; L = d.length; d.normalize(); n = Vector((-d.y, d.x, 0)); m = int(L / pitch) * steps; v = []
    for k in range(m + 1): s = k / m * L; q = a + d * s + n * depth * abs(math.sin(math.pi * k / steps)); v += [(q.x, q.y, z0), (q.x, q.y, z1)]
    return obj(name, v, [(2 * k, 2 * k + 2, 2 * k + 3, 2 * k + 1) for k in range(m)], mat, smooth=False)
flutes('Wall back', (HX, HY, 0), (-HX, HY, 0), LOW, TOP, wall); flutes('Wall front', (-HX, -HY, 0), (HX, -HY, 0), LOW, TOP, wall); flutes('Wall left', (-HX, HY, 0), (-HX, -HY, 0), LOW, TOP, wall); flutes('Wall right', (HX, -HY, 0), (HX, HY, 0), LOW, TOP, wall)
roof = solid('Ceiling', (.006, .006, .007), .8, Specular_IOR_Level=.15); v = [(sx * (HX + 1), sy * (HY + 1), TOP) for sx, sy in ((-1, -1), (-1, 1), (1, 1), (1, -1))]; obj('Ceiling', v, [(0, 1, 2, 3)], roof)
cove = glow('Cove', (.30, .55, 1.), 1.2); obj('Cove', *boxes([((0, s * (HY - .16), LOW + .03), (HX, .02, .02), 0) for s in (-1, 1)] + [((s * (HX - .16), 0, LOW + .03), (.02, HY, .02), 0) for s in (-1, 1)]), cove)

# hexagon light ceiling, in zones from the tail (0) to the nose (ZONES - 1): light can run along the car
ZONES, HEXR, HZ = 8, 1.12, 5.7; zones = [[] for _ in range(ZONES)]; seen = set(); X0, X1 = CX - 7.4, CX + 7.4
for i in range(-9, 10):
    for j in range(-6, 7):
        cx, cy = CX + i * 1.5 * HEXR, (j + (i % 2) / 2) * math.sqrt(3) * HEXR
        if abs(cx) > 13.2 or abs(cy) > 8.3: continue
        P = [(cx + HEXR * math.cos(math.radians(60 * k)), cy + HEXR * math.sin(math.radians(60 * k))) for k in range(6)]
        for k in range(6):
            a, b = P[k], P[(k + 1) % 6]; key = tuple(sorted(((round(a[0], 2), round(a[1], 2)), (round(b[0], 2), round(b[1], 2)))))
            if key in seen: continue
            seen.add(key); mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2; z = min(ZONES - 1, max(0, int((X1 - mx) / (X1 - X0) * ZONES))); zones[z].append(((mx, my, HZ), (math.dist(a, b) / 2 - .035, .036, .022), math.atan2(b[1] - a[1], b[0] - a[0])))
hexes = [glow(f'Hex {z}', (.86, .93, 1.), 0.) for z in range(ZONES)]
for z in range(ZONES): obj(f'Hex {z}', *boxes(zones[z]), hexes[z])
# long soft lights beside the car, high on the front side and low over the back wall: the lines of the body
sideA = softbox('Side front', (1., .95, .88), 'XY'); obj('Side front', *boxes([((CX, -7.6, 4.4), (5.5, .5, .03), 0)]), sideA); sideB = softbox('Side rear', (.55, .75, 1.), 'XY'); obj('Side back', *boxes([((CX, 7.4, 5.2), (6.5, .35, .03), 0)]), sideB)
soft = softbox('Soft ceiling', (.93, .96, 1.), 'XY'); obj('Soft ceiling', [(CX + sx * 5.6, sy * 3.4, HZ + .25) for sx, sy in ((-1, -1), (-1, 1), (1, 1), (1, -1))], [(0, 1, 2, 3)], soft)
# lights of the film crew: seen by the car, not by the camera
keyS = softbox('Key side', (1., .97, .93), 'XZ'); obj('Key side', *boxes([((CX, -7.0, 2.3), (5.2, .02, .55), 0)]), keyS); keyF = softbox('Key front', (.95, .97, 1.), 'YZ'); obj('Key front', *boxes([((-8.6, 0, 3.1), (.02, 3.2, .5), 0)]), keyF); keyR = softbox('Key rear', (1., .96, .92), 'YZ'); obj('Key rear', *boxes([((8.4, 0, 1.25), (.02, 3.6, 1.15), 0)]), keyR); run = softbox('Sweep', (1., .97, .94), 'XZ'); runner = obj('Sweep', *boxes([((0, -7.8, 2.0), (.55, .02, 1.7), 0)]), run)
for n in ('Side front', 'Side back', 'Soft ceiling', 'Key side', 'Key front', 'Key rear', 'Sweep'): bpy.data.objects[n].visible_camera = False

# light bars that follow the music, along the back wall and both ends
BARS = 124; hue = lambda t: tuple(np.interp(t, [0, .5, 1], c) for c in ((.02, .16, .95), (.62, .20, .05), (1., 1., .62))); bars = []; groups = [glow(f'Bars {g}', hue(g / 8), 0.) for g in range(9)]
wx, wy = HX - .45, HY - .45; path = [Vector(q) for q in ((-wx, 0), (-wx, -wy), (wx, -wy), (wx, wy), (-wx, wy), (-wx, 0))]; seg = [(path[k + 1] - path[k]).length for k in range(5)]  # once around, the middle of the wall behind the tail is the bass
for k in range(BARS):
    s = (k + .5) / BARS * sum(seg); j = 0
    while s > seg[j]: s -= seg[j]; j += 1
    p = path[j] + (path[j + 1] - path[j]).normalized() * s; t = abs((k + .5) / BARS * 2 - 1); g = min(8, int(t * 9)); v, f = boxes([((0, 0, .5), (.055, .055, .5), 0)]); o = obj(f'Bar {k:02d}', v, f, groups[g], (p.x, p.y, LOW + .12)); bars.append((o, t))
# wheels on show at the tail end and by the front wall
niche = glow('Niche', (1., .78, .55), 3.); plinth = solid('Plinth', (.02, .02, .022), .3, 0., .5)
if 'Tire' in bpy.data.collections:
    for k in range(4):
        sx, sy = (1, -1)[k % 2], (1, -1)[k // 2]; px, py = sx * 11.6, sy * 7.4; turn = math.atan2(-py, -px); e = bpy.data.objects.new(f'Show wheel {k}', None); e.instance_type = 'COLLECTION'; e.instance_collection = bpy.data.collections['Tire']; e.location = (px, py, 1.75); e.rotation_euler = (0, 0, turn + math.pi / 2); room.objects.link(e)
        obj(f'Plinth {k}', *boxes([((px, py, .55), (.42, .42, .71), turn)]), plinth); q = ring(f'Niche {k}', .98, 1.02, 0, .03, niche, 96, (px - .35 * math.cos(turn), py - .35 * math.sin(turn), 1.75)); q.rotation_euler = (0, math.pi / 2, turn)

# --- the light show -----------------------------------------------------------------------------------------------------
F = np.arange(0, N + 3, dtype=float) + 0.; B = (F + 1 - 1) / BEAT  # beat of every frame, frame 1 is B = 0
F = np.arange(1, N + 1, dtype=float); B = (F - 1) / BEAT; since = lambda b0: np.where(B >= b0 - 1e-6, B - b0, np.inf)
kick = lambda decay=3.2, amount=1.: amount * np.exp(-decay * (B % 1.)); on = lambda b0, b1, up=.05, down=.12: np.clip((B - b0) / up + 1e-3, 0, 1) * np.clip((b1 - B) / down, 0, 1)
smooth = lambda x: np.clip(x, 0, 1) ** 2 * (3 - 2 * np.clip(x, 0, 1))
def sweep(b0, b1, z, width=1.3, back=False):  # a light that runs over the zones
    p = (B - b0) / (b1 - b0) * (ZONES + 2 * width) - width; p = ZONES - 1 - p if back else p; return np.exp(-((p - z) / width) ** 2 * 1.6) * ((B >= b0) & (B < b1))
for z in range(ZONES):
    v = 9. * sweep(0, 4, z, 1.0) + 9. * sweep(4, 6, z, 1.6, True) + 14. * sweep(6, 7.2, z, 1.8) + 14. * sweep(7, 8.4, z, 1.8, True) * (B < 8) + sum(12. * sweep(b, b + 1, z, 2.2, b % 2 == 1) for b in (8, 9, 10, 11)) + 13. * sweep(12, 14, z, 1.8) + 10. * on(14, 14.9) * np.exp(-1.2 * np.clip(B - 14, 0, 9))
    full = 9.5 * (.66 + .40 * np.exp(-3. * (B % 1.))) * on(16, 28.) + 5. * np.exp(-3.5 * since(16)) + 2.5 * np.exp(-3. * since(24))
    wave = 1 + .55 * np.sin(2 * math.pi * (B / 2 - z / ZONES)); v = v + full * np.where((B >= 20) & (B < 24), wave, 1.)
    v = v + 9.5 * (.82 + .18 * np.exp(-3. * (B % 1.))) * on(28, 30.4 + .16 * z, .01, .25); animate(hexes[z], np.maximum(v * np.where(B < 16, 1.6, 1.5), 0.))
animate(sideA, 2.5 * on(8, 14.9) + 6. * on(16, 22, .05, .01) + 6. * on(26, 28, .01, .01)); animate(sideB, 7. * on(0, 4, .01, .01) + 3. * on(4, 14.9, .01) + 2.2 * on(15, 16, .01, .01) + 7. * on(16, 31., .05, .6) + .8 * (B >= 31))
animate(run, 34. * on(.2, 4, .5, .01) + 13. * on(20, 22, .1, .01) * 0); fcurve(runner, 'location', np.interp(B, [0, 4], [8.5, -8.5]), 0)
animate(soft, .03 + .14 * on(4, 14.9) + (.35 + .35 * np.exp(-3. * (B % 1.))) * on(16, 30.6, .05, .8) - .03 * (B >= 31)); animate(keyS, 5.0 * on(8, 10, .01, .01) + 1.2 * on(12, 14, .01, .01) + 4.0 * on(16, 22, .05, .01) + 5.5 * on(26, 27, .01, .01))
animate(keyF, 1.2 * on(4, 8, .01, .01) + 2.0 * on(14, 14.9, .01) + 2.4 * on(16, 18, .05, .01) + 2.2 * on(26, 28, .01, .01) + 2.6 * on(28, 30.6, .01, .8)); animate(keyR, 4.0 * on(10, 14, .01, .01) + 4.0 * on(18, 20, .01, .01))
blink = np.where(B < 4.5, 0, np.where(B < 4.62, .5, np.where(B < 4.75, .1, 1.))); animate(eyes, 16. * blink * (1 + .0 * B)); animate(bulbs, 26. * np.where(B < 5., 0, smooth((B - 5.) / .12)) * np.where((B >= 15.) & (B < 16.), .15, 1.) * np.where(B >= 31., np.maximum(.0, 1 - (B - 31.) / .3), 1.))
animate(tail, np.where(B < 10.12, .0, 2.0) * np.where((B >= 10.12) & (B < 11), 1.6, 1.) * np.where(B >= 16, 2.2, 1.)); animate(edge, 1.5 + 5. * np.exp(-3. * (B % 1.)) * (B >= 16) + 3. * (B >= 16) - 3. * smooth((B - 30.5) / 1.)); animate(inner, .6 + 3. * np.exp(-3. * (B % 1.)) * (B >= 16) + 1.5 * (B >= 16)); animate(cove, .35 + 1.0 * ((B >= 16) & (B < 31)))
level = np.where(B < 14.9, np.where(B < 4, .85, .45 + .25 * np.clip(B / 14, 0, 1)), np.where(B < 16, .12, 1.)) * np.where(B >= 30.4, np.maximum(.10, 1 - (B - 30.4) / 1.2), 1.)
for g in range(9): animate(groups[g], np.where(B < 16, 4.5, 6.5) * (.75 + .35 * np.exp(-3. * (B % 1.))) * np.clip(level * 1.6, .25, 1.))
rng = np.random.default_rng(3); tt = np.arange(N + 1)
for k, (o, t) in enumerate(bars):  # t 0: bass in the middle, 1: treble at the ends
    bass = np.exp(-(t / .30) ** 2) * np.exp(-3.4 * (B % 1.)); clap = np.exp(-((t - .5) / .22) ** 2) * np.exp(-4.2 * ((B + 1) % 2.)); hat = np.exp(-((t - .9) / .25) ** 2) * np.exp(-5. * ((B + .5) % 1.)) * (.7 + .3 * rng.random()); syn = .5 + .5 * np.sin(2 * math.pi * (B / 4 + t * 2.3 + .13 * math.sin(k * 1.7)))
    six = rng.random(BEATS * 4 + 2); arp = np.interp(B * 4, np.arange(len(six)), six); h = level * (.45 + 1.1 * np.exp(-3. * (B % 1.)) * np.where(B >= 16, 1, .4) + 2.6 * bass + 2.2 * clap + 1.7 * hat + 1.0 * syn * arp + .7 * arp); fcurve(o, 'scale', np.clip(h, .12, 5.4), 2)

# --- cameras ------------------------------------------------------------------------------------------------------------
V3 = lambda *a: Vector(a); shots = []
def ease(t, k):  # k 0 steady, 1 a push on the beat that settles
    return t if k == 0 else ((1 - k) * t + k * (1 - math.exp(-5 * t)) / (1 - math.exp(-5)))
def shot(name, b0, b1, p, q, lens, fstop=0., focus=None, push=.35, roll=(0, 0)):
    """p, q: (from, to) of the place and of what it looks at, or a function of 0 .. 1"""
    cd = bpy.data.cameras.new(name); c = bpy.data.objects.new(name, cd); sc.collection.objects.link(c); cd.sensor_width = 36; cd.clip_start = .02; cd.clip_end = 200; f0 = math.ceil(fr(b0) - 1e-6); f1 = math.ceil(fr(b1) - 1e-6) - 1; L = lens if isinstance(lens, tuple) else (lens, lens)
    at = lambda a, t: a(t) if callable(a) else a[0].lerp(a[1], t); rows, last = [], None
    for f in range(f0 - 2, f1 + 3):
        t = (f - f0) / max(f1 - f0, 1); t = ease(t, push) if t > 0 else t * (1 + (4 * push)); e = at(p, t); l = at(q, t); Q = (l - e).to_track_quat('-Z', 'Y') @ Matrix.Rotation(math.radians(roll[0] + (roll[1] - roll[0]) * t), 4, 'Z').to_quaternion()
        if last is not None and Q.dot(last) < 0: Q.negate()
        last = Q; fp = l if focus is None else (at(focus, t) if callable(focus) or isinstance(focus, tuple) else focus); rows.append((*e, *Q, L[0] + (L[1] - L[0]) * t, max(.05, (fp - e).dot((l - e).normalized()))))
    A = np.array(rows); c.rotation_mode = 'QUATERNION'
    for i in range(3): fcurve(c, 'location', A[:, i], i, f0 - 2)
    for i in range(4): fcurve(c, 'rotation_quaternion', A[:, 3 + i], i, f0 - 2)
    fcurve(cd, 'lens', A[:, 7], -1, f0 - 2)
    if fstop: cd.dof.use_dof = True; cd.dof.aperture_fstop = fstop; cd.dof.aperture_blades = 0; fcurve(cd, 'dof.focus_distance', A[:, 8], -1, f0 - 2)
    m = sc.timeline_markers.new(name, frame=f0); m.camera = c; shots.append((name, f0, f1)); return c
arc = lambda c, r0, r1, a0, a1, z0, z1: (lambda t: Vector((c[0] + (r0 + (r1 - r0) * t) * math.cos(math.radians(a0 + (a1 - a0) * t)), c[1] + (r0 + (r1 - r0) * t) * math.sin(math.radians(a0 + (a1 - a0) * t)), z0 + (z1 - z0) * t)))
C = V3(CX, 0, .8)
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'shots.py')).read())
sc.camera = bpy.data.objects[shots[0][0]]
for n, o0 in (('Tire1', math.pi), ('Tire2', 0.), ('Brake1', math.pi), ('Brake2', 0.)):  # steering jumps half a frame before each cut
    fcurve(ob[n], 'rotation_euler', [o0], 2); ob[n].animation_data.action.fcurve_ensure_for_datablock(ob[n], 'rotation_euler', index=2).keyframe_points.clear(); fc = ob[n].animation_data.action.fcurve_ensure_for_datablock(ob[n], 'rotation_euler', index=2)
    for s in shots: q = fc.keyframe_points.insert(s[1] - .5, o0 + STEER.get(s[0][:2], 0.)); q.interpolation = 'CONSTANT'
    fc.update()

# --- output -------------------------------------------------------------------------------------------------------------
sc.world.use_nodes = True; w = sc.world.node_tree; w.nodes.clear(); bg = w.nodes.new('ShaderNodeBackground'); bg.inputs[0].default_value = (.02, .025, .035, 1); bg.inputs[1].default_value = .15; wo = w.nodes.new('ShaderNodeOutputWorld'); w.links.new(bg.outputs[0], wo.inputs[0])
# bloom around the lights
g = bpy.data.node_groups.new('Showroom look', 'CompositorNodeTree'); g.interface.new_socket('Image', in_out='OUTPUT', socket_type='NodeSocketColor'); sc.compositing_node_group = g; rl = g.nodes.new('CompositorNodeRLayers'); go = g.nodes.new('NodeGroupOutput'); prev = rl.outputs['Image']
for kind, size, strength, thr in (('Bloom', .55, .16, 1.5), ('Fog Glow', .9, .05, 3.)):
    n = g.nodes.new('CompositorNodeGlare'); n.inputs['Type'].default_value = kind; n.inputs['Quality'].default_value = 'High'; n.inputs['Threshold'].default_value = thr; n.inputs['Size'].default_value = size; n.inputs['Strength'].default_value = strength; g.links.new(prev, n.inputs['Image']); prev = n.outputs['Image']
g.links.new(prev, go.inputs[0])
sc.frame_start, sc.frame_end = 1, N; r.fps = FPS; r.fps_base = 1; r.resolution_x, r.resolution_y, r.resolution_percentage = 1920, 1080, 100; r.pixel_aspect_x = r.pixel_aspect_y = 1; r.use_motion_blur = True; r.motion_blur_shutter = .5; r.film_transparent = False; r.use_border = False
vs = sc.view_settings; vs.look = 'None'; vs.view_transform = 'Khronos PBR Neutral'; vs.exposure = .35; vs.gamma = 1.; r.dither_intensity = 1.; r.use_compositing = True; r.use_sequencer = False
c = sc.cycles; c.max_bounces = 12; c.diffuse_bounces = 4; c.glossy_bounces = 6; c.transmission_bounces = 8; c.transparent_max_bounces = 24; c.sample_clamp_indirect = 8.; c.caustics_reflective = False; c.caustics_refractive = False; c.samples = 512; c.use_denoising = True
for o in bpy.data.objects:
    for m in o.modifiers:
        if m.type == 'SUBSURF' and o.name in ('carShell', 'Window', 'TireRim', 'taillight', 'lightsReflector', 'trimming', 'kidneyChrome', 'SideMirror', 'lightsGlass', 'exhaust'): m.render_levels = max(m.render_levels, 3)
out = sys.argv[sys.argv.index('--') + 1]; bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)
for s in shots: print('SHOT', *s)
print('SHOWROOM saved', out, 'frames', N, flush=True)
