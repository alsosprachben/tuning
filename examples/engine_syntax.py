#!/usr/bin/env python3
"""EVERY ENGINE UNIT THROUGH THE COMPILER's FRONT END ONLY: the errors a
header change leaves, by unit, in a minute (a build of the library takes
several, and stops at its first unit that fails). The C units with a const
thrown away an error: a table of the compact layout written through its
pointer (nv.h's NV_OUT) is one, and in C only a warning.
    python3 examples/engine_syntax.py [UNIT ...]          (SHOW=N: errors shown a unit, 12)
After a field goes out of line: this, then examples/compact_own.py for the
C++ writes it finds, then the build and examples/struct_layout_check.py."""
import sys, os, subprocess, concurrent.futures
tree = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, tree)
import native as N, toolchain as TC
units = [(n, c, s) for n, c, s in N._lib_units(False) if not n.startswith('k_') and n not in ('tapkernel',)]
units.append(('nvlive_main', ['g++', '-std=c++17', '-O2', '-march=native', '-ffp-contract=off', '-fno-builtin', '-I' + os.path.join(tree, 'third_party', 'sdl3', 'include')], os.path.join(tree, 'native', 'nvlive.cpp')))
want = set(sys.argv[1:])
def one(u):
    n, c, s = u
    strict = ['-Werror=discarded-qualifiers', '-Werror=incompatible-pointer-types', '-Werror=discarded-array-qualifiers'] if c[0] == 'gcc' else []
    cmd = TC.cmd([x for x in c if not x.startswith('-O')] + strict + ['-fsyntax-only', '-fmax-errors=400', s])
    r = subprocess.run(cmd, capture_output=True, text=True)
    return n, s, r.returncode, r.stderr
tot = 0
with concurrent.futures.ThreadPoolExecutor(4) as ex:
    for n, s, rc, err in ex.map(one, [u for u in units if not want or u[0] in want]):
        errs = [l for l in err.splitlines() if ' error: ' in l]
        tot += len(errs)
        if rc or errs:
            print('== %s (%s): %d error(s)' % (n, os.path.basename(s), len(errs)))
            for l in errs[:int(os.environ.get('SHOW', '12'))]:
                print('   ' + l.replace(tree + '/', '')[:230])
print('%d error(s) in all' % tot)
