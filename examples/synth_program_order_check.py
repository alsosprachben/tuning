#!/usr/bin/env python3
"""A SYNTH PROGRAM SOUNDS THE SAME WHATEVER WAS PLAYED BEFORE IT (live's knob
rows, slab.cpp's swap / live._swap_patch): a part's knob row -- the cutoff,
the resonance, the contour's amount, the two sustains its notes read each
block -- is made at its first synth note and belongs to the part, so a
program change has to put the new voice's panel in it. It did so only where
the player had turned a knob: with none turned, every synth program after a
part's first played through the first one's knobs. Ben, 2026-12-02, after an
hour's playing through the programs: "Synth Drum ... at the bottom of the
sweep, the note holds for a number of seconds, then fades" -- an earlier
synth's sustain level under a voice whose own is nothing.

    python3 examples/synth_program_order_check.py EXPORT.nvx OUTDIR [--nvlive=PATH]

For each pair A -> B: B's phrase (two taps and a held key) played on a part
that had program B from the start, and the same phrase, at the same time,
on a part that played A first and was then changed to B (nvlive --test
--programs, on the CPU: no device). The two phrases' levels, a quarter second
at a time, must agree within TOL dB wherever either is above FLOOR (a synth's
noise and free-running LFOs differ a little run to run; a wrong sustain or
cutoff differs by tens of dB). Exit 1 if any pair is off. --nvlive: another
tree's nvlive (the engine before a fix: the check must fail there).
"""
import os
import struct
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T0, SPAN = 12.0, 9.0            # the phrase's start (A's notes have rung out by then) and its length, s
TOL, FLOOR = 2.0, -60.0         # dB; dB re the phrase's own peak
# (38 Synth Bass 1, 62 Synth Brass 1, 81 Lead 2 (sawtooth), 90 Pad 3 (polysynth), 118 Synth Drum; 0 the grand, no synth)
PAIRS = [(38, 118), (90, 118), (81, 118), (0, 118), (118, 38), (118, 90), (38, 81), (90, 62), (81, 90)]


def vlq(n):
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    return bytes(reversed(out))


def smf(events, path, tpq=480, tempo=500000):
    trk = b"\x00\xff\x51\x03" + tempo.to_bytes(3, "big")
    last = 0
    for t, _, msg in sorted((t, i, m) for i, (t, m) in enumerate(events)):
        tick = int(round(t * 1e6 / tempo * tpq))
        trk += vlq(tick - last) + msg
        last = tick
    trk += b"\x00\xff\x2f\x00"
    with open(path, "wb") as f:
        f.write(b"MThd" + struct.pack(">IHHH", 6, 0, 1, tpq) + b"MTrk" + struct.pack(">I", len(trk)) + trk)


def phrase():
    """B's phrase from T0: two taps and a held key"""
    ev = []
    for dt, key, hold in ((0.0, 48, 0.12), (1.5, 60, 0.12), (3.0, 64, 1.5)):
        ev += [(T0 + dt, bytes([0x90, key, 100])), (T0 + dt + hold, bytes([0x80, key, 0]))]
    return ev


def midi(path, b, a=None):
    """program b from the start -- or program a first, three short notes on it, then b"""
    if a is None:
        ev = [(0.1, bytes([0xC0, b]))]
    else:
        ev = [(0.1, bytes([0xC0, a]))]
        for dt, key in ((1.0, 48), (1.4, 60), (1.8, 67)):
            ev += [(dt, bytes([0x90, key, 100])), (dt + 0.3, bytes([0x80, key, 0]))]
        ev.append((4.0, bytes([0xC0, b])))
    smf(ev + phrase(), path)


def read(path):
    with open(path, "rb") as f:
        b = f.read()
    i = b.find(b"fmt ")
    fmt, ch, sr = struct.unpack_from("<HHI", b, i + 8)
    j = b.find(b"data")
    n = struct.unpack_from("<I", b, j + 4)[0]
    a = np.frombuffer(b[j + 8:j + 8 + n], dtype="<f4" if fmt == 3 else "<i2").astype(np.float64)
    return a.reshape(-1, ch).mean(axis=1), sr


def levels(path):
    """the phrase's level each quarter second, dB re 1"""
    m, sr = read(path)
    step = sr // 4
    out = []
    for i in range(int(T0 * sr), int((T0 + SPAN) * sr) - step + 1, step):
        seg = m[i:i + step]
        r = float(np.sqrt((seg ** 2).mean())) if len(seg) == step else 0.0
        out.append(20.0 * np.log10(r) if r > 0.0 else -300.0)
    return np.array(out)


def render(nvlive, nvx, mid, wav, log):
    with open(log, "w") as f:
        rc = subprocess.run([nvlive, nvx, "--test", mid, wav, "--programs", "--cpu", "--seconds=%g" % (T0 + SPAN + 0.5)],
                            stdout=f, stderr=f, timeout=600).returncode
    return rc


def main(argv):
    opt = dict(a[2:].split("=", 1) for a in argv[1:] if a.startswith("--") and "=" in a)
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        print(__doc__)
        return 2
    nvx, out = args
    nvlive = opt.get("nvlive", os.path.join(HERE, "nvlive"))
    os.makedirs(out, exist_ok=True)
    alone = {}
    bad = 0
    for a, b in PAIRS:
        if b not in alone:
            mid, wav = os.path.join(out, "p%03d.mid" % b), os.path.join(out, "p%03d.wav" % b)
            midi(mid, b)
            rc = render(nvlive, nvx, mid, wav, wav[:-4] + ".log")
            alone[b] = levels(wav) if rc == 0 and os.path.exists(wav) else None
        mid, wav = os.path.join(out, "p%03d_then_p%03d.mid" % (a, b)), os.path.join(out, "p%03d_then_p%03d.wav" % (a, b))
        midi(mid, b, a)
        rc = render(nvlive, nvx, mid, wav, wav[:-4] + ".log")
        if rc != 0 or alone[b] is None or not os.path.exists(wav):
            bad += 1
            print("%3d then %3d: not rendered (rc %d)" % (a, b, rc))
            continue
        la, lb = alone[b], levels(wav)
        pk = float(la.max())
        heard = (la > pk + FLOOR) | (lb > pk + FLOOR)
        d = np.where(heard, np.abs(lb - la), 0.0)
        worst = int(d.argmax())
        ok = bool(pk > -200.0 and d.max() <= TOL)
        bad += not ok
        print("%3d then %3d: %s (alone it peaks at %.1f dB; the two differ by at most %.1f dB, at %.2f s into the phrase: "
              "%.1f dB alone, %.1f after)" % (a, b, "the same" if ok else "DIFFERS", pk, d.max(), worst * 0.25, la[worst], lb[worst]))
    print("a synth program after another: %d of %d pair(s) differ" % (bad, len(PAIRS)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
