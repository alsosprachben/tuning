#!/usr/bin/env python3
"""THE CHOIR's KNOBS, LIVE (piano_knobs' _sung; the host's set_voicing on a
melodic part): through the host library in step (ctypes, no device, --dry),
a part on Choir Aahs (52) and Voice Oohs (53), and a held note:
- its knobs as the VOICE card reads them, none its own;
- each turned, the voice rebuilt, and the note moved the way the knob says:
  PHONATION pressed (+0.8), the centroid up 10%; breathy (-1), down 10%;
  FORMANT -15 dB, the share at 2.2-3.8 kHz down 8 dB; +6, up 3 dB; SINGERS
  1, the level's swing (the section's beating) under 0.7 of it; SPREAD 4 c,
  the 6th harmonic's peak narrower (its spread in cents under 0.8 of it);
  VIBRATO x3, wider (over 1.3); AIR +15 dB, the noise between the harmonics
  up 6 dB; VOWEL (ee, eh, ah, oh, oo): Choir Aahs to oo, the centroid down
  15%, and to ee, the share at 1.8-2.6 kHz (its F2) up 4 dB; Voice Oohs to
  ah, the centroid up 15%;
- put back (voicing_forget): the note as it was.
Each reading the mean of three notes (a section is never twice alike).
    python3 examples/choir_knobs_live_check.py EXPORT.nvx [PROGRAM ...]
"""
import ctypes
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

KEY = {52: 57, 53: 57}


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

    def hold(sec=4.0):
        sec = long_[0] or sec
        d.nv_host_midi(h, bytes([0x90, key, 100]), 3)
        x = render(sec)
        d.nv_host_midi(h, bytes([0x80, key, 0]), 3)
        render(1.5)
        return x.astype(np.float64)

    def spec(x, a=0.5, b=None):
        y = x[int(a * sr):(int(b * sr) if b else len(x) - int(0.1 * sr))]
        y = y * np.hanning(len(y))
        return np.fft.rfftfreq(len(y), 1.0 / sr), np.abs(np.fft.rfft(y)) ** 2

    def db(v):
        return float(10 * np.log10(max(v, 1e-30)))

    def centroid(x):
        f, s = spec(x)
        return float((s * f).sum() / max(1e-30, s.sum()))

    def env(x):
        e = np.sqrt(np.convolve(x * x, np.ones(int(0.02 * sr)) / int(0.02 * sr), "same"))[int(0.5 * sr):int(2.9 * sr)]
        e = np.log(e + 1e-12)
        return e - np.polyval(np.polyfit(np.arange(len(e)), e, 1), np.arange(len(e)))

    def f2(x):
        """the share at 1.8-2.6 kHz, dB: a front vowel's F2"""
        f, s = spec(x)
        return db(s[(f > 1800) & (f < 2600)].sum()) - db(s.sum())

    def cluster(x):
        """the share at 2.2-3.8 kHz, dB: the singer's formant"""
        f, s = spec(x)
        return db(s[(f > 2200) & (f < 3800)].sum()) - db(s.sum())

    def swing(x):
        """the held note's level swing, dB rms"""
        return float(8.686 * np.std(env(x)))

    def width(x, k=6):
        """harmonic k's spread, cents rms, within 80 c of it"""
        f, s = spec(x)
        m = (f > k * f0 * 2 ** (-80 / 1200)) & (f < k * f0 * 2 ** (80 / 1200))
        c = 1200 * np.log2(f[m] / (k * f0))
        w = s[m] / max(1e-30, s[m].sum())
        mu = (w * c).sum()
        return float(np.sqrt((w * (c - mu) ** 2).sum()))

    def gaps(x):
        """the noise between the harmonics, 3rd to 30th, dB"""
        f, s = spec(x)
        tot = 0.0
        for k in range(3, 31):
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

    def avg(measure, n=3):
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

    ph = have.get("phonation", {}).get("v", 0.0)
    case("PHONATION pressed (centroid)", "phonation", ph + 0.8, centroid, lambda a, b: b > 1.1 * a)
    case("PHONATION breathy (centroid)", "phonation", ph - 1.0, centroid, lambda a, b: b < 0.9 * a)
    case("FORMANT -15 (2.2-3.8 kHz, dB)", "formant", -15.0, cluster, lambda a, b: b < a - 8.0)
    case("FORMANT +6 (2.2-3.8 kHz, dB)", "formant", 6.0, cluster, lambda a, b: b > a + 3.0)
    case("SINGERS 1 (swing, dB)", "players", 1.0, swing, lambda a, b: b < 0.7 * a)
    case("SPREAD 4 c (h6 width, c)", "spread", 4.0, width, lambda a, b: b < 0.8 * a)
    case("VIBRATO x3 (h6 width, c)", "vibrato", 3.0 * have.get("vibrato", {}).get("v", 0.0), width,
         lambda a, b: b > 1.3 * a)
    case("AIR +15 (between)", "air", 15.0, gaps, lambda a, b: b > a + 6.0)
    own = have.get("vowel", {}).get("v")
    if own == 2.0:                          # (Choir Aahs: ah)
        case("VOWEL oo (centroid)", "vowel", 4.0, centroid, lambda a, b: b < 0.85 * a)
        case("VOWEL ee (F2's share, dB)", "vowel", 0.0, f2, lambda a, b: b > a + 4.0)
    elif own == 4.0:                        # (Voice Oohs: oo)
        case("VOWEL ah (centroid)", "vowel", 2.0, centroid, lambda a, b: b > 1.15 * a)
    d.nv_host_close(h)
    return bad


def main(argv):
    nvx = argv[1]
    progs = [int(p) for p in argv[2:]] or [52, 53]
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
