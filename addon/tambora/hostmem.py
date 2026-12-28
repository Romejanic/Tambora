"""Blender's allocator (TBB) gives large blocks back to the system soon after they are freed. Every final render then gets its passes and mesh arrays as
fresh pages, and touching those costs several times as much as using them (357 MB of passes: 160 against 25 ms). Between stills that follow each other
the allocator keeps its large blocks for reuse; the memory goes back together with the meshes and textures a still leaves behind (engine._expire)."""
import ctypes as C, os, sys

_HUGE_THRESHOLD, _CLEAN_ALL = 2, 0  # TBBMALLOC_SET_HUGE_SIZE_THRESHOLD: freed blocks above this size stay with the allocator ; TBBMALLOC_CLEAN_ALL_BUFFERS
_DEFAULT, _KEEP = 64 << 20, 8 << 20
_kept = False; _lib = None

def _find():
    """The allocator library Blender has loaded itself, or None. Nothing is ever loaded from here."""
    global _lib
    if _lib is None:
        _lib = False
        try:
            if sys.platform == 'win32':
                k = C.WinDLL('kernel32'); k.GetModuleHandleW.restype = C.c_void_p; h = k.GetModuleHandleW('tbbmalloc.dll'); l = C.CDLL('tbbmalloc.dll', handle=h) if h else None
            else:  # RTLD_NOLOAD: a handle only to a library that is loaded already
                l = None
                for n in ('libtbbmalloc.so.2', 'libtbbmalloc.so', 'libtbbmalloc.2.dylib', 'libtbbmalloc.dylib'):
                    try: l = C.CDLL(n, mode=os.RTLD_NOLOAD | os.RTLD_LAZY); break
                    except (OSError, AttributeError): pass
            if l is not None:
                l.scalable_allocation_mode.argtypes = C.c_int, C.c_ssize_t; l.scalable_allocation_mode.restype = C.c_int
                l.scalable_allocation_command.argtypes = C.c_int, C.c_void_p; l.scalable_allocation_command.restype = C.c_int; _lib = l
        except Exception: pass  # only costs time
    return _lib or None

def keep():
    global _kept
    if _kept or 'TBB_MALLOC_SET_HUGE_SIZE_THRESHOLD' in os.environ: return
    l = _find(); _kept = l is not None and l.scalable_allocation_mode(_HUGE_THRESHOLD, _KEEP) == 0

def release():
    global _kept
    if _kept: _kept = False; _lib.scalable_allocation_mode(_HUGE_THRESHOLD, _DEFAULT); _lib.scalable_allocation_command(_CLEAN_ALL, None)
