#!/usr/bin/env python3
"""A RANK VOICED AGAIN ON THE DEVICE FROM ITS CONSTRUCTION (the builder card, Ben
2026-12-04: "are we going to be able to change the voicing properties?"): every rank of
Audsley's organ and GM 19's carries its build in its description (organ_construct.
organ_builds: pipe, scaling, chest, place, regulation, balance); the device's
nv_uorgan_rank_voice bakes it, levels it and finds its balance level. Against what the
organ holds (the Python build's tables, speech and wind; the balance levels it was
balanced by):

  tables    each anchor's harmonics, pipesim_check's tolerance (0.5 dB loud, 1.5 dB or
            3e-4 quiet) -- the levelled tables where the rank is levelled;
  speech    its cycles and harmonic exponent within 5 %;
  wind      pitch and level exponents within 0.01 / 0.1;
  balance   its simulated level within 0.3 dB of the build's (where the build kept one).

    python3 examples/rank_voice_check.py [audsley|baroque ...] [--only=CLASS,...]
"""
import ctypes
import json
import math
import os

os.environ.setdefault("FLUE_JET", "carried")    # (the organs are built on the carried jet: organ_construct.jet_guard)
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]


def lib():
    import native as N
    L = N.lib()
    L.nv_uorgan_rank_voice.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int,
                                       ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    L.nv_uorgan_rank_voice.restype = ctypes.c_int
    return L


def voice(L, build, voicing):
    buf = ctypes.create_string_buffer(1 << 20)
    ok = L.nv_uorgan_rank_voice(json.dumps(build).encode(), json.dumps(voicing).encode(), buf, len(buf),
                                None, None, None)
    return ok, json.loads(buf.value.decode())


def db(x):
    return 20 * math.log10(max(x, 1e-9))


# (ranks whose held tables are not their bake's, and why: the check says so, not WRONG)
KNOWN = {
    # (2026-12-09: tables, cycles, wind and balance reproduce; the exponent is the median of per-key onset fits,
    #  and two of this rank's top keys fit to nonsense in the build -- cycles 1.3 and -12.0 in its cache -- so the
    #  median lands elsewhere on the device, 0.115 for the build's 0.228)
    "AudsleyOctaveQuintProperties": "its top keys' onset fits are unstable: the median moves",
}
# (the Flauto d'Amore was here until 2026-12-05 -- below tenor F# its tables a copy of its F#'s, the length
#  search missing its pierced stopper's first mode; found since, its whole compass baked and reproduced)
# (the Piccolo was here until 2026-12-05 -- its lowest pipe a marginal solve; voiced as the
#  literature's flute, the lip centred, it speaks on its own and reproduces to 0.00)


def main(argv):
    import organ_construct as OC
    from pipesim_check import db_close
    specs = [a for a in argv[1:] if not a.startswith("--")] or ["audsley", "baroque"]
    only = next((a.split("=", 1)[1].split(",") for a in argv if a.startswith("--only=")), None)
    L = lib()
    wrong = 0
    for spec in specs:
        d = json.loads(OC.organ_json(spec))
        ranks = dict(d["ranks"])
        if d.get("host_rank") and "build" in d["host_rank"]:
            ranks[d["name"]] = d["host_rank"]
        t0 = time.time()
        for name, r in ranks.items():
            b = r.get("build")
            if not b or (only and name not in only):
                continue
            ok, out = voice(L, b, d["voicing"])
            if not ok:
                wrong += 1
                print("  WRONG %s %s: %s" % (spec, name, out.get("error")))
                continue
            miss = []
            worst = 0.0
            for (ha, ga), (hb, gb) in zip(out["points"], r["mode_gains_points"]):
                w, h = db_close([db(x) for x in ga], [db(x) for x in gb])
                if w > worst:
                    worst = w
                if abs(ha / hb - 1) > 1e-6:
                    miss.append("anchor %.1f vs %.1f" % (ha, hb))
            if worst > 1:
                miss.append("tables %.2f of tolerance" % worst)
            if len(out["points"]) != len(r["mode_gains_points"]):
                miss.append("%d anchors vs %d" % (len(out["points"]), len(r["mode_gains_points"])))
            # (the cycles to 5 %, the exponent to 0.05 absolute -- pipesim_check's: relative, an exponent near
            #  zero, -0.007 stored to 3 places, missed by its rounding alone)
            a, w = out.get("speech_cycles"), r.get("speech_cycles")
            if w and a is not None and abs(a / w - 1) > 0.05:
                miss.append("speech_cycles %.3f vs %.3f" % (a, w))
            a, w = out.get("speech_exp"), r.get("speech_harmonic_exp")
            if w is not None and a is not None and abs(a - w) > 0.05:
                miss.append("speech_exp %.3f vs %.3f" % (a, w))
            for k, want_k, tol in (("wind_a", "wind_pitch_exp", 0.01), ("wind_b", "wind_level_exp", 0.1)):
                a, w = out.get(k), r.get(want_k)
                if w is not None and a is not None and abs(a - w) > tol:
                    miss.append("%s %.4f vs %.4f" % (k, a, w))
            sim = b.get("sim_db")
            if sim is not None and abs(out.get("balance_db", 99) - sim) > 0.3:
                miss.append("balance %.2f vs %.2f dB" % (out.get("balance_db", float("nan")), sim))
            if miss and name in KNOWN:
                print("  known %s %s: %s (%s)" % (spec, name, "; ".join(miss), KNOWN[name]))
                continue
            wrong += bool(miss)
            print("  %s %s %-40s %5.1f s  tables %.2f%s" % ("ok   " if not miss else "WRONG", spec, name,
                                                          out["seconds"], worst, "  " + "; ".join(miss) if miss else ""),
                  flush=True)
        print("  %s: %.0f s" % (spec, time.time() - t0))
    print("ranks voiced again from their construction: %d wrong" % wrong)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
