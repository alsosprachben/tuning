#!/usr/bin/env python3
"""THE PIPE ORGAN'S STOPS BAKED FROM PIPE PHYSICS (2026-11-24: off the Piteå
recordings, the harmonium's way -- examples/harmonium_bake.py). Each class's
tone and speech come out of examples/fluepipe_sim.py run on the stop's
construction (Audsley; fluepipe_sim.STOPS); judged by Ben's ear, never
against a recording.

    python3 examples/organ_bake.py --simulate [CLASS ...]   solve, cache, print
    python3 examples/organ_bake.py --write [CLASS ...]      ...and write tonelib

THE FIRST STEP OF THE ORGAN'S BUILD (examples/organ_build.py: bake, wind,
levels, regulate). It writes each class's tables bare (fundamental 1): rerun
it and the levels and the regulation must be rerun after it.

What it writes into each class, the attributes the class already had:
  mode_gains_points   the radiated harmonics h1-h32 (amplitude re h1) at the
                      class's own anchor pitches (its rank's sounding pitch),
                      by harmonic balance followed over the compass
                      (fluepipe_sim.sweep)
  speech_cycles       the fundamental's build (10-90% = 0.608 of the ramp) in
                      periods, the median over written C2-C7 at the rank's
                      own pitch (where its pipes sound); the floor
                      attack_time is the pallet's (SPEECH_FLOOR_S)
  speech_harmonic_exp how much faster the upper harmonics build (rise ~ m^-exp,
                      h1-h3), the median over the compass
  initial_gain        re-held: the stop alone at LEVEL_KEYS renders at the
                      level it had (the console's balance, set by ear)
"""
import json
import math
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [ROOT, HERE]
CACHE = os.path.join(ROOT, ".organ_bake_cache.json")
SPEECH_FLOOR_S = 0.004          # the pallet and the foot's first fill
SPEECH_KEYS = 6                 # written keys C2..C7 the speech is measured at (each rank at its own pitch)
SETTLED_WOBBLE = 0.02           # a key's onset counts where its fundamental has settled (fluepipe_sim.speech_fit's
                                # wobble under this): the bass principals' never do in the model
# THE ORGAN BEING BUILT (examples/organ_specs.py): its stops, class ->
# (fluepipe_sim.STOPS key, its rank, writes speech?, its level: "hold" = where
# the console has it, set by ear; "sim" = the simulated pipe's against the
# reference stop's on the same wind)
import organ_specs as OS  # noqa: E402
SPEC = OS.current()
CLASSES = SPEC["classes"]
LEVEL_KEYS = SPEC["level_keys"]


def rank_ratio(rank):
    """A rank's pitch over the unison's -- a compound rank's (a Cornet's, a Mixture's)
    its first sub-rank's: its pipes' tables are read at each sub-rank's own pitch."""
    import tonelib as T
    r = next(r[1] for r in getattr(T, SPEC["host"]).stop_ranks if r[0] == rank)
    return r[0] if isinstance(r, (list, tuple)) else r


def _sweep(F, stop, lo, hi, start):
    """fluepipe_sim.sweep, a stop marked morph reached from the principal's
    solution first (a narrow string will not solve from a cold start)."""
    g0 = F.morph(stop, start) if F.STOPS[stop].get("morph") else None
    return F.sweep(stop, lo, hi, f_start=start, guess0=g0)
# SPEECH BY THE MODES ("modes"): the full onset (fluepipe_sim.onset) holds for
# the open principals but lets a stopped pipe's upper modes win its start; so
# a flute's speech is the PRINCIPAL'S (as written, Ben's approved voice) scaled
# by the pipes' own time constants -- a saturating resonator builds in periods
# as its fundamental mode's Q (2Q/w), its upper harmonics as their modes'
# (fluepipe_sim.mode_times: linear acoustics, from the flute's own geometry)


