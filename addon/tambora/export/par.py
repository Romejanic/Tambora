"""A few threads for array work of the export. numpy and hashlib release the interpreter lock inside their loops, so pieces of a large
array can be worked on side by side. The pieces never start work of their own, which makes it safe to ask from any thread.
TAMBORA_GEO_THREADS=1 keeps everything on the calling thread."""
import os, threading
from concurrent.futures import ThreadPoolExecutor

WORKERS = max(1, min(16, int(os.environ.get('TAMBORA_GEO_THREADS') or (os.cpu_count() or 2) - 1)))
_pool = None; _lock = threading.Lock()


def pool():
    global _pool
    with _lock:
        if _pool is None: _pool = ThreadPoolExecutor(WORKERS, thread_name_prefix='tambora-geo')
        return _pool


def run(f, n, grain):
    """f(first, last) over 0..n in pieces of at least `grain`, one piece when that is all there is. Returns the results in order."""
    grain = max(int(grain), 1)
    if WORKERS < 2 or n < 2 * grain: return [f(0, n)]
    step = max(grain, -(-n // WORKERS)); return list(pool().map(lambda s: f(s, min(s + step, n)), range(0, n, step)))
