#!/usr/bin/env python3
"""THE GERMAN ORGAN'S SPECIFICATION (Ben 2026-12-08: "a more real thing"; his choices: Piteå's full layout,
as a new organ; Töpfer throughout). The stop list, divisions, compasses, couplers and tremulants are those
of the Grönlund organ at Piteå (three manuals, 35 stops) -- facts of that organ, read from a definition
file of it; no recording of it is read and nothing is fitted to it. Every pipe is from J. G. Töpfer,
Lehrbuch der Orgelbaukunst, Zweiter Theil (Weimar 1855): examples/toepfer_tables.json and
examples/toepfer/readings/*.json, each figure as printed and held to the book's own arithmetic by
examples/toepfer_check.py. Writes examples/german_organ.json: what the construction (fluepipe_sim /
reedpipe_sim stops, organ_specs, the tonelib classes) is then built from.

THE PLAN OF SCALES is Töpfer's for a middle organ (§ 473, p. 661; § 476, p. 668): the Principals, Octaves
and compound stops on the ratio 1 : 2,5 (§§ 464-467), the stopped pipes derived from them (§§ 468-472),
the flutes and the Gamba on their own tables (1 : 2 2/3, §§ 433-450). Where the book has no such stop, or
leaves a choice open, the choice is NAMED under "choices" for Ben's ear -- never silently made.

    python3 examples/german_organ_spec.py [OUT.json]
"""
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LINE_MM = 1.957                 # a Weimar line: the book's 42 Weimar = 27.4 Swiss lines (§ 402), the Swiss line 3 mm (§ 398)
PER_DOUBLE = {"s388": 16, "s420": 17, "s455": 18}       # tone numbers in which a series' dimensions double
NOTES = {"c": 0, "cs": 1, "d": 2, "ds": 3, "e": 4, "f": 5, "fs": 6, "g": 7, "gs": 8, "a": 9, "as": 10, "b": 10, "h": 11}


def _read(name):
    return json.load(open(os.path.join(HERE, "toepfer", "readings", name), encoding="utf-8"))


A, B, C = _read("a_flues.json"), _read("b_stopped_mixtures.json"), _read("c_reeds.json")
T = json.load(open(os.path.join(HERE, "toepfer_tables.json"), encoding="utf-8"))


def semis(note):
    """A note in the readings' naming (c-1 the 8-foot C, c1 the 2-foot) as semitones above the 8-foot C."""
    m = re.fullmatch(r"([a-h]s?)(-?\d)", note)
    return 12 * (int(m.group(2)) + 1) + NOTES[m.group(1)]


def tone_diameter(series, number):
    """A numbered tone's diameter (Weimar lines): 27 at tone 61, doubling in the series' own count."""
    return 27.0 * 2.0 ** ((61 - number) / float(PER_DOUBLE[series]))


def table(doc, key, which=None):
    """A stop's table as read: (rows as dicts keyed by the columns' first words, the section)."""
    sec = doc["sections"][key] if doc is not T else doc["special_tables"]["tables"][key]
    tb = sec
    if "tables" in sec:
        tb = next(v for k, v in sec["tables"].items() if k.startswith(which))
    cols = [c.split(" ")[0] for c in (tb.get("columns") or T["special_tables"]["columns"])]
    rows = [dict(zip(cols, r)) for r in tb["rows"]]
    for m in sec.get("misprints", []):
        # (a row whose printed NUMBER is the misprint takes the number the text gives)
        if m.get("column") == "number":
            for r in rows:
                if r["number"] == m["printed"] and r["note"] in m.get("row", ""):
                    r["number"], r["number_printed"] = m.get("the_text_gives", m.get("the_series_gives")), m["printed"]
    return rows, sec


def scale(doc, key, series, which=None, size="diameter"):
    """A stop's scale from its table: the tone number its 8-foot C takes (every row agrees: twelve numbers
    an octave), that tone's dimension in mm, the windways its rows print (lines), and the rows themselves."""
    rows, sec = table(doc, key, which)
    n8 = {r["number"] - semis(r["note"]) for r in rows}
    assert len(n8) == 1, (key, n8)
    n8 = n8.pop()
    ww = {r["note"]: r["windway"] for r in rows if r.get("windway")}
    air = {r["note"]: r["air"] for r in rows if r.get("air") and r.get("windway")}
    out = dict(section="§ " + key[1:], series="§ " + series[1:], doubles_in_semitones=PER_DOUBLE[series],
               tone_at_8ft_c=n8, lines_at_8ft_c=round(tone_diameter(series, n8), 2),
               mm_at_8ft_c=round(tone_diameter(series, n8) * LINE_MM, 2), windway_lines=ww,
               air_cubic_inches_a_second=air, table_notes=[r["note"] for r in rows])
    if size != "diameter":
        out["dimension"] = size
    return out


