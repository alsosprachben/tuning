#!/usr/bin/env python3
"""THE ORGAN BUILT IN ITS SEQUENCE (the ORGAN BUILDER, Ben 2026-12-04): a PIPE voiced at a
key, the pipe carried over its compass as a RANK and baked, ranks drawn by STOPS, stops
placed in an ORGAN. Each step's input the layers of examples/pipe_layers.py (pipe, rank
scaling, chest); this file is the reference the device's C++ (native/pipesim.cpp nv_pb_*)
is held to (examples/pipesim_check.py --construct).

STEP 2, THE RANK: rank_plan(layers) -- its pitch, compass, speech and the keys it is
baked at; the bake itself is organ_bake's (held to it by pipesim_check.py --bake), the
device's nv_pb_bake_*_rank. Then level_rank: its tables at the pipe's simulated level
key by key, re its own where its balance is held, the voicer's regulation over it --
the arithmetic organ_levels runs for GM 19's organ and Audsley's (--check: their
tables, figure for figure), the device's nv_pb_level_rank (bit for bit).

STEP 3, THE STOPS: describe_stops(organ) / compile_stops(stops) -- each tab a plain
description (a rank, a mixture with its breaks, a celeste's detune, a borrowed rank's
pipes, a tremulant, a coupler), each other's inverse for GM 19's organ and Audsley's.

STEP 1, THE PIPE: voice_pipe(layers, f0) -- the one pipe at one key on its chest's wind,
what a voicer's bench gives: does it speak its note, at what pitch, its harmonics, its
level, and its dimensions there (the scale carried, the voicer's treble cut-up, the toe).

    python3 examples/organ_construct.py PIPE [KEY]      (a built-in stop's pipe, by name)
"""
import math
import os
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
import fluepipe_sim as F  # noqa: E402
import pipe_layers as PL  # noqa: E402
import reedpipe_sim as R  # noqa: E402

REF_PIPE = "principal"       # a narrow pipe (morph) is reached from this stop's solution
COMPASS = (36, 96)           # a manual's written keys, C2-C7 (61 notes), where a rank names none
SPEECH = {"none": 0, "onset": 1, "modes": 2, "reed": 3}
MAX_ANCHORS = 8              # a baked rank's tables (pipesim.h NvBakedStop.pts_hz)


def voice_pipe(layers, f0, ref=REF_PIPE):
    """STEP 1: the pipe at sounding f0. A dict: ok (it speaks its fundamental), played_hz,
    level_db, db (32 harmonics, dB re h1), and its dimensions there -- a flue's radius,
    mouth width, cut-up height, windway, foot pressure (after the toe); a reed's resonator
    radius (its top, or its bore) and the share of each cycle its tongue lies shut."""
    flat = PL.compose(layers)
    if layers["kind"] == "flue":
        g = F.geometry(flat, f0)
        guess = F.morph(flat, f0, ref) if flat.get("morph") else None
        fr, db, lvl, info = F.steady(flat, f0, guess=guess)
        sol = info["sol"]
        ok = bool(abs(sol.x[0]) > 1e-9 or abs(sol.x[1]) > 1e-9) and lvl > -100
        return dict(ok=ok, played_hz=float(fr), level_db=float(lvl), db=[float(v) for v in db],
                    radius=g["a"], mouth_w=g["B"], cutup_h=g["W"], flue_h=g["h"], foot_p=g["p"], closed=0.0)
    fr, db, lvl, info = R.tuned_tone(flat, f0, secs=0.8)
    semis = 12 * math.log2(f0 / PL.REF_HZ)
    k = 0.5 ** (semis / flat["halve"])
    a = (flat["a_top_c"] if flat["form"] == "cone" else flat["a_cyl_c"]) * k
    return dict(ok=bool(lvl > -100), played_hz=float(fr), level_db=float(lvl), db=[float(v) for v in db],
                radius=a, mouth_w=0.0, cutup_h=0.0, flue_h=0.0, foot_p=flat["pressure"],
                closed=float(info["closed"]))


def key_hz(key):
    return 440.0 * 2 ** ((key - 69) / 12.0)


def rank_plan(layers):
    """STEP 2's own decisions, THE RANK'S PLACE: its pitch over the unison (ratio: 2 a 4',
    0.5 a 16', 3 a 2 2/3'), its compass (written keys), how its speech is found ("onset":
    the pipe's own start, simulated -- minutes, the principals'; "modes": the reference
    principal's scaled by the pipe's mode times -- flutes, strings; a reed's by its tongue),
    and the keys its tables are baked at: every written C over the compass and its top
    key, each sounding at the rank's pitch (the bake's skeleton: C2..C7 a manual's,
    C2 C3 C4 G4 Audsley's 32-note Pedal). A dict: ratio, compass, speech, anchors_hz."""
    r = layers.get("rank", {})
    ratio = float(r.get("ratio", 1.0))
    lo, hi = r.get("compass") or COMPASS
    speech = r.get("speech") or ("reed" if layers["kind"] == "reed" else "modes")
    if speech not in SPEECH or (speech == "reed") != (layers["kind"] == "reed"):
        raise ValueError("a %s rank's speech %r" % (layers["kind"], speech))
    keys = [k for k in range(lo, hi + 1) if k % 12 == 0]
    if not keys or keys[-1] != hi:
        keys.append(hi)
    if len(keys) > MAX_ANCHORS:
        raise ValueError("a compass of %d-%d: %d anchors, a baked rank holds %d" % (lo, hi, len(keys), MAX_ANCHORS))
    # (a celeste's detuning is its tuning, not its pipes: its tables are drawn at the nominal pitch)
    return dict(ratio=ratio, detune_cents=float(r.get("detune_cents", 0.0)), compass=(lo, hi), speech=speech,
                anchors_hz=[key_hz(k) * ratio for k in keys])


