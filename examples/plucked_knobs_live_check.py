#!/usr/bin/env python3
"""THE PLUCKED STRINGS' KNOBS, LIVE (piano_knobs' _plucked; the host's
set_voicing on a melodic part): through the host library in step (ctypes, no
device, --dry), a part on each -- the harp (46), sitar (104), banjo (105),
shamisen (106), koto (107), hammered dulcimer (15), pizzicato (45), acoustic
bass (32) -- and a note plucked and held:
- its knobs as the VOICE card reads them, none its own;
- each turned, the voice rebuilt, and the note moved the way the knob says:
  PLUCK POINT x0.4 (toward the end), the centroid in harmonic numbers up 5%
  (a pizzicato's partials over the 5th up 1.5 dB);
  STRINGS x4, the partials over the 3rd (the sitar's over the 1st) falling 3 dB
  further by 0.6-1.2 s;
  BODY x0.6, the band its first resonance moves to up 2 dB against the one
  it leaves (each key chosen to have partials in both); SYMPATHETIC +12 dB,
  the sound between the note's harmonics up 4 dB (the other strings
  ringing), -24 down 3; JAWARI none, the 3-6 kHz band 0.1-0.6 s after the
  pluck down 1.5 dB (the bridge's late buzz gone), x2 not darker;
- put back (voicing_forget): the note as it was.
Each reading the mean of two notes (a pizzicato section is never twice alike).
    python3 examples/plucked_knobs_live_check.py EXPORT.nvx [PROGRAM ...]
"""
import ctypes
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

# (each where its harmonics fall either side of its body's first resonance: BODY's
# measure; the sitar's on Pa, G -- its sympathetic strings are tuned to Sa, C, and
# a note outside their tuning finds none to ring)
FALL_FROM = {104: 1.5}       # (STRINGS' band, from this many times the note)
KEY = {46: 48, 104: 67, 105: 62, 106: 62, 107: 50, 15: 67, 45: 67, 32: 33}