def flue(name, layout_name, division, footage, sc, form, material, mouth, cutup, compass=None, **kw):
    """A flue stop. `mouth` the mouth's width as a share of the pipe's round (a square wooden pipe's whole
    side: "side"); `cutup` Töpfer's own fraction and of what; the construction derives the share of the
    mouth's width from the two."""
    s = dict(name=name, layout_name=layout_name, division=division, kind="flue", footage=footage, ranks=1,
             pipe_form=form, material=material, scale=sc, mouth_width=mouth, cutup=cutup)
    s.update(shares(mouth, cutup, kw.pop("cut", None)))
    s.update(mouth_wind(sc, s["mouth_share_of_round"], 2 if kw.get("double_mouths_from") else 1))
    if compass:
        s["compass"] = compass
    s.update(kw)
    return s


def shares(mouth, cutup, cut=None):
    """The two numbers the construction takes, from Töpfer's words: the mouth's width as a share of the round
    (of the circle of the pipe's area, for a square pipe: side / (pi d), d = 2 side / sqrt(pi)), and the
    cut-up as a share of the mouth's width. His fraction of the DIAMETER over a mouth m of the round is
    fraction / (pi m); of a square pipe's side, the fraction itself. `cut`: (of what, value) where his words
    are not a plain fraction."""
    m = 0.25 if mouth.startswith("1/4") else math.sqrt(math.pi) / (2.0 * math.pi)
    if cut is None:
        f = re.match(r"(\d)/(\d) of the (diameter|square side)", cutup)
        cut = ("side" if f.group(3) != "diameter" else "diameter", int(f.group(1)) / float(f.group(2)))
    c = cut[1] if cut[0] == "side" else cut[1] / (math.pi * m)
    return dict(mouth_share_of_round=round(m, 4), cutup_share_of_mouth_width=round(c, 4))


