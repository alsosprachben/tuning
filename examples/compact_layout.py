#!/usr/bin/env python3
"""THE COMPACT LAYOUT's C SIDE, from native.py's rule (native.out_of_line):
which fields of nv.h's structs are kept out of line, and where each lies.

    python3 examples/compact_layout.py header    native/nv.h's declarations made to the rule
    python3 examples/compact_layout.py slots     native/nvslots.h written
    python3 examples/compact_layout.py check     both as the rule has them? (exit 1 if not)

header: in each struct the rule touches, a field out of line is declared
NV_OUT(type, name, n, rest) -- a pointer to what was `type name[n]rest` -- or
NV_OUT1(type, name), a struct kept whole (`type name`); a field the rule
leaves is declared as it was. Run again it changes nothing; a rule that
takes a field back in turns its NV_OUT back into the array.
slots: nvslots.h -- for the structs an export holds (NoteClass and OrganSpec in
tables; a VoiceInit and a VoiceSnap a program for live's free strings), every
out-of-line place in one: its offset (offsetof, the
compiler's own) and its table's bytes; each out-of-line field's capacity
(NV_CAP_Struct_field, its first dimension's count; NV_BYTES_..., its bytes).
Then examples/struct_layout_check.py: the two sides field for field."""
import ctypes
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
NVH = os.path.join(HERE, 'native', 'nv.h')
SLOTS = os.path.join(HERE, 'native', 'nvslots.h')
NAMES = ('VoiceSnap', 'VoiceInit', 'MoogLayer', 'MoogSpec', 'NoteClass', 'OrganPipe', 'OrganRank', 'OrganSpec')
TOP = ('NoteClass', 'OrganSpec', 'VoiceInit', 'VoiceSnap')


def mask_comments(s):
    """s with its comments blanked (the same length): what the parser reads"""
    out = list(s)
    for m in re.finditer(r'/\*.*?\*/|//[^\n]*', s, re.S):
        for i in range(m.start(), m.end()):
            if out[i] != '\n':
                out[i] = ' '
    return ''.join(out)


def body_span(text, masked, name):
    """(start, end) of struct name's body, inside its braces"""
    m = re.search(r'\}\s*%s\s*;' % name, masked)
    if m:
        close = m.start()
    else:
        m = re.search(r'struct\s+%s\s*\{' % name, masked)
        if not m:
            raise SystemExit('compact_layout: no struct %s in nv.h' % name)
        depth, i = 0, m.end() - 1
        while True:
            depth += masked[i] == '{'
            depth -= masked[i] == '}'
            if depth == 0:
                break
            i += 1
        return m.end(), i
    depth, i = 0, close
    while True:
        depth += masked[i] == '}'
        depth -= masked[i] == '{'
        if depth == 0:
            break
        i -= 1
    return i + 1, close


def split_top(s, sep=','):
    out, depth, cur = [], 0, ''
    for ch in s:
        depth += ch in '([{'
        depth -= ch in ')]}'
        if ch == sep and depth == 0:
            out.append(cur)
            cur = ''
        else:
            cur += ch
    out.append(cur)
    return out


def parse_statement(st):
    """a declaration's (type, [(stars, name, dims, was_out)]), or None where it is not one"""
    st = ' '.join(st.split())
    m = re.match(r'NV_OUT1\(\s*(.+?)\s*,\s*(\w+)\s*\)$', st)
    if m:
        return m.group(1), [('', m.group(2), [], True)]
    m = re.match(r'NV_OUT\(\s*(.+?)\s*,\s*(\w+)\s*,\s*([^,]+?)\s*,\s*(.*?)\s*\)$', st)
    if m:
        return m.group(1), [('', m.group(2), ['[%s]' % m.group(3)] + re.findall(r'\[[^\]]*\]', m.group(4)), True)]
    parts = split_top(st)
    m = re.match(r'(.*?)(\**)\s*(\w+)\s*((?:\[[^\]]*\]\s*)*)$', parts[0].strip())
    if not m or not m.group(1).strip():
        return None
    typ = m.group(1).strip()
    decls = [(m.group(2), m.group(3), re.findall(r'\[[^\]]*\]', m.group(4)), False)]
    for p in parts[1:]:
        m = re.match(r'(\**)\s*(\w+)\s*((?:\[[^\]]*\]\s*)*)$', p.strip())
        if not m:
            return None
        decls.append((m.group(1), m.group(2), re.findall(r'\[[^\]]*\]', m.group(3)), False))
    return typ, decls


