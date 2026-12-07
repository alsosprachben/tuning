#!/usr/bin/env python3
"""THE PIPE PHYSICS IN C++ (native/pipesim.cpp) AGAINST PYTHON'S (the ORGAN
BUILDER, Ben 2026-12-03): the device builds a user's stops from their
construction as examples/organ_bake.py built GM 19's, so the two must agree.

    python3 examples/pipesim_check.py [--lib=PATH] [--pieces] [--bake [CLASS ...]]

--pieces  the parts against fluepipe_sim / reedpipe_sim / pipe_impedance run
          here: a pipe's Z(f), a flue's steady tone, a reed's tuned tone
--bake    each GM 19 stop baked in C++ against what the Python bake left:
          its bare tables (organ_bare_tables.json), its speech and wind
          (tonelib's class), its levels (organ_levels' cache, where there is one)

Tolerances: a harmonic to h16 within 0.5 dB where it is above -40 dB re h1
(below that, 1.5 dB or 0.0003 in amplitude); speech cycles 5 %, its exponent
0.05; wind exponents 2 % (pitch 0.002 absolute), draw 2 %; levels 0.3 dB.
Exit 1 if anything is off.
"""
import ctypes
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [ROOT, HERE]


class Flue(ctypes.Structure):
    _fields_ = [("d_c", ctypes.c_double), ("halve", ctypes.c_double), ("mouth", ctypes.c_double),
                ("cutup", ctypes.c_double), ("flue", ctypes.c_double), ("pressure", ctypes.c_double),
                ("end", ctypes.c_int), ("chim_l", ctypes.c_double), ("chim_r", ctypes.c_double),
                ("taper", ctypes.c_double), ("wood", ctypes.c_int), ("offset", ctypes.c_double),
                ("sat", ctypes.c_double), ("voice_lower", ctypes.c_int), ("morph", ctypes.c_int),
                ("harmonic_from", ctypes.c_double), ("mouths", ctypes.c_double), ("vent", ctypes.c_double),
                ("mouths_from", ctypes.c_double),
                # (the carried jet's: pipesim.h)
                ("jet", ctypes.c_int), ("nicks", ctypes.c_double), ("bridge", ctypes.c_double),
                ("roll_own", ctypes.c_int), ("roll", ctypes.c_double), ("ising", ctypes.c_double),
                ("windway_min", ctypes.c_double), ("jet_phase", ctypes.c_double), ("flute", ctypes.c_int),
                ("lip", ctypes.c_double), ("ears", ctypes.c_double), ("beard", ctypes.c_double),
                ("chimney_from", ctypes.c_double), ("d_min", ctypes.c_double),
                ("n_line", ctypes.c_int), ("line_d", ctypes.c_double * 4), ("line_hz", ctypes.c_double * 4),
                ("n_ww", ctypes.c_int), ("ww_hz", ctypes.c_double * 3), ("ww_m", ctypes.c_double * 3)]


class Reed(ctypes.Structure):
    _fields_ = [("form", ctypes.c_int), ("length", ctypes.c_double), ("a_top_c", ctypes.c_double),
                ("a_in_c", ctypes.c_double), ("a_cyl_c", ctypes.c_double), ("halve", ctypes.c_double),
                ("pressure", ctypes.c_double), ("harmonic_from", ctypes.c_double), ("tune_to", ctypes.c_double),
                ("st_hilaire", ctypes.c_double), ("tongue_tune", ctypes.c_double), ("beat", ctypes.c_double),
                ("tongue_scale", ctypes.c_double), ("tune_tongue", ctypes.c_int), ("untuned", ctypes.c_int)]


class Baked(ctypes.Structure):
    _fields_ = [("n_pts", ctypes.c_int), ("pts_hz", ctypes.c_double * 8), ("pts_g", (ctypes.c_double * 32) * 8),
                ("cycles", ctypes.c_double), ("exp", ctypes.c_double), ("n_cyc", ctypes.c_int),
                ("cyc_hz", ctypes.c_double * 6), ("cyc_all", ctypes.c_double * 6), ("exp_all", ctypes.c_double * 6),
                ("wind_a", ctypes.c_double),
                ("wind_b", ctypes.c_double), ("draw_at_unit", ctypes.c_double), ("draw_exp", ctypes.c_double),
                ("n_lvl", ctypes.c_int), ("lvl_hz", ctypes.c_double * 8), ("lvl_db", ctypes.c_double * 8),
                ("seconds", ctypes.c_double), ("ok", ctypes.c_int)]


ENDS = {"open": 0, "stopped": 1, "chimney": 2, "conical": 3}


class FluePipe(ctypes.Structure):
    _fields_ = [("at_hz", ctypes.c_double), ("d", ctypes.c_double), ("end", ctypes.c_int),
                ("chim_l", ctypes.c_double), ("chim_r", ctypes.c_double), ("taper", ctypes.c_double),
                ("wood", ctypes.c_int), ("mouth", ctypes.c_double), ("mouths", ctypes.c_double),
                ("cutup", ctypes.c_double), ("flue", ctypes.c_double), ("offset", ctypes.c_double),
                ("sat", ctypes.c_double), ("vent", ctypes.c_double), ("morph", ctypes.c_int),
                ("jet", ctypes.c_int), ("nicks", ctypes.c_double), ("bridge", ctypes.c_double),
                ("roll_own", ctypes.c_int), ("roll", ctypes.c_double), ("ising", ctypes.c_double),
                ("windway_min", ctypes.c_double), ("jet_phase", ctypes.c_double), ("lip", ctypes.c_double),
                ("ears", ctypes.c_double), ("beard", ctypes.c_double)]


