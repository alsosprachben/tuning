#!/usr/bin/env python3
"""A piano's level by key and velocity through the LIVE engines (nvlive and
live.py), as piano_dynamics.py reads the file render's.

    piano_dynamics_live.py make PROGRAM OUT.mid      the notes: one a 3 s slot
    piano_dynamics_live.py read KEEPDIR              the two engines' tables

`make` writes the grid (KEYS x VELS, each key's notes in a row, 0.9 s held);
run it through examples/nvlive_check.py OUT.mid SECS --programs --keep=KEEPDIR
and `read` the kept py.npy / nv.npy: each note's peak in its slot, re the
key's velocity 127, beside General MIDI's law.
"""
import math
import sys

import numpy as np

KEYS = (24, 43, 60, 72, 84, 96)
VELS = (16, 32, 48, 64, 80, 100, 127)
SLOT = 3.0                      # (3 s a note: at 1.5 the last key's loudest rang into the next one's softest)
LEAD = 1.0
NAMES = "C C# D D# E F F# G G# A A# B".split()


def secs():
    return LEAD + SLOT * len(KEYS) * len(VELS) + 1.0


def make(prog, path):
    import mido
    m = mido.MidiFile(ticks_per_beat=480)
    t = mido.MidiTrack()
    m.tracks.append(t)
    t.append(mido.MetaMessage("set_tempo", tempo=500000, time=0))
    t.append(mido.Message("program_change", program=prog, time=0))
    tick = lambda s: int(round(s * 960))
    first = True
    for k in KEYS:
        for v in VELS:
            t.append(mido.Message("note_on", note=k, velocity=v, time=tick(LEAD if first else SLOT - 0.9)))
            t.append(mido.Message("note_off", note=k, time=tick(0.9)))
            first = False
    m.save(path)
    print("%s: %.1f s" % (path, secs()))


def read(d):
    for eng in ("py", "nv"):
        x = np.load("%s/%s.npy" % (d, eng))
        x = x.reshape(len(x), -1).mean(1)
        sr = 48000.0                    # (nvlive_check's rate)
        print("%s (%d frames, %.0f a second): peak re the key's velocity 127, dB" % (eng, len(x), sr))
        print("key  " + "".join("%7d" % v for v in VELS))
        print("GM   " + "".join("%7.1f" % (40.0 * math.log10(v / 127.0)) for v in VELS))
        rows = {}
        for i, k in enumerate(KEYS):
            pk = []
            for j, v in enumerate(VELS):
                a = int((LEAD + SLOT * (i * len(VELS) + j)) * sr)
                seg = np.abs(x[a:a + int(0.9 * sr)])
                pk.append(20.0 * math.log10(max(1e-12, float(seg.max()))))
            rows[k] = pk
            print("%-4s " % ("%s%d" % (NAMES[k % 12], k // 12 - 1)) + "".join("%7.1f" % (p - pk[-1]) for p in pk))
        print("re C4 at the same velocity:")
        for k in KEYS:
            print("%-4s " % ("%s%d" % (NAMES[k % 12], k // 12 - 1)) + "".join("%7.1f" % (a - b) for a, b in zip(rows[k], rows[60])))


if __name__ == "__main__":
    if sys.argv[1] == "make":
        make(int(sys.argv[2]), sys.argv[3])
    else:
        read(sys.argv[2])
