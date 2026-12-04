# The Hoboken organ's stops as Audsley specifies them (The Organ of the Twentieth Century,
# 1919, ch. XVII), read from the Cornell scan's OCR with the misread digits recovered by his
# own ratio rules and circumference = pi x diameter; every reconstruction flagged. Writes
# examples/audsley_hoboken.json (the source text is local: SRC).
import json, math
SRC = "/home/ben/Documents/refs/audsley/cu31924022263614.txt"
R = []
def st(**k):
    base = dict(num=None, name=None, division=None, subdivision=None, swell_box=None,
                footage=None, ranks=1, material=None, pipe_form=None, pipes=None,
                scale=None, mouth_width=None, cut_up=None, harmonic_bridges=None,
                voicing_notes=None, tone=None, wind_inches=None, quote=None, flags=[])
    base.update(k); R.append(base)
W = {"First Organ": 4.0, "Second Organ": 3.0, "Third Organ": 4.5, "Pedal": 5.0, "Auxiliary Pedal": 5.0}
def sc(ratio, halving, d, lines, note=None):
    s = dict(ratio=ratio, halving_on=halving, diameters=d, source_lines=lines)
    if note: s["note"] = note
    return s
F1="First Organ"; F2="Second Organ"; F3="Third Organ"; P="Pedal"; AP="Auxiliary Pedal"

# ---------------- FIRST ORGAN, 1st subdivision, unexpressive
st(num=1, name="Double Principal", division=F1, subdivision=1, footage=16, material="spotted-metal; bass and tenor octaves (CC-B) thick zinc with lips, languids and toes of spotted-metal",
   pipe_form="open cylindrical", scale=sc("1:2.66", 18, {"CC":10.04,"C":6.16,"F":5.02,"c4":0.87}, "37090-37109",
   "circumferences given: 31.52, 19.36, 15.76, 2.73"),
   mouth_width="2/7", cut_up="not more than 1/4 diameter", harmonic_bridges=False,
   voicing_notes="Displayed front pipes made to over-lengths for the design; displayed pipes have French mouths (37020).",
   tone="true English Diapason, smooth, as free from harmonics as possible; strength like the Major Principal 8'",
   quote="L37111: 'The mouths to be flattened two-sevenths the circumference of the pipes, and to be cut up not more than one-fourth the diameter of the pipes.'",
   flags=["CC printed '1004' = 10.04 (circ 31.52/pi); F printed 'S-02' = 5.02; 'c'' label = c4 (top note)"])
st(num=2, name="Grand Principal", division=F1, subdivision=1, footage=8, material="spotted-metal", pipe_form="open cylindrical",
   scale=sc("1:2.66", 18, {"CC":6.68,"C":4.10,"F":3.34,"c4":0.58}, "37123-37134", "circumferences: 20.98, 12.88, 10.49, 1.81"),
   mouth_width="5/14", cut_up="not to greatly exceed 1/4 diameter", harmonic_bridges=False,
   voicing_notes="Larger pipes displayed in the case (French mouths). Builder to pay special attention to formation and voicing.",
   tone="extreme fulness and dignity, dominating all other Diapason-family unisons; pure organ-tone practically free of upper partials",
   quote="L37136: 'The mouths to be flattened five-fourteenths the circumference, and in height not to greatly exceed one-fourth the diameter of the pipes.'",
   flags=["C printed '^4-10' = 4.10; c4 circ printed 'i-8i' = 1.81"])
st(num=3, name="Major Principal", division=F1, subdivision=1, footage=8, material="spotted-metal", pipe_form="open cylindrical",
   scale=sc("1:2.66", 18, {"CC":6.16,"C":3.78,"F":3.08,"c4":0.53}, "37148-37158", "circumferences: 19.36, 11.88, 9.68, 1.67"),
   mouth_width="2/7", cut_up="not to exceed 1/4 diameter", harmonic_bridges=False,
   voicing_notes="Larger pipes displayed in the case (French mouths).",
   tone="true old English Diapason: pure, full, silvery; slight trace of harmonics allowed, absolutely no string tone; markedly subordinate to the Grand Principal",
   quote="L37160: 'The mouths to be flattened two-sevenths the circumference, and in height not to exceed one-fourth the diameter of the pipes.'",
   flags=["F printed '3-8' reconstructed as 3.08 (circ 9.68/pi, and half of CC); c4 printed '0S3' = 0.53"])
st(num=4, name="Grand Viol", division=F1, subdivision=1, footage=8, material="spotted-metal", pipe_form="open cylindrical",
   scale=sc("1:2.66", 18, {"CC":4.26,"C":2.62,"F":2.13,"c4":0.37}, "37168-37179", "circumferences printed: 13.38, 8.28, 6.69, 1.16"),
   mouth_width="1/4", cut_up="as necessary to produce the required tone", harmonic_bridges=True,
   tone="unimitative string character, more pronounced than a Violin Diapason but not imitative; to enrich the three Principals",
   quote="L37181: 'The mouths to be flattened one-fourth the circumference, and in height as necessary to produce the required tone: to have harmonic-bridges.'",
   flags=["CC printed '^426' = 4.26; C circumference printed 8.28 but 2.62*pi = 8.23 (likely OCR 3->8)"])
st(num=5, name="Major Octave", division=F1, subdivision=1, footage=4, material="spotted-metal", pipe_form="open cylindrical",
   scale=sc("1:2.66", 18, {"CC":3.48,"C":2.13,"F":1.74,"c4":0.30}, "37189-37199", "circumferences: 10.93, 6.69, 5.46, 0.95"),
   mouth_width="2/7", cut_up="not more than 1/4 diameter", harmonic_bridges=False,
   tone="like the Major Principal but somewhat less powerful, so it corroborates the first upper partial without affecting pitch",
   quote="L37201: 'The mouths to be flattened two-sevenths the circumference of the pipes, and to be cut up not more than one-fourth the diameter of the pipes.'",
   flags=["CC printed '348' = 3.48; CC circ printed 'loig' = 10.93 (3.48*pi); c4 printed '030' = 0.30"])

