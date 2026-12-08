# The German organ (GM 19 bank 42): Piteå's layout, built from Töpfer. Research, 2026-12-08

Ben, 2026-12-08: the church organ (19.0) took its stop arrangement from the Grönlund organ at Piteå but its
pipes from Audsley; "can we find other documents for that organ, or a similar German one?" His choices:
**Piteå's full layout, as a new organ**, and **Töpfer throughout**. 19.0 is not touched.

- Layout (facts of the organ, read from a definition file of it; no recording read, nothing fitted, the
  builder not asked): III/P, 35 stops; Pedal 32 notes, manuals 61; ten couplers (three at 16', one at 4');
  tremulants on Positiv and Swell; the Swell enclosed.
- Pipes: J. G. Töpfer, *Lehrbuch der Orgelbaukunst*, Zweiter Theil (Weimar: Voigt, 1855). Public domain.
- Files: `examples/toepfer_tables.json` (general tables), `examples/toepfer/readings/*.json` (the stop
  chapters as read), `examples/toepfer_check.py` (the gate), `examples/german_organ_spec.py` ->
  `examples/german_organ.json` (the organ), `fluepipe_sim.toepfer_stops()` (the constructions).

## Where the book is, and how it was read
- Bayerische Staatsbibliothek scan `bsb10599618` (Theil 2). Its text layer per image
  (`api.digitale-sammlungen.de/ocr/bsb10599618/<image>`), the page image by IIIF. Printed page + 34 =
  image in the first Abtheilung, + 52 from p. 468. `examples/toepfer/fetch.py` fetches; `hocr_text.py` and
  `cols.py` read (untrusted downloads: `python3 -I`, a directory of their own, never committed).
- The library marks its scans NoC-NC (no copyright, non-commercial use only). Nothing of the scan is kept
  in the repository or shipped: only the book's figures, which are facts of an 1855 text.
- The text layer drops fractions and scrambles table columns. Every table figure was read on the page
  image; long columns were taken from the text layer and then every figure that broke the table's own
  arithmetic was read on the image. A printed misprint is kept AS PRINTED and listed with what the table's
  rule implies; an unreadable cell is null. Nothing is filled from a formula.
- `toepfer_check.py` holds each table to what the book says of it: § 173 to 1 : sqrt(8) from c1 = 27 lines
  (circumference pi d, mouth a quarter of it, square side the square of equal area); §§ 181-185's ratios
  to their fractions; § 186 to a quarter of the diameter; § 211 to halving in four octaves; § 303 to its
  two ends; the 31 stop tables to their numbered tones in §§ 388, 420, 455. 0 wrong, 2026-12-08.

## Units
- Weimar lines, decimal. § 402 (p. 504): 42 Weimar lines = 27.4 Swiss lines; § 398 (p. 495): a Swiss line
  is 3 mm. So a Weimar line is 1.957 mm (§ 399 gives the ratio as 1000 : 1532). Zoll = 12 lines.
- Air quantities: Weimar cubic inches a second. The reed chapters' gauge is Still's micrometer (one turn
  = 1.154 lines = 100 numbers, p. 691).
