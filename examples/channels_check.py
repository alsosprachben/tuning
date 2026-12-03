#!/usr/bin/env python3
"""THE CHANNELS CARD's STATE (Ben, 2026-12-03: "a separate real-time view of channel state"):
uiapi's "channels" call -- each channel as the engine holds it -- while a file of its own plays,
then after a GS Reset.

    python3 examples/channels_check.py EXPORT.nvx OUTDIR

The file: channel 2 strings (program 48) at volume 90, pan 30, chorus 40, expression stepping, a
three-note chord held; channel 3 a bass (program 33) at pan 100; channel 1 a piano at reverb 70,
CC12 sent at 55. Read twice while it plays, then after a GS Reset sent by hand:

  1 programs     channels 2 and 3 their programs; channel 4 none heard (-1)
  2 controllers  channel 2's volume, pan and chorus send; channel 3's pan; channel 1's reverb
  3 every CC     channel 1's controllers sent include CC12 at 55, named "drive"
  4 keys held    channel 2 shows its three keys at some reading
  5 moving       channel 2's expression differs between the two readings
  6 a reset      after a GS Reset, no program change remembered on any channel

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

GS_RESET = "F0 41 10 42 12 40 00 7F 00 41 F7"


def vlq(n):
    b = [n & 0x7F]
    n >>= 7
    while n:
        b.insert(0, (n & 0x7F) | 0x80)
        n >>= 7
    return bytes(b)


def song(path):
    """120 bpm, 480 a beat: 40 beats (20 s)"""
    ev = []                             # (tick, bytes)
    ev += [(0, bytes([0xC1, 48])), (0, bytes([0xC2, 33])), (0, bytes([0xB1, 7, 90])), (0, bytes([0xB1, 10, 30])),
           (0, bytes([0xB1, 93, 40])), (0, bytes([0xB2, 10, 100])), (0, bytes([0xB0, 91, 70])), (0, bytes([0xB0, 12, 55]))]
    for b in range(40):
        t = b * 480
        ev.append((t, bytes([0xB1, 11, 60 + (b * 13) % 67])))
        ev.append((t, bytes([0x90, 72 + b % 5, 80])))
        ev.append((t + 300, bytes([0x80, 72 + b % 5, 0])))
        if b % 4 == 0:
            for n in (60, 64, 67):
                ev.append((t, bytes([0x91, n, 80])))
                ev.append((t + 1800, bytes([0x81, n, 0])))
            ev.append((t, bytes([0x92, 36, 100])))
            ev.append((t + 900, bytes([0x82, 36, 0])))
    ev.sort(key=lambda e: e[0])
    data, last = b"", 0
    for t, m in ev:
        data += vlq(t - last) + m
        last = t
    data += vlq(480) + bytes([0xFF, 0x2F, 0])
    with open(path, "wb") as f:
        f.write(b"MThd" + struct.pack(">IHHH", 6, 0, 1, 480) + b"MTrk" + struct.pack(">I", len(data)) + data)


def chans(reply):
    """the channels in a reply (whole: a reply is logged to its first 4000 characters, so the
    channels are read one by one, each its own object, as far as they go)"""
    i = reply.find('"channels"')
    if i < 0:
        return []
    out, dec, s = [], json.JSONDecoder(), reply[i:]
    for m in re.finditer(r'\{\s*"bend"', s):
        try:
            out.append(dec.raw_decode(s[m.start():])[0])
        except ValueError:
            break
    return out


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        print(__doc__)
        return 2
    nvx, out = args
    d = os.path.join(out, "channels")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "session.json"), "w") as f:
        f.write("{}\n")
    mid = os.path.join(d, "band.mid")
    song(mid)
    bad = []

    def want(ok, what):
        print("  %-5s %s" % ("ok" if ok else "WRONG", what))
        if not ok:
            bad.append(what)

    look = 'call {"call":"channels","open":1}'
    steps = ["wait 2000", 'call {"call":"file_play","path":%s,"mode":"auto"}' % json.dumps(mid), "wait 9000", look,
             "wait 700", look, 'call {"call":"file_stop"}', "wait 500",
             'call {"call":"input_bytes","bytes":%s}' % json.dumps([int(x, 16) for x in GS_RESET.split()]), "wait 800", look]
    rc, text, rp = run(nvx, d, "run1", steps)
    want(rc == 0 and len(rp) >= 6, "the run (rc %d, %d replies)" % (rc, len(rp)))
    a = chans(rp[1]) if len(rp) > 1 else []
    b = chans(rp[2]) if len(rp) > 2 else []
    z = chans(rp[5]) if len(rp) > 5 else []
    by = lambda cs, c: next((e for e in cs if e.get("ch") == c), {})
    print("     read %d, %d and %d channels" % (len(a), len(b), len(z)))
    c1, c2, c3 = by(a, 0), by(a, 1), by(a, 2)
    print("1 programs")
    want(c2.get("prog") == 48 and c3.get("prog") == 33, "channel 2 program %s, channel 3 program %s" % (c2.get("prog"), c3.get("prog")))
    want(len(a) < 4 or by(a, 3).get("prog") == -1, "channel 4: none heard (%s)" % by(a, 3).get("prog"))
    print("2 controllers")
    want(c2.get("vol") == 90 and c2.get("pan") == 30 and c2.get("cho") == 40,
         "channel 2: volume %s, pan %s, chorus %s" % (c2.get("vol"), c2.get("pan"), c2.get("cho")))
    want(c3.get("pan") == 100, "channel 3: pan %s" % c3.get("pan"))
    want(c1.get("rev") == 70, "channel 1: reverb %s" % c1.get("rev"))
    print("3 every CC")
    want((c1.get("cc") or {}).get("12") == 55, "channel 1 sent CC12 at %s" % (c1.get("cc") or {}).get("12"))
    names = re.search(r'"12":\s*"([^"]*)"', rp[1]) if len(rp) > 1 else None
    want(bool(names) and names.group(1) == "drive", "CC12's name: %s" % (names.group(1) if names else None))
    print("4 keys held")
    held = [by(x, 1).get("held", 0) for x in (a, b)]
    want(max(held) == 3, "channel 2's keys held: %s" % held)
    print("5 moving")
    want(by(a, 1).get("expr") != by(b, 1).get("expr"), "channel 2's expression: %s then %s" % (by(a, 1).get("expr"), by(b, 1).get("expr")))
    print("6 a reset")
    want(len(z) >= 3 and all(e.get("prog") == -1 for e in z), "after a GS Reset: programs %s" % [e.get("prog") for e in z])
    print("the channels: %d wrong" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