def rewrite(text, N):
    """nv.h's text with each struct's declarations as the rule has them; what changed"""
    changed = []
    for name in NAMES:
        T = getattr(N, name)
        fields = {f[0]: f[1] for f in T._fields_}
        masked = mask_comments(text)
        b0, b1 = body_span(text, masked, name)
        out, pos, i, seen = [], b0, b0, set()
        while i < b1:
            j = masked.find(';', i, b1)
            if j < 0:
                break
            k = i
            while k < j and masked[k].isspace():
                k += 1
            if masked[k] == '#':                # (a preprocessor line: skipped whole)
                i = masked.find('\n', k) + 1
                continue
            st = masked[k:j]
            if '{' in st or '}' in st or '(' in st and not st.lstrip().startswith('NV_OUT'):
                i = j + 1
                continue
            got = parse_statement(st)
            if got is None:
                raise SystemExit('compact_layout: %s: cannot read "%s"' % (name, ' '.join(st.split())))
            typ, decls = got
            want = []
            for stars, fn, dims, was in decls:
                if fn not in fields:
                    raise SystemExit('compact_layout: %s.%s is not in native.py' % (name, fn))
                seen.add(fn)
                want.append((stars, fn, dims, N.out_of_line(T, fn, fields[fn])))
            if any(w[3] != d[3] for w, d in zip(want, decls)):
                if text[k:j] != masked[k:j]:
                    raise SystemExit('compact_layout: %s: a comment inside "%s": move it first'
                                     % (name, ' '.join(st.split())))
                indent = text[text.rfind('\n', 0, k) + 1:k]
                indent = indent if not indent.strip() else ' ' * 4
                stm, run = [], []
                for stars, fn, dims, o in want:
                    if o:
                        if run:
                            stm.append('%s %s;' % (typ, ', '.join(run)))
                            run = []
                        if dims:
                            stm.append('NV_OUT(%s, %s, %s, %s);' % (typ, fn, dims[0][1:-1], ''.join(dims[1:])))
                        else:
                            stm.append('NV_OUT1(%s, %s);' % (typ, fn))
                    else:
                        run.append(stars + fn + ''.join(dims))
                if run:
                    stm.append('%s %s;' % (typ, ', '.join(run)))
                out.append(text[pos:k] + ('\n' + indent).join(stm))
                pos = j + 1
                changed.append('%s: %s' % (name, ', '.join(w[1] for w, d in zip(want, decls) if w[3] != d[3])))
            i = j + 1
        missing = set(fields) - seen
        if missing:
            raise SystemExit('compact_layout: %s: nv.h declares no %s' % (name, sorted(missing)[:5]))
        text = text[:b0] + ''.join(out) + text[pos:b1] + text[b1:] if out else text
    return text, changed


def slots_text(N):
    L = ['/* nvslots.h -- GENERATED by examples/compact_layout.py slots (do not edit): the',
         ' * compact layout\'s out-of-line places (native.py\'s rule, native.wire_plan) in',
         ' * the structs an export holds tables of -- each place\'s offset in the struct',
         ' * and its table\'s bytes -- and each out-of-line field\'s capacity. */',
         '#ifndef NVSLOTS_H', '#define NVSLOTS_H', '#include <stddef.h>', '#include "nv.h"', '',
         'typedef struct {', '    unsigned off, bytes;', '} NvSlot;', '']
    big = 0
    for name in NAMES:
        T = getattr(N, name)
        for f in T._fields_:
            if N.out_of_line(T, f[0], f[1]):
                n = f[1]._length_ if hasattr(f[1], '_length_') else 1
                L.append('#define NV_CAP_%s_%s %d' % (name, f[0], n))
                L.append('#define NV_BYTES_%s_%s %d' % (name, f[0], ctypes.sizeof(f[1])))
                big = max(big, ctypes.sizeof(f[1]))
    L += ['', '/* (the longest table: a run of zeros this long stands for every table left empty) */',
          '#define NV_SLOT_MAX_BYTES %d' % big, '']
    for name in TOP:
        T = getattr(N, name)
        slots = N.wire_plan(T)[1]
        L.append('#define NV_NSLOTS_%s %d' % (name, len(slots)))
        L.append('static const NvSlot NV_SLOTS_%s[%d] = {' % (name, max(1, len(slots))))
        row = []
        for path, _, _, n in slots:
            row.append('{offsetof(%s, %s), %d}' % (name, path, n))
            if len(row) == 2:
                L.append('    ' + ', '.join(row) + ',')
                row = []
        if row:
            L.append('    ' + ', '.join(row) + ',')
        if not slots:
            L.append('    {0, 0},')
        L.append('};')
        L.append('')
    L += ['#endif', '']
    return '\n'.join(L)


def main(argv):
    import native as N
    mode = argv[1] if len(argv) > 1 else 'check'
    text = open(NVH).read()
    new, changed = rewrite(text, N)
    st = slots_text(N)
    have = open(SLOTS).read() if os.path.exists(SLOTS) else ''
    if mode == 'header':
        if new != text:
            with open(NVH, 'w') as f:
                f.write(new)
        print('nv.h: %d declaration(s) changed' % len(changed))
        for c in changed:
            print('  ' + c)
    elif mode == 'slots':
        if st != have:
            with open(SLOTS, 'w') as f:
                f.write(st)
        print('nvslots.h: %s' % ('written' if st != have else 'current'))
    else:
        bad = 0
        if changed:
            bad += 1
            print('nv.h is not as the rule has it: %s' % '; '.join(changed[:6]))
        if st != have:
            bad += 1
            print('nvslots.h is not current (compact_layout.py slots)')
        print('the compact layout\'s C side: %s' % ('NOT CURRENT' if bad else 'current'))
        return 1 if bad else 0
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