class ReedPipe(ctypes.Structure):
    _fields_ = [("form", ctypes.c_int), ("at_hz", ctypes.c_double), ("a_top", ctypes.c_double),
                ("a_in", ctypes.c_double), ("a_cyl", ctypes.c_double), ("length", ctypes.c_double),
                ("tune_to", ctypes.c_double), ("st_hilaire", ctypes.c_double), ("tongue_tune", ctypes.c_double),
                ("beat", ctypes.c_double), ("tongue_scale", ctypes.c_double), ("tune_tongue", ctypes.c_int),
                ("untuned", ctypes.c_int)]


class RankScale(ctypes.Structure):
    _fields_ = [("halve", ctypes.c_double), ("harmonic_from", ctypes.c_double), ("mouths_from", ctypes.c_double),
                ("voice_lower", ctypes.c_int),
                ("chimney_from", ctypes.c_double), ("d_min", ctypes.c_double),
                ("n_line", ctypes.c_int), ("line_d", ctypes.c_double * 4), ("line_hz", ctypes.c_double * 4),
                ("n_ww", ctypes.c_int), ("ww_hz", ctypes.c_double * 3), ("ww_m", ctypes.c_double * 3)]


def flue_of(d):
    """fluepipe_sim.STOPS' dict as the C struct"""
    import fluepipe_sim as F
    cl, cr = d.get("chimney", (0.0, 0.0))
    b = d.get("bridge")
    line = d.get("d_line", ())
    ww = d.get("windway_max", ())
    f = Flue(d_c=d.get("d_c", 0.0), halve=d.get("halve", 0.0), mouth=d["mouth"], cutup=d["cutup"], flue=d["flue"],
             pressure=d["pressure"], end=ENDS[d["end"]], chim_l=cl, chim_r=cr, taper=d.get("taper", 0.0),
             wood=int(bool(d.get("wood", False))), offset=d.get("offset", 0.1),
             sat=d.get("sat", -1.0), voice_lower=int(d.get("voice_lower", True)), morph=int(bool(d.get("morph"))),
             harmonic_from=d.get("harmonic_from", 0.0), mouths=d.get("mouths", 0.0), vent=d.get("vent", 0.0),
             mouths_from=d.get("mouths_from", 0.0),
             jet=int(F.JET_MODEL == "carried"), nicks=float(d.get("nicks", 0.0)),
             bridge=0.0 if not b else (-1.0 if b is True else float(b)),
             roll_own=int("roll" in d), roll=float(d.get("roll", 0.0)), ising=float(d.get("ising", 0.0)),
             windway_min=float(d.get("windway_min", 0.0)), jet_phase=float(d.get("jet_phase") or 0.0),
             flute=int(bool(d.get("flute"))), lip=float(d.get("lip", 0.0)), ears=float(d.get("ears", 0.0)),
             beard=float(d.get("beard", 0.0)), chimney_from=float(d.get("chimney_from", 0.0)),
             d_min=float(d.get("d_min", 0.0)), n_line=len(line), n_ww=len(ww))
    for i, (dd, hz) in enumerate(line):
        f.line_d[i], f.line_hz[i] = dd, hz
    for i, (hz, m) in enumerate(ww):
        f.ww_hz[i], f.ww_m[i] = min(hz, 1e300), m
    return f


def reed_of(d):
    return Reed(form=0 if d["form"] == "cone" else 1, length=d["length"], a_top_c=d.get("a_top_c", 0.0),
                a_in_c=d.get("a_in_c", 0.0), a_cyl_c=d.get("a_cyl_c", 0.0), halve=d["halve"],
                pressure=d["pressure"], harmonic_from=d.get("harmonic_from", 0.0), tune_to=d.get("tune_to", 0.0),
                st_hilaire=d.get("st_hilaire", 0.0), tongue_tune=d.get("tongue_tune", 0.0),
                beat=d.get("beat", 0.0), tongue_scale=d.get("tongue_scale", 0.0),
                tune_tongue=int(bool(d.get("tune_tongue"))), untuned=int(bool(d.get("untuned"))))