- The modern Normalmensur (155.5 mm at 8' C) is NOT a check: Töpfer's own normal scale has 76.37 lines
  (149.5 mm) there.

## How his scales work
- Three numbered normal series, each 121 tones, tone 61 the diameter 27 lines in all three; a stop's pipes
  are named by tone number, twelve numbers an octave. The dimension doubles in 16 numbers on 1 : sqrt(8)
  (§ 388), 17 on 1 : 2 2/3 (§ 420), 18 on 1 : 2,5 (§ 455) -- the ratios are of cross-sections an octave apart.
- A square wooden pipe's side is the square of the tone's equal area: its tone's diameter is the circle of
  its area.
- Cut-up as a fraction of the DIAMETER (§ 180: with the mouth a quarter of the round this is the cut-up's
  area over the cross-section): Principals 1/4, 2/9, 1/5 (§ 181); narrow stops 1/5-1/6 (§ 182); Gedackte
  and flutes 1/3 (§ 183); wide Quints, Terzen, Cornett 1/5-1/6 (§ 184).
- Windway ("Abstand des Kerns", "Kernlücke") in lines, a column of each stop's table; it halves only every
  four octaves (§ 210). The columns stop at c4 or c5.
- The wind: 35 Grad = 42 lines of water in the bellows (§ 402), 30 to 40 as the tone wants (p. 507).

## A finding: his wind at the mouth
Each stop's air quantity through its windway (languid distance x mouth width) is a sheet speed. Over
every table read it is nearly ONE speed: 25-30 m/s, most stops 28 (the bellows' 806 Pa could give 36.6):
his losses at the hole and in the channels, §§ 300-303, 461. So the book fixes the pressure behind the
windway (about 480 Pa) and the toe is not a voicing variable in it. `german_organ.json` carries each
stop's `sheet_speed_m_s` and `mouth_pressure_pa`; the constructions take them and close no toe by rule.
The Ising numbers this implies: Principals 2.1-2.8, narrow Principal and the compound stops 2.7-3.4,
stopped pipes 1.4-2.5 (the Quintatön 2.4-3.2), the Gamba with its front plates 4.0-4.4.

## Named, because the book does not give it (see "choices" in german_organ.json: 20)
- Not in Töpfer: Koppelflöte (taken as his Rohrflöte), Cromorne (Dom Bédos' cylinder, whom he cites
  throughout), Oboe (a beating reed under his Fagott/Clarinette cone), harmonic Trumpet (his Trumpet,
  double length from middle c), Voix céleste (a second Gamba, sharp).
- Left open by him: which of two scales the Mixtur and the Cymbel take (§ 476); a three-rank Scharf (his
  Acuta has five to seven ranks, each with a Terz); compound stops above f3.
- The voicer's: the windway above his last printed value (kept at its share of the pipe: on the table's
  ratio carried up, the Principal was silent 2.8-4.7 kHz); the lip's place in the sheet; nicks (his
  Kernstiche not read: none); pitch and temperament (440, equal: not read).
- Reeds: no shallot table and no lower resonator diameter (plates only); his Posaune he prefers as a free
  reed (§ 488): ours beat.

## Built, 2026-12-08 (commit 1ba715c)
- The whole chain ran (bake, wind, levels, regulation, balance): `ui/organs/german.json`,
  `examples/german_bare_tables.json`, `examples/german_regulation.json`, the tables in tonelib.
- Speech is judged by the bake's pitch sweep, not a cold steady solve (which called treble pipes silent
  that the sweep holds). Two stops needed help to start: the Gamba and Voix céleste (front plates: a
  bridge, and reached from the Principal's solution), the Mixtur V (§ 467's scale: reached likewise).
- Reeds: the model has no shallot; on his wide treble resonators the Trumpet went dull from middle c and
  silent from c3 at any foot. So: top and length his at each stop's lowest C, narrowing in 17 semitones
  (his: 41 manual, 27 pedal), the church trumpet's foot, his tongue length as a scale, tongue tuned.
  Cromorne and Oboe are the existing stops on his wind. A named choice; revisit with a shallot.
- Levels are the physics' own (Principal 8 the reference, -34.6 dB). Quiet: Oboe -51.8, Cromorne -49.8,
  Flauto amabile -47.3, Quintatön -44.3, Gamba -44.1. Loud: Oktavbass -30.7, Cornett -30.9.
- Bake notes: the Principal 4's 130.8 and 261.6 Hz keys did not settle (left out of its table); the
  Oktave 2's top key's speech time is a fit artefact.

## Open
- Checks owed: builder_check and organ_layers_check with this organ added; pipe_layers, organ_construct,
  organ_build --check; the silent live comparison 19.42 native against Python; 19.0, 19.40, 19.41 and the
  piano byte-identical to before; the interface tour with a German state. (Done: toepfer_check 0 wrong;
  the native engine compiles with the builder source; i18n 0 missing.)
- Each rank's top keys heard or measured (the Cornett above 4 kHz).
- For Ben's ear: the tour (`examples/german_organ_tour.py`), the 20 choices; whether the Hauptwerk
  Principal wants § 464's half-tone wider option.