# ---------------- FIRST ORGAN, 2nd subdivision, box 1
st(num=6, name="Major Flute", division=F1, subdivision=2, swell_box=1, footage=8, material="wood: CC-F clear white pine, hardwood mouths and caps; F#-c4 narrow (mouthed) sides mahogany or maple, wide sides pine",
   pipe_form="open wood; double mouths from tenor F# to c4 (single mouths CC-F)",
   scale=sc("1:2.66 (both portions)", None,
     {"CC":{"width":3.34,"depth":4.26},"C":{"width":2.05,"depth":2.62},"F":{"width":None,"depth":2.13},
      "F#(double-mouthed)":{"width":"3.34?","depth":"2.62?"},"c4":{"width":None,"depth":"0.60?"}},
     "37802-37833",
     "Table badly garbled in OCR. Rows are CC, C, F (single mouths) and F#, c4 (double mouths). Readable: CC 3.34 x 4.26, C 2.05 x 2.62, F depth 2.13 (=half of CC depth; width would be 1.67 by the halving rule, not legible). For F# the fragments '3-34' and '2 62' appear, and '060' for c4; their assignment to width/depth is uncertain (the double-mouthed pipes are turned with mouths in their narrower sides). Halving pipe not stated."),
   mouth_width=None, cut_up=None, harmonic_bridges=False,
   voicing_notes="Every care in voicing to cover the break in tone between single- and double-mouthed pipes. Mouth width/cut-up not given.",
   tone="full and bold flute organ-tone",
   quote="L37802: 'secured in its higher register by its pipes having double mouths from Tenor F# to c4. The scale in both portions of the compass to be to the ratio 1:2.66'",
   flags=["Major Flute scale table only partly recoverable; F# and c4 values uncertain"])
st(num=7, name="Minor Flute", division=F1, subdivision=2, swell_box=1, footage=4, material="wood: CC-B clear white pine, hardwood mouths/caps; c1-c4 mouthed sides mahogany or maple, caps the same",
   pipe_form="open wood",
   scale=sc("1:2.66", None, {"CC":{"width":2.22,"depth":2.84},"C":{"width":1.36,"depth":1.74},"F":{"width":1.11,"depth":1.42},"c4":{"width":0.18,"depth":0.25}}, "37893-37905",
     "halving pipe not stated; F = half CC => 18th pipe by the 1:2.66 rule. c4 width 0.18 as printed; rule gives 0.19"),
   tone="full and assertive, subordinate only to the Major Flute",
   voicing_notes="no mouth/cut-up details given",
   quote="L37893: 'The pipes to be open. The scale to be to the ratio 1:2.66'",
   flags=["F printed 'i-ii' = 1.11; c4 printed 'o-i8' = 0.18"])
st(num=8, name="Octave Quint", division=F1, subdivision=2, swell_box=1, footage=2+2/3, material="spotted-metal", pipe_form="open cylindrical",
   scale=sc("1:2.66", None, {"CC":2.41,"C":1.47,"F":1.20}, "37212-37220", "circumferences 7.57, 4.63, 3.78; halving pipe not stated (F = half CC, so 18th)"),
   mouth_width="1/4", cut_up="height necessary to obtain the pure organ-tone required", harmonic_bridges=False,
   tone="like the Major Octave but perceptibly softer",
   quote="L37222: 'The mouths to be flattened one-fourth the circumference of the pipes, and to be of the height necessary to obtain the pure organ-tone required.'",
   flags=["footage printed '2%' = 2 2/3"])
st(num=9, name="Super-Octave", division=F1, subdivision=2, swell_box=1, footage=2, material="spotted-metal", pipe_form="open cylindrical",
   scale=sc("1:2.3", 21, {"CC":1.91,"C":1.26,"G#":0.96}, "37228-37273", "circumferences 6.01, 3.95, 3.01"),
   mouth_width="1/4", cut_up="not stated", harmonic_bridges=False,
   tone="like the two preceding stops, slightly softer than the Octave Quint",
   quote="L37275: 'The mouths to be flattened one-fourth the circumference of the pipes.'",
   flags=["CC printed 'i-pi' = 1.91 (6.01/pi); third note printed 'GS' = G# (21st pipe, = half CC)"])
st(num=10, name="Grand Cornet", division=F1, subdivision=2, swell_box=1, footage=None, ranks=5, material="spotted-metal",
   pipe_form="compound (five complete ranks, no breaks stated)",
   compound_ranks=[
     {"rank":1,"name":"Rohrflote","pitch_ft":4,"scale":"not given","level":"flute organ-tone of medium strength in lowest octave, gradually and slightly decreasing upward until perceptibly softer at c4"},
     {"rank":2,"name":"Twelfth","pitch_ft":2+2/3,"scale":"medium-scaled pipes","level":"pure organ-tone subordinate to the Rohrflote, correspondingly reduced in strength upwards"},
     {"rank":3,"name":"Fifteenth","pitch_ft":2,"scale":"two pipes smaller than the Twelfth","level":"slightly softer than the Twelfth, similarly reduced upwards"},
     {"rank":4,"name":"Seventeenth","pitch_ft":1.6,"scale":"small scale","level":"pure organ-tone of the strength of the usual small-scaled Dulciana; reduced upwards so as to be almost inaudible in the top octave"},
     {"rank":5,"name":"Nineteenth","pitch_ft":4/3,"scale":"Dulciana scale","level":"softly voiced, reduced upwards until almost inaudible (in combination) in the top notes"}],
   tone="when properly finished resembles, in the middle octaves, a finely voiced reed; 'This tonality must be obtained.'",
   quote="L37278-37305: 'composed of five complete ranks of pipes' ... 'the stop will yield a tone resembling, in the middle octaves, a finely voiced reed in character.'",
   flags=["Seventeenth printed 'i%' = 1 3/5; Nineteenth printed 'i%' = 1 1/3; Twelfth '2%' = 2 2/3"])
