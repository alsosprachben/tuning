#!/usr/bin/env python3
"""THE SOUND DATA PACKED (Ben, 2026-12-01: "compact the format itself"): the
live export and the file export (native_export.py's .nvx, 1.3 GB each, 93%
zeros -- NoteClass and OrganSpec are fixed-size, most of each empty) into one
indexed file, sound.nvz, of their real content; native/nvz.h unpacks it into
files whose all-zero blocks are holes (no disk), which the engine maps as it
maps an export today -- the same bytes, the same memory.

    python3 examples/nvx_pack.py OUT.nvz live=LIVE.nvx file=FILE.nvx [--check]
    python3 examples/nvx_pack.py --unpack IN.nvz DIR       (the Python twin of nvz.h)

THE FORMAT (little-endian), its index at its head:
  "NVZ1", u32 version (1), u32 block size (4096), u32 members, u32 records,
  u64 the data's offset, 32 bytes: sha256 of everything after this header (the
  cache's key);
  each member: u32 name length, the name, u64 its size, u32 its blocks, then
  u32 per block: 0 a hole (all zero), else a record's number + 1;
  each record: u64 its offset in the data, u32 its length;
  the data: each record a block deflated (raw deflate, zlib's -15 window
  bits), inflating to the block's length (the last block of a member as long
  as what is left). A block the members share (most of the class and organ
  tables: the two exports' classes are 98% the same) is stored once.
--check: unpacked again (sparse, as nvz.h does) and compared with the
exports byte for byte."""
import hashlib
import os
import struct
import sys
import time
import zlib

import numpy as np

BS = 4096            # (the filesystems' block: a hole for every all-zero one)
HEAD = 60            # ("NVZ1", 4 u32, u64, the sha256)


def encode(blk):
    """a block, deflated (raw: no zlib header -- nvz.h inflates with -15 window bits)"""
    c = zlib.compressobj(9, zlib.DEFLATED, -15, 9)
    return c.compress(blk) + c.flush()


def decode(rec, n):
    out = zlib.decompress(rec, -15)
    assert len(out) == n, (len(out), n)
    return out


def pack(out, members):
    t0 = time.time()
    recs, data, by_hash = [], bytearray(), {}
    tables = []
    for name, path in members:
        size = os.path.getsize(path)
        nb = (size + BS - 1) // BS
        tab = np.zeros(nb, np.uint32)
        CH = 16384                              # (blocks a read: 64 MB, the memory a pack needs)
        with open(path, "rb") as f:
            for b0 in range(0, nb, CH):
                raw = f.read(CH * BS)
                n = (len(raw) + BS - 1) // BS
                a = np.frombuffer(raw + bytes(n * BS - len(raw)), np.uint8).reshape(n, BS)
                for j in np.flatnonzero(a.any(1)).tolist():
                    blk = raw[j * BS:(j + 1) * BS]
                    h = hashlib.blake2b(blk, digest_size=16).digest() + struct.pack("<I", len(blk))
                    r = by_hash.get(h)
                    if r is None:
                        e = encode(blk)
                        r = len(recs)
                        recs.append((len(data), len(e)))
                        data += e
                        by_hash[h] = r
                    tab[b0 + j] = r + 1
        tables.append((name, size, tab))
    body = bytearray()
    for name, size, tab in tables:
        nm = name.encode()
        body += struct.pack("<I", len(nm)) + nm + struct.pack("<QI", size, len(tab)) + tab.tobytes()
    for off, ln in recs:
        body += struct.pack("<QI", off, ln)
    data_off = HEAD + len(body)
    digest = hashlib.sha256(bytes(body) + bytes(data)).digest()
    head = b"NVZ1" + struct.pack("<IIIIQ", 1, BS, len(tables), len(recs), data_off) + digest
    assert len(head) == HEAD
    with open(out + ".tmp", "wb") as f:
        f.write(head)
        f.write(body)
        f.write(data)
    os.replace(out + ".tmp", out)
    tot = sum(s for _, s, _ in tables)
    held = sum(int((t != 0).sum()) for _, _, t in tables)
    print("packed %s: %d member(s), %.0f MB -> %.1f MB (index %.1f MB; %d non-zero blocks, %d stored once; %.1f s), "
          "key %s" % (out, len(tables), tot / 1e6, os.path.getsize(out) / 1e6, len(body) / 1e6, held, len(recs),
                      time.time() - t0, digest.hex()[:16]))
    return digest


def read_index(path):
    f = open(path, "rb")
    head = f.read(HEAD)
    assert head[:4] == b"NVZ1", "not a sound.nvz"
    ver, bs, nm, nr, data_off = struct.unpack("<IIIIQ", head[4:28])
    assert ver == 1, ver
    digest = head[28:60]
    mem = []
    for _ in range(nm):
        (ln,) = struct.unpack("<I", f.read(4))
        name = f.read(ln).decode()
        size, nb = struct.unpack("<QI", f.read(12))
        tab = np.frombuffer(f.read(4 * nb), np.uint32)
        mem.append((name, size, tab))
    recs = np.frombuffer(f.read(12 * nr), dtype=np.dtype([("off", "<u8"), ("len", "<u4")]))
    return f, bs, data_off, digest, mem, recs


def unpack(path, outdir):
    t0 = time.time()
    f, bs, data_off, digest, mem, recs = read_index(path)
    os.makedirs(outdir, exist_ok=True)
    got = {}
    for name, size, tab in mem:
        dst = os.path.join(outdir, name)
        with open(dst + ".tmp", "wb") as o:
            o.truncate(size)                    # (the holes: every block not written)
            for i in np.flatnonzero(tab).tolist():
                r = recs[int(tab[i]) - 1]
                f.seek(data_off + int(r["off"]))
                o.seek(i * bs)
                o.write(decode(f.read(int(r["len"])), min(bs, size - i * bs)))
        os.replace(dst + ".tmp", dst)
        got[name] = dst
    print("unpacked %s into %s (%.1f s): %s" % (path, outdir, time.time() - t0, ", ".join(
        "%s %.0f MB on disk of %.0f" % (n, os.stat(p).st_blocks * 512 / 1e6, os.path.getsize(p) / 1e6)
        for n, p in got.items())))
    return got


def same(a, b):
    with open(a, "rb") as fa, open(b, "rb") as fb:
        while True:
            x, y = fa.read(1 << 24), fb.read(1 << 24)
            if x != y:
                return False
            if not x:
                return True


def main(argv):
    if argv and argv[0] == "--unpack":
        unpack(argv[1], argv[2])
        return 0
    check = "--check" in argv
    argv = [a for a in argv if a != "--check"]
    out = argv[0]
    members = []
    for a in argv[1:]:
        name, path = a.split("=", 1)
        members.append((name if name.endswith(".nvx") else name + ".nvx", os.path.expanduser(path)))
    pack(out, members)
    if check:
        import tempfile
        d = tempfile.mkdtemp(prefix="nvz_", dir=os.path.dirname(os.path.abspath(out)))
        got = unpack(out, d)
        bad = 0
        for name, path in members:
            ok = same(got[name], path)
            print("  %s: %s" % (name, "the same bytes" if ok else "DIFFERS"))
            bad += not ok
            os.remove(got[name])
        os.rmdir(d)
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
