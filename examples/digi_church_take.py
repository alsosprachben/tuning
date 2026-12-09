#!/usr/bin/env python3
"""A LISTENING TAKE for Digi Church (GS 16.29): one phrase on each of the D-50 organ (16.25), the
JX-8P organ (16.30), Digi Church (16.29: the synth fitted to an organ pipe) and the pipe it was
fitted to (19.43) -- a line up the keyboard, then a held chord.
    python3 examples/digi_church_take.py OUT.mid       (render: python3 blockrender.py OUT.mid OUT.wav hybrid440)
"""
import sys

import mido

TONES = ((16, 25), (16, 30), (16, 29), (19, 43))
LINE = (36, 43, 48, 55, 60, 64, 67, 72, 76, 79, 84)
CHORD = (48, 55, 60, 64, 67, 72)


def main(argv):
    m = mido.MidiFile(ticks_per_beat=480)
    t = mido.MidiTrack()
    m.tracks.append(t)
    t.append(mido.MetaMessage("set_tempo", tempo=600000, time=0))
    gap = 480
    for prog, bank in TONES:
        t.append(mido.Message("control_change", control=0, value=bank, time=gap))
        t.append(mido.Message("control_change", control=32, value=0, time=0))
        t.append(mido.Message("program_change", program=prog, time=0))
        gap = 240
        for n in LINE:
            t.append(mido.Message("note_on", note=n, velocity=96, time=gap))
            t.append(mido.Message("note_off", note=n, velocity=0, time=440))
            gap = 40
        for i, n in enumerate(CHORD):
            t.append(mido.Message("note_on", note=n, velocity=96, time=gap if i == 0 else 0))
        for i, n in enumerate(CHORD):
            t.append(mido.Message("note_off", note=n, velocity=0, time=2880 if i == 0 else 0))
        gap = 1440
    t.append(mido.MetaMessage("end_of_track", time=960))
    m.save(argv[1])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
