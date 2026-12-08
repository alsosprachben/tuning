#!/usr/bin/env python3
"""A TOUR OF THE GERMAN ORGAN (GM 19 bank 42, tonelib.GermanOrganProperties: Piteå's layout as a Töpfer
organ): every stop alone from its own keyboard -- a rising arpeggio and a held chord on a manual stop, a bass
figure on a Pedal stop -- then registrations: the Hauptwerk's Principal chorus, the Positiv's flutes and its
Cornet of single stops, the Cornett, the Schwellwerk's strings and its French voices with its tremulant, the
Cromorne with the Positiv's, the full Schwellwerk, the octave couplers, the full organ. One console: channel 0
the Hauptwerk, 1 the Positiv, 2 the Schwellwerk, 3 the Pedal (KEYBOARD_CC 110), the stop word on channel 0,
the Schwellwerk's box open. Writes the MIDI and a cue sheet.

    python3 examples/german_organ_tour.py OUT.mid
"""
import os
import sys

import mido

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tonelib as T  # noqa: E402

ORG = T.GermanOrganProperties
NAMES = [r[0] for r in ORG.stop_ranks]
LABELS = getattr(ORG, "stop_labels", {})
KEYBOARD_CC = 110
STEP = 3.6                          # seconds a stop
MANUAL = ((0.0, 60), (0.25, 64), (0.5, 67), (0.75, 72))      # the arpeggio, then...
CHORD = (60, 64, 67)                # ...the chord from 1.25 s to 3.1 s
PEDAL = ((0.0, 36), (0.45, 43), (0.9, 48), (1.4, 36))        # (the last held to 3.1 s)
HW, POS, SW, PED = 0, 1, 2, 3
# a cadence in C for the registrations: (start s, length s, keys) a hand
HANDS = ((0.0, 1.1, (60, 64, 67, 72)), (1.2, 1.1, (60, 65, 69, 72)), (2.4, 1.1, (59, 62, 67, 71)), (3.6, 2.2, (60, 64, 67, 72)))
LOW = ((0.0, 1.1, (48, 55)), (1.2, 1.1, (53, 57)), (2.4, 1.1, (43, 55)), (3.6, 2.2, (48, 55)))
FEET = ((0.0, 1.1, (36,)), (1.2, 1.1, (41,)), (2.4, 1.1, (43,)), (3.6, 2.2, (36,)))
TUNE = ((0.0, 0.55, (67,)), (0.6, 0.55, (69,)), (1.2, 0.55, (71,)), (1.8, 0.55, (72,)), (2.4, 0.55, (74,)), (3.0, 0.5, (71,)),
        (3.6, 2.2, (72,)))
