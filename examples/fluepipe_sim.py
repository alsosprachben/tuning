#!/usr/bin/env python3
"""A FLUE PIPE FROM ITS CONSTRUCTION: the jet, the lip, the pipe's modes --
for the pipe organ's flue stops, off the Piteå recordings (2026-11-24, the
harmonium's way: examples/freereed_sim.py). Nothing here is fitted to a
recording; dimensions are Audsley's (organ_notes), the acoustics the
literature's, and what neither gives is a named variable for Ben's ear.

    python3 examples/fluepipe_sim.py --survey [STOP]      tone and speech at C2..C6
    python3 examples/fluepipe_sim.py --wav OUT.wav [STOP] [KEY]

THE MODEL (the jet-drive model: Fletcher, JASA 60 1976; Verge, Fabre,
Hirschberg et al., JASA 95/101 1994-97; as Auvray, Fabre & Lagrée run it in
the time domain, JASA 131 2012):

  the jet     leaves the flue (height h) at Uj = sqrt(2 p / rho), p the foot
              pressure. A transverse acoustic velocity v at the flue exit is
              carried to the upper lip at cp = JET_CP x Uj -- a delay tau =
              W / cp over the cut-up W -- growing as e^(mu W), mu = JET_MU / h:
              eta(t) = (h / Uj) e^(mu W) v(t - tau)
  the lip     splits the jet (Bickley profile, half-width b = 2h/5) into the
              pipe and out: Qin = B b Uj (1 + tanh((eta - y0) / b)), B the
              mouth width, y0 the lip's offset from the jet's centre
  the drive   the jet's flow injected at the lip acts as a pressure across
              the mouth: dp = (rho delta_d / (B W)) dQin/dt (its sign, in our
              flow convention, the one loop_gain shows starts the pipe), delta_d =
              (4 / pi) sqrt(2 h W) (Verge's dipole distance)
  the loss    vortex shedding at the lip: -(rho / 2) (v / ALPHA_VC)^2 sign v
  the pipe    its loop admittance Y(w) = 1 / (Z_pipe + Z_mouth), worked out
              from the dimensions in the FREQUENCY domain (examples/pipe_
              impedance.py: Keefe's wall losses, Levine-Schwinger radiation,
              stopped / chimney / conical bores), then broken into its MODES
              -- each a frequency, a Q and a weight, a complex one-pole
              stepped exactly -- so the time domain has only what truly
              evolves: the jet's delay and the lip's nonlinearity.

The mouth flow Q is the modes' sum; v = Q / (B W). What radiates is dQ/dt at
the mouth and, at an open pipe's far end, the end's own flow (each mode's
end/mouth ratio from the transmission matrix): their powers added, as a
listener away from both hears them. The foot fills through the pallet and
the toe hole over FOOT_RISE_S (key velocity: PALLET_*), and the jet's own
turbulence (TURB_REL of its flow, band-limited by the jet's own scale) is the
pipe's wind noise and, with the upper modes winning the first race, its chiff.
"""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pipe_impedance as PI  # noqa: E402

RHO, C = PI.RHO, PI.C
SR = 96000                    # the jet's delay wants fine time; decimated by 2 for analysis
JET_CP = 0.40                 # the jet's disturbance speed over Uj (Fletcher; Verge: 0.3-0.5)
JET_MU = 0.40                 # its spatial growth, x 1/h (Auvray et al. 2012, 0.4 / h)
JET_SPREAD = 0.05             # its half-width's growth per metre travelled (Fletcher)
JET_EXP_MAX = 5.0             # the growth's ceiling, e^this
ETA_SAT = 3.0                 # (Ben's voicing A, 2026-11-24) the jet's amplitude saturation: its swing at the lip at most ~this x its half-width (0 = none)
ALPHA_VC = 0.6                # the vena contracta of the flow round the lip (Auvray)
TURB_REL = 0.02               # the jet's turbulence, rms over its mean flow (named: by ear)
FOOT_RISE_S = 0.012           # the foot's fill once the pallet is open (named: by ear)
PALLET_GENTLE_S, PALLET_SHARP_S = 0.015, 0.004     # the pallet's opening, gentle to sharp key
LIP_THICK_M = 0.0005          # the upper lip's thickness (metal) -- its inertance
MAX_HZ = 16000.0              # the highest mode kept
JET_PHASE_MAX = 1.9           # the jet's transit at most this many radians of the period (the voicer's cut)
VOICE_REF_HZ = 261.63          # where a stop's own cut-up ratio holds; above it the jet keeps its timing
MIN_Q = 4.0                   # a resonance, not the radiation's slope
# A HARMONIC PIPE (Audsley, OTC 1919, ch. on forms of metal pipes: Cavaillé-Coll's
# Flûte harmonique): its body twice the length its note wants, the octave its
# speech, a vent "made as small as possible, being just sufficient to prevent
# the pipes from speaking their ground tone" -- at 4/9 of the body above the
# languid (the authorities' rule he gives), its diameter ~1/10 of the pipe's
# (his g2 pipe 2.37 in, a hole of ~1/4 in; the f4 pipe 1/16 in)
VENT_AT = 4.0 / 9.0
VENT_DIAMETER = 0.10
VENT_WALL_M = 0.001           # the wall the vent is drilled through (metal); + its inner end correction 0.82 a
# THE VOICER'S TOE (2026-12-03): under VOICE_REF_HZ a pipe's foot pressure is throttled -- its toe
# hole closed down -- wherever its ISING NUMBER, I = sqrt(2 P h / (rho W^3)) / f (Ising 1971; the
# voicers' rule: 2-3 speaks, past ~3 it overblows), would exceed its stop's at VOICE_REF_HZ.
# Audsley's own cure for a pipe that "speaks its octave": "reduce the foot hole". The stop's
# scale halving slower than the wavelength put the bass principals at I 3.6 (C2) on full chest
# wind, and they overblew in the onset; held at C4's 2.4, C2..C4 all speak from cold and settle
VOICE_ISING = True
# THE JET'S DISPERSION (2026-12-03, for the bass): a Bickley jet's sinuous disturbance grows and
# travels at rates that depend on its frequency -- Mattingly & Criminale (1971), Nolle's tables, as
# Fig. 5 of Ernoult/Fletcher/Wolfe's recorder study draws them (arXiv 1502.02170): mu b and
# c_p / U0 against omega b / U0, b the Bickley width 2h/5 at the flue. Off: JET_MU / h and JET_CP
# for every harmonic, as the organ was built. TRIED ON (2026-12-03): every principal fell silent,
# C4 too -- an organ pipe's fundamental sits at omega b / U0 ~ 0.01-0.05, where the growth is
# small (C4's gain e^2.5 against the flat law's capped e^5), so the loop never reached threshold.
# Jet models of this form are semi-empirical (the recorder study fits a gain g); using the law
# means re-calibrating the jet's gain and re-voicing every flue table -- parked until the
# microphone fit has real bass pipes to hold it to
JET_DISPERSION = False
JET_STB = (0.0, 0.01, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.33)
JET_MUB = (0.0, 0.04, 0.13, 0.20, 0.245, 0.27, 0.278, 0.275, 0.255, 0.225, 0.19, 0.16, 0.13, 0.105, 0.08, 0.055,
           0.03, 0.0)
JET_CPU = (0.28, 0.30, 0.35, 0.37, 0.375, 0.385, 0.39, 0.40, 0.43, 0.465, 0.50, 0.525, 0.555, 0.575, 0.60, 0.62,
           0.64, 0.665)


def jet_law(w, h, uj, W, disp=None):
    """Each angular frequency's jet: (gain over (h / Uj): e^(mu W), capped; its delay over the
    cut-up W, s) -- the dispersion's where it is on, else the flat JET_MU / h and JET_CP."""
    w = np.asarray(w, float)
    if not (JET_DISPERSION if disp is None else disp):
        g = math.exp(min(JET_MU / h * W, JET_EXP_MAX))
        return np.full(w.shape, g), np.full(w.shape, W / (JET_CP * uj))
    b0 = 0.4 * h
    stb = np.minimum(w * b0 / uj, JET_STB[-1])
    mu = np.interp(stb, JET_STB, JET_MUB) / b0
    cp = np.interp(stb, JET_STB, JET_CPU) * uj
    return np.exp(np.minimum(mu * W, JET_EXP_MAX)), W / cp


# THE JET'S FORM (2026-12-03, Ben: "rebake the stops"): "verge" -- the jet's deflection at the lip
# the flue's acoustic VELOCITY carried and grown, (h / Uj) e^(mu W) v(t - tau) (Verge, Auvray; the
# organ as built); "nolle" -- the acoustic DISPLACEMENT's, Fletcher's and Nolle's form as the
# recorder study (arXiv 1502.02170, eqn. 7) fits it to measured jets: eta = g (v / i w)
# (1 - e^(mu W) e^(-i w W / c_p)) -- the jet starts where the air beside it moves (the 1) and
# its sinuous wave grows from there; its 1/w favours the low modes. JET_SIGN its sense against
# the drive's (the one in which the pipe speaks on its fundamental); JET_G its gain g
# TRIED (2026-12-03, Ben: "rebake the stops"): with the dispersion and sign +1 a fundamental steady
# tone exists C2..C7 (reached by JET_MODEL "blend" from verge's, JET_BLEND 0 -> 1), brighter (C4 h4/h5
# +8..16 dB) at a like level with no gain fitted -- but it is the UNSTABLE branch: the onset started on
# it dies to silence at every key, and from cold nothing speaks; JET_G 2, 4, 8 alike (the jet's
# saturation sets its swing). Not a re-bake: a deeper jet model's question. Off; verge as built
# "carried" (2026-12-06, Ben: "We need to add the proper physics. That is always the problem"): the jet as
# examples/jetwave.py marches it from the flue -- a short windway's flat jet, its shear layers thickened by
# viscosity, its wave growing and travelling as Rayleigh's equation gives for the profile it has at each
# point -- CARRIED across the mouth by the mouth's own air (its deflection at the lip the acoustic
# displacement now less that when it left: kinematics, no gain to fit) with its instability's WAVE grown on
# top, the wave alone saturating (JET_WAVE_SAT shear thicknesses at the lip). With it the windway is the
# voicer's (the stop's flue x D, at least WINDWAY_MIN_M: old flues "often as wide as the lip metal
# thickness, particularly from 1' pitch upward", Fisk 1975), the cut-up the stop's own share of the mouth's
# width at EVERY key (Bedos: a fifth of it open, a quarter stopped, a sixth wide scales), and the toe closed
# wherever the pipe would overblow (Ising > the stop's "ising", VOICE_ISING_MAX; Bedos: "on bouche un peu
# le pied"). Probed (jet_probe/, notes/flue_jet_literature.md): the principal falls 1.5 dB an octave C2-C7
# (Pykett's Silbermann slope) and its 8.4 kHz pipe stands 6 dB under C4 (verge: 25 dB under, its windway
# 0.023 mm, Re 58). "verge" stays the organ as built until every flue rank is voiced again
JET_MODEL = os.environ.get("FLUE_JET", "verge")     # (FLUE_JET=carried: a trial bake's)
JET_WAVE_SAT = 1.0            # (3.0 the thin sheet's; with the sheet breaking up, its width)
JET_FLOW_G = 1.5              # the jet's flow at the lip over the marched profile's own (named: 1.5 speaks C4 in ~30 cycles;
                              # 1.0 in 45-90, the trebles not from cold; 2.5 pushes the twelfth over the octave)
JET_ROLL = float(os.environ.get("JET_ROLL", "0.5"))     # the swing's share that widens the jet at the lip (lip_flow)
LIP_IN_JET = 0.9              # where the voicer leaves the lip in the sheet, over the stop's offset: at the sheet's edge (1.0)
                              # the tone is a principal's but it is "tardif" (Bedos: the sheet not touching the lip), 80-110
                              # cycles and no start above C7; at 0.5 it is quick and the twelfth leads. 2026-12-06 scans
LIP_SHARE = 0.8
WAVE_CEILING = os.environ.get("WAVE_CEILING", "longer")     # the wave's ceiling "shared" by every harmonic, or each held by the "longer" ones
JET_WAVE_G = 1.0              # the wave's start over the acoustic displacement (its receptivity: the one fitted number)
WINDWAY_MIN_M = 0.00025
VOICE_ISING_MAX = 1.6         # a SMOOTH windway's (at 2.4 the bass started on its octave from cold -- "trop de vent"; clean from 1.8 down)
# a NICKED windway's (stop "nicks" 1; between, in proportion): its turbulent jet holds the ground tone on more
# wind. The Major Principal nicked: silent at C2 and C4 on 1.6, from cold on its ground tone C2-C8 at 2.4 (40, 32,
# 37 cycles) and 3.0 (54, 35, 37); Sakamoto's real, voiced string pipe works at about 3.3
NICKED_ISING = float(os.environ.get("NICKED_ISING", "2.4"))
JET_BREAKS = os.environ.get("JET_BREAKS", "1") == "1"      # (a trial's: the sheet breaking up where its wave rolls it)
JET_BLEND = 0.0
JET_G = 1.0
JET_SIGN = 1.0


_MARCH = {}


def ising_limit(s):
    """the most wind the voicer gives a pipe (its Ising number): a smooth windway's, a nicked one's, between in
    proportion; a bridged or a tapered pipe's own where that is more"""
    n = float(s.get("nicks", 0.0))
    it = VOICE_ISING_MAX + (NICKED_ISING - VOICE_ISING_MAX) * n
    if s.get("bridge"):
        it = max(it, BRIDGE_ISING)
    elif s.get("end") == "conical":
        it = max(it, TAPER_ISING)
    return it


def _slow():
    import jetwave as JW
    return JW.SLOW[0]


def bridge_slow(s):
    """the wave's lateness behind a pipe's harmonic bridge (the stop's "bridge": True for BRIDGE_SLOW, or its own
    factor -- the voicer's placing of it)"""
    b = s.get("bridge")
    return 1.0 if not b else (BRIDGE_SLOW if b is True else float(b))


def _nicks():
    import jetwave as JW
    return JW.NICKS[0]
_CUTCAP = {}
BRIDGE_SLOW = float(os.environ.get("BRIDGE_SLOW", "2.0"))     # the wave behind a harmonic bridge: as late again (jetwave.SLOW)
BRIDGE_ISING = float(os.environ.get("BRIDGE_ISING", "5.0"))   # a bridged pipe's wind: its jet late, it holds its ground tone on far more than a bare pipe's
TAPER_ISING = 2.0            # (the level's plateau: -8 dB at C2 from 3.5 to 8; past 4 the pipe goes sharp, 27-85 cents)
FLUTE_PHASE = float(os.environ.get("FLUTE_PHASE", "0") or 0) or None    # (a trial's: every stop marked flute)
CUT_PHASE_MAX = 3.0           # (the principal's own where its toe holds it, C2: 2.95)


