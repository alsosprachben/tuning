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


def check_s211(t):
    """Halving at the fourth octave (§ 210) from c1 = 0.5668 lines (§ 209), to the printed hundredth."""
    wrong = []
    listed = {(m["octave"], m["note"]) for m in t["misprints"]}
    for octave, row in zip(t["octaves_from_c1"], t["distances"]):
        for k, text in enumerate(row):
            want = 0.5668 * 2.0 ** (-(12 * octave + k) / 48.0)
            if abs(float(text) - want) > 0.0105 and (octave, t["notes"][k]) not in listed:
                wrong.append("§211 %s, octave %+d: %s, the rule gives %.3f" % (t["notes"][k], octave, text, want))
    return wrong


def check_s303(t):
    """Geometric from 24.93 lines (32-foot C) to 2.66 (c5), eight octaves of six whole tones."""
    wrong = []
    step = (2.66 / 24.93) ** (1.0 / 48.0)
    n = 0
    for row in t["diameters"]:
        for text in row:
            want = 24.93 * step ** n
            if abs(float(text) - want) > 0.0105 + 5e-4 * want and n not in {m["entry"] for m in t["misprints"]}:
                wrong.append("§303 entry %d: %s, the series gives %.3f" % (n, text, want))
            n += 1
    return wrong


def check_s402(t):
    w = t["wind_in_the_bellows"]
    mm = (w["weimar_lines"] * 1.957, w["swiss_lines"] * 3.0)
    return [] if abs(mm[0] - mm[1]) < 0.2 else ["§402: %.1f mm by Weimar lines, %.1f by Swiss" % mm]


def normal(number):
    """§ 388's numbered tone: its diameter in lines."""
    return 27.0 * 8.0 ** ((61 - number) / 48.0)


def check_special(key, t):
    """A special table on 1 : sqrt(8): circumference, diameter and square side are the numbered tone's, the
    cut-ups its fractions of the diameter, to the printed tenth (two tenths: the book rounds rounded figures)."""
    wrong = []
    if t["ratio"] != "1:sqrt(8)":
        return ["%s: no check written for the ratio %s" % (key, t["ratio"])]
    listed = {(m["note"], m["column"]) for m in t["misprints"]}
    fa, fb = (float(f.split("/")[0]) / float(f.split("/")[1]) for f in t["cutup_fractions"])
    for note, number, circ, diam, square, cut_a, cut_b, _air, _mic, _way, _bore in t["rows"]:
        d = normal(number)
        for column, text, want in (("circumference", circ, math.pi * d), ("diameter", diam, d),
                                   ("square_side", square, d * math.sqrt(math.pi) / 2.0),
                                   ("cutup_a", cut_a, fa * d), ("cutup_b", cut_b, fb * d)):
            if abs(float(text) - want) > 0.11 + 1e-3 * want and (note, column) not in listed:
                wrong.append("%s %s %s: %s, tone %d gives %.2f" % (key, note, column, text, number, want))
    return wrong


def check_series(key, t, per_double):
    """A numbered normal series as read (examples/toepfer/readings): tone 61 the diameter 27, the dimensions
    doubling in `per_double` numbers; the circumference pi times it, the square side the square of equal area."""
    wrong = []
    listed = {(m["number"], m["column"]) for m in t["misprints"] if "number" in m}
    for number, circ, diam, square in t["rows"]:
        d = 27.0 * 2.0 ** ((61 - number) / float(per_double))
        for column, text, want in (("circumference", circ, math.pi * d), ("diameter", diam, d),
                                   ("square_side", square, d * math.sqrt(math.pi) / 2.0)):
            if abs(float(text) - want) > 0.11 + 6e-3 * want and (number, column) not in listed:
                wrong.append("%s tone %d %s: %s, the series gives %.2f" % (key, number, column, text, want))
    if [r[0] for r in t["rows"]] != list(range(121, 0, -1)):
        wrong.append("%s: not the tones 121 down to 1" % key)
    return wrong