def _key(F, stop, before_rev=False):
    """the cache's key for a stop: its construction and the simulator's constants (before_rev: as the keys
    were before the solver's revision joined them -- the entries baked then, which organ_construct still
    reads a rank's speech reference from)"""
    if stop.startswith("reed:"):
        import reedpipe_sim as R
        consts = (R.ALPHA, R.TONGUE_L_CC, R.TONGUE_HALVE, R.WIDTH_RATIO, R.TONGUE_TUNE, R.Q_TONGUE, R.BEAT,
                  R.CONTACT, R.SR, F.PALLET_GENTLE_S, F.PALLET_SHARP_S, F.FOOT_RISE_S)
        return json.dumps([stop, sorted(R.STOPS[stop[5:]].items()), consts])
    s = F.STOPS[stop]
    consts = (F.JET_CP, F.JET_MU, F.JET_SPREAD, F.JET_EXP_MAX, F.ETA_SAT, F.ALPHA_VC, F.FOOT_RISE_S,
              F.PALLET_GENTLE_S, F.PALLET_SHARP_S, F.LIP_THICK_M, F.VOICE_REF_HZ, F.MIN_Q,
              getattr(F, "JET_PHASE_MAX", None), getattr(F, "VOICE_ISING", None))
    if not before_rev:
        consts = consts + (getattr(F, "SOLVER_REV", None),)
        if F.JET_MODEL != "verge":          # (the carried jet: its own constants -- verge's keys as they were)
            import jetwave as JW
            consts = consts + (F.JET_MODEL, F.JET_WAVE_SAT, F.JET_FLOW_G, F.JET_WAVE_G, F.LIP_IN_JET, F.WINDWAY_MIN_M,
                               F.VOICE_ISING_MAX, JW.NU, JW.WINDWAY_LEN,
                               JW.SHEAR_K, JW.TURB_RE, JW.TURB_SPREAD, F.JET_BREAKS, JW.BREAK_AT, JW.TRANS_N, F.LIP_SHARE, F.WAVE_CEILING, F.CUT_PHASE_MAX, F.MOUTH_CORRECTION, F.JET_ROLL, JW.WAVE_SLOW)
    if s.get("nicks") and F.JET_MODEL != "verge":       # (a nicked pipe's wind: only its keys carry it)
        consts = consts + (F.NICKED_ISING,)
    if s.get("bridge") and F.JET_MODEL != "verge":      # (a bridged pipe's wind: only its keys carry it)
        consts = consts + (F.BRIDGE_ISING, F.BRIDGE_ROLL, F.BRIDGE_SLOW)
    if s.get("end") == "conical" and F.JET_MODEL != "verge":      # (a tapered pipe's wind: only its keys carry it)
        consts = consts + (F.TAPER_ISING,)
    if s.get("harmonic_from"):              # (a harmonic pipe's vent: only its keys carry it)
        consts = consts + (F.VENT_AT, F.VENT_DIAMETER, F.VENT_WALL_M)
    return json.dumps([stop, sorted(s.items()), consts])