def _cut_phase(h, p, W, f0):
    """the fundamental's wave's phase at the lip (rad after the flue), the pipe at rest: the sheet broken
    only of itself"""
    import jetwave as JW
    u3 = float("%.3g" % math.sqrt(2 * p / RHO))
    xb = JW.natural_break(h, u3, W) if JET_BREAKS else None
    return float(JW.march(np.array([2 * math.pi * f0]), h, u3, W, xb=xb)[1][0])


def _late_wind(h, p, W, f0, late):
    """the foot's pressure, at most p, at which the wave reaches the lip `late` rad after the flue (bisection)"""
    key = ("wind", h, p, W, f0, late, JET_BREAKS, _nicks(), _slow())
    r = _CUTCAP.get(key)
    if r is None:
        r = p
        if _cut_phase(h, p, W, f0) < late:
            lo, hi = 0.02 * p, p
            for _ in range(40):
                mid = 0.5 * (lo + hi)
                if _cut_phase(h, mid, W, f0) < late:
                    hi = mid
                else:
                    lo = mid
            r = hi
        _CUTCAP[key] = r
    return r


def _cut_cap(h, p, W, f0, cap=None):
    """the highest cut-up, at most W, whose jet brings the wave to the lip within cap (CUT_PHASE_MAX; bisection)"""
    cap = cap or CUT_PHASE_MAX
    key = (h, p, W, f0, cap, JET_BREAKS, _nicks(), _slow())
    r = _CUTCAP.get(key)
    if r is None:
        if len(_CUTCAP) > 4000:
            _CUTCAP.clear()
        r = W
        if _cut_phase(h, p, W, f0) > cap:
            lo, hi = 0.05 * W, W
            for _ in range(40):
                mid = 0.5 * (lo + hi)
                if _cut_phase(h, p, mid, f0) > cap:
                    hi = mid
                else:
                    lo = mid
            r = lo
        _CUTCAP[key] = r
    return r


def jet_march(mw, h, uj, W, xb=None):
    """jetwave.march's (growth, phase, shear thickness at the lip), remembered: the onset asks it every step,
    the wind the same once the foot has filled (uj to 3 figures while it fills)"""
    import jetwave as JW
    key = (len(mw), round(float(mw[0]), 6), h, float("%.3g" % uj), W, xb, JW.NICKS[0], JW.SLOW[0])
    r = _MARCH.get(key)
    if r is None:
        if len(_MARCH) > 4000:
            _MARCH.clear()
        gro, ph, st = JW.march(mw, h, key[3], W, xb=xb)
        r = _MARCH[key] = (gro, ph, st[2])
    return r


def jet_break(v1, w, h, uj, W):
    """where the sheet breaks up (jetwave.breakdown), the mouth's acoustic velocity's fundamental v1: None
    where JET_BREAKS is off (the sheet whole to the lip whatever its swing, as the 2026-12-06 trial's)"""
    if JET_MODEL != "carried" or not JET_BREAKS:
        return None
    import jetwave as JW
    u3 = float("%.3g" % uj)
    return min(JW.breakdown(w, h, u3, W, abs(v1) / w, JET_WAVE_G), JW.natural_break(h, u3, W))


_LIP = {}


BRIDGE_ROLL = float(os.environ.get("BRIDGE_ROLL", "0"))


def _roll_of(g):
    """the share of JET_ROLL a pipe's jet takes: a stop's own ("roll"), else none behind a harmonic bridge.
    AN ASSUMPTION (2026-12-06), not a measurement: the bridge stands in the jet's outward swing and guides
    the sheet, which does not roll up there. With the roll on them the bridged strings lost their tone
    (Concert Violin at middle C 0 -3 -10 -6 -11 -17 for the measured Viol d'Orchestre's +1 +2 +5 -7 -6 -9;
    without, 0 +2 -8 -2 -1 -9) and the Third Organ's fell 4-6 dB"""
    s = g["s"]
    return s.get("roll", BRIDGE_ROLL if s.get("bridge") else 1.0)


def lip_flow(eta, y0, B, b, uj, h, W, xb=None, roll=None, lipt=0.0):
    """lip_edge_flow, the sheet that meets a THICK lip's face divided across it: the sharp edge's flow averaged
    over the face (three Gauss points). A lip thinner than a millimetre is an edge"""
    if lipt < 1e-3 or JET_MODEL != "carried":
        return lip_edge_flow(eta, y0, B, b, uj, h, W, xb, roll)
    e = np.asarray(eta, float)
    return sum(wt * lip_edge_flow(e + x * lipt / 2, y0, B, b, uj, h, W, xb, roll)
               for x, wt in ((-0.7745966692, 5 / 18.0), (0.0, 8 / 18.0), (0.7745966692, 5 / 18.0)))


def lip_edge_flow(eta, y0, B, b, uj, h, W, xb=None, roll=None):
    """The jet's flow into the pipe, its centre deflected eta, the lip's edge y0 from its rest (carried: the
    stop's offset kept as the same share of the jet's half-width at the lip, l + d for verge's b). verge: Bickley's profile of
    half-width b, B b Uj (1 + tanh(x / b)). carried: the profile the march leaves at the lip (jetwave.state:
    a core of half-width l between shear layers d, centre speed V) -- its flow the windway's own, a flat
    jet switching more squarely than a spread one"""
    if JET_MODEL != "carried":
        return B * b * uj * (1 + np.tanh((eta - y0) / b))
    import jetwave as JW
    if xb is None:
        key = (h, float("%.3g" % uj), W, _nicks())
        st = _LIP.get(key)
        if st is None:
            if len(_LIP) > 4000:
                _LIP.clear()
            st = _LIP[key] = JW.state(W, h, key[1])
    else:
        st = JW.state(W, h, float("%.3g" % uj), xb=xb)
    V, l, d = st[0], st[1], st[2]
    lip = LIP_IN_JET * LIP_SHARE * (y0 / h) * (l + d)
    roll = JET_ROLL if roll is None else roll * JET_ROLL
    if roll:
        # THE JET ROLLED UP BY ITS OWN SWING (2026-12-06): thrown further than its width the sheet rolls into
        # vortices, and the lip meets it smeared over the swing -- its shear layers JET_ROLL of the swing's
        # amplitude wider (in quadrature), its momentum kept. Nothing at a start (no swing yet): the speech
        # as quick. Without it Fletcher's measured pipe (1976: 40 x 40 x 460 mm, mouth 40 x 10, flue 1 mm,
        # 300 Pa; I 84 dB, III -16, IV -26) gave 84, -7, -15 -- his own theory -8 -- and every flute and
        # stopped rank a twelfth 12-18 dB over any measured one. The lip stays where the voicer left it
        e_ = np.asarray(eta, float)
        if e_.ndim and e_.size > 1:
            d2 = math.sqrt(d * d + (roll * math.sqrt(2.0) * float(np.std(e_))) ** 2)
            V, d = V * math.sqrt((l + d) / (l + d2)), d2
    t = math.tanh(l / d)
    # (the lip at the same point of the sheet's profile on every pipe: the stop's offset a share of the jet's
    #  half-width, 0.8 = h / b at a mouth 17 windways high -- where y0 (l + d) / b, as it was to 2026-12-06, put
    #  it. Where the windway is at its floor the mouth is only ~6 high and that put the lip outside the sheet:
    #  the Super-Octave's top octave silent, its loop gain 0.6)
    x = eta - lip

    def lc(a):
        a = np.abs(a)
        return a + np.log1p(np.exp(-2 * a))
    return JET_FLOW_G * B * V * (d / (2 * t) * (lc((x + l) / d) - lc((x - l) / d)) + l / t)


def jet_eta(vh, m, w, h, uj, W, xb=None):
    """The jet's deflection at the lip, harmonic by harmonic, from the flue's acoustic
    velocity's harmonics vh (m = 1..)."""
    if JET_MODEL == "carried":
        gro, ph, dlip = jet_march(m * w, h, uj, W, xb)
        xi = vh / (1j * m * w)                  # the mouth's acoustic displacement
        e = np.exp(-1j * ph)
        wave = JET_WAVE_G * xi * (np.cosh(np.minimum(gro, 30.0)) - 1.0) * e
        c = JET_WAVE_SAT * dlip
        if WAVE_CEILING == "longer":
            # (each wave held by itself and the LONGER ones, which carry its sheet bodily; a shorter wave rolls
            #  up into the jet's own turbulence -- the spread counts it -- and cannot hold a longer one back.
            #  Shared by all, a starting C2's upper harmonics -- 50 mm of wave by the sum, the sheet 3 mm --
            #  held the ground tone's wave to 6 % of itself: its start 1 dB a cycle, 2026-12-06)
            a = 2 * np.sqrt(np.cumsum(np.abs(wave) ** 2)) + 1e-30
            return xi * (1.0 - e) - wave * (c * np.tanh(a / c) / a)
        a = 2 * math.sqrt(float(np.sum(np.abs(wave) ** 2))) + 1e-30
        return xi * (1.0 - e) - wave * (c * math.tanh(a / c) / a)
    if JET_MODEL == "blend":                # (a continuation's: JET_BLEND of the way from verge to nolle)
        a = JET_BLEND
        g0, t0 = jet_law(m * w, h, uj, W, disp=False)
        gm, taum = jet_law(m * w, h, uj, W)
        ev = h / uj * g0 * vh * np.exp(-1j * m * w * t0)
        en = JET_SIGN * JET_G * vh / (1j * m * w) * (1.0 - gm * np.exp(-1j * m * w * taum))
        return (1 - a) * ev + a * en
    gm, taum = jet_law(m * w, h, uj, W)
    if JET_MODEL == "nolle":
        return JET_SIGN * JET_G * vh / (1j * m * w) * (1.0 - gm * np.exp(-1j * m * w * taum))
    return h / uj * gm * vh * np.exp(-1j * m * w * taum)


# THE COLD START (steady() with no guess): the flow's swing it starts from, x Uj x the mouth's area -- 0.3
# first (every stop's until 2026-12-05), then the others in turn wherever the solve ends near-silent (its
# fundamental under SPEAKS_REL of the first swing). Audsley's Flauto d'Amore on 4 in of wind fell to that
# branch from 0.3 (and 0.1, 1.0) at A3, its 25th harmonic 115 dB over the fundamental: a whistle in the
# builder; from 0.03 it speaks (the fundamental's flow 0.13 of the first swing, as on 4 1/2 in)
START_SWINGS = (0.3, 0.03, 0.1, 1.0)
# THE SOLVER's REVISION: what the bake's cache (organ_bake._key) cannot see in a stop or the constants --
# 2 (2026-12-05): tuned_length's search below its window (small treble pipes) and above it (chimneys), the
# cold start's swings, the near-silent test
SOLVER_REV = 2
SPEAKS_REL = 1e-3
ONSET_PULSE_FLOW = "in"         # the arrival pulse's flow: "in" the jet's share into the pipe; "jet" (a trial's) the flue's whole
ONSET_PULSE = True             # the onset driven by the jet's arrival (onset())
ONSET_LOSS = "exact"            # the onset's vortex loss: "exact" (the steady solver's) or "df" (onset())
ONSET_STEPS_PER_PERIOD = 1000  # the onset's step: at most this share of the note's period -- coarser, its speech
                              # was the step's (C4's 38 cycles at 0.2 ms, 25 converged: 2026-12-03)