TENOR = tuple((a, d, tuple(k - 12 for k in ks)) for a, d, ks in TUNE)
# the registrations: (name, its stops, what each keyboard plays)
PED_SOFT = ("subbass 16", "gedacktbass 8")
PED_CHORUS = ("subbass 16", "oktavbass 8", "pedal oktave 4")
REGISTRATIONS = (
    ("Hauptwerk Principal chorus: Principal 8, Oktave 4, Oktave 2, Mixtur IV; pedal Subbass, Oktavbass, Oktave 4",
     ("principal 8", "oktave 4", "oktave 2", "mixtur IV") + PED_CHORUS, {HW: HANDS + LOW, PED: FEET}),
    ("Positiv flutes: Lieblich Gedackt 8, Rohrflöte 4, Waldflöte 2",
     ("lieblich gedackt 8", "rohrflote 4", "waldflote 2"), {POS: TUNE}),
    ("Positiv Cornet of single stops (Gedackt 8, Rohrflöte 4, Quinte, Waldflöte 2, Terz) over the Schwellwerk's Bordun 8",
     ("lieblich gedackt 8", "rohrflote 4", "quinte 2-2/3", "waldflote 2", "terz 1-3/5", "bordun 8") + PED_SOFT,
     {POS: TUNE, SW: LOW, PED: FEET}),
    ("Positiv chorus: Gedackt 8, Principal 4, Waldflöte 2, Scharf III",
     ("lieblich gedackt 8", "principal 4", "waldflote 2", "scharf III"), {POS: HANDS + LOW}),
    ("Hauptwerk Cornett V over the Positiv's Gedackt 8 and Rohrflöte 4",
     ("cornett V", "lieblich gedackt 8", "rohrflote 4") + PED_SOFT, {HW: TUNE, POS: LOW, PED: FEET}),
    ("Schwellwerk strings: Gamba 8", ("gamba 8",), {SW: HANDS + LOW}),
    ("Schwellwerk strings: Gamba 8 + Voix céleste 8", ("gamba 8", "voix celeste 8"), {SW: HANDS + LOW}),
    ("Flûte harmonique 8 with the Schwellwerk's tremulant, over the Positiv's Gedackt",
     ("flute harmonique 8", "tremulant II", "lieblich gedackt 8") + PED_SOFT, {SW: TUNE, POS: LOW, PED: FEET}),
    ("Oboe 8 with the Schwellwerk's tremulant, over the Positiv's Gedackt",
     ("oboe 8", "bordun 8", "tremulant II", "lieblich gedackt 8") + PED_SOFT, {SW: TUNE, POS: LOW, PED: FEET}),
    ("Cromorne 8 with the Positiv's tremulant, over the Schwellwerk's Bordun and Flûte harmonique",
     ("cromorne 8", "tremulant", "bordun 8", "flute harmonique 8") + PED_SOFT, {POS: TENOR, SW: HANDS, PED: FEET}),
    ("Full Schwellwerk: Bordun 16, the 8s, Flûte octaviante 4, Piccolo 2, Mixtur V, Oboe, Trompette harmonique, Clairon",
     ("bordun 16", "bordun 8", "flute harmonique 8", "gamba 8", "flute octaviante 4", "piccolo 2", "mixtur V", "oboe 8",
      "trompette harmonique 8", "clairon 4"), {SW: HANDS + LOW}),
    ("The Hauptwerk's octave coupler: Principal 8 alone, then with its 4-foot coupler (next)",
     ("principal 8",), {HW: HANDS}),
    ("...Principal 8 + the Hauptwerk's 4-foot coupler", ("principal 8", "hw 4"), {HW: HANDS}),
    ("The Schwellwerk at 16 feet on the Hauptwerk: Principal 8 + Gamba, Flûte harmonique through the sub-octave coupler",
     ("principal 8", "gamba 8", "flute harmonique 8", "sw to hw 16"), {HW: HANDS}),
    ("Pedal reeds: Posaune 16, Trompete 8, Clairon 4 under the Hauptwerk's chorus with its Trompete",
     ("principal 8", "oktave 4", "oktave 2", "mixtur IV", "trompete 8", "posaune 16", "pedal trompete 8", "pedal clairon 4")
     + PED_CHORUS, {HW: HANDS + LOW, PED: FEET}),
    ("Full organ: every chorus and reed, the manuals coupled to the Hauptwerk and the Pedal",
     ("quintaton 16", "principal 8", "doppelflote 8", "oktave 4", "oktave 2", "mixtur IV", "trompete 8",
      "lieblich gedackt 8", "principal 4", "waldflote 2", "scharf III", "cromorne 8",
      "bordun 16", "bordun 8", "flute harmonique 8", "gamba 8", "flute octaviante 4", "piccolo 2", "mixtur V",
      "trompette harmonique 8", "clairon 4", "posaune 16", "pedal trompete 8", "pedal clairon 4",
      "pos to hw", "sw to hw", "hw to ped", "sw to ped") + PED_CHORUS, {HW: HANDS + LOW, PED: FEET}),
)


def word(*ns):
    return sum(1 << NAMES.index(n) for n in ns)


def kbd_of(name):
    d = ORG.rank_divisions[name]
    return next(k for k, (_n, ds) in enumerate(ORG.keyboards) if d in ds)


def main(out):
    ev, cues, t = [], [], 0.5
    for ch in range(4):
        ev += [(0.0, 0, mido.Message("control_change", channel=ch, control=0, value=42)),
               (0.0, 0, mido.Message("program_change", channel=ch, program=19)),
               (0.0, 1, mido.Message("control_change", channel=ch, control=KEYBOARD_CC, value=ch)),
               (0.0, 1, mido.Message("control_change", channel=ch, control=7, value=127))]      # (the box open)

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
            # (the tremulants and the couplers: in the registrations; the Cornett's Rohrflöte row: with its stop)
            continue
        k = kbd_of(r[0])
        draw(t - 0.2, word(r[0]))
        play(t, k, k == PED)
        cues.append((t, ORG.keyboards[k][0], LABELS.get(r[0], r[0])))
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
