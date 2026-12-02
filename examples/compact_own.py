#!/usr/bin/env python3
"""THE COMPACT LAYOUT's WRITES, WRAPPED: a C++ unit that writes a table kept
out of line (nv.h's NV_OUT: shared, read-only) through a copy's pointer does
not compile ("assignment of read-only location"). For each such error in
UNIT's source FILE, the written table's lvalue  obj.field[..]  becomes
NV_OWN(obj, Struct, field)[..]  (nvown.h: the copy takes its own table first)
-- Struct and field from the compiler's own message. What is left (a memset,
a helper that writes through the pointer) is shown, for a hand.
    python3 examples/compact_own.py UNIT FILE        e.g.  live native/live.cpp
Look at the diff: a copy that should NOT own the table (a class being built
in place) wants something else."""
import re, subprocess, sys, os
tree = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, tree)
import native as N, toolchain as TC
unit, F = sys.argv[1], sys.argv[2]
u = [x for x in N._lib_units(False) if x[0] == unit][0]
for rnd in range(6):
    cmd = TC.cmd([x for x in u[1] if not x.startswith('-O')] + ['-fsyntax-only', '-fmax-errors=500', u[2]])
    err = subprocess.run(cmd, capture_output=True, text=True).stderr
    hits = re.findall(r'%s:(\d+):(\d+): error: (?:assignment|increment|decrement) of read-only location ‘(.*)’' % re.escape(os.path.basename(F)), err)
    other = [l for l in err.splitlines() if ' error: ' in l and 'read-only location' not in l]
    print('round', rnd, len(hits), 'writes;', len(other), 'other')
    for o in other[:30]: print('   ', o.replace(tree + '/', '')[:200])
    if not hits: break
    path = os.path.join(tree, F)
    lines = open(path).read().split('\n')
    by = {}
    for ln, col, msg in hits:
        m = re.findall(r'(\w+)::(\w+)', msg)
        m = [x for x in m if x[0] not in ('std', 'unique_ptr')]
        by.setdefault(int(ln), []).append((int(col), m[-1][0], m[-1][1]))
    for ln, items in by.items():
        t = lines[ln - 1]
        for col, st, fld in sorted(set(items), reverse=True):
            pre = t[:col - 1]
            ms = list(re.finditer(r'((?:\*?[A-Za-z_]\w*(?:\[[^\]]*\])?(?:->|\.))*?[A-Za-z_]\w*(?:\[[^\]]*\])?)(->|\.)%s\s*\[' % fld, pre))
            assert ms, (ln, col, fld, t)
            m = ms[-1]
            obj = m.group(1) if m.group(2) == '.' else '*' + m.group(1)
            t = t[:m.start(1)] + 'NV_OWN(%s, %s, %s)' % (obj, st, fld) + t[m.end(2) + len(fld):]
        lines[ln - 1] = t
    open(path, 'w').write('\n'.join(lines))