# ---- a stop's construction (Audsley; organ_notes.md) -----------------------
# scale     diameter of C (8' C, 65.4 Hz written) in m, and the halving
#           interval in semitones (Normalmensur: the diameter halves on the
#           17th note, 16 semitones up)
# mouth     width as a fraction of the circumference
# cutup     the mouth's height as a fraction of its width
# flue      the flue's height h as a fraction of the diameter
# pressure  foot pressure, Pa
# end       "open", "stopped", "chimney" (chimney length, radius over the
#           body's), "conical" (top radius over the mouth's)
STOPS = {
    # Audsley's Major Principal (OTC p.491-492): CC 6.16 in, halving on the
    # 18th pipe (1:2.66), mouth 1/4 C, cut-up 1/4 D (~0.32 W), 3-5 in of wind
    # (3.5 in = 870 Pa); the flue's height he will not tabulate (named)
    "principal": dict(d_c=0.1565, halve=17, mouth=0.25, cutup=0.32, flue=0.015, pressure=870.0, end="open",
                      offset=1.0),
    # the rest of the chorus (OTC spec p.491-494; d_c is the diameter the
    # scale gives at 65.4 Hz, worked back from the stop's own CC pipe):
    # Major Octave CC (4' pipe) 3.48 in on 2.66
    "octave": dict(d_c=0.0884 * 2 ** (12 / 17.0), halve=17, mouth=0.25, cutup=0.32, flue=0.015, pressure=870.0,
                   end="open", offset=1.0),
    # Super-Octave CC (2' pipe) 1.91 in on 2.3 (halving on the 21st pipe)
    "superoctave": dict(d_c=0.0485 * 2 ** (24 / 20.0), halve=20, mouth=0.25, cutup=0.32, flue=0.015,
                        pressure=870.0, end="open", offset=1.0),
    # Octave Quint 2 2/3 CC (G 196 Hz pipe) 2.41 in on 2.66
    "quint": dict(d_c=0.0612 * 2 ** (19 / 17.0), halve=17, mouth=0.25, cutup=0.32, flue=0.015, pressure=870.0,
                  end="open", offset=1.0),
    # Double Principal 16: its C (8' pipe) 6.16 in, as the unison's, on 2.66
    "principal16": dict(d_c=0.1565, halve=17, mouth=0.25, cutup=0.32, flue=0.015, pressure=870.0, end="open",
                        offset=1.0),
    # Quint 5 1/3: the twelfth's scale (smaller than the unison's, OSR p.268)
    "quint513": dict(d_c=0.0612 * 2 ** (19 / 17.0), halve=17, mouth=0.25, cutup=0.32, flue=0.015,
                     pressure=870.0, end="open", offset=1.0),
    # ---- the flutes (AOB2 p.453-457, 537-543; organ_notes 1.4, 3). A wood
    # pipe is square-ish: its d_c the circle of the same area, its mouth the
    # whole of one (the narrower) side as a share of that circle's round.
    # Gedeckt, metal: C (tenor, 8' stop) 2.55 in on root 8 (halving on the
    # 17th), mouth 1/4, cut-up 1/4-1/2 (Hindley 3/5): 1/2
    "gedakt": dict(d_c=0.0648 * 2 ** (12 / 16.0), halve=16, mouth=0.25, cutup=0.5, flue=0.015, pressure=870.0,
                   end="stopped", offset=1.0),
    # manual Bourdon 16, wood: CCC 3.76x5.10 to 5.10x7.20 in -> 4.4 x 6.2;
    # German mouths "two-thirds their width to ... exceeding": 0.7
    "bourdon16": dict(d_c=2 * math.sqrt(0.1118 * 0.1575 / math.pi) * 2 ** (-12 / 16.0), halve=16,
                      mouth=0.1118 / (2 * math.pi * math.sqrt(0.1118 * 0.1575 / math.pi)), cutup=0.7,
                      flue=0.015, pressure=870.0, end="stopped", wood=True, offset=1.0),
    # Pedal Bourdon (subbass) 16, wood: OTC spec CCC 7.26 x 9.28 in, on 2.66
    "subbass16": dict(d_c=2 * math.sqrt(0.1844 * 0.2357 / math.pi) * 2 ** (-12 / 17.0), halve=17,
                      mouth=0.1844 / (2 * math.pi * math.sqrt(0.1844 * 0.2357 / math.pi)), cutup=0.7,
                      flue=0.015, pressure=870.0, end="stopped", wood=True, offset=1.0),
    # Rohrflöte (the koppelflute's and the nazard's form, half-covered): C
    # 2.66 in on root 8, mouth 1/4, cut-up ~1/2 (arched), the chimney 1/4 the
    # body's diameter and 0.4 its length (Audsley: 1/4 D, 1/3-1/2 L)
    "rohrflute": dict(d_c=0.0676 * 2 ** (12 / 16.0), halve=16, mouth=0.25, cutup=0.5, flue=0.015,
                      pressure=870.0, end="chimney", chimney=(0.4, 0.25), offset=1.0),
    # Waldflöte as Audsley's English one, OPEN WOOD of the Melodia's scale
    # (CC 3 1/4 x 4 1/4 in, halving on the 19th), Clarabella-like cut-up 1/3
    "waldflute": dict(d_c=2 * math.sqrt(0.0826 * 0.1080 / math.pi), halve=18,
                      mouth=0.0826 / (2 * math.pi * math.sqrt(0.0826 * 0.1080 / math.pi)), cutup=0.33,
                      flue=0.015, pressure=870.0, end="open", wood=True, offset=1.0),
    # ---- the strings (AOB2 p.550-558; organ_notes 1.5): Viola da Gamba, OTC
    # spec, cylindrical, CC 3.51 in on 1:2.519 (halving on the 19th), mouth
    # 1/4 of the circumference, cut-up 1/4, and a HARMONIC BRIDGE -- which
    # "curbs [the pipe] back to the ground tone" from the octave a narrow scale
    # speaks: the fundamental's regime, which the harmonic balance solves
    "gamba": dict(d_c=0.0892, halve=18, mouth=0.25, cutup=0.25, flue=0.015, pressure=870.0, end="open",
                  offset=1.0, morph=True, bridge=True),         # (reached from the principal: morph())
    # Tierce: open metal at a flute's (the Rohrflöte's) wider scale, cut-up 1/3
    "tierce": dict(d_c=0.0676 * 2 ** (12 / 16.0), halve=16, mouth=0.25, cutup=0.33, flue=0.015,
                   pressure=870.0, end="open", offset=1.0),
}


# ---- AUDSLEY'S HOBOKEN ORGAN (The Organ of the Twentieth Century, 1919, ch.
# XVII: the specification he wrote for it; examples/audsley_hoboken.json, read
# from the text, each figure checked against its scale's rule). Its stops on
# their divisions' winds -- First Organ 4 in, Second 3, Third 4 1/2, Pedal 5
# (inches of water). His scales are printed at the stop's lowest pipe (CC; the
# Pedal's CCC): d_c is worked back to the 65.4 Hz pipe by the stop's halving.
# He writes cut-ups as a share of the pipe's DIAMETER ("not more than 1/4"):
# here over the mouth's width (mouth x pi). Where he leaves a dimension to the
# voicer it is named, as GM 19's were: a metal flue's windway 0.015 D, a cut-up
# 1/4 of the width for strings and dulcianas, 1/3 for open wood, 0.6 for his
# stopped wood (a Lieblichgedeckt's sweeter than a Bourdon's 0.7). His narrow
# 2/9 mouths (the Dulcianas, the Dolce) are held to their ground tone as the
# Gamba is, reached from the principal (morph): from a cold start the solver
# finds them overblown, as an unvoiced pipe would be.
_IN = 0.0254                 # m
_INWG = 249.09               # Pa an inch of water
A_FIRST, A_SECOND, A_THIRD, A_PEDAL = 4.0 * _INWG, 3.0 * _INWG, 4.5 * _INWG, 5.0 * _INWG


BEDOS_ISING, BEDOS_STOPPED_ISING = 2.4, 2.0


def bedos_stops(path=None):
    """THE FRENCH ORGAN'S FLUE STOPS (examples/saint_guilhem_bedos.json, written by saint_guilhem_spec.py from
    Dom Bédos): each flue stop of the specification as a construction here -- "sg_<division>_<name>" -- its
    straight-line scale between the keys he gives at the organ's pitch, his mouth (a quarter of the round),
    cut-up and windways, on the organ's one wind. Named where he leaves it to the voicer: the windway's share
    of the diameter under his ceiling (0.015, as GM 19's), the lip's offset. His pipes carry no nicks.
    - a Bourdon: its wooden basses (keys 1-13, plain stopped) and its metal trebles each on their own line,
      the chimneys from D2 (the organ's; key 15)
    - a compound stop is one construction for all its rows (a compound rank's tables are one pipe's, read at
      each row's pitch): the Plein-jeu's the scale he gives it (its line from the 2' pipe up: no row here
      goes under it); a Cornet's FOUR OPEN ROWS' pipes (Prestant, Nasard, Quarte, Tierce: their eight
      diameters, least squares on his straight line) -- its Bourdon row then sounds as an open pipe of that
      width, which it is not: a named limit
    - the Pedal's Flûte, square wood: the circle of its area, its mouth the whole of a side"""
    import json
    import unicodedata
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "saint_guilhem_bedos.json")
    d = json.load(open(path))
    cv = d["conventions"]
    c1 = 65.406 * cv["pitch_hz"] / 440.0                   # key 1, an 8' C at the organ's pitch
    p = cv["wind_mm_water"] * 9.80665
    ww = cv["windway_mm"]
    steps = [(c1 * 0.5 * 1.3, ww["16ft"] * 1e-3), (c1 * 1.3, ww["8ft"] * 1e-3), (1e9, ww["smaller"] * 1e-3)]
    hz = lambda f1, k: f1 * 2 ** ((k - 1) / 12.0)
    out = {}
    for st in d["stops"]:
        key = "sg_%s_%s" % ({"G": "go", "P": "pos", "R": "rec"}[st["division"][0]] if st["division"][1] != "é" or st["division"][0] == "R" else "ped",
                            "".join(c for c in unicodedata.normalize("NFD", st["name"].lower()) if c.isascii() and c.isalnum()))
        # THE WIND AT THE MOUTH, his rule (a pipe that octaves "on bouche un peu le pied": as much wind as it
        # takes, short of the octave). From cold (jet_probe/onset_scan, 2026-12-07) his Montre, mouth cut a fifth
        # of its width, holds its ground tone at an Ising number of 2.0, 2.4 and 2.8 over its whole compass (at
        # 2.8 its lowest C takes 96 periods to speak) and octaves or is silent at 3.2; at a smooth pipe's 1.6
        # (the church principal's, cut 0.32) it is 13 dB under that principal and will not start. 2.4 taken: a
        # step under the limit, speech in 24-42 periods. The stopped pipes 2.0 (at 3.2 silent)
        base = dict(mouth=0.25, flue=0.015, windway_max=steps, pressure=p, offset=1.0, ising=BEDOS_ISING)
        if st["kind"] == "mixture":
            dm = next(s2 for s2 in d["stops"] if s2["kind"] == "mixture" and "diameters_mm" in s2)["diameters_mm"]
            # (his Plein-jeu scale's keys are the 4' row's: key 13 its 2' pipe, key 61 four octaves over it)
            out[key] = dict(base, d_line=((dm["C13"] * 1e-3, 4 * c1), (dm["C61"] * 1e-3, 64 * c1)), cutup=0.2, end="open")
            continue
        if st["kind"] == "cornet":
            # (the Grand Cornet from c'; the Récit's from tenor F -- "Il commence au second F ut fa du Clavier",
            #  art. 252, and its first Bourdon pipe "a 17 pouces 5 lignes de hauteur", art. 253: 471 mm, a stopped
            #  pipe near 180 Hz. Taken an octave lower until 2026-12-07: every pipe an octave too narrow)
            lo = 4 * c1 if "middle C" in st["compass"] else c1 * 2 ** (17 / 12.0)
            span = 24 if "middle C" in st["compass"] else 31
            xs, ys = [], []
            for row, mult in (("Prestant", 2), ("Nazard", 3), ("Quarte", 4), ("Tierce", 5)):
                a, b = st["diameters_mm_low_high"][row]
                xs += [1.0 / (lo * mult), 1.0 / (lo * mult * 2 ** (span / 12.0))]
                ys += [a * 1e-3, b * 1e-3]
            n = len(xs)
            mx, my = sum(xs) / n, sum(ys) / n
            m = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
            fa, fb = lo * 2, lo * 5 * 2 ** (span / 12.0)
            out[key] = dict(base, d_line=((my + m * (1 / fa - mx), fa), (my + m * (1 / fb - mx), fb)),
                            cutup=st["cutup_of_mouth_width"], end="open")
            # ITS BOURDON ROW, a rank of its own (tonelib stop_brings): chimneyed pipes on his Bourdon row's own
            # diameters, first pipe to last ("Les cheminées du Bourdon ont la moitié de la hauteur des tuyaux & le
            # quart de leur diametre", art. 253), cut up a quarter as his stopped pipes. (Until 2026-12-07 it
            # sounded as an open pipe on the open rows' line.)
            bd = st["diameters_mm_low_high"]["Bourdon"]
            out[key + "bourdon"] = dict(base, d_line=((bd[0] * 1e-3, lo), (bd[1] * 1e-3, lo * 2 ** (span / 12.0))),
                                        cutup=0.25, end="chimney", chimney=(0.5, 0.25), ising=BEDOS_STOPPED_ISING)
            continue
        if st["kind"] != "flue":
            continue
        f1 = c1 * 8.0 / st["footage"]
        form = st["pipe_form"]
        end = "chimney" if "himney" in form else "stopped" if form.startswith("stopped") else "open"
        dm = st["diameters_mm"]
        bass = dm.get("bass_wood")
        dm = dm.get("trebles", dm)
        ks = sorted(int(k) for k in dm)
        ka, kb = ks[0], max(k for k in ks if k <= 49)
        line = ((dm[str(ka)] * 1e-3, hz(f1, ka)), (dm[str(kb)] * 1e-3, hz(f1, kb)))
        if bass:
            # (the 13 wooden basses: their own line to key 13, the metal pipes' from key 14)
            line = ((bass["1"] * 1e-3, hz(f1, 1)), (bass["13"] * 1e-3, hz(f1, 13)),
                    (line[0][0] + (line[1][0] - line[0][0]) * (1 / hz(f1, 14) - 1 / line[0][1]) / (1 / line[1][1] - 1 / line[0][1]), hz(f1, 14)),
                    line[1])
        s = dict(base, d_line=line, cutup=st["cutup_of_mouth_width"], end=end)
        if end != "open":
            s["ising"] = BEDOS_STOPPED_ISING
        if end == "chimney":
            s["chimney"] = (0.4, 0.25)                     # (Bédos: at most half the body's diameter; Audsley's 1/4, 0.4 L)
            s["chimney_from"] = hz(f1, 14.5)               # (Lehn: chimneys from D2)
        if "wood" in st["material"] and end == "open":
            # (a square pipe by its side: the circle of its area, the mouth the whole side over that circle's round)
            k = 2.0 / math.sqrt(math.pi)
            s.update(wood=True, d_line=tuple((dd * k, ff) for dd, ff in line), mouth=1.0 / (math.pi * k))
        out[key] = s
    return out


def _a_dc(d_in, footage, halve, semis=0.0):
    """d_c (m) from a pipe of d_in inches, the stop's lowest (or `semis` up) at
    `footage` feet."""
    f = 65.406 * (8.0 / footage) * 2 ** (semis / 12.0)
    return d_in * _IN * 2 ** (12 * math.log2(f / 65.406) / halve)


def _a_wood(w_in, d_in, footage, halve, semis=0.0):
    """A wood pipe's (d_c, mouth): the circle of its inside area, its mouth the
    whole of its narrower side over that circle's round."""
    d = 2 * math.sqrt(w_in * d_in / math.pi)
    return _a_dc(d, footage, halve, semis), w_in / (math.pi * d)


def _a_cut(mouth, of_diameter):
    """A cut-up given as a share of the diameter, over the mouth's width."""
    return of_diameter / (mouth * math.pi)


def _a_flue(d_c, halve, mouth, cutup, pressure, end="open", **kw):
    return dict(d_c=d_c, halve=halve, mouth=mouth, cutup=cutup, flue=0.015, pressure=pressure, end=end,
                offset=1.0, **kw)


_AW = {k: _a_wood(*v) for k, v in {
    "majorflute": (3.34, 4.26, 8, 17), "minorflute": (2.22, 2.84, 4, 17),
    "lgedeckt16": (4.10, 4.62, 16, 17), "lgedeckt8": (2.20, 3.21, 8, 20),
    "flautodamore": (2.05, 2.58, 8, 18),
    # (the Orchestral Flute: only its tenor F, the first harmonic pipe, is printed -- 1.13 x
    #  1.39 in, 17 semitones up the 4' rank (349 Hz); his usual 1:2.66 taken)
    "orchflute": (1.13, 1.39, 4, 17, 17.0),
    "dprincipal32": (11.40, 14.52, 32, 17), "gprincipal16": (10.08, 12.84, 16, 17),
    "contrabasso16": (5.70, 7.26, 16, 17), "bourdon16": (7.26, 9.25, 16, 17),
}.items()}