def simulate(name, cache):
    """One class's tables and speech, from the cache where its stop and the
    simulator's constants are unchanged."""
    import fluepipe_sim as F
    import tonelib as T
    stop, rank = CLASSES[name][:2]
    k = _key(F, stop) + name
    if CLASSES[name][2] is True:            # (the onset's speech: its step, loss, arrival and the settled keys, 2026-12-03)
        k += "|onset%d|%s|%s|%g" % (F.ONSET_STEPS_PER_PERIOD, F.ONSET_LOSS, F.ONSET_PULSE, SETTLED_WOBBLE)
    elif CLASSES[name][2] == "modes":       # (scaled from the reference principal's speech: its values in the key)
        P = getattr(T, SPEC["reference_class"])
        k += "|ref%.4f|%.4f" % (P.speech_cycles, P.speech_harmonic_exp)
    if k in cache:
        return cache[k]
    cls = getattr(T, name)
    anchors = [a for a, _ in cls.mode_gains_points]
    ratio = rank_ratio(rank)
    if stop.startswith("reed:"):
        out = _reed(stop[5:], anchors, ratio)
        cache[k] = out
        with open(CACHE, "w") as f:
            json.dump(cache, f)
        return out
    keys_hz = [261.63 * ratio * 2 ** ((k - 60) / 12.0) for k in np.linspace(36, 96, SPEECH_KEYS)]
    lo, hi = min(anchors + keys_hz) * 0.97, max(anchors + keys_hz) * 1.03
    start = min(anchors, key=lambda a: abs(math.log(a / 250.0)))
    tab = _sweep(F, stop, lo, hi, start)
    if not tab:
        raise SystemExit("%s (%s): silent at %.1f Hz, its starting key" % (name, stop, start))
    top = max(tab)
    # anchors past the highest sounding pipe take its tone (the renderer holds the last anchor's anyway)
    pts = [[a, [round(10 ** (d / 20.0), 5) for d in F.at(tab, min(a, top))[1]]] for a in anchors]
    cyc, exps = [], []
    if CLASSES[name][2] == "modes":
        cyc, exps = _modes_speech(stop, [f for f in keys_hz if f <= top * 1.01])
        out = dict(points=pts, cycles=float(np.median(cyc)), exp=float(np.median(exps)),
                   cycles_all=[float(c) for c in cyc], exp_all=[float(e) for e in exps])
        cache[k] = out
        with open(CACHE, "w") as f:
            json.dump(cache, f)
        return out
    for f0 in [f for f in keys_hz if f <= top * 1.01]:
        st = F.at(tab, f0)
        # (the carried jet's top pipes speak: half a second of an 8 kHz pipe is 4000 periods, a quarter of an
        #  hour of steps -- the wind's rise and 250 periods there)
        secs = max(0.5, 60.0 / f0) if F.JET_MODEL != "carried" else min(max(0.5, 60.0 / f0), 0.08 + 250.0 / f0)
        tt, env, fr = F.onset(stop, f0, steady_sol=st, secs=secs)
        sf = F.speech_fit(tt, env, fr, nfit=3)
        if sf["wobble"] > SETTLED_WOBBLE:
            print("    %s %.1f Hz: not settled (its fundamental wobbles %.0f %%): left out" % (name, f0, 100 * sf["wobble"]),
                  flush=True)
            continue
        cyc.append((sf["rises"][0] / 0.608 - SPEECH_FLOOR_S) * fr)
        exps.append(sf["exp"])
        print("    %s %.1f Hz: %.1f cycles, exp %.2f" % (name, f0, cyc[-1], exps[-1]), flush=True)
    out = dict(points=pts, cycles=float(np.median(cyc)), exp=float(np.median(exps)),
               cycles_all=[float(c) for c in cyc], exp_all=[float(e) for e in exps])
    cache[k] = out
    with open(CACHE, "w") as f:
        json.dump(cache, f)
    return out


def _reed(stop, anchors, ratio):
    """A reed class's tables at its anchors and its speech over written
    C2-C7 at its own pitch, from reedpipe_sim's time-domain tongue."""
    import fluepipe_sim as F
    import reedpipe_sim as R
    pts = []
    for a in anchors:
        # past the highest pitch that speaks, that pipe's tone (as a flue's top)
        f = a
        fp, db, lvl, info = R.tuned_tone(stop, f, secs=0.8)
        while lvl < -100 and f > 60:
            f /= 2 ** (1 / 12.0)
            fp, db, lvl, info = R.tuned_tone(stop, f, secs=0.8)
        a_play = f
        pts.append([a, [round(10 ** (d / 20.0), 5) for d in db]])
        print("    reed %s %.1f Hz (sounded at %.1f): plays %+.0f c, closed %.0f%%, h2-h5 %s" % (
            stop, a, a_play, 1200 * math.log2(fp / a_play), 100 * info["closed"],
            " ".join("%.0f" % d for d in db[1:5])), flush=True)
    cyc, exps = [], []
    for f0 in [261.63 * ratio * 2 ** ((k - 60) / 12.0) for k in np.linspace(36, 96, SPEECH_KEYS)]:
        if f0 > 4200:
            continue
        r = R.tuned_tone(stop, f0, secs=0.6)
        if r[2] < -100:
            continue
        tt, env, fp = R.envelopes(r[3]["stop"], f0, secs=max(0.4, 40.0 / f0))
        sf = F.speech_fit(tt, env, fp, nfit=3)
        if not (np.isfinite(sf["cycles"]) and sf["cycles"] > 0):
            continue
        cyc.append((sf["rises"][0] / 0.608 - SPEECH_FLOOR_S) * fp)
        exps.append(sf["exp"])
        print("    reed %s %.1f Hz: %.1f cycles, exp %.2f" % (stop, f0, cyc[-1], exps[-1]), flush=True)
    return dict(points=pts, cycles=float(np.median(cyc)), exp=float(np.median(exps)),
                cycles_all=[float(c) for c in cyc], exp_all=[float(e) for e in exps])


