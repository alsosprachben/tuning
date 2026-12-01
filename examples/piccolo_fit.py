#!/usr/bin/env python3
"""THE PICCOLO's TONE-HOLE LATTICE, FITTED (tonelib.PiccoloProperties): its
cutoff is published nowhere, so it is FITTED -- to VSCO 2 Community Edition's
piccolo (CC0: github.com/sgossner/VSCO-2-CE, Woodwinds/Piccolo/Sus, five
sustains, G5-G7 sounding; the files are named an octave below) -- as a scale s
of the flute's lattice (OpenPipeProperties, UNSW's Boehm 2050 Hz) x2 (half
the size). Corrected LIKE FOR LIKE as examples/english_horn_fit.py was: the
same profile run on VSCO's own flute (Woodwinds/Flute/susNV, the same
sessions, C4-C7 sounding) finds that source's reading of the flute's
published cutoff, and the piccolo's s is divided by it.

THE MEASURE: as examples/english_horn_fit.py (h1-h12 dB re h1; the ladder),
the note where it is over -20 dB of its peak, the middle half; the pitch from
the file's name an octave up, refined to the strongest peak within 3%.

    python3 examples/piccolo_fit.py
"""
import glob
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "examples")]

V = os.path.expanduser("~/Documents/refs/vsco_flutes")
NOTE = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)


def measure(pattern, octave_up=12):
    import reed_effort_fit as R
    from scipy.io import wavfile
    from scipy.signal import butter, sosfiltfilt
    out = {}
    for p in sorted(glob.glob(os.path.join(V, pattern))):
        m = re.search(r"_([A-G])(\d)_", os.path.basename(p))
        midi = 12 * (int(m.group(2)) + 1) + NOTE[m.group(1)] + octave_up
        sr, x = wavfile.read(p)
        x = x.astype(np.float64)
        x = x.mean(axis=1) if x.ndim > 1 else x
        x = sosfiltfilt(butter(4, 40.0, 'high', fs=sr, output='sos'), x)
        n = int(0.02 * sr)
        e = np.sqrt(np.convolve(x * x, np.ones(n) / n, 'same'))
        on = np.flatnonzero(e > e.max() * 0.1)
        a, b = on[0], on[-1]
        seg = x[a + (b - a) // 4:b - (b - a) // 4]
        f0 = 440.0 * 2 ** ((midi - 69) / 12.0)
        S = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), 4 * len(seg)))
        f = np.fft.rfftfreq(4 * len(seg), 1.0 / sr)
        w = (f > f0 * 0.97) & (f < f0 * 1.03)
        f0 = float(f[w][np.argmax(S[w])])
        lad = R.ladder(seg, sr, f0)
        if midi in out:            # (two dynamics: the louder, as Iowa's runs)
            continue
        out[midi] = lad
    return out


def main(argv):
    import tonelib as T
    import woodwind_fit as W
    import lattice_family_fit as L
    fl = T.OpenPipeProperties
    minima = (4.0, 12.0)

    class Lat:                     # (the flute's lattice: odd and even alike)
        lattice_even_flat = False
    y0 = [fl.tonal_dampening, fl.octave_dampening, fl.lattice_sharp, fl.lattice_fall_db]
    flute = measure("flute/LDFlute_susNV_*_v3_1.wav")
    flute.update({k: v for k, v in measure("flute/LDFlute_susNV_*_v1_1.wav").items() if k not in flute})
    print("VSCO's flute: %d notes, MIDI %d-%d; the flute as it is %.2f dB RMS" % (
        len(flute), min(flute), max(flute), W.score(fl, flute)[0]))
    sb, _ = L.profile(fl, fl.lattice_table, flute, Lat, y0, (0.15, 0.25, 0.35, 0.45, 0.6, 0.75, 1.0), minima)
    print("  VSCO's reading of the flute's cutoff: %.3f of UNSW's" % sb)
    pc = T.PiccoloProperties
    picc = measure("piccolo/piccolo_*_sustain1.wav")
    print("VSCO's piccolo: %d notes, MIDI %s; the piccolo as it is %.2f dB RMS, the flute's lattice %.2f" % (
        len(picc), sorted(picc), W.score(pc, picc)[0], W.score(fl, picc)[0]))
    table = tuple((k, hz * 2.0) for k, hz in fl.lattice_table)
    sc, rows = L.profile(pc, table, picc, Lat, y0, (0.06, 0.1, 0.15, 0.22, 0.3, 0.4, 0.55), minima)
    s = sc / sb
    y, r = L.best_rest(pc, table, s, picc, Lat, y0, minima)
    print("  its scale %.3f of the flute's x2 (like for like %.3f / %.3f): %.2f dB RMS; y=%s" % (
        s, sc, sb, r, np.round(y, 4)))
    print("  its cutoff: %.0f Hz" % (table[0][1] * s))
    for m in sorted(picc):
        print("   MIDI %d: measured %s" % (m, np.round(picc[m][:8], 1)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
