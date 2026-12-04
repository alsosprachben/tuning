#!/usr/bin/env python3
"""THE ORGAN BUILT IN ITS SEQUENCE (the ORGAN BUILDER, Ben 2026-12-04): a PIPE voiced at a
key, the pipe carried over its compass as a RANK and baked, ranks drawn by STOPS, stops
placed in an ORGAN. Each step's input the layers of examples/pipe_layers.py (pipe, rank
scaling, chest); this file is the reference the device's C++ (native/pipesim.cpp nv_pb_*)
is held to (examples/pipesim_check.py --construct).

STEP 1, THE PIPE: voice_pipe(layers, f0) -- the one pipe at one key on its chest's wind,
what a voicer's bench gives: does it speak its note, at what pitch, its harmonics, its
level, and its dimensions there (the scale carried, the voicer's treble cut-up, the toe).

    python3 examples/organ_construct.py PIPE [KEY]      (a built-in stop's pipe, by name)
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fluepipe_sim as F  # noqa: E402
import pipe_layers as PL  # noqa: E402
import reedpipe_sim as R  # noqa: E402

REF_PIPE = "principal"       # a narrow pipe (morph) is reached from this stop's solution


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


def main(argv):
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
