#!/usr/bin/env python3
"""THE ENGLISH HORN's TONE-HOLE LATTICE, FITTED (tonelib.EnglishHornProperties):
its cutoff is published nowhere (Benade measured the oboe's, not the cor
anglais'), so it is FITTED -- to the Philharmonia Orchestra's cor anglais
samples (free to use, commercial work included: credits.py), mezzo-forte,
1.5 s, every note -- as a scale s of the oboe's lattice a fifth lower (the
same instrument, bigger: its holes and bore scaled), the oboe's formants with
it by the same s (the peak the lattice makes, Benade's; as TONE HOLES moves
them), the reed's slope, its change up the compass and the lattice's knee and
fall fitted alongside.

THE METHOD CHECKED FIRST ON THE OBOE: the same fit of OboeProperties to the
Philharmonia's oboe, s free, must find the cutoff Benade measured (s ~1.0) --
a second orchestra's instrument, a different hall and microphone, the same
measure. Only then is the English horn's s to be believed.

THE MEASURE: as examples/woodwind_fit.py (h1-h12 dB re h1, the middle of the
note; its ladder): the mp3 decoded by ffmpeg, high-passed at 40 Hz (the
Philharmonia's handling thump: memory philharmonia-samples), the note where it
is over -20 dB of its peak, the middle half of that; f0 from the file's name,
refined to the strongest peak within 3%.

    python3 examples/english_horn_fit.py [oboe|english_horn ...]
"""
import glob
import os
import re
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "examples")]

PH = os.path.expanduser("~/Documents/refs/philharmonia/woodwind/Woodwind")
FILES = {"oboe": os.path.join(PH, "oboe", "oboe_*_15_mezzo-forte_normal.mp3"),
         "english_horn": os.path.join(PH, "cor anglais", "cor-anglais_*_15_mezzo-forte_normal.mp3")}
NOTE = dict(C=0, Cs=1, D=2, Ds=3, E=4, F=5, Fs=6, G=7, Gs=8, A=9, As=10, B=11)
SR = 44100


def decode(path):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).astype(np.float64)


def measure(name):
    """{midi: ladder} over the files"""
    import reed_effort_fit as R
    from scipy.signal import butter, sosfiltfilt
    out = {}
    for p in sorted(glob.glob(FILES[name])):
        m = re.search(r"_([A-G]s?)(\d)_15_", os.path.basename(p))
        midi = 12 * (int(m.group(2)) + 1) + NOTE[m.group(1)]
        x = sosfiltfilt(butter(4, 40.0, 'high', fs=SR, output='sos'), decode(p))
        n = int(0.02 * SR)
        e = np.sqrt(np.convolve(x * x, np.ones(n) / n, 'same'))
        on = np.flatnonzero(e > e.max() * 0.1)
        if len(on) < int(0.4 * SR):
            continue
        a, b = on[0], on[-1]
        seg = x[a + (b - a) // 4:b - (b - a) // 4]
        f0 = 440.0 * 2 ** ((midi - 69) / 12.0)
        S = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), 8 * len(seg)))
        f = np.fft.rfftfreq(8 * len(seg), 1.0 / SR)
        w = (f > f0 * 0.97) & (f < f0 * 1.03)
        f0 = float(f[w][np.argmax(S[w])])
        out[midi] = R.ladder(seg, SR, f0)
    return out


def variant(base, table, x):
    """base on the lattice table scaled by s, its formants with it, the rest x"""
    s, td, od, sharp, fall = x
    a = dict(lattice_table=table, lattice_scale=float(s), tonal_dampening=float(td), octave_dampening=float(od),
             lattice_sharp=float(sharp), lattice_fall_db=float(fall),
             formants=tuple((f * s, w * s, g) for f, w, g in base.formants),
             antiformants=tuple((f * s, w * s, g) for f, w, g in base.antiformants))
    return type(base.__name__ + "Fit", (base,), a)


def fit(base, table, data, x0):
    from scipy.optimize import least_squares
    import woodwind_fit as W

    def resid(x):
        c = variant(base, table, x)
        r = []
        for m, lad in data.items():
            md = W.model_ladder(c, m)
            ok = np.isfinite(lad) & (lad > -60.0)
            ok[0] = False
            r.extend(((md[ok] - lad[ok]) / np.sqrt(max(1, ok.sum()))).tolist())
        return np.array(r)
    lo = [0.4, -1.0, -1.0, 1.0, 0.0]
    hi = [1.6, 4.0, 2.0, 12.0, 40.0]
    g = least_squares(resid, x0, bounds=(lo, hi), diff_step=1e-3, max_nfev=300)
    c = variant(base, table, g.x)
    return g.x, W.score(c, data)[0]


def main(argv):
    import tonelib as T
    import woodwind_fit as W
    names = [a for a in argv[1:] if not a.startswith("--")] or ["oboe", "english_horn"]
    ob = T.OboeProperties
    for name in names:
        data = measure(name)
        print("%s: %d notes, MIDI %d-%d" % (name, len(data), min(data), max(data)))
        if name == "oboe":
            print("  the oboe as it is (fitted to Iowa's): %.2f dB RMS" % W.score(ob, data)[0])
            x, r = fit(ob, ob.lattice_table, data, [1.0, ob.tonal_dampening, ob.octave_dampening,
                                                   ob.lattice_sharp, ob.lattice_fall_db])
            print("  s free: %.3f (Benade's cutoff x that), %.2f dB RMS; x=%s" % (x[0], r, np.round(x, 4)))
        else:
            # (the oboe's lattice a fifth lower, before its scale)
            table = tuple((k - 7, hz) for k, hz in ob.lattice_table)
            c0 = variant(ob, table, [2.0 / 3.0, ob.tonal_dampening, ob.octave_dampening, ob.lattice_sharp,
                                     ob.lattice_fall_db])
            print("  the oboe's model a fifth lower, x2/3 (the estimate): %.2f dB RMS" % W.score(c0, data)[0])
            print("  the oboe itself (what the English horn plays now): %.2f dB RMS" % W.score(ob, data)[0])
            x, r = fit(ob, table, data, [2.0 / 3.0, ob.tonal_dampening, ob.octave_dampening, ob.lattice_sharp,
                                         ob.lattice_fall_db])
            print("  s free: %.3f, %.2f dB RMS; x=%s" % (x[0], r, np.round(x, 4)))
            print("  its cutoff: %s Hz" % ", ".join("%.0f at %d" % (hz * x[0], k) for k, hz in table))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
