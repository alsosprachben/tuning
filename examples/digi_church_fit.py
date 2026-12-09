#!/usr/bin/env python3
"""DIGI CHURCH's PANEL (GS 16.29; sc88_synth.py): the synth fitted to an organ pipe -- Audsley's
Grand Principal 8 as built (ui/organs/audsley.json's rank: its tables at its anchors, its speech),
by the device's own fit (native hostsession.cpp's nv_pipe_synth_fit: least squares over a grid, the
two oscillators' waves and mix, the ladder's corner and key tracking; the attack its speech, the
contour its chiff). The same fit the part's NATURAL VOICE knobs run at each turn, on the pipe
simulated again -- so the patch here is the knobs' zero.
    python3 examples/digi_church_fit.py           the panel, as sc88_synth.py has it; the fit's error
"""
import ctypes
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
RANK = "AudsleyGrandPrincipalProperties"


def fit(rank, level_db=0.0, base=None):
    import moog
    import native as N
    import numpy as np
    L = N.lib()
    if not N._MOOG_TAB:                     # (the oscillators' tables: tone.c holds the pointer)
        N._MOOG_TAB.append(np.ascontiguousarray(N.moog_tables(), np.float64))
        L.nv_moog_tables(N._MOOG_TAB[0].ctypes.data)
    keys = list(moog.PANEL)
    pn = (ctypes.c_double * 128)()
    st = (ctypes.c_int * 128)()
    L.nv_pipe_synth_fit.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_double, ctypes.c_void_p, ctypes.c_void_p]
    L.nv_pipe_synth_fit.restype = ctypes.c_int
    # (base: the pipe as built, and then the pipe's CHANGE from it is fitted on the patch -- the knobs' way)
    if not L.nv_pipe_synth_fit(json.dumps(rank).encode(), json.dumps(base).encode() if base else None, level_db, pn, st):
        raise SystemExit("no fit")
    return {keys[k]: round(pn[k], 4) for k in range(len(keys)) if st[k]}


def error(rank, panel_changes):
    """the fitted panel's harmonics against the pipe's, by key: the weighted rms, dB (the fit's own measure)"""
    import numpy as np
    import moog
    p = dict(dict(moog.PANEL, osc2_octave=8, osc2_freq=0.5, sub_level=0.0, noise_level=0.0, resonance=0.0), **panel_changes)
    out = []
    for hz, g in rank["mode_gains_points"]:
        if not 60 <= hz <= 1100:
            continue
        g = np.array(g[:16])
        n = int(min(16, 10000 // hz))
        t = 20 * np.log10(np.maximum(g[:n] / g.max(), 1e-3))
        w = np.maximum(g[:n] / g.max(), 0.02)
        c = p["osc1_level"] * moog.osc_spectrum(p["osc1_wave"], n) + p["osc2_level"] * moog.osc_spectrum(p["osc2_wave"], n)
        f = hz * np.arange(1, n + 1)
        fc = moog.knob_cutoff(p["cutoff"]) * (hz / moog.KB_REF_HZ) ** p["kb_track"]
        m = 20 * np.log10(np.maximum(np.abs(c) * moog.ladder_gain(f, fc, moog.knob_k(p["resonance"])) * moog.output_gain(f), 1e-6))
        d = np.maximum(m, m.max() - 60) - t
        d = d - np.sum(w * d) / np.sum(w)
        out.append((hz, math.sqrt(np.sum(w * d * d) / np.sum(w)), [round(float(x), 1) for x in d[:8]]))
    return out


def main(argv):
    d = json.load(open(os.path.join(HERE, "ui", "organs", "audsley.json")))
    rank = d["ranks"][RANK]
    p = fit(rank)
    print("the panel:", json.dumps(p))
    for hz, e, dd in error(rank, p):
        print("  %7.1f Hz  %.1f dB rms   harmonics 1-8 off by %s" % (hz, e, dd))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
