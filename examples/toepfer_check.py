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


def main():
    doc = json.load(open(os.path.join(HERE, "toepfer_tables.json"), encoding="utf-8"))
    wrong = check_s173(doc["s173"])
    print("§173: %d rows, %d misprints of the book's listed" % (len(doc["s173"]["rows"]), len(doc["s173"]["misprints"])))
    for w in wrong:
        print("WRONG", w)
    print("%d wrong" % len(wrong))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
