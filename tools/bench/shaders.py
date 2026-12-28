#!/usr/bin/env python3
"""What the shaders cost to compile: every kernel with each of the given specialisations, past every cache (the library's and the driver's).
  tools/bench/shaders.py [threads=8] [spec=regs,families,lobes,bsdf ...] [kernel ...]      prints ms and bytes per kernel and specialisation
A kernel `file:/path/x.spv` is SPIR-V from a file, e.g. a part of the compiled materials (src/render/matgen.cpp) to time the driver on.
The GPU lock is held only while the context is made: compiling is processor work."""
import sys, os, fcntl, tempfile, pathlib, time, ctypes as C
from concurrent.futures import ThreadPoolExecutor
R = pathlib.Path(__file__).resolve().parents[2]; tmp = tempfile.mkdtemp(); os.environ.update(TAMBORA_CACHE=tmp, __GL_SHADER_DISK_CACHE='0', TAMBORA_SUBMIT_LOCK=''); sys.path.insert(0, str(R / 'addon'))
from tambora import binding as B, context
a = sys.argv[1:]; threads = next((int(x[8:]) for x in a if x.startswith('threads=')), 8); specs = [tuple(int(v, 0) for v in x[5:].split(',')) for x in a if x.startswith('spec=')] or [(256, 0xffff, 12, 127)]; names = [x for x in a if '=' not in x]
locks = [open('/tmp/tambora_gpu.lock' + x, 'w') for x in ('.gate', '')]; [fcntl.flock(x, fcntl.LOCK_EX) for x in locks]
ctx = context.Context(); [x.close() for x in locks]
def one(j):
    n, s = j; ms, size = C.c_double(), C.c_uint64(); B.call('tbTestShader', ctx.h, n.encode(), (C.c_uint32 * max(len(s), 1))(*s), C.c_uint32(len(s)), C.byref(ms), C.byref(size)); return n, s, ms.value, size.value
t = time.time()
with ThreadPoolExecutor(threads) as ex: rows = list(ex.map(one, [(n, s) for n in names for s in specs]))
for n, s, ms, size in rows: print(f'{n:28} {",".join(map(str, s)):24} {ms:9.0f} ms {size / 2**20:7.2f} MB')
print(f'{len(rows)} pipelines, {sum(r[2] for r in rows) / 1000:.1f} s of compiling, {time.time() - t:.1f} s with {threads} threads, {sum(r[3] for r in rows) / 2**20:.0f} MB'); import resource; print('peak memory', resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, 'MB'); ctx.close()
