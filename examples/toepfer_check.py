#!/usr/bin/env python3
"""TÖPFER'S TABLES, checked against themselves (examples/toepfer_tables.json).

A transcription is only as good as its check, and the modern Normalmensur is no check on this
book (Töpfer's own normal scale is about a semitone narrower). So each table is held to the
arithmetic it states: § 173's diameters to the ratio 1 : sqrt(8) an octave from c1 = 27 lines,
its circumference to pi times the diameter, its mouth to a quarter of the circumference, its
square side to the square of equal area. A figure that breaks its rule must be listed in the
table's "misprints" (read again on the page image and found printed so); any other is a
transcription error.

    python3 examples/toepfer_check.py        exit 1 if a figure is off and not a listed misprint
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def half_last_place(text):
    """Half a unit of the printed figure's last place, and a little: what rounding allows."""
    places = len(text.split(".")[1]) if "." in text else 0
    return 0.5 * 10 ** -places * 1.25 + 1e-9


def check_s173(t):
    wrong = []
    listed = {(m["semitones_from_c1"], m["column"]) for m in t["misprints"]}
    seen = set()
    for semis, note, circ, mouth, diam, square in t["rows"]:
        d = 27.0 * 8.0 ** (-semis / 48.0)
        for column, text, want in (("diameter", diam, d), ("circumference", circ, math.pi * d),
                                   ("mouth_width", mouth, math.pi * d / 4.0),
                                   ("square_side", square, d * math.sqrt(math.pi) / 2.0)):
            # (the book's own figures are rounded products of rounded figures: a unit of the last place)
            if abs(float(text) - want) > 2.0 * half_last_place(text) + 2e-4 * want:
                if (semis, column) in listed:
                    seen.add((semis, column))
                else:
                    wrong.append("§173 %s %s: %s, the table's rule gives %.5g" % (note, column, text, want))
    for m in listed - seen:
        wrong.append("§173 a listed misprint that is not one: %s" % (m,))
    if [r[0] for r in t["rows"]] != list(range(60, -49, -1)):
        wrong.append("§173: the rows are not every semitone from c6 down to the 32-foot C")
    return wrong


def check_s181(t):
    """Each printed width-to-height ratio is its fraction's: height = fraction x D, width = pi D / 4."""
    wrong = []
    for r in t["rules"]:
        for frac, ratio in zip(r.get("area_of_cross_section", []), r.get("width_to_height_printed", [])):
            if ratio is None:
                continue
            n, m = (float(x) for x in frac.split("/"))
            want, printed = (n / m) * 4.0 / math.pi, float(ratio.split(":")[1])
            if abs(want - printed) > 0.0011:
                wrong.append("§%d: %s of the cross-section is 1 : %.3f, printed %s" % (r["s"], frac, want, ratio))
    return wrong


def check_s186(t):
    """A quarter of the normal scale's diameter, to the tenth of a line the table prints."""
    wrong = []
    listed = {(m["octave"], m["note"]) for m in t["misprints"]}
    for octave, row in zip(t["octaves_from_c1"], t["heights"]):
        for k, text in enumerate(row):
            want = 27.0 * 8.0 ** (-(12 * octave + k) / 48.0) / 4.0
            if abs(float(text) - want) > 0.075 and (octave, t["notes"][k]) not in listed:
                wrong.append("§186 %s, octave %+d: %s, a quarter of the diameter is %.2f" % (t["notes"][k], octave, text, want))
    return wrong


def main():
    doc = json.load(open(os.path.join(HERE, "toepfer_tables.json"), encoding="utf-8"))
    wrong = check_s173(doc["s173"]) + check_s181(doc["s181_185"]) + check_s186(doc["s186"])
    print("§173: %d rows, %d misprints of the book's listed" % (len(doc["s173"]["rows"]), len(doc["s173"]["misprints"])))
    print("§§181-185: %d rules; §186: %d heights" % (len(doc["s181_185"]["rules"]), sum(len(r) for r in doc["s186"]["heights"])))
    for w in wrong:
        print("WRONG", w)
    print("%d wrong" % len(wrong))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
