# Flue jet physics: literature numbers (gathered 2026-12-06, for the treble windway rebuild)

Why: the simulator forces W/h ~ 17 everywhere (h 0.023 mm at 8 kHz, Re ~ 50) because its jet grows as
0.4/h capped at e^5; a thick jet over a short cut-up never reaches threshold. Real pipes speak at W/h 3-12.

## Growth and speed against frequency
- Fletcher & Thwaites 1979 (Acustica 42:323, ANU repository), eq. 14, Bickley sinuous mode:
  mu b = 0.74 (1 - exp(-3 k b)) - 0.37 k b, 0.1 <= kb <= 2, k = omega / u (jet wavenumber).
  Max at kb 0.597: mu b 0.396 -> mu_max ~ 0.99 / h with b = 2h/5 (derived). Zero at kb 2.
  Speed: u = 0.65 (J omega)^(1/3) for 0.4 <= kb <= 2 (eq. 15); u = 0.95 (b V omega)^(1/2) for kb <= 0.4
  (eq. 16); take the lower. Rayleigh slab, kl << 1: u ~ (l V omega)^(1/2), mu ~ (k / l)^(1/2).
- Price 2015 (arXiv 1502.02170; the recorder study -- Price, not Ernoult): xi = a (1 - e^(mu W') e^(-i w W'/cp)),
  W' = W + chamfer; Nolle / Mattingly-Criminale dispersion, b = 2h/5; fitted gain g = 0.145 against a
  theoretical 0.58 (chamfers halve it). Speaks at St = f W'/U0 0.07-0.29 (0.21-0.75 jet wavelengths).
  Geometry h 1.09 mm, W 4.83 mm (W/h 4.4).
- Fletcher 1976 (JASA 60:926): mu = alpha w^(2/3) W^(-1/3) V^(-2/3) (exponents partly reconstructed), theory
  alpha 3.15, used 0.2. cosh growth capped when the deflection reaches the jet's width, then 15 degrees.
- Terrien 2014 (arXiv 1402.3143): 0.4/h "reasonable" for h 1 mm, W 10 mm only. de la Cuadra 2007
  (arXiv 0811.0333): cp/U 0.4 laminar (Re 500), 0.3 turbulent (Re 3000).

## Viscous development
- Bickley jet (F&T eqs 11-12, 17, 20): V = 0.4543 (J^2 / nu x)^(1/3) sech^2(y/b); b = 3.635 (nu^2 / J)^(1/3) x^(2/3);
  J = 4 l P0 / rho (top-hat exit, l the half slit); virtual origin x0 ~ 0.14 J^(1/2) l^(3/2) / nu behind the slit.
- Poiseuille exit -> Bickley with b = 2h/5 (Verge 1997). cp decays x^-0.33 laminar, x^-0.53 turbulent.
- Re: recorder 500 laminar, 3000 turbulent; 2D DNS edge tone fragile at 200, robust from 330.

## Real dimensions
- A. Silbermann 1709 4' tenor G: flue 0.7 mm (3/4 metal), cut-up 8-8.5, W/h ~ 12, wall 0.8, 69 mm wind.
- Fisk 4' middle E: flue 0.8, cut-up 6.6 (W/h ~ 8), wall 0.36. Neo-Baroque flue 0.27.
- Fisk 1975: old flues "often as wide as the lip metal thickness, particularly from 1' pitch upward".
- Ising I = (V/f) sqrt(d) / H^(3/2): ~2 optimum, > 3 overblows; H ~ (P d)^(1/3) f^(-2/3). St_H = f H / V ~ 1/4.
- Inference: 8 kHz at 700 Pa -> cut-up ~ 1.1 mm, flue ~ 0.3-0.4 mm, W/h ~ 3, Re ~ 800.
- Not found: top octave of a 2' measured; treble wall thickness; lip-thickness study.

## Nicking, losses, levels
- Nicking cuts HF noise, steadies speech, costs some high harmonics; 5-6 /cm Diapason, 12 Salicional;
  ~90% of Isnard's pipes un-nicked (French classical: none).
- Q ~ 50/40/40 (Fletcher 1976 modes 1-3). Efficiency ~ 1%. Vortex loss -(rho/2)(v/0.6)^2 sgn v (as ours).
- Pykett, Silbermann Principal 8: falls ~6 dB C to c4 (~1.5 dB/octave); Cavaille-Coll Montre nearly flat.

