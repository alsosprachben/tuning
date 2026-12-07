#!/usr/bin/env python3
"""A TOUR OF THE FRENCH ORGAN (GM 19 bank 41, tonelib.SaintGuilhemOrganProperties: Saint-Guilhem as a Dom
Bédos organ): every stop alone from its own keyboard -- a rising arpeggio and a held chord on a manual stop,
a bass figure on a Pédale stop -- the Voix humaine with the tremblant doux as he registers it, then his
registrations (L'art du facteur d'orgues, Part 3 ch. 4): the Fond d'orgue, the Jeu de tierce, the Plein-jeu,
the Grand jeu, a Cromorne en taille, a Trio. One console: channel 0 the Grand-orgue, 1 the Positif, 2 the
Récit, 3 the Pédale (KEYBOARD_CC 110), the stop word on channel 0. Writes the MIDI and a cue sheet.

    python3 examples/saint_guilhem_tour.py OUT.mid        (render with the tuner bedos: A = 415)
"""
import os
import sys

import mido

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tonelib as T  # noqa: E402

ORG = T.SaintGuilhemOrganProperties
NAMES = [r[0] for r in ORG.stop_ranks]
LABELS = getattr(ORG, "stop_labels", {})
KEYBOARD_CC = 110
STEP = 3.6                          # seconds a stop
MANUAL = ((0.0, 60), (0.25, 64), (0.5, 67), (0.75, 72))      # the arpeggio, then...
CHORD = (60, 64, 67)                # ...the chord from 1.25 s to 3.1 s
PEDAL = ((0.0, 36), (0.45, 43), (0.9, 48), (1.4, 36))        # (the last held to 3.1 s)
GO, POS, REC, PED = 0, 1, 2, 3
# a cadence in C for the registrations: (start s, length s, keys) a hand
HANDS = ((0.0, 1.1, (60, 64, 67, 72)), (1.2, 1.1, (60, 65, 69, 72)), (2.4, 1.1, (59, 62, 67, 71)), (3.6, 2.2, (60, 64, 67, 72)))
LOW = ((0.0, 1.1, (48, 55)), (1.2, 1.1, (53, 57)), (2.4, 1.1, (43, 55)), (3.6, 2.2, (48, 55)))
FEET = ((0.0, 1.1, (36,)), (1.2, 1.1, (41,)), (2.4, 1.1, (43,)), (3.6, 2.2, (36,)))
TUNE = ((0.0, 0.55, (67,)), (0.6, 0.55, (69,)), (1.2, 0.55, (71,)), (1.8, 0.55, (72,)), (2.4, 0.55, (74,)), (3.0, 0.5, (71,)),
        (3.6, 2.2, (72,)))
TENOR = tuple((a, d, tuple(k - 12 for k in ks)) for a, d, ks in TUNE)
# his registrations: (name, its stops, what each keyboard plays)
REGISTRATIONS = (
    ("Fond d'orgue: Montre, Bourdons, Flûte, Prestants, the Positif coupled; pedal Flûte",
     ("montre 8", "bourdon 8", "flute 8", "prestant 4", "positif bourdon 8", "positif prestant 4", "positif to grand-orgue",
      "pedale flute 8"), {GO: HANDS, PED: FEET}),
    ("Jeu de tierce du Positif: Bourdon, Prestant, Nazard, Doublette, Tierce",
     ("positif bourdon 8", "positif prestant 4", "positif nazard 2-2/3", "positif doublette 2", "positif tierce 1-3/5"),
     {POS: TUNE}),
    ("Plein-jeu: Montre, Bourdons, Prestants, Doublettes, Fourniture, Cymbale, Plein-jeu, coupled; pedal Trompette",
     ("montre 8", "bourdon 8", "prestant 4", "doublette 2", "fourniture III", "cymbale IV", "positif bourdon 8",
      "positif prestant 4", "positif doublette 2", "plein-jeu IV", "positif to grand-orgue", "pedale trompette 8"),
     {GO: HANDS + LOW, PED: FEET}),
    ("Grand jeu: Grand Cornet, Prestant, Trompette, Clairon; Positif Prestant, Trompette, Cromorne, coupled",
     ("grand cornet V", "prestant 4", "trompette 8", "clairon 4", "positif prestant 4", "positif trompette 8",
      "positif cromorne 8", "positif to grand-orgue"), {GO: HANDS + LOW}),
    ("Cromorne en taille: Positif Cromorne + Prestant in the tenor, over the Grand-orgue's Bourdon and Flûte; pedal Flûte",
     ("bourdon 8", "flute 8", "positif cromorne 8", "positif prestant 4", "pedale flute 8"), {GO: HANDS, POS: TENOR, PED: FEET}),
    ("Trio: Cornet de Récit / Positif Cromorne + Prestant / pedal Flûte",
     ("recit cornet V", "positif cromorne 8", "positif prestant 4", "pedale flute 8"), {REC: TUNE, POS: LOW, PED: FEET}),
)