# ---- STEP 2, THE RANK'S LEVEL ACROSS THE KEYBOARD (organ_levels.leveled_points' arithmetic) ----
LEVEL_KEYS = (48, 60, 72)        # where a manual rank's balance is held (written keys)
PEDAL_LEVEL_KEYS = (36, 43, 48)  # ...a Pedal rank's (organ_specs)


def _blend_db(a, b, w):
    if w <= 0.0:
        return b
    if w >= 1.0:
        return a
    return max(a, 1e-12) ** w * max(b, 1e-12) ** (1.0 - w)


def blend(pts, f):
    """A rank's table at sounding f, as the renderer blends its anchors' (tonelib
    mode_gains_at): in dB along log frequency, held past the ends."""
    if f <= pts[0][0]:
        return tuple(pts[0][1])
    if f >= pts[-1][0]:
        return tuple(pts[-1][1])
    for (fa, ga), (fb, gb) in zip(pts, pts[1:]):
        if f <= fb:
            w = math.log(fb / f) / math.log(fb / fa)
            n = max(len(ga), len(gb))
            ga = tuple(ga) + (0.0,) * (n - len(ga))
            gb = tuple(gb) + (0.0,) * (n - len(gb))
            return tuple(_blend_db(x, y, w) if (x or y) else 0.0 for x, y in zip(ga, gb))


def plain_sum(xs):
    """Left to right, one rounding an add (the device's sum; Python's sum() compensates)."""
    s = 0.0
    for x in xs:
        s += x
    return s


def table_db(pts, f):
    return 10 * math.log10(plain_sum(x * x for x in blend(pts, f)) + 1e-30)


def interp_db(lv, f):
    """{Hz: dB} at f: linear in dB along log frequency, held past the ends."""
    fs = sorted(lv)
    if f <= fs[0]:
        return lv[fs[0]]
    if f >= fs[-1]:
        return lv[fs[-1]]
    for a, b in zip(fs, fs[1:]):
        if f <= b:
            w = math.log(f / a) / math.log(b / a)
            return lv[a] + w * (lv[b] - lv[a])


def level_anchors(old, cand):
    """The levelled rank's anchor pitches: its bake's, the levels' ends, then the widest
    gaps (over an octave) filled from the candidates, to MAX_ANCHORS."""
    out = sorted(old)
    for f in (min(cand), max(cand)):
        if all(abs(math.log2(f / a)) > 1 / 3.0 for a in out) and len(out) < MAX_ANCHORS:
            out = sorted(out + [f])
    while len(out) < MAX_ANCHORS:
        gaps = sorted(((math.log2(b / a), a, b) for a, b in zip(out, out[1:])), reverse=True)
        w, a, b = gaps[0]
        if w <= 1.0:
            break
        mid = math.sqrt(a * b)
        f = min(cand, key=lambda c: abs(math.log(c / mid)))
        if not a < f < b or min(math.log2(f / a), math.log2(b / f)) < 1 / 3.0:
            f = mid
        out = sorted(out + [round(f, 1)])
    return out


def level_rank(bare, levels, ratio, level_keys, reg=None, digits=7):
    """THE RANK AT ITS LEVEL: each anchor's table (the bake's, BARE: amplitude re h1)
    scaled to the pipe's simulated radiated level there (LEVELS, {sounding Hz: dB}, the
    bake's written C1..C7), re its own where its balance is held (LEVEL_KEYS, written,
    at RATIO), and the voicer's regulation over it (REG, {Hz: dB}, or None). Returns
    (points, dB each anchor moved): the tables the engine plays (mode_gains_points)."""
    delta = lambda f: interp_db(levels, f) - table_db(bare, f)
    ref = plain_sum(delta(261.63 * ratio * 2 ** ((k - 60) / 12.0)) for k in level_keys) / len(level_keys)
    pts, moved = [], []
    for a in level_anchors([a for a, _ in bare], list(levels)):
        g = blend(bare, a)
        d = delta(a) - ref + (interp_db(reg, a) if reg else 0.0)
        s = 10 ** (d / 20.0)
        pts.append([a, [round(x * s, digits) if digits is not None else x * s for x in g]])
        moved.append(d)
    return pts, moved


def level_cases(spec_name):
    """Every simulated class of an organ: its level_rank inputs and the tables tonelib
    holds (a list of dicts; the levels from the bake's cache only)."""
    import json
    os.environ["ORGAN_BUILD"] = spec_name
    import organ_bake as OB
    import organ_levels as OL
    import tonelib as T
    cache = json.load(open(OB.CACHE)) if os.path.exists(OB.CACHE) else {}
    out = []
    for n in OB.CLASSES:
        if n in OL.HELD:
            continue
        rat = OL._ratio(OB.CLASSES[n][1])
        rat = rat if not isinstance(rat, (list, tuple)) else 1.0
        reg = OL.regulation().get(n)
        out.append(dict(name=n, bare=[[a, list(g)] for a, g in OL.base_points(n)],
                        levels=sorted(OL.simulate(n, cache).items()), ratio=rat, keys=list(OL.level_keys(n)),
                        reg=reg, held=[[a, list(g)] for a, g in getattr(T, n).mode_gains_points]))
    return out


