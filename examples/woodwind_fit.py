#!/usr/bin/env python3
"""THE WOODWINDS' TONE-HOLE LATTICE, FITTED (tonelib.SynthProperties.lattice_*):
the oboe (and so the English horn), the bassoon and the Bb clarinet against the
University of Iowa's mf runs, the lattice's cutoff HELD at Benade's measured
values (Fundamentals of Musical Acoustics, figs. 22.7-22.9) and the rest fitted
around it -- the reed's source slope and its change up the compass, the knee's
sharpness, the inside's fall above the cutoff (unpublished: fitted), the mouth's
own top (bore_corner_hz) and on the clarinet its even-harmonic law.

THE MEASURE (sources.md, "Harmonic levels"): each note of a run found by its
level, the middle of it (a quarter second off each end), h1-h12 by the peak
within +-0.3 of each harmonic, dB re h1 (bsclar_fit.ladder's, Nyquist-limited);
the model's the same ladder from the class itself (harmonic_volume -- the
instrument's output, before the room). The objective: the RMS of those dB over
every measured harmonic of every note, each note weighed alike; printed against
the same measure of the class as it stands, so old and new are like for like.

    python3 examples/woodwind_fit.py [oboe|bassoon|clarinet ...] [--fit]

Without --fit: the classes as they are scored. With --fit: the lattice fitted
and its numbers printed for tonelib (nothing is written).
"""
import glob
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "examples")]

REFS = os.path.expanduser("~/Documents/refs")

# BENADE'S CUTOFFS (figs. 22.7-22.9, read by eye: +-50 Hz, the bassoon's +-10):
# (MIDI key, f_c Hz), linear in the key, held past the ends
LATTICE = {
    # conservatory oboe (Gordet): ~1400-1500 flat, 1900 from C5
    "oboe": ((58, 1450.0), (71, 1450.0), (72, 1900.0)),
    # Heckel bassoon: 470-520 at F2-G2, ~375-400 from A2 to F3
    "bassoon": ((41, 500.0), (43, 480.0), (45, 390.0), (53, 380.0)),
    # Boehm Bb clarinet: ~1150-1200 at E3-F3, ~1450-1550 at G3-A3, ~1550-1650 C4-G4
    # (written pitch; concert a tone lower: E3 written = D3 concert, MIDI 50)
    "clarinet": ((50, 1170.0), (53, 1500.0), (58, 1600.0), (65, 1600.0)),
    # the bass clarinet: NOT PUBLISHED -- the Bb's curve an octave down, its
    # cutoff halved (a tube twice the size: f_c goes as the holes' and bore's
    # scale), an assumption
    "bassclarinet": ((38, 585.0), (41, 750.0), (46, 800.0), (53, 800.0)),
}
# THE KNEE AND THE FALL HELD PHYSICAL on the clarinets (their fit, free, went
# soft and flat -- the lattice gone, the source's slope doing it): at least a
# moderate knee and the 12 dB an octave the oboe and bassoon chose freely
MINIMA = {"clarinet": (4.0, 12.0), "bassclarinet": (4.0, 12.0)}

RUNS = {
    "oboe": [os.path.join(REFS, "reed_dyn", "Oboe.mf.%s.aiff" % r) for r in ("Bb3B3", "C4B4", "C5B5", "C6Ab6")],
    "bassoon": [os.path.join(REFS, "reed_dyn", "Bassoon.mf.%s.aiff" % r) for r in ("Bb1B1", "C2B2", "C3B3", "C4B4", "C5D5")],
    "clarinet": [os.path.join(REFS, "clar_bb_%s.aiff" % r) for r in ("D3B3", "C4B4", "C5B5", "C6B6")],
    "bassclarinet": [os.path.join(REFS, "clar_bs_%s.aiff" % r) for r in ("Db2Bb2", "B2Bb3", "B3Bb4", "B4Bb5")],
}


def classes():
    import tonelib as T
    return {"oboe": T.OboeProperties, "bassoon": T.BassoonProperties, "clarinet": T.ClarinetProperties,
            "bassclarinet": T.BassClarinetProperties}


def measure(name):
    """{midi: ladder} for the instrument's runs (the loudest take of a note)"""
    import bsclar_fit as B
    import re
    import reed_effort_fit as R          # (its Nyquist-limited ladder installed on B)

    def lowest_of(path):                 # (a run's lowest note: "Oboe.mf.C4B4.aiff", "clar_bb_D3B3.aiff")
        m = re.search(r"[._]([A-G]b?)(\d)(?:[A-G]b?\d)?\.aiff$", path)
        return 12 * (int(m.group(2)) + 1) + B.NAMES[m.group(1)]
    B.lowest_of = lowest_of
    out = {}
    for p in RUNS[name]:
        if not os.path.exists(p):
            print("  (missing %s)" % p)
            continue
        got = B.measure(p)
        for m, q in got.items():
            if m not in out or q["level"] > out[m]["level"]:
                out[m] = q
    return {m: q["ladder"] for m, q in out.items()}