def word(*ns):
    return sum(1 << NAMES.index(n) for n in ns)


def kbd_of(name):
    d = ORG.rank_divisions[name]
    return next(k for k, (_n, ds) in enumerate(ORG.keyboards) if d in ds)


def main(out):
    ev, cues, t = [], [], 0.5
    for ch in range(4):
        ev += [(0.0, 0, mido.Message("control_change", channel=ch, control=0, value=41)),
               (0.0, 0, mido.Message("program_change", channel=ch, program=19)),
               (0.0, 1, mido.Message("control_change", channel=ch, control=KEYBOARD_CC, value=ch))]

    def draw(at, w):
        for i, cc in enumerate(ORG.stop_word_ccs):
            ev.append((at, 1, mido.Message("control_change", channel=0, control=cc, value=(w >> (7 * i)) & 0x7F)))

    def notes(at, ch, part):
        for dt, dur, ks in part:
            for n in ks:
                ev.append((at + dt, 2, mido.Message("note_on", channel=ch, note=n, velocity=100)))
                ev.append((at + dt + dur, 3, mido.Message("note_off", channel=ch, note=n, velocity=0)))

    def play(at, ch, pedal):
        if pedal:
            notes(at, ch, tuple((dt, (3.1 if k == len(PEDAL) - 1 else PEDAL[k + 1][0] - 0.03) - dt, (n,))
                                for k, (dt, n) in enumerate(PEDAL)))
            return
        notes(at, ch, tuple((dt, 0.22, (n,)) for dt, n in MANUAL) + ((1.25, 1.85, CHORD),))

    for r in ORG.stop_ranks:
        if r[1] is None or any(r[0] in m for m in getattr(ORG, 'stop_brings', {}).values()):
            # (the tremblants and the couplers: in the registrations; a Cornet's Bourdon row: with its stop)
            continue
        k = kbd_of(r[0])
        draw(t - 0.2, word(r[0]))
        play(t, k, k == PED)
        cues.append((t, ORG.keyboards[k][0], LABELS.get(r[0], r[0])))
        t += STEP
    # THE VOIX HUMAINE as he registers it (Bourdon, Flûte, Voix humaine): without, then with the tremblant doux
    for more, what in (((), "voix humaine 8 + bourdon 8 + flûte 8"), (("tremulant",), "the same + tremblant doux")):
        draw(t - 0.2, word("voix humaine 8", "bourdon 8", "flute 8", *more))
        play(t, GO, False)
        cues.append((t, ORG.keyboards[GO][0], what))
        t += STEP
    for name, stops, parts in REGISTRATIONS:
        draw(t - 0.2, word(*stops))
        for ch, part in parts.items():
            notes(t, ch, part)
        cues.append((t, "", name))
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
        for at, kb, what in cues:
            f.write("%d:%04.1f  %-12s %s\n" % (at // 60, at % 60, kb, what))
    print("wrote %s (%.0f s, %d cues)" % (out, t, len(cues)))


if __name__ == "__main__":
    main(sys.argv[1])