def layers_of(lay):
    """pipe_layers' layers as the C structs (the flat structs' defaults: flue_of's, reed_of's)"""
    p, r, c = lay["pipe"], lay["rank"], lay["chest"]
    line, ww = r.get("d_line", ()), r.get("windway_max", ())
    rank = RankScale(halve=r.get("halve", 0.0), harmonic_from=r.get("harmonic_from", 0.0),
                     mouths_from=r.get("mouths_from", 0.0), voice_lower=int(r.get("voice_lower", True)),
                     chimney_from=r.get("chimney_from", 0.0), d_min=r.get("d_min", 0.0), n_line=len(line), n_ww=len(ww))
    for i, (dd, hz) in enumerate(line):
        rank.line_d[i], rank.line_hz[i] = dd, hz
    for i, (hz, m) in enumerate(ww):
        rank.ww_hz[i], rank.ww_m[i] = hz, m
    if lay["kind"] == "flue":
        import fluepipe_sim as F
        cl, cr = p.get("chimney", (0.0, 0.0))
        b = p.get("bridge")
        pipe = FluePipe(at_hz=p["at_hz"], d=p.get("d", 0.0), end=ENDS[p["end"]], chim_l=cl, chim_r=cr,
                        jet=int(p.get("jet", F.JET_MODEL) == "carried"), nicks=float(p.get("nicks", 0.0)),
                        bridge=0.0 if not b else (-1.0 if b is True else float(b)), roll_own=int("roll" in p),
                        roll=float(p.get("roll", 0.0)), ising=float(p.get("ising", 0.0)),
                        windway_min=float(p.get("windway_min", 0.0)), jet_phase=float(p.get("jet_phase") or 0.0),
                        lip=float(p.get("lip", 0.0)), ears=float(p.get("ears", 0.0)), beard=float(p.get("beard", 0.0)),
                        taper=p.get("taper", 0.0), wood=int(bool(p.get("wood", False))), mouth=p["mouth"],
                        mouths=p.get("mouths", 0.0), cutup=p["cutup"], flue=p["flue"], offset=p.get("offset", 0.1),
                        sat=p.get("sat", -1.0), vent=p.get("vent", 0.0), morph=int(bool(p.get("morph"))))
    else:
        pipe = ReedPipe(form=0 if p["form"] == "cone" else 1, at_hz=p["at_hz"], a_top=p.get("a_top", 0.0),
                        a_in=p.get("a_in", 0.0), a_cyl=p.get("a_cyl", 0.0), length=p["length"],
                        tune_to=p.get("tune_to", 0.0), st_hilaire=p.get("st_hilaire", 0.0),
                        tongue_tune=p.get("tongue_tune", 0.0), beat=p.get("beat", 0.0),
                        tongue_scale=p.get("tongue_scale", 0.0), tune_tongue=int(bool(p.get("tune_tongue"))),
                        untuned=int(bool(p.get("untuned"))))
    return pipe, rank, c["pressure"]


def layers(L):
    """A STOP IN ITS LAYERS: every built-in stop split (pipe_layers), composed in C, is the
    flat stop byte for byte; and drawn at other pitches, C's compose is Python's."""
    import fluepipe_sim as F
    import reedpipe_sim as R
    import pipe_layers as PL
    print("a stop in its layers (pipe, rank, chest)")
    for kind, stops, flat_of, Out, fn in (("flue", F.STOPS, flue_of, Flue, L.nv_ps_compose_flue),
                                          ("reed", R.STOPS, reed_of, Reed, L.nv_ps_compose_reed)):
        bad = []
        moved = 0
        for name, s in stops.items():
            lay = PL.split(s, kind)
            out = Out()
            pipe, rank, pr = layers_of(lay)
            fn(ctypes.byref(pipe), ctypes.byref(rank), pr, ctypes.byref(out))
            if bytes(out) != bytes(flat_of(s)):
                bad.append(name)
            # ...drawn an octave and a fifth up (Audsley's CC of a 4' or 2 2/3'), carried back
            for f in (2 * PL.REF_HZ, 196.0):
                m = dict(lay, pipe=dict(lay["pipe"], at_hz=f))
                pipe, rank, pr = layers_of(m)
                fn(ctypes.byref(pipe), ctypes.byref(rank), pr, ctypes.byref(out))
                if bytes(out) != bytes(flat_of(PL.compose(m))):
                    bad.append("%s@%g" % (name, f))
                moved += 1
        want(not bad, "%d %s stops composed in C as Python, %d drawn elsewhere%s"
             % (len(stops), kind, moved, (": " + ", ".join(bad[:6])) if bad else ""))


class PipeVoice(ctypes.Structure):
    _fields_ = [("ok", ctypes.c_int), ("played_hz", ctypes.c_double), ("level_db", ctypes.c_double),
                ("db", ctypes.c_double * 32), ("radius", ctypes.c_double), ("mouth_w", ctypes.c_double),
                ("cutup_h", ctypes.c_double), ("flue_h", ctypes.c_double), ("foot_p", ctypes.c_double),
                ("closed", ctypes.c_double), ("seconds", ctypes.c_double)]


def construct(L):
    """THE ORGAN BUILT IN ITS SEQUENCE, step 1 (the pipe at a key, from its layers): C's
    voicing is organ_construct's -- built-in pipes of every form, and one drawn at its
    own CC (Audsley's way) and carried."""
    import fluepipe_sim as F
    import organ_construct as OC
    import pipe_layers as PL
    print("the construction, step 1: a pipe voiced at a key (from its layers)")
    lib = PL.library()
    ref = flue_of(F.STOPS[OC.REF_PIPE])
    drawn = dict(lib["octave"], pipe=dict(lib["octave"]["pipe"]))
    drawn["pipe"]["d"] = 0.0884
    drawn["pipe"]["at_hz"] = 2 * PL.REF_HZ                # Audsley's Major Octave: its CC pipe, 3.48 in
    cases = [("principal", 60), ("gamba", 72), ("gedakt", 48), ("rohrflute", 72), ("waldflute", 60),
             ("subbass16", 36), ("a_majorflute8", 60), ("a_orchflute4", 72), ("a_dulciana8", 60),
             ("trumpet", 48), ("oboe", 72), ("voxhumana", 60), ("a_trombone16", 36), ("octave drawn at CC", 60)]
    for name, key in cases:
        lay = drawn if name == "octave drawn at CC" else lib[name]
        f0 = 440.0 * 2 ** ((key - 69) / 12.0)
        t = time.time()
        py = OC.voice_pipe(lay, f0)
        tp = time.time() - t
        pipe, rank, pr = layers_of(lay)
        o = PipeVoice()
        if lay["kind"] == "flue":
            L.nv_pb_voice_flue(ctypes.byref(pipe), ctypes.byref(rank), pr, f0, ctypes.byref(ref), ctypes.byref(o))
            dims = all(abs(getattr(o, k) / py[k] - 1) < 1e-12 for k in ("radius", "mouth_w", "cutup_h", "flue_h",
                                                                         "foot_p"))
        else:
            L.nv_pb_voice_reed(ctypes.byref(pipe), ctypes.byref(rank), pr, f0, ctypes.byref(o))
            dims = abs(o.radius / py["radius"] - 1) < 1e-12 and abs(o.closed - py["closed"]) < 0.02
        miss, at = db_close(np.array(o.db[:]), np.array(py["db"]))
        tol = 1e-4 if lay["kind"] == "flue" else 1e-6
        want(bool(o.ok) == py["ok"] and dims and abs(o.played_hz / py["played_hz"] - 1) < tol and miss <= 1
             and abs(o.level_db - py["level_db"]) < 0.3,
             "%s key %d: %s, %.2f Hz (py %.2f), level %.2f (py %.2f), dims %s, worst h%d at %.2f; %.2f s (py %.1f)"
             % (name, key, "speaks" if o.ok else "silent", o.played_hz, py["played_hz"], o.level_db,
                py["level_db"], "same" if dims else "DIFFER", at, miss, o.seconds, tp))


