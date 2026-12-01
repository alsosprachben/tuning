#!/usr/bin/env python3
"""THE PERCUSSION PROGRAMS' KNOBS, LIVE: the melodic agogo (113) and the taiko
(116), strokes played at pitch (piano_knobs' _stroke: RING, STICK); the
woodblock (115), a stick on wood (the mallets' MALLET and RING) -- through the
host library in step (ctypes, no device, --dry), a part on each:
- its knobs as the VOICE card reads them, none its own;
- each turned, the sound moved the way the knob says:
  RING x2: the level 0.15-0.4 s after the stroke, against its first 30 ms,
    up 3 dB (it rings longer);
  STICK +12 dB: the stroke's first 20 ms over 3 kHz up 3 dB (a harder stick);
  MALLET x0.4: a harder stick, a shorter contact -- the share over 2 kHz of
    the first 50 ms up 2 dB;
- put back (voicing_forget): as it was.
    python3 examples/percussion_knobs_live_check.py EXPORT.nvx
"""
import ctypes
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

def run(nvx, program):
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
    av = [b"nvlive", nvx.encode(), b"--program=%d" % program, b"--cpu", b"--no-pipeline", b"--no-register", b"--reg-sync",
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

    KEY = 48 if program == 116 else 72

    def hit():
        d.nv_host_midi(h, bytes([0x90, KEY, 100]), 3)
        x = render(1.0)
        d.nv_host_midi(h, bytes([0x80, KEY, 0]), 3)
        render(1.5)
        on = int(np.argmax(np.abs(x) > 1e-3 * np.abs(x).max()))
        return x[on:]

    def lv(y):
        return 10 * np.log10(np.mean(y * y) + 1e-30)

    def ring():
        x = hit()
        return float(lv(x[int(0.15 * sr):int(0.4 * sr)]) - lv(x[:int(0.03 * sr)]))

    def impact():
        x = hit()[:int(0.02 * sr)]
        s = np.abs(np.fft.rfft(x * np.hanning(len(x)), 4096)) ** 2
        f = np.fft.rfftfreq(4096, 1.0 / sr)
        return float(10 * np.log10(s[f > 3000].sum() + 1e-30))

    def bright():
        x = hit()[:int(0.05 * sr)]
        s = np.abs(np.fft.rfft(x * np.hanning(len(x)), 8192)) ** 2
        f = np.fft.rfftfreq(8192, 1.0 / sr)
        return float(10 * np.log10(s[f > 2000].sum() / s.sum()))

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
    want = {"mallet", "ring"} if program == 115 else {"ring", "stick"}
    ok = set(have) == want and not any(k["own"] for k in v["knobs"])
    print("program %d's knobs:" % program, ", ".join("%s %s [%.3g..%.3g]" % (k["name"], k["text"], k["lo"], k["hi"])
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

    case("RING x2 (late re early, dB)", "ring", 2.0, ring, lambda a, b: b > a + 3.0)
    if "stick" in have:
        case("STICK +12 dB (impact >3k, dB)", "stick", 12.0, impact, lambda a, b: b > a + 3.0)
    if "mallet" in have:
        case("MALLET x0.4 (onset >2k share)", "mallet", 0.4, bright, lambda a, b: b > a + 2.0)
    d.nv_host_close(h)
    return bad


def main(argv):
    bad = run(argv[1], 113) + run(argv[1], 115) + run(argv[1], 116)
    print("%d wrong" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
