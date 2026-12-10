#!/usr/bin/env python3
"""A piano's level and brightness by key and by velocity, as rendered.

    piano_dynamics.py [--program=0] [--bank=0] [--out=FILE.json] [--keys=72,91,96] [--set=Class.attr=value]

Each key (Goebl & Bresin's five -- C1, G2, C4, C5, G6 -- and the keys
between) at each velocity, one note a render: the peak (dB re full scale),
the K-weighted loudest 150 ms (sfx_levels' reading) and the spectral
centroid of the first 200 ms. Beside them, re velocity 127 at the same key:
the General MIDI law (40 log10(v / 127) dB) and the hammer-speed law (peak
amplitude linear in the final hammer velocity, Palmer & Brown 1991; MIDI
velocity = 52 + 25 log2(FHV), the Boesendorfer SE's map in Goebl & Bresin,
JASA 114 (4), 2003, note 11): 20 log10(2 ** ((v - 127) / 25)).
"""
import json
import math
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "examples"))
import numpy as np

KEYS = (24, 31, 36, 43, 48, 55, 60, 67, 72, 79, 84, 91, 96)
VELS = (1, 8, 16, 32, 48, 64, 80, 100, 127)
NAMES = "C C# D D# E F F# G G# A A# B".split()


def name(k):
    return "%s%d" % (NAMES[k % 12], k // 12 - 1)


def main(argv):
    prog, out, bank = 0, None, 0
    for a in argv:
        if a.startswith("--program="):
            prog = int(a.split("=")[1])
        elif a.startswith("--bank="):       # (the program's bank: CC0 before the program change)
            bank = int(a.split("=")[1])
        elif a.startswith("--out="):
            out = a.split("=", 1)[1]
        elif a.startswith("--keys="):       # (some of the keys: MIDI numbers; C4 is always among them)
            global KEYS
            KEYS = tuple(sorted(set(int(x) for x in a.split("=")[1].split(",")) | {60}))
        elif a.startswith("--set="):        # (a class attribute for the run: Class.name=python value)
            import tonelib as T
            k, v = a.split("=", 1)[1].split("=", 1)
            c, n = k.split(".")
            setattr(getattr(T, c), n, eval(v))
    os.environ.setdefault("TUNING_REFLECT", "0")
    os.environ.setdefault("TUNING_MASTER_DB", "-14")
    import mido
    import blockrender as B
    import sfx_levels as S
    rows = {}
    with tempfile.TemporaryDirectory() as d:
        for k in KEYS:
            for v in VELS:
                mid = os.path.join(d, "n.mid")
                S.note_mid(prog, k, v, mid)
                if bank:
                    mm = mido.MidiFile(mid)
                    for t in mm.tracks:
                        for i, msg in enumerate(t):
                            if msg.type == "program_change":
                                t.insert(i, mido.Message("control_change", channel=msg.channel, control=0,
                                                         value=bank, time=msg.time))
                                t[i + 1] = msg.copy(time=0)
                                break
                    mm.save(mid)
                L, R = B.render(mido.MidiFile(mid))[:2]
                x = [np.asarray(L, np.float64), np.asarray(R, np.float64)]
                m = 0.5 * (x[0] + x[1])
                pk = 20.0 * math.log10(max(1e-12, float(np.max(np.abs(m)))))
                kl = S.k_level(x, B.SR)
                i0 = int(np.argmax(np.abs(m) > 0.05 * np.max(np.abs(m))))
                seg = m[i0:i0 + int(0.2 * B.SR)] * np.hanning(min(len(m) - i0, int(0.2 * B.SR)))
                sp = np.abs(np.fft.rfft(seg)) ** 2
                fr = np.fft.rfftfreq(len(seg), 1.0 / B.SR)
                cen = float((sp * fr).sum() / max(1e-30, sp.sum()))
                rows["%d/%d" % (k, v)] = (pk, kl, cen)
                print("%-4s v%-3d peak %7.1f  K %7.1f  centroid %6.0f Hz" % (name(k), v, pk, kl, cen), flush=True)
    print()
    print("LEVEL re velocity 127 at the same key (K-weighted), dB; GM = 40 log10(v/127); SE = hammer-speed law")
    print("key  " + "".join("%7d" % v for v in VELS))
    print("GM   " + "".join("%7.1f" % (40.0 * math.log10(v / 127.0)) for v in VELS))
    print("SE   " + "".join("%7.1f" % (20.0 * math.log10(2.0 ** ((v - 127) / 25.0))) for v in VELS))
    for k in KEYS:
        top = rows["%d/127" % k][1]
        print("%-4s " % name(k) + "".join("%7.1f" % (rows["%d/%d" % (k, v)][1] - top) for v in VELS))
    print()
    print("LEVEL re C4 at the same velocity (K-weighted), dB")
    print("key  " + "".join("%7d" % v for v in VELS))
    for k in KEYS:
        print("%-4s " % name(k) + "".join("%7.1f" % (rows["%d/%d" % (k, v)][1] - rows["60/%d" % v][1]) for v in VELS))
    print()
    print("CENTROID re velocity 127 at the same key, octaves")
    for k in KEYS:
        top = rows["%d/127" % k][2]
        print("%-4s " % name(k) + "".join("%7.2f" % math.log2(rows["%d/%d" % (k, v)][2] / top) for v in VELS))
    if out:
        with open(out, "w") as fh:
            json.dump(rows, fh)


if __name__ == "__main__":
    main(sys.argv[1:])