def check_levels():
    """level_rank gives, figure for figure, the tables tonelib holds for every simulated
    class of GM 19's organ and Audsley's (each spec in its own process: tonelib's build)."""
    import json
    import subprocess
    wrong = 0
    for spec in ("baroque", "audsley"):
        out = subprocess.run([sys.executable, os.path.abspath(__file__), "--level-cases", spec],
                             capture_output=True, text=True, check=True).stdout
        cases = json.loads(out[out.index("[{"):])         # (past anything an import prints)
        bad = 0
        for c in cases:
            pts, _ = level_rank(c["bare"], dict(c["levels"]), c["ratio"], c["keys"],
                                {float(a): b for a, b in c["reg"]} if c["reg"] else None)
            # (as tonelib writes them: organ_levels.fmt_points' six figures)
            same = len(pts) == len(c["held"]) and all(
                a == b and [float("%.6g" % x) for x in g] == list(h) for (a, g), (b, h) in zip(pts, c["held"]))
            if not same:
                bad += 1
                print("  WRONG %s %s: anchors %s against tonelib's %s" % (
                    spec, c["name"], [round(a, 1) for a, _ in pts], [round(a, 1) for a, _ in c["held"]]))
        wrong += bad
        print("  %s level_rank: %d of %d %s classes, tonelib's tables figure for figure" % (
            "ok   " if not bad else "WRONG", len(cases) - bad, len(cases), spec))
    return wrong


# ---- STEP 2, THE RANK PLAYABLE: its kind's pipe with what the rank brings ----
KINDS = {      # a rank's kind: the base organ's pipe it is voiced from (GM 19's classes)
    "principal": "FlueOrganProperties", "flute": "OrganGedaktProperties", "string": "OrganGambaProperties",
    "trumpet": "OrganTrumpetProperties", "clarion": "OrganClarionProperties",
    "cromorne": "OrganCromorneProperties", "oboe": "OrganOboeProperties", "basson": "OrganBassonProperties",
    "vox": "OrganVoxHumanaProperties"}
# what a baked rank brings to its kind's pipe -- and all it brings (Audsley's 40 classes are
# GM 19's kinds with exactly these; the device's nv_uorgan_voice_pipe, userorgan_check)
RANK_FIELDS = ("mode_gains_points", "mode_gains", "mode_gains_low", "wind_pitch_exp", "wind_level_exp",
               "wind_draw_units", "wind_draw_exp", "speech_cycles", "speech_harmonic_exp", "attack_time",
               "initial_gain")
SPEECH_FLOOR_S = 0.004       # a baked pipe's attack: the pallet and the foot's first fill (organ_bake)


def rank_class(kind, name, points, gain, speech_cycles, speech_exp, wind_a, wind_b, draw_units, draw_exp):
    """A baked rank as a playable class: its kind's (KINDS, or a class) with the rank's tables
    (level_rank's points; the last its mode_gains), gain, speech and wind."""
    import tonelib as T
    base = getattr(T, KINDS.get(kind, kind)) if isinstance(kind, str) else kind
    pts = tuple((float(a), tuple(float(x) for x in g)) for a, g in points)
    return type(name, (base,), dict(
        mode_gains_points=pts, mode_gains=pts[-1][1], mode_gains_low=None, wind_pitch_exp=wind_a,
        wind_level_exp=wind_b, wind_draw_units=draw_units, wind_draw_exp=draw_exp, speech_cycles=speech_cycles,
        speech_harmonic_exp=speech_exp, attack_time=SPEECH_FLOOR_S, initial_gain=gain))


def check_classes():
    """Every Audsley class is rank_class of its kind with its own fields: the same fields
    (nothing else of its own), the same voice to the byte (native._class: VoiceInit, VoiceSnap)."""
    import native as N
    import organ_specs as OS
    import tonelib as T
    bad = 0
    names = list(OS.ORGANS["audsley"]["classes"])
    for n in names:
        A = getattr(T, n)
        own = {k for k in A.__dict__ if not k.startswith("__")}
        if n == OS.ORGANS["audsley"]["host"]:
            own &= set(RANK_FIELDS)             # (the host's organ fields are the organ's, step 4)
        B = rank_class(A.__mro__[1], n, A.mode_gains_points, A.initial_gain, A.speech_cycles,
                       A.speech_harmonic_exp, A.wind_pitch_exp, A.wind_level_exp, A.wind_draw_units, A.wind_draw_exp)
        same = own == set(RANK_FIELDS) and A.attack_time == SPEECH_FLOOR_S and all(
            getattr(A, f) == getattr(B, f) for f in RANK_FIELDS)
        a, b = N._class(T.rank_spectrum(A)), N._class(T.rank_spectrum(B))
        same = same and bytes(a[0]) == bytes(b[0]) and bytes(a[1]) == bytes(b[1])
        bad += not same
        if not same:
            print("  WRONG %s: rank_class differs (fields %s)" % (n, sorted(own ^ set(RANK_FIELDS))))
    print("  %s rank_class: %d of %d Audsley classes, their kind with a rank's fields, the voice to the byte"
          % ("ok   " if not bad else "WRONG", len(names) - bad, len(names)))
    return bad


# ---- STEP 2, THE RANK'S BALANCE: its pipe's level against the reference principal's ----
BALANCE_KEYS = (48, 60, 72)  # where the simulated levels are compared (written: C3 C4 C5)


