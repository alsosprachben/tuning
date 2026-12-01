#!/usr/bin/env python3
"""THE FLUTES' TONE-HOLE LATTICE (tonelib.OpenPipeProperties and its alto and
bass), FITTED: the Boehm flute's cutoff HELD at UNSW's measured value
(newt.phys.unsw.edu.au/jw/fluteacoustics.html and cutoff.html: "The cut-off
frequency for the Boehm flute is a little above 2 kHz": 2050 Hz), the alto
flute's and the bass flute's not published -- the concert flute's scaled by
their size (the alto in G, a fourth down: x0.75; the bass an octave: x0.5),
as the bass clarinet's was. Fitted around them, as examples/woodwind_fit.py
did for the reeds: on Iowa's concert flute (Flute.nonvib.mf, B3-C7) the
jet's slope and its change up the compass, the lattice's knee and the
inside's fall, the mouth's own top (bore_corner_hz); on the alto and bass
(AltoFlute.mf, BassFlute.mf) only their size -- their own top and their low
cutoff (bell) -- as their narrow fits were. The Philharmonia's flute
(mezzo-forte, every note) held out, scored after.

    python3 examples/flute_lattice_fit.py [--fit]
"""
import glob
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "examples")]

REFS = os.path.expanduser("~/Documents/refs")
BOEHM = 2050.0
# THE LATTICE HELD PHYSICAL (as the clarinets'): free, the fit ran the mouth's
# top down to its bound and dropped the fall -- a plain lowpass doing the
# lattice's work. At least a moderate knee, 12 dB an octave inside above the
# cutoff, and the mouth's top over 4 kHz (scaled by size on the alto and bass)
MIN = (4.0, 12.0, 4000.0)
SIZE = {"flute": 1.0, "alto": 0.75, "bass": 0.5}
RUNS = {"flute": sorted(glob.glob(os.path.join(REFS, "flute_dyn", "Flute.nonvib.mf.*.aiff"))),
        "alto": sorted(glob.glob(os.path.join(REFS, "flute_dyn", "AltoFlute.mf.*.aiff"))),
        "bass": sorted(glob.glob(os.path.join(REFS, "flute_dyn", "BassFlute.mf.*.aiff")))}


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
    return ((40, BOEHM * SIZE[name]), (100, BOEHM * SIZE[name]))     # (flat: one figure published)


def flute(base, x):
    td, od, sharp, fall, corner = x
    return type(base.__name__ + "Lat", (base,), dict(
        lattice_table=table("flute"), tonal_dampening=float(td), octave_dampening=float(od),
        lattice_sharp=float(sharp), lattice_fall_db=float(fall), bore_corner_hz=float(corner)))


def sized(base, shared, name, y):
    corner, bell = y
    a = {k: getattr(shared, k) for k in ("tonal_dampening", "octave_dampening", "lattice_sharp", "lattice_fall_db")}
    a.update(lattice_table=table(name), bore_corner_hz=float(corner), bell_cutoff_hz=float(bell))
    return type(base.__name__ + "Lat", (base,), a)


def resid_of(make, data):
    import woodwind_fit as W

    def resid(x):
        c = make(x)
        r = []
        for m, lad in data.items():
            md = W.model_ladder(c, m)
            ok = np.isfinite(lad) & (lad > -60.0)
            ok[0] = False
            r.extend(((md[ok] - lad[ok]) / np.sqrt(max(1, ok.sum()))).tolist())
        return np.array(r)
    return resid


def main(argv):
    import tonelib as T
    import woodwind_fit as W
    import lattice_family_fit as L
    from scipy.optimize import least_squares
    C = {"flute": T.OpenPipeProperties, "alto": T.AltoFluteProperties, "bass": T.BassFluteProperties}
    data = {n: measure(n) for n in C}
    ph = L.measure("flute", "flute", "mezzo-forte")
    ph = {m: v for m, v in ph.items() if m >= 59}      # (the concert flute's own: B3 up)
    for n, d in data.items():
        print("%s: %d notes, MIDI %d-%d; as it is %.2f dB RMS" % (n, len(d), min(d), max(d), W.score(C[n], d)[0]))
    print("the Philharmonia's flute: %d notes; as it is %.2f dB RMS" % (len(ph), W.score(C["flute"], ph)[0]))
    if "--fit" not in argv:
        return 0
    b = C["flute"]
    x0 = [b.tonal_dampening, b.octave_dampening, max(4.0, MIN[0]), max(12.0, MIN[1]), max(b.bore_corner_hz, MIN[2], 4000.0)]
    g = least_squares(resid_of(lambda x: flute(b, x), data["flute"]), x0,
                      bounds=([-1, -1, MIN[0], MIN[1], MIN[2]], [4, 2, 12, 40, 20000]), diff_step=1e-3, max_nfev=400)
    fl = flute(b, g.x)
    print("flute fitted: tonal %.4f octave %.4f knee %.4f fall %.4f corner %.1f" % tuple(g.x))
    print("  flute %.2f dB RMS; the Philharmonia's, held out, %.2f" % (W.score(fl, data["flute"])[0], W.score(fl, ph)[0]))
    for n in ("alto", "bass"):
        c = C[n]
        print("  %s on the flute's lattice, as it is sized: %.2f" % (n, W.score(sized(c, fl, n, [c.bore_corner_hz, c.bell_cutoff_hz]), data[n])[0]))
        h = least_squares(resid_of(lambda y: sized(c, fl, n, y), data[n]), [max(c.bore_corner_hz, 3000.0), c.bell_cutoff_hz],
                          bounds=([MIN[2] * SIZE[n], 50], [20000, 600]), diff_step=1e-3, max_nfev=200)
        print("  %s sized: corner %.1f bell %.1f, %.2f dB RMS (cutoff %.0f Hz)" % (
            n, h.x[0], h.x[1], W.score(sized(c, fl, n, h.x), data[n])[0], BOEHM * SIZE[n]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