STOPS.update({
    # FIRST ORGAN, FIRST SUBDIVISION (open; 4 in). The Double Principal 16: CC 10.04 in,
    # 1:2.66, mouths 2/7, cut up "not more than one-fourth the diameter"
    "a_dprincipal16": _a_flue(_a_dc(10.04, 16, 17), 17, 2 / 7, _a_cut(2 / 7, 0.25), A_FIRST),
    # Grand Principal 8: CC 6.68 in, mouths 5/14, "not to greatly exceed 1/4 D"
    "a_gprincipal8": _a_flue(_a_dc(6.68, 8, 17), 17, 5 / 14, _a_cut(5 / 14, 0.25), A_FIRST),
    # Major Principal 8: CC 6.16 in, 2/7, 1/4 D (the organ's reference stop)
    "a_mprincipal8": _a_flue(_a_dc(6.16, 8, 17), 17, 2 / 7, _a_cut(2 / 7, 0.25), A_FIRST),
    # Grand Viol 8: CC 4.26 in, mouths 1/4, harmonic-bridges (reached from the principal: morph)
    "a_grandviol8": _a_flue(_a_dc(4.26, 8, 17), 17, 0.25, 0.25, A_FIRST, morph=True, bridge=True),
    # Major Octave 4: CC 3.48 in, 2/7, 1/4 D
    "a_moctave4": _a_flue(_a_dc(3.48, 4, 17), 17, 2 / 7, _a_cut(2 / 7, 0.25), A_FIRST),
    # FIRST ORGAN, SECOND SUBDIVISION (swell-box 1; 4 in). Major Flute 8, open wood: CC
    # 3.34 x 4.26 in, 1:2.66, DOUBLE MOUTHS from tenor F# (185 Hz)
    "a_majorflute8": _a_flue(_AW["majorflute"][0], 17, _AW["majorflute"][1], 1 / 3, A_FIRST, wood=True,
                             mouths=2, mouths_from=185.0 * 2 ** (-0.5 / 12)),
    # Minor Flute 4, open wood: CC 2.22 x 2.84 in, 1:2.66
    "a_minorflute4": _a_flue(_AW["minorflute"][0], 17, _AW["minorflute"][1], 1 / 3, A_FIRST, wood=True),
    # Octave Quint 2 2/3: CC 2.41 in, 1:2.66, mouths 1/4
    "a_oquint": _a_flue(_a_dc(2.41, 8 / 3, 17), 17, 0.25, 0.32, A_FIRST),
    # Super-Octave 2: CC 1.91 in, 1:2.3 (halving on the 21st), mouths 1/4
    "a_soctave2": _a_flue(_a_dc(1.91, 2, 20), 17 + 3, 0.25, 0.32, A_FIRST),
    # Grand Cornet V (4, 2 2/3, 2, 1 3/5, 1 1/3): its scales "medium" to "Dulciana" --
    # one pipe for its five ranks (a compound rank's), the Twelfth's medium scale
    "a_gcornet": _a_flue(_a_dc(2.41, 8 / 3, 17), 17, 0.25, 0.32, A_FIRST),
    # SECOND ORGAN, FIRST SUBDIVISION (swell-box 2; 3 in). Lieblichgedeckt 16, stopped
    # wood: CC 4.10 x 4.62 in, 1:2.66
    "a_lgedeckt16": _a_flue(_AW["lgedeckt16"][0], 17, _AW["lgedeckt16"][1], 0.6, A_SECOND, "stopped", wood=True),
    # Geigenprincipal 8: CC 4.62 in, 1:2.66, 2/7 (Diapason and Viol blended: cut a
    # little higher than the Principals', 0.30 of the width)
    "a_geigen8": _a_flue(_a_dc(4.62, 8, 17), 17, 2 / 7, 0.30, A_SECOND),
    # Lieblichgedeckt 8, stopped wood: CC 2.20 x 3.21 in, 1:2.3
    "a_lgedeckt8": _a_flue(_AW["lgedeckt8"][0], 20, _AW["lgedeckt8"][1], 0.6, A_SECOND, "stopped", wood=True),
    # Lieblichflote 4, metal: CC 2.05 in, 1:2.66 (its form unstated: a Lieblich's, stopped)
    "a_lflote4": _a_flue(_a_dc(2.05, 4, 17), 17, 0.25, 0.5, A_SECOND, "stopped"),
    # Dolce Cornet V: "five ranks of pipes of Dulciana scale" (its composition lost in the scan)
    "a_dcornet": _a_flue(_a_dc(3.51, 8, 18), 18, 2 / 9, 0.35, A_SECOND, morph=True),
    # SECOND ORGAN, SECOND SUBDIVISION (swell-box 3; 3 in). Dulciana 8: CC 3.51 in, 1:2.519,
    # mouths 2/9, "kept as low as the proper voicing will permit" -- for "pure singing
    # organ-tone ... absolutely free of string tone": in the model that is 0.35 of the
    # width (h2-h4 -2/-7/-11 dB at C4; at the string's 0.25 it IS the Gamba, +2/0/-3)
    "a_dulciana8": _a_flue(_a_dc(3.51, 8, 18), 18, 2 / 9, 0.35, A_SECOND, morph=True),
    # Viola da Gamba 8, tin: the same scale and mouths, with harmonic-bridges
    "a_gamba8": _a_flue(_a_dc(3.51, 8, 18), 18, 2 / 9, 0.25, A_SECOND, morph=True, bridge=True),
    # Viola d'Amore 8: conical, "diameters at top one-half of those at the mouth" (tuned
    # a few beats sharp: its rank's ratio)
    "a_vdamore8": _a_flue(_a_dc(3.51, 8, 18), 18, 2 / 9, 0.25, A_SECOND, "conical", taper=0.5, morph=True),
    # THIRD ORGAN, FIRST SUBDIVISION (swell-box 2; 4 1/2 in). Dolce 8: INVERTED conical,
    # mouth CC 2.90 in, top 3.65, 1:2.519, mouths 2/9, "cut low"
    "a_dolce8": _a_flue(_a_dc(2.90, 8, 18), 18, 2 / 9, 0.25, A_THIRD, "conical", taper=3.65 / 2.90, morph=True),
    # Flauto d'Amore 8: wood, "half-covered, having pierced stoppers": CC 2.05 x 2.58 in,
    # 1:2.519 -- the stopper's hole a short chimney (its length the stopper's, ~1/16 of
    # the body; its bore 0.3 of the pipe's)
    "a_flautodamore8": _a_flue(_AW["flautodamore"][0], 18, _AW["flautodamore"][1], 0.5, A_THIRD, "chimney",
                               wood=True, chimney=(0.06, 0.3)),
    # Orchestral Flute 4: open wood, HARMONIC (double length) from written F (sounding F4)
    "a_orchflute4": _a_flue(_AW["orchflute"][0], 17, _AW["orchflute"][1], 1 / 3, A_THIRD, wood=True,
                            harmonic_from=349.23 * 2 ** (-0.5 / 12)),
    # Orchestral Piccolo 2: metal, CC 1.47 in, 1:2.66, harmonic from tenor C (sounding C5)
    "a_piccolo2": _a_flue(_a_dc(1.47, 2, 17), 17, 0.25, 0.30, A_THIRD, harmonic_from=523.25 * 2 ** (-0.5 / 12)),
    # THIRD ORGAN, SECOND SUBDIVISION (swell-box 3; 4 1/2 in). Minor Principal 8: CC 5.24
    # in, 1:2.66, mouths 1/4
    "a_mprincipal8b": _a_flue(_a_dc(5.24, 8, 17), 17, 0.25, 0.32, A_THIRD),
    # Violoncello 8, tin: CC 2.48 in, 1:2.519, harmonic-bridges (mouths the voicer's: 1/4)
    "a_cello8": _a_flue(_a_dc(2.48, 8, 18), 18, 0.25, 0.25, A_THIRD, morph=True, bridge=True),
    # Concert Violin 8, tin: CC 2.05 in, 1:2.13 (halving on the 23rd), harmonic-bridges
    "a_violin8": _a_flue(_a_dc(2.05, 8, 22), 22, 0.25, 0.25, A_THIRD, morph=True, bridge=True),
    # PEDAL (5 in). Double Principal 32, open wood: CCC 11.40 x 14.52 in, 1:2.66,
    # harmonic-bridges ("a leaning toward a string quality ... promptness of speech")
    "a_dprincipal32": _a_flue(_AW["dprincipal32"][0], 17, _AW["dprincipal32"][1], 0.3, A_PEDAL, wood=True,
                              morph=True, bridge=True),
    # Grand Principal 16, open wood: CCC 10.08 x 12.84 in, 44 pipes (its 8' derived)
    "a_gprincipal16": _a_flue(_AW["gprincipal16"][0], 17, _AW["gprincipal16"][1], 1 / 3, A_PEDAL, wood=True),
    # Contra-Basso 16, open wood: CCC 5.70 x 7.26 in, harmonic-bridges, 44 pipes
    "a_contrabasso16": _a_flue(_AW["contrabasso16"][0], 17, _AW["contrabasso16"][1], 0.3, A_PEDAL, wood=True,
                               morph=True, bridge=True),
    # Dulciana 16, zinc: CCC 6.26 in, 1:2.519, mouths 2/9, 44 pipes
    "a_dulciana16": _a_flue(_a_dc(6.26, 16, 18), 18, 2 / 9, 0.35, A_PEDAL, morph=True),
    # Bourdon 16, stopped wood: CCC 7.26 x 9.25 in, 1:2.66
    "a_bourdon16": _a_flue(_AW["bourdon16"][0], 17, _AW["bourdon16"][1], 0.7, A_PEDAL, "stopped", wood=True),
    # Compensating Mixture III (4, 2 2/3, 2): "full-scaled Principal pipes", 1:sqrt8
    # (halving on the 17th), rank 1's CCC 4.10 in
    "a_compmixture": _a_flue(_a_dc(4.10, 4, 16), 16, 0.25, 0.32, A_PEDAL),
})

# ---- THE FRENCH ORGAN (J.-P. Cavaillé 1782-89, Saint-Guilhem-le-Désert, as a Dom Bédos organ: bedos_stops)
STOPS.update(bedos_stops())

# ---- THE GERMAN ORGAN (Piteå's stop list as a Töpfer organ; examples/german_organ.json)
TOEPFER_ISING = 99.0


def toepfer_key(st):
    """A German stop's construction name: de_<division>_<name>."""
    import unicodedata
    div = {"Pedal": "ped", "Hauptwerk": "hw", "Positiv": "pos", "Schwellwerk": "sw"}[st["division"]]
    return "de_%s_%s" % (div, "".join(c for c in unicodedata.normalize("NFD", st["name"].lower()) if c.isascii() and c.isalnum()))


def toepfer_stops(path=None):
    """THE GERMAN ORGAN'S FLUE STOPS (examples/german_organ.json, written by german_organ_spec.py from J. G.
    Töpfer's Lehrbuch der Orgelbaukunst, 1855): each as a construction here, "de_<division>_<name>".
    - the scale: the tone its table gives the 8-foot C in its numbered normal series, the diameter doubling in
      that series' 16, 17 or 18 semitones (a square wooden pipe: the circle of its area -- which is that
      tone's own diameter, his square side being the square of equal area; the Doppelflöte's oblong, twice
      as deep as its lip is wide, the circle of twice that)
    - the mouth a quarter of the round, a wooden pipe's its whole side; the cut-up HIS fraction (of the
      diameter; of a wooden pipe's side) as a share of that mouth, at every key
    - the windway HIS table's, at every key (its column in lines at each c; between and beyond by the
      table's own ratio): "flue" 1 so that the windway_max rows alone give it
    - the wind his 35 Grad, 42 Weimar lines of water
    Named, the voicer's (he gives none): the wind at the mouth (the toe: an Ising number, as the other
    organs'), the lip's place in the sheet (flutes and stopped pipes centred, as Ben's ear settled the
    church organ's), no nicks (his Kernstiche not read)."""
    import json
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "german_organ.json")
    d = json.load(open(path, encoding="utf-8"))
    cv = d["conventions"]
    mm = cv["line_mm"] * 1e-3
    pm = next(s2 for s2 in d["stops"] if s2["name"] == "Principal 8")["mouth_pressure_pa"]   # (a stop whose table prints no air)
    names = {"c": 0, "cs": 1, "d": 2, "ds": 3, "e": 4, "f": 5, "fs": 6, "g": 7, "gs": 8, "a": 9, "as": 10, "b": 10, "h": 11}

    def semis(note):
        i = 2 if note[1:2] == "s" else 1
        return 12 * (int(note[i:]) + 1) + names[note[:i]]

    hz = lambda n: 65.406 * 2 ** (n / 12.0)

    def windways(sc, halve=None):
        """the table's windway at every semitone from the 32-foot C to the top: log-linear between its c's,
        below them its last ratio carried on; ABOVE the smallest pipe it prints a windway for (his columns
        stop at c4 or c5, and are blank there in §§ 464 and 466), the windway keeps its share of the pipe --
        narrowing as the scale does. Rows (the pipe's Hz plus a quarter tone, m) for windway_max"""
        pts = sorted((semis(n), float(v)) for n, v in sc["windway_lines"].items())
        halve = float(halve or sc.get("doubles_in_semitones", 18))
        rows = []
        for k in range(-24, 97):
            i = max(0, min(len(pts) - 2, next((j for j in range(len(pts) - 1) if k <= pts[j + 1][0]), len(pts) - 2)))
            (ka, va), (kb, vb) = pts[i], pts[i + 1]
            v = va * (vb / va) ** ((k - ka) / float(kb - ka)) if k <= kb else vb * 0.5 ** ((k - kb) / halve)
            rows.append((hz(k + 0.5), mm * v))
        return rows

    out = {}
    for st in d["stops"]:
        if st["kind"] == "reed":
            continue
        key = toepfer_key(st)
        sc = st["scale"]
        form = st["pipe_form"]
        # THE WIND AT THE MOUTH is his: the sheet's speed his air quantity gives through his windway (about 28 m/s
        # in every table, 470-490 Pa behind the windway of the bellows' 806) -- no toe closed by rule (ising 99).
        # From cold (jet_probe/onset_scan, 2026-12-08) the Principal on it speaks its ground tone C2-C9
        base = dict(mouth=st["mouth_share_of_round"], cutup=st["cutup_share_of_mouth_width"], flue=1.0,
                    pressure=st.get("mouth_pressure_pa", pm), offset=1.0, end="open", ising=TOEPFER_ISING)
        if "tone_at_8ft_c" in sc:
            base.update(d_c=sc["mm_at_8ft_c"] * 1e-3, halve=sc["doubles_in_semitones"], windway_max=windways(sc))
        else:
            # (a table of pipes, no numbered scale: straight between the pipes it gives, as Dom Bédos' line; the
            #  windway the narrow Principal's -- § 450a/b print none)
            base.update(d_line=tuple((dd * 1e-3, hz(semis(n))) for n, dd in st["diameters_mm"]),
                        windway_max=windways(next(s2 for s2 in d["stops"] if s2["name"] == "Principal 4")["scale"]))
        s = dict(base)
        if form.startswith("stopped"):
            s.update(end="stopped", offset=0.10)
            if "chimney" in form:
                # (§ 469, after Dom Bédos: half the pipe's length, a quarter of its width; from the 4-foot c up)
                s.update(end="chimney", chimney=(0.5, 0.25), chimney_from=hz(11.5))
            if st["material"] == "wood":
                s.update(wood=True, lip=0.5)
            if "beards" in st:
                # (box beards half to two thirds of the mouth's width, § 470; the Quintatön's angle beards unsized)
                s["beard"] = 0.58 if "box" in st["beards"] else 0.5
        elif "conical" in form or "narrowing" in form:
            s.update(end="conical", taper=st["taper"], offset=0.10)
        elif st["material"] == "wood" or "double length" in form:
            s.update(offset=0.10)                       # (an open flute's lip, centred)
            if st["material"] == "wood":
                s["wood"] = True
        if "double length" in form or "overblowing" in form:
            s["harmonic_from"] = hz(semis(sc["harmonic_from"]) - 0.5)
        if st.get("double_mouths_from"):
            # (the oblong: twice as deep as its lip side, a mouth on each narrow side from the 4-foot c)
            k = math.sqrt(2.0)
            s.update(d_c=s["d_c"] * k, mouth=s["mouth"] / k, mouths=2, mouths_from=hz(semis(st["double_mouths_from"]) - 0.5))
        if st.get("front_plates"):
            # (Haas's slanting front plate, § 433: a plate under the mouth as wide as the cut-up is high)
            s["beard"] = s["cutup"]
            # ...and they do a harmonic bridge's work: the sheet guided, the pipe held on its ground tone on a
            # string's wind (his air gives Ising 4.0-4.4: a bare pipe's ground tone is not found there -- the bake
            # stopped "silent at 261.6 Hz", 2026-12-08). As our other strings: bridged, reached from the principal
            s.pop("ising", None)
            s.update(bridge=True, morph=True)
        if (st.get("scale") or {}).get("section") == "§ 467":
            # (his narrowest Principal scale on his wind, Ising 3.2 at its lowest pipe: not found from cold -- the
            #  bake stopped "silent at 261.6 Hz" -- and sounding at every pitch reached from the principal's)
            s["morph"] = True
        out[key] = s
        if st["kind"] == "cornet":
            fs, fsh = st["fundamental_scale"], st["fundamental_shares"]
            out[key + "rohr"] = dict(mouth=fsh["mouth_share_of_round"], cutup=fsh["cutup_share_of_mouth_width"], flue=1.0,
                                     pressure=st["fundamental_wind"]["mouth_pressure_pa"], offset=0.10, d_c=fs["mm_at_8ft_c"] * 1e-3, halve=fs["doubles_in_semitones"],
                                     windway_max=windways(fs), end="chimney", chimney=(0.5, 0.25), chimney_from=hz(11.5),
                                     ising=TOEPFER_ISING)
    return out


