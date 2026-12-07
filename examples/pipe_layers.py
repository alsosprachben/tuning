#!/usr/bin/env python3
"""A STOP IN ITS LAYERS (the ORGAN BUILDER, Ben 2026-12-04: "a pipe builder, then form
a pipe into a rank, then assign ranks to stops in an organ"): the simulators'
flat stop (fluepipe_sim.STOPS, reedpipe_sim.STOPS -- their compiled input) split
by who decides each figure:

  pipe   the voicer's one pipe, drawn at a pitch of its own (at_hz, sounding):
         its form, its dimensions THERE (a flue's diameter d; a reed's
         resonator radii a_top / a_in / a_cyl), its mouth, cut-up, windway,
         the jet's figures; a reed's resonator length and its tongue. As
         Audsley gives a stop: its CC pipe.
  rank   that pipe carried over the compass: the scale's halving (semitones),
         where a harmonic length or a second mouth starts (sounding Hz), the
         voicer's treble cut-up rule (voice_lower).
  chest  the wind it stands on: pressure (Pa). A division's, not the pipe's --
         but the pipe's physics speaks at it, so a pipe is heard at its chest's.

compose(layers) gives the flat stop the simulators read; split(flat) the layers,
the pipe drawn at the simulators' own C (REF_HZ) so that compose(split(s)) is s,
figure for figure (--check: every built-in stop). A pipe drawn elsewhere is
carried to REF_HZ by its rank's halving: d_c = d / 0.5 ** (semis / halve).

The rank's pitch, compass and regulation, and the stop's ranks, are the organ's
description (tonelib's rank tuples; a user's organ file), not the simulators'.

    python3 examples/pipe_layers.py --check
"""
import math
import os
import sys

REF_HZ = 65.406              # the simulators' C: d_c, a_*_c are the pipe's there

# each flat field's layer (and its name there); a field not listed is refused
FLUE = {
    "pipe": ("end", "chimney", "taper", "wood", "mouth", "mouths", "cutup", "flue", "offset", "sat", "vent",
             "morph", "bridge", "nicks", "lip", "ears", "beard", "ising", "roll", "windway_min", "jet_phase",
             # (the pipe's own jet model, "carried" -- fluepipe_sim.JET_MODEL as it was built with; none: verge.
             #  organ_construct writes it; the simulators read their global)
             "jet"),
    # (d_line, d_min, windway_max, chimney_from: a Dom Bédos stop's -- its scale a straight line between the
    #  pipes he gives, its windways by the pipe's size, its chimneys' first pipe)
    "rank": ("halve", "harmonic_from", "mouths_from", "voice_lower", "d_line", "d_min", "windway_max", "chimney_from"),
    "chest": ("pressure",),
}
FLUE_DIMS = {"d_c": "d"}
REED = {
    "pipe": ("form", "length", "tune_to", "untuned", "curve", "st_hilaire", "tongue_tune", "tongue_scale",
             "tune_tongue", "beat"),
    "rank": ("halve", "harmonic_from"),
    "chest": ("pressure",),
}
REED_DIMS = {"a_top_c": "a_top", "a_in_c": "a_in", "a_cyl_c": "a_cyl"}
# the rank's place in the organ, not the simulators' (organ_construct's step 2): its pitch
# over the unison (ratio), a celeste's detuning, its compass (written keys), how its
# speech is found
RANK_PLACE = ("ratio", "detune_cents", "compass", "speech")


def _schema(kind):
    if kind == "flue":
        return FLUE, FLUE_DIMS
    if kind == "reed":
        return REED, REED_DIMS
    raise ValueError("a pipe is 'flue' or 'reed', not %r" % (kind,))


def _carry(at_hz, halve):
    """The factor from a dimension at at_hz to the same pipe's at REF_HZ."""
    if at_hz == REF_HZ:
        return 1.0                      # (exactly: the built-in stops' round trip)
    semis = 12 * math.log2(at_hz / REF_HZ)
    return 1.0 / 0.5 ** (semis / halve)


def line_d(pts, f0):
    """A straight-line scale's diameter at f0 (fluepipe_sim.geometry's law: linear in the pipe's length between
    the pipes given, the line carried on past them; no floor)."""
    i = next((j for j in range(len(pts) - 1) if f0 <= pts[j + 1][1]), len(pts) - 2)
    (da, fa), (db, fb) = pts[i], pts[i + 1]
    return db + (da - db) * (1.0 / f0 - 1.0 / fb) / (1.0 / fa - 1.0 / fb)