def mouth_wind(sc, mouth_share, lips=1):
    """THE WIND AT THE MOUTH, from Töpfer's own columns: a pipe's air quantity (Weimar cubic inches a second)
    through its windway (the languid's distance x the mouth's width) is the sheet's speed, and half the
    air's density times its square the pressure behind the windway. His tables give every stop nearly one
    speed (about 28 m/s of the 36.6 the bellows' 42 lines could give: his losses, §§ 300-303, 461): the
    median over the stop's rows. A two-lipped pipe's air is for both lips, its windway each lip's."""
    inch3 = (12 * LINE_MM * 1e-3) ** 3
    us = []
    for note, air in sc.get("air_cubic_inches_a_second", {}).items():
        if lips == 2 and semis(note) < 12:
            continue                # (the Doppelflöte's great octave: one lip, the row's air for two)
        d = tone_diameter("s" + sc["series"][2:], sc["tone_at_8ft_c"] + semis(note)) * LINE_MM * 1e-3
        if lips == 2:
            d *= math.sqrt(2.0)
        B = mouth_share / (math.sqrt(2.0) if lips == 2 else 1.0) * math.pi * d * lips
        us.append(float(air) * inch3 / (float(sc["windway_lines"][note]) * LINE_MM * 1e-3 * B))
    if not us:
        return {}
    us.sort()
    u = us[len(us) // 2]
    return dict(sheet_speed_m_s=round(u, 2), mouth_pressure_pa=round(0.5 * 1.2 * u * u, 1),
                sheet_speed_range_m_s=[round(us[0], 1), round(us[-1], 1)])


def reed_rows(key, notes):
    """Rows of a reed table at the named notes: {note: {column's first words: value}}."""
    sec = C["sections"][key]
    cols = sec["columns"]
    by = {r[0]: r for r in sec["rows"]}
    return {n: dict(zip(cols[1:], by[n][1:])) for n in notes if n in by}


def composition(rows, drop=0, keep=None):
    """A compound stop's composition from the book's rows, less its `drop` largest ranks (§ 476: a four-rank
    Mixtur leaves out the largest rank) or keeping only its `keep` smallest."""
    out = []
    for r in rows:
        tones = r["tones"][drop:] if keep is None else r["tones"][-keep:]
        out.append(dict(from_key=r["from_key"], tones=tones,
                        semitones_above_key=[semis(t) - semis(r["from_key"]) for t in tones]))
    return out


def harmonic_flute():
    """§ 450b's table as the construction takes it: (sounding note, diameter mm) at the c's and at the seam
    (e1 the last pipe on its ground tone, f1 the first of double length), and the cut-ups' mean share of a
    quarter of the round (no mouth width is printed: the quarter 'always supposed')."""
    sec = A["sections"]["s450b"]
    rows = []
    for name, tb in sec["tables"].items():
        cols = [c.split(" ")[0] for c in tb["columns"]]
        rows += [dict(zip(cols, r)) for r in tb["rows"]]
    by = {r["note"]: r for r in rows}
    pts = [[n, float(by[n]["diameter_mm"])] for n in ("c0", "c1", "e1", "f1", "c2", "c3", "c4", "f4")]
    cut = [float(r["cutup_mm"]) / (math.pi * float(r["diameter_mm"]) / 4.0) for r in rows]
    return dict(diameters_mm=pts, mouth_share_of_round=0.25, cutup_share_of_mouth_width=round(sum(cut) / len(cut), 4),
                cutup_share_range=[round(min(cut), 3), round(max(cut), 3)])


def spec():
    P, PED = "1/4 of the circumference", "Pedal"
    HW, POS, SW = "Hauptwerk", "Positiv", "Schwellwerk"
    q4, q29, q5 = "1/4 of the diameter", "2/9 of the diameter", "1/5 of the diameter"
    third_side = "1/3 of the square side"
    mix = B["sections"]["s476"]["compositions"]
    acuta = B["sections"]["s477"]["compositions"]
    cornett = B["sections"]["s479"]["compositions"]
    C_NOTES = ["c-2", "c-1", "c0", "c1", "c2", "c3"]
    stops = [
        # ---- PEDAL (C - g1, 32 notes)
        flue("Subbass 16", "SUBBAS 16'", PED, 16, scale(B, "s470", "s455", size="square side"),
             "stopped, square", "wood", "side", third_side,
             beards="box beards, half to two thirds of the mouth's width (§ 470, p. 652)"),
        flue("Oktavbass 8", "OKTAVA 8'", PED, 8, scale(B, "s465", "s455"), "open cylindrical", "tin", P, q29,
             note="§ 465's wide Principal basses, 'at most 2/9'"),
        flue("Gedacktbass 8", "GEDAKT 8'", PED, 8, scale(B, "s469", "s455"), "stopped, chimneys from the 4-foot c", "metal",
             P, "1/3 of the diameter",
             chimney=B["sections"]["s469"]["chimney"],
             note="§ 470, p. 654: 'a stopped 8 ft for the pedal can take the Rohrflöte's scale'"),
        flue("Oktave 4", "OKTAVA 4'", PED, 4, scale(B, "s465", "s455"), "open cylindrical", "tin", P, q29),
        dict(name="Posaune 16", layout_name="BASUN 16'", division=PED, kind="reed", footage=16, reed="beating",
             tongues="§ 483", resonator="§ 485", resonator_form="inverted cone",
             tongue_rows=reed_rows("s483", ["c-2", "c-1", "c0"]), resonator_rows=reed_rows("s485", ["c-2", "c-1", "c0"])),
        dict(name="Trompete 8", layout_name="TRUMPET 8'", division=PED, kind="reed", footage=8, reed="beating",
             tongues="§ 483", resonator="§ 485", resonator_form="inverted cone",
             tongue_rows=reed_rows("s483", ["c-1", "c0", "c1"]), resonator_rows=reed_rows("s485", ["c-1", "c0", "c1"])),
        dict(name="Clairon 4", layout_name="CLAIRON 4'", division=PED, kind="reed", footage=4, reed="beating",
             tongues="§ 483", resonator="§ 485 to d2, § 484 above (his own table stops at d2; § 485 takes its c2 from § 484)",
             resonator_form="inverted cone",
             tongue_rows=reed_rows("s483", ["c0", "c1", "c2"]), resonator_rows=reed_rows("s485", ["c0", "c1", "c2"])),
        # ---- HAUPTWERK (C - c4, 61 notes)
        flue("Quintatön 16", "G.POMMER 16'", HW, 16, scale(B, "s472a", "s455"), "stopped", "metal", P, "1/3 of the diameter",
             beards="angle beards, indispensable (§ 472b)"),
        flue("Principal 8", "PRINCIPAL 8'", HW, 8, scale(B, "s464", "s455"), "open cylindrical", "tin", P, q4,
             note="§ 464: a quarter for fullness, 2/9 for sharpness; the Hauptwerk's the quarter"),
        flue("Doppelflöte 8", "DBL.FLÖJT 8'", HW, 8, scale(A, "s443", "s420", "first", size="narrow side (the lip side); the depth twice it"),
             "open, oblong, two mouths from the 4-foot c; the great octave square, one mouth", "wood", "side",
             "arched: scant 1/4 of the side in making, to 1/3 in voicing (§ 441)", double_mouths_from="c0", cut=("side", 0.29)),
        flue("Oktave 4", "OKTAVA 4'", HW, 4, scale(B, "s464", "s455"), "open cylindrical", "tin", P, q4),
        flue("Oktave 2", "OKTAVA 2'", HW, 2, scale(B, "s464", "s455"), "open cylindrical", "tin", P, q4),
        dict(name="Mixtur IV", layout_name="MIXTUR IV", division=HW, kind="mixture", ranks=4, scale=scale(B, "s466", "s455"),
             pipe_form="open cylindrical", material="tin", mouth_width=P, cutup=q29, **shares(P, q29),
             **mouth_wind(scale(B, "s466", "s455"), 0.25),
             composition=composition(mix["Mixtur_5fach"]["rows"], drop=1),
             source="§ 476, pp. 669-670: the five-rank Mixtur of plate XC less its largest rank; every rank from the "
                    "narrow Principal's table (§ 466) by its sounding pitch"),
        dict(name="Cornett V", layout_name="CORNET V", division=HW, kind="cornet", ranks=5, compass="from tenor f (key 18), 44 notes",
             scale=scale(B, "s479", "s455"), fundamental_scale=scale(B, "s469", "s455"),
             fundamental_form="Rohrflöte (§ 469): 'always', not cut up very high", pipe_form="open cylindrical", material="metal",
             mouth_width=P, cutup=q5, **shares(P, q5), **mouth_wind(scale(B, "s479", "s455"), 0.25),
             fundamental_wind=mouth_wind(scale(B, "s469", "s455"), 0.25),
             fundamental_cutup="1/3 of the diameter", fundamental_shares=shares(P, "1/3 of the diameter"),
             fundamental_chimney=B["sections"]["s469"]["chimney"],
             composition=composition([r for r in cornett["Cornett_8ft_after_Haas"]["rows"] if r["from_key"] == "f0"]),
             source="§ 479, pp. 677-681: complete (five ranks) from f0, without repetition -- where Piteå's begins"),
        dict(name="Trompete 8", layout_name="TRUMPET 8'", division=HW, kind="reed", footage=8, reed="beating",
             tongues="§ 483", resonator="§ 484", resonator_form="inverted cone",
             tongue_rows=reed_rows("s483", C_NOTES[1:]), resonator_rows=reed_rows("s484", C_NOTES[1:])),
        # ---- POSITIV (C - c4)
        flue("Lieblich Gedackt 8", "GEDACKT 8'", POS, 8, scale(B, "s471", "s455", size="square side"), "stopped, square", "wood",
             "side", third_side),
        flue("Flauto amabile 8", "FL.D'AMORE 8'", POS, 8, scale(A, "s445", "s420", size="square side"), "open, square", "wood",
             "side", "arched: scant 1/4 of the side in making, to 1/3 in voicing (§ 441); 'height by ear'", cut=("side", 0.29)),
        flue("Rohrflöte 4", "KOPPELFLÖJT 4'", POS, 4, scale(B, "s469", "s455"), "stopped, chimneys", "metal", P, "1/3 of the diameter",
             chimney=B["sections"]["s469"]["chimney"]),
        flue("Principal 4", "PRINCIPAL 4'", POS, 4, scale(B, "s466", "s455"), "open cylindrical", "tin", P, q29,
             note="§ 466: the narrow Principal, 'fit only for the secondary manuals'"),
        flue("Quinte 2 2/3", "KVINTA 2 2/3", POS, 8 / 3.0, scale(B, "s475", "s455"), "open cylindrical", "metal", P, q5),
        flue("Waldflöte 2", "WALDFLÖJT 2'", POS, 2, scale(A, "s446", "s420", size="diameter at the lip"),
             "open, conical: the top's round two thirds of the round at the lip", "metal", P,
             "from the table: 11.2 lines of 51.8 at the 4-foot c, 'not yet 2/9 of the diameter'", taper=2 / 3.0, cut=("diameter", 11.2 / 51.8)),
        flue("Terz 1 3/5", "TERS 1 3/5'", POS, 8 / 5.0, scale(B, "s475", "s455"), "open cylindrical", "metal", P, q5),
        dict(name="Scharf III", layout_name="SCHARF III", division=POS, kind="mixture", ranks=3, scale=scale(B, "s466", "s455"),
             pipe_form="open cylindrical", material="tin", mouth_width=P, cutup=q29, **shares(P, q29),
             **mouth_wind(scale(B, "s466", "s455"), 0.25),
             composition=composition(acuta["Acuta_5fach"]["rows"], keep=3),
             source="§ 477: the Acuta ('gewöhnlich Scharff genannt') on the narrow Principal's scale (§ 466); "
                    "the three smallest ranks of his five-rank composition"),
        dict(name="Cromorne 8", layout_name="CROMORNE 8'", division=POS, kind="reed", footage=8, reed="beating",
             tongues="§ 483", resonator="not in Töpfer", resonator_form="cylinder, half length"),
        # ---- SCHWELLWERK (C - c4, enclosed)
        flue("Bordun 16", "BORDUNA 16'", SW, 16, scale(B, "s468", "s455", size="square side"), "stopped, square", "wood", "side", third_side),
        flue("Bordun 8", "BORDUNA 8'", SW, 8, scale(B, "s468", "s455", size="square side"), "stopped, square", "wood", "side", third_side),
        dict(name="Flûte harmonique 8", layout_name="FL.HARM. 8'", division=SW, kind="flue", footage=8, ranks=1,
             pipe_form="open cylindrical, of double length and overblowing from the f above middle c (sounding)", material="metal",
             scale=dict(section="§ 450b", series="none: a table for every semitone, in millimetres",
                        sounding=["c0 (4-foot c)", "f4"], harmonic_from="f1",
                        side_holes="a hole of half a line on each side (pp. 599-600)"),
             mouth_width="not given", cutup="per pipe, in the table", **harmonic_flute(),
             great_octave="§ 450b, p. 602: at 8 ft the great octave 'must be given other suitable pipes or be led into "
                          "another 8-ft stop' -- here the table's own line of ground-tone pipes carried down"),
        flue("Gamba 8", "GAMBA 8'", SW, 8, scale(A, "s433", "s420"), "open cylindrical, with Haas's slanting front plates", "tin", P,
             "from the table: about 1/4 of the diameter ('not a full third of the lip's width')", front_plates=True, cut=("diameter", 11.0 / 44.0)),
        flue("Voix céleste 8", "V.CELESTE 8'", SW, 8, scale(A, "s433", "s420"), "open cylindrical, with front plates", "tin", P,
             "as the Gamba", compass="from tenor c (key 13), 49 notes", front_plates=True, tuned="sharp, to beat with the Gamba", cut=("diameter", 11.0 / 44.0)),
        dict(name="Flûte octaviante 4", layout_name="FL.OCT. 4'", division=SW, kind="flue", footage=4, ranks=1,
             pipe_form="open cylindrical, of double length and overblowing from f1 (its 18th pipe)", material="metal",
             scale=dict(section="§ 450b", series="none: a table for every semitone, in millimetres",
                        sounding=["c0 (4-foot c)", "f4"], harmonic_from="f1",
                        side_holes="a hole of half a line on each side (pp. 599-600)"),
             mouth_width="not given", cutup="per pipe, in the table", **harmonic_flute()),
        dict(name="Piccolo 2", layout_name="PICCOLO 2'", division=SW, kind="flue", footage=2, ranks=1,
             pipe_form="open, bored and turned, narrowing upward; overblowing from c2 (§ 450a, pp. 598-599)", material="pear wood",
             scale=dict(section="§ 450a", series="none: Haas's turned pipes at four c's, in Swiss lines (3 mm)",
                        swiss_lines_at_lip_top_mouth={"c1": [11.5, 8.2, 5.8], "c2": [8.8, 6.3, 4.7], "c3": [6.5, 4.8, 3.7],
                                                      "c4": [4.6, 3.5, 2.4]},
                        harmonic_from="c2"),
             mouth_width="a round mouth, its diameter in the table", cutup="the round mouth",
             diameters_mm=[[n, round(v * 3.0, 2)] for n, v in (("c1", 11.5), ("c2", 8.8), ("c3", 6.5), ("c4", 4.6))],
             # (a round hole as the rectangle of its width and area: pi/4 of its width high)
             mouth_share_of_round=round(sum(m / (math.pi * b) for b, m in ((11.5, 5.8), (8.8, 4.7), (6.5, 3.7), (4.6, 2.4))) / 4.0, 4),
             cutup_share_of_mouth_width=round(math.pi / 4.0, 4), taper=round(sum(t / b for b, t in ((11.5, 8.2), (8.8, 6.3), (6.5, 4.8), (4.6, 3.5))) / 4.0, 3)),
        dict(name="Mixtur V", layout_name="MIXTUR V", division=SW, kind="mixture", ranks=5, scale=scale(B, "s467", "s455"),
             pipe_form="open cylindrical", material="tin", mouth_width=P, cutup="not quite 1/4 of the diameter (§ 467)",
             **shares(P, "", ("diameter", 0.24)), **mouth_wind(scale(B, "s467", "s455"), 0.25),
             composition=composition(mix["Mixtur_5fach"]["rows"]),
             source="§ 476, p. 669: the five-rank Mixtur of plate XC as printed, on the Geigenprincipal's scale (§ 467)"),
        dict(name="Oboe 8", layout_name="OBOE 8'", division=SW, kind="reed", footage=8, reed="beating",
             tongues="not in Töpfer", resonator="not in Töpfer", resonator_form="slender inverted cone"),
        dict(name="Trompette harmonique 8", layout_name="TR.HARM. 8'", division=SW, kind="reed", footage=8, reed="beating",
             tongues="§ 483", resonator="§ 484, of double length in the treble (not in Töpfer)", resonator_form="inverted cone",
             tongue_rows=reed_rows("s483", C_NOTES[1:]), resonator_rows=reed_rows("s484", C_NOTES[1:])),
        dict(name="Clairon 4", layout_name="CLAIRON 4'", division=SW, kind="reed", footage=4, reed="beating",
             tongues="§ 483", resonator="§ 484", resonator_form="inverted cone",
             tongue_rows=reed_rows("s483", C_NOTES[2:]), resonator_rows=reed_rows("s484", C_NOTES[2:])),
    ]
    choices = [
        dict(stop="the whole organ", choice="Töpfer's plan for a middle organ: Principals, Octaves and compound stops on 1 : 2,5 "
             "(§§ 464-467), not on 1 : sqrt(8) (§ 404) or Haas's 1 : 2 2/3 (§§ 428-430)",
             why="§ 473 (p. 661) prefers § 464 'for small and middle organs of one or two manuals'; § 476 puts the mixtures on it; "
                 "§ 418: Principals, Octaves and Mixtures of one organ must share one ratio",
             other="§ 404 (the 1855 normal scale itself, a semitone narrower at c1) or § 473 (Haas's wider Principal, large churches)"),
        dict(stop="Gamba 8, Voix céleste 8", choice="§ 433's table, which is on 1 : 2 2/3",
             why="§ 418 wants the Gamba on the Principal's ratio, but his only Gamba tables are on 1 : sqrt(8) (§ 413) and 1 : 2 2/3 (§ 433)",
             other="§ 413"),
        dict(stop="Voix céleste 8", choice="a second Gamba rank from tenor c, tuned sharp", why="no celeste in Töpfer",
             other="the Salicional's scale (§ 435), two tones narrower"),
        dict(stop="Quintatön 16 (Piteå: G.POMMER 16')", choice="the wide Quintatön (§ 472a)",
             why="a Gedacktpommer is a stopped stop voiced to its twelfth; Töpfer's stop of that kind", other="the narrow Quintatön (§ 472b); the Bordun (§ 468)"),
        dict(stop="Rohrflöte 4 (Piteå: KOPPELFLÖJT 4')", choice="the Rohrflöte (§ 469)",
             why="no Koppelflöte in Töpfer (a 20th-century stop: a cylinder under a cone); his half-stopped flute is the Rohrflöte",
             other="the Spitzflöte (§ 449), open and conical"),
        dict(stop="Lieblich Gedackt 8 (Positiv), Bordun 16 and 8 (Swell)", choice="the Positiv's on the gentle scale (§ 471), the Swell's on the wide Bordun's (§ 468)",
             why="§ 468's table 'serves Bordun and Gedackt at 16 and 8 ft'; § 471 is its counterpart from the narrow Principal",
             other="all three on § 468"),
        dict(stop="Doppelflöte 8", choice="his own oblong scale (first table), double mouths from the 4-foot c",
             why="§ 443, p. 577", other="Haas's square scale (second table), double mouths from g0"),
        dict(stop="Mixtur IV (Hauptwerk), Mixtur V (Swell)", choice="the Hauptwerk's on the narrow Principal (§ 466), the Swell's on the Geigenprincipal (§ 467)",
             why="§ 476, p. 668: for organs with § 464 Principals these two scales, three semitones apart, one for the Mixtur and one for the "
                 "Cymbel -- 'which stop takes which is not said'", other="the two exchanged"),
        dict(stop="Scharf III", choice="the three smallest ranks of his five-rank Acuta: a Scharf with a Terz",
             why="§ 477 prints Acuta compositions of five, six and seven ranks only, each with a Terz", other="a quint-octave Scharf (not in § 477)"),
        dict(stop="compound stops above f3", choice="each composition's last row carried on to c4",
             why="his compass ends at f3 (54 notes); Piteå's manuals run to c4 (61)", other="none"),
        dict(stop="Piccolo 2", choice="his 'Flauto piccolo': the 2-ft Flauto traverso of turned pipes, overblowing from c2 (§ 450a)",
             why="the one Piccolo in the book (Weimar Schlossorgel, 1845-46)", other="the Flûte harmonique's table (§ 450b) an octave up"),
        dict(stop="Flûte harmonique 8", choice="§ 450b's 4-ft table from the 4-foot c up; the great octave its ground-tone pipes' line carried down",
             why="§ 450b, p. 602: 'other suitable pipes'", other="the great octave led into the Bordun 8"),
        dict(stop="Cromorne 8", choice="Dom Bédos' Cromorne (the French organ's: a cylinder of half length), on Töpfer's wind and tongues",
             why="no Cromorne or Krummhorn in Töpfer; his only cylindrical reed is the Vox humana, without a table; he cites Bédos throughout",
             other="his Clarinette (§ 493: a free reed under a lidded cone, from middle c, a Fagott below)"),
        dict(stop="every reed", choice="the resonator's top as wide as Töpfer's at the stop's lowest C, narrowing above as our other "
                                        "trumpets' (halving in 17 semitones), not as his tables (in 41; the pedal's in 27)",
             why="his treble is Haas's, very wide, 'because the upper notes always fall behind in power'; our reed model has no "
                 "shallot and its tongue will not start against so wide and short a cone: on his table the Trumpet was dull from "
                 "middle c and silent from c3",
             other="his table, once the reed model has a shallot"),
        dict(stop="Oboe 8", choice="the church organ's Oboe (a beating reed under a slender cone), on Töpfer's wind",
             why="no Oboe in Töpfer. His 8-ft orchestral reed is the Fagott with the Clarinette above it (§ 493): FREE reeds, the "
                 "Clarinette's body a lidded cone longer than an open pipe's -- another stop",
             other="his Fagott/Clarinette bodies (§ 493b) over a beating tongue"),
        dict(stop="Trompette harmonique 8", choice="his manual Trumpet (§§ 483-484), its resonators of double length from middle c",
             why="no harmonic trumpet in Töpfer", other="doubling from tenor c, or from the f sharp above middle c"),
        dict(stop="Clairon 4 (Pedal), notes above d2", choice="the manual series (§ 484)", why="§ 485's table ends at d2; it takes its own c2 from § 484", other="none"),
        dict(stop="pitch and temperament", choice="a1 = 440 Hz, equal temperament", why="not read in Töpfer", other="the organ's own choice on the TUNING card"),
        dict(stop="tremulants", choice="the engine's bellows tremulants on the Positiv and the Swell", why="Töpfer's tremulant not read; the definition "
             "file's rates are its author's settings, not the organ's, and are not used", other="none"),
        dict(stop="reeds", choice="beating reeds throughout", why="§ 483's tongues serve both; he prefers free reeds for the Posaune (§ 488) -- the reed model is a beating reed's",
             other="a free-reed model, later"),
    ]
    return dict(
        name="A three-manual German organ, after Töpfer",
        label="German Org.",
        sources=dict(
            pipes="J. G. Töpfer, Lehrbuch der Orgelbaukunst, Zweiter Theil (Weimar: B. F. Voigt, 1855); public domain. "
                  "Read from the Bayerische Staatsbibliothek's scan (bsb10599618); the figures are the book's",
            layout="the stop list, compasses, couplers and tremulants of the Grönlund organ at Piteå (facts of the organ). "
                   "No recording of it is read; nothing is fitted to it; its builder was not asked for anything"),
        conventions=dict(
            unit="Weimar line = %.3f mm (§ 402: 42 Weimar = 27.4 Swiss lines; § 398: a Swiss line is 3 mm)" % LINE_MM,
            line_mm=LINE_MM,
            wind=dict(grad=35, weimar_lines=42, mm_water=round(42 * LINE_MM, 1),
                      source="§ 402, p. 504: 35 Grad in the bellows, 'nearest to common practice'"),
            pitch_hz=440.0, tuner="equal",
            mouth_width="1/4 of the circumference for metal pipes 'always supposed' (§ 464); a square wooden pipe's whole side",
            cutup="Töpfer's fraction is of the DIAMETER (§ 180: with the mouth a quarter of the round, the cut-up's share of the "
                  "diameter is its area's share of the cross-section): 1/4 for fullness, 2/9 for sharpness (§ 181), 1/3 stopped (§ 183), "
                  "1/5 wide mutations (§ 184)",
            windway="each table's own column, lines, at every c; between by the table's own ratio",
            toe_holes="§ 303 / § 397's bore numbers, each table's last column (not used by the construction: the toe is the voicer's)",
            scale="a stop's table names its pipes by tone number in a normal series; twelve numbers an octave; the dimension "
                  "doubles in 16 (§ 388), 17 (§ 420) or 18 (§ 455) numbers"),
        divisions=[PED, HW, POS, SW],
        keyboards=[dict(name=PED, keys=32, lowest="C (MIDI 36)"), dict(name=HW, keys=61, lowest="C (MIDI 36)"),
                   dict(name=POS, keys=61, lowest="C (MIDI 36)"), dict(name=SW, keys=61, lowest="C (MIDI 36)", enclosed=True)],
        couplers=[dict(name="Pos/Ped", to=PED, of=POS, shift=0), dict(name="Sw/Ped", to=PED, of=SW, shift=0),
                  dict(name="Hw/Ped", to=PED, of=HW, shift=0), dict(name="Pos/Hw", to=HW, of=POS, shift=0),
                  dict(name="Sw/Hw", to=HW, of=SW, shift=0), dict(name="Sw/Hw 16", to=HW, of=SW, shift=-12),
                  dict(name="Hw 4", to=HW, of=HW, shift=12), dict(name="Sw/Pos", to=POS, of=SW, shift=0),
                  dict(name="Sw/Pos 16", to=POS, of=SW, shift=-12), dict(name="Sw 16", to=SW, of=SW, shift=-12)],
        tremulants=[POS, SW],
        stops=stops,
        choices=choices,
    )


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "german_organ.json")
    d = spec()
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    by = {}
    for s in d["stops"]:
        by.setdefault(s["division"], []).append(s)
    for div in d["divisions"]:
        print("%s (%d)" % (div, len(by[div])))
        for s in by[div]:
            sc = s.get("scale", {})
            print("   %-24s %-13s %s" % (s["name"], sc.get("section", s.get("resonator", ""))[:13],
                                         ("8-ft C = tone %d of %s, %.1f mm" % (sc["tone_at_8ft_c"], sc["series"], sc["mm_at_8ft_c"]))
                                         if "tone_at_8ft_c" in sc else s.get("pipe_form", s.get("resonator_form", ""))[:60]))
    print("%d stops, %d named choices -> %s" % (len(d["stops"]), len(d["choices"]), out))


if __name__ == "__main__":
    main()
