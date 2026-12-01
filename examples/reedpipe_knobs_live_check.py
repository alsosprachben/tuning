#!/usr/bin/env python3
"""THE BAGPIPE'S AND THE SHANAI'S KNOBS, LIVE (piano_knobs' _woodwind: REED on
CANE's index, and AIR): through the
host library in step (ctypes, no device, --dry), a part on each --
- its knobs as the VOICE card reads them, none its own;
- each turned, the sound moved the way the knob says:
  REED +0.5: a held note's share over 2 kHz up 2 dB (a quarter to a half of
    these reeds' energy is up there already: the share has little room);
  AIR +12 dB: the spectrum midway between its harmonics up 6 dB;
- put back (voicing_forget): as it was.
    python3 examples/reedpipe_knobs_live_check.py EXPORT.nvx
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

    def held(key, sec):
        d.nv_host_midi(h, bytes([0x90, key, 100]), 3)
        x = render(sec)
        d.nv_host_midi(h, bytes([0x80, key, 0]), 3)
        render(1.5)
        return x

    def spec(x):
        x = x * np.hanning(len(x))
        return np.abs(np.fft.rfft(x)) ** 2, np.fft.rfftfreq(len(x), 1.0 / sr)

    KEY = 72

    def f0_of(s, f):
        g = 440.0 * 2 ** ((KEY - 69) / 12.0)
        m = (f > g * 0.94) & (f < g * 1.06)
        return float(f[m][np.argmax(s[m])])

    def highs():
        s, f = spec(held(KEY, 2.0)[int(0.6 * sr):int(1.9 * sr)])
        return float(10 * np.log10(s[f > 2000].sum() / s.sum()))

    def between():
        s, f = spec(held(KEY, 2.0)[int(0.6 * sr):int(1.9 * sr)])
        g = f0_of(s, f)
        ph = (f / g) % 1.0
        m = (f > g * 1.2) & (f < 6000) & (ph > 0.3) & (ph < 0.7)
        return float(10 * np.log10(np.median(s[m]) / s[(f > g * 0.97) & (f < g * 1.03)].max()))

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
    want = {"cane", "air"}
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

    case("REED +0.5 (over 2 kHz, dB)", "cane", 0.5, highs, lambda a, b: b > a + 2.0)
    case("AIR +12 dB (between, dB)", "air", 12.0, between, lambda a, b: b > a + 6.0)
    d.nv_host_close(h)
    return bad


def main(argv):
    bad = run(argv[1], 109) + run(argv[1], 111)
    print("%d wrong" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
