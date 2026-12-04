#!/usr/bin/env python3
"""A TOUR OF AUDSLEY'S ORGAN (GM 19 bank 40, tonelib.AudsleyOrganProperties):
every stop alone, in his order, from its own keyboard -- a rising arpeggio and
a held chord on a manual stop, a bass figure on a Pedal stop -- then his three
Tremolants, each on a stop of its subdivision, and his three boxes, each
closing and opening on a held chord. One console: channel 0 the First Organ,
1 the Second, 2 the Third, 3 the Pedal (KEYBOARD_CC 110), the stop word on
channel 0. Writes the MIDI and a cue sheet (each stop's start, seconds).

    python3 examples/audsley_tour.py OUT.mid
"""
import os
import sys

import mido

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tonelib as T  # noqa: E402

ORG = T.AudsleyOrganProperties
NAMES = [r[0] for r in ORG.stop_ranks]
KEYBOARD_CC = 110
STEP = 3.6                          # seconds a stop
MANUAL = ((0.0, 60), (0.25, 64), (0.5, 67), (0.75, 72))      # the arpeggio, then...
CHORD = (60, 64, 67)                # ...the chord from 1.25 s to 3.1 s
PEDAL = ((0.0, 36), (0.45, 43), (0.9, 48), (1.4, 36))        # (the last held to 3.1 s)


def word(*ns):
    return sum(1 << NAMES.index(n) for n in ns)


def kbd_of(name):
    d = ORG.rank_divisions[name]
    return next(k for k, (_n, ds) in enumerate(ORG.keyboards) if d in ds)


def main(out):
    ev, cues, t = [], [], 0.5
    for ch in range(4):
        ev += [(0.0, 0, mido.Message("control_change", channel=ch, control=0, value=40)),
               (0.0, 0, mido.Message("program_change", channel=ch, program=19)),
               (0.0, 1, mido.Message("control_change", channel=ch, control=KEYBOARD_CC, value=ch))]
    for cc in ORG.swell_box_ccs:
        ev.append((0.0, 1, mido.Message("control_change", channel=0, control=cc, value=127)))

    def draw(at, w):
        for i, cc in enumerate(ORG.stop_word_ccs):
            ev.append((at, 1, mido.Message("control_change", channel=0, control=cc, value=(w >> (7 * i)) & 0x7F)))

    def play(at, ch, pedal):
        if pedal:
            for k, (dt, n) in enumerate(PEDAL):
                end = at + (3.1 if k == len(PEDAL) - 1 else PEDAL[k + 1][0] - 0.03)
                ev.append((at + dt, 2, mido.Message("note_on", channel=ch, note=n, velocity=100)))
                ev.append((end, 3, mido.Message("note_off", channel=ch, note=n, velocity=0)))
            return
        for dt, n in MANUAL:
            ev.append((at + dt, 2, mido.Message("note_on", channel=ch, note=n, velocity=100)))
            ev.append((at + dt + 0.22, 3, mido.Message("note_off", channel=ch, note=n, velocity=0)))
        for n in CHORD:
            ev.append((at + 1.25, 2, mido.Message("note_on", channel=ch, note=n, velocity=100)))
            ev.append((at + 3.1, 3, mido.Message("note_off", channel=ch, note=n, velocity=0)))

    labels = getattr(ORG, "stop_labels", {})
    for r in ORG.stop_ranks:
        if r[1] is None:                    # (the Tremolants and the couplers: after)
            continue
        k = kbd_of(r[0])
        draw(t - 0.2, word(r[0]))
        play(t, k, k == 3)
        cues.append((t, ORG.keyboards[k][0], labels.get(r[0], r[0])))
        t += STEP
    # THE TREMOLANTS, each with a stop of its subdivision: the stop alone, then with it
    for trem, stop in (("tremulant", "vox humana 8"), ("tremulant II", "orchestral oboe 8"),
                       ("tremulant III", "corno di bassetto 8")):
        k = kbd_of(stop)
        for w, what in ((word(stop), labels.get(stop, stop)),
                        (word(stop, trem), "%s + %s" % (labels.get(stop, stop), labels.get(trem, trem)))):
            draw(t - 0.2, w)
            play(t, k, False)
            cues.append((t, ORG.keyboards[k][0], what))
            t += STEP
    # THE BOXES: a chord held 6 s on a stop in each, its pedal closing over 2 s and opening again
    for box, cc, stop in ((1, 7, "major flute 8"), (2, 11, "geigenprincipal 8"), (3, 3, "minor principal 8")):
        k = kbd_of(stop)
        draw(t - 0.2, word(stop))
        for n in CHORD:
            ev.append((t, 2, mido.Message("note_on", channel=k, note=n, velocity=100)))
            ev.append((t + 6.0, 3, mido.Message("note_off", channel=k, note=n, velocity=0)))
        for i in range(17):
            v = int(round(127 * abs(1 - i / 8)))
            ev.append((t + 1.0 + 0.25 * i, 1, mido.Message("control_change", channel=0, control=cc, value=v)))
        cues.append((t, ORG.keyboards[k][0], "box %d (CC%d) closing and opening: %s" % (box, cc, labels.get(stop, stop))))
        t += 7.0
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
        for at, kb, what in cues:
            f.write("%d:%04.1f  %-13s %s\n" % (at // 60, at % 60, kb, what))
    print("wrote %s (%.0f s, %d cues)" % (out, t, len(cues)))


if __name__ == "__main__":
    main(sys.argv[1])