class RankPlace(ctypes.Structure):
    _fields_ = [("ratio", ctypes.c_double), ("detune_cents", ctypes.c_double), ("lo", ctypes.c_int),
                ("hi", ctypes.c_int), ("speech", ctypes.c_int)]


def place_of(lay):
    import organ_construct as OC
    pl = OC.rank_plan(lay)
    return RankPlace(ratio=pl["ratio"], detune_cents=pl["detune_cents"], lo=pl["compass"][0], hi=pl["compass"][1],
                     speech=OC.SPEECH[pl["speech"]]), pl


def construct_rank(L):
    """Step 2, the rank: C's anchors are rank_plan's; a rank baked from its layers holds, at
    each anchor, the tone step 1 gives the pipe voiced there (the steps agree)."""
    import fluepipe_sim as F
    import organ_construct as OC
    import organ_specs as OS
    import pipe_layers as PL
    import tonelib as T
    print("the construction, step 2: a rank placed and baked")
    for ratio, comp, what in ((1.0, None, "a manual 8'"), (2.0, None, "a 4'"), (3.0, None, "a 2 2/3'"),
                              (0.5, (36, 67), "a 32-note Pedal 16'"), (0.5, (36, 79), "a 44-pipe Pedal 16'"),
                              (1.0, (48, 96), "a tenor-C 8'"), (1.0, (24, 108), "an 85-key compass")):
        lay = {"kind": "flue", "rank": {"ratio": ratio, "compass": comp}}
        try:
            place, pl = place_of(lay)
            py = pl["anchors_hz"]
        except ValueError:
            place, py = RankPlace(ratio=ratio, lo=comp[0], hi=comp[1]), None
        hz = (ctypes.c_double * 8)()
        n = L.nv_pb_rank_anchors(ctypes.byref(place), hz, 8)
        same = (py is None and n < 0) or (py is not None and n == len(py) and all(
            abs(hz[i] / py[i] - 1) < 1e-12 for i in range(n)))
        want(same, "%s: %s" % (what, "refused (more than 8 anchors), as Python" if py is None
                                else "anchors %s Hz, as Python" % [round(hz[i], 1) for i in range(n)]))
    lib = PL.library()
    ref = flue_of(F.STOPS[OC.REF_PIPE])
    P = getattr(T, OS.ORGANS["baroque"]["reference_class"])
    octave4 = dict(lib["octave"], pipe=dict(lib["octave"]["pipe"], d=0.0884, at_hz=2 * PL.REF_HZ),
                   rank=dict(lib["octave"]["rank"], ratio=2.0, speech="modes"))
    trumpet8 = dict(lib["trumpet"], rank=dict(lib["trumpet"]["rank"], ratio=1.0))
    for what, lay in (("Audsley's Octave 4, drawn at its CC", octave4), ("Trumpet 8", trumpet8)):
        place, pl = place_of(lay)
        pipe, rank, pr = layers_of(lay)
        out = Baked()
        if lay["kind"] == "flue":
            L.nv_pb_bake_flue_rank(ctypes.byref(pipe), ctypes.byref(rank), pr, ctypes.byref(place), ctypes.byref(ref),
                                   P.speech_cycles, P.speech_harmonic_exp, ctypes.byref(out), None, None, None)
        else:
            L.nv_pb_bake_reed_rank(ctypes.byref(pipe), ctypes.byref(rank), pr, ctypes.byref(place),
                                   ctypes.byref(out), None, None, None)
        want(out.ok == 1 and out.n_pts == len(pl["anchors_hz"]),
             "%s: baked at %d anchors in %.1f s, speech %.1f cycles" % (what, out.n_pts, out.seconds, out.cycles))
        worst, at_hz, n = 0.0, 0.0, 0
        for i in range(out.n_pts):
            v = OC.voice_pipe(lay, out.pts_hz[i])
            if not v["ok"]:
                continue                        # (past the top sounding pipe: the bake holds its tone)
            mine = [20 * math.log10(max(x, 1e-9)) for x in out.pts_g[i]]
            miss, h = db_close(mine, v["db"])
            n += 1
            if miss > worst:
                worst, at_hz = miss, out.pts_hz[i]
        want(n >= 4 and worst <= 1, "  its table at %d anchors is step 1's pipe there: worst %.2f of tolerance%s"
             % (n, worst, " (at %.0f Hz)" % at_hz if worst else ""))


