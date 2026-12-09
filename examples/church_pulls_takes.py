#!/usr/bin/env python3
"""THE CHURCH ORGAN'S PULLS, for the ear (GM 19 and its variations: Audsley's organ from one keyboard,
tonelib.ChurchOrganProperties): each program in turn on a channel of its own -- a rising arpeggio, a held
chord, a cadence with a bass -- as a plain file selects it (bank select, program change, nothing else).
Writes the MIDI and a cue sheet.

    python3 examples/church_pulls_takes.py OUT.mid
"""
import os
import sys

import mido

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import patch_map as P  # noqa: E402

PULLS = ((19, 0), (19, 8), (19, 16), (19, 24), (19, 32), (19, 33))
STEP = 11.0
# (start s, length s, keys)
PHRASE = ((0.0, 0.3, (60,)), (0.3, 0.3, (64,)), (0.6, 0.3, (67,)), (0.9, 0.5, (72,)),
          (1.6, 2.2, (60, 64, 67, 72)),
          (4.2, 1.2, (41, 57, 60, 65)), (5.4, 1.2, (43, 55, 59, 62, 67)), (6.6, 2.8, (36, 55, 60, 64, 72)))


def stops(prog, bank):
    k = P.variation_class(prog, bank) if bank else P.property_class_for_note(prog, 60)
    k = k if isinstance(k, type) else k(60)
    names = [r[0] for r in k.stop_ranks]
    return [n for i, n in enumerate(names) if (k.default_stops >> i) & 1]


def main(out):
    ev, cues = [], []
    for ch, (prog, bank) in enumerate(PULLS):
        t = 0.5 + ch * STEP
        ev += [(0.0, 0, mido.Message("control_change", channel=ch, control=0, value=bank)),
               (0.0, 1, mido.Message("program_change", channel=ch, program=prog))]
        for dt, dur, ks in PHRASE:
            for n in ks:
                ev.append((t + dt, 2, mido.Message("note_on", channel=ch, note=n, velocity=100)))
                ev.append((t + dt + dur, 3, mido.Message("note_off", channel=ch, note=n, velocity=0)))
        cues.append((t, P.VARIATION_NAMES.get((prog, bank), "Church Organ"), stops(prog, bank)))
    ev.sort(key=lambda e: (e[0], e[1]))
    m = mido.MidiFile(type=1, ticks_per_beat=480)
    tr = mido.MidiTrack()
    m.tracks.append(tr)
    tr.append(mido.MetaMessage("set_tempo", tempo=500000, time=0))
    now = 0
    for at, _, msg in ev:
        tk = int(round(at * 960))
        msg.time = tk - now
        now = tk
        tr.append(msg)
    m.save(out)
    with open(os.path.splitext(out)[0] + ".cues.txt", "w") as f:
        for t, nm, st in cues:
            f.write("%d:%02d  %-14s %s\n" % (t // 60, int(t) % 60, nm, ", ".join(st)))
    print(open(os.path.splitext(out)[0] + ".cues.txt").read())


if __name__ == "__main__":
    main(sys.argv[1])
