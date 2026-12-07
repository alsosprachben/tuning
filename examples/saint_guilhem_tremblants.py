#!/usr/bin/env python3
"""THE FRENCH ORGAN'S TWO TREMBLANTS, for the ear (tonelib.SaintGuilhemOrganProperties; wind.Wind's flap and
valve): the Voix humaine with Bourdon and Flûte without and with the tremblant doux, the Bourdon alone with it
(one stop: its gentlest), the Fond d'orgue with it (more wind drawn: deeper), the Voix humaine with the
tremblant fort as Dom Bédos allows it ("plusieurs bons Organistes touchent la Voix-humaine avec le
Tremblant-fort, & y joignent le Nafard avec le Bourdon & le Prestant"), then the Grand jeu without and with
the fort (which "les plus habiles" never draw there). The tour's console and cadence (saint_guilhem_tour). Writes the MIDI and a cue sheet.

    python3 examples/saint_guilhem_tremblants.py OUT.mid        (render with the tuner bedos~415)
"""
import os
import sys

import mido

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import saint_guilhem_tour as TOUR  # noqa: E402

ORG, GO, PED = TOUR.ORG, TOUR.GO, TOUR.PED
VH = ("voix humaine 8", "bourdon 8", "flute 8")
FOND, GJ = TOUR.REGISTRATIONS[0][1], TOUR.REGISTRATIONS[3][1]
CUES = (
    ("Voix humaine, Bourdon, Flûte", VH, {GO: TOUR.HANDS}),
    ("the same + tremblant doux", VH + ("tremulant",), {GO: TOUR.HANDS}),
    ("Bourdon 8 alone, a melody + tremblant doux", ("bourdon 8", "tremulant"), {GO: TOUR.TUNE}),
    ("Fond d'orgue + tremblant doux", FOND + ("tremulant",), {GO: TOUR.HANDS, PED: TOUR.FEET}),
    ("Voix humaine, Bourdon, Prestant, Nazard + tremblant fort (his resort where the doux is poor)",
     ("voix humaine 8", "bourdon 8", "prestant 4", "nazard 2-2/3", "tremulant fort"), {GO: TOUR.HANDS}),
    ("Grand jeu", GJ, {GO: TOUR.HANDS + TOUR.LOW}),
    ("Grand jeu + tremblant fort", GJ + ("tremulant fort",), {GO: TOUR.HANDS + TOUR.LOW}),
)


def main(out):
    ev, t = [], 0.5
    for ch in range(4):
        ev += [(0.0, 0, mido.Message("control_change", channel=ch, control=0, value=41)),
               (0.0, 0, mido.Message("program_change", channel=ch, program=19)),
               (0.0, 1, mido.Message("control_change", channel=ch, control=TOUR.KEYBOARD_CC, value=ch))]
    cues = []
    for name, stops, parts in CUES:
        w = TOUR.word(*stops)
        for i, cc in enumerate(ORG.stop_word_ccs):
            ev.append((t - 0.2, 1, mido.Message("control_change", channel=0, control=cc, value=(w >> (7 * i)) & 0x7F)))
        for ch, part in parts.items():
            for dt, dur, ks in part:
                for n in ks:
                    ev.append((t + dt, 2, mido.Message("note_on", channel=ch, note=n, velocity=100)))
                    ev.append((t + dt + dur, 3, mido.Message("note_off", channel=ch, note=n, velocity=0)))
        cues.append((t, name))
        t += 6.6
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
        for at, what in cues:
            f.write("%d:%04.1f  %s\n" % (at // 60, at % 60, what))
    print("wrote %s (%.0f s, %d cues)" % (out, t, len(cues)))


if __name__ == "__main__":
    main(sys.argv[1])
