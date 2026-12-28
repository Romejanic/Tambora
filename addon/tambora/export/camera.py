"""Cameras: the projection of BKE_camera_params, plus viewport views. Everything ends in a frustum rectangle, so border rendering,
shift, viewport zoom and pixel aspect need no support in the library."""
import math
import numpy as np
from .. import binding as B
from ..util import affine

PERSP, ORTHO, EQUIRECT, FISHEYE, EQUISOLID, MIRROR = range(6)
PANO = {'EQUIRECTANGULAR': EQUIRECT, 'FISHEYE_EQUIDISTANT': FISHEYE, 'FISHEYE_EQUISOLID': EQUISOLID, 'MIRRORBALL': MIRROR}


class View:
    """Resolved camera at one time."""
    def __init__(self): self.type = PERSP; self.matrix = None; self.frustum = (-1, 1, -1, 1); self.near, self.far = .1, 1000.; self.focus, self.radius, self.blade_rot, self.ratio, self.blades = 1., 0., 0., 1., 0; self.pano = (0, 0, 0, 0); self.window = None; self.res = (0, 0)  # res: pixels across the frustum, for adaptive subdivision
    def desc(self, nxt=None, prev=None):
        n, p = nxt or self, prev or self
        d = B.make('tbCameraDesc', type=self.type, nearClip=self.near, farClip=self.far, focusDist=self.focus, lensRadius=self.radius, bladeRotation=self.blade_rot, apertureRatio=self.ratio, blades=self.blades)
        d.matrix[:], d.matrixNext[:], d.matrixPrev[:] = affine(self.matrix), affine(n.matrix), affine(p.matrix); d.frustum[:], d.frustumPrev[:] = self.frustum, p.frustum; d.pano[:] = self.pano; return d


def rigid(m):
    """Camera matrix without scale (Blender normalises the axes of the view matrix)."""
    m = m.copy()
    for c in range(3):
        v = m.col[c].xyz; l = v.length
        for r in range(3): m[r][c] = v[r] / l if l > 1e-20 else float(r == c)
    return m


def sub_rect(f, border):
    """Part of a frustum (l, r, b, t) covered by border (x0, x1, y0, y1) in 0..1."""
    l, r, b, t = f; x0, x1, y0, y1 = border; return l + (r - l) * x0, l + (r - l) * x1, b + (t - b) * y0, b + (t - b) * y1


def film(cam, w, h, aspect, sx, sy):
    """Full frame rectangle (at z = -1, or world units for orthographic cameras), size of one square pixel in it, and the frame in square pixels."""
    px, py = w * aspect[0], h * aspect[1]; fit = cam.sensor_fit; horizontal = px >= py if fit == 'AUTO' else fit == 'HORIZONTAL'
    size = cam.ortho_scale if cam.type == 'ORTHO' else (cam.sensor_height if fit == 'VERTICAL' else cam.sensor_width) / cam.lens  # extent of the fitted side
    k = size / (px if horizontal else py); hw, hh = px * k / 2, py * k / 2; return (sx * size - hw, sx * size + hw, sy * size - hh, sy * size + hh), k, px, py


