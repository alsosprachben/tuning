#!/usr/bin/env python3
"""DO TWO EXPORTS HOLD THE SAME SOUND? An export of the compact layout (NVX2:
its classes' and organs' tables out of line, in BLOB) against one of the
whole structs (NVX1), or two of either: every class and every organ made
whole again (native.fat_bytes) and compared byte for byte, and everything
else in the files -- the constants, the kits, the sections after the organs
-- compared as it lies (the rooms' byte ranges, which name places in a
class, by the bytes they select).

    python3 examples/nvx_same.py A.nvx B.nvx

Exit 1 if anything differs. Also the reader of an export's head for tools:
head(path) -- where its classes, organs and tables lie."""
import ctypes
import mmap
import os
import struct
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
NV_SPAR = 136           # (native/nv.h)


class Head(object):
    """An export's head: its classes and organs as they lie, and its tables (BLOB)."""

    def __init__(self, path):
        import native as N
        self.N = N
        self.f = open(path, 'rb')
        self.m = m = mmap.mmap(self.f.fileno(), 0, access=mmap.ACCESS_READ)
        self.magic = m[:4]
        if self.magic not in (b'NVX1', b'NVX2'):
            raise SystemExit('%s: not an export' % path)
        self.compact = self.magic == b'NVX2'
        self.nk, self.csz, self.ncls = struct.unpack_from('<iii', m, 4)
        at = 16 + 8 * self.nk + 8 * 128 + 8 * 512
        self.cls_at = at
        self.cores = self.ocores = None             # (the compact layout's structs, made from their sparse streams)
        if self.compact:
            (enc,) = struct.unpack_from('<q', m, at)
            self.cores = N.unsparse_bytes(m[at + 8:at + 8 + enc], self.ncls, self.csz)
            at += 8 + enc
        else:
            at += self.csz * self.ncls
        self.mid_at = at                            # (cmap ... the strings ... "ORGA")
        at += 4 * 32768 + 8 * 16384 * 2 + 8 * 2 * 16384 + 4 * 16384
        self.spar_at = at                           # (the kits' strike parameters: whole, or the rows that hold anything)
        if self.compact:
            (n,) = struct.unpack_from('<i', m, at)
            at += 4 + n * (4 + 8 * NV_SPAR)
        else:
            at += 8 * NV_SPAR * 16384
        self.kinds_at = at
        at += 4 * 50 * 2
        for _ in range(4):
            (n,) = struct.unpack_from('<i', m, at)
            at += 4 + n
        assert m[at:at + 4] == b'ORGA', (path, at, bytes(m[at:at + 4]))
        self.orga_at = at
        self.norg, self.osz, pad = struct.unpack_from('<iii', m, at + 4)
        self.org_at = at + 16 + pad
        if self.compact:
            (enc,) = struct.unpack_from('<q', m, self.org_at)
            self.ocores = N.unsparse_bytes(m[self.org_at + 8:self.org_at + 8 + enc], self.norg, self.osz)
            at = self.org_at + 8 + enc
        else:
            at = self.org_at + self.osz * self.norg
        self.tail_at = at                           # (cls_organ, prog_organ, [BLOB], the rest)
        at += 4 * self.ncls + 4 * 128
        self.blob_at = self.blob_n = 0
        if self.compact:
            assert m[at:at + 4] == b'BLOB', (path, at)
            nc, no, pad = struct.unpack_from('<iii', m, at + 4)
            (self.blob_n,) = struct.unpack_from('<q', m, at + 16 + pad)
            self.blob_at = at + 16 + pad + 8
            at = self.blob_at + self.blob_n
        self.rest_at = at
        want_c = ctypes.sizeof(N.wire_struct(N.NoteClass) if self.compact else N.NoteClass)
        want_o = ctypes.sizeof(N.wire_struct(N.OrganSpec) if self.compact else N.OrganSpec)
        if (self.csz, self.osz) != (want_c, want_o):
            raise SystemExit('%s: its structs are %d and %d bytes, this tree\'s %d and %d'
                             % (path, self.csz, self.osz, want_c, want_o))

    def _fat(self, T, at, size, cores=None, i=0):
        raw = self.m[at:at + size] if cores is None else cores[i * size:(i + 1) * size]
        if not self.compact:
            return raw
        m, b0, bn = self.m, self.blob_at, self.blob_n

        def deref(v, n):
            assert v + n <= bn, (v, n, bn)
            return m[b0 + v:b0 + v + n]
        return self.N.fat_bytes(T, raw, deref)

    def spar(self):
        """the kits' strike parameters, whole"""
        import numpy as np
        if not self.compact:
            return bytes(self.m[self.spar_at:self.kinds_at])
        out = np.zeros((16384, NV_SPAR), np.uint64)
        (n,) = struct.unpack_from('<i', self.m, self.spar_at)
        at = self.spar_at + 4
        for _ in range(n):
            (r,) = struct.unpack_from('<i', self.m, at)
            out[r] = np.frombuffer(self.m, np.uint64, NV_SPAR, at + 4)
            at += 4 + 8 * NV_SPAR
        return out.tobytes()

    def rooms(self):
        """the rooms: (the class ranges as the engine's class has them, the rest of the head, [(name, reflects, spec, each
        class's bytes)]) -- LROOMS in a live export, the trailer's in a file's; None where it has none"""
        m, N = self.m, self.N
        if m[len(m) - 8:] == b'NVROOMS\0':
            (n,) = struct.unpack_from('<q', m, len(m) - 16)
            at = len(m) - 16 - n
            end = len(m) - 8                        # (past the body's length, which is each side's own)
        else:
            at = m.find(b'LROOMS', self.rest_at)
            if at < 0:
                return None
            (n,) = struct.unpack_from('<q', m, at + 6)
            at += 14
            end = at + n
        self.rooms_at, self.rooms_end = at - (0 if m[len(m) - 8:] == b'NVROOMS\0' else 14), end
        (nr,) = struct.unpack_from('<i', m, at)
        rng = [struct.unpack_from('<ii', m, at + 4 + 8 * i) for i in range(nr)]
        per = sum(z for _, z in rng)
        k = at + 4 + 8 * nr
        (ncls,) = struct.unpack_from('<i', m, k)
        (nd,) = struct.unpack_from('<i', m, k + 4)
        head = bytes(m[k:k + 8 + 8 * nd])
        k += 8 + 8 * nd
        (nrm,) = struct.unpack_from('<i', m, k)
        k += 4
        out = []
        for _ in range(nrm):
            (ln,) = struct.unpack_from('<i', m, k)
            name = bytes(m[k + 4:k + 4 + ln])
            k += 4 + ln
            refl, ns = struct.unpack_from('<ii', m, k)
            spec = bytes(m[k + 8:k + 8 + 8 * ns])
            k += 8 + 8 * ns
            rows = None
            if refl and self.compact:
                (nrow,) = struct.unpack_from('<i', m, k)
                ix = struct.unpack_from('<%dI' % ncls, m, k + 4)
                r0 = k + 4 + 4 * ncls
                rows = b''.join(m[r0 + per * i:r0 + per * (i + 1)] for i in ix)
                k = r0 + per * nrow
            elif refl:
                rows = bytes(m[k:k + per * ncls])
                k += per * ncls
            out.append((name, refl, spec, rows))
        assert k == (end - 8 if m[len(m) - 8:] == b'NVROOMS\0' else end), (k, end)
        wrng = [(o if self.compact else N.wire_offset(N.NoteClass, o, z), z) for o, z in rng]
        return wrng, head, out

    def lreg(self):
        """live's free strings (LREG, a live export's): (where it starts, where it ends -- at LGPU --, its 128
        programs' records with the two structs nv_strings takes made whole); None where the export has none"""
        m, N = self.m, self.N
        at = m.find(b'LREG', self.rest_at)
        if at < 0:
            return None
        k, out = at + 4, []
        ssz = ctypes.sizeof(N.StringMode)
        for _ in range(128):
            (M,) = struct.unpack_from('<i', m, k)
            k += 4
            if M <= 0:
                out.append(None)
                continue
            head = bytes(m[k:k + M * ssz + 72 + 12 + 512])
            k += len(head)
            blobs = []
            for _ in range(3 if self.compact else 2):
                (n,) = struct.unpack_from('<i', m, k)
                blobs.append(bytes(m[k + 4:k + 4 + n]))
                k += 4 + n
            if self.compact:
                tb = blobs[2]
                deref = lambda v, n: tb[v:v + n] if v else bytes(n)       # noqa: E731
                blobs = [N.fat_bytes(N.VoiceInit, blobs[0], deref), N.fat_bytes(N.VoiceSnap, blobs[1], deref)]
            out.append((M, head, blobs[0], blobs[1]))
        assert m[k:k + 4] == b'LGPU', (k, bytes(m[k:k + 4]))
        return at, k, out

    def cls(self, i):
        """class i, whole -- its links (its organ's and struck layer's addresses in the process that
        made the export: the engine sets its own from the indices) left out"""
        N = self.N
        b = bytearray(self._fat(N.NoteClass, self.cls_at + i * self.csz, self.csz, self.cores, i))
        for name in ('organ', 'sl'):
            o = getattr(N.NoteClass, name).offset
            b[o:o + 8] = bytes(8)
        return bytes(b)

    def organ(self, i):
        return self._fat(self.N.OrganSpec, self.org_at + i * self.osz, self.osz, self.ocores, i)


