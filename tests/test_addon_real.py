"""The add-on with the real library: render passes, tiers, filter, lamps, reuse with pictures, preview animation, panels, shader preparation. About 10 minutes.
The checks live in test_addon.py, which runs without a GPU by default; this makes them a suite of their own, so that run.py takes them along."""
import sys
import test_addon
if __name__ == '__main__': sys.exit(bool(test_addon.main(['real', 'shaders_real'])))