STOPS.update(toepfer_stops())

# AUDSLEY'S PIPES TAKEN AS NICKED (stop "nicks": jetwave.NICKS) -- AN ASSUMPTION until his chapters on voicing
# are read rank by rank: an American organ of 1900 on 3 1/2 to 4 1/2 in of wind, the nicked languid the practice of
# its day; one value for all (1 = the jet turbulent from the flue). The church organ's and Dom Bedos' pipes are
# left smooth (0) until their own sources are read.
for _k in [k for k in STOPS if k.startswith("a_")]:
    STOPS[_k].setdefault("nicks", 1.0)
# ...but his WOOD pipes with a harmonic bridge carry none ("In pipes yielding string-tone, in which the blocks are
# cut to a sharp edge, and the harmonic-bridge or frein harmonique is used, nicking is seldom adopted. All the
# pipes of this class in our possession have no nicks on either block or cap", Art of Organ-Building II, the chapter on voicing)
for _k in ("a_contrabasso16", "a_dprincipal32"):
    STOPS[_k]["nicks"] = 0.0
# THE WOOD STOPPED PIPES' THICK UPPER LIP (Audsley, the same volume: the Lieblichgedeckt's "may vary from a quarter
# to half an inch (the thicker producing a rounder tone)", the Bourdon's "from a quarter of an inch to nearly an
# inch"): half the cut-up -- 17 mm at the 8' rank's low C, 6 mm at middle C. Which of his range each rank had he
# does not say: the share is an assumption inside it
for _k in ("a_lgedeckt16", "a_lgedeckt8", "a_bourdon16"):
    STOPS[_k]["lip"] = 0.5

# AUDSLEY'S OPEN WOOD FLUTES VOICED AS THE LITERATURE's FLUTE (Ben 2026-12-05, flute_ear_takes
# --centred take e: "e sounds perfect"). Fletcher & Douglas (JASA 68, 1980) and Pykett: a flute's
# upper lip centred on the jet ("zero or thereabouts": the even harmonics weak, the hollow tone),
# its cut-up high (an open flute's at least 13 mm at middle C, a principal's 9.5), and the jet's
# swing at the lip where Fletcher's measurements fit, ~2 jet widths (sat; every other stop keeps
# ETA_SAT's 3, as approved). At 1/3, offset 1.0, swing 3 these came out BRIGHTER than his
# principals (middle C h2/h3/h4 -3/-10/-15 dB); now -32/-21/-47 (Claribel, Hohlflote measured:
# h3 25-30 dB down). Audsley leaves these to the voicer: named, by ear.
# ...and the other open flutes, the same takes (Ben 2026-12-05, flute_ear_takes --flute: "Sounds
# good"): the church's Waldflote 2 (its octave had led, the fundamental nearly gone) and Audsley's
# Piccolo 2 (harmonic from tenor C; its h3 had led, the marginal solve -- now it speaks on its own)
for _k in ("a_majorflute8", "a_minorflute4", "a_orchflute4", "waldflute", "a_piccolo2"):
    STOPS[_k].update(cutup=0.60, offset=0.10, sat=2.0)
# THE STOPPED FLUTES WITH THE LIP CENTRED (Ben 2026-12-05, flute_ear_takes --stopped: "They sound good"):
# Pykett's measured Stopped Diapason (Walker 1858, mid-compass) has its 3rd harmonic about 15 dB under the
# fundamental, the evens weak; at offset 1.0 ours were 19-27 dB under (the church Gedackt 27, dull) and the
# Lieblichgedeckt 8's bass 5th harmonic rose to 4 dB under. Centred: the 3rd 14-16 dB under across the compass,
# that 5th 22. The cut-up and the jet's swing kept (at swing 2 a stopped pipe's 3rd falls, and the
# Lieblichgedeckt 8's treble went silent). The Bourdons not: theirs already 17-18 dB under, and Audsley's
# falls silent centred. The Rohrflote is the church's Koppelflote 4 and Nazard
for _k in ("gedakt", "rohrflute", "a_lgedeckt16", "a_lgedeckt8", "a_lflote4"):
    STOPS[_k].update(offset=0.10)
# A LATE JET (jet_phase, rad; see geometry) is a stop's own voicing variable, set on none: tried on the flutes
# and stopped ranks (2026-12-06, 4.0-4.6) it took their twelfth down 5-10 dB but their speech from 14-45
# periods to 35-76 (measured flutes 25-30) and their trebles 100-200 cents flat of their own resonance; with
# the jet rolled up by its swing (JET_ROLL) lateness moves the twelfth by under 1 dB and only costs speech


def geometry(stop, f0, toe=True):
    """The pipe's dimensions at sounding pitch f0: radius, mouth width B,
    cut-up W, flue height h -- from the stop's scale halving every `halve`
    semitones from its C -- and its foot pressure p (the toe's: VOICE_ISING)."""
    s = STOPS[stop] if isinstance(stop, str) else stop
    if JET_MODEL == "carried":
        import jetwave as JW
        JW.NICKS[0] = float(s.get("nicks", 0.0))        # (the pipe being solved: its jet's state is jetwave's)
        JW.SLOW[0] = bridge_slow(s)
    semis = 12 * math.log2(f0 / 65.406)
    if "d_line" in s:
        # a STRAIGHT-LINE scale (Dom Bédos' diapason, art. 266): the diameter linear in the pipe's LENGTH
        # between two pipes he gives -- (d, Hz) of the larger, (d, Hz) of the smaller; the line carried on past them
        # (more than two pipes given: straight between each pair, largest first -- his Bourdon's wooden basses
        #  and metal trebles, each on its own line)
        pts = s["d_line"]
        i = next((j for j in range(len(pts) - 1) if f0 <= pts[j + 1][1]), len(pts) - 2)
        (da, fa), (db, fb) = pts[i], pts[i + 1]
        d = db + (da - db) * (1.0 / f0 - 1.0 / fb) / (1.0 / fa - 1.0 / fb)
        d = max(d, s.get("d_min", 0.6 * pts[-1][0]))
    else:
        d = s["d_c"] * 0.5 ** (semis / s["halve"])
    a = d / 2
    B = s["mouth"] * math.pi * d
    W = s["cutup"] * B
    h = s["flue"] * d
    if "windway_max" in s:
        # the pipe maker's windway (Bédos art. 939: one ligne at 16', 3/4 at 8', half a ligne for smaller
        # pipes, "narrowed in the voicing"): the widest the voicer starts from, (longest pipe's Hz, m) rows
        h = min(h, next((hm for fm, hm in s["windway_max"] if f0 <= fm), s["windway_max"][-1][1]))
    if JET_MODEL == "carried":
        # the voicer's pipe: its windway never thinner than he can cut it, its cut-up the stop's share of
        # the mouth at every key, its toe closed where it would overblow
        h = max(h, s.get("windway_min", WINDWAY_MIN_M))
        p = s["pressure"]
        # ...its mouth no higher than the full wind's jet can cross in time: where the wave would reach the
        # lip more than CUT_PHASE_MAX rad after the flue the pipe speaks late -- flat of its own resonance,
        # weak, then not at all (Audsley's Bourdon, cut 0.7: 40-70 cents flat from C3 up and lost to the
        # solver, 2026-12-06) -- and the voicer has cut it lower, as he does every treble. Where he has, the
        # toe is left open: he lowered the mouth to take the wind
        late = s.get("jet_phase")
        if late is None and s.get("flute"):
            late = FLUTE_PHASE
        wcap = _cut_cap(h, p, W, f0, late or CUT_PHASE_MAX)
        if wcap < W:
            W, toe = wcap, False
        elif late and toe:
            # A FLUTE's VOICING (2026-12-06): its jet arrives LATE -- the toe closed until the wave reaches
            # the lip `late` rad after the flue (a principal's comes at ~3, on time: the mouth rule alone
            # voiced every pipe as one, the stopped pipes' twelfth at -2 dB for a measured -13 to -22, the
            # open flutes' -9 for -24 to -31). Late, the jet switches no more gently but drives the ground
            # tone less hard: a Lieblichgedeckt at 4.2 rad -8 / -24 dB (3rd / 5th), 5 dB softer; at 4.6 -14 / -34
            p, toe = _late_wind(h, p, W, f0, late), False
        if toe:
            i0 = math.sqrt(2 * p * h / (RHO * W ** 3)) / f0
            # (a harmonic bridge holds the pipe on its ground tone: the voicer gives it the wind a string's
            #  tone wants, BRIDGE_ISING -- at a principal's 1.6 the toe left Audsley's Concert Violin 9 Pa of
            #  1120 at C2, the rank 16 dB down and no string, 2026-12-06)
            # (a TAPERED pipe's octave mode lies off its octave, so it does not take the octave from cold where a
            #  cylinder would: its toe to TAPER_ISING, where it plays on its own resonance -- Audsley's Dolce and
            #  Viola d'Amore at 1.6 were 15 cents flat of it and 3 dB weaker; at 2.0 and 2.4 both still start on
            #  the ground tone, C2 to C6, 2026-12-06)
            it = s.get("ising", ising_limit(s))
            if i0 > it:
                p = p * (it / i0) ** 2
        if f0 >= s.get("mouths_from", 0.0):
            B = B * s.get("mouths", 1)
        harm = bool(s.get("harmonic_from", 0.0)) and f0 >= s["harmonic_from"] and s["end"] == "open"
        # THE UPPER LIP'S THICKNESS (2026-12-06), the stop's "lip" as a share of the cut-up: a wood stopped pipe's
        # mouth is a tunnel through its front board (Audsley: a Lieblichgedeckt's lip a quarter to half an inch,
        # a Bourdon's to nearly an inch, "the thicker producing a rounder tone") -- its air mass on top of the
        # thin-walled mouth's, the upper modes sharper of the harmonics, and the sheet divided across its face
        # (a chimney flute's basses plain stopped pipes under chimney_from, sounding Hz: Dom Bédos' Bourdon)
        end = "stopped" if s["end"] == "chimney" and f0 < s.get("chimney_from", 0.0) else s["end"]
        return dict(a=a, B=B, W=W, h=h, p=p, end=end, s=s, harm=harm, lipt=max(LIP_THICK_M, s.get("lip", 0.0) * W))
    # THE VOICER'S CUT-UP: the scale halves slower than the wavelength, so a
    # fixed ratio leaves the treble jet too slow for its period and the pipe
    # overblows; voicers cut the treble lower, keeping the jet's transit at
    # the same share of the period it has at VOICE_REF_HZ (never above the
    # stop's own ratio)
    if s.get("voice_lower", True):
        ref = geometry(dict(s, voice_lower=False), VOICE_REF_HZ)
        if ref["W"] * VOICE_REF_HZ / f0 < W:
            W = ref["W"] * VOICE_REF_HZ / f0
            # ...and THE FLUE WITH IT: voicers keep the cut-up in proportion to
            # the windway (the jet's growth goes as W/h; the cut-up alone
            # lowered, the treble jet loses its gain and the pipe falls silent)
            h = W * ref["h"] / ref["W"]
        # ...and wherever the stop's own ratio would make the jet's transit
        # over the cut-up longer than JET_PHASE_MAX of the period (a high-cut
        # Bourdon's bass, where the fundamental can no longer start), the
        # voicer cuts it to that, the flue with it
        wcap = JET_PHASE_MAX * JET_CP * math.sqrt(2 * s["pressure"] / RHO) / (2 * math.pi * f0)
        if W > wcap:
            h = h * wcap / W
            W = wcap
    p = s["pressure"]
    if toe and VOICE_ISING and s.get("voice_lower", True) and f0 < VOICE_REF_HZ:
        ref = geometry(s, VOICE_REF_HZ, toe=False)
        i_ref = math.sqrt(2 * p * ref["h"] / (RHO * ref["W"] ** 3)) / VOICE_REF_HZ
        i0 = math.sqrt(2 * p * h / (RHO * W ** 3)) / f0
        if i0 > i_ref:
            p = p * (i_ref / i0) ** 2
    # (two mouths, a Doppelflöte's: twice the jet, each mouth its own cut-up -- from
    # mouths_from sounding Hz up where the stop has one: Audsley's Major Flute, from tenor F#)
    if f0 >= s.get("mouths_from", 0.0):
        B = B * s.get("mouths", 1)
    harm = bool(s.get("harmonic_from", 0.0)) and f0 >= s["harmonic_from"] and s["end"] == "open"
    end = "stopped" if s["end"] == "chimney" and f0 < s.get("chimney_from", 0.0) else s["end"]
    return dict(a=a, B=B, W=W, h=h, p=p, end=end, s=s, harm=harm)


