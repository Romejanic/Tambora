"""Light linking: the collections of all lamps become up to 31 sets of objects; a lamp stores the sets it reaches as a bit mask (see tbLight, tbInstance)."""
from ..util import uid

NOBODY = 1 << 31  # no object is ever in set 31
MAX = 31


def members(coll):
    """(included, excluded) object ids. Without any inclusion a collection means: everything except the excluded objects."""
    out = {'INCLUDE': set(), 'EXCLUDE': set()}
    for o, link in zip(coll.objects, coll.collection_objects): out[link.light_linking.link_state].add(uid(o))
    for c, link in zip(coll.children, coll.collection_children): out[link.light_linking.link_state].update(uid(o) for o in c.all_objects)
    return out['INCLUDE'], out['EXCLUDE']


class Sets:
    """One numbering for receivers, one for blockers."""
    def __init__(self, collections, warn):
        self.rules = {uid(c): members(c) for c in collections if c is not None}; self.keys = sorted(self.rules); self.table = {}; self.warn = warn
        self.index(0)  # set 0: objects that no collection mentions
    def hits(self, k, ob): a, b = self.rules[k]; return ob not in b and (ob in a or not a)
    def index(self, ob):
        sig = tuple(self.hits(k, ob) for k in self.keys)
        if sig not in self.table:
            if len(self.table) >= MAX: self.warn.add('Too many different light linking groups: some objects are lit as if they were not linked'); return 0
            self.table[sig] = len(self.table)
        return self.table[sig]
    def mask(self, coll):
        """0: all objects."""
        if coll is None: return 0
        i = self.keys.index(uid(coll)); bits = [n for sig, n in self.table.items() if sig[i]]; return 0 if len(bits) == len(self.table) else sum(1 << n for n in bits) or NOBODY