def construct_level(L):
    """Step 2, the rank at its level: C's nv_pb_level_rank is organ_construct.level_rank,
    to the last bit, for every simulated class of GM 19's organ and Audsley's (their bare
    tables, simulated levels and regulation: the inputs tonelib's tables were made from)."""
    import json
    import subprocess
    import organ_construct as OC
    for spec in ("baroque", "audsley"):
        out = subprocess.run([sys.executable, os.path.join(HERE, "organ_construct.py"), "--level-cases", spec],
                             capture_output=True, text=True, check=True).stdout
        cases = json.loads(out[out.index("[{"):])
        bad, worst = 0, 0.0
        for c in cases:
            b = Baked()
            b.n_pts = len(c["bare"])
            for i, (a, g) in enumerate(c["bare"]):
                b.pts_hz[i] = a
                b.pts_g[i][:] = (list(g) + [0.0] * 32)[:32]
            b.n_lvl = len(c["levels"])
            for i, (f, d) in enumerate(c["levels"]):
                b.lvl_hz[i], b.lvl_db[i] = f, d
            keys = (ctypes.c_int * len(c["keys"]))(*c["keys"])
            reg = c["reg"] or []
            rh = (ctypes.c_double * max(1, len(reg)))(*[a for a, _ in reg])
            rd = (ctypes.c_double * max(1, len(reg)))(*[d for _, d in reg])
            o = Baked()
            moved = (ctypes.c_double * 8)()
            n = L.nv_pb_level_rank(ctypes.byref(b), c["ratio"], keys, len(c["keys"]), rh, rd, len(reg),
                                   ctypes.byref(o), moved)
            pts, mv = OC.level_rank([[a, (list(g) + [0.0] * 32)[:32]] for a, g in c["bare"]], dict(c["levels"]),
                                    c["ratio"], c["keys"], {float(a): d for a, d in reg} if reg else None, digits=None)
            same = n == len(pts) and all(o.pts_hz[i] == a and list(o.pts_g[i]) == list(g) and moved[i] == mv[i]
                                         for i, (a, g) in enumerate(pts))
            if not same and n == len(pts):
                for i, (a, g) in enumerate(pts):
                    for x, y in zip(o.pts_g[i], g):
                        if y:
                            worst = max(worst, abs(x / y - 1))
            bad += not same
            if not same:
                print("    %s %s: C %s, Python %s" % (spec, c["name"], [round(o.pts_hz[i], 1) for i in range(n)],
                                                   [round(a, 1) for a, _ in pts]))
        want(not bad, "%s's %d classes levelled by C as by Python, bit for bit%s" % (
            spec, len(cases), "" if not bad else " (%d differ, worst %.1e)" % (bad, worst)))


def construct_balance(L):
    """Step 2, the rank's balance: C's level (nv_pb_balance_*) is organ_construct.balance_level's
    -- the figures Audsley's organ was balanced by (the bake's cache) -- for all 40 classes."""
    import json
    import subprocess
    import time
    out = subprocess.run([sys.executable, os.path.join(HERE, "organ_construct.py"), "--balance-cases", "audsley"],
                         capture_output=True, text=True, check=True).stdout
    cases = json.loads(out[out.index("[{"):])
    ref = flue_of(__import__("fluepipe_sim").STOPS["principal"])
    worst, at, t0, bad = 0.0, "", time.time(), 0
    for c in cases:
        lay = c["layers"]
        pipe, rank, pr = layers_of(lay)
        db = ctypes.c_double()
        if lay["kind"] == "flue":
            ok = L.nv_pb_balance_flue(ctypes.byref(pipe), ctypes.byref(rank), pr, c["ratio"], ctypes.byref(ref),
                                      ctypes.byref(db), None)
        else:
            ok = L.nv_pb_balance_reed(ctypes.byref(pipe), ctypes.byref(rank), pr, c["ratio"], ctypes.byref(db))
        miss = abs(db.value - c["level"]) if ok and c["level"] is not None else 99.0
        bad += miss > 0.3
        if miss > worst:
            worst, at = miss, c["name"]
        if miss > 0.3:
            print("    %s: C %.3f dB, the build's %s" % (c["name"], db.value, c["level"]))
    want(not bad, "the balance level of Audsley's %d classes, C as the build's: worst %.3f dB (%s), %.0f s"
         % (len(cases), worst, at, time.time() - t0))