def _sections(g, L):
    end = g["end"]
    wood = bool(g["s"].get("wood", False))
    if end == "conical":
        return [PI.cone(L, g["a"], g["a"] * g["s"].get("taper", 0.5), wood=wood)], ("open",)
    if end == "stopped":
        return [PI.cylinder(L, g["a"], wood=wood)], ("closed",)
    if end == "chimney":
        cl, cr = g["s"].get("chimney", (0.3, 0.3))
        return [PI.cylinder(L, g["a"], wood=wood)], ("chimney", cl * L, cr * g["a"])
    if g.get("harm"):                   # a harmonic pipe: its vent at VENT_AT of the body
        av = 0.5 * g["s"].get("vent", VENT_DIAMETER) * 2 * g["a"]
        return [PI.cylinder(VENT_AT * L, g["a"], wood=wood), PI.hole(VENT_WALL_M + 0.82 * av, av),
                PI.cylinder((1 - VENT_AT) * L, g["a"], wood=wood)], ("open",)
    return [PI.cylinder(L, g["a"], wood=wood)], ("open",)


def loop_admittance(g, L, f):
    """Y(f) the jet drives: the pipe from its mouth plus the mouth's own
    radiation and lip inertance, in series."""
    secs, end = _sections(g, L)
    w = 2 * math.pi * f
    Sm = g["B"] * g["W"]
    am = math.sqrt(Sm / math.pi)
    Zm = PI.radiation(w, am) + 1j * w * RHO * _lipt(g) / Sm + 1j * w * mouth_mass(g)
    return 1.0 / (PI.input_impedance(f, secs, end) + Zm), secs, end


MOUTH_CORRECTION = os.environ.get("MOUTH_CORRECTION", "if")     # "if" Ingerslev & Frobenius' (the carried jet's); "piston" as it was


def _lipt(g):
    """the upper lip's thickness, m (the stop's "lip" share of the cut-up; metal's LIP_THICK_M)"""
    return g.get("lipt", LIP_THICK_M)


def ears_mass(g):
    """THE EARS' AND THE BEARD'S AIR MASS (2026-12-06), from how the flow spreads outside a mouth B wide and W
    high: cylindrical about the slot out to B / 2, spherical beyond. Ears (the stop's "ears": their projection
    as a share of the mouth's width) keep it cylindrical as far as they reach -- nothing until they project
    more than half the mouth's width; a plate under the mouth (the stop's "beard", the box ear's) halves the
    angle as far as it reaches. Nothing fitted: Sakamoto, Yoshikawa & Angster's pipe (2005; mouth 32.1 x 8.7,
    ears and plate 12 mm) measured 193.8 Hz without ears, 193.8 with, 191.1 boxed (-24 cents) -- this gives
    0 and -27 cents"""
    s = g["s"]
    e, eb = s.get("ears", 0.0) * g["B"], s.get("beard", 0.0) * g["B"]
    B, W, m = g["B"], g["W"], 0.0
    if e > B / 2:
        m += RHO / (math.pi * B) * (math.log(2 * e / B) - (1 - B / (2 * e)))
    if eb > W / 2:
        m += RHO / (math.pi * B) * math.log(min(eb, max(B / 2, e)) / (W / 2))
    return m


def mouth_mass(g):
    """THE MOUTH'S WHOLE AIR MASS (2026-12-06), the inertance its piston's radiation leaves out: the flow
    converging from the bore to a mouth smaller than it. Ingerslev & Frobenius: a mouth of area Am on a pipe
    of radius a lengthens it 2.3 a^2 / sqrt(Am) -- twice the piston's. A LUMPED mass, so the upper modes lie
    sharp of the harmonics (atan(k l) / k shortens with k): Fletcher's measured pipe (1976, Table I: 40 x 40
    x 460 mm, mouth 40 x 10) 321.5, 655.7, 991.5 Hz, Q 50 -- this gives 322.8, 654.2, 997.4, Q 50; the piston
    alone 340, 684, 1033 (its mode 3 22 cents sharp for the measured 48). The flutes' and stopped pipes'
    twelfth, 12-18 dB over any measured one, stood on harmonics that were too well in tune. The carried
    jet's only (verge's organs as they were)"""
    if JET_MODEL != "carried" or MOUTH_CORRECTION != "if":
        return 0.0
    a, Sm = g["a"], g["B"] * g["W"]
    Sp = math.pi * a * a
    d_now = (0.6133 * math.sqrt(Sm / math.pi) + LIP_THICK_M) * Sp / Sm      # (the piston's low-frequency mass -- unflanged, PI.radiation's -- as pipe length)
    return RHO * max(2.3 * a * a / math.sqrt(Sm) - d_now, 0.0) / Sp + ears_mass(g)


def end_ratio(secs, end, f):
    """Each frequency's far-end flow over its mouth flow (0 for a stopper)."""
    if end[0] == "closed":
        return np.zeros(len(f), complex)
    w = 2 * math.pi * f
    if end[0] == "chimney":
        a_end = end[2]
        Zt = PI.input_impedance(f, [PI.cylinder(end[1], end[2])], ("open",))
    else:
        a_end = PI._flat(secs)[-1][2]
        Zt = PI.radiation(w, a_end)
    p, U = Zt.astype(complex), np.ones(len(f), complex)
    for kind_, Ls, a, loss in reversed(PI._flat(secs)):
        if kind_ == "hole":             # (the vent takes its share: the pressure the same either side)
            U = U + p / PI.hole_impedance(f, Ls, a)
            continue
        zc, gm = PI.keefe(w, a, loss)
        ch, sh = np.cosh(gm * Ls), np.sinh(gm * Ls)
        p, U = ch * p + zc * sh * U, sh / zc * p + ch * U
    ratio = 1.0 / U
    if end[0] == "chimney":                      # the chimney's own far end
        zc, gm = PI.keefe(w, end[2])
        Zr = PI.radiation(w, end[2])
        ratio = ratio / (np.cosh(gm * end[1]) + np.sinh(gm * end[1]) * Zr / zc)
    return ratio


def tuned_length(g, f0):
    """The body length whose first loop mode sits at f0."""
    L = C / (2 * f0) * (0.5 if g["end"] in ("stopped", "chimney") else 1.0) * (2.0 if g.get("harm") else 1.0)
    for _ in range(6):
        f = np.linspace(0.7 * f0, 1.3 * f0, 3000)
        md = PI.modes(f, loop_admittance(g, L, f)[0], nmax=1)
        if not md:
            # (a small treble pipe's first mode can sit below the window: its end corrections -- the
            #  mouth's and the open end's -- grow against its length, the Super-Octave's at 0.71 f0 on
            #  the half wavelength by 4.4 kHz and under 0.7 above 4.7 kHz, where the search gave up and
            #  left the pipe a third too long to speak: every 2' rank's sweep ended there, its top
            #  pipes the 4.7 kHz pipe's table -- look below it once)
            f = np.linspace(0.4 * f0, 0.7 * f0, 3000)
            md = PI.modes(f, loop_admittance(g, L, f)[0], nmax=1)
        if not md and g["end"] == "chimney":
            # (a half-covered pipe's first mode can start beyond the window: the Flauto d'Amore's
            #  pierced stopper puts it at 1.32 f0 on the stopped length below tenor F#, where the
            #  search gave up and left the pipe tuned that much sharp -- look above it once; a
            #  chimney's only: an open treble pipe the window misses has its mode nowhere above)
            f = np.linspace(1.3 * f0, 2.0 * f0, 3000)
            md = PI.modes(f, loop_admittance(g, L, f)[0], nmax=1)
        if not md:
            break
        L *= md[0][0] / f0
    return L


def pipe_modes(g, f0):
    """The pipe's modes up to MAX_HZ: (Hz, Q, residue weight, end ratio)."""
    L = tuned_length(g, f0)
    top = min(MAX_HZ, 0.45 * SR)
    f = np.linspace(0.5 * f0, top, int((top - 0.5 * f0) / (f0 / 400.0)))
    Y, secs, end = loop_admittance(g, L, f)
    md = PI.modes(f, Y, nmax=80)
    # real resonances only: plane waves stop at the first cross-mode (ka 1.84),
    # and a peak with Q under MIN_Q is the radiation's slope, not a mode
    md = [m for m in md if m[1] >= MIN_Q and 2 * math.pi * m[0] / C * g["a"] < 1.84]
    er = end_ratio(secs, end, np.array([m[0] for m in md]))
    # each mode a resonance Y_n(s) = A s / (s^2 + s w/Q + w^2): its peak is A Q / w
    return L, [(fm, q, pk * 2 * math.pi * fm / q, e) for (fm, q, pk), e in zip(md, er)]


def simulate(stop, f0, secs=1.5, vel=100, pressure=None, seed=1, out_sr=48000):
    """One note held from t = 0: the radiated signal at out_sr and the mouth
    flow, both float arrays."""
    g = geometry(stop, f0)
    if pressure is not None:
        g["p"] = float(pressure)
    L, md = pipe_modes(g, f0)
    T = 1.0 / SR
    wn = np.array([2 * math.pi * m[0] for m in md])
    qn = np.array([m[1] for m in md])
    An = np.array([m[2] for m in md])
    En = np.array([m[3] for m in md])
    # A s / (s^2 + s w/Q + w^2) = r / (s - s1) + conj, s1 = -w/2Q + j w sqrt(1 - 1/4Q^2)
    s1 = -wn / (2 * qn) + 1j * wn * np.sqrt(np.maximum(1 - 1 / (4 * qn ** 2), 1e-9))
    r1 = An * s1 / (s1 - np.conj(s1))
    pole = np.exp(s1 * T)
    gain = r1 * (pole - 1) / s1            # zero-order hold of the drive over a step
    z = np.zeros(len(md), complex)
    B, W, h = g["B"], g["W"], g["h"]
    Sm = B * W
    b = 0.4 * h + JET_SPREAD * W                  # the jet widens on its way to the lip
    y0 = g["s"].get("offset", 0.1) * h
    dd = 4 / math.pi * math.sqrt(2 * h * W)
    jgain = math.exp(min(JET_MU / h * W, JET_EXP_MAX))
    kdrv = RHO * dd / Sm
    kv = 0.5 * RHO / (ALPHA_VC * Sm) ** 2          # the loss as a pressure on the flow
    G = 2.0 * gain.real.sum()                       # the modes' instantaneous flow per pascal
    n = int(secs * SR)
    pal = PALLET_GENTLE_S * (PALLET_SHARP_S / PALLET_GENTLE_S) ** ((max(1, min(127, vel)) - 1) / 126.0)
    rise = pal + FOOT_RISE_S
    tt = np.arange(n) * T
    pfoot = g["p"] * np.where(tt < rise, 0.5 - 0.5 * np.cos(np.pi * np.minimum(tt / rise, 1.0)), 1.0)
    uj = np.sqrt(2 * pfoot / RHO)
    rng = np.random.default_rng(seed)
    # the jet's turbulence: white noise low-passed at the jet's own frequency (Uj / h scale)
    fc = 0.2 * math.sqrt(2 * g["p"] / RHO) / h
    al = 1 - math.exp(-2 * math.pi * min(fc, 0.4 * SR) * T)
    noise = rng.standard_normal(n)
    turb = np.empty(n)
    acc = 0.0
    for i in range(n):
        acc += al * (noise[i] - acc)
        turb[i] = acc
    turb *= TURB_REL / (np.std(turb) + 1e-12)
    vhist = np.zeros(n)
    qout = np.zeros(n)
    eout = np.zeros(n)
    qin_prev = 0.0
    q = 0.0
    for i in range(n):
        u = uj[i]
        vhist[i] = q / Sm
        if u > 0.05:
            tau = W / (JET_CP * u) * SR
            j = i - tau
            if j >= 1:
                j0 = int(j)
                fr = j - j0
                vd = vhist[j0] * (1 - fr) + vhist[j0 + 1] * fr
            else:
                vd = 0.0
            eta = h / u * jgain * vd
            sat = 0 if JET_MODEL == "carried" else g["s"].get("sat", ETA_SAT)
            if sat:
                eta = sat * b * math.tanh(eta / (sat * b))
            qin = B * b * u * (1 + math.tanh((eta - y0) / b)) * (1 + turb[i])
        else:
            qin = 0.0
        djet = kdrv * (qin - qin_prev) * SR      # (the sign the loop's phase asks: loop_gain)
        qin_prev = qin
        # the vortex loss implicitly: q = qf + G dp, dp = djet - kv q|q| (one root)
        zf = pole * z
        qf = 2.0 * zf.real.sum()
        qa = qf + G * djet
        if qa != 0.0:
            c2 = G * kv
            q = math.copysign((-1.0 + math.sqrt(1.0 + 4.0 * c2 * abs(qa))) / (2.0 * c2), qa) if c2 > 0 else qa
        else:
            q = 0.0
        dp = djet - kv * q * abs(q)
        z = zf + gain * dp
        qout[i] = q
        eout[i] = 2.0 * (z * En).real.sum()
    # radiated: d/dt of the mouth's and the far end's flows, as powers (a listener off-axis)
    dm = np.diff(qout, prepend=0.0) * SR
    de = np.diff(eout, prepend=0.0) * SR
    step = SR // out_sr
    k = np.ones(step) / step
    dm = np.convolve(dm, k, "same")[::step]
    de = np.convolve(de, k, "same")[::step]
    return dm, de, dict(L=L, modes=md, g=g)


_ROLLING = [False]


