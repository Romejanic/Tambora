"""Exact text replacement helper: every old text must occur exactly once, otherwise nothing is written."""
def sub(path, *pairs):
    s = open(path).read()
    for a, b in pairs:
        n = s.count(a)
        if n != 1: raise SystemExit(f'{path}: {n} matches for {a[:110]!r}')
        s = s.replace(a, b)
    open(path, 'w').write(s)