def balance_level(layers, ratio, ref=REF_PIPE, keys=None):
    """The rank's simulated radiated level for the balance (organ_bake.sim_level): mean power
    at BALANCE_KEYS at the rank's pitch, the voicer's toe open (the throttle is each pipe's
    own voicing, not the stops' balance). A rank's balance is the reference's level plus
    this, less the reference principal's (organ_bake.balance_target)."""
    flat = PL.compose(layers)
    fs = [261.63 * ratio * 2 ** ((k - 60) / 12.0) for k in (keys or BALANCE_KEYS)]   # (keys: a short compass's own)
    if layers["kind"] == "reed":
        pw = [10 ** (R.tuned_tone(flat, f, secs=0.8)[2] / 10.0) for f in fs]
        return float(10 * math.log10(sum(pw) / len(pw)))
    keep = F.VOICE_ISING
    F.VOICE_ISING = False
    try:
        # (from where the bake's levels start -- the written C nearest 250 Hz -- the pipe followed
        #  by continuation, not re-found cold: a harmonic flute's break would lose it, as the
        #  Piccolo's did -- one marginal solve at 523 Hz, 2026-12-04)
        cs = [f for f in (261.63 * ratio * 2 ** ((k - 60) / 12.0) for k in range(24, 97, 12)) if f >= 16.0]
        start = min(cs, key=lambda f: abs(math.log(f / 250.0)))
        g0 = F.morph(flat, start, ref) if flat.get("morph") else None
        tab = F.sweep(flat, min(min(fs), start) * 0.97, max(max(fs), start) * 1.03, f_start=start, guess0=g0)
        pw = [10 ** (F.at(tab, f)[2] / 10.0) for f in fs]
    finally:
        F.VOICE_ISING = keep
    return float(10 * math.log10(sum(pw) / len(pw)))


def _jet_marked(lay):
    """a flue pipe's layers with the jet model they are built with (organ_json's rank builds)"""
    return dict(lay, pipe=dict(lay["pipe"], jet="carried")) if F.JET_MODEL == "carried" else lay


def jet_guard(spec_name):
    """An organ is described under the jet model it was built with (organ_specs' "jet"; fluepipe_sim's
    FLUE_JET): under another its pipes go unmarked and the device simulates them on the wrong jet --
    Audsley's description shipped so (found 2026-12-09: the builder's first edit of a pipe jumped
    2 dB and more). Refused."""
    import organ_specs as OS
    want = OS.ORGANS[spec_name].get("jet", "verge")
    if F.JET_MODEL != want:
        raise SystemExit("organ_construct: %s is built on the %s jet; this run is FLUE_JET=%s -- run with FLUE_JET=%s"
                         % (spec_name, want, F.JET_MODEL, want))


def balance_cases(spec_name):
    """Every class of an organ: its stop (layers), the ratio its balance is read at
    (organ_bake.rank_ratio) and the level the build used (the bake's cache), or None."""
    import json
    os.environ["ORGAN_BUILD"] = spec_name
    import organ_bake as OB
    cache = json.load(open(OB.CACHE)) if os.path.exists(OB.CACHE) else {}
    out = []
    for n, (stop, rank, _sp, _l) in OB.CLASSES.items():
        keep, F.VOICE_ISING = F.VOICE_ISING, False      # (as balance_target keys it: the toe open)
        k = "L|" + OB._key(F, stop) + rank
        F.VOICE_ISING = keep
        reed = stop.startswith("reed:")
        flat = R.STOPS[stop[5:]] if reed else F.STOPS[stop]
        out.append(dict(name=n, stop=stop, layers=PL.split(flat, "reed" if reed else "flue"),
                        ratio=OB.rank_ratio(rank), level=cache.get(k)))
    return out


# ---- STEP 3, THE STOPS: the tabs of an organ, each a plain description ----
# A stop is one tab of the stop word, in the organ's order. Its kind:
#   "rank"      one rank: its class (the baked rank's; None the host's own), its pitch over
#               the unison (2 a 4', 0.5 a 16'), a celeste's detune_cents, its gain, its
#               compass (written keys, or None: every key), its division; and where it
#               borrows another stop's pipes ("borrow": [that stop, semitones] -- a derived
#               Grand Octave from the Grand Principal 16's pipes an octave up, or an
#               Auxiliary Pedal stop on a manual stop's own)
#   "mixture"   several pitches of one class (a Cornet, a Mixture): "pitches", and its
#               "breaks" ([[from sounding Hz, pitches], ...]: the compositions by pitch)
#   "tremulant" its divisions (the first tremulant's tremulant_divisions, the others
#               tremulant_more's)
#   "coupler"   a subdivision to a keyboard: from_divisions, to_keyboard, semis
# describe_stops(host) and compile_stops(stops) are each other's inverse (--check: GM 19's
# organ and Audsley's, figure for figure).
STOP_KINDS = ("rank", "mixture", "tremulant", "coupler")


