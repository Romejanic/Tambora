"""Runs in a windowed Blender (Xvfb, OpenGL in software: no graphics card): edits made in the panel itself, with a real mouse and keyboard. Blender marks these edits
differently from the same ones in a script (rna_property_update), and only a click shows what a menu resets to."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from window import *
from tambora.export import Exporter
tambora.register()
X, T = ctypes.CDLL('libX11.so.6'), ctypes.CDLL('libXtst.so.6'); X.XOpenDisplay.restype = ctypes.c_void_p; D = ctypes.c_void_p(X.XOpenDisplay(None))


def backspace(x, y):
    """Sets what is under the mouse to its default."""
    for dx in (-6, -3, 0): T.XTestFakeMotionEvent(D, -1, x + dx, y, ctypes.c_ulong(0)); X.XSync(D, 0); yield .04
    k = X.XKeysymToKeycode(D, ctypes.c_ulong(0xff08))
    for down in (1, 0): T.XTestFakeKeyEvent(D, k, down, ctypes.c_ulong(0)); X.XSync(D, 0); yield .04


def main():
    s = bpy.context.scene; r = s.render; t = s.tambora; r.engine = 'TAMBORA'; r.use_compositing = r.use_sequencer = False; r.resolution_percentage = 5
    w = bpy.context.window_manager.windows[0]; a = max(w.screen.areas, key=lambda a: a.width * a.height); a.type = 'PROPERTIES'; yield .5
    a.spaces.active.context = 'RENDER'; t.tier = t.preview_tier = 'ULTRA'; t.samples = 99; a.tag_redraw(); yield .5
    want = {'tier': 'FULL', 'preview_tier': 'HYBRID', 'samples': 0}; row = {}; x = a.x + int(a.width * .7)
    for y in range(w.height - a.y - a.height + 220, w.height - a.y, 9):  # from below the menu of the engines down
        yield from backspace(x, y); yield .06
        for k, v in want.items():
            if getattr(t, k) == v: row.setdefault(k, y)
        if len(row) == len(want): break
    for k, v in want.items(): check(f'Backspace on {k} in the panel sets {v}', getattr(t, k) == v, getattr(t, k))
    if 'samples' not in row: return
    r.use_persistent_data = True; seen = []; real = Exporter.steps; Exporter.steps = lambda self, dg, *p, **k: (seen.append(k.get('updated')), real(self, dg, *p, **k))[1]
    try:
        bpy.ops.render.render(); t.samples = 99; bpy.ops.render.render(); check('a kept scene, nothing reported', seen[-1] == set(), seen[-1]); a.tag_redraw(); yield .3
        yield from backspace(x, row['samples']); yield .3
        check('samples edited in the panel', t.samples == 0, t.samples); bpy.ops.render.render(); check('and the scene is not read again', seen[-1] == {'scene'}, seen[-1])
    finally: Exporter.steps = real


drive(main)