def load(path):
    L = ctypes.CDLL(path)
    P = ctypes.c_void_p
    D = ctypes.c_double
    L.nv_ps_impedance.argtypes = [P, ctypes.c_int, P, ctypes.c_int, ctypes.c_int, D, D, P]
    L.nv_ps_flue_steady.argtypes = [ctypes.POINTER(Flue), D, D, P, P, P, P, P, P, P]
    L.nv_ps_flue_steady.restype = ctypes.c_int
    L.nv_ps_reed_tone.argtypes = [ctypes.POINTER(Reed), D, D, P, P, P, P]
    L.nv_ps_bake_flue.argtypes = [ctypes.POINTER(Flue), D, P, ctypes.c_int, ctypes.c_int, ctypes.POINTER(Flue),
                                  D, D, ctypes.POINTER(Baked), P, P, P]
    L.nv_ps_bake_reed.argtypes = [ctypes.POINTER(Reed), D, P, ctypes.c_int, ctypes.POINTER(Baked), P, P, P]
    L.nv_ps_compose_flue.argtypes = [ctypes.POINTER(FluePipe), ctypes.POINTER(RankScale), D, ctypes.POINTER(Flue)]
    L.nv_ps_compose_reed.argtypes = [ctypes.POINTER(ReedPipe), ctypes.POINTER(RankScale), D, ctypes.POINTER(Reed)]
    L.nv_pb_voice_flue.argtypes = [ctypes.POINTER(FluePipe), ctypes.POINTER(RankScale), D, D, ctypes.POINTER(Flue),
                                   ctypes.POINTER(PipeVoice)]
    L.nv_pb_voice_reed.argtypes = [ctypes.POINTER(ReedPipe), ctypes.POINTER(RankScale), D, D,
                                   ctypes.POINTER(PipeVoice)]
    L.nv_pb_rank_anchors.argtypes = [ctypes.POINTER(RankPlace), P, ctypes.c_int]
    L.nv_pb_rank_anchors.restype = ctypes.c_int
    L.nv_pb_bake_flue_rank.argtypes = [ctypes.POINTER(FluePipe), ctypes.POINTER(RankScale), D,
                                       ctypes.POINTER(RankPlace), ctypes.POINTER(Flue), D, D, ctypes.POINTER(Baked),
                                       P, P, P]
    L.nv_pb_bake_reed_rank.argtypes = [ctypes.POINTER(ReedPipe), ctypes.POINTER(RankScale), D,
                                       ctypes.POINTER(RankPlace), ctypes.POINTER(Baked), P, P, P]
    L.nv_pb_balance_flue.argtypes = [ctypes.POINTER(FluePipe), ctypes.POINTER(RankScale), D, D,
                                     ctypes.POINTER(Flue), ctypes.POINTER(D), P]
    L.nv_pb_balance_reed.argtypes = [ctypes.POINTER(ReedPipe), ctypes.POINTER(RankScale), D, D, ctypes.POINTER(D)]
    L.nv_pb_level_rank.argtypes = [ctypes.POINTER(Baked), D, ctypes.POINTER(ctypes.c_int), ctypes.c_int,
                                   ctypes.POINTER(D), ctypes.POINTER(D), ctypes.c_int, ctypes.POINTER(Baked),
                                   ctypes.POINTER(D)]
    return L


def ptr(a):
    return a.ctypes.data_as(ctypes.c_void_p)


BAD = []


def want(ok, what):
    print("  %-5s %s" % ("ok" if ok else "WRONG", what), flush=True)
    if not ok:
        BAD.append(what)


def db_close(a, b, upto=16):
    """the largest miss over h1..upto, each harmonic at its tolerance"""
    worst, at = 0.0, 0
    for k in range(upto):
        x, y = a[k], b[k]
        if max(x, y) > -40:
            miss = abs(x - y) / 0.5
        else:
            ax, ay = 10 ** (x / 20), 10 ** (y / 20)
            miss = min(abs(x - y) / 1.5, abs(ax - ay) / 0.0003)
        if miss > worst:
            worst, at = miss, k + 1
    return worst, at