st(num=11, name="Double Trumpet", division=F1, subdivision=2, swell_box=1, footage=16, material="two lower octaves stout zinc, remaining three octaves spotted-metal",
   pipe_form="reed", reed={"resonators":"of the usual form, medium scale","tongues":"not stated","shallots":"not stated"},
   tone="clear, strong enough to be effective in a crescendo; in tenor and higher octaves must not dominate the unison Trumpet",
   quote="L37967: 'The resonators, of the usual form, to be of medium scale: the two lower octaves to be of stout zinc and the remaining three octaves of spotted-metal.'",
   flags=["footage in stop-list column garbled ('6 Feet'); 16 ft from the detail heading"])
st(num=12, name="Trumpet", division=F1, subdivision=2, swell_box=1, footage=8, material="spotted-metal", pipe_form="reed",
   reed={"resonators":"scale sufficiently large to yield the volume required (form not stated)","tongues":"not stated","shallots":"not stated"},
   tone="bright and full, like the orchestral Trumpet played forte; the dominant brass-toned manual stop",
   quote="L37992: 'its scale must be sufficiently large to yield the volume of sound required. All of spotted-metal.'",
   flags=["footage missing from the OCR stop list; 8 ft from detail heading"])
st(num=13, name="Clarion", division=F1, subdivision=2, swell_box=1, footage=4, material="spotted-metal", pipe_form="reed (an Octave Trumpet)",
   reed={"resonators":"not stated","tongues":"not stated","shallots":"not stated"},
   tone="resembles the Trumpet but much softer; avoid coarseness or too great assertiveness",
   quote="L37997: 'As this stop is, strictly considered, an Octave Trumpet, its voice must resemble, but be much softer than that of the Trumpet.'",
   flags=["footage missing from the OCR stop list; 4 ft from detail heading"])

# ---------------- SECOND ORGAN, 1st subdivision, box 2
st(num=14, name="Lieblichgedeckt", division=F2, subdivision=1, swell_box=2, footage=16, material="wood: CC to b(?) clear white pine, hardwood mouths/caps; c(?) to c4 mouthed sides mahogany or maple, caps the same",
   pipe_form="stopped",
   scale=sc("1:2.66", None, {"CC":{"width":4.10,"depth":4.62},"C":{"width":2.51,"depth":2.84},"F":{"width":2.05,"depth":2.31},"c4":{"width":0.35,"depth":0.40}}, "37847-37867",
     "halving pipe not stated; F = half CC (18th pipe)"),
   tone="medium power, sweet and singing, inclining to covered-flute intonation; must not dominate the subdivision's unisons",
   voicing_notes="no mouth/cut-up details given",
   quote="L37844: 'must not be blown and voiced to dominate assertively over the unison voices of the Subdivision in which it is placed.'",
   flags=["C printed '2-si' = 2.51; F printed '20s' = 2.05; c4 '0-3S' = 0.35; material break printed 'CC to b^' / 'c' to c*' - octave superscripts illegible"])
st(num=15, name="Geigenprincipal", division=F2, subdivision=1, swell_box=2, footage=8, material="spotted-metal", pipe_form="open cylindrical",
   scale=sc("1:2.66", 18, {"CC":4.62,"C":2.84,"F":2.31,"c4":0.40}, "37319-37328",
     "ONLY circumferences survive in the OCR (14.52, 8.92, 7.26, 1.26); diameters reconstructed as circ/pi; note labels lost, assigned CC, C, F, c4 by the halving rule (all fit)"),
   mouth_width="2/7", cut_up="height necessary to obtain the tone required", harmonic_bridges=False,
   tone="old English Diapason and Viol blended; string quality markedly subordinate, enough for a bright singing tone good with flutes",
   quote="L37330: 'Mouths to be flattened two-sevenths the circumference of the pipes, and of the height necessary to obtain the tone required.'",
   flags=["diameters and note labels reconstructed"])
st(num=16, name="Lieblichgedeckt", division=F2, subdivision=1, swell_box=2, footage=8, material="wood: CC-B clear white pine, hardwood mouths/caps; c1-c4 mouthed sides mahogany or maple; c1-c4 may be metal pipes",
   pipe_form="stopped",
   scale=sc("1:2.3", 21, {"CC":{"width":2.20,"depth":3.21},"C":{"width":1.44,"depth":2.12},"G#":{"width":1.10,"depth":1.60},"c4":{"width":0.26,"depth":0.40}}, "37876-37887"),
   tone="like the 16' but decidedly more powerful; with the Geigenprincipal asserts the subdivision's unison pitch",
   voicing_notes="no mouth/cut-up details given",
   quote="L37876: 'The scale to be to the ratio 1:2.3, halving on the twenty-first pipe'",
   flags=["third row printed 'Gt' = G# (21st pipe)"])
st(num=17, name="Lieblichflote", division=F2, subdivision=1, swell_box=2, footage=4, material="spotted-metal",
   pipe_form="not stated (metal flute)",
   scale=sc("1:2.66", None, {"CC":2.05}, "37622-37624"),
   tone="bright flute organ-tone of medium strength", voicing_notes="no mouth/cut-up details given",
   quote="L37622: 'The diameter of the CC pipe to be 2.05 inches, and the ratio of the scale 1:2.66.'",
   flags=["CC printed '2 05'"])