def steady(stop, f0, pressure=None, nh=32, npts=512, gain=None, guess=None):
    """THE STEADY TONE BY HARMONIC BALANCE, in the frequency domain: the
    periodic mouth flow on the FUNDAMENTAL's regime -- the one a pipe is
    voiced to speak on -- its harmonics Q_m and its frequency solved together
    so that each harmonic of the flow is what the pipe's exact admittance
    Y(m w) makes of the drive's: Q_m = Y(m w) dp_m. The jet, the lip and the
    loss are evaluated over one period (npts samples) and taken back to
    harmonics by FFT. Returns (played Hz, radiated dB re h1 per harmonic,
    level dB, the solution)."""
    from scipy.optimize import least_squares
    s_ = STOPS[stop] if isinstance(stop, str) else stop
    global JET_ROLL
    if JET_MODEL == "carried" and guess is None and gain is None and JET_ROLL and not _ROLLING[0]:
        # cold, the rolled jet's tone is reached from the unrolled one's (CONTINUATION IN THE ROLL: a quiet
        # rank -- Audsley's Dolce -- fell to silence solved cold with it, 2026-12-06)
        full, r = JET_ROLL, None
        _ROLLING[0] = True
        try:
            for k in (0.0, 0.25, 0.5, 0.75, 1.0):
                JET_ROLL = full * k
                r1 = steady(stop, f0, pressure, nh, npts, guess=None if r is None else r[3]["sol"].x)
                if r is not None and not sounding(r1) and sounding(r):
                    r1 = steady(stop, f0, pressure, nh, npts)       # (lost on the way: cold at this roll)
                r = r1
        finally:
            JET_ROLL, _ROLLING[0] = full, False
        return r
    if JET_MODEL == "carried" and guess is None and gain is None and s_.get("bridge") and "ising" not in s_:
        # a bridged pipe, cold: found on a principal's wind, then the toe opened to its own a step at a time
        # (CONTINUATION IN THE WIND: from cold at BRIDGE_ISING the balance finds no ground tone -- the
        # bridge's work, which the continuation stands for)
        # (from the wind the pipe would have without its bridge -- a nicked pipe's own: at a smooth
        #  principal's 1.6 a nicked string is silent, and the silence was carried up, 2026-12-06)
        r, top = None, ising_limit(s_)
        for it in np.linspace(min(ising_limit(dict(s_, bridge=False)), top), top, 5):
            r = steady(dict(s_, ising=float(it)), f0, pressure, nh, npts,
                       guess=None if r is None or not sounding(r) else r[3]["sol"].x)
        r[3]["g"]["s"] = s_
        return r
    late_ = s_.get("jet_phase") or (FLUTE_PHASE if s_.get("flute") else None)
    if JET_MODEL == "carried" and guess is None and gain is None and late_ and late_ > CUT_PHASE_MAX and not s_.get("_stepping"):
        # a late-voiced pipe, cold: found on time, then its jet made later a step at a time (CONTINUATION
        # IN THE VOICING, as a bridged pipe's in the wind)
        r = None
        for ph in np.linspace(CUT_PHASE_MAX, late_, max(2, int(math.ceil((late_ - CUT_PHASE_MAX) / 0.2)) + 1)):
            r = steady(dict(s_, jet_phase=float(ph), _stepping=True), f0, pressure, nh, npts,
                       guess=None if r is None else r[3]["sol"].x)
        r[3]["g"]["s"] = s_
        return r
    if JET_MODEL == "carried" and guess is None and gain is None and nh > 1:
        # found on its fundamental alone, then the harmonics let in a few at a time, each solve started from
        # the last (from cold with every harmonic the balance wanders to the octave's regime)
        r = None
        for n in [k for k in (1, 3, 8, 16) if k < nh] + [nh]:
            if r is None:
                r = steady(stop, f0, pressure, n, npts)
            else:
                x = r[3]["sol"].x
                n0 = (len(x) + 1) // 2
                gs = np.zeros(2 * n)
                gs[:n0] = x[:n0]
                gs[n:n + n0 - 1] = x[n0:2 * n0 - 1]
                gs[-1] = x[-1]
                r = steady(stop, f0, pressure, n, npts, guess=gs)
        return r
    g = geometry(stop, f0)
    if pressure is not None:
        g["p"] = float(pressure)
    L = tuned_length(g, f0)
    secs, end = _sections(g, L)
    B, W, h = g["B"], g["W"], g["h"]
    Sm = B * W
    b = 0.4 * h + JET_SPREAD * W
    y0 = g["s"].get("offset", 0.1) * h
    uj = math.sqrt(2 * g["p"] / RHO)
    dd = 4 / math.pi * math.sqrt(2 * h * W)
    kdrv = RHO * dd / Sm
    kv = 0.5 * RHO / (ALPHA_VC * Sm) ** 2
    m = np.arange(1, nh + 1)
    # (the jet at each harmonic: the dispersion's gain and delay where JET_DISPERSION; the delay's
    #  frequency the guess's -- the solve's own pitch moves it a few cents at most)
    _jgm, _taum = jet_law(m * 2 * math.pi * f0, h, uj, W)
    jg = h / uj * _jgm if gain is None else h / uj * gain
    tau = _taum
    am = math.sqrt(Sm / math.pi)

    def Yof(fr):
        w = 2 * math.pi * fr
        Zm = PI.radiation(w, am) + 1j * w * (RHO * _lipt(g) / Sm + mouth_mass(g))
        return 1.0 / (PI.input_impedance(fr, secs, end) + Zm)

    def unpack(x):
        Q = x[:nh] + 1j * np.concatenate([[0.0], x[nh:2 * nh - 1]])
        return Q, x[-1]

    def synth(H):           # harmonics (m = 1..nh) of a real signal -> one period
        spec = np.zeros(npts // 2 + 1, complex)
        spec[1:nh + 1] = H * npts / 2
        return np.fft.irfft(spec, npts)

    def harm(xt):
        return np.fft.rfft(xt)[1:nh + 1] * 2 / npts

    def resid(x):
        Q, fr = unpack(x)
        w = 2 * math.pi * fr
        v = Q / Sm
        xb = jet_break(v[0], w, h, uj, W)
        eh = jg * v * np.exp(-1j * m * w * tau) if gain is not None else jet_eta(v, m, w, h, uj, W, xb)
        sat = 0 if JET_MODEL == "carried" else g["s"].get("sat", ETA_SAT)
        if sat:
            # the jet's AMPLITUDE saturates (it rolls up), its waveform kept:
            # its whole swing (every harmonic's, as an rms) at most ~ETA_SAT x b,
            # every harmonic scaled alike
            a1 = 2 * math.sqrt(float(np.sum(np.abs(eh) ** 2))) + 1e-30
            eh = eh * (sat * b * math.tanh(a1 / (sat * b)) / a1)
        eta = synth(eh)
        qin = lip_flow(eta, y0, B, b, uj, h, W, xb, _roll_of(g), _lipt(g))
        vt = synth(v)
        dp = 1j * m * w * kdrv * harm(qin) - harm(kv * (vt * Sm) * np.abs(vt * Sm))
        r = Q - Yof(m * fr) * dp
        sc = 1e-4
        return np.concatenate([r.real, r.imag]) / sc

    if guess is None:
        for sw in START_SWINGS:
            x0 = np.zeros(2 * nh)
            x0[0] = sw * uj * Sm       # a flow swing of ~0.3 Uj through the mouth (then START_SWINGS' others)
            x0[-1] = f0
            sol = least_squares(resid, x0, method="lm", xtol=1e-12, ftol=1e-12, max_nfev=4000)
            if abs(sol.x[0]) > SPEAKS_REL * 0.3 * uj * Sm:
                break
    else:
        sol = least_squares(resid, guess, method="lm", xtol=1e-12, ftol=1e-12, max_nfev=4000)
    Q, fr = unpack(sol.x)
    w = 2 * math.pi * fr
    er = end_ratio(secs, end, m * fr)
    pw = (np.abs(1j * m * w * Q) ** 2) + (np.abs(1j * m * w * Q * er) ** 2)
    db = 10 * np.log10(pw / pw[0] + 1e-30)
    return fr, db, 10 * np.log10(pw.sum() + 1e-30), dict(sol=sol, Q=Q, L=L, cost=sol.cost, g=g)


def onset(stop, f0, vel=100, secs=0.6, nh=16, npts=256, seed_rel=1e-3, steady_sol=None, dt=None, start=None, rise_s=None,
          loss=None, pulse=None):
    """THE SPEECH, IN THE FREQUENCY DOMAIN: each harmonic's complex amplitude
    Q_m(t) relaxes toward what the pipe's admittance makes of the drive,
    Y(m w) dp_m(Q), at the rate the pipe answers there -- the bandwidth of
    the mode nearest m w, w_n / 2Q_n -- while the foot fills through the
    pallet (Uj and the jet's delay following it). The jet, the lip and the
    loss are the steady solver's, evaluated over one period from the
    harmonics of the moment. It starts from the jet switching on, a step of
    flow (seed_rel of the steady swing, falling as 1/m, phases at random), so
    the harmonics race: an upper one may lead (the chiff) before the
    fundamental takes the jet.
    Returns (t, radiated amplitude per harmonic [n_t, nh], played Hz)."""
    g = geometry(stop, f0)
    if steady_sol is None:
        steady_sol = steady(stop, f0, nh=nh)
    fr = steady_sol[0]
    # only the harmonics the pipe RESONATES build: past its last mode the
    # radiation answers at once and nothing there sustains itself (they take
    # the steady solution's level as the fundamental settles)
    md0 = pipe_modes(g, f0)[1]
    top = max(x[0] for x in md0) if md0 else fr
    nh = int(max(4, min(nh, math.floor(top * 1.02 / fr))))
    Qss = steady_sol[3]["Q"][:nh]
    L = steady_sol[3]["L"]
    secs_, end = _sections(g, L)
    B, W, h = g["B"], g["W"], g["h"]
    Sm = B * W
    b = 0.4 * h + JET_SPREAD * W
    y0 = g["s"].get("offset", 0.1) * h
    dd = 4 / math.pi * math.sqrt(2 * h * W)
    kdrv = RHO * dd / Sm
    kv = 0.5 * RHO / (ALPHA_VC * Sm) ** 2
    m = np.arange(1, nh + 1)
    w = 2 * math.pi * fr
    am = math.sqrt(Sm / math.pi)
    fm = m * fr
    Zm = PI.radiation(2 * math.pi * fm, am) + 1j * 2 * math.pi * fm * (RHO * _lipt(g) / Sm + mouth_mass(g))
    Y = 1.0 / (PI.input_impedance(fm, secs_, end) + Zm)
    # EACH HARMONIC CARRIES ITS NEAREST MODE as a complex pole s1 (residue r1)
    # in a frame rotating at m w -- the mode's detuning from the harmonic kept
    # (a stopped pipe's 3rd and 5th modes are not at 3x and 5x) -- and the rest
    # of the admittance (every other mode, the conjugate pole, the
    # radiation's) answering at once: steady, Q_m = Y(m w) dp_m exactly, the
    # harmonic balance's state
    md = md0
    mf = np.array([x[0] for x in md])
    nn = [int(np.argmin(abs(mf - f))) for f in fm]
    wn = np.array([2 * math.pi * md[k][0] for k in nn])
    qn = np.array([md[k][1] for k in nn])
    An = np.array([md[k][2] for k in nn])
    s1 = -wn / (2 * qn) + 1j * wn * np.sqrt(np.maximum(1 - 1 / (4 * qn ** 2), 1e-9))
    r1 = An * s1 / (s1 - np.conj(s1))
    Yrest = Y - r1 / (1j * 2 * math.pi * fm - s1)
    arot = s1 - 1j * 2 * math.pi * fm                 # the pole in the harmonic's frame
    lam = wn / (2 * qn)
    er = end_ratio(secs_, end, fm)
    pal = PALLET_GENTLE_S * (PALLET_SHARP_S / PALLET_GENTLE_S) ** ((max(1, min(127, vel)) - 1) / 126.0)
    rise = pal + FOOT_RISE_S if rise_s is None else rise_s      # (rise_s: a test's own, 1e-9 = the full wind at once)
    rng = np.random.default_rng(1)
    # the start: the jet switching on is a STEP of flow, whose spectrum falls as
    # 1/m -- the low harmonics get the head start the turbulence alone would not
    Q = seed_rel * np.abs(Qss).max() / m * np.exp(2j * np.pi * rng.random(nh))
    if start is not None:                   # (a test: started from a state of its own, the steady one's)
        Q = np.asarray(start, complex)[:nh].copy()
    # the drive is explicit: a step must not move a harmonic by more than its loop
    # gain (x10-20) can undo -- lam dt well under 1/G
    dt = dt or min(0.1 / lam.max(), 2e-4, 1.0 / (ONSET_STEPS_PER_PERIOD * fr))
    n = int(secs / dt)
    tt = np.arange(n) * dt
    out = np.zeros((n, nh))

    def synth(H):
        spec = np.zeros(npts // 2 + 1, complex)
        spec[1:nh + 1] = H * npts / 2
        return np.fft.irfft(spec, npts)

    def harm(xt):
        return np.fft.rfft(xt)[1:nh + 1] * 2 / npts

    def drive(Q, t):
        p = g["p"] * (0.5 - 0.5 * math.cos(math.pi * min(t / rise, 1.0)))
        if p <= 1.0:
            return np.zeros(nh, complex)
        uj = math.sqrt(2 * p / RHO)
        xb = jet_break(Q[0] / Sm, w, h, uj, W)
        if xb is not None:                  # (to W / 256: the march is remembered by it, a step's cost)
            xb = round(xb / W * 256.0) / 256.0 * W
        xb_now[0] = xb
        eh = jet_eta(Q / Sm, m, w, h, uj, W, xb)
        sat = 0 if JET_MODEL == "carried" else g["s"].get("sat", ETA_SAT)
        if sat:
            a1 = 2 * math.sqrt(float(np.sum(np.abs(eh) ** 2))) + 1e-30
            eh = eh * (sat * b * math.tanh(a1 / (sat * b)) / a1)
        qin = lip_flow(synth(eh), y0, B, b, uj, h, W, xb, _roll_of(g), _lipt(g))
        mean_in[0] = float(np.mean(qin)) if ONSET_PULSE_FLOW == "in" else B * h * uj
        return 1j * m * w * kdrv * harm(qin)

    Z = Q.copy()            # the resonant parts (the seed in them)
    # THE JET'S ARRIVAL (2026-12-03): as the foot fills, the jet's mean flow into
    # the mouth rises from nothing -- a pulse of pressure across it, kdrv dQ0/dt,
    # that rings each of the pipe's modes by its own spectrum there (a slow fill
    # kicks the fundamental, hardly the upper modes): the flue pipe's start
    # (Verge et al. 1994). In the harmonics' rotating frame: 2 r1 u e^(-j m w t)
    mean_in = [0.0]
    xb_now = [None]
    dj_lag = [None]
    q0_prev = 0.0
    use_pulse = ONSET_PULSE if pulse is None else pulse
    for i in range(n):
        t = tt[i]
        # the vortex loss IMPLICITLY -- stiff where the mouth is small; the jet's
        # drive explicit. ONSET_LOSS "exact" (2026-12-03): the steady solver's own
        # loss, harm(kv q|q|), each harmonic as the resistance it presents to that
        # harmonic (its harmonic of the loss over its harmonic of the flow), so at
        # rest the onset IS the harmonic balance; "df" the describing function of
        # a sine (8/3pi kv |q|max on every harmonic), which held the steady tone
        # nowhere: from it, C4 settled 12 % under it, C2 never
        qt = synth(Q)
        qmax = np.abs(qt).max()
        rv = 8.0 / (3.0 * math.pi) * kv * qmax
        if (loss or ONSET_LOSS) == "exact":
            lh = harm(kv * qt * np.abs(qt))
            big = np.abs(Q) > 1e-6 * (np.abs(Q).max() + 1e-300)
            rv = np.where(big, lh / np.where(big, Q, 1.0), rv)
        mean_in[0] = 0.0
        dj = drive(Q, t)
        if JET_MODEL == "carried":
            # THE JET'S OWN LAG: the drive at the lip is what left the flue a transit ago -- an amplitude cannot
            # move it faster. (Taken at once, the pipe's instant answer Yrest dj(Q) is a loop without a delay:
            # past ~4 kHz, where few modes lie under the harmonics, its gain passes 1 and the step blew up.)
            if dj_lag[0] is None:
                dj_lag[0] = dj
            uj_now = math.sqrt(2 * max(g["p"] * (0.5 - 0.5 * math.cos(math.pi * min(t / rise, 1.0))), 1.0) / RHO)
            tau_j = float(jet_march(m * w, h, uj_now, W, xb_now[0])[1][0]) / w
            dj_lag[0] = dj_lag[0] + (dj - dj_lag[0]) * (1.0 - math.exp(-dt / max(tau_j, dt)))
            dj = dj_lag[0]
        den = 1.0 + Yrest * rv
        a = arot - r1 * rv / den
        fz = r1 * dj / den
        if use_pulse:
            u = kdrv * (mean_in[0] - q0_prev) / dt
            q0_prev = mean_in[0]
            fz = fz + 2.0 * r1 * u * np.exp(-1j * m * w * t) / den
        ea = np.exp(a * dt)
        Z = Z * ea + fz * (ea - 1.0) / a
        Q = (Z + Yrest * dj) / den
        out[i] = np.abs(1j * m * w * Q) * np.sqrt(1 + np.abs(er) ** 2)
    return tt, out, fr


def mode_times(stop, f0, harmonics=(1, 2, 3, 4, 5), tol=0.06):
    """Each harmonic's own build time from the pipe alone, in the frequency
    domain: the time constant 2Q/w of the mode it falls on (a stopped pipe's
    even harmonics fall on none, within tol, and are left out). The first
    is the fundamental's Q."""
    g = geometry(stop, f0)
    L, md = pipe_modes(g, f0)
    out = {}
    for m in harmonics:
        k = min(md, key=lambda x: abs(x[0] - m * f0)) if md else None
        if k and abs(k[0] / (m * f0) - 1) < tol:
            # the Q on a fine grid about the peak (the survey's is coarse)
            bw = k[0] / max(k[1], 1.0)
            f = np.linspace(k[0] - 4 * bw, k[0] + 4 * bw, 2001)
            fine = PI.modes(f, loop_admittance(g, L, f)[0], nmax=3)
            q = min(fine, key=lambda x: abs(x[0] - k[0]))[1] if fine else k[1]
            out[m] = (q, 2 * q / (2 * math.pi * k[0]))
    return out


def speech_fit(tt, env, f0, nfit=4):
    """The renderer's speech from the envelopes: each harmonic's 10-90% rise
    (on its settled level), the fundamental's as cycles of a smoothstep ramp
    (10-90% = 0.608 of it), the upper ones' as m^-exp of it."""
    rises = []
    for k in range(env.shape[1]):
        e = env[:, k]
        top = np.median(e[-len(e) // 5:])
        if top <= 0:
            rises.append(float("nan"))
            continue
        i10 = np.argmax(e >= 0.1 * top)
        i90 = np.argmax(e >= 0.9 * top)
        rises.append(tt[i90] - tt[i10])
    rises = np.array(rises)
    full1 = rises[0] / 0.608
    ok = np.isfinite(rises[:nfit]) & (rises[:nfit] > 0)
    mm = np.arange(1, nfit + 1)[ok]
    ex = -np.polyfit(np.log(mm), np.log(rises[:nfit][ok] / rises[0]), 1)[0] if ok.sum() > 2 else 0.0
    peak = env.max(0) / (np.median(env[-len(env) // 5:], 0) + 1e-30)
    # HAS IT SETTLED: the fundamental's wobble over the last fifth (its std over its
    # mean) -- a bass principal's onset in this model never reaches the steady tone
    # (C2, C3: 14-27 %), and a rise read off it is no speech
    tail = env[-len(env) // 5:, 0]
    wobble = float(np.std(tail) / (np.mean(tail) + 1e-30))
    return dict(rises=rises, cycles=full1 * f0, exp=ex, overshoot_db=20 * np.log10(peak), wobble=wobble)


def morph(stop_to, f0, stop_from="principal", steps=12):
    """CONTINUATION IN THE CONSTRUCTION: a stop that will not solve from a
    cold start (a narrow string pulled to its octave) is reached from the
    principal's solution at f0, its dimensions moved to the stop's a step at a
    time, each solve started from the last. Returns the solution vector."""
    a = STOPS[stop_from] if isinstance(stop_from, str) else stop_from     # (or a user's pipe: its flat stop)
    b = STOPS[stop_to] if isinstance(stop_to, str) else stop_to
    x = None
    for k in range(steps + 1):
        t = k / steps
        mid = dict(b)
        for key in ("d_c", "mouth", "cutup", "flue", "pressure", "offset", "halve"):
            if key in a and key in b:
                mid[key] = a[key] * (b[key] / a[key]) ** t if key == "d_c" else a[key] + (b[key] - a[key]) * t
        r = steady(mid, f0, guess=x)
        # (a step that falls silent is not carried on: the next starts cold -- a nicked taper's way from the
        #  smooth principal passed through silence and brought it to the end, 2026-12-06)
        x = r[3]["sol"].x if sounding(r) else None
    if x is None:
        r = steady(b, f0)
        x = r[3]["sol"].x if sounding(r) else None
    return x


def sweep(stop, f_lo, f_hi, f_start=233.1, step=2 ** (1 / 12.0), guess0=None, **kw):
    """steady() over a compass by CONTINUATION: solved first at f_start (where
    a cold start converges), then a semitone at a time outward, each solve
    started from its neighbour's harmonics (scaled by the mouth's area) --
    the regime followed, not re-found. Returns {f0: steady()'s tuple}."""
    out = {}

    def run(direction):
        f, guess, prev = f_start, (guess0.copy() if guess0 is not None else None), f_start
        while (f >= f_lo * 0.999) if direction < 0 else (f <= f_hi * 1.001):
            if guess is not None:
                g0, g1 = geometry(stop, prev), geometry(stop, f)
                sc = (g1["B"] * g1["W"]) / (g0["B"] * g0["W"])
                guess = guess.copy()
                guess[:-1] *= sc
                guess[-1] *= f / prev
            r = steady(stop, f, guess=guess, **kw)
            if not sounding(r):
                break                       # the jet model's edge: the pipe falls silent here
            out[round(f, 3)] = r
            guess, prev = r[3]["sol"].x, f
            f = f * (step if direction > 0 else 1 / step)

    run(-1)
    run(+1)
    return out


def sounding(r):
    """A steady solution that oscillates (not the silent one the solver can
    fall to): its fundamental's flow well above zero -- SPEAKS_REL of the cold
    start's swing (a speaking pipe's is ~0.1 of it; the near-silent branch, its
    fundamental 1e-5 of that and a high harmonic 100 dB over it, was taken as
    sounding while the bar was only 1e-9 m^3/s absolute). The absolute bar is
    kept: it ends the 2' ranks' sweeps at 4.7 kHz (their top pipes' flows are
    under it), as every table was baked and heard."""
    g = r[3]["g"]
    q1 = abs(r[3]["Q"][0])
    return (q1 > 1e-9 or JET_MODEL == "carried") and q1 > SPEAKS_REL * 0.3 * math.sqrt(2 * g["p"] / RHO) * g["B"] * g["W"]


def at(table, f0):
    """The sweep's solution nearest f0."""
    k = min(table, key=lambda x: abs(math.log(x / f0)))
    return table[k]


PRESSURES = (0.75, 0.875, 1.0, 1.125, 1.25)     # x the voiced pressure: the chest's sag and tremulant span


def pressure_response(stop, f0, table=None):
    """HOW THE PIPE ANSWERS ITS WIND (the harmonium's pressure tables, for the
    pipe organ): the steady tone solved at PRESSURES x the voiced pressure,
    each from the voiced solution (continuation), and fitted as powers about
    the voiced point -- pitch ~ p^a, radiated amplitude ~ p^b -- the forms the
    chest's rows already take (wind.pitch_level). And the pipe's DRAW: the
    windway's flow, flue height x mouth width x the jet's speed (the flow a
    flue spends whether it speaks or not), m^3/s at the voiced pressure.
    Returns dict(a, b, draw, points)."""
    g = geometry(stop, f0)
    p0 = g["p"]
    base = at(table, f0) if table else steady(stop, f0)
    pts = []
    for k in PRESSURES:
        if k == 1.0:
            r = base
        else:
            x = base[3]["sol"].x.copy()
            x[:-1] *= k ** 0.5                       # the flow scales as the jet's speed
            r = steady(stop, f0, pressure=p0 * k, guess=x)
        if sounding(r) and r[3]["cost"] < 1e-6:
            pts.append((k, r[0], r[2]))                 # (x pressure, played Hz, level dB of power)
    ks = np.log([q[0] for q in pts])
    a = float(np.polyfit(ks, np.log([q[1] for q in pts]), 1)[0]) if len(pts) > 2 else 0.0
    # amplitude ~ power^1/2: ln A = level dB x ln10 / 20
    b = float(np.polyfit(ks, [q[2] * math.log(10) / 20 for q in pts], 1)[0]) if len(pts) > 2 else 1.0
    draw = g["B"] * g["h"] * math.sqrt(2 * p0 / RHO)
    return dict(a=a, b=b, draw=draw, points=pts)


def ladder(dm, de, f0, sr=48000, nh=32):
    """Power at each harmonic of the steady second half, mouth and end
    summed as powers, dB re h1; and the played pitch (from the mouth flow)."""
    x = dm[len(dm) // 2:]
    y = de[len(de) // 2:]
    win = np.hanning(len(x))
    X = np.abs(np.fft.rfft(x * win)) ** 2 + np.abs(np.fft.rfft(y * win)) ** 2
    fr = np.fft.rfftfreq(len(x), 1 / sr)
    band = (fr > 0.8 * f0) & (fr < 1.2 * f0)
    fp = fr[band][np.argmax(X[band])]
    out = []
    for m in range(1, nh + 1):
        sel = (fr > (m - 0.4) * fp) & (fr < (m + 0.4) * fp)
        out.append(X[sel].max() if sel.any() and (m * fp) < 0.45 * sr else 0.0)
    out = np.array(out)
    return fp, 10 * np.log10(out / out[0] + 1e-30), 10 * np.log10(out.sum() + 1e-30)


def speech(dm, de, f0, sr=48000, nh=8):
    """Each harmonic's 10-90% rise (s), from short-time power at its frequency."""
    x = np.sqrt(dm ** 2 + de ** 2) * np.sign(dm)
    hop = int(sr * 0.002)
    nwin = int(sr * max(4.0 / f0, 0.01))
    t = np.arange(0, len(dm) - nwin, hop)
    out = []
    for m in range(1, nh + 1):
        ph = np.exp(-2j * np.pi * m * f0 * np.arange(nwin) / sr) * np.hanning(nwin)
        env = np.array([abs(np.dot(dm[s:s + nwin], ph)) ** 2 + abs(np.dot(de[s:s + nwin], ph)) ** 2 for s in t])
        env = np.sqrt(env)
        top = np.median(env[len(env) // 2:])
        if top <= 0:
            out.append(float('nan'))
            continue
        a10 = np.argmax(env >= 0.1 * top)
        a90 = np.argmax(env >= 0.9 * top)
        out.append((a90 - a10) * hop / sr)
    return out


def survey(stop="principal", keys=(36, 48, 60, 72, 84)):
    for k in keys:
        f0 = 440.0 * 2 ** ((k - 69) / 12)
        dm, de, info = simulate(stop, f0, secs=1.2)
        fp, lad, lvl = ladder(dm, de, f0)
        sp = speech(dm, de, fp)
        g = info["g"]
        print("  key %d (%.1f Hz): L %.3f m, d %.1f mm, %d modes; plays %.1f Hz (%+.0f c), level %.1f dB"
              % (k, f0, info["L"], 2e3 * g["a"], len(info["modes"]), fp, 1200 * math.log2(fp / f0), lvl))
        print("      h2-h8 %s dB" % " ".join("%.0f" % v for v in lad[1:8]))
        print("      rise h1-h4 %s ms (%.0f cycles)" % (" ".join("%.0f" % (1e3 * s) for s in sp[:4]), sp[0] * fp / 0.608))


def main(argv):
    if "--survey" in argv:
        rest = [a for a in argv[1:] if not a.startswith("--")]
        survey(*(rest[:1] or ["principal"]))
        return 0
    if "--wav" in argv:
        from scipy.io import wavfile
        rest = [a for a in argv[1:] if not a.startswith("--")]
        out, stop, key = rest[0], (rest[1:2] or ["principal"])[0], int((rest[2:3] or ["60"])[0])
        f0 = 440.0 * 2 ** ((key - 69) / 12)
        dm, de, _ = simulate(stop, f0, secs=2.0)
        y = dm + de
        y = y / (np.abs(y).max() + 1e-12) * 0.8
        wavfile.write(out, 48000, (y * 32767).astype(np.int16))
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