def _tau_exp(mt):
    """How much faster the upper harmonics build than the fundamental, as the
    exponent of rise ~ m^-exp, from their modes' time constants."""
    ms = sorted(m for m in mt if m <= 5)
    if len(ms) < 2:
        return 0.0
    x = np.log(ms)
    y = np.log([mt[m][1] / mt[1][1] for m in ms])
    return float(-np.polyfit(x, y, 1)[0])


def _modes_speech(stop, keys_hz):
    """Per key: (speech cycles, harmonic exponent) of a flute, the principal's
    as written scaled by the two pipes' mode time constants at the same pitch."""
    import fluepipe_sim as F
    import tonelib as T
    P = getattr(T, SPEC["reference_class"])
    cyc, exps = [], []
    for f0 in keys_hz:
        mp, mf = F.mode_times(CLASSES[SPEC["reference_class"]][0], f0), F.mode_times(stop, f0)
        if 1 not in mp or 1 not in mf:
            print("    %s %.1f Hz: no fundamental mode found (skipped)" % (stop, f0))
            continue
        cyc.append(P.speech_cycles * mf[1][0] / mp[1][0])
        ep = _tau_exp(mp)
        exps.append(P.speech_harmonic_exp * (_tau_exp(mf) / ep if ep > 0 else 1.0))
        print("    %s %.1f Hz: Q1 %.1f against the principal's %.1f -> %.1f cycles, exp %.2f"
              % (stop, f0, mf[1][0], mp[1][0], cyc[-1], exps[-1]), flush=True)
    return cyc, exps


def sim_level(name, cache):
    """The simulated pipe's radiated level for the balance (dB, the simulator's own units --
    alike for every stop on the same wind), mean power over LEVEL_KEYS at the rank's own
    pitch, the voicer's toe open: organ_construct.balance_level (the device's too)."""
    import fluepipe_sim as F
    import organ_construct as OC
    import pipe_layers as PL
    import reedpipe_sim as R
    stop, rank = CLASSES[name][:2]
    keep, F.VOICE_ISING = F.VOICE_ISING, False      # (the key as the balance has always made it)
    k = "L|" + _key(F, stop) + rank
    import organ_levels as OL
    keys = tuple(OL.level_keys(name))
    # (a manual rank held at its own compass's keys is compared there too; the Pedal's as it was)
    keys = keys if keys not in (tuple(LEVEL_KEYS), tuple(OL.PEDAL_LEVEL_KEYS)) else None
    k += "|%s" % (keys,) if keys else ""
    F.VOICE_ISING = keep
    if k in cache:
        return cache[k]
    reed = stop.startswith("reed:")
    lay = PL.split(R.STOPS[stop[5:]] if reed else F.STOPS[stop], "reed" if reed else "flue")
    cache[k] = OC.balance_level(lay, rank_ratio(rank), keys=keys)
    with open(CACHE, "w") as f:
        json.dump(cache, f)
    return cache[k]


def render_level(rank, keys=None):
    """GM 19 with this one rank drawn: mean power over LEVEL_KEYS (or keys), dB."""
    import mido
    import blockrender as B
    import tonelib as T
    host = getattr(T, SPEC["host"])
    names = [r[0] for r in host.stop_ranks]
    keep = host.default_stops
    host.default_stops = 1 << names.index(rank)
    # (a console's rank sounds from its own keyboard: played here from channel 0 with the
    #  console off -- one keyboard opening every division, as an organ without one)
    keep_con, B.CONSOLE_OFF = B.CONSOLE_OFF, True
    vals = []
    try:
        for key in (keys or LEVEL_KEYS):
            m = mido.MidiFile(type=1, ticks_per_beat=480)
            t = mido.MidiTrack()
            m.tracks.append(t)
            if SPEC.get("bank"):
                t.append(mido.Message("control_change", channel=0, control=0, value=SPEC["bank"], time=0))
            t.append(mido.Message("program_change", channel=0, program=SPEC["program"], time=0))
            t.append(mido.Message("note_on", channel=0, note=key, velocity=100, time=0))
            t.append(mido.Message("note_off", channel=0, note=key, velocity=0, time=2 * 960))
            L, R = B.render(m)[:2]
            x = 0.5 * (np.asarray(L, float) + np.asarray(R, float))
            vals.append(np.mean(x[int(1.0 * B.SR):int(1.9 * B.SR)] ** 2))
    finally:
        host.default_stops = keep
        B.CONSOLE_OFF = keep_con
    return 10 * np.log10(np.mean(vals))


