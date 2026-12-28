"""Helpers for scripts that run in a windowed Blender. A test script is a generator: each `yield` gives the event loop time; view_draw only runs from there."""
from common import *
import ctypes, time
bpy.context.preferences.view.show_splash = False


def view():
    w = bpy.context.window_manager.windows[0]; a = max((a for a in w.screen.areas if a.type == 'VIEW_3D'), key=lambda a: a.width * a.height); return w, a, next(r for r in a.regions if r.type == 'WINDOW'), a.spaces[0]

def shot(name):
    """Bottom-up pixels of the 3D view as displayed."""
    w, a, r, _ = view(); p = str(OUT / name)
    for _ in range(10):  # on a busy machine the first picture can be empty
        with bpy.context.temp_override(window=w, area=a, region=r): bpy.ops.screen.screenshot(filepath=p)
        im = bpy.data.images.load(p); size = tuple(im.size); b = np.empty(size[0] * size[1] * 4, np.float32); im.pixels.foreach_get(b); bpy.data.images.remove(im)
        if size[0] >= r.x + r.width and size[1] >= r.y + r.height: break
        time.sleep(.2)
    return b.reshape(size[1], size[0], 4)[r.y:r.y + r.height, r.x:r.x + r.width]

def press_escape():
    """A real key press through X11: Blender only stops a render job for keys of the window system, not for Window.event_simulate (Cycles ignores those too)."""
    X, T = ctypes.CDLL('libX11.so.6'), ctypes.CDLL('libXtst.so.6'); X.XOpenDisplay.restype = ctypes.c_void_p; d = ctypes.c_void_p(X.XOpenDisplay(None)); k = X.XKeysymToKeycode(d, ctypes.c_ulong(0xff1b))
    for down in (1, 0): T.XTestFakeKeyEvent(d, k, down, ctypes.c_ulong(0)); X.XSync(d, 0); time.sleep(.05)
    X.XCloseDisplay(d)

def srgb(x): x = np.clip(x, 0, 1); return np.where(x <= .0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - .055)

def until(cond, limit=6):
    t = time.time(); limit *= 1 if FAKE else 8  # only the point of giving up: with the real library every submission queues for the shared GPU
    while not cond() and time.time() - t < limit: view()[1].tag_redraw(); yield .05


def drive(script):
    gen = script()
    def step():
        try: return next(gen)
        except StopIteration: pass
        except Exception as e: traceback.print_exc(); check(script.__name__, False, f'{type(e).__name__}: {e}')
        print('CHECK\tDONE\t\t', flush=True); bpy.ops.wm.quit_blender()
    bpy.app.timers.register(step, first_interval=1., persistent=True)