Texts read: Price, Fletcher & Thwaites 1979, Fletcher 1976 (were in the session scratchpad, p/).

## Working findings (2026-12-06)
- A short windway (an organ's: about its metal's thickness long) gives a TOP-HAT jet, not the recorder's
  Poiseuille/Bickley one. Rayleigh's slab jet, sinuous, spatial: (Om - K)^2 tanh K + Om^2 = 0, K = k l,
  Om = w l / V (examples/jet_probe/slab.py). Thin-jet limit K^3 = -Om^2: u = 2 (w l V^2)^(1/3), growth
  1.73 per radian of phase (exact: 1.5 at Om 0.001, 1.2 at 0.03, 1.0 at 0.1); this is Fletcher 1976's law.
- The transit's phase over the cut-up is then theta^3 = pi^2 / I^2, I the ISING number: the voicers' rule
  IS this jet's phase condition. Our fixed cp = 0.4 Uj cannot give it.
- Thick windways on full chest wind need very high cut-ups at I = 2 (C4: W/h 8 -> W 26 mm). The measured
  old pipes (Silbermann I ~ 3.0, Fisk ~ 2.6 on chest pressure) are regulated at the TOE: foot pressure
  below chest pressure. Open-toe neo-Baroque pipes have thin flues (0.27 mm). The toe/flue pressure
  divider is a missing variable above C4.
- First probe (probe1.py: slab law in steady(), W from I = 2 at W/h 8): verge form silent everywhere;
  the displacement ("nolle") form speaks at some keys only, 20-30 dB hotter: gain uncalibrated, and the
  nonlinear cold start is the wrong tool for mapping. Next: the loop's LINEAR gain against form, sign,
  W/h and I, to find the speaking region before any nonlinear solve.
