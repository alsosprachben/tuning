#!/usr/bin/env python3
"""THE ORGAN BUILT IN ITS SEQUENCE (the ORGAN BUILDER, Ben 2026-12-04): a PIPE voiced at a
key, the pipe carried over its compass as a RANK and baked, ranks drawn by STOPS, stops
placed in an ORGAN. Each step's input the layers of examples/pipe_layers.py (pipe, rank
scaling, chest); this file is the reference the device's C++ (native/pipesim.cpp nv_pb_*)
is held to (examples/pipesim_check.py --construct).

STEP 2, THE RANK: rank_plan(layers) -- its pitch, compass, speech and the keys it is
baked at; the bake itself is organ_bake's (held to it by pipesim_check.py --bake), the
device's nv_pb_bake_*_rank.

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
    print("  %s rank_plan: %d of Audsley's classes at the bake's anchors, %d 44-pipe Pedal ranks to their top pipe"
          % ("ok   " if not wrong else "WRONG", len(spec["classes"]) - wrong - longer, longer))
    return wrong


def main(argv):
    if "--check" in argv:
        sys.exit(1 if check_plan() else 0)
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