def run(d, nvx, prog):
    vp, cp = ctypes.c_void_p, ctypes.c_char_p
    av = [b"nvlive", nvx.encode(), ("--program=%d" % prog).encode(), b"--cpu", b"--no-pipeline",
          b"--no-register", b"--reg-sync", b"--no-governor", b"--no-drums", b"--dry"]
    h = d.nv_host_open_args(len(av), (cp * len(av))(*av), ctypes.create_string_buffer(256), 256)
    assert h, "the host refused"
    d.nv_host_start(h)
    w = d.nv_ui_watch_new()
    blk, sr = d.nv_host_block(h), d.nv_host_rate(h)
    L = np.zeros(blk, np.float32)
    R = np.zeros(blk, np.float32)
    key = KEY.get(prog, 60)
    f0 = 440.0 * 2.0 ** ((key - 69) / 12.0)

    def call(o):
        p = d.nv_ui_call(h, w, json.dumps(o).encode())
        r = json.loads(ctypes.string_at(p).decode())
        d.nv_ui_free(p)
        return r

    def render(sec):
        out = []
        for _ in range(max(1, int(sec * sr) // blk)):
            d.nv_host_render(h, L.ctypes.data, R.ctypes.data, blk)
            out.append(L + R)
        return np.concatenate(out)

    def hold(sec=1.6):
        sec = long_[0] or sec
        d.nv_host_midi(h, bytes([0x90, key, 100]), 3)
        x = render(sec)
        d.nv_host_midi(h, bytes([0x80, key, 0]), 3)
        render(1.5)
        return x.astype(np.float64)

    def spec(x, a=0.0, b=1.5):
        y = x[int(a * sr):(int(b * sr) if b else len(x) - int(0.1 * sr))]
        y = y * np.hanning(len(y))
        return np.fft.rfftfreq(len(y), 1.0 / sr), np.abs(np.fft.rfft(y)) ** 2

    def db(v):
        return float(10 * np.log10(max(v, 1e-30)))

    def centroid(x):
        f, s = spec(x)
        return float((s * f).sum() / max(1e-30, s.sum()))

    def centroid_at(x, a, b):
        f, s = spec(x, a, b)
        return float((s * f).sum() / max(1e-30, s.sum()))

    def band(x, lo, hi, a=0.0, b=0.4):
        f, s = spec(x, a, b)
        return db(s[(f > lo) & (f < hi)].sum())

    def upper(x):
        """the pluck's partials over the 5th against the whole, its first 0.4 s, dB"""
        return band(x, 5.5 * f0, 20000.0) - band(x, 20.0, 20000.0)

    def partials(x):
        """the pluck's centroid in harmonic numbers, its first 0.4 s, the 1st to
        the 20th: a point moved brings back the partials its old one notched"""
        f, s = spec(x, 0.0, 0.4)
        e = [s[(f > (k - 0.5) * f0) & (f < (k + 0.5) * f0)].sum() for k in range(1, 21)]
        return float(sum((k + 1) * x_ for k, x_ in enumerate(e)) / max(1e-30, sum(e)))

    def fall(x):
        """how far the partials over the 3rd fall from the pluck (0-0.3 s) to
        0.6-1.2 s, against the whole's fall, dB (the sitar's over the 1st: its
        partials over 1 kHz die by their own prompt law)"""
        lo = FALL_FROM.get(prog, 3.5) * f0
        hi = band(x, lo, 20000.0, 0.6, 1.2) - band(x, lo, 20000.0, 0.0, 0.3)
        al = band(x, 20.0, 20000.0, 0.6, 1.2) - band(x, 20.0, 20000.0, 0.0, 0.3)
        return hi - al

    def body(x):
        """the band where BODY x0.6 moves the first resonance against the band it
        leaves (each +-20%), dB"""
        f1 = have["body"]["v"]
        return band(x, 0.48 * f1, 0.72 * f1) - band(x, 0.8 * f1, 1.2 * f1)

    def buzz(x):
        """the 3-6 kHz band 0.1-0.6 s after the pluck, against the whole, dB"""
        f, s = spec(x, 0.1, 0.6)
        return db(s[(f > 3000) & (f < 6000)].sum()) - db(s.sum())

    def gaps(x):
        """the sound between the note's harmonics, 1st to 30th, dB: the other strings"""
        f, s = spec(x)
        tot = 0.0
        for k in range(1, 31):
            c = (k + 0.5) * f0
            tot += s[(f > c - 0.15 * f0) & (f < c + 0.15 * f0)].sum()
        return db(tot)

    def settle(k=None):
        t0, saw = time.time(), False
        while time.time() - t0 < 120:
            render(0.02)
            v = call({"call": "voicing", "row": 0})["voicing"]
            saw = saw or v["building"]
            mine = k is None or any(x["k"] == k and x["own"] for x in v["knobs"])
            if mine and not v["building"] and (saw or k is None or time.time() - t0 > 2.0):
                took = time.time() - t0
                render(0.1)
                return v, took
        return v, None

    long_ = [0.0]
    render(1.0)
    bad = 0
    v = call({"call": "voicing", "row": 0})["voicing"]
    have = {k["name"]: k for k in v["knobs"]}
    ok = bool(have) and not any(k["own"] for k in v["knobs"])
    print("program %d's knobs:" % prog, ", ".join("%s %s [%s..%s]" % (k["name"], k["text"], k["lo"], k["hi"])
                                                 for k in v["knobs"]), "ok" if ok else "WRONG")
    bad += not ok

    def avg(measure, n=2):
        """the mean over n notes: a section's singers' vibratos run on, so no
        two notes are alike (the plain choir's centroid spans ~10% note to note)"""
        xs = [measure(hold()) for _ in range(n)]
        sd[0] = max(sd[0], float(np.std(xs, ddof=1)))
        return float(np.mean(xs))

    sd = [0.0]

    def case(name, knob, val, measure, expect):
        nonlocal bad
        sd[0] = 0.0
        if knob not in have:
            return
        m0 = avg(measure)
        call({"call": "voicing_set", "row": 0, "k": have[knob]["k"], "v": val})
        vv, took = settle(have[knob]["k"])
        own = [x for x in vv["knobs"] if x["k"] == have[knob]["k"]][0]
        m1 = avg(measure)
        good = took is not None and own["own"] and expect(m0, m1)
        print("  %-26s rebuilt in %s s, at %s: %.4g -> %.4g  %s" % (
            name, "%.1f" % took if took is not None else "never", own["text"], m0, m1, "ok" if good else "WRONG"))
        bad += not good
        call({"call": "voicing_forget", "row": 0, "k": -1})
        render(0.1)
        settle()
        back = avg(measure)
        # (within the move's 0.3, 2%, or the plain notes' own scatter: three
        # standard errors of the two means apart)
        if (abs(back - m0) > 0.3 * max(abs(m1 - m0), 1e-9) and abs(back - m0) > 0.02 * max(abs(m0), 1e-9)
                and abs(back - m0) > 3.0 * sd[0] * (2.0 / 3.0) ** 0.5):
            print("     put back: %.4g, plain %.4g (a note's scatter %.3g)  WRONG" % (back, m0, sd[0]))
            bad += 1

    pt = have.get("point", {}).get("v", 0.0)
    if prog == 45:          # (a pizzicato's fundamental outweighs the rest: its upper partials)
        case("PLUCK POINT x0.4 (upper, dB)", "point", 0.4 * pt, upper, lambda a, b: b > a + 1.5)
    else:
        case("PLUCK POINT x0.4 (harmonic centroid)", "point", 0.4 * pt, partials, lambda a, b: b > 1.05 * a)
    case("STRINGS x4 (highs' fall, dB)", "strings", 4.0 * have.get("strings", {}).get("v", 0.0), fall,
         lambda a, b: b < a - 3.0)
    case("BODY x0.6 (its band, dB)", "body", 0.6 * have.get("body", {}).get("v", 0.0), body, lambda a, b: b > a + 2.0)
    case("SYMPATHETIC +12 (between)", "sympathetic", 12.0, gaps, lambda a, b: b > a + 4.0)
    case("SYMPATHETIC -24 (between)", "sympathetic", -24.0, gaps, lambda a, b: b < a - 3.0)
    case("JAWARI none (3-6 kHz, dB)", "jawari", 0.0, buzz, lambda a, b: b < a - 1.5)
    case("JAWARI x2 (3-6 kHz, dB)", "jawari", 2.0, buzz, lambda a, b: b > a - 0.5)
    d.nv_host_close(h)
    return bad


def main(argv):
    nvx = argv[1]
    progs = [int(p) for p in argv[2:]] or [46, 104, 105, 106, 107, 15, 45, 32]
    import native as N
    d = N.lib()
    vp, cp, ci = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
    d.nv_host_open_args.restype = vp
    d.nv_host_open_args.argtypes = [ci, ctypes.POINTER(cp), cp, ci]
    for f, a in (("nv_host_start", [vp]), ("nv_host_block", [vp]), ("nv_host_rate", [vp]),
                 ("nv_host_render", [vp, vp, vp, ci]), ("nv_host_midi", [vp, ctypes.c_char_p, ci]),
                 ("nv_host_close", [vp])):
        getattr(d, f).argtypes = a
    d.nv_ui_watch_new.restype = vp
    d.nv_ui_call.restype = ctypes.c_void_p
    d.nv_ui_call.argtypes = [vp, vp, cp]
    d.nv_ui_free.argtypes = [vp]
    bad = 0
    for p in progs:             # (one host after another in this process: each closed stops only itself)
        bad += run(d, nvx, p)
    print("%d wrong" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