st(num=18, name="Dolce Cornet", division=F2, subdivision=1, swell_box=2, footage=None, ranks=5, material="spotted-metal",
   pipe_form="compound, five ranks of Dulciana scale",
   compound_ranks="Composition table (breaks CC-BB, C-B, c1-b1, c2-c4) is present but its rank-pitch columns are LOST in the OCR (L37337-37345). Regulation: rank 1 starts with full Dulciana tone, slightly and gradually reduced to the top; each following rank starts slightly softer than the one before and is graduated upward the same way; rank 5 starts softer than rank 4.",
   breaks=["CC-BB","C-B","c1-b1","c2-c4"],
   tone="harmonic-corroborating mixture; regulation of great importance",
   quote="L37334: 'This stop to be composed of five ranks of pipes of Dulciana scale as here given'",
   flags=["rank pitches per break not recoverable from this OCR; Audsley's other Dolce Cornet tables in the book (L5567, L15485, L18304) have different breaks and are not this one"])

# ---------------- SECOND ORGAN, 2nd subdivision, box 3
st(num=19, name="Dulciana", division=F2, subdivision=2, swell_box=3, footage=8, material="spotted-metal", pipe_form="open cylindrical",
   scale=sc("1:2.519", 19, {"CC":3.51,"C":2.21,"F#":1.75,"c4":0.35}, "37365-37376", "circumferences 11.03, 6.93, 5.51, 1.09"),
   mouth_width="2/9", cut_up="kept as low as the proper voicing will permit", harmonic_bridges=False,
   tone="pure singing organ-tone, true English Dulciana, absolutely free of string tone",
   quote="L37378: 'The mouths to be flattened two-ninths the circumference of the pipes, and kept as low as the proper voicing will permit.'",
   flags=["third row printed 'F' but the 19th pipe is F# (and the identical Viola da Gamba table reads F#); ratio printed '1 : 2 519'"])
st(num=20, name="Viola da Gamba", division=F2, subdivision=2, swell_box=3, footage=8, material="tin (90% tin, 10% lead)", pipe_form="open cylindrical",
   scale=sc("1:2.519", None, {"CC":3.51,"C":2.21,"F#":1.75,"c4":0.35}, "37462-37494", "same figures as the Dulciana 8'; halving pipe not restated (F# = 19th)"),
   mouth_width="2/9", cut_up="height desirable, with harmonic-bridges, to produce the tone", harmonic_bridges=True,
   tone="rounder, less pungent string than the Violoncello; imitating the old Viola da Gamba / English Bass Viol",
   quote="L37498: 'The mouths to be flattened two-ninths the circumference, and of the height desirable, with the aid of harmonic-bridges, to produce the tone required.'",
   flags=["CC printed '3-Si' = 3.51; F# circ 'S-Si' = 5.51"])
st(num=21, name="Viola d'Amore", division=F2, subdivision=2, swell_box=3, footage=8, material="tin (90/10)",
   pipe_form="conical, top diameter = 1/2 mouth diameter",
   scale=sc("1:2.519 (at the mouth, same as Viola da Gamba)", None, {"CC":3.51,"C":2.21,"F#":1.75,"c4":0.35}, "37503-37508", "mouth diameters as Viola da Gamba; tops half these"),
   mouth_width="not stated", cut_up="not stated", harmonic_bridges=None,
   voicing_notes="tuned a few beats sharp, as directed and approved",
   tone="like the Viola da Gamba but softer and brighter in string quality",
   quote="L37504: 'The pipes to be conical in form, their diameters at top being one-half of those at the mouth.' ... 'The stop to be tuned a few beats sharp'")
st(num=22, name="Orchestral Clarinet", division=F2, subdivision=2, swell_box=3, footage=8, material="spotted-metal", pipe_form="reed",
   reed={"resonators":"not described (Corno di Bassetto's cylindrical tubes are 'of larger scale than those of the latter stop', implying cylindrical here too, not stated)","regulating":"adjustable regulating slides","tongues":"not stated","shallots":"not stated"},
   tone="strictly imitative of orchestral Clarinets; rather brighter and clearer than usual organ Clarinets",
   quote="L37983: 'It is desirable that the voice of this stop should be rather brighter and clearer than that which commonly obtains in the Clarinets usually made.'")
st(num=23, name="Vox Humana", division=F2, subdivision=2, swell_box=3, footage=8, material="metal (stop list)", pipe_form="reed",
   reed="all details of formation and voicing left to the skill of the voicer; must be approved by the Architect",
   tone="(imitation of the human voice; Audsley calls it insuperably difficult)",
   quote="L38014: 'all details respecting the formation and voicing of the Vox Humana must be left to the skill of the voicer.'")

# ---------------- THIRD ORGAN, 1st subdivision, box 2
st(num=24, name="Dolce", division=F3, subdivision=1, swell_box=2, footage=8, material="spotted-metal",
   pipe_form="inverted conical (top/mouth diameter ~1.26)",
   scale=sc("1:2.519", 19, {"CC":{"mouth":2.90,"top":3.65},"C":{"mouth":1.82,"top":2.30},"F#":{"mouth":1.45,"top":1.82},"c4":{"mouth":0.29,"top":0.36}}, "37385-37418"),
   mouth_width="2/9", cut_up="cut low", harmonic_bridges=False,
   tone="delicate, inclining toward string quality (unlike the Dulciana's pure organ-tone)",
   quote="L37387: 'The pipes to be inverted conical, their diameters being larger at top than at the mouth.' L37420: 'The mouths to be flattened two-ninths the circumference and to be cut low.'",
   flags=["ratio printed '1-519' = 1:2.519; top CC '3-6S' = 3.65; F# printed 'Ffl'; swell-box printed 'No. z' for this subdivision, read as 2"])
