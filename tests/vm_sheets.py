"""Contact sheets of the node images written by tests/test_vm_blender.py (TB_VM_OUT=<dir>): every pair shows Tambora left and Cycles right. Run: $PY tests/vm_sheets.py <dir>/vm_images.npz"""
import sys, pathlib, collections, numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / 'lib'))
import harness as H
z = np.load(sys.argv[1]); sheets = collections.OrderedDict()
for k in z.files: n, sh, q = k.rsplit('|', 2); sheets.setdefault(sh, collections.OrderedDict()).setdefault(n, {})[q] = z[k]
for sh, cases in sheets.items():
    items = []
    for n, d in cases.items():
        h = d['h'][..., None]; v = lambda x: np.where(h, x * .5 + .5 if sh in ('bump', 'coord') else x, .08); gap = np.full((h.shape[0], 3, 3), .3, np.float32)
        items.append((n[:50], np.concatenate([v(d['a'])] + ([gap, v(d['b'])] if 'b' in d else []), 1)))
    for p in range(0, len(items), 32): H.sheet(H.RESULTS / 'vm' / f'{sh}_{p // 32:02d}.png', items[p:p + 32], cols=4, caption='each pair: Tambora | Cycles')
    print(sh, len(items))
