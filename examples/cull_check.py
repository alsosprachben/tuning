#!/usr/bin/env python3
"""SILENT PARTIALS DROPPED (slab.cpp's moog_cull -- the Setup card's THIS DEVICE): a synth note's
slots that the panel gives no weight (an oscillator at level 0, a harmonic its wave lacks, one past
the top) freed as the note is stamped. The sound must not change by a sample.

    python3 examples/cull_check.py EXPORT.nvx OUTDIR

For each synth patch below, a phrase (chords, a held note, legato steps) rendered by nvlive --test
on the processor, --cull=0 and --cull=1: the two WAVs the same bytes, and with culling on at least
some partials dropped where the patch has silent oscillators. Exit 1 if anything is off.
"""
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# (program, bank (variation), name, silent oscillators expected)
PATCHES = [(80, 9, "Sine Lead", True), (80, 8, "Sine Wave", True), (80, 0, "Lead 1 (square)", None),
           (81, 0, "Lead 2 (sawtooth)", None), (38, 0, "Synth Bass 1", None), (62, 0, "Synth Brass 1", None),
           (87, 0, "Lead 8 (bass+lead)", None), (90, 0, "Pad 3 (polysynth)", None)]


def vlq(n):
    b = [n & 0x7F]
    n >>= 7
    while n:
        b.insert(0, (n & 0x7F) | 0x80)
        n >>= 7
    return bytes(b)


def phrase(path, prog, bank):
    ev = vlq(0) + bytes([0xB0, 0, bank]) + vlq(0) + bytes([0xB0, 32, 0]) + vlq(0) + bytes([0xC0, prog])
    seq = [(240, [60, 64, 67], 100, 720), (0, [72], 90, 1440), (240, [55], 110, 240), (0, [57], 80, 240),
           (0, [59], 70, 480), (240, [48, 55, 64, 71], 120, 960)]
    for gap, notes, vel, dur in seq:
        ev += vlq(gap) + bytes([0x90, notes[0], vel])
        for n in notes[1:]:
            ev += vlq(0) + bytes([0x90, n, vel])
        ev += vlq(dur) + bytes([0x80, notes[0], 0])
        for n in notes[1:]:
            ev += vlq(0) + bytes([0x80, n, 0])
    ev += vlq(1920) + bytes([0xFF, 0x2F, 0])
    with open(path, "wb") as f:
        f.write(b"MThd" + struct.pack(">IHHH", 6, 0, 1, 480) + b"MTrk" + struct.pack(">I", len(ev)) + ev)


def render(nvx, mid, wav, cull):
    log = wav[:-4] + ".log"
    with open(log, "w") as f:
        rc = subprocess.run([os.path.join(HERE, "nvlive"), nvx, "--test", mid, wav, "--programs", "--cpu", "--no-register",
                             "--cull=%d" % cull, "--seconds=9"], stdout=f, stderr=f, timeout=600).returncode
    text = open(log, errors="replace").read()
    dropped = 0
    for ln in text.split("\n"):
        if ln.endswith("silent partials dropped"):
            dropped = int(ln.split()[1])
    return rc, dropped


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        print(__doc__)
        return 2
    nvx, out = args
    os.makedirs(out, exist_ok=True)
    bad = []
    for prog, bank, name, silent in PATCHES:
        mid = os.path.join(out, "p%d_%d.mid" % (prog, bank))
        phrase(mid, prog, bank)
        w0, w1 = mid[:-4] + "_keep.wav", mid[:-4] + "_drop.wav"
        r0, d0 = render(nvx, mid, w0, 0)
        r1, d1 = render(nvx, mid, w1, 1)
        same = r0 == 0 and r1 == 0 and open(w0, "rb").read() == open(w1, "rb").read()
        ok = same and d0 == 0 and (d1 > 0 if silent else True)
        print("  %-5s %-20s the same samples: %s; partials dropped %d (kept: %d)" % ("ok" if ok else "WRONG", name, same, d1, d0))
        if not ok:
            bad.append(name)
        for w in (w0, w1):
            if os.path.exists(w):
                os.remove(w)
    print("silent partials dropped: %d wrong" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