st(num=25, name="Flauto d'Amore", division=F3, subdivision=1, swell_box=2, footage=8, material="wood: CC-B clear white pine, hardwood mouths/caps; c1-c4 mouthed sides mahogany or maple; top octave may be metal, stopped",
   pipe_form="half-covered (pierced stoppers)",
   scale=sc("1:2.519", None, {"CC":{"width":2.05,"depth":2.58},"C":{"width":1.29,"depth":1.62},"F#":{"width":1.02,"depth":1.29},"c4":{"width":0.20,"depth":0.26}}, "37914-37926", "halving pipe not stated (F# = half CC => 19th)"),
   tone="delicate singing flute, about the strength of the Dolce 8'", voicing_notes="no mouth/cut-up details given",
   quote="L37928: 'The pipes to be \"half-covered,\" having pierced stoppers.'")
st(num=26, name="Orchestral Flute", division=F3, subdivision=1, swell_box=2, footage=4, material="wood: lower pipes white pine or straight-grained spruce fronted with maple; harmonic pipes maple throughout; metal may replace wood in the top octave",
   pipe_form="open wood, CC-E ordinary length; harmonic double-length from F to c4",
   scale=sc("not stated", None, {"F":{"width":1.13,"depth":1.39}}, "37933-37945"),
   mouth_width="circular mouths, splayed inside (harmonic pipes)", cut_up="not stated", harmonic_bridges=False,
   voicing_notes="caps with wedge-shaped under-pieces to direct the wind-stream obliquely across the mouth; builder free to suggest improvements",
   tone="close imitation of the orchestral flute",
   quote="L37940: 'The mouths of these harmonic pipes to be circular and splayed inside. The caps to have wedge-shaped under pieces, so as to direct the wind-stream obliquely across the mouth.'")
st(num=27, name="Orchestral Piccolo", division=F3, subdivision=1, swell_box=2, footage=2, material="metal (stop list; spotted-metal by the general rule)",
   pipe_form="harmonic double-length from tenor C to c4",
   scale=sc("1:2.66", None, {"CC":1.47}, "37528-37531"),
   tone="clear and liquid, not unduly assertive", voicing_notes="no mouth/cut-up details given",
   quote="L37529: 'The pipes to be double length - harmonic - from tenor C to c4. The diameter of the CC pipe to be 1.47 inches, ratio 1:2.66.'",
   flags=["CC printed '147' = 1.47"])
st(num=28, name="Orchestral Oboe", division=F3, subdivision=1, swell_box=2, footage=8, material="spotted-metal", pipe_form="reed",
   reed="left to the voicer: 'it is undesirable to give any suggestions here'",
   tone="satisfactory imitation of the orchestral oboe",
   quote="L38004: 'As voicers of any special skill have their own methods of forming and voicing the pipes of this stop, it is undesirable to give any suggestions here'")

# ---------------- THIRD ORGAN, 2nd subdivision, box 3
st(num=29, name="Minor Principal", division=F3, subdivision=2, swell_box=3, footage=8, material="spotted-metal", pipe_form="open cylindrical",
   scale=sc("1:2.66", 18, {"CC":5.24,"C":3.21,"F":2.62,"c4":0.45}, "37425-37436", "circumferences 16.46, 10.08, 8.23, 1.42"),
   mouth_width="1/4 or 2/9, as found best", cut_up="not stated", harmonic_bridges=False,
   tone="Diapason character with slight horn-like intonation and enough brightness to tell in a swell-box",
   quote="L37438: 'The mouths to be flattened one-fourth or two-ninths the circumference, as may be found best for the production of the desired tonality.'",
   flags=["CC printed 'S-24' = 5.24"])
st(num=30, name="Violoncello", division=F3, subdivision=2, swell_box=3, footage=8, material="tin (90%)", pipe_form="open cylindrical",
   scale=sc("1:2.519", 19, {"CC":2.48,"C":1.56,"F#":1.24,"c4":0.24}, "37446-37456",
     "only CC diameter printed (2.48, circ 7.78); remaining rows have circumferences only (4.91, 3.89, 0.75) and no labels: diameters circ/pi, labels assigned C, F#, c4 by the halving rule (all fit)"),
   mouth_width="left to the voicer", cut_up="left to the voicer", harmonic_bridges=True,
   tone="as strongly imitative of the orchestral Violoncello as possible",
   quote="L37458: 'The mouths to be of the width and height considered most suitable by the voicer, and to be furnished with harmonic-bridges.'",
   flags=["C, F#, c4 diameters reconstructed"])
st(num=31, name="Concert Violin", division=F3, subdivision=2, swell_box=3, footage=8, material="tin (90/10)", pipe_form="open cylindrical, slotted for tuning",
   scale=sc("1:2.13", 23, {"CC":2.05,"C":1.40,"A#":1.03,"c4":0.31}, "37512-37521",
     "CC printed '2-os' = 2.05 (circ 6.44); other rows circumference only (4.41, 3.22, '078'), unlabeled. Diameters circ/pi; labels C, A# (23rd pipe), c4 assigned by the halving rule. The last circumference '078' read as 0.98 (rule gives 0.975; 0.78 fits nothing)."),
   mouth_width="left to the voicer", cut_up="left to the voicer", harmonic_bridges=True,
   voicing_notes="pipes slotted for tuning; slow diminution (ratio 1:2.13) for fulness in the treble",
   tone="as closely imitative of the orchestral Violin as possible; most important of the string group",
   quote="L37513: 'The scale to be to the ratio 1:2.13 - halving on the twenty-third pipe. This comparatively slow diminution tends to secure a desirable fulness in the treble octaves.'",
   flags=["C, A#, c4 reconstructed; c4 circ 0.78 corrected to 0.98"])
