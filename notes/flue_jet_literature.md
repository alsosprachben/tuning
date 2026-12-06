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