def describe_stops(host):
    """An organ class's tabs as stop descriptions, in its stop word's order."""
    import tonelib as T
    mix = dict(getattr(host, "mixture_compositions", None) or {})
    pipes = dict(getattr(host, "rank_pipes", None) or {})
    cpl = {c[0]: c for c in (getattr(host, "couplers", None) or ())}
    more = dict(getattr(host, "tremulant_more", None) or ())
    divs = dict(getattr(host, "rank_divisions", None) or {})
    out = []
    first_trem = True
    # EACH TREMULANT'S OWN NUMBERS, on its tab (wind.Wind's sets, as native.py exports them): its kind and the
    # valve's / the flap's / the sine's -- a built organ's tremulant is then the one placed in it, not its frame's
    tsets = {}
    if T.organ_wind(host):
        import wind as WND
        wd = WND.Wind(host, 512 / 44100.0, seed=0, scale=0.0, wander_scale=0.0)
        def tset(t):
            return dict(kind=t["kind"], sine=[wd.trem_hz, wd.trem_depth],
                        valve=[t[f] for f in ("w", "zeta", "gain", "q0", "tau", "vent", "ramp")],
                        flap=[t[f] for f in ("fw", "fzeta", "fgain", "fq0", "fg", "funit", "fleak")], flap_hz=t["fhz"])
        tsets[None] = tset(wd.tp[0])
        for (nm, _dv), t in zip(getattr(host, "tremulant_more", None) or (), wd.tp[1:]):
            if t is not wd.tp[0]:               # (none of its own: the first's, knobs and all)
                tsets[nm] = tset(t)
    for r in host.stop_ranks:
        key, ratio, gain, rest = r[0], r[1], r[2], r[3:]
        spec = rest[0] if rest else None
        if len(rest) > 1 and rest[1]:
            raise ValueError("%s: a flue-dynamic rank has no stop description" % key)
        if len(rest) > 2 and rest[2] is not None:
            raise ValueError("%s: a rank with its own pipe class has no stop description" % key)
        d = dict(name=key, gain=gain, division=divs.get(key))
        if ratio is None:
            if key in cpl:
                _n, fr, kb, semis = cpl[key]
                d.update(kind="coupler", from_divisions=list(fr), to_keyboard=kb, semis=semis)
            elif key in more:
                d.update(kind="tremulant", divisions=list(more[key]))
                if key in tsets:
                    d["tremulant"] = tsets[key]
            elif first_trem:
                td = getattr(host, "tremulant_divisions", ())
                d.update(kind="tremulant", divisions=list(td) if td is not None else None)
                if None in tsets:
                    d["tremulant"] = tsets[None]
                first_trem = False
            else:
                raise ValueError("%s: a tab with no rank, neither coupler nor tremulant" % key)
            out.append(d)
            continue
        d["rank"] = spec.__name__ if spec is not None else None
        if key in (getattr(host, "stop_brings", None) or {}):       # (a Cornet its Bourdon row: tonelib stop_brings)
            d["brings"] = list(host.stop_brings[key])
        comp = rest[3] if len(rest) > 3 else None
        d["compass"] = list(comp) if comp is not None else None
        if isinstance(ratio, (list, tuple)):
            d.update(kind="mixture", pitches=list(ratio))
            if key in mix:
                d["breaks"] = [[hz, list(rs)] for hz, rs in mix[key]]
        else:
            octs = round(math.log2(ratio)) if ratio >= 1 else -round(-math.log2(ratio))
            nominal = ratio
            cents = 1200 * math.log2(ratio)
            # (a celeste: a few cents off an octave of the unison -- its tuning, its pipes the nominal's)
            if 0.5 < abs(cents - 1200 * octs) < 30:
                nominal = 2.0 ** octs
            d.update(kind="rank", pitch=nominal, detune_cents=1200 * math.log2(ratio / nominal))
        if key in pipes:
            d["borrow"] = list(pipes[key])
        out.append(d)
    return out


def compile_stops(stops, classes=None):
    """The organ class's fields for its stops: stop_ranks (the rank tuples, classes resolved
    in tonelib), rank_divisions, mixture_compositions, rank_pipes, couplers,
    tremulant_divisions, tremulant_more."""
    import tonelib as T
    ranks, divs, mix, pipes, cpl, more = [], {}, {}, {}, [], []
    trem = None
    brings = {d["name"]: tuple(d["brings"]) for d in stops if d.get("brings")}
    for d in stops:
        k = d["kind"]
        if k not in STOP_KINDS:
            raise ValueError("%s: a stop's kind is one of %s" % (d["name"], STOP_KINDS))
        if d.get("division") is not None:
            divs[d["name"]] = d["division"]
        if k == "coupler":
            ranks.append((d["name"], None, d.get("gain", 0.0)))
            cpl.append((d["name"], tuple(d["from_divisions"]), d["to_keyboard"], d["semis"]))
            continue
        if k == "tremulant":
            ranks.append((d["name"], None, d.get("gain", 0.0)))
            if trem is None:
                trem = (d["name"], tuple(d["divisions"]) if d["divisions"] is not None else None)
            else:
                more.append((d["name"], tuple(d["divisions"])))
            continue
        spec = ((classes or {}).get(d["rank"]) or getattr(T, d["rank"])) if d.get("rank") else None
        if k == "mixture":
            ratio = list(d["pitches"])
            if d.get("breaks"):
                mix[d["name"]] = tuple((hz, tuple(rs)) for hz, rs in d["breaks"])
        else:
            ratio = d["pitch"] * 2 ** (d.get("detune_cents", 0.0) / 1200.0) if d.get("detune_cents") else d["pitch"]
        t = (d["name"], ratio, d["gain"])
        comp = d.get("compass")
        if comp is not None:
            t += (spec, False, None, tuple(comp))
        elif spec is not None:
            t += (spec,)
        ranks.append(t)
        if d.get("borrow"):
            pipes[d["name"]] = tuple(d["borrow"])
    return dict(stop_ranks=ranks, rank_divisions=divs, mixture_compositions=mix, rank_pipes=pipes,
                couplers=tuple(cpl), tremulant_divisions=trem[1] if trem else None, tremulant_more=tuple(more),
                stop_brings=brings)


def check_stops():
    """compile_stops(describe_stops(organ)) is the organ's own, for GM 19's and Audsley's."""
    import json
    import tonelib as T
    bad = 0
    for host in (T.FlueOrganProperties, T.AudsleyOrganProperties):
        st = describe_stops(host)
        json.dumps(st)                                  # (a description is plain data: a file's)
        got = compile_stops(st)
        want = dict(stop_ranks=list(host.stop_ranks), rank_divisions=dict(host.rank_divisions or {}),
                    mixture_compositions=dict(host.mixture_compositions or {}),
                    rank_pipes=dict(getattr(host, "rank_pipes", None) or {}),
                    couplers=tuple(getattr(host, "couplers", None) or ()),
                    tremulant_divisions=getattr(host, "tremulant_divisions", None),
                    tremulant_more=tuple(getattr(host, "tremulant_more", None) or ()))
        if want["tremulant_divisions"] is not None:
            want["tremulant_divisions"] = tuple(want["tremulant_divisions"])
        want["stop_ranks"] = [tuple(r) for r in want["stop_ranks"]]
        got["stop_ranks"] = [tuple(r) for r in got["stop_ranks"]]
        diff = [f for f in want if want[f] != got[f]]
        bad += bool(diff)
        kinds = {}
        for d in st:
            kinds[d["kind"]] = kinds.get(d["kind"], 0) + 1
        print("  %s stops of %s: %d tabs (%s)%s" % (
            "ok   " if not diff else "WRONG", host.__name__, len(st),
            ", ".join("%d %s" % (v, k) for k, v in kinds.items()),
            ", compiled back figure for figure" if not diff else ": differs in " + ", ".join(diff)))
        for f in diff:
            if f == "stop_ranks":
                for a, b in zip(want[f], got[f]):
                    if a != b:
                        print("    %r\n    %r" % (a, b))
    return bad