st(num=32, name="Corno di Bassetto", division=F3, subdivision=2, swell_box=3, footage=8, material="spotted-metal", pipe_form="reed",
   reed={"resonators":"cylindrical, larger scale than the Orchestral Clarinet's","regulating":"adjustable regulating slides","tongues":"not stated","shallots":"not stated"},
   tone="same quality as the Orchestral Clarinet but much greater body and richness",
   quote="L37988: 'Its resonant tubes to be cylindrical, and of larger scale than those of the latter stop.'")
st(num=33, name="Contrafagotto", division=F3, subdivision=2, swell_box=3, footage=16, material="resonators CC to b(?) yellow pine, as thin as suitable; c(?) to c4 zinc",
   pipe_form="reed",
   reed={"resonators":"inverted conical, small scale; top of the CC resonator not to exceed 4-and-a-fraction inches square (wooden, square section)","tongues":"not stated","shallots":"not stated"},
   tone="as imitative as practicable of the orchestral contrabassoon; careful voicing and regulation",
   quote="L37975: 'The resonators to be inverted conical in form and of small scale, the top of that of the CC pipe not to exceed 4% inches square.'",
   flags=["CC top printed '4%' - a fraction of 4 inches, fraction illegible; wood/zinc break printed 'CC to b'' / 'c' to c'' - octave superscripts illegible"])

# ---------------- PEDAL
st(num=34, name="Double Principal", division=P, footage=32, material="wood: clear white pine, not less than 1-and-a-fraction in thick at CCC; mouths, caps, harmonic-bridges hard wood. Lower octave planted in the gallery case area.",
   pipe_form="open wood",
   scale=sc("1:2.66", None, {"CCC":{"width":11.40,"depth":14.52},"CC":{"width":6.97,"depth":8.88},"FF":{"width":5.70,"depth":7.26},"G":{"width":3.22,"depth":4.10}}, "37628-37641", "inside measurements; FF = half CCC (18th pipe)"),
   harmonic_bridges=True,
   tone="full and round, leaning to string quality from the harmonic-bridges, which also aid promptness of speech",
   quote="L37629: 'full and round with a leaning toward a string quality, created by the application of harmonic-bridges, which also aid the promptness of speech.'",
   flags=["ratio printed 'I-2-66'; FF width 'S-70' = 5.70; G width printed ''322' = 3.22; thickness printed '1%' (fraction illegible)"])
st(num=35, name="Grand Principal", division=P, footage=16, material="wood: clear white pine, not less than 1-and-a-fraction in thick at CCC; mouths and caps hard wood",
   pipe_form="open wood", pipes=44,
   scale=sc("printed 'i: i-\\/8' (reads as 1:sqrt8)", None, {"CCC":{"width":10.08,"depth":12.84},"CC":{"width":6.18,"depth":7.88},"FF":{"width":5.04,"depth":6.42},"G":{"width":2.97,"depth":3.78},"g1":{"width":1.81,"depth":2.31}}, "37646-37677",
     "inside measurements. CCC->CC->FF follow 1:2.66 (halving on 18th) exactly, not 1:sqrt8 (which halves on the 17th); G and g1 are ~4-5% larger than the 1:2.66 rule gives (2.85, 1.74). Printed figures kept."),
   tone="pure organ-tone, sonorous and prompt",
   quote="L37647: 'To comprise 44 pipes, to allow the Grand Octave, 8 ft., to be derived from it.'",
   flags=["ratio OCR doubtful (sqrt8 vs dimensions fitting 2.66); CCC width printed 'io-c8' = 10.08"])
st(num=36, name="Contra-Basso", division=P, footage=16, material="wood: CCC-EE clear white pine with hardwood mouths, caps, harmonic-bridges; FF-g1 maple fronts, caps and harmonic-bridges maple",
   pipe_form="open wood", pipes=44,
   scale=sc("1:2.66", None, {"CCC":{"width":5.70,"depth":7.26},"CC":{"width":3.48,"depth":4.44},"FF":{"width":2.85,"depth":3.63},"G":{"width":1.61,"depth":2.05},"g1":{"width":0.98,"depth":1.25}}, "37682-37731", "inside measurements; all fit halving on 18th pipe"),
   harmonic_bridges=True,
   tone="orchestral: Contrabass in the lower register, Violoncello in the higher",
   quote="L37733: 'The pipes from CCC to EE to be of clear white pine, with mouths, caps, and harmonic-bridges of hard wood.'")
st(num=37, name="Dulciana", division=P, footage=16, material="zinc (stout) bodies and feet; lips and languids spotted-metal of substantial thickness; toes thick spotted-metal",
   pipe_form="open cylindrical", pipes=44,
   scale=sc("1:2.519", 19, {"CCC":6.26,"CC":3.94,"FF#":3.13,"G":1.89}, "37533-37586", "circumferences 19.66, 12.38, 9.83, 5.95"),
   mouth_width="2/9", cut_up="not stated", harmonic_bridges=False,
   voicing_notes="if used in the organ-front, finished like the displayed pipes (French mouths)",
   tone="like the Second Organ Dulciana 8' and a little fuller",
   quote="L37588: 'The mouths to be flattened two-ninths the circumference of the pipes'",
   flags=["CCC printed '626' = 6.26; third row printed 'FF' but is the 19th pipe FF# (= half CCC)"])
