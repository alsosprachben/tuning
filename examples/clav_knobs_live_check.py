#!/usr/bin/env python3
"""THE CLAVINET's KNOBS, LIVE (piano_knobs' _clav; the host's set_voicing on a
melodic part): through the host library in step (ctypes, no device, --dry),
a part on the Clavinet (7) and a note struck and held 1.6 s:
- its knobs as the VOICE card reads them, none its own;
- each turned, the voice rebuilt, and the note moved the way the knob says:
  STRIKE x3 (the tangent further along), the centroid in harmonic numbers
  down 5%; STRINGS x4, the partials over the 3rd falling 3 dB further by
  0.6-1.2 s; DAMPER x4, the note's fall in the 0.1 s after key-up 3 dB less;
  KEY-UP KNOCK +12 dB, the 10-80 ms after key-up up 3 dB (over the string's
  fall); -24, not louder (50 dB under the note, the string's fall hides it);
- put back (voicing_forget): the note as it was.
    python3 examples/clav_knobs_live_check.py EXPORT.nvx [PROGRAM ...]
"""
import ctypes
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

KEY = {7: 60}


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
        x = np.concatenate([x, render(0.5)])       # (the key-up's: DAMPER's and the knock's)
        render(1.0)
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
        lo = 3.5 * f0
        hi = band(x, lo, 20000.0, 0.6, 1.2) - band(x, lo, 20000.0, 0.0, 0.3)
        al = band(x, 20.0, 20000.0, 0.6, 1.2) - band(x, 20.0, 20000.0, 0.0, 0.3)
        return hi - al

    def lvl(x, a, b):
        y = x[int(a * sr):int(b * sr)]
        return float(10 * np.log10(max(np.mean(y * y), 1e-30)))

    def release(x):
        """the note's fall in the 0.1 s after key-up (at 1.6 s), dB"""
        return lvl(x, 1.55, 1.6) - lvl(x, 1.65, 1.7)

    def knock(x):
        """10-80 ms after key-up, dB"""
        return lvl(x, 1.61, 1.68)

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

    def avg(measure, n=1):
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

    st = have.get("strike", {}).get("v", 0.0)
    case("STRIKE x3 (harmonic centroid)", "strike", 3.0 * st, partials, lambda a, b: b < 0.95 * a)
    case("STRINGS x4 (highs' fall, dB)", "strings", 4.0 * have.get("strings", {}).get("v", 0.0), fall,
         lambda a, b: b < a - 3.0)
    case("DAMPER x4 (key-up fall, dB)", "damper", 4.0 * have.get("damper", {}).get("v", 0.0), release,
         lambda a, b: b < a - 3.0)
    case("KNOCK +12 (key-up, dB)", "action", 12.0, knock, lambda a, b: b > a + 3.0)
    case("KNOCK -24 (key-up, dB)", "action", -24.0, knock, lambda a, b: b <= a + 0.1)
    d.nv_host_close(h)
    return bad


def main(argv):
    nvx = argv[1]
    progs = [int(p) for p in argv[2:]] or [7]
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