def check_rows(key, t, series):
    """A stop's table as read: each row's circumference, diameter and square side are the PRINTED series' at
    the row's number, to the places the table prints; else a listed misprint of that row."""
    wrong = []
    by = {r[0]: dict(circumference=r[1], diameter=r[2], square_side=r[3]) for r in series["rows"]}
    tables = t["tables"] if "tables" in t else {"": t}
    said = json.dumps(t.get("misprints", []), ensure_ascii=False)
    for name, tb in tables.items():
        cols = [c.split(" ")[0] for c in tb.get("columns", [])]
        if "number" not in cols:
            continue
        for row in tb["rows"]:
            r = dict(zip(cols, row))
            for m in t.get("misprints", []):
                # (a row whose NUMBER is the misprint: its dimensions are held to the number the text gives)
                if m.get("column") == "number" and m.get("printed") == r["number"] and r["note"] in m.get("row", ""):
                    r["number"] = m.get("the_text_gives", m.get("the_series_gives"))
            if r["number"] not in by:
                if str(r["number"]) not in said:
                    wrong.append("%s %s: no tone %s" % (key, r["note"], r["number"]))
                continue
            for column in ("circumference", "diameter", "square_side"):
                text = r.get(column)
                if text is None:
                    continue
                want = float(by[r["number"]][column])
                places = len(str(text).split(".")[1]) if "." in str(text) else 0
                if abs(float(text) - want) > 0.55 * 10 ** -places + (0.06 if series.get("misprints") is None else 0.0) + 1e-9 and '"%s"' % text not in said:
                    wrong.append("%s %s %s %s: %s, tone %d is printed %s" % (key, name, r["note"], column, text, r["number"], want))
    return wrong


def check_readings():
    rd = os.path.join(HERE, "toepfer", "readings")
    a = json.load(open(os.path.join(rd, "a_flues.json"), encoding="utf-8"))
    b = json.load(open(os.path.join(rd, "b_stopped_mixtures.json"), encoding="utf-8"))
    s420, s455 = a["normal_series"]["s420"], b["normal_series"]["s455"]
    # (§ 388, not transcribed: § 173's series by number, to the tenth it prints)
    s388 = dict(rows=[[n, "%.1f" % (math.pi * normal(n)), "%.1f" % normal(n), "%.1f" % (normal(n) * math.sqrt(math.pi) / 2.0)]
                      for n in range(121, 0, -1)])
    wrong = check_series("§420", s420, 17) + check_series("§455", s455, 18)
    n = 0
    for doc in (a, b):
        for key, t in sorted(doc["sections"].items()):
            ratio = str(t.get("ratio"))
            series = s420 if "2 2/3" in ratio else s455 if "2,5" in ratio else s388 if ("sqrt" in ratio or "√" in ratio) else None
            if key == "s452":
                series = s420
            if series is not None and ("rows" in t or "tables" in t):
                wrong += check_rows(key, t, series)
                n += 1
    print("readings: §420 and §455 series, %d stop sections against them" % n)
    return wrong


def main():
    doc = json.load(open(os.path.join(HERE, "toepfer_tables.json"), encoding="utf-8"))
    wrong = check_s173(doc["s173"]) + check_s181(doc["s181_185"]) + check_s186(doc["s186"]) + check_s211(doc["s211"]) + check_s303(doc["s303"]) + check_s402(doc["s402"])
    for key, t in sorted(doc["special_tables"]["tables"].items()):
        wrong += check_special(key, t)
    print("§173: %d rows, %d misprints of the book's listed" % (len(doc["s173"]["rows"]), len(doc["s173"]["misprints"])))
    print("§§181-185: %d rules; §186: %d heights" % (len(doc["s181_185"]["rules"]), sum(len(r) for r in doc["s186"]["heights"])))
    print("§211: %d windways; §303: %d holes" % (sum(len(r) for r in doc["s211"]["distances"]), sum(len(r) for r in doc["s303"]["diameters"])))
    wrong += check_readings()
    print("special tables: %s" % ", ".join(sorted(doc["special_tables"]["tables"])))
    for w in wrong:
        print("WRONG", w)
    print("%d wrong" % len(wrong))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