st(num=38, name="Bourdon", division=P, footage=16, material="wood: clear white pine thick enough for steady tone and stopper pressure; mouths and caps hard wood",
   pipe_form="stopped",
   scale=sc("1:2.66", None, {"CCC":{"width":7.26,"depth":9.25},"CC":{"width":4.46,"depth":5.68},"FF":{"width":3.63,"depth":4.62},"G":{"width":2.06,"depth":2.62}}, "37737-37791", "inside measurements"),
   tone="smooth, sonorous; first upper partial slightly audible with the prime; a unison bass of medium strength",
   quote="L37738: 'with its first upper partial slightly audible along with the dominant prime'",
   flags=["CCC depth printed '9-2S' = 9.25; CC width '^4-46' = 4.46"])
st(num=39, name="Grand Octave", division=P, footage=8, pipe_form="derived (from No. 35)", material="wood (from No. 35)", voicing_notes="no details given")
st(num=40, name="Dolce", division=P, footage=8, pipe_form="derived (from No. 37)", material="zinc/metal (from No. 37)", voicing_notes="no details given")
st(num=41, name="Violoncello", division=P, footage=8, pipe_form="derived (from No. 36)", material="wood (from No. 36)", voicing_notes="no details given")
st(num=42, name="Compensating Mixture", division=P, footage=None, ranks=3, material="spotted-metal",
   pipe_form="compound, full-scaled Principal pipes (open cylindrical)",
   scale=sc("1:sqrt8 (=1:2.828)", 17, {"rank1 CCC":4.10,"rank2 CCC":3.03,"rank3 CCC":2.44}, "37599-37618", "CCC diameters of each rank; they fit 1:sqrt8 exactly (4.10 x 2^-7/16 = 3.03, x 2^-12/16 = 2.44)"),
   compound_ranks=[
     {"rank":1,"name":"Super-Octave","pitch_ft":4,"compass":"CCC-G, 32 notes","CCC_diameter":4.10,"level":"at CCC equal to the tenor C pipe of the Grand Principal 8'; decreasing upward until at G not much louder than an ordinary Dulciana pipe of that pitch"},
     {"rank":2,"name":"Nineteenth","pitch_ft":2+2/3,"compass":"CCC-D, 27 notes","CCC_diameter":3.03,"level":"at CCC equal to the corresponding pipe of the Grand Principal 8'; decreasing as rank 1"},
     {"rank":3,"name":"Twenty-second","pitch_ft":2,"compass":"CCC-GG, 20 notes","CCC_diameter":2.44,"level":"at CCC equal to the corresponding pipe of the Grand Principal 8'; decreasing as rank 1"}],
   breaks="no repeats: ranks drop out (rank 3 ends at GG, rank 2 at D, rank 1 runs the full compass) - the 'compensating' design",
   tone="pure organ-tone, graduated in strength as proper in all Mixtures",
   quote="L37600: 'three ranks of full-scaled Principal pipes, yielding pure organ-tone ... ratio 1:sqrt8 - halving on the seventeenth pipe.'",
   flags=["Nineteenth footage printed '2%' = 2 2/3; rank-2 CCC printed '3 03'"])
st(num=43, name="Trombone", division=P, footage=16, material="resonators stout zinc or white pine, as the voicer decides (stop list: Metal)",
   pipe_form="reed",
   reed={"resonators":"of the usual form, ample scale","tongues":"not stated","shallots":"not stated","speech":"every means to secure prompt speech"},
   tone="full and sonorous, like the orchestral Bass Trombone played by a master just short of fortissimo; no extreme blare",
   quote="L37958: 'The resonators, of the usual form, to be of ample scale, and constructed of stout zinc or white pine, as the voicer may decide'")
# Auxiliary pedal
for n, name, src, box in [(44,"Lieblichgedeckt",14,2),(45,"Double Trumpet",11,1),(46,"Contrafagotto",33,3)]:
    st(num=n, name=name, division=AP, footage=16, pipe_form=f"derived (from No. {src})", material=None,
       voicing_notes=f"no details given; the Auxiliary Pedal is headed 'Expressive' - its source No. {src} stands in swell-box {box} (inference; the box is not named for the derived stop)")

for s in R:
    s["wind_inches"] = W[s["division"]]
    if s["division"] in (P, AP): s["subdivision"] = None
    s["pipes"] = s["pipes"]  # unchanged
    if s["pipes"] is None and s["division"] in (F1,F2,F3): s["pipes"] = "61 per rank (compass CC-c4, not restated per stop)" if not str(s["pipe_form"]).startswith("derived") else None
    if s["division"] == P and s["pipes"] is None and not s["pipe_form"].startswith("derived"):
        s["pipes"] = "32 (compass CCC-G) unless stated" if s["num"] != 42 else "32+27+20 = 79"
    if s["material"] is None and s["num"] in (44,45,46):
        s["material"] = {44:"wood (from No. 14)",45:"zinc/spotted-metal (from No. 11)",46:"yellow pine/zinc resonators (from No. 33)"}[s["num"]]