def pieces(L):
    import pipe_impedance as PI
    import fluepipe_sim as F
    import reedpipe_sim as R
    print("Z(f)")
    f = np.linspace(30, 9000, 4001)
    for secs, end, name in (([PI.cylinder(2.3, 0.074)], ("open",), "open cylinder"),
                            ([PI.cylinder(1.1, 0.05, wood=True)], ("closed",), "stopped wood"),
                            ([PI.cylinder(0.9, 0.04)], ("chimney", 0.3, 0.012), "chimney"),
                            ([PI.cone(1.5, 0.004, 0.06)], ("open",), "cone"),
                            ([PI.cone(1.2, 0.03, 0.038)], ("open",), "inverted cone"),
                            ([PI.cylinder(0.6, 0.02), PI.hole(0.0025, 0.002), PI.cylinder(0.75, 0.02)], ("open",),
                             "vented (harmonic)")):
        z = PI.input_impedance(f, secs, end)
        flat = PI._flat(secs)
        s = np.array([[L_, a, -1.0 if k_ == "hole" else loss] for k_, L_, a, loss in flat], float).ravel()
        out = np.zeros(2 * len(f))
        e = {"open": 0, "closed": 1, "chimney": 2}[end[0]]
        L.nv_ps_impedance(ptr(f), len(f), ptr(s), len(flat), e, end[1] if len(end) > 1 else 0.0,
                          end[2] if len(end) > 2 else 0.0, ptr(out))
        zc = out[0::2] + 1j * out[1::2]
        rel = float(np.max(np.abs(zc - z) / np.abs(z)))
        want(rel < 1e-9, "%s: largest relative miss %.1e" % (name, rel))
    print("a flue's steady tone (harmonic balance, a cold start)")
    forms = {"principal harmonic": dict(F.STOPS["principal"], harmonic_from=200.0),
             "waldflute harmonic": dict(F.STOPS["waldflute"], harmonic_from=200.0),
             "waldflute two mouths": dict(F.STOPS["waldflute"], mouths=2),
             "dolce inverted": dict(F.STOPS["principal"], end="conical", taper=1.26)}
    cases = (("principal", 60), ("principal", 48), ("principal", 36), ("gedakt", 48), ("gedakt", 60),
             ("rohrflute", 72), ("waldflute", 60), ("principal harmonic", 72), ("waldflute harmonic", 60),
             ("waldflute two mouths", 60), ("dolce inverted", 60))
    if F.JET_MODEL == "carried":
        # THE CARRIED JET (FLUE_JET=carried): the French organ's pipes (Dom Bédos' lines, windways, chimneys,
        # wooden basses) and Audsley's with the voicer's parts -- nicks, a bridge, a thick lip, ears, a taper
        forms = dict(F.bedos_stops())
        forms.update({"principal nicked": dict(F.STOPS["principal"], nicks=1.0),
                      "gamba bridged": dict(F.STOPS["gamba"], nicks=1.0, morph=False),
                      "gedakt thick lip": dict(F.STOPS["gedakt"], lip=0.3),
                      "principal eared": dict(F.STOPS["principal"], ears=0.8, beard=0.4)})
        cases = (("principal", 60), ("principal", 36), ("principal", 96), ("gedakt", 60), ("rohrflute", 72),
                 ("dolce inverted", 60), ("principal nicked", 48), ("gamba bridged", 48), ("gedakt thick lip", 60),
                 ("principal eared", 60), ("sg_go_montre8", 60), ("sg_go_montre8", 36), ("sg_go_bourdon8", 38),
                 ("sg_go_bourdon8", 60), ("sg_go_quarte2", 84), ("sg_go_grandcornetvbourdon", 72),
                 ("sg_pos_larigot113", 72), ("sg_ped_flute8", 36))
        forms["dolce inverted"] = dict(F.STOPS["principal"], end="conical", taper=1.26)
    for stop, key in cases:
        f0 = 440.0 * 2 ** ((key - 69) / 12)
        t = time.time()
        fr, db, lvl, info = F.steady(forms.get(stop, stop), f0)
        tp = time.time() - t
        o = {k: np.zeros(n) for k, n in (("fr", 1), ("cost", 1), ("lvl", 1), ("db", 32), ("sol", 64), ("L", 1))}
        t = time.time()
        L.nv_ps_flue_steady(flue_of(forms.get(stop) or F.STOPS[stop]), f0, 0.0, None, *(ptr(o[k]) for k in ("fr", "cost", "lvl", "db",
                                                                                          "sol", "L")))
        tc = time.time() - t
        miss, at = db_close(o["db"], db)
        want(abs(o["fr"][0] / fr - 1) < 1e-4 and miss <= 1 and abs(o["lvl"][0] - lvl) < 0.3,
             "%s key %d: %.2f Hz (py %.2f), level %.2f (py %.2f), worst h%d at %.2f of its tolerance; "
             "cost %.1e (py %.1e); %.2f s (py %.1f)" % (stop, key, o["fr"][0], fr, o["lvl"][0], lvl, at, miss,
                                                         o["cost"][0], info["cost"], tc, tp))
    if F.JET_MODEL == "carried":
        return          # (FLUE_JET=carried: the flue pieces only -- carried_pieces)
    print("a reed's tuned tone (the tongue in time)")
    for stop, key in (("trumpet", 48), ("cromorne", 60), ("oboe", 72), ("voxhumana", 60)):
        f0 = 440.0 * 2 ** ((key - 69) / 12)
        t = time.time()
        fr, db, lvl, info = R.tuned_tone(stop, f0, secs=0.8)
        tp = time.time() - t
        o = {k: np.zeros(n) for k, n in (("fr", 1), ("db", 32), ("lvl", 1), ("cl", 1))}
        t = time.time()
        L.nv_ps_reed_tone(reed_of(R.STOPS[stop]), f0, 0.8, ptr(o["fr"]), ptr(o["db"]), ptr(o["lvl"]), ptr(o["cl"]))
        tc = time.time() - t
        miss, at = db_close(o["db"], db)
        want(abs(o["fr"][0] / fr - 1) < 1e-6 and miss <= 1 and abs(o["lvl"][0] - lvl) < 0.3,
             "%s key %d: %.2f Hz (py %.2f), level %.2f (py %.2f), shut %.0f%% (py %.0f%%), worst h%d at %.2f; "
             "%.2f s (py %.1f)" % (stop, key, o["fr"][0], fr, o["lvl"][0], lvl, 100 * o["cl"][0],
                                   100 * info["closed"], at, miss, tc, tp))