- THE LINEAR MAP (examples/jet_probe/linmap.py, principal, 870 Pa, slab law, gain 1 uncalibrated): the
  DISPLACEMENT forms (the acoustic displacement v / i w carried and grown: "disp-", "nolle+", Fletcher
  1976's "fletcher-") start the pipe ON its mode where the transit is ~pi (half a jet wavelength), Ising
  ~1.05: C4 with a 2 mm windway at W/h 17 (gain 49, +1 c); 8372 Hz with a 0.1 mm windway at W/h 12 (gain 13,
  -4 c), with 0.3 mm at W/h 4-6 (gain 2-6, +-55 c). At Ising ~2 (transit ~2 rad) they speak 50-100 c sharp
  of the passive mode at a gain 3-4 times lower. The velocity form ("verge") with the slab law never
  passes gain 1.5. With a fitted gain ~0.15 (Price 0.145, Fletcher's alpha 0.2 against 3.15) the speaking
  region is Ising ~1-1.75. So: displacement receptivity + the top-hat law speaks with real windways from
  C4 to the top of a 2'. The 2026-12-03 failure of this form was with the Bickley table and cut-ups tuned
  for the velocity form's phase (a quarter period away).
- THE CARRIED + GROWN JET (examples/jetwave.py, jet_probe/probe4.py; 2026-12-06): the jet's deflection at the lip
  = the mouth's acoustic displacement now less that when the jet left (xi (1 - e^(-i phase)): kinematics, no gain
  to fit) + its instability's wave (xi (cosh(growth) - 1) e^(-i phase), saturating at ~3 shear thicknesses),
  growth and phase marched from the flue through the profile's Rayleigh table. Found on its fundamental by
  letting the harmonics in a few at a time (cold harmonic balance wanders to the octave's regime).
  Principal, cut-up 1/4 of the mouth's width at every key, toe closed where Ising > 2.4, 870 Pa chest:
    C2 17.8  C3 16.6  C4 15.3  C5 13.7  C6 12.1  C7 10.1 dB : 1.5 dB an octave, Pykett's Silbermann slope.
    C8 6.5, C9 2.2 with the windway 0.015 D (0.125, 0.076 mm; Re 316, 194);
    C7 11.4, C8 11.1, C9 9.5 with the windway at least 0.25 mm (about the metal's thickness: Fisk) -- the top
    pipe 6 dB under C4 where the old model had it 25 dB under. Ising there comes out 2.1-2.3 by itself.
  Tone: h2 -2..-5 dB, h3 -11..-18, h4 -4..-13: bright; to voice (the wave's ceiling, the lip's flow split).

## State, 2026-12-06 night: FLUE_JET=carried in fluepipe_sim (verge untouched, the organ as built)
Built: jetwave.py (Rayleigh table over profiles, viscous march, turbulence spread named), jet_eta "carried"
(kinematic carry + saturating wave), lip_flow with the marched profile (the windway's own flow x JET_FLOW_G),
geometry's voicer (windway floor WINDWAY_MIN_M, cut-up the stop's share at every key, toe at VOICE_ISING_MAX),
steady()'s harmonic ladder, the bake's cache key. Scans: jet_probe/speech_scan.py.
Holds: every key C2-C9 has a fundamental tone with real windways; level slope ~1.5-1.8 dB an octave with no
gain fitted; the top pipe within ~7 dB of C4; v/Uj 0.06-0.11; onset settles ON the steady tone where it starts.
OPEN (calibration, not yet a voiced organ):
- the loop is near threshold with the windway's own flow (JET_FLOW_G 1): speech 50-90 cycles at C4 (as built
  15), trebles and C2 do not always start from cold. JET_FLOW_G 2.5: C4 28 cycles, but 4-6 makes the bass too
  bright (h3, h4 over h1) and the treble too loud (v/Uj 0.5): one uniform drive gain is not the answer.
- the wave's gain (JET_WAVE_G) hardly moves the speech: the wave saturates within the first e-folds, the rest
  of the build is on the kinematic term's gain.
- the tone is even-heavy (h2 0..-6, h3 -9..-20): the lip's offset wants re-voicing for a flat jet.
- onset()'s explicit stepping blows up above ~4 kHz with the stronger drive (dt).
- the played pitch is +10..+30 cents over the passive mode (physical: the tuner's length should take it).
NEXT: a scored grid (level slope, v/Uj, Pykett's principal ladder, speech 15-30 cycles, cold start at every
key) over JET_FLOW_G, the offset, the cut-up share, TURB_*; then the native port; then every flue rank.

## 2026-12-06, the scans and the calibration taken (examples/jet_probe: grid, grid_read, onset_scan)
- GRID (48 settings, the principal C2-C9; ~/Documents/refs/jet_grid_principal.jsonl): every key has a steady tone at every
  setting but the lip at the sheet's edge on the windway's own flow. Level slope -0.3 to -1.3 dB/octave at cut-up 0.25, -0.8 to
  -1.7 at 0.32 (Pykett's Silbermann: about -1.5). Turbulent spread only moves the bass (+2 dB at C2).
- OVERBLOWING FROM COLD: with the toe at Ising 2.4 the bass (and C4 at stronger flow) starts on its OCTAVE and stays there
  (h2, h4, h6 only) though a ground-tone solution exists. Bédos: "il peut octavier ... le tuyau a trop de vent". Toe closed to
  Ising 1.8 or less: every key takes its ground tone. Taken 1.6.
- THE LIP IN THE SHEET: at the sheet's edge (offset 1.0 of l + d) the tone is a principal's (h2 -4, h3 -10 at C4) but the
  small-signal gain is low: 80-110 cycles, nothing from cold above C7 -- "tardif: la lame de vent ne touche pas assez la lèvre".
  At 0.5 it speaks in 25 cycles and the twelfth leads the octave. Taken 0.75 (LIP_IN_JET).
- WINDWAY (C3-C5, lip 0.85): 0.010 D 9.9 dB, 0.015 D 12.5, 0.022 D 15.6 -- "trop fine: sec et maigre ... foible de son", wider
  fuller. CUT-UP 0.20 / 0.32 / 0.40: 10.5 / 15.8 / 20.5 dB at C3, the upper harmonics falling as it rises.
- THE WAVE'S GAIN (0 to 2) and its ceiling (1 to 6 shear thicknesses) barely move the steady tone: the carried term is the tone.
- FLOW 1.5 (JET_FLOW_G, named): C4 in ~33 cycles; 1.0 in 45-90 and the trebles subcritical; 2.5 pushes h3 over h2 everywhere.
- THE ONSET above 4 kHz blew up: the pipe's instant answer to the drive was a loop without a delay. The drive now lags by the
  jet's transit (carried only). C9 starts in ~40 ms (the foot's fill 12 ms + the pallet).
- RESULT at flow 1.5, lip 0.75, Ising 1.6, his cut-up 0.32: C2 18.4 dB, C4 13.6, C6 11.5, C7 12.5, C8 13.8, C9 14.1; speech
  63 / 33 / 28 / 44 / 63 cycles; every start on the ground tone. (verge: the top pipe 25 dB under C4.)
- STILL OPEN: h3 near h2 in the bass (-5.7 / -5.2 at C2); the pipe's length tuned to the sounding pitch (+10 to +30 cents);
  the lip's thickness from the wall; nicking as early turbulence; the native port (pipesim.cpp); the stopped pipes' cut-ups.
## The sheet's width at the lip (2026-12-06, after Ben: the new jets "much brighter ... too much")
The trial's carried jet stayed a thin whole sheet to the lip: its swing ~10 shear thicknesses, the flow a
square wave (C2: h7-h16 at -13..-22 dB, the twelfth over the octave). Published numbers (search of
2026-12-06; FIG = read off a figure, +-2 dB):
- Fletcher & Douglas 1980 (JASA 68, 767): flow = V0 b (1 + tanh((y0 + a sin wt) / b)); the swing "generally
  comparable with the jet width", fits a/b near 2; the 2nd harmonic is the lip's offset (25 dB of control
  in under 1 mm), odd harmonics maximal at y0 = 0. Lip thickness / bevel: no measured difference.
- Thwaites & Fletcher 1980 (Acustica 45, 175), 1983 (JASA 74, 400): organ-flue replicas fully turbulent
  from "a little below 400 Pa" (Re ~850-1700 on the slit); centre speed C (x - 3h)^-1/2 beyond 3 slit
  widths, half-width linear in x, profile sech^2; wave speed 0.5 of the local centre speed; admittance
  independent of the tip's swing below ~0.7 jet widths, then "complete switching".
- Plane turbulent jets (Bradbury 1965; Gutmark & Wygnanski 1976; recalled, not read): half-velocity
  half-width 0.10-0.11 x, so the sech^2 scale 0.11-0.125 x: ~12 % of the cut-up at the lip.
- Fabre et al. 2012 (Annu. Rev. Fluid Mech. 44): recorders W/h ~4, laminar; organ pipes W/h >> 4 "often
  turbulent".
- Measured diapasons: Otcenasek et al. 2015 (Vienna Talk; Principal 8 B3, anechoic) re h1 (FIG): -5 -19 -23
  -31 -37 -37 -36 -44 -43 -45 -48, ~18 dB per octave of harmonic number. Fletcher, Blackham & Christensen
  1963 (JASA 35, 314; in a hall, FIG): 98 Hz 0 -1 -7 -5 -12 -14 then -34..-46; 392 Hz 0 -4 -14 -18 -37 -31
  -37 -38; 1568 Hz 0 -18 -33 -42. Pykett: upper slope -17 (bass) to -24 dB/oct, 11-16 harmonics mid
  compass, 4-6 at 1-1.5 kHz. No measured diapason has its odd harmonics over its even ones.
- Nicking (Otcenasek 2015): 2-8 dB off everything above the fundamental (typically 4-5), level and pitch
  unchanged; Pykett: 5-6 nicks/cm Open Diapason, turbulent soon after the flue, slower cleaner speech.

## How long a flue pipe takes to speak (searched 2026-12-06)

Measured, mostly through secondary quotation (Nolle & Boner 1941 and Keeler 1972 are paywalled):
- A constant number of periods per stop family, so milliseconds go as 1/f (Nolle & Boner, 28 pipes; Fletcher
  1977 as theory: a pipe "can be made to speak more slowly than this rule suggests but not more quickly").
- Keeler 1972 (about 200 pipes): flue pipes "typically 20 to 40" periods (quoted by Fletcher 1976/1977);
  diapasons about 50, flutes 25-30, strings over 40 (quoted by Castellengo 1999). The two quotations disagree.
- Laboratory pipes are quicker: Nolle & Finch 1992, 198-256 Hz, about 10 periods; Castellengo 1999, a 500 Hz
  principal on a small chest, 20 periods (40 ms), mouth tones alive for 20-40 ms of it.
- Rucz (thesis, fig. 2.5a, read by eye): a narrow 169.5 Hz open pipe, fundamental within 3 dB at about 35
  periods, all partials settled by 50; the fundamental climbs about 3 dB a period; the OCTAVE leads by
  10-15 dB over periods 12-30.
- Open pipes start on the octave (Rucz, Fletcher's model, Nolle & Finch's "next-mode burst", Pykett). No
  measured open principal starting on the twelfth was found (Verge's small pipe, slow valve, started on its
  third mode). Pykett's 16 ft Violone: third harmonic peaks at 0.4 s, fundamental full at about 1 s (45 periods).
- The foot's pressure rise is the main control: precursor and next-mode burst strongest where the rise takes
  1-10 periods (Nolle & Finch). Pallet travel 20-40 ms (Woolley 2006), so the top octaves are wind-limited.
- Bass flues "may be objectionably slow", with no voicing cure (Fletcher 1977).
- Q by Fletcher 1977 eq. 9, a principal 15 cm at C2 halving on the 16th: 69 / 46 / 29 / 18 at C2 / C4 / C6 / C8.

Ours on the spread jet, each wave held by itself and the longer ones (WAVE_CEILING "longer"): 33 / 32 / 26 / 36
periods at C2 / C3 / C4 / C7, the ground tone climbing about 2.4 dB a period at C2 -- inside the measured range.
The fault left: at C2 the TWELFTH leads the start (peaking 3 dB over its steady level, periods 8-24), where
measured open pipes lead on the octave.

## Nicking, as the sheet turbulent from the flue (tried 2026-12-06, not yet in the model)

A nicked languid breaks the sheet into streaks at the flue: in the model, the sheet's own break-up brought to the
flue (natural_break x 0). The principal, against the sheet breaking of itself (x 1):
- C2: harmonics 5-16 down 2-7 dB (h7 -28 -> -34, h14 -44 -> -51); the start 33 -> 44 periods.
- C4: the same, 2-7 dB (h7 -35 -> -39, h14 -48 -> -55); the start 26 -> 31 periods.
- C6: the other way, harmonics 6-16 UP 3-8 dB; the start 23.5 -> 25 periods.
- Level, octave and twelfth unchanged everywhere.
The bass and middle agree with the literature (nicking costs 2-8 dB above the fundamental, the speech slower and
cleaner); the treble's sign does not -- to look at before it becomes a stop's variable ("nicking", 0-1, the share
of the natural distance taken away).

## The foot's pressure overshoot (tried 2026-12-06, not in the model)

The wind arriving at twice its steady pressure and settling in 0.1 s (Fletcher 1976 measured several times the
steady pressure after an abrupt pallet): C2 starts on its OCTAVE (h2 leads the ground tone by 20-30 dB over
periods 8-12, the twelfth held back) instead of the twelfth, 38 periods to 90 % against 33. x1.5: the octave
and twelfth together. The renderer's speech is a smooth ramp a harmonic (the upper ones sooner, m^-exp): a
burst above the steady level cannot be played yet -- for the native port's start shapes.

## Flutes, stopped pipes and strings: measured spectra against the carried jet (2026-12-06)

Measured (dB re the fundamental; most read off figures, +-1.5 to 3 dB; microphone positions differ):
- STOPPED: 3rd harmonic typically -13 to -22 (Pykett's Stopped Diapason F#4 -17, Tibia Clausa -22, his blown
  test pipe -13; Fletcher/Blackham/Christensen's Gedeckt 49 Hz about -19, "almost pure tones" from 392 Hz up);
  -6 near the lip of a hard-blown wooden Bourdon (Odya 2017). 5th usually about -35 (-17 the Bourdon). Even
  harmonics -34 to -51.
- OPEN FLUTES (Claribel, Hohl Flute, Harmonic Flute; Fletcher & Douglas' flute-scale pipe, lip centred): 2nd
  and 3rd both -23 to -31, either the stronger; 4th -37 to -46. Fletcher & Douglas: 1 mm of lip offset moves the
  2nd by 20-25 dB (to -13/-17), the 3rd by under 8.
- STRINGS: the fundamental is not the peak. Viol d'Orchestre F#4: +1 +2 +5 -7 -6 -9 -12 -8 -13 -15 -21, 30
  harmonics within 60 dB; FBC's Gamba 98 Hz: -1 +5 +5 +7 -1 -13 -18 -13 -9 -20 -23.
- PRINCIPALS: 2nd -3 to -14, 3rd -11 to -19, 4th -18 to -25.
- Loudness: flute and diapason fundamentals within +-5-8 dB; a flute rank 0-10 dB under a principal; a
  string's strongest partial 5-20 dB under the diapason's.
- Fletcher & Douglas' source: jet swing a / width b "near 2"; harmonic n of the source as (a/b)^n while small;
  at a/b = 2, lip centred, the source's 3rd about -15 dB. Efficiency "of order 1 %" (Fletcher 1976).

The carried jet at middle C: Major Flute's 3rd -9, Lieblichgedeckt's -2 (5th -8), Major Principal's -11. So
the principal is at the bright edge, the centred-lip pipes 12-18 dB too strong in the 3rd. Taken apart
(scratch decomp.py: flow -> drive -> pipe -> radiation), the flute at 262 Hz:
  the jet's flow into the pipe, 3rd re 1st   -16 dB   (Fletcher & Douglas' -15: the switching agrees)
  x harmonic number (the jet-drive's d/dt)    +9.5
  the pipe's admittance at 3 f re f           -13     (mode 3 is 10 cents from 3 f, Q 34)
  x harmonic number (radiation)               +9.5    -> -9 radiated
The stopped pipe adds another 4-10 dB: its fundamental's drive is mostly cancelled by its own vortex loss
(-3 dB re the drive), the 3rd's is not. NOT the cause: the 3rd's own wave on the jet (the jet moved by the
fundamental alone gives the same ladder); the wind (x0.25: the same ladder -- the mouth rule follows it);
the windway (x0.5: 2 dB). Efficiency (radiated / jet power): principal 5-6 %, flute 1-2.6 %, gedeckt 0.5-2.5 %.
OPEN: what a real flute has that takes 15 dB off its 3rd -- a smaller swing against the jet's width (a/b
near 1: -9 dB at the source), a pipe less in tune with its harmonics, or a loss the model lacks.

Strings: a harmonic bridge's pipe given a string's wind (bridge, BRIDGE_ISING 4): Concert Violin C4
0 +1 -8 -3 -1 -7 -9 -8 -12 -16 -16 -19 -- the Viol d'Orchestre's shape.

## The parts of a flue pipe: what the model has, what the builders say (2026-12-06)

Ben: "Why aren't we adding all of the features that these pipes have?" Until today a part went in only when a
mismatch forced it, tuned on the pipe that showed it; a missing part hid in a wrong constant (the wave slowed 1.5x
stood in for nicking). This is the list to work from. Sources read in full for it (reports kept in
~/Documents/refs/pipe_parts/): Audsley, The Art of Organ-Building vol. II (AOB2), The Organ of the Twentieth
Century (OTC, which holds the Hoboken specification), Organ-Stops (OS); Dom Bédos 1766 (B) and Hamel 1849 (H).
Measured pipes: Fletcher 1976 (smooth lab pipe, jet_probe/fletcher1976.py), Sakamoto, Yoshikawa & Angster 2005
(a voiced string pipe, ears on and off, jet_probe/sakamoto2005*.py; the PDF in ~/Documents/refs/ears_paper/).

| part | in the model | what the builders give | test |
|---|---|---|---|
| body: length, scale, taper, stopper, chimney | yes | scales printed (Audsley), d_line (Bédos) | Fletcher's and Sakamoto's lengths and modes |
| mouth width, cut-up | yes | per stop: AOB2 40414 (1/4, 2/9, 1/5 of the circumference), strings' cut-up 1/4-1/3 (40401), Lieblichgedeckt 1/5 and about 1/2 arched (27247); Bédos 1/5 open, 1/4 stopped, 1/6 wide scales (B 32740) | Bédos: "trop égueulé: il crie, il est sec"; blown gently it gives another pitch |
| the mouth's air mass | yes (Ingerslev & Frobenius) | -- | both pipes' modes: within 20 c as built |
| windway | yes | Bédos 1, 3/4, 1/2 ligne (B 32130); "trop fine: sec et maigre", too wide "il soufflera"; toe area about the windway's (B 19488) | level against windway (grid 2026-12-06) |
| wind, toe | one number (Ising limit) | the toe meters the wind (B 2379); Hoboken 4, 3, 4 1/2 and 5 in (OTC 36683; as the model has them) | "octavier ... trop de vent" |
| NICKING | stop "nicks" since 2026-12-06 (jet turbulent from the flue) | Audsley: universal on metal, strings closest and finest, stopped flutes bold; counts (Diapason CC ~11 to the inch, c1 ~19; AOB2 40312); bridged WOOD strings none (40582); Robertson never nicks wood but flat blocks. Bédos: none. Hamel: "ils ont plus de moelleux ... un peu sombres", need more wind (H 26521) | Sakamoto's start (nicked: ground tone at 265 Pa; smooth: the octave) |
| UPPER LIP: thickness, sharp or round | NO: 0.5 mm on every pipe, only as a mass | wood Lieblichgedeckt 1/4-1/2 in, Bourdon 1/4-1 in, "the thicker producing a rounder tone" (AOB2 22152, 22268); strings filed sharp (23025, 23323); Diapasons thick and rounded, never leathered (OS 8200); Bédos wood 1/2 to 1 ligne at the edge (B 29299), "il est nécessaire que les deux lèvres soient fortes" | the flutes' and stopped ranks' twelfth (measured -13 to -31 dB; the model -8 to -14) |
| UPPER LIP: in or out | one offset per stop | Bédos: too far in "tardif", too far out "octavie", "tremble" (B 39706, 39758) | his fault table |
| LANGUID: height, bevel (the sheet's aim) | NO | edge in line with the lower lip (AOB2 40209); too low: octave; wind thrown too far out: slow, lower it (40435, 40441); 45 deg, thickness 1/4 of the cut-up (25594). Bédos: 60 deg, 1/3 of the cut-up; "en le baissant on dirige le vent en-dedans" (B 39698); open pipes aimed a little less outward than stopped (B 29519; Hamel says the opposite, H 15992) | the fault table |
| EARS | NO | "to confine and steady the wind stream, preventing it from spreading laterally" (AOB2 21527); strings "in every case" (40353); Dulciana slight; French Montres rarely (OTC 30301). Bédos: always on stopped and chimney pipes, to tune and "parler plus nettement"; not on good open pipes (B 33000) | Sakamoto: ears 11 c flat, boxed 29 c; attack 0.145 -> 0.104 -> 0.072 s and more repeatable |
| BEARD, HARMONIC BRIDGE, FREIN | a wind limit and no roll (assumptions) | "first made too quick of speech, and then curbed back to the ground tone ... by placing the harmonic-bridge"; "must speak its octave promptly and firmly" before it is fitted (AOB2 40368, 40384); position everything, no rule (28093); diameters 0.25 in at tenor C to 0.06 at c4 (Zartflöte, 27607); the ears that carry it matter (28135) | a bridged string: the octave without it, the ground tone with |
| TUNING SLOT, slide, tongue | NO | strings slotted: from one diameter below the top, as wide as the mouth is high, no longer than the diameter (AOB2 40403); "horny" under 3/5 of the diameter wide (28004); Concert Violin "to be slotted"; Diapasons never. Bédos: the Montre's true length is to its slot | the upper modes of a slotted pipe |
| cap, stopper, chimney | yes | chimney 1/6-1/3 of the diameter, 1/4-1/2 of the length (AOB2 26927); Bédos: Cornet's 1/4 and 1/2 (B 4284) | -- |
| FOOT: volume, fill | one fill time | feet 7-9 in (AOB2 25453, B 32622) | Sakamoto fig. 6: 125 Pa in 10 ms, 265 Pa by 0.15 s |
| wall: thickness, metal | wood or metal | Robertson's thicknesses (AOB2 26155); too thin "trembles", "varie" | -- |

Order of work: the upper lip's thickness; nicking per rank; the ears' mass; the strings' slot; the languid as the
sheet's aim (with the lip's in-and-out: Bédos' fault table as its test); the bridge as what brings an overblowing
string back to its ground tone; the foot's fill from its volume.

Findings of the day behind this (each in its commit): the mouth's whole air mass; the jet rolled up by its swing
(JET_ROLL, on Fletcher's pipe); a single microphone's harmonic levels are a loose target (mouth and open end 0.8 m
apart: the octave reads -6 to -37 dB by position, sakamoto2005_mic.py) -- fit starts, pitch and resonances first.

Parts pass, state at the end of 2026-12-06:
- IN: nicking per stop; the upper lip's thickness (stop "lip": the mouth a tunnel -- its air mass is what rounds a
  stopped wood pipe: Lieblichgedeckt 8 twelfth at middle C -10 -> -16 dB, Pykett's measured -15; the sheet dividing
  on the face adds 1-3 dB); the ears' and beard's air mass (ears_mass: nothing fitted; Sakamoto 0 and -27 cents for
  the measured 0 and -24).
- THE LANGUID is the stop's "offset": Steenbrugge & De Baets (Aerodynamics of flue organ pipe voicing, sec. 4.4)
  take the languid's height and the lip's in-and-out as one variable, the jet's lateral displacement at the lip,
  y0 / H. Per rank it is still one of two values (1.0, 0.1), by ear.
- OPEN, THE BRIDGE: its air mass (stop.beard 0.3, 0.6) does not bring the Concert Violin at wind 4.0 back from the
  octave, nor does the jet's aim (offset 0.3: octave; 2, 3: silent). No measurement of a bridge's action on the jet
  found (Pykett, qualitatively: it keeps the jet from straying outward at the start, and with the ears holds "a
  stable plug of air at the pipe mouth"). Stand-in: the wind where the pipe keeps its ground tone unaided
  (BRIDGE_ISING 3.0 nicked, BRIDGE_SMOOTH_ISING 2.4).
- OPEN, THE EARS ON THE JET: Sakamoto's pipe sounds 11 cents lower and starts in 0.104 s for 0.145 with ears, its
  resonances unmoved -- not the mass.
- OPEN, THE TUNING SLOT: Rucz (PhD thesis 2015, ch. 6-7; ~/Documents/refs/rucz/) -- a tonehole's shunt in the
  waveguide; the slot pipe's octave about 3 dB over its ground tone, its resonances COMPRESSED from about the 8th
  partial, and the slot itself the second loudest source (mouth 114.1, slot 112.8, open end 109.5 dB). As a shunt
  alone (jet_probe/slot_trial.py) it moves the Concert Violin's first three harmonics by under 1 dB: its effect is
  in the upper resonances and in its own radiation, which the level and the rendered spectrum (mouth + open end)
  do not yet count. To add: the slot as a third source.

## The harmonic bridge, found by simulation (2026-12-07)

Ben: "could we possibly run a full fluid dynamic simulation?" No measurement of a bridge's action on the jet was
found (three searches). jet_probe/mouth_lbm.py: the MOUTH in cross-section (lattice Boltzmann D2Q9, TRT with a
Smagorinsky closure, OpenCL on the laptop's graphics chip, ~250 Mcell/s, 50 um cells, about 5 min a case): the
foot a chamber under the languid, the windway through the languid's thickness, the upper lip bevelled outside, open
air around; the pipe's sound imposed as a flow through the mouth from a port that also draws off the steady flow
(the pipe is open at its far end); read: the pressure inside against the imposed flow -- its part in phase with
the flow (negative: the jet feeds the sound), its part with the flow's rate (air mass). Sakamoto's mouth (8.7 mm,
windway 0.65 mm), 20 m/s, mouth flow 2 m/s, 16 periods; jet off for the passive part.

| | jet off | ground tone 196 Hz | octave 392 Hz |
|---|---|---|---|
| bare | +2.8, +19.8 | +2.1, +14.8 | -8.0, +28.5 |
| 6 mm roller, 2 mm before the lower lip, its axis 1 mm above the flue | +4.1, +22.1 | +0.8, +22.3 | +17.8, +48.0 |

(Pa per m/s: in phase with the flow, with its rate.) The jet's own part (on minus off, the rate's doubled at the
octave): bare (-0.7, -5.0) and (-10.8, -11.1); roller (-3.3, +0.3) and (+13.7, +3.9). The size the same, the
phase turned ~80 deg at the ground tone and ~155 at the octave: ONE DELAY, about 1.1 ms more -- as long again as
the jet's crossing. The bare pipe feeds its octave, the bridged one its ground tone (a first, weaker-driven set
of runs, 0.5 m/s and a faulty steady-flow control, showed the same signs). The roller's air mass: +1.5 mm of
mouth length (2D).

In the model: jetwave.SLOW, the stop's "bridge" (BRIDGE_SLOW 2.0). THE TEST it was not fitted to: Audsley's
Concert Violin, which without it takes its octave from cold at wind 4.0 (end/steady 0.04), holds its ground tone
from cold at 4.0 with the wave 1.5x late, and at 5.0 and 6.0 with it 2x late, C1 to C7, in 30-48 cycles (52-90 on
the stand-in's wind 3.0), its third harmonic 3-4 dB under the ground tone (10 before): prompter, more overtones,
locked -- the three things his voicers say the bridge does. The un-nicked wooden Contra-Basso the same.
This is also yesterday's finding put right: the wave slowed 1.5x made Sakamoto's string pipe start on its ground
tone and broke Fletcher's bare laboratory pipe -- the slow wave is the BRIDGED (and eared) pipe's, not every pipe's.
Cautions: two-dimensional (the literature: 2D jets come out too wide); one roller, one place; the jet flaps of
itself (an edge tone), the reading an average over it. Open: the roller's place and size as the voicer's variable
(runs), the ears (three-dimensional), a check of the bare jet against Ausserlechner et al. 2009.
