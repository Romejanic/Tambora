"""Tambora: Vulkan hybrid render engine for Blender. Importing this package outside Blender only gives access to `tambora.binding`."""
bl_info = {'name': 'Tambora Render Engine', 'author': 'Tambora', 'version': (0, 1, 0), 'blender': (5, 3, 0), 'location': 'Render Properties > Render Engine', 'description': 'Fast hybrid ray tracing on Vulkan with a Cycles-like look', 'category': 'Render'}

try: import bpy
except ImportError: bpy = None

if bpy is not None:
    def _modules():
        import importlib
        return [importlib.import_module('.' + n, __package__) for n in ('properties', 'ui', 'engine', 'preview', 'shaders')]

    def register():
        for m in _modules(): m.register()

    def unregister():
        for m in reversed(_modules()): m.unregister()