# THE ORGAN'S BALANCE (2026-12-03: the build made reproducible -- a whole rebuild had moved the
# levels of stops it never touched, the Vox Humana +34 dB): each rank's level where its balance is
# held (organ_levels.level_keys: the manuals' C3-C5, the Pedal's C2-C3) is an INPUT of the organ's
# description -- organ_specs' reference_db (the principal 8's, dB of its render alone) and
# balance_db (each other rank's, dB re it) -- set from the organ as Ben approved it. A rank with no
# entry (a user's organ: the builder card's) takes its level from the physics: its simulated pipe
# against the reference's, both on full chest wind (the toe off: the throttle is each pipe's own
# voicing, not the stops' balance). Every gain starts from GAIN0 and is solved to its target:
# the build a function of its inputs alone.
GAIN0 = 0.05


def balance_target(name, cache):
    """The rank's level at its held keys, dB of its render alone."""
    ref = SPEC["reference_class"]
    if name == ref:
        return SPEC["reference_db"]
    bal = SPEC.get("balance_db") or {}
    if name in bal:
        return SPEC["reference_db"] + bal[name]
    import fluepipe_sim as F
    keep = F.VOICE_ISING
    F.VOICE_ISING = False
    try:
        return SPEC["reference_db"] + sim_level(name, cache) - sim_level(ref, cache)
    finally:
        F.VOICE_ISING = keep


def set_balance(names, cache, rounds=3):
    """Each rank's initial_gain solved to its balance_target, rendered alone at its held keys
    (from GAIN0, rounds times): {class: gain}, set on the classes in this process."""
    import native as N
    import tonelib as T
    import organ_levels as OL
    out = {}
    order = sorted(names, key=lambda n: n != SPEC["reference_class"])
    for n in order:
        cls = getattr(T, n)
        keys = tuple(OL.level_keys(n))
        want = balance_target(n, cache)
        cls.initial_gain = GAIN0
        for r in range(rounds):
            N.forget()
            now = render_level(CLASSES[n][1], keys)
            cls.initial_gain = float("%.10g" % (cls.initial_gain * 10 ** ((want - now) / 20.0)))
        out[n] = cls.initial_gain
        print("  %s: %.2f dB at %s -> initial_gain %.10g" % (n, want, keys, cls.initial_gain), flush=True)
    return out


def write_gains(gains, why="the organ's balance (organ_specs)"):
    """Splice the classes' initial_gain lines into tonelib's source."""
    p = os.path.join(ROOT, "tonelib.py")
    src = open(p).read()
    for n, g in gains.items():
        i = src.index("\nclass %s(" % n) + 1
        j = src.find("\nclass ", i + 1)
        j = len(src) if j < 0 else j
        body = src[i:j]
        line = "    initial_gain = %.10g     # (organ_bake: %s)\n" % (g, why)
        body, k = re.subn(r"\n    initial_gain = [^\n]*\n", lambda _m: "\n" + line, body, count=1)
        if k != 1:
            raise SystemExit("%s: no initial_gain of its own" % n)
        src = src[:i] + body + src[j:]
    open(p, "w").write(src)


def _fmt_points(pts):
    lines = ["    mode_gains_points = ("]
    for a, g in pts:
        body = ", ".join("%.5f" % x for x in g)
        # wrap at ~100 columns
        chunks, cur = [], ""
        for tok in body.split(", "):
            if len(cur) + len(tok) + 2 > 86:
                chunks.append(cur)
                cur = tok
            else:
                cur = tok if not cur else cur + ", " + tok
        chunks.append(cur)
        lines.append("        (%s, (%s," % (a, chunks[0]))
        for c in chunks[1:-1]:
            lines.append("                  %s," % c)
        if len(chunks) > 1:
            lines[-1] = lines[-1] if len(chunks) > 2 else lines[-1]
            lines.append("                  %s))," % chunks[-1])
        else:
            lines[-1] = lines[-1][:-1] + ")),"
    lines.append("    )")
    return "\n".join(lines)