def from_object(ob, w, h, aspect, border, shift_x=None, warn=None):
    """w, h: full image size in pixels; aspect: (pixel_aspect_x, pixel_aspect_y); border: (x0, x1, y0, y1) in 0..1."""
    cam = ob.data; v = View(); v.matrix = rigid(ob.matrix_world); v.res = w * (border[1] - border[0]), h * (border[3] - border[2])
    if ob.type != 'CAMERA':  # any object can be the active camera; lights and empties look along -Z with default optics
        v.far = 1000.; hw = 18 / 50; v.frustum = sub_rect((-hw, hw, -hw * h * aspect[1] / (w * aspect[0]), hw * h * aspect[1] / (w * aspect[0])), border); return v
    v.near, v.far = cam.clip_start, cam.clip_end; sx = cam.shift_x if shift_x is None else shift_x; sy = cam.shift_y
    full, k, px, py = film(cam, w, h, aspect, sx, sy); t = cam.type; ortho = t == 'ORTHO'; v.frustum = sub_rect(full, border); v.type = ORTHO if ortho else PERSP
    if t == 'PANO':
        pt = PANO.get(cam.panorama_type); x0, x1, y0, y1 = border
        if pt is None: warn.add(f'Panorama type {cam.panorama_type} is not supported; equirectangular is used', ob.name); pt = EQUIRECT
        v.type = pt; v.frustum = sub_rect((-1, 1, -1, 1), border)
        if pt == EQUIRECT:
            lo = (cam.longitude_min, cam.longitude_max, cam.latitude_min, cam.latitude_max) if cam.panorama_type == 'EQUIRECTANGULAR' else (-math.pi, math.pi, -math.pi / 2, math.pi / 2); v.pano = sub_rect(lo, border)
        else:
            v.pano = (cam.fisheye_fov if pt != MIRROR else 2 * math.pi, cam.fisheye_lens, 0, 0)
            if pt == EQUISOLID:  # sensor in mm, fitted like the perspective sensor
                s = k * cam.lens; v.frustum = sub_rect((-px * s / 2, px * s / 2, -py * s / 2, py * s / 2), border)
            elif warn is not None and border != (0., 1., 0., 1.): warn.add('Border rendering of this panorama type needs frustum support in the camera shader', ob.name)
    elif t == 'CUSTOM': warn.add('Custom (OSL) cameras are not supported; a perspective camera is used', ob.name)
    d = cam.dof
    if d.use_dof and d.aperture_fstop > 0:
        v.focus = max(focus_distance(ob, v.matrix), 1e-5); v.radius = (1 / (2 * d.aperture_fstop)) if ortho else cam.lens * 1e-3 / (2 * d.aperture_fstop)
        v.blades = d.aperture_blades if d.aperture_blades >= 3 else 0; v.blade_rot, v.ratio = d.aperture_rotation, d.aperture_ratio
    return v


def focus_distance(ob, m):
    d = ob.data.dof; f = d.focus_object
    if f is None: return d.focus_distance
    p = f.matrix_world.translation
    if d.focus_subtarget and f.type == 'ARMATURE' and d.focus_subtarget in f.pose.bones: p = (f.matrix_world @ f.pose.bones[d.focus_subtarget].matrix).translation
    return abs((p - m.translation).dot(m.col[2].xyz))


def from_window(window, view, near, far):
    """Viewport: frustum from the OpenGL window matrix, pose from the view matrix."""
    v = View(); v.matrix = rigid(view.inverted()); v.near, v.far = near, far; P = window
    if P[3][3] == 0:  # perspective
        v.frustum = ((P[0][2] - 1) / P[0][0], (P[0][2] + 1) / P[0][0], (P[1][2] - 1) / P[1][1], (P[1][2] + 1) / P[1][1]); return v
    v.type = ORTHO; v.frustum = ((-1 - P[0][3]) / P[0][0], (1 - P[0][3]) / P[0][0], (-1 - P[1][3]) / P[1][1], (1 - P[1][3]) / P[1][1])
    # an orthographic viewport sees what lies behind the view point too: start the rays far behind it
    back = far * .5; v.matrix = v.matrix.copy(); z = v.matrix.col[2].xyz
    for r in range(3): v.matrix[r][3] += z[r] * back
    v.near, v.far = 0., back * 2; return v


def viewport(context, dg, warn):
    r3d, v3d = context.region_data, context.space_data; ob = v3d.camera if v3d.use_local_camera and v3d.camera else dg.scene.camera
    v = from_window(r3d.window_matrix, r3d.view_matrix, v3d.clip_start, v3d.clip_end); v.res = size = (context.region.width, context.region.height) if context.region else (0, 0)
    if r3d.view_perspective != 'CAMERA' or ob is None or ob.type != 'CAMERA': return v
    ob = ob.evaluated_get(dg); cam = ob.data; rd = dg.scene.render; aspect = rd.pixel_aspect_x, rd.pixel_aspect_y
    full = film(cam, rd.resolution_x, rd.resolution_y, aspect, cam.shift_x, cam.shift_y)[0]; f = v.frustum  # Blender's view already has zoom and offset applied
    border = (f[0] - full[0]) / (full[1] - full[0]), (f[1] - full[0]) / (full[1] - full[0]), (f[2] - full[2]) / (full[3] - full[2]), (f[3] - full[2]) / (full[3] - full[2])
    v = from_object(ob, rd.resolution_x, rd.resolution_y, aspect, border, warn=warn); v.window = border; v.res = size; return v
