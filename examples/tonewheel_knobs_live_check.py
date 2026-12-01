#!/usr/bin/env python3
"""THE TONEWHEEL ORGAN'S KNOBS, LIVE (piano_knobs' _tonewheel: KEY CLICK on
ACTION's index, LEAKAGE on SYMPATHETIC's, FILTERS on CANE's, PERC DECAY on
RING's; the host's wheels and its organ's copy, nv_voice_organ): through the
host library in step (ctypes, no device, --dry), a part on the Drawbar Organ
(16): its own speaker, no rotor to scatter single notes (its percussion tabs
drawn by name) --
- its knobs as the VOICE card reads them, none its own;
- each turned, the sound moved the way the knob says:
  KEY CLICK +12 dB: 888 out, a note's first 15 ms over 3 kHz up 6 dB;
  LEAKAGE +12 dB: the 8' alone, the spectrum between its wheel's harmonics
    (the other drawbars' wheels leaking in) up 6 dB;
  FILTERS +1.5: the 8' alone, its wheel's own 2nd and 3rd up 4 dB;
  PERC DECAY x3: the third-harmonic tap alone with the 8', the tap's
    harmonic 0.4-0.6 s in up 6 dB;
- put back (voicing_forget): as it was.
    python3 examples/tonewheel_knobs_live_check.py EXPORT.nvx
"""
import ctypes
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

def main(argv):
    nvx = argv[1]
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
    d.nv_ui_call.restype = vp
    d.nv_ui_call.argtypes = [vp, vp, cp]
    d.nv_ui_free.argtypes = [vp]
    av = [b"nvlive", nvx.encode(), b"--program=16", b"--cpu", b"--no-pipeline", b"--no-register", b"--reg-sync",
          b"--no-governor", b"--no-drums", b"--dry"]
    h = d.nv_host_open_args(len(av), (cp * len(av))(*av), ctypes.create_string_buffer(256), 256)
    assert h, "the host refused"
    d.nv_host_start(h)
    w = d.nv_ui_watch_new()
    blk, sr = d.nv_host_block(h), d.nv_host_rate(h)
    L = np.zeros(blk, np.float32)
    R = np.zeros(blk, np.float32)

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
        return np.concatenate(out).astype(np.float64)

    render(1.0)
    names = call({"call": "stops", "row": 0})["stops"]["names"]

    def draw(which):
        call({"call": "stops_set", "row": 0, "drawn": [1 if n in which else 0 for n in names]})
        render(0.3)

    def held(key, sec):
        d.nv_host_midi(h, bytes([0x90, key, 100]), 3)
        x = render(sec)
        d.nv_host_midi(h, bytes([0x80, key, 0]), 3)
        render(1.5)
        return x

    def spec(x):
        x = x * np.hanning(len(x))
        return np.abs(np.fft.rfft(x)) ** 2, np.fft.rfftfreq(len(x), 1.0 / sr)

    F0 = 440.0 * 2 ** ((60 - 69) / 12.0)

    def click():
        draw(("16", "5-1/3", "8"))
        x = held(60, 1.0)
        on = int(np.argmax(np.abs(x) > 1e-3 * np.abs(x).max()))
        s, f = spec(x[on:on + int(0.015 * sr)])
        return float(10 * np.log10(s[f > 3000].sum() + 1e-30))

    def between():
        draw(("8",))
        s, f = spec(held(60, 1.5)[int(0.5 * sr):])
        ph = (f / F0) % 1.0
        m = (f > F0 * 1.2) & (f < 4000) & (ph > 0.15) & (ph < 0.85)
        h = s[(f > F0 * 0.97) & (f < F0 * 1.03)].max()
        return float(10 * np.log10(s[m].sum() / h))

    def wheel_h23():
        draw(("8",))
        s, f = spec(held(60, 1.5)[int(0.5 * sr):])
        pk = lambda k: s[(f > k * F0 * 0.98) & (f < k * F0 * 1.02)].max()
        return float(10 * np.log10((pk(2) + pk(3)) / pk(1)))

    def tap():
        draw(("8", "perc 3rd B3"))
        x = held(60, 1.0)
        on = int(np.argmax(np.abs(x) > 1e-3 * np.abs(x).max()))
        s, f = spec(x[on + int(0.4 * sr):on + int(0.6 * sr)])
        f3 = 2.9966 * F0
        return float(10 * np.log10(s[(f > f3 * 0.98) & (f < f3 * 1.02)].max() + 1e-30))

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

    bad = 0
    v = call({"call": "voicing", "row": 0})["voicing"]
    have = {k["name"]: k for k in v["knobs"]}
    ok = set(have) == {"action", "sympathetic", "cane", "ring"} and not any(k["own"] for k in v["knobs"])
    print("program 16's knobs:", ", ".join("%s %s [%.3g..%.3g]" % (k["name"], k["text"], k["lo"], k["hi"])
                                          for k in v["knobs"]), "ok" if ok else "WRONG")
    bad += not ok

    def case(name, knob, val, measure, expect):
        nonlocal bad
        m0 = measure()
        call({"call": "voicing_set", "row": 0, "k": have[knob]["k"], "v": val})
        vv, took = settle(have[knob]["k"])
        own = [x for x in vv["knobs"] if x["k"] == have[knob]["k"]][0]
        m1 = measure()
        good = took is not None and own["own"] and expect(m0, m1)
        print("  %-30s rebuilt in %s s, at %s: %.4g -> %.4g  %s" % (
            name, "%.1f" % took if took is not None else "never", own["text"], m0, m1, "ok" if good else "WRONG"))
        bad += not good
        call({"call": "voicing_forget", "row": 0, "k": -1})
        render(0.1)
        settle()
        back_ = measure()
        if abs(back_ - m0) > 0.3 * max(abs(m1 - m0), 1e-9):
            print("     put back: %.4g, plain %.4g  WRONG" % (back_, m0))
            bad += 1

    case("KEY CLICK +12 dB (onset >3k)", "action", have["action"]["v"] + 12.0, click, lambda a, b: b > a + 6.0)
    case("LEAKAGE +12 dB (between, dB)", "sympathetic", have["sympathetic"]["v"] + 12.0, between, lambda a, b: b > a + 6.0)
    case("FILTERS +1.5 (h2+h3, dB)", "cane", 1.5, wheel_h23, lambda a, b: b > a + 4.0)
    case("PERC DECAY x3 (tap at 0.5 s)", "ring", have["ring"]["v"] * 3.0, tap, lambda a, b: b > a + 6.0)
    d.nv_host_close(h)
    print("%d wrong" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