# ---- STEP 4, THE ORGAN: a console, its ranks, its stops -> one playable organ class ----
# THE CONSOLE (a template organ's: its divisions and keyboards, the stop word's controllers,
# its boxes and their acoustics, its case): the organ's fields that are not stops or ranks
CONSOLE_FIELDS = ("divisions", "keyboards", "stop_word_ccs", "swell_box_ccs", "swell_box_of", "swell_divisions",
                  "swellbox_more", "case_spread", "case_projection", "rank_spatial_default")
# what the stops add to the organ beside compile_stops' (per stop: its label, its place in the
# case, drawn by default; and the crescendo's order, the STOPS card's rows)
ORGAN_STOP_FIELDS = ("stop_labels", "rank_spatial", "default_stops", "crescendo_order", "stop_rows")


def _plain(v):
    """A class field as plain data (tuples to lists, recursively)."""
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    return v


def describe_organ(host, build=True):
    """An organ class as a description: its console (CONSOLE_FIELDS, those it sets itself), its
    host's kind and own rank (the host is a rank too: its stop with no class of its own), each
    rank's kind and fields (RANK_FIELDS), its stops (describe_stops, each with its label, its
    place in the case and whether it is drawn by default), the crescendo's order and the rows."""
    import tonelib as T
    kinds = {getattr(T, c): c for c in KINDS.values()}

    def kind_of(cls):
        for b in cls.__mro__[1 if cls not in kinds else 0:]:     # (GM 19's own ranks are the kinds)
            if b in kinds:
                return kinds[b]
        raise ValueError("%s: no kind among %s" % (cls.__name__, sorted(kinds.values())))

    def fields(cls):
        return {f: _plain(getattr(cls, f)) for f in RANK_FIELDS}
    stops = describe_stops(host)
    labels = dict(getattr(host, "stop_labels", None) or {})
    spatial = dict(getattr(host, "rank_spatial", None) or {})
    dflt = int(getattr(host, "default_stops", 0) or 0)
    ranks = {}
    for i, d in enumerate(stops):
        if d["name"] in labels:
            d["label"] = labels[d["name"]]
        if d["name"] in spatial:
            d["spatial"] = list(spatial[d["name"]])
        if dflt >> i & 1:
            d["default"] = True
        c = d.get("rank")
        if c and c not in ranks:
            cls = getattr(T, c)
            ranks[c] = dict(kind=kind_of(cls), **fields(cls))
    own = {k for k in vars(host) if not k.startswith("__")}
    voicing = None
    if build and organ_spec_of(host):           # (each rank's construction: what the builder card voices)
        builds, voicing = organ_builds(organ_spec_of(host))
        for c, r in ranks.items():
            if c in builds:
                r["build"] = builds[c]
    host_rank = fields(host) if own & set(RANK_FIELDS) else None
    if host_rank is not None and voicing and host.__name__ in builds:
        host_rank["build"] = builds[host.__name__]
    return dict(name=host.__name__, voicing=voicing, kind=kind_of(host) if host.__name__ not in KINDS.values() else host.__name__,
                host_rank=host_rank,
                console=dict({f: _plain(vars(host)[f]) for f in CONSOLE_FIELDS if f in own},
                             # (the case's default place, resolved: the device has no class to ask)
                             rank_spatial_default=_plain(getattr(host, "rank_spatial_default", (0.0, 0.0)))),
                ranks=ranks, stops=stops,
                crescendo_order=_plain(getattr(host, "crescendo_order", None)) if "crescendo_order" in own else None,
                stop_rows=_plain(getattr(host, "stop_rows", None)) if "stop_rows" in own else None)


# ---- THE CONSTRUCTION IN THE DESCRIPTION (the builder card, Ben 2026-12-04: "are we going to
# be able to change the voicing properties?"): each rank's pipe, scaling, chest, place,
# regulation and balance beside its tables, so a device can voice it again ----
SPEECH_OF = {True: "onset", "modes": "modes", "reed": "reed", False: "none", None: "none"}


