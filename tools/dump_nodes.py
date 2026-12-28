"""Dump every shader node of the running Blender (sockets, defaults, RNA props) to JSON: ground truth for the node compiler."""
import bpy, json, sys
out = sys.argv[sys.argv.index('--') + 1]
mat = bpy.data.materials.new('m'); 
if not mat.node_tree: mat.use_nodes = True
base = {p.identifier for p in bpy.types.Node.bl_rna.properties}
def val(v):
    try: return [round(float(x), 6) for x in v] if hasattr(v, '__len__') and not isinstance(v, str) else (round(v, 6) if isinstance(v, float) else v)
    except Exception: return str(v)
def sock(s):
    return dict(name=s.name, id=s.identifier, type=s.bl_idname, default=val(getattr(s, 'default_value', None)), hide_value=s.hide_value, enabled=s.enabled)
res = {}
for n in sorted(dir(bpy.types)):
    if not n.startswith(('ShaderNode', 'NodeGroup', 'NodeReroute', 'NodeFrame')): continue
    for tree_kind in ('mat',):
        try: node = mat.node_tree.nodes.new(n)
        except Exception as e: res[n] = {'error': str(e)[:100]}; continue
        props = {}
        for p in node.bl_rna.properties:
            if p.identifier in base: continue
            d = dict(type=p.type)
            if p.type == 'ENUM': d['items'] = [i.identifier for i in p.enum_items]
            try: d['default'] = val(getattr(node, p.identifier)) if p.type not in ('POINTER', 'COLLECTION') else None
            except Exception: pass
            props[p.identifier] = d
        res[n] = dict(inputs=[sock(s) for s in node.inputs], outputs=[sock(s) for s in node.outputs], props=props)
        mat.node_tree.nodes.remove(node)
json.dump(res, open(out, 'w'), indent=1, default=str)
print(len(res), 'nodes')
