#!/usr/bin/env python3
"""THE FILES CARD's PLAY LIVE BAR DRAGGED (Ben's brother, 2026-12-03: "the play status bar should be
editable with a finger so you can start it from a different spot"): file_play's "from" and
file_seek, the file's settings before the place chased (its programs, controllers), its notes not.

    python3 examples/file_seek_check.py EXPORT.nvx OUTDIR

A file of its own: a note every half second for 30 s on channel 1, the piano to 12 s, then the
violin (program 40), its volume (CC7) 100 then 60 from 12 s. The app run with a script each time:

  1 from a spot   PLAY LIVE from 20 s: its place past 20 at once; the violin and CC7 60 chased
  2 sought ahead  played from the start, sought to 18 s: its place there, the violin's
  3 sought back   ...then sought to 4 s: its place there, the piano's again
  4 stopped       file_seek with nothing playing: refused

Exit 1 if anything is off.
"""
import json
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "examples"))
from device_settings_check import run  # noqa: E402


def vlq(n):
    b = [n & 0x7F]
    n >>= 7
    while n:
        b.insert(0, (n & 0x7F) | 0x80)
        n >>= 7
    return bytes(b)


def song(path):
    """120 bpm, 480 a beat: a beat is half a second"""
    ev = vlq(0) + bytes([0xC0, 0]) + vlq(0) + bytes([0xB0, 7, 100])
    gap = 0                             # (the time before the next event)
    for k in range(60):
        if k == 24:
            ev += vlq(gap) + bytes([0xC0, 40]) + vlq(0) + bytes([0xB0, 7, 60])
            gap = 0
        ev += vlq(gap) + bytes([0x90, 60 + k % 12, 90]) + vlq(400) + bytes([0x80, 60 + k % 12, 0])
        gap = 80
    ev += vlq(gap + 480) + bytes([0xFF, 0x2F, 0])
    with open(path, "wb") as f:
        f.write(b"MThd" + struct.pack(">IHHH", 6, 0, 1, 480) + b"MTrk" + struct.pack(">I", len(ev)) + ev)


def player(reply):
    m = re.search(r'"player":\s*(\{[^{}]*\})', reply)
    return json.loads(m.group(1)) if m else {}


def part1(reply):
    """the first part (channel 1's) in a "parts" reply: its program and name (read by pattern: the
    reply is logged only to its first 4000 characters, the list cut short)"""
    i = reply.find('"parts"')
    m = re.search(r'"name":\s*"([^"]*)".*?"program":\s*(\d+)', reply[i:], re.S) if i >= 0 else None
    return {"name": m.group(1), "program": int(m.group(2))} if m else {}


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        print(__doc__)
        return 2
    nvx, out = args
    d = os.path.join(out, "file_seek")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "session.json"), "w") as f:
        f.write("{}\n")
    mid = os.path.join(d, "steps.mid")
    song(mid)
    bad = []

    def want(ok, what):
        print("  %-5s %s" % ("ok" if ok else "WRONG", what))
        if not ok:
            bad.append(what)

    play = lambda frm: 'call {"call":"file_play","path":%s,"mode":"auto","from":%g}' % (json.dumps(mid), frm)
    seek = lambda at: 'call {"call":"file_seek","at":%g}' % at
    files = 'call {"call":"files"}'
    parts = 'call {"call":"parts"}'

    # (the sounds built before it plays: waited for by "playing" -- a few seconds each run)
    print("1 from a spot")
    rc, text, rp = run(nvx, d, "run1", ["wait 2000", play(20), "wait 9000", files, parts, 'call {"call":"file_stop"}'])
    pl = player(rp[1]) if len(rp) > 1 else {}
    p = part1(rp[2]) if len(rp) > 2 else {}
    want(rc == 0 and len(rp) >= 3, "the run (rc %d, %d replies)" % (rc, len(rp)))
    want(pl.get("stage") == "playing" and 20 <= pl.get("pos", 0) < 29, "playing from 20 s: at %s (%s)" % (pl.get("pos"), pl.get("stage")))
    print("     channel 1's part: %s" % json.dumps(p))
    want(p.get("program") == 40, "the violin chased (program %s)" % p.get("program"))

    print("2 sought ahead, 3 sought back")
    rc, text, rp = run(nvx, d, "run2", ["wait 2000", play(0), "wait 8000", seek(18), "wait 1200", files, parts,
                                        seek(4), "wait 1200", files, parts, 'call {"call":"file_stop"}', seek(10)])
    want(rc == 0 and len(rp) >= 9, "the run (rc %d, %d replies)" % (rc, len(rp)))
    pa, pb = (player(rp[2]), player(rp[5])) if len(rp) > 5 else ({}, {})
    qa, qb = (part1(rp[3]), part1(rp[6])) if len(rp) > 6 else ({}, {})
    want(len(rp) > 1 and "nothing playing" not in rp[1], "file_seek taken while it plays")
    want(18 <= pa.get("pos", 0) < 20.5, "sought to 18 s: at %s" % pa.get("pos"))
    want(qa.get("program") == 40, "...the violin's (program %s)" % qa.get("program"))
    want(4 <= pb.get("pos", 0) < 6.5, "sought back to 4 s: at %s" % pb.get("pos"))
    want(qb.get("program") == 0, "...the piano's again (program %s)" % qb.get("program"))
    print("4 stopped")
    time_ok = len(rp) >= 9 and "nothing playing" in rp[8]
    want(time_ok, "file_seek with nothing playing refused")
    print("the play bar: %d wrong" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