def organ_builds(spec_name):
    """{class: build} for every simulated class of an organ (organ_specs), and the organ's
    voicing (the references a rank is voiced against). A build: kind, pipe, rank, pressure
    (pipe_layers.split of its stop), place (ratio as the bake read it -- organ_bake.rank_ratio,
    a compound rank's first sub-rank's --, its compass, speech and the anchors its tables were
    baked at), regulation ([[rank Hz, dB]], organ_regulate's), level_keys, held (tables by
    ear: never levelled), balance ("reference", "sim" with the build's simulated level sim_db,
    or a fixed dB re the reference's)."""
    import importlib
    import json
    import tonelib as T
    os.environ["ORGAN_BUILD"] = spec_name
    import organ_bake as OB
    import organ_levels as OL
    import organ_specs as OS
    if OB.SPEC is not OS.ORGANS[spec_name]:
        OB = importlib.reload(OB)
        OL = importlib.reload(OL)
    spec = OS.ORGANS[spec_name]
    cache = json.load(open(OB.CACHE)) if os.path.exists(OB.CACHE) else {}
    host = getattr(T, spec["host"])
    ranks = {r[0]: r for r in host.stop_ranks}
    reg = OL.regulation()
    bal = spec.get("balance_db") or {}

    def layers(stop):
        reed = stop.startswith("reed:")
        lay = PL.split(R.STOPS[stop[5:]] if reed else F.STOPS[stop], "reed" if reed else "flue")
        if not reed and F.JET_MODEL == "carried":
            # (the pipe's own jet model, as it was built: the device's pipe model reads it -- pipesim.h NvFluePipe.jet)
            lay["pipe"] = dict(lay["pipe"], jet="carried")
        return lay

    def cached(prefix, stop, tail):
        keep, F.VOICE_ISING = F.VOICE_ISING, (False if prefix == "L|" else F.VOICE_ISING)
        k = prefix + OB._key(F, stop) + tail
        F.VOICE_ISING = keep
        return cache.get(k)
    out = {}
    for n, (stop, rank, sp, _lvl) in spec["classes"].items():
        lay = layers(stop)
        r = ranks.get(rank)
        comp = list(r[6]) if r is not None and len(r) > 6 and r[6] else None
        b = dict(kind=lay["kind"], pipe=lay["pipe"], rank=lay["rank"], pressure=lay["chest"]["pressure"],
                 place=dict(ratio=OB.rank_ratio(rank), compass=comp, speech=SPEECH_OF.get(sp, "none"),
                            # (the bake's anchors: the bare tables' -- levelling grows more)
                            anchors=[a for a, _ in OL.base_points(n)]),
                 regulation=reg.get(n), level_keys=list(OL.level_keys(n)), held=n in OL.HELD)
        if n == spec["reference_class"]:
            b["balance"] = "reference"
        elif n in bal:
            b["balance"] = bal[n]
        else:
            b["balance"] = "sim"
        b["sim_db"] = cached("L|", stop, rank)
        if sp == "modes":                       # (the reference speech it was scaled from, as the bake's key has it)
            want_c = getattr(T, n).speech_cycles   # (the one whose speech the organ holds, where the cache has several)
            # (under the key as it is and as it was before the solver's revision -- a rank not baked since keeps
            #  its old one -- the entry whose speech the organ holds: a speech baked and not written is not it)
            ks = [(k, pre) for pre in (OB._key(F, stop) + n + "|ref", OB._key(F, stop, before_rev=True) + n + "|ref")
                  for k in cache if k.startswith(pre)]
            k, pre = min(ks, key=lambda kp: abs(cache[kp[0]].get("cycles", 0.0) - want_c)) if ks else (None, None)
            if k:
                c, e = k[len(pre):].split("|")[:2]
                b["place"]["speech_ref"] = [float(c), float(e)]
        out[n] = b
    ref = spec["reference_class"]
    pc = getattr(T, ref)
    w = cached("W|", spec["classes"][ref][0], spec["classes"][ref][1] + json.dumps(F.PRESSURES))
    voicing = dict(reference=ref, reference_db=spec["reference_db"],
                   speech_ref=layers(spec["classes"][ref][0]), speech_cycles=pc.speech_cycles,
                   speech_exp=pc.speech_harmonic_exp, morph_ref=_jet_marked(PL.split(F.STOPS[REF_PIPE], "flue")),
                   draw_unit=w["draw_at_unit"] if w else None)
    return out, voicing


def organ_spec_of(host):
    """The organ_specs entry an organ class was built from (its name), or None."""
    import organ_specs as OS
    return next((k for k, v in OS.ORGANS.items() if v["host"] == host.__name__), None)


def _tup(v):
    return tuple(_tup(x) for x in v) if isinstance(v, list) else v


def build_organ(desc):
    """THE ORGAN PLAYABLE: a description as an organ class -- each rank rank_class of its kind,
    the host its kind with its own rank's fields, the console's fields, and the stops compiled.
    The class is tonelib's, playable as any organ (native.organ exports it)."""
    import tonelib as T
    classes = {}
    for c, r in desc["ranks"].items():
        base = getattr(T, KINDS.get(r["kind"], r["kind"]))
        classes[c] = type(c, (base,), {f: (_points(r[f]) if f == "mode_gains_points" else _tup(r[f]))
                                       for f in RANK_FIELDS})
    host_base = getattr(T, KINDS.get(desc["kind"], desc["kind"]))
    attrs = {}
    if desc.get("host_rank"):
        attrs.update({f: (_points(v) if f == "mode_gains_points" else _tup(v)) for f, v in desc["host_rank"].items()})
    attrs.update({f: _tup(v) for f, v in desc["console"].items()})
    stops = [dict(d) for d in desc["stops"]]
    comp = compile_stops(stops, classes)
    attrs.update(comp)
    attrs["stop_labels"] = {d["name"]: d["label"] for d in stops if "label" in d}
    attrs["rank_spatial"] = {d["name"]: tuple(d["spatial"]) for d in stops if "spatial" in d}
    attrs["default_stops"] = sum(1 << i for i, d in enumerate(stops) if d.get("default"))
    if desc.get("crescendo_order") is not None:
        attrs["crescendo_order"] = list(desc["crescendo_order"])
    if desc.get("stop_rows") is not None:
        attrs["stop_rows"] = [list(r) for r in desc["stop_rows"]]
    return type(desc["name"], (host_base,), attrs)


def _points(v):
    return tuple((float(a), tuple(float(x) for x in g)) for a, g in v)


def organ_json(spec_name="audsley"):
    """The description of an organ (organ_specs' host) as JSON: the device's input."""
    import json
    import organ_specs as OS
    import tonelib as T
    jet_guard(spec_name)
    return json.dumps(describe_organ(getattr(T, OS.ORGANS[spec_name]["host"])))


