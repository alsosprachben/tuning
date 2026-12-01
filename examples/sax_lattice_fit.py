#!/usr/bin/env python3
"""THE SAXOPHONES' TONE-HOLE LATTICE (tonelib.SopranoSaxProperties ...), FITTED:
each saxophone its own cutoff -- UNSW's measured soprano (~1.2-1.3 kHz) and
tenor (~800 Hz) (newt.phys.unsw.edu.au/jw/saxacoustics.html: "The cutoff
frequency is about 800 Hz for the tenor and 1300 Hz for the soprano"; their
soprano C4 page "about 1.2 kHz"), the alto and baritone between on the same
curve (an octave from soprano to tenor x0.64: the alto a fifth below the
soprano, the baritone an octave below the alto) -- HELD; what the family
shares fitted around them, on Iowa's soprano and alto mf runs together, each
note through its own instrument's cutoff: the reed's slope and its change up
the compass, the lattice's knee and the inside's fall above it. The
saxophone's formants, its dip and its mouthpiece stay as they were (Ben
approved them). The Philharmonia's saxophone (an alto: it plays from Eb3)
held out, scored after.

    python3 examples/sax_lattice_fit.py [--fit]
"""
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "examples")]

REFS = os.path.expanduser("~/Documents/refs")
SOP, TEN = 1250.0, 800.0                       # (UNSW: soprano between its two figures; tenor)
RATIO = TEN / SOP                              # (an octave down: the curve's ratio)
CUTOFF = {"soprano": SOP, "alto": SOP * RATIO ** (7.0 / 12.0), "tenor": TEN, "baritone": TEN * RATIO ** (7.0 / 12.0)}
RUNS = {"soprano": [os.path.join(REFS, "sax_dyn", "SopSax.NoVib.mf.%s.aiff" % r) for r in ("Ab3B3", "C4B4", "C5B5", "C6Eb6")],
        "alto": [os.path.join(REFS, "sax_dyn", "AltoSax.NoVib.mf.%s.aiff" % r) for r in ("Db3B3", "C4B4", "C5Ab5")]}


def measure(name):
    import bsclar_fit as B
    import reed_effort_fit as R          # (its ladder installed on B)

    def lowest_of(path):
        m = re.search(r"[._]([A-G]b?)(\d)(?:[A-G]b?\d)?\.aiff$", path)
        return 12 * (int(m.group(2)) + 1) + B.NAMES[m.group(1)]
    B.lowest_of = lowest_of
    out = {}
    for p in RUNS[name]:
        for m, q in B.measure(p).items():
            if m not in out or q["level"] > out[m]["level"]:
                out[m] = q
    return {m: q["ladder"] for m, q in out.items()}


def table(name):
    return ((40, CUTOFF[name]), (100, CUTOFF[name]))      # (flat: no note-by-note curve published)


def variant(base, name, x):
    td, od, sharp, fall, corner = x
    return type(base.__name__ + "Lat", (base,), dict(
        lattice_table=table(name), tonal_dampening=float(td), octave_dampening=float(od), lattice_sharp=float(sharp),
        lattice_fall_db=float(fall), bore_corner_hz=float(corner)))


def main(argv):
    import tonelib as T
    import woodwind_fit as W
    from scipy.optimize import least_squares
    base = T.SaxophoneProperties
    data = {n: measure(n) for n in ("soprano", "alto")}
    for n, d in data.items():
        print("%s: %d notes, MIDI %d-%d; as it is %.2f dB RMS" % (n, len(d), min(d), max(d), W.score(base, d)[0]))
    if "--fit" not in argv:
        return 0

    def resid(x):
        r = []
        for n, d in data.items():
            c = variant(base, n, x)
            for m, lad in d.items():
                md = W.model_ladder(c, m)
                ok = np.isfinite(lad) & (lad > -60.0)
                ok[0] = False
                r.extend(((md[ok] - lad[ok]) / np.sqrt(max(1, ok.sum()))).tolist())
        return np.array(r)
    x0 = [base.tonal_dampening, base.octave_dampening, 4.0, 10.0, base.bore_corner_hz]
    g = least_squares(resid, x0, bounds=([-1, -1, 1, 0, 2000], [4, 2, 12, 40, 20000]), diff_step=1e-3, max_nfev=400)
    print("fitted: tonal %.4f octave %.4f knee %.4f fall %.4f corner %.1f" % tuple(g.x))
    for n, d in data.items():
        print("  %s: %.2f dB RMS (cutoff %.0f Hz)" % (n, W.score(variant(base, n, g.x), d)[0], CUTOFF[n]))
    import lattice_family_fit as L
    ph = L.measure("saxophone", "saxophone", "mezzo-forte")
    print("held out, the Philharmonia's alto: as it is %.2f, with the lattice %.2f dB RMS (%d notes)" % (
        W.score(base, ph)[0], W.score(variant(base, "alto", g.x), ph)[0], len(ph)))
    print("cutoffs:", {k: round(v) for k, v in CUTOFF.items()})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