def main(argv):
    a, b = Head(argv[1]), Head(argv[2])
    N = a.N
    bad = 0

    def say(what, ok, more=''):
        nonlocal bad
        bad += not ok
        print('%-34s %s%s' % (what, 'the same' if ok else 'DIFFERS', more))

    say('constants, tuning, trims', a.m[4:8] == b.m[4:8] and a.m[16:a.cls_at] == b.m[16:b.cls_at] and a.ncls == b.ncls)
    nd = [i for i in range(min(a.ncls, b.ncls)) if a.cls(i) != b.cls(i)]
    say('%d classes, whole' % a.ncls, not nd and a.ncls == b.ncls, '' if not nd else ': %d differ, the first %d' % (len(nd), nd[0]))
    if nd:
        x, y = a.cls(nd[0]), b.cls(nd[0])
        offs = [i for i in range(len(x)) if x[i] != y[i]]
        names = []
        def walk(T, base, pre):
            for f in T._fields_:
                o, z = base + getattr(T, f[0]).offset, getattr(T, f[0]).size
                if hasattr(f[1], '_fields_'):
                    walk(f[1], o, pre + f[0] + '.')
                elif any(o <= q < o + z for q in offs[:2000]):
                    names.append(pre + f[0])
        walk(N.NoteClass, 0, '')
        print('     class %d: %d bytes differ, in %s' % (nd[0], len(offs), names[:12]))
    say('the kits', a.m[a.mid_at:a.spar_at] == b.m[b.mid_at:b.spar_at] and a.spar() == b.spar())
    say('the columns and the strings', a.m[a.kinds_at:a.orga_at] == b.m[b.kinds_at:b.orga_at])
    od = [i for i in range(min(a.norg, b.norg)) if a.organ(i) != b.organ(i)]
    say('%d organs, whole' % a.norg, not od and a.norg == b.norg, '' if not od else ': %d differ, the first %d' % (len(od), od[0]))
    say("the classes' and programs' organs", a.m[a.tail_at:a.tail_at + 4 * a.ncls + 512] == b.m[b.tail_at:b.tail_at + 4 * b.ncls + 512])
    # the rest: as it lies, but for the rooms (their ranges places in a class, each side's own;
    # their rows whole or each distinct one once): compared as what they hold
    ra, rb = a.rooms(), b.rooms()
    if ra is None or rb is None:
        say('the sections after', a.m[a.rest_at:] == b.m[b.rest_at:] and ra is None and rb is None)
    else:
        la, lb = a.lreg(), b.lreg()
        if la is None or lb is None:
            say('the sections after, to the rooms', a.m[a.rest_at:a.rooms_at] == b.m[b.rest_at:b.rooms_at]
                and la is None and lb is None)
        else:       # (live's free strings between: their two structs each side's own form, compared whole)
            say('the sections after, to the free strings', a.m[a.rest_at:la[0]] == b.m[b.rest_at:lb[0]])
            nl = [i for i in range(128) if la[2][i] != lb[2][i]]
            say("%d programs' free strings" % sum(x is not None for x in la[2]), not nl, '' if not nl else ': %s differ' % nl[:8])
            say('from there to the rooms', a.m[la[1]:a.rooms_at] == b.m[lb[1]:b.rooms_at])
        say("the rooms' ranges and tails", ra[0] == rb[0] and ra[1] == rb[1]
            and [x[:3] for x in ra[2]] == [x[:3] for x in rb[2]])
        nr = [x[0].decode() for x, y in zip(ra[2], rb[2]) if x[3] != y[3]]
        say("%d rooms, every class's bytes" % len(ra[2]), not nr and len(ra[2]) == len(rb[2]), '' if not nr else ': ' + ', '.join(nr))
        say('what follows the rooms', a.m[a.rooms_end:] == b.m[b.rooms_end:])
    for h, p in ((a, argv[1]), (b, argv[2])):
        print('  %s: %s, %.1f MB (classes %.1f, organs %.1f, tables %.1f)' % (
            os.path.basename(p), h.magic.decode(), len(h.m) / 1e6, h.csz * h.ncls / 1e6, h.osz * h.norg / 1e6,
            h.blob_n / 1e6))
    print('%d part(s) differ' % bad)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