out = {
 "source": {"file": SRC, "lines": "36377-38030", "work": "G. A. Audsley, The Organ of the Twentieth Century (1919), Specification of the Grand Organ, Church of Our Lady of Grace, Hoboken NJ (Audsley system, quintuple expression)"},
 "conventions": {
   "notes": "CC = 8ft C (lowest manual note); C = tenor C; c1..c4 = middle C .. top C of the 61-note manual (OCR shows c', c*, c^). Pedal: CCC = 16ft C, G = top (32 notes), g1 = top of the 44-pipe extended ranks.",
   "ratio": "Audsley's scale ratio is the cross-section area ratio of a pipe to its octave: 1:2.66 halves diameter on the 18th pipe, 1:2.519 on the 19th, 1:2.3 on the 21st, 1:2.13 on the 23rd, 1:sqrt8 on the 17th. Every legible table was checked against its rule and against circumference = pi x diameter.",
   "default_material": "spotted-metal = 45 tin / 55 lead, sp. gr. 9.06 (L37005); 'tin' = 90% tin / 10% lead (L37007, L37500)",
   "compass": "manuals CC-c4, 61 notes; pedal CCC-G, 32 notes",
   "wind": {"First Organ": 4.0, "Second Organ": 3.0, "Third Organ": 4.5, "Pedal": 5.0, "source_lines": "36683-36686", "flag": "Third printed '4%' read as 4 1/2 (fraction illegible); Pedal printed 'S' read as 5; Auxiliary Pedal pressure not stated (its pipes are the manual stops'), set to Pedal value in the stop entries only as a placeholder - really that of the source division"},
   "general_scaling_clause": "L37033: all stops to scales given or approved by the Architect; L37046: compound stops' ranks accurately adjusted in relative strength as instructed by the Architect",
   "displayed_pipes": "mouths of all displayed speaking and dummy pipes of the French form (L37020)",
   "not_mentioned_anywhere": "nicking, ears, beards, languid detail, reed tongues, shallots, reed weights; mouth/cut-up for most wood stops"},
 "stops": R,
 "accessories": {
   "couplers": [
     "1. Second Organ 1st Subdivision to First Organ, Unison",
     "2. Second Organ 2nd Subdivision to First Organ, Unison",
     "3. Second Organ 1st Subdivision to First Organ, Octave",
     "4. Third Organ 1st Subdivision to First Organ, Unison",
     "5. Third Organ 2nd Subdivision to First Organ, Unison",
     "6. Third Organ 2nd Subdivision to First Organ, Sub-octave",
     "7. Third Organ 1st Subdivision to Second Organ, Unison",
     "8. Third Organ 2nd Subdivision to Second Organ, Unison",
     "9. First Organ 1st Subdivision to Pedal",
     "10. First Organ 2nd Subdivision to Pedal",
     "11. Second Organ 1st Subdivision to Pedal",
     "12. Third Organ 2nd Subdivision to Pedal"],
   "tremolants": {
     "I": "listed after Vox Humana in the Second Organ 2nd Subdivision (swell-box 3)",
     "II": "listed after Orchestral Oboe in the Third Organ 1st Subdivision (swell-box 2)",
     "III": "listed after Contrafagotto in the Third Organ 2nd Subdivision (swell-box 3)",
     "note": "The text places each Tremolant in a subdivision's list; it does not say what each acts on beyond that. The First Organ and Second Organ 1st Subdivision have none. Each has a double-acting thumb-piston (A, B, C) placed right of its group of combination pistons (L36765-36774). Roman numerals I/II/III read from the OCR's number column (L36514, 36560, 36569).",
     "source_lines": "36551, 36592, 36613, 36765-36774"},
   "expression_levers": ["Balanced expression lever to swell-box 1 (First Organ 2nd Subdivision)",
                         "Balanced expression lever to swell-box 2 (Second Organ 1st Sub. and Third Organ 1st Sub.)",
                         "Balanced expression lever to swell-box 3 (Second Organ 2nd Sub. and Third Organ 2nd Sub.)",
                         "Levers of cast malleable iron faced with beech or other hard wood, shaped to the foot, centrally over the pedal clavier, spaced so one foot can work two adjoining levers at once (L36880-36885)"],
   "crescendo": "Crescendo lever operating on Full Organ from the First Clavier; formed like the expression levers, at a convenient angle toward the right end of the pedal clavier (L36784, 36883-36886)",
   "foot_levers": ["Open all swell-boxes", "Close all swell-boxes", "Double-acting lever for First Organ to Pedal coupler"],
   "divisional_pistons": "Pairs of thumb-pistons (on/off) for each of the five expressive subdivisions... specifically: First Organ 2nd Sub.; Second Organ 1st and 2nd Subs.; Third Organ 1st and 2nd Subs.; beneath their claviers (L36723-36745)",
   "adjustable_combinations": "First Organ 1-4 + 0 (with Pedal and manual-to-pedal coupler); Second and Third Organs 1-5 + 0 each (with Pedal and couplers); settable from the bench (L36747-36763)",
   "swell_boxes": {
     "walls": "back, sides and tops clear yellow pine; frames 6 in wide and 1-and-a-fraction in thick finished (printed 'i}i', likely 1 1/2 or 1 1/4); filled with double panels (fraction-of-an-inch thick, printed '%', likely 3/4 or 5/8), rebated to frames, leathered, screwed on, flush inside and out, a layer of coarse felt between the panels (a section drawing accompanied, not in OCR)",
     "shutters": "vertical; finest light clear white pine built up against warping; double-rebated and felted edges; pivoted on steel centers in gun-metal sockets; varnished both faces",
     "paint": "inside: three coats hard-drying white-lead oil paint, one coat white enamel, one coat best oil varnish, applied with boxes in place; outside: sized and three coats durable exterior oil varnish",
     "access": "access for tuning must not impair the sound-resisting walls",
     "contents": {"1":"First Organ 2nd Subdivision (Nos. 6-13)","2":"Second Organ 1st Sub. (14-18) and Third Organ 1st Sub. (24-28)","3":"Second Organ 2nd Sub. (19-23) and Third Organ 2nd Sub. (29-33)"},
     "source_lines": "36930-36963",
     "flag": "Third Organ 1st Subdivision's box printed 'No. z', read as 2"},
   "action": "tubular-pneumatic throughout; detached console facing the organ (L36826, 36841)"
 }
}
p = "examples/audsley_hoboken.json"
json.dump(out, open(p,"w"), indent=1, ensure_ascii=False)
print(len(R), "stops")