def write_class(src, name, res, gain_expr):
    """Splice one class's baked attributes into tonelib's source."""
    i = src.index("\nclass %s(" % name) + 1
    j = src.find("\nclass ", i + 1)
    j = len(src) if j < 0 else j
    body = src[i:j]
    stop, rank, speech = CLASSES[name][:3]
    where = ("reedpipe_sim.STOPS[%r]" % stop[5:]) if stop.startswith("reed:") else ("fluepipe_sim.STOPS[%r]" % stop)
    marker = ("    # SIMULATED (examples/organ_bake.py; %s, %s\n"
              "    # construction): the radiated harmonics at the rank's own pitches\n" % (where, SPEC.get("builder", "Audsley's")))
    body = re.sub(r"(?:    # SIMULATED \(examples/organ_bake\.py[^\n]*\n(?:    #[^\n]*\n)*)?    mode_gains_points = \(\n.*?\n    \)\n",
                  lambda _m: marker + _fmt_points(res["points"]) + "\n", body, count=1, flags=re.S)
    if speech:
        body = _speech_into(body, name, res)
    if gain_expr:
        why = ("the simulated pipe's level against the principal's" if CLASSES[name][3] == "sim"
               else "the console's level re-held")
        line = "    initial_gain = %s     # (organ_bake: %s)\n" % (gain_expr, why)
        if re.search(r"\n    initial_gain = [^\n]*\n", body):
            body = re.sub(r"\n    initial_gain = [^\n]*\n", lambda _m: "\n" + line, body, count=1)
        else:
            body = body.replace("    mode_gains_low = None\n", "    mode_gains_low = None\n" + line, 1)
    return src[:i] + body + src[j:]


def _speech_into(body, name, res):
    """A class's body with its speech block (speech_cycles, speech_harmonic_exp,
    attack_time) replaced by res's."""
    speech = CLASSES[name][2]
    how = ("the principal's scaled by\n    # its modes' time constants (fluepipe_sim.mode_times)" if speech == "modes"
           else "the tongue's attack in\n    # reedpipe_sim" if speech == "reed"
           else "fluepipe_sim.onset over\n    # the compass")
    sp = ("    # ITS SPEECH, SIMULATED (examples/organ_bake.py: " + how + ", %s cycles): periods of\n"
          "    # its own pitch, how far its upper harmonics lead (rise ~ m^-exp), the\n"
          "    # pallet's floor\n"
          "    speech_cycles = %.2f\n    speech_harmonic_exp = %.3f\n    attack_time = %.3f\n"
          % ("/".join("%.0f" % c for c in res["cycles_all"]), res["cycles"], res["exp"], SPEECH_FLOOR_S))
    pat = r"(?:    # ITS SPEECH[^\n]*\n(?:    #[^\n]*\n)*)?    speech_cycles = [^\n]*\n    speech_harmonic_exp = [^\n]*\n(?:    attack_time = [^\n]*\n)?"
    if re.search(pat, body):
        body = re.sub(pat, lambda _m: sp, body, count=1)
    else:
        body = body.replace("    mode_gains_low = None\n", "    mode_gains_low = None\n" + sp, 1)
    return body


def write_speech(src, name, res):
    """Splice ONLY a class's speech into tonelib's source (--speech-only): its
    tables, levels and gain as they are."""
    i = src.index("\nclass %s(" % name) + 1
    j = src.find("\nclass ", i + 1)
    j = len(src) if j < 0 else j
    return src[:i] + _speech_into(src[i:j], name, res) + src[j:]


WIND_KEYS = (36, 48, 60, 72, 84)       # written keys the wind response is read at (each rank at its pitch)