def model_ladder(cls, midi):
    f = 440.0 * 2.0 ** ((midi - 69) / 12.0)
    p = cls(f)
    v = np.array([p.harmonic_volume(h) for h in range(1, 13)], float)
    v = np.maximum(np.abs(v), 1e-12)
    db = 20 * np.log10(v)
    return db - db[0]


def score(cls, data, floor=-60.0):
    """RMS dB over every measured harmonic (h2-h12, above floor dB re h1) of every note"""
    err = []
    for m, lad in data.items():
        md = model_ladder(cls, m)
        ok = np.isfinite(lad) & (lad > floor)
        ok[0] = False
        err.append(np.sqrt(np.mean((md[ok] - lad[ok]) ** 2)) if ok.any() else np.nan)
    err = np.array(err)
    return float(np.sqrt(np.nanmean(err ** 2))), err


def variant(base, name, x):
    """base with the lattice and the fitted numbers x"""
    td, od, sharp, fall, corner = x[:5]
    a = dict(lattice_table=LATTICE[name], tonal_dampening=float(td), octave_dampening=float(od),
             lattice_sharp=float(sharp), lattice_fall_db=float(fall), bore_corner_hz=float(corner),
             bore_order=2.0)
    if name in ("oboe", "bassoon"):
        a["formants"] = ()                # (the lattice's peak is what the formant stood for)
        a["antiformants"] = ()
        a["formant_floor"] = 1.0
    if name in ("clarinet", "bassclarinet"):
        a["lattice_even_flat"] = True
        a["even_harmonic_db"] = float(x[5])
        a["even_harmonic_db_per_octave"] = float(x[6])
    return type(base.__name__ + "Lattice", (base,), a)


def fit(name, base, data):
    from scipy.optimize import least_squares
    x0 = [base.tonal_dampening, base.octave_dampening, 4.0, 12.0, 8000.0]
    smin, fmin = MINIMA.get(name, (1.0, 0.0))
    x0[2], x0[3] = max(x0[2], smin), max(x0[3], fmin)
    lo = [-1.0, -1.0, smin, fmin, 2000.0]
    hi = [4.0, 2.0, 12.0, 40.0, 20000.0]
    if name in ("clarinet", "bassclarinet"):
        x0 += [base.even_harmonic_db, base.even_harmonic_db_per_octave]
        lo += [-30.0, -5.0]
        hi += [10.0, 15.0]

    def resid(x):
        c = variant(base, name, x)
        r = []
        for m, lad in data.items():
            md = model_ladder(c, m)
            ok = np.isfinite(lad) & (lad > -60.0)
            ok[0] = False
            # each note weighed alike: its residuals over sqrt(count)
            r.extend(((md[ok] - lad[ok]) / np.sqrt(max(1, ok.sum()))).tolist())
        return np.array(r)
    got = least_squares(resid, x0, bounds=(lo, hi), diff_step=1e-3, max_nfev=400)
    return got.x


def main(argv):
    names = [a for a in argv[1:] if not a.startswith("--")] or ["oboe", "bassoon", "clarinet", "bassclarinet"]
    do_fit = "--fit" in argv
    C = classes()
    for name in names:
        data = measure(name)
        if not data:
            continue
        base = C[name]
        r0, per = score(base, data)
        print("%s: %d notes, MIDI %d-%d; as it is: %.2f dB RMS" % (name, len(data), min(data), max(data), r0))
        if not do_fit:
            continue
        x = fit(name, base, data)
        c = variant(base, name, x)
        r1, per1 = score(c, data)
        print("  with the lattice (Benade's cutoffs held): %.2f dB RMS" % r1)
        keys = ["tonal_dampening", "octave_dampening", "lattice_sharp", "lattice_fall_db", "bore_corner_hz"]
        if name in ("clarinet", "bassclarinet"):
            keys += ["even_harmonic_db", "even_harmonic_db_per_octave"]
        for k, v in zip(keys, x):
            print("    %s = %.4g" % (k, v))
        # by register: where the fit is good and where it is not
        ms = sorted(data)
        for lo in range(ms[0], ms[-1] + 1, 12):
            sel = [i for i, m in enumerate(sorted(data)) if lo <= m < lo + 12]
            if sel:
                a = np.array([score(base, {m: data[m]})[0] for m in [ms[i] for i in sel]])
                b = np.array([score(c, {m: data[m]})[0] for m in [ms[i] for i in sel]])
                print("    MIDI %d-%d: %.1f -> %.1f dB" % (lo, lo + 11, np.sqrt(np.mean(a ** 2)), np.sqrt(np.mean(b ** 2))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