def check_organ():
    """Audsley's organ described and built again on GM 19's kinds is his organ: the engine's
    OrganSpec to the byte (native.organ), every pipe's voice (native._class) too."""
    import json
    import ctypes
    import native as N
    import tonelib as T
    A = T.AudsleyOrganProperties
    desc = json.loads(json.dumps(describe_organ(A)))        # (through a file's form)
    B = build_organ(desc)
    a, b = N.organ(A), N.organ(B)
    ok = a is not None and b is not None
    where = ""
    if ok:
        ba, bb = bytes(a), bytes(b)
        if ba != bb:
            ok = False
            k = next(i for i in range(len(ba)) if ba[i] != bb[i])
            off = 0
            for f, t in type(a)._fields_:
                sz = ctypes.sizeof(t)
                if off <= k < off + sz:
                    where = "%s (byte %d)" % (f, k - off)
                    break
                off += sz
    print("  %s Audsley's organ described (%d ranks, %d stops) and built on GM 19's kinds: the engine's organ "
          "%s" % ("ok   " if ok else "WRONG", len(desc["ranks"]), len(desc["stops"]),
                  "to the byte" if ok else "differs at " + (where or "export")))
    return 0 if ok else 1


def check_plan():
    """rank_plan's anchors are the bake's own skeleton for every class of Audsley's organ
    (its bare tables), the celeste at its nominal pitch -- save the Pedal's 44-pipe
    ranks, whose skeleton stopped at G4 (32 notes) and the rule carries to the top pipe."""
    import json
    import organ_specs as OS
    os.environ.setdefault("ORGAN_BUILD", "audsley")
    import tonelib as T
    spec = OS.ORGANS["audsley"]
    host = getattr(T, spec["host"])
    bare = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), spec["bare"])))
    ranks = {r[0]: r for r in host.stop_ranks}
    wrong = longer = 0
    for name, (stop, rank, _sp, _l) in spec["classes"].items():
        r = ranks[rank]
        ratio = r[1][0] if isinstance(r[1], (list, tuple)) else r[1]
        cents = 1200 * math.log2(ratio)
        octs = round(cents / 1200.0)            # (a celeste: a few cents off an octave of the unison)
        nominal = 2.0 ** octs if 0.5 < abs(cents - 1200 * octs) < 30 else ratio
        comp = r[6] if len(r) > 6 and r[6] else None
        lay = {"kind": "reed" if stop.startswith("reed:") else "flue",
               "rank": {"ratio": nominal, "detune_cents": cents - 1200 * math.log2(nominal), "compass": comp}}
        plan = rank_plan(lay)
        want = [a for a, _ in bare[name]]
        got = plan["anchors_hz"]
        same = len(want) == len(got) and all(abs(a / b - 1) < 2e-4 for a, b in zip(got, want))
        if not same and comp and comp[1] - comp[0] + 1 == 44 and all(
                abs(a / b - 1) < 2e-4 for a, b in zip(got, want[:-1])):
            longer += 1                         # (the 44-pipe Pedal ranks: carried to their top pipe)
            continue
        wrong += not same
        if not same:
            print("  WRONG %s: %s against the bake's %s" % (name, [round(x, 1) for x in got],
                                                           [round(x, 1) for x in want]))
    print("  %s rank_plan: %d of Audsley's classes at the bake's anchors%s" % (
        "ok   " if not wrong else "WRONG", len(spec["classes"]) - wrong - longer,
        ", %d 44-pipe Pedal ranks short of their top pipe" % longer if longer else ""))
    return wrong


def main(argv):
    if "--organ-json" in argv:
        os.environ["ORGAN_BUILD"] = argv[argv.index("--organ-json") + 1]
        print(organ_json(argv[argv.index("--organ-json") + 1]))
        return
    if "--balance-cases" in argv:
        import json
        print(json.dumps(balance_cases(argv[argv.index("--balance-cases") + 1])))
        return
    if "--level-cases" in argv:
        import json
        print(json.dumps(level_cases(argv[argv.index("--level-cases") + 1])))
        return
    if "--check-classes" in argv:
        os.environ["ORGAN_BUILD"] = "audsley"
        sys.exit(1 if check_classes() + check_stops() + check_organ() else 0)
    if "--check" in argv:
        import subprocess
        cls_bad = subprocess.run([sys.executable, os.path.abspath(__file__), "--check-classes"]).returncode
        sys.exit(1 if check_plan() + check_levels() + cls_bad else 0)
    lib = PL.library()
    name = argv[1] if len(argv) > 1 else "principal"
    key = int(argv[2]) if len(argv) > 2 else 60
    f0 = 440.0 * 2 ** ((key - 69) / 12.0)
    v = voice_pipe(lib[name], f0)
    print("%s at key %d (%.2f Hz): %s, plays %.2f Hz, level %.1f dB" % (
        name, key, f0, "speaks" if v["ok"] else "SILENT", v["played_hz"], v["level_db"]))
    print("  h2-h8 dB re h1: " + " ".join("%.1f" % d for d in v["db"][1:8]))
    if lib[name]["kind"] == "flue":
        print("  radius %.1f mm, mouth %.1f mm, cut-up %.2f mm, windway %.3f mm, foot %.0f Pa" % (
            1e3 * v["radius"], 1e3 * v["mouth_w"], 1e3 * v["cutup_h"], 1e3 * v["flue_h"], v["foot_p"]))
    else:
        print("  resonator radius %.1f mm, tongue shut %.0f%% of each cycle" % (1e3 * v["radius"], 100 * v["closed"]))


if __name__ == "__main__":
    main(sys.argv)