def wind_response(name, cache):
    """A class's answer to its wind, from its simulated pipe: the medians over
    the compass of its pitch and level exponents (fluepipe_sim / reedpipe_sim
    .pressure_response), and its draw as a power law of frequency, m^3/s."""
    import fluepipe_sim as F
    import tonelib as T
    stop, rank = CLASSES[name][:2]
    k = "W|" + _key(F, stop) + rank + json.dumps(F.PRESSURES)
    ratio = rank_ratio(rank)
    fs = [261.63 * ratio * 2 ** ((key - 60) / 12.0) for key in WIND_KEYS]
    # (the entry's own pitches must be the rank's: the key does not hold the rank's pitch -- organ_levels.simulate)
    if k in cache and all(any(abs(x[0] - f) < 1e-6 * f for f in fs) for x in cache[k].get("keys", [])):
        return cache[k]
    out = []
    if stop.startswith("reed:"):
        import reedpipe_sim as R
        for f in fs:
            if f > 4200:
                continue
            r = R.pressure_response(stop[5:], f)
            if len(r["points"]) > 2:
                out.append((f, r))
    else:
        tab = _sweep(F, stop, min(fs) * 0.97, max(fs) * 1.03, min(fs, key=lambda f: abs(math.log(f / 250.0))))
        top = max(tab)
        for f in fs:
            if f > top * 1.01:
                continue
            r = F.pressure_response(stop, f, table=tab)
            if len(r["points"]) > 2:
                out.append((f, r))
    a = float(np.median([r["a"] for _, r in out]))
    b = float(np.median([r["b"] for _, r in out]))
    lf = np.log([f / 261.6 for f, _ in out])
    ld = np.log([r["draw"] for _, r in out])
    e, l0 = np.polyfit(lf, ld, 1)
    res = dict(a=a, b=b, draw_at_unit=float(math.exp(l0)), draw_exp=float(e),
               keys=[[f, r["a"], r["b"], r["draw"]] for f, r in out])
    print("  %s: pitch exp %.4f, level exp %.2f, draw %.3g m^3/s at 261.6 Hz, exp %.2f" % (
        name, a, b, res["draw_at_unit"], e), flush=True)
    cache[k] = res
    with open(CACHE, "w") as f:
        json.dump(cache, f)
    return res


def write_wind(src, name, res, unit):
    """Splice a class's wind response in: its pitch and level exponents and
    its draw law in units of the principal 8's middle C."""
    i = src.index("\nclass %s(" % name) + 1
    j = src.find("\nclass ", i + 1)
    j = len(src) if j < 0 else j
    body = src[i:j]
    body = re.sub(r"(?:    # ITS WIND, SIMULATED[^\n]*\n(?:    #[^\n]*\n)*)?(?:    wind_pitch_exp = [^\n]*\n)?"
                  r"(?:    wind_level_exp = [^\n]*\n)?(?:    wind_draw_units = [^\n]*\n)?(?:    wind_draw_exp = [^\n]*\n)?",
                  "", body)
    block = ("    # ITS WIND, SIMULATED (examples/organ_bake.py --wind: the pipe at 0.75-1.25 x\n"
             "    # its voiced pressure): pitch ~ p^a, level ~ p^b about the voiced point, and\n"
             "    # its draw (%s) in units of the principal 8's middle C, ~ (f/261.6)^e\n"
             "    wind_pitch_exp = %.5f\n    wind_level_exp = %.4f\n"
             "    wind_draw_units = %.6g\n    wind_draw_exp = %.4f\n"
             % ("the slot's flow" if CLASSES[name][0].startswith("reed:") else "the windway's flow",
                res["a"], res["b"], res["draw_at_unit"] / unit, res["draw_exp"]))
    if "    mode_gains_low = None\n" in body:
        body = body.replace("    mode_gains_low = None\n", "    mode_gains_low = None\n" + block, 1)
    else:
        raise ValueError("no anchor in " + name)
    return src[:i] + body + src[j:]


