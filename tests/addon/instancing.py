"""Geometry nodes scene for instance attributes: t_basic.py checks the values with the recording library."""
import bpy, numpy as np


def group(name, build, sockets=()):
    g = bpy.data.node_groups.new(name, 'GeometryNodeTree'); g.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry'); g.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    def add(k, inputs={}, **kw):
        n = g.nodes.new(k); [setattr(n, a, v) for a, v in kw.items()]
        for a, v in inputs.items():
            s = n.inputs[a]
            if isinstance(v, bpy.types.NodeSocket): g.links.new(v, s)
            else: s.default_value = v
        return n
    i, o = add('NodeGroupInput'), add('NodeGroupOutput'); g.links.new(build(add, i.outputs[0]), o.inputs[0]); return g


def store(add, geo, name, value, kind='FLOAT_VECTOR', domain='INSTANCE'): n = add('GeometryNodeStoreNamedAttribute', data_type=kind, domain=domain); n.inputs['Geometry']; link = n.id_data.links.new; link(geo, n.inputs['Geometry']); n.inputs['Name'].default_value = name; link(value, n.inputs['Value']); return n.outputs[0]


def field(nx, ny, inst, how='plain', spacing=1.):
    """nx x ny instances of object `inst`; attribute tint = fraction of (x, y, x + y) / 10 at the instance, number = x / 100.
    how: plain, id (an id attribute with gaps and one collision), beside (real geometry next to the instances), nested (rows of instances, tint on the inner and row on the outer level)"""
    def build(add, geo):
        def tint(g):
            p = add('GeometryNodeInputPosition').outputs[0]; s = add('ShaderNodeSeparateXYZ', {0: p}); xy = add('ShaderNodeMath', {0: s.outputs[0], 1: s.outputs[1]}, operation='ADD'); c = add('ShaderNodeCombineXYZ', {0: s.outputs[0], 1: s.outputs[1], 2: xy.outputs[0]})
            f = add('ShaderNodeVectorMath', {0: add('ShaderNodeVectorMath', {0: c.outputs[0], 1: (.1,) * 3}, operation='MULTIPLY').outputs[0]}, operation='FRACTION'); g = store(add, g, 'tint', f.outputs[0]); return store(add, g, 'number', add('ShaderNodeMath', {0: s.outputs[0], 1: .01}, operation='MULTIPLY').outputs[0], 'FLOAT')
        points = lambda x, y: add('GeometryNodeMeshToPoints', {0: add('GeometryNodeMeshGrid', {'Size X': (x - 1) * spacing, 'Size Y': (y - 1) * spacing, 'Vertices X': x, 'Vertices Y': y}).outputs[0]}).outputs[0] if y > 1 else add('GeometryNodeMeshLine', {'Count': x, 'Start Location': (-(x - 1) * spacing / 2, 0, 0), 'Offset': (spacing, 0, 0)}).outputs[0]
        ob = add('GeometryNodeObjectInfo', {'Object': inst, 'As Instance': True}).outputs['Geometry']; on = lambda p, g: add('GeometryNodeInstanceOnPoints', {'Points': p, 'Instance': g}).outputs[0]
        if how == 'nested':
            row = tint(on(points(nx, 1), ob)); line = add('GeometryNodeMeshLine', {'Count': ny, 'Start Location': (0, -(ny - 1) * spacing / 2, 0), 'Offset': (0, spacing, 0)}).outputs[0]
            return store(add, on(line, row), 'row', add('ShaderNodeSeparateXYZ', {0: add('GeometryNodeInputPosition').outputs[0]}).outputs[1], 'FLOAT')
        p = points(nx, ny)
        if how == 'id':
            ix = add('GeometryNodeInputIndex').outputs[0]; n = add('ShaderNodeMath', {0: ix, 1: 7.}, operation='MULTIPLY').outputs[0]; c = add('ShaderNodeMath', {0: n, 1: 21.}, operation='MAXIMUM').outputs[0]; s = add('GeometryNodeSetID'); s.id_data.links.new(p, s.inputs['Geometry']); s.id_data.links.new(c, s.inputs['ID']); p = s.outputs[0]
        r = tint(on(p, ob))
        if how == 'beside': j = add('GeometryNodeJoinGeometry'); j.id_data.links.new(r, j.inputs[0]); j.id_data.links.new(add('GeometryNodeMeshToPoints', {0: add('GeometryNodeMeshGrid', {'Vertices X': 2, 'Vertices Y': 2}).outputs[0]}).outputs[0], j.inputs[0]); r = j.outputs[0]
        return r
    if how == 'collection':  # instances `inst`, a collection, on ny points; the outer level has the attribute row
        def build(add, geo): line = add('GeometryNodeMeshLine', {'Count': ny, 'Offset': (0, spacing, 0)}).outputs[0]; c = add('GeometryNodeCollectionInfo', {'Collection': inst}); p = add('ShaderNodeSeparateXYZ', {0: add('GeometryNodeInputPosition').outputs[0]}).outputs[1]; return store(add, add('GeometryNodeInstanceOnPoints', {'Points': line, 'Instance': c.outputs[0]}).outputs[0], 'row', p, 'FLOAT')
    me = bpy.data.meshes.new('host'); o = bpy.data.objects.new(f'field {how}', me); o.modifiers.new('n', 'NODES').node_group = group(how, build); return o


def expected(matrix, origin):
    """tint and number from the instance positions (local to the field object)."""
    p = matrix.reshape(-1, 3, 4)[:, :, 3] - origin; v = np.stack([p[:, 0], p[:, 1], p[:, 0] + p[:, 1]], 1) * .1; return v - np.floor(v), p[:, 0] * .01
