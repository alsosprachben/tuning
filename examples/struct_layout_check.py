#!/usr/bin/env python3
"""THE SHARED STRUCTS, FIELD FOR FIELD: native/nv.h's layout against
native.py's ctypes -- every field of every struct the two sides pass each
other, by name: its offset and its size, and each struct's size. nv.h packs
several fields on a line and native.py lists them in its own lines, so a
field added "at the same place" in both can land a line apart (2026-11-28:
the engine then read shifted values, silently). A C program made from the
ctypes' own field names (so a name one side lacks does not compile), built
with the engine's compiler, prints offsetof and sizeof; compared here.
    python3 examples/struct_layout_check.py
Exit 1 if anything differs (each struct's first differing field shown)."""
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)


def structs(N):
    """(the C name, the ctypes class the engine is handed) for each shared struct"""
    names = ['VoiceSnap', 'VoiceOwn', 'VoiceInit', 'VoiceNote', 'ToneIn', 'MoogLayer', 'MoogSpec', 'NoteClass', 'NoteIn',
             'NoteOut', 'OrganPipe', 'OrganRank', 'OrganSpec', 'StringMode']
    wire = getattr(N, 'wire_struct', lambda t: t)       # (the compact twin, where the engine's struct is one)
    out = [(n, wire(getattr(N, n))) for n in names]
    out.append(('PyRandom', N.PyRandomState))
    return out


def main(argv):
    import native as N
    S = structs(N)
    src = ['#include <stdio.h>', '#include <stddef.h>', '#include "nv.h"', 'int main(void) {']
    for cn, T in S:
        src.append('    printf("%s . %%zu %%zu\\n", (size_t)0, sizeof(%s));' % (cn, cn))
        for f in T._fields_:
            src.append('    printf("%s %s %%zu %%zu\\n", offsetof(%s, %s), sizeof(((%s *)0)->%s));'
                       % (cn, f[0], cn, f[0], cn, f[0]))
    src += ['    return 0;', '}', '']
    d = tempfile.mkdtemp(prefix='layout_')
    c, exe = os.path.join(d, 'layout.c'), os.path.join(d, 'layout')
    with open(c, 'w') as fh:
        fh.write('\n'.join(src))
    r = subprocess.run(['gcc', '-std=gnu11', '-I' + os.path.join(HERE, 'native'), c, '-o', exe, '-lm'],
                       capture_output=True, text=True)
    if r.returncode:
        print(r.stderr[-3000:])
        print('the layout program did not compile: a field one side has and the other lacks?')
        return 1
    got = {}
    for ln in subprocess.run([exe], capture_output=True, text=True, check=True).stdout.splitlines():
        cn, fn, off, sz = ln.split()
        got[(cn, fn)] = (int(off), int(sz))
    shutil.rmtree(d, ignore_errors=True)
    bad = 0
    for cn, T in S:
        n = len(T._fields_)
        want = [('.', 0, ctypes.sizeof(T))] + [(f[0], getattr(T, f[0]).offset, getattr(T, f[0]).size)
                                                for f in T._fields_]
        diff = [(fn, o, z, got[(cn, fn)]) for fn, o, z in want if got[(cn, fn)] != (o, z)]
        if diff:
            bad += 1
            fn, o, z, g = diff[0] if diff[0][0] != '.' or len(diff) == 1 else diff[1]
            print('%-10s DIFFERS: %d of %d fields; the first, %s: ctypes at %d (%d B), nv.h at %d (%d B)'
                  % (cn, len(diff), n, fn, o, z, g[0], g[1]))
        else:
            print('%-10s %7d B, %4d fields: the same' % (cn, ctypes.sizeof(T), n))
    print('%d struct(s) differ' % bad)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