def main(argv):
    want = [a for a in argv[1:] if not a.startswith("--")] or list(CLASSES)
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    if "--balance" in argv:
        # (the build's last step: every rank at its balance, its tables final)
        write_gains(set_balance(want, cache))
        print("  tonelib.py written (balance)")
        return 0
    if "--speech-only" in argv:
        # (--speech-only [--write]: the speech alone, re-baked and spliced in; run the
        #  principals' first -- the flutes' and strings' are scaled from theirs)
        res = {n: simulate(n, cache) for n in want if CLASSES[n][2]}
        for n, r in res.items():
            print("  %s: %.2f cycles, exp %.3f (keys %s)" % (n, r["cycles"], r["exp"],
                                                          " ".join("%.1f" % c for c in r["cycles_all"])), flush=True)
        if "--write" in argv:
            p = os.path.join(ROOT, "tonelib.py")
            src = open(p).read()
            for n, r in res.items():
                src = write_speech(src, n, r)
            open(p, "w").write(src)
            print("  tonelib.py written (speech)")
        return 0
    if "--wind" in argv:
        res = {n: wind_response(n, cache) for n in want}
        unit = wind_response(SPEC["reference_class"], cache)["draw_at_unit"]
        if "--write" in argv:
            p = os.path.join(ROOT, "tonelib.py")
            src = open(p).read()
            for n in want:
                src = write_wind(src, n, res[n], unit)
            open(p, "w").write(src)
            print("  tonelib.py written (wind)")
        return 0
    res = {n: simulate(n, cache) for n in want}
    for n, r in res.items():
        print("  %s: %.1f cycles, exp %.2f; h2-h5 at %s Hz %s" % (
            n, r["cycles"], r["exp"], r["points"][1][0] if len(r["points"]) > 1 else r["points"][0][0],
            " ".join("%.0f" % (20 * math.log10(max(g, 1e-9))) for g in r["points"][min(1, len(r["points"]) - 1)][1][1:5])))
    if "--write" not in argv:
        return 0
    import native as N
    import tonelib as T
    balanced = "reference_db" in SPEC
    old = {n: render_level(CLASSES[n][1]) for n in want} if not balanced else {}
    target = dict(old)
    if not balanced and any(CLASSES[n][3] == "sim" for n in want):
        p8 = render_level(SPEC["reference_rank"])
        sp8 = sim_level(SPEC["reference_class"], cache)
        for n in want:
            if CLASSES[n][3] == "sim":
                target[n] = p8 + sim_level(n, cache) - sp8
                print("  %s: level by the physics %.2f dB (was %.2f, a recording's balance)" % (n, target[n], old[n]))
    for n in want:
        cls = getattr(T, n)
        pts = tuple((a, tuple(g)) for a, g in res[n]["points"])
        cls.mode_gains_points, cls.mode_gains = pts, pts[-1][1]
        if CLASSES[n][2]:
            cls.speech_cycles, cls.speech_harmonic_exp = res[n]["cycles"], res[n]["exp"]
            cls.attack_time = SPEECH_FLOOR_S
    if SPEC["host"] in want:
        getattr(T, SPEC["host"]).bellows_push_gain = 0.0
    gains = {}
    order = sorted(want, key=lambda n: n != SPEC["host"]) if not balanced else []
    if balanced:                    # (the bare tables at their balance: the build's final step sets it again)
        gains = {n: "%.10g" % g for n, g in set_balance(want, cache).items()}
    for n in order:
        cls = getattr(T, n)
        N.forget()
        new = render_level(CLASSES[n][1])
        g = cls.initial_gain * 10 ** ((target[n] - new) / 20.0)
        cls.initial_gain = g
        gains[n] = "%.10g" % g
        print("  %s: level %.2f -> %.2f dB, initial_gain -> %s" % (n, new, target[n], gains[n]), flush=True)
    # ...and the bare tables kept for the levels' step (organ_levels.base_points)
    bp = os.path.join(HERE, SPEC["bare"])
    bare = json.load(open(bp)) if os.path.exists(bp) else {}
    for n in want:
        bare[n] = [[a, list(g)] for a, g in res[n]["points"]]
    with open(bp, "w") as f:
        json.dump(bare, f, indent=0)
    p = os.path.join(ROOT, "tonelib.py")
    src = open(p).read()
    for n in want:
        src = write_class(src, n, res[n], gains[n])
    if SPEC["host"] in want:
        src = re.sub(r"\n    bellows_push_gain = 2\.801\n", "\n    bellows_push_gain = 0.0      # (organ_bake: the simulated pipe shows no overshoot mid-compass)\n", src, count=1)
    open(p, "w").write(src)
    print("  tonelib.py written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
