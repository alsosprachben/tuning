#!/usr/bin/env python3
"""THE FRENCH ORGAN'S SPECIFICATION (Ben 2026-12-05/06: the third built-in, the French school): J.-P.
Cavaillé's organ at Saint-Guilhem-le-Désert (1782-89; its Positif, Sals 1984) as a DOM BEDOS organ -- its
stop list and compasses from the published accounts, every pipe from L'art du facteur d'orgues (1766-78),
as Audsley's organ was written from Audsley (examples/audsley_hoboken.json). Never the commercial sample
set of this organ. Writes examples/saint_guilhem_bedos.json: what the construction (tonelib classes,
fluepipe_sim / reedpipe_sim stops, organ_specs) is then built from. Sources and what is NOT in them:
notes/saint_guilhem_bedos.md.

    python3 examples/saint_guilhem_spec.py [OUT.json]
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIGNE = 2.2558      # mm (pied du roi 324.84, pouce 27.07)


def scale(d_lo, d_hi, lo=1, hi=49, keys=(1, 13, 25, 37, 49, 51)):
    """Bédos' diapason (art. 266): a straight line on the plate -- the diameter linear in the speaking
    LENGTH between the two keys he gives (key 1 the lowest C; lengths halving each octave). mm at keys."""
    L = lambda k: 2.0 ** (-(k - 1) / 12.0)
    return {str(k): round(d_hi + (d_lo - d_hi) * (L(k) - L(hi)) / (L(lo) - L(hi)), 2) for k in keys}


def flue(name, division, footage, d, form="open cylindrical", metal="étain", cut=1 / 5.0, compass=None, **kw):
    s = dict(name=name, division=division, kind="flue", footage=footage, ranks=1, pipe_form=form, material=metal,
             diameters_mm=d, mouth_width="1/4 of the circumference (djvu 358)",
             cutup_of_mouth_width=round(cut, 4), source="Bédos art. 266 (scale); arts 936-939, 953 (mouth, windway)")
    if compass:
        s["compass"] = compass
    s.update(kw)
    return s


# the Plein-jeu's rows (arts 173-177): row 1 taken as 4' (his third Fourniture row "begins at 2'"; the
# Tableau, Pl. XVII, not read), each a fifth or an octave over the last
ROWS = {1: "4", 2: "2 2/3", 3: "2", 4: "1 1/3", 5: "1", 6: "2/3", 7: "1/2", 8: "1/3", 9: "1/4"}
FOURNITURE_BREAKS = {"keys": [18, 30], "each": "an octave down (the pipe of 12 keys below)",
                     "source": "art. 173: every row runs keys 1-17, the fa 6 taken again at key 18 and at key 30"}
CYMBALE_BREAKS = {"keys": [13, 18, 25, 30, 37, 42], "semitones_down": [5, 7, 5, 7, 5, 7],
                  "source": "art. 175: seven reprises, of five keys and of seven; odd rows as row 1, even rows a fifth over "
                            "it in the reprises of seven keys and a fourth in those of five (octaves on the foundation)"}


def fourniture_pipes(n=51):
    """Art. 173: a Fourniture row's pipe (1 = its lowest C's) at each key 1..n -- keys 1-17 its pipes 1-17,
    "ici le fa 6 précédent reprend" (key 18 its pipe 6) to the next mi 17 (key 29), the fa 6 again, then on."""
    out, pipe = [], 0
    for k in range(1, n + 1):
        pipe = 6 if k in (18, 30) else pipe + 1
        out.append(pipe)
    return out


def cymbale_pipes(row, n=51):
    """Art. 175: a Cymbale row's pipe at each key, pipe 1 = the FIRST row's lowest C. Row 1: ut 1 - si 12, then
    reprises from sol 8 (five keys) and from fa 6 (seven) in turn, the last carried on to the top. Row 2 the
    fifth over it in the reprises of seven (and the first twelve keys), the fourth in those of five. Rows 3, 4:
    rows 1, 2 an octave up."""
    out, pipe, five = [], 0, False
    starts = {13: (8, True), 18: (6, False), 25: (8, True), 30: (6, False), 37: (8, True), 42: (6, False)}
    for k in range(1, n + 1):
        if k in starts:
            pipe, five = starts[k]
        else:
            pipe += 1
        up = 12 * ((row - 1) // 2) + ((5 if five else 7) if row % 2 == 0 else 0)
        out.append(pipe + up)
    return out


# PLATE XXIX, MEASURED (2026-12-06; the BnF scan of the plates, IMSLP 405354, its page 23; examples/bedos_plate/
# ticks.py finds a ruler's marks, crom_len.py folds the Cromorne's). The plate's rulers are full size; the scan's
# scale from its own Trompette rulers' lowest C against the sizes he names (art. 274: 4 pouces 9 lignes -> 0.3378
# mm a pixel, 4 pouces 2 lignes -> 0.3330; the wide one's 5 pouces 9 lignes -> 0.345): 0.338 mm a pixel taken,
# +-1.5 %; the scan's centre seam may hide up to ~5 mm more on the lengths that cross it.
PLATE29_MM_PER_PX = 0.338
# fig. 164: the Cromorne's cylinder (to the cone, exclusive), keys 1-51 (C to the top D), in pixels from the ruler's start
CROMORNE_LEN_PX = [4256.0, 4006.5, 3761.5, 3529.0, 3295.0, 3103.0, 2925.5, 2736.0, 2564.5, 2436.5, 2284.0, 2141.5, 2014.5,
                   1873.5, 1768.0, 1662.0, 1553.5, 1464.5, 1375.5, 1289.5, 1231.0, 1157.5, 1088.0, 1012.5, 955.0, 896.9,
                   838.0, 784.0, 731.0, 687.0, 643.5, 598.4, 560.0, 520.0, 482.5, 448.0, 418.0, 387.5, 358.0, 331.0, 305.5,
                   282.5, 260.0, 238.4, 218.5, 200.5, 182.0, 166.0, 152.0, 138.0, 122.0]
# figs 165-168: the flat width (the circumference) of the four sizes, each for keys 1-12, 13-24, 25-36, 37-51
CROMORNE_WIDTH_PX = {1: [492.5, 421.0, 348.1, 279.5], 2: [419.5, 373.5, 326.9, 280.1], 3: [344.0, 312.0, 279.0, 245.5],
                     4: [301.1, 276.5, 247.0, 217.0]}


def cromorne_pipes(taille=2):
    """Each key's cylinder length and diameter (mm), the plate's. taille 2: the one Bédos prefers (art. 282: "des
    basses plus nourries"); 1 the big organ's, 3 "dont plusieurs Facteurs sont le plus partisans", 4 a cabinet's."""
    w = CROMORNE_WIDTH_PX[taille]
    return [dict(key=k + 1, length_mm=round(CROMORNE_LEN_PX[k] * PLATE29_MM_PER_PX, 1),
                 diameter_mm=round(w[min(k // 12, 3)] * PLATE29_MM_PER_PX / math.pi, 1)) for k in range(51)]


# PLATE LXXI, MEASURED (2026-12-06; the BnF scan, IMSLP 405357, its page 20): the shallots ("Anches") by number at
# natural size (fig. 1) and the gauge of how far each stands out of its block ("saillie", figs 2-7: about the
# tongue's free length). The page's scale is NOT calibrated against a named size: 0.134 mm a pixel from the page's
# height taken equal to Plate XXIX's fold-out (437 mm), +-4 %. The shallots are drawn cut off at the foot: their
# widths only. Their depth inside "tant soit peu plus" than their width inside (art. 989).
PLATE71_MM_PER_PX = 0.134
SHALLOT_OUTER_WIDTH_PX = {21: 38.5, 20: 43.0, 19: 46.0, 18: 50.5, 17: 54.5, 16: 59.0, 15: 60.5, 14: 69.0, 13: 74.0, 12: 81.0,
                          11: 91.0, 10: 97.5, 9: 107.0, 8: 114.0, 7: 125.0}
# the gauges, pixels from o, at the five C's (keys 1, 13, 25, 37, 49); art. 997: the F's midway, the rest by eye
SAILLIE_PX = {"trompette": [640.0, 413.0, 274.3, 180.0, 115.0],        # fig. 5 "Trompette ordinaire & Clairon ... un gros Cromorne"
              "cromorne": [557.0, 389.5, 262.5, 184.0, 123.0],         # fig. 6 "Cromorne ordinaire ... la Musette"
              "voix_humaine": [496.0, 351.0, 248.0, 171.0, 127.0]}     # fig. 7 ("langueyée plus foible que tous les autres")
# art. 990's tables: (shallot number, how many keys) from key 1 up
SHALLOT_NUMBERS = {
    "trompette": [(10, 3), (11, 3), (12, 4), (13, 5), (14, 5), (15, 5), (16, 5), (17, 5), (18, 5), (19, 5), (20, 6)],   # "Trompette ordinaire & grand Cromorne"
    "grosse_trompette": [(9, 3), (10, 3), (11, 4), (12, 4), (13, 5), (14, 5), (15, 5), (16, 5), (17, 5), (18, 4), (19, 4), (20, 4)],
    "cromorne": [(11, 4), (12, 5), (13, 6), (14, 6), (15, 5), (16, 5), (17, 5), (18, 5), (19, 5), (20, 5)],            # "Cromorne ordinaire, & Musette"
    "voix_humaine": [(12, 4), (13, 4), (14, 5), (15, 6), (16, 6), (17, 6), (18, 6), (19, 7), (20, 7)],
    "clairon": [(12, 4), (13, 4), (14, 4), (15, 5), (16, 5), (17, 5), (18, 5), (19, 4), (20, 4), (21, 4), (19, 3), (20, 4)],
    "pedale_trompette": [(6, 2), (7, 2), (8, 4), (9, 4), (10, 5), (11, 5), (12, 5), (13, 5), (14, 4)]}                  # from the F of its ravalement


def reed_parts(kind, n=51):
    """Each key's shallot (its number, its outer width mm) and the reed's saillie (mm; log-interpolated between
    the C's the gauge marks, the top D carried on at the last octave's slope); None where the plate has none."""
    nums = [no for no, cnt in SHALLOT_NUMBERS[kind] for _ in range(cnt)][:n]
    g = SAILLIE_PX.get(kind if kind in SAILLIE_PX else "trompette" if "trompette" in kind else None)
    out = []
    for k in range(len(nums)):
        s = None
        if g:
            i = min(k // 12, 3)
            s = round(g[i] * (g[i + 1] / g[i]) ** ((k - 12 * i) / 12.0) * PLATE71_MM_PER_PX, 1)
        w = SHALLOT_OUTER_WIDTH_PX.get(nums[k])
        out.append(dict(key=k + 1, shallot=nums[k], shallot_width_mm=round(w * PLATE71_MM_PER_PX, 1) if w else None, saillie_mm=s))
    return out


def spec():
    GO, POS, REC, PED = "Grand-orgue", "Positif", "Récit", "Pédale"
    man = "C1-D5, 51 notes"
    stops = [
        # ---- Grand-orgue (Cavaillé)
        flue("Montre 8", GO, 8, scale(155.7, 21.4), note="in the façade to G2 (Lehn)"),
        flue("Bourdon 8", GO, 8, dict(bass_wood=scale(124.1, 72.2, 1, 13, (1, 13)), trebles=scale(84.6, 22.0, 13, 49, (13, 25, 37, 49, 51))),
             form="stopped: 13 wooden basses, chimneys from D2 (Lehn); chimney at most half the body's diameter (Bédos ch. 4)",
             metal="oak basses; étoffe trebles", cut=1 / 4.0),
        flue("Flûte 8", GO, 8, scale(155.7, 21.4), form="open; its first octave at 4' (17 basses in the façade, Lehn)",
             metal="étoffe", flag="Bédos gives no separate 8' Flûte scale in art. 266: the 8' open's taken; a second 8' open is Cavaillé's own (from Gellone on)"),
        flue("Prestant 4", GO, 4, scale(94.7, 11.3)),
        flue("Nazard 2 2/3", GO, 2.6667, scale(85.7, 13.0), form="open (Bédos also tabulates one 'à fuseau')", metal="étoffe", cut=1 / 6.0, scale_name="wide"),
        flue("Doublette 2", GO, 2, scale(57.6, 8.5)),
        flue("Quarte 2", GO, 2, scale(72.2, 13.5), metal="étoffe", cut=1 / 6.0, scale_name="wide"),
        flue("Tierce 1 3/5", GO, 1.6, scale(59.2, 10.1), metal="étoffe", cut=1 / 6.0, scale_name="wide"),
        dict(name="Fourniture III", division=GO, kind="mixture", ranks=3, rows=[5, 6, 7], pitches_at_C1=[ROWS[r] for r in (5, 6, 7)],
             breaks=FOURNITURE_BREAKS, diameters_mm=dict(C1_of_4ft=79.7, C13=45.9, C61=6.8), material="étain",
             source="arts 173-174 ('small organs': rows 5, 6, 7); scale art. 266 (two straight segments)",
             flag="the organ's own composition is unpublished: Bédos' rule for its rank count"),
        dict(name="Cymbale IV", division=GO, kind="mixture", ranks=4, rows=[6, 7, 8, 9], pitches_at_C1=[ROWS[r] for r in (6, 7, 8, 9)],
             breaks=CYMBALE_BREAKS, material="étain", source="arts 175-177; the Plein-jeu's scale",
             flag="his 8' organ takes the last three rows (1/2', 1/3', 1/4' at C1); four here, the last four: a 2/3' row under them, "
                  "which ends on a 5 1/3' in the top ten keys. Unpublished for this organ"),
        dict(name="Grand Cornet V", division=GO, kind="cornet", ranks=5, compass="C3 (middle C) to D5, 27 notes; mounted",
             ranks_of=["Bourdon 8 (chimneyed)", "Prestant 4", "Nazard 2 2/3", "Quarte 2", "Tierce 1 3/5"],
             diameters_mm_low_high={"Bourdon": [46.8, 21.4], "Prestant": [39.5, 18.0], "Nazard": [33.8, 17.4], "Quarte": [28.8, 14.7], "Tierce": [24.2, 11.8]},
             scale_span="its two octaves, keys 1-25 of the Cornet", material="étoffe", cutup_of_mouth_width=round(1 / 6.0, 4),
             source="art. 266 (Grand Cornet); arts 179-180"),
        dict(name="Trompette 8", division=GO, kind="reed", footage=8, resonator="conical, full length",
             resonator_length_mm={"1": 2384.3, "13": 1202.9, "25": 584.8, "37": 292.1, "49": 126.9},
             top_diameter_mm_C1={"wide": 155.6, "medium": 128.6, "narrow": 112.8}, scale_taken="medium", material="étain",
             reeds=reed_parts("trompette"), source="arts 267-286; arts 990-997 and Pl. LXXI measured (scale +-4 %)",
             flag="tongue thickness by feel in Bédos (arts 1003 on); the organ's reeds are original (Lehn), unmeasured in print"),
        dict(name="Cromorne 8", division=GO, kind="reed", footage=8, resonator="cylindrical, half length (a 4' body for 8' tone), four widths (12/12/12/15 notes)",
             pipes=cromorne_pipes(2), scale_taken="2nd taille (Bédos' own preference, art. 282)",
             reeds=reed_parts("cromorne"),
             source="art. 280 on; Pl. XXIX measured (scale +-1.5 %)",
             flag="the cone's height and small end (fig. 169) not yet measured; which taille Cavaillé took is not published"),
        dict(name="Voix humaine 8", division=GO, kind="reed", footage=8, resonator="short cylinder and cone, half-capped (Lehn)",
             reeds=reed_parts("voix_humaine"), source="Pl. XX; arts 990, 996 and Pl. LXXI measured",
             flag="its body's dimensions on Plate XX only: not read"),
        dict(name="Clairon 4", division=GO, kind="reed", footage=4, resonator="the Trompette's pipes from its key 13; breaks back an octave at F4 (Lehn; Bédos: at note 30)",
             resonator_length_mm={"1": 1202.9}, reeds=reed_parts("clairon"), source="art. 267; arts 990-995 and Pl. LXXI measured"),
        # ---- Positif de dos (Sals 1984, in Cavaillé's empty case)
        flue("Bourdon 8", POS, 8, dict(bass_wood=scale(124.1, 72.2, 1, 13, (1, 13)), trebles=scale(73.3, 19.7, 13, 49, (13, 25, 37, 49, 51))),
             form="stopped; chimneyed trebles", metal="oak basses; étoffe trebles", cut=1 / 4.0, scale_name="narrow (the Positif's)"),
        flue("Prestant 4", POS, 4, scale(94.7, 11.3), flag="Bédos: the Positif's scales a little under the Grand-orgue's; no separate numbers in art. 266"),
        flue("Nazard 2 2/3", POS, 2.6667, scale(71.6, 11.8), metal="étoffe", cut=1 / 6.0, scale_name="narrow"),
        flue("Doublette 2", POS, 2, scale(57.6, 8.5)),
        flue("Tierce 1 3/5", POS, 1.6, scale(54.1, 8.5), metal="étoffe", cut=1 / 6.0, scale_name="narrow"),
        flue("Larigot 1 1/3", POS, 1.3333, scale(47.4, 9.6), metal="étoffe", cut=1 / 6.0),
        dict(name="Plein-jeu IV", division=POS, kind="mixture", ranks=4, rows=[6, 7, 8, 9],
             pitches_at_C1=[ROWS[r] for r in (6, 7, 8, 9)], breaks=CYMBALE_BREAKS,
             material="étain", source="art. 176: a Plein-jeu of four pipes a key takes the Cymbale's last four rows and no Fourniture",
             flag="unpublished; its ceiling was lowered in 2000. Bédos' rule for four ranks; the Positif's narrower scale has no numbers: the Grand-orgue's"),
        dict(name="Trompette 8", division=POS, kind="reed", footage=8, resonator="conical", scale_taken="narrow",
             resonator_length_mm={"1": 2384.3, "13": 1202.9, "25": 584.8, "37": 292.1, "49": 126.9}, source="arts 267-286"),
        dict(name="Cromorne 8", division=POS, kind="reed", footage=8, resonator="cylindrical, half length; 'anches au 2/3' (Lehn)", pipes=cromorne_pipes(3), reeds=reed_parts("cromorne"),
             scale_taken="3rd taille (the Positif's a size under the Grand-orgue's, as his flues)", source="Pl. XXIX measured (scale +-1.5 %)"),
        # ---- Récit, Pédale
        dict(name="Cornet V", division=REC, kind="cornet", ranks=5, compass="G2-D5, 32 notes",
             ranks_of=["Bourdon 8 (chimneyed)", "Prestant 4", "Nazard 2 2/3", "Quarte 2", "Tierce 1 3/5"],
             diameters_mm_low_high={"Bourdon": [68.2, 20.9], "Prestant": [58.6, 16.9], "Nazard": [48.5, 15.8], "Quarte": [42.9, 13.5], "Tierce": [37.2, 11.3]},
             scale_span="Bédos' Cornet de Récit, its pipes 1-32, from tenor F (the keyboard's second F, art. 252)", material="étoffe", cutup_of_mouth_width=round(1 / 6.0, 4), source="art. 266"),
        flue("Flûte 8", PED, 8, {"1": 169.2, "30": 50.8}, form="open, square wood (its side)", metal="wood", cut=1 / 6.0,
             compass="C1-F2, 18 notes", flag="Muñoz: the pedal Flûte 'mutilated' in 1866"),
        dict(name="Trompette 8", division=PED, kind="reed", footage=8, resonator="conical", scale_taken="wide", compass="C1-F2, 18 notes; the C#1 key sounds G0 (ravalement)",
             resonator_length_mm={"1": 2384.3, "13": 1202.9}, source="arts 267-286"),
    ]
    return dict(
        source=dict(
            organ="J.-P. Cavaillé (with J. Laffon), 1782-89, Abbaye de Gellone, Saint-Guilhem-le-Désert; Positif A. Sals 1984; "
                  "restored Puget 1866, Sals 1968/1984/2000, Formentelli 2011-18",
            stoplist="F. Muñoz (titulaire), fredericmunoz.org; fr.wikipedia 'Orgue de l'abbaye de Gellone' (M. Lehn's survey); "
                     "inventaire-des-orgues.fr; Palissy PM34001375",
            construction="Dom Bédos de Celles, L'art du facteur d'orgues, 1766-78: the hydraule.org transcription (arts 1-286) and "
                         "the 1766 scan's text layer (~/Documents/refs/bedos)",
            never="the commercial sample set of this organ, or anything derived from it",
            notes="notes/saint_guilhem_bedos.md"),
        conventions=dict(
            units="mm (his pieds, pouces and lignes at 324.84 / 27.07 / 2.2558 mm)",
            keys="key 1 = C1, the lowest manual key (8' C); key 49 four octaves up; manuals to D5 (key 51)",
            pitch_hz=415, pitch_note="Ben 2026-12-06: 415, as it plays now (Muñoz: built at 392, raised in 1866; others: 415 original)",
            tuner="bedos", tuner_note="his ancienne partition from his own text (tunelib.BedosTuner); the organ's is 'mésotonique d'après "
                                      "Dom Bedos' (1984), softened on D#/G# in 2000, unpublished in numbers",
            wind_mm_water=70, wind_note="named: Bédos gives weights (70 livres on bellows of 6 pieds), not a pressure -- about 55 mm with "
                                        "the board's own weight; the school's organs stand at 70-90 today. One wind for the whole organ",
            bellows="three wedge bellows of four folds, in the tower (the organ's); Bédos: five folds for 6 pieds",
            windway_mm={"16ft": round(LIGNE, 2), "8ft": round(0.75 * LIGNE, 2), "smaller": round(0.5 * LIGNE, 2),
                        "source": "art. 939: made a little wide, narrowed in the voicing"},
            mouth="width a quarter of the circumference; height a fifth of the width (natural scale), lower for wide scales (a sixth), "
                  "a quarter for stopped pipes (arts 936, 953)",
            languid="about a third of the mouth's height thick, bevelled at about 60 degrees (art. 937)",
            nicking="none in Bédos' voicing chapter; ~90% of Isnard's pipes un-nicked (McNeil)",
            regulation="at the toe: a flue pipe that overblows has its foot closed a little (ch. 10); reeds by the tongue and the length",
            metal="étain (fine tin) for Montre, Prestant, Doublette, Plein-jeu, reeds; étoffe (lead-rich) for bourdon trebles, mutations, Cornets, feet",
            not_found="metal thickness per pipe; toe holes; tongue thickness and curve (by feel), shallot depth and length; Voix humaine body (Pl. XX); Plein-jeu row "
                      "pitches (Pl. XVII: row 1 = 4' inferred); this organ's own scales (Lehn's survey, in print only); the church's reverberation"),
        plein_jeu_pipes=dict(
            note="each row's pipe number at keys 1-51; a Fourniture row's pipe 1 its own lowest C, a Cymbale row's the first "
                 "Cymbale row's lowest C (arts 173, 175)",
            fourniture=fourniture_pipes(), cymbale={str(r): cymbale_pipes(r) for r in (1, 2, 3, 4)}),
        divisions=[
            dict(name="Positif", keyboard=1, compass=man, place="Positif de dos, on the gallery rail"),
            dict(name="Grand-orgue", keyboard=2, compass=man, place="main case, west gallery; chest in two diatonic halves"),
            dict(name="Récit", keyboard=3, compass="G2-D5, 32 notes"),
            dict(name="Pédale", keyboard="pedal", compass="C1-F2, 18 notes, à la française")],
        stops=stops,
        accessories=dict(
            couplers=["Positif to Grand-orgue (à tiroir: the keyboard shoved)", "Récit to Grand-orgue"],
            no_pedal_coupler=True,
            tremblants=dict(doux="in the wind trunk (dans le vent): gentle; Bédos: only with the Voix humaine",
                            fort="venting to the air (à vent perdu): strong; Bédos discourages it in the Grand jeu"),
            rossignol="added 2021: not built"),
        registration=dict(
            source="Bédos Part 3 ch. 4 (art. 1292, pp. 523-534)",
            plein_jeu="Montre, Bourdons, Prestants, Doublettes, Fournitures, Cymbales on Grand-orgue and Positif, coupled; pedal Trompette (never with the Flûte)",
            grand_jeu="GO Grand Cornet, Prestant, Trompette, Clairon; Positif Prestant, Trompette, Cromorne; coupled; no tremblant fort",
            grand_jeu_de_tierce="GO Montre, Bourdon, Flûte, Prestant, Nazard, Quarte, Tierce (no Doublette)",
            jeu_de_tierce_du_positif="Bourdon, Prestant, Nazard, Doublette, Tierce (Larigot for a Tierce en taille)",
            fond_d_orgue="Montre, Bourdons, Flûte, Prestants, coupled; never the tremblant doux",
            fugue_grave="Prestants, Trompettes, Clairon, Cromorne, coupled; no Cornet",
            tierce_en_taille="GO Bourdon + Flûte accompany; Positif Bourdon, Prestant, Nazard, Doublette, Tierce, Larigot; pedal Flûte",
            cromorne_en_taille="the same accompaniment; Positif Cromorne + Prestant",
            basse_de_trompette="GO Prestant, Trompette, Clairon; Positif Bourdon, Doublette, Larigot",
            recits="Cornet de Récit alone; Cromorne + Prestant; each over two 8's",
            voix_humaine="GO Bourdon, Flûte (or Prestant), Voix humaine, tremblant doux; F1-G4",
            duo="treble the Positif's jeu de tierce, bass the grand jeu de tierce; or Cornet de Récit over Positif Prestant + Cromorne",
            trio="Cornet de Récit / Positif Cromorne + Prestant / pedal Flûte",
            imitations="flageolet: Quarte + Doublette; musette: Cromorne alone over drones; petits oiseaux: the Nazards"))


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "examples", "saint_guilhem_bedos.json")
    d = spec()
    with open(out, "w") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    n = {}
    for s in d["stops"]:
        n[s["division"]] = n.get(s["division"], 0) + 1
    print("%d stops (%s) -> %s" % (len(d["stops"]), ", ".join("%s %d" % kv for kv in n.items()), out))
    print("flagged: " + "; ".join(s["name"] + " (" + s["division"] + ")" for s in d["stops"] if s.get("flag")))