def bake(L, want_classes):
    import fluepipe_sim as F
    import reedpipe_sim as R
    import organ_specs as OS
    import organ_bake as OB
    import tonelib as T
    spec = OS.current()
    bare = json.load(open(os.path.join(HERE, spec["bare"])))
    cache = json.load(open(OB.CACHE)) if os.path.exists(OB.CACHE) else {}
    host = getattr(T, spec["host"])
    P = getattr(T, spec["reference_class"])
    ref = flue_of(F.STOPS[spec["classes"][spec["reference_class"]][0]])
    unit = None
    for name in want_classes:
        stop, rank, speech, _lvl = spec["classes"][name]
        cls = getattr(T, name)
        ratio = OB.rank_ratio(rank)
        # the bake's own anchors (the bare tables'; organ_levels added more to tonelib's since)
        anchors = np.array([a for a, _ in bare[name]], float)
        out = Baked()
        if stop.startswith("reed:"):
            L.nv_ps_bake_reed(reed_of(R.STOPS[stop[5:]]), ratio, ptr(anchors), len(anchors), ctypes.byref(out),
                              None, None, None)
        else:
            sp = 2 if speech == "modes" else 1 if speech is True else 0
            L.nv_ps_bake_flue(flue_of(F.STOPS[stop]), ratio, ptr(anchors), len(anchors), sp, ctypes.byref(ref),
                              P.speech_cycles, P.speech_harmonic_exp, ctypes.byref(out), None, None, None)
        print("%s (%s, %s): %.1f s" % (name, stop, rank, out.seconds), flush=True)
        want(out.ok == 1, "  it sounds")
        if not out.ok:
            continue
        for i, (a, g) in enumerate(bare[name]):
            mine = [20 * math.log10(max(x, 1e-9)) for x in out.pts_g[i]]
            theirs = [20 * math.log10(max(x, 1e-9)) for x in g]
            miss, at = db_close(mine, theirs)
            want(miss <= 1, "  table at %.1f Hz: worst h%d at %.2f of its tolerance (%.1f dB, bake's %.1f)"
                 % (a, at, miss, mine[at - 1] if at else 0, theirs[at - 1] if at else 0))
        if speech is True:
            # the onset's speech against the Python bake's own result for today's simulator: the
            # cache's entry under its exact key (organ_bake.simulate's), else a fresh run (minutes)
            k = OB._key(F, stop) + name + "|onset%d|%s|%s|%g" % (F.ONSET_STEPS_PER_PERIOD, F.ONSET_LOSS, F.ONSET_PULSE,
                                                               OB.SETTLED_WOBBLE)
            py = cache.get(k)
            if py is None:
                import tempfile
                keep = OB.CACHE
                OB.CACHE = os.path.join(tempfile.gettempdir(), "pipesim_fresh_%d.json" % os.getpid())
                try:
                    py = OB.simulate(name, {})
                finally:
                    if os.path.exists(OB.CACHE):
                        os.remove(OB.CACHE)
                    OB.CACHE = keep
            # key by key: a key whose onset is a race can flip the median of six (5 of 6 must agree)
            mine = list(out.cyc_all[:out.n_cyc])
            theirs = py["cycles_all"]
            agree = sum(1 for a, b in zip(mine, theirs) if abs(a - b) <= max(0.5, 0.05 * abs(b)))
            want(len(mine) == len(theirs) and agree >= len(theirs) - 1,
                 "  speech key by key %s cycles (Python %s): %d of %d agree; medians %.2f, exp %.3f (Python %.2f, %.3f)"
                 % ([round(x, 1) for x in mine], [round(x, 1) for x in theirs], agree, len(theirs), out.cycles,
                    out.exp, py["cycles"], py["exp"]))
        elif speech:
            want(abs(out.cycles / cls.speech_cycles - 1) < 0.05 and abs(out.exp - cls.speech_harmonic_exp) < 0.05,
                 "  speech %.2f cycles, exp %.3f (tonelib %.2f, %.3f)" % (out.cycles, out.exp, cls.speech_cycles,
                                                                         cls.speech_harmonic_exp))
        if hasattr(cls, "wind_pitch_exp") and "wind_pitch_exp" in cls.__dict__:
            if name == spec["reference_class"]:
                unit = out.draw_at_unit
            du = out.draw_at_unit / unit if unit else float("nan")
            want(abs(out.wind_a - cls.wind_pitch_exp) < max(0.002, 0.02 * abs(cls.wind_pitch_exp))
                 and abs(out.wind_b / cls.wind_level_exp - 1) < 0.02
                 and (unit is None or abs(du / cls.wind_draw_units - 1) < 0.02)
                 and abs(out.draw_exp - cls.wind_draw_exp) < 0.02,
                 "  wind: pitch exp %.5f, level exp %.4f, draw %.4g units, exp %.4f (tonelib %.5f, %.4f, %.4g, %.4f)"
                 % (out.wind_a, out.wind_b, du, out.draw_exp, cls.wind_pitch_exp, cls.wind_level_exp,
                    cls.wind_draw_units, cls.wind_draw_exp))
        lkey = "K|" + OB._key(F, stop) + name + json.dumps([24, 36, 48, 60, 72, 84, 96])     # (today's simulator's entry)
        if lkey in cache:
            py = {float(a): b for a, b in cache[lkey].items()}
            worst = max(abs(out.lvl_db[i] - py[min(py, key=lambda f: abs(f - out.lvl_hz[i]))]) for i in range(out.n_lvl))
            want(worst < 0.3, "  levels C1..C7: worst miss %.2f dB against organ_levels' cache" % worst)


def main(argv):
    lib = next((a.split("=", 1)[1] for a in argv if a.startswith("--lib=")), None)
    if lib is None:
        import native as N
        lib = N.lib()._name
    L = load(lib)
    rest = [a for a in argv[1:] if not a.startswith("--")]
    only = [a for a in ("--layers", "--construct", "--pieces", "--bake") if a in argv]
    if "--layers" in argv or not only:
        layers(L)
    if "--construct" in argv or not only:
        construct(L)
        construct_rank(L)
        construct_level(L)
        construct_balance(L)
    if "--pieces" in argv or not only:
        pieces(L)
    if "--bake" in argv:
        import organ_specs as OS
        bake(L, rest or list(OS.current()["classes"]))
    print("pipesim: %d wrong" % len(BAD))
    return 1 if BAD else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
