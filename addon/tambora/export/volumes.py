"""Volume objects (OpenVDB files) and gas simulation domains -> 3D textures on a bounding box."""
import os, tempfile
import numpy as np
import bpy
from . import geometry as G

MAX_VOXELS = 512 ** 3


class Grid:
    """data: z, y, x order (x fastest) with 1 or 4 channels. matrix: object space -> texture coordinates, row-major 3x4."""
    def __init__(self, name, data, matrix): self.name, self.data, self.matrix = name, data, matrix


def grid_matrix(index_to_object, lo, dims):
    """Texture coordinates put voxel i (index space, cell centred) at (i - lo + 0.5) / dims."""
    m = np.linalg.inv(index_to_object); t = np.eye(4); t[:3, 3] = .5 - np.asarray(lo, float); s = np.diag([*(1 / np.asarray(dims, float)), 1]); return (s @ t @ m)[:3].astype(np.float32).reshape(-1)


def volume(v, need, warn, who, generated=False):
    """v: evaluated Volume. generated: the grids come from modifiers or geometry nodes -> MeshData box and [Grid], or None."""
    v.grids.load(); path = bpy.path.abspath(v.grids.frame_filepath or v.filepath, library=v.library)
    if not generated and os.path.isfile(path): return _read(v, path, need, warn, who)
    if not len(v.grids):
        if v.filepath: warn.add(f'OpenVDB file not found: {path}', who)
        return None
    with tempfile.TemporaryDirectory() as d:  # grids that only exist in memory: Python reads them through a file
        path = os.path.join(d, 'grids.vdb')
        if not v.grids.save(path): warn.add('Generated volume grids could not be read', who); return None
        return _read(v, path, need, warn, who)


def _read(v, path, need, warn, who):
    import openvdb as vdb
    meta = {g.name: g for g in vdb.readAllGridMetadata(path)}; wanted = [n for n in meta if n in need] or [n for n in meta if n == 'density'] or list(meta)[:1]
    out = []; corners = []
    for n in wanted:
        g = vdb.read(path, n); kind = g.valueTypeName
        if kind not in ('float', 'double', 'half', 'vec3s', 'vec3d', 'int32', 'int64', 'bool'): warn.add(f'OpenVDB grid "{n}" has the unsupported type {kind}', who); continue
        lo, hi = (np.array(x, np.int64) for x in g.evalActiveVoxelBoundingBox()); dims = hi - lo + 1
        if (dims <= 0).any() or g.empty(): continue
        if dims[2] == 1: lo[2] -= 1; dims[2] = 2  # one layer would become a 2D texture
        if int(np.prod(dims)) > 8 * MAX_VOXELS: warn.add(f'OpenVDB grid "{n}" is too large for a dense texture ({dims[0]}x{dims[1]}x{dims[2]})', who); continue
        vec = kind.startswith('vec3'); a = np.zeros((*dims, 3) if vec else tuple(dims), np.float64 if kind in ('double', 'vec3d') else np.int32 if kind == 'int32' else np.int64 if kind == 'int64' else np.bool_ if kind == 'bool' else np.float32)
        g.copyToArray(a, ijk=tuple(int(x) for x in lo)); a = a.astype(np.float32, copy=False); step = 1
        while np.prod(np.ceil(dims / step)) > MAX_VOXELS or dims.max() / step > 2048: step += 1
        if step > 1: a = a[::step, ::step, ::step]; warn.add(f'OpenVDB grid "{n}" is sampled at 1/{step} resolution to fit in video memory', who)
        m = np.eye(4)
        for c, i in enumerate(((1, 0, 0), (0, 1, 0), (0, 0, 1))): m[:3, c] = np.subtract(g.transform.indexToWorld(i), g.transform.indexToWorld((0, 0, 0)))
        m[:3, 3] = g.transform.indexToWorld((0, 0, 0)); m[:, :3] *= step; sdims = a.shape[:3]
        a = a.transpose(2, 1, 0, 3) if vec else a.transpose(2, 1, 0)[..., None]
        if vec: a = np.concatenate([a, np.ones((*a.shape[:3], 1), np.float32)], 3)
        out.append(Grid(n, np.ascontiguousarray(a), grid_matrix(m, lo / step, sdims)))
        c = np.array([((lo[0] - 1, hi[0] + 1)[i], (lo[1] - 1, hi[1] + 1)[j], (lo[2] - 1, hi[2] + 1)[k], 1) for i in (0, 1) for j in (0, 1) for k in (0, 1)]); ms = m.copy(); ms[:, :3] /= step; corners.append((c @ ms.T)[:, :3])
    if not out: return None
    c = np.concatenate(corners); b = G.box(c.min(0), c.max(0)); b.kind = 'volume'; b.flags |= 2 * (v.render.space == 'OBJECT'); return b, out


def gas_domain(ob):
    """FluidDomainSettings of a gas domain, else None."""
    for m in ob.modifiers:
        if m.type == 'FLUID' and m.fluid_type == 'DOMAIN' and m.domain_settings and m.domain_settings.domain_type == 'GAS' and m.show_render: return m.domain_settings
    return None


def smoke(ds, mesh, need, warn, who):
    """Grids of a simulated domain. The domain mesh itself is the bounding surface."""
    res = np.array(ds.domain_resolution, int); hi = res * ds.noise_scale if ds.use_noise else res; out = []
    lo, size = np.array(ds.start_point, float), np.array(ds.cell_size, float) * res; m = np.eye(4); m[:3, :3] = np.diag(size / res); m[:3, 3] = lo + size / res * .5
    if not ds.use_adaptive_domain: mn, mx = mesh.pos.min(0), mesh.pos.max(0); m[:3, :3] = np.diag((mx - mn) / res); m[:3, 3] = mn + (mx - mn) / res * .5
    for name, prop, comp in (('density', 'density_grid', 1), ('flame', 'flame_grid', 1), ('color', 'color_grid', 4), ('heat', 'heat_grid', 1), ('temperature', 'temperature_grid', 1), ('velocity', 'velocity_grid', 3)):
        if name not in need and not (name == 'density' and not need): continue
        src = getattr(ds, prop); n = len(src)
        if not n: continue
        dims = next((d for d in (hi, res) if int(np.prod(d)) * comp == n), None)
        if dims is None: warn.add(f'Smoke grid "{name}" has an unexpected size', who); continue
        a = np.empty(n, np.float32); src.foreach_get(a); a = a.reshape(dims[2], dims[1], dims[0], comp)
        if comp == 3: a = np.concatenate([a, np.ones((*a.shape[:3], 1), np.float32)], 3)
        mm = m.copy(); r = dims / res; mm[:3, :3] = m[:3, :3] @ np.diag(1 / r); mm[:3, 3] = m[:3, 3] - np.diag(m[:3, :3]) * .5 + np.diag(mm[:3, :3]) * .5
        out.append(Grid(name, np.ascontiguousarray(a), grid_matrix(mm, (0, 0, 0), dims)))
    if not out: warn.add('Smoke domain has no simulated data at this frame', who)
    return out