def split(flat, kind):
    """The layers of a flat stop: {"kind", "pipe", "rank", "chest"}."""
    lay, dims = _schema(kind)
    out = {"kind": kind, "pipe": {"at_hz": REF_HZ}, "rank": {}, "chest": {}}
    where = {f: L for L, fs in lay.items() for f in fs}
    for k, v in flat.items():
        if k in dims:
            out["pipe"][dims[k]] = v
        elif k in where:
            out[where[k]][k] = v
        else:
            raise KeyError("%s stop field %r has no layer (pipe_layers.%s)" % (kind, k, kind.upper()))
    if kind == "flue" and "d_line" in flat and "d" not in out["pipe"]:
        # A STRAIGHT-LINE SCALE's PIPE HAS ITS DIAMETER TOO (Ben 2026-12-07: "Why doesn't a french pipe have a
        # diameter?"): the line's at the pipe's pitch. The rank's line is then the SHAPE of the scale; a pipe
        # made wider or narrower carries the whole line with it (compose)
        out["pipe"]["d"] = line_d(flat["d_line"], REF_HZ)
    return out


def compose(layers):
    """The flat stop the simulators read, from its layers."""
    kind = layers["kind"]
    lay, dims = _schema(kind)
    flat = {}
    pipe = dict(layers.get("pipe", {}))
    at_hz = pipe.pop("at_hz", REF_HZ)
    rank = layers.get("rank", {})
    line = rank.get("d_line") if kind == "flue" else None
    lk = 1.0
    if line:
        # (a straight-line scale: the pipe's diameter against the line's at its pitch scales the line -- exactly
        #  1 for the pipe as it was split; a pipe with none, a description from before, leaves the line as it is)
        d = pipe.pop("d", None)
        lk = d / line_d(line, at_hz) if d else 1.0
    k = _carry(at_hz, rank["halve"]) if any(n in pipe for n in dims.values()) else 1.0
    back = {v: f for f, v in dims.items()}
    for L in ("pipe", "rank", "chest"):
        src = pipe if L == "pipe" else layers.get(L, {})
        for f, v in src.items():
            if L == "pipe" and f in back:
                flat[back[f]] = v * k if k != 1.0 else v
            elif L == "rank" and f in RANK_PLACE:
                continue                        # (the organ's, organ_construct.rank_plan's)
            elif L == "rank" and lk != 1.0 and f == "d_line":
                flat[f] = tuple((dd * lk, hz) for dd, hz in v)
            elif L == "rank" and lk != 1.0 and f == "d_min":
                flat[f] = v * lk
            elif f in lay[L]:
                flat[f] = v
            else:
                raise KeyError("%s %s field %r unknown (pipe_layers.%s)" % (kind, L, f, kind.upper()))
    return flat


def library():
    """Every built-in stop in its layers: {name: layers}."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import fluepipe_sim as F
    import reedpipe_sim as R
    out = {}
    for name, s in F.STOPS.items():
        out[name] = split(s, "flue")
    for name, s in R.STOPS.items():
        out[name] = split(s, "reed")
    return out


def check():
    """compose(split(s)) == s for every built-in stop, and a pipe drawn at another
    pitch carried back to the same d_c (to the last bits of rounding)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import fluepipe_sim as F
    import reedpipe_sim as R
    wrong = 0
    for kind, stops in (("flue", F.STOPS), ("reed", R.STOPS)):
        bad = 0
        for name, s in stops.items():
            back = compose(split(s, kind))
            same = back == s and all(type(back[k]) is type(s[k]) for k in s)
            bad += not same
            if not same:
                print("  WRONG %s %s: %r != %r" % (kind, name, back, s))
        wrong += bad
        print("  %s %d %s stops: compose(split(s)) is s" % ("ok   " if not bad else "WRONG", len(stops), kind))
    # a pipe drawn at its own CC (Audsley's way): the principal's d at 130.8 Hz
    s = F.STOPS["principal"]
    lay = split(s, "flue")
    f = 2 * REF_HZ
    lay["pipe"]["d"] = s["d_c"] * 0.5 ** (12 / s["halve"])
    lay["pipe"]["at_hz"] = f
    d_c = compose(lay)["d_c"]
    rel = abs(d_c / s["d_c"] - 1)
    ok = rel < 1e-14
    wrong += not ok
    print("  %s principal drawn at %.1f Hz: d_c %.10g (%.1e off)" % ("ok   " if ok else "WRONG", f, d_c, rel))
    print("pipe_layers: %d wrong" % wrong)
    return wrong


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(1 if check() else 0)
    import json
    print(json.dumps(library(), indent=1))
