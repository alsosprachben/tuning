#!/usr/bin/env python3
"""THE TINES' KNOBS, LIVE (piano_knobs' _tine; the host's set_voicing on a
melodic part): through the host library in step (ctypes, no device, --dry),
a part on the music box (10) and on the kalimba (108) --
- its knobs as the VOICE card reads them, none its own;
- each turned, the voice rebuilt, and the note moved the way the knob says:
  RING x2, the note's fall slower (under 0.75 of it); PIN / THUMB +12, the
  noise over 3 kHz between the partials in the pluck's first 15 ms up 6 dB
  or more, and -18 down; TOOTH +18 (the music box on Eb6, a key whose tooth
  an octave below rings), the line an octave under the note up 18 dB
  (within 2); DAMPER x0.25 (the kalimba's own is slow, 1.8 s: the fast end
  shows), the fall after key-up 1.5 times as much;
- put back (voicing_forget): the note as it was.
    python3 examples/tine_knobs_live_check.py EXPORT.nvx [PROGRAM ...]
"""
import ctypes
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

KEY = {10: 84, 108: 60}
TOOTH_KEY = 87                  # (Eb6: its octave tooth rings -- MusicBoxProperties.mode_gains_here)


def run(d, nvx, prog):
    cp = ctypes.c_char_p
    av = [b"nvlive", nvx.encode(), ("--program=%d" % prog).encode(), b"--cpu", b"--no-pipeline",
          b"--no-register", b"--reg-sync", b"--no-governor", b"--no-drums", b"--dry"]
    h = d.nv_host_open_args(len(av), (cp * len(av))(*av), ctypes.create_string_buffer(256), 256)
    assert h, "the host refused"
    d.nv_host_start(h)
    w = d.nv_ui_watch_new()
    blk, sr = d.nv_host_block(h), d.nv_host_rate(h)
    L = np.zeros(blk, np.float32)
    R = np.zeros(blk, np.float32)
    key = [KEY.get(prog, 72)]

    def f0():
        return 440.0 * 2.0 ** ((key[0] - 69) / 12.0)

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

    HOLD = 1.5

    def pluck():
        d.nv_host_midi(h, bytes([0x90, key[0], 100]), 3)
        x = render(HOLD)
        d.nv_host_midi(h, bytes([0x80, key[0], 0]), 3)
        x = np.concatenate([x, render(1.5)])
        render(2.5)
        x = x.astype(np.float64)
        return x[int(np.argmax(np.abs(x) > 1e-3 * np.abs(x).max())):]

    def level(x, a, b):
        y = x[int(a * sr):int(b * sr)]
        return float(10 * np.log10(max(np.mean(y * y), 1e-30)))

    def spec(x, a, b, n=1 << 17):
        y = x[int(a * sr):int(b * sr)]
        y = y * np.hanning(len(y))
        return np.fft.rfftfreq(n, 1.0 / sr), np.abs(np.fft.rfft(y, n)) ** 2

    def ring(x):
        """the note's fall, dB/s, 0.1 to 0.6 s"""
        return (level(x, 0.1, 0.15) - level(x, 0.55, 0.6)) / 0.45

    def snap(x):
        """the noise over 3 kHz in the first 15 ms, between the partials (each partial's
        +-3% left out), dB"""
        f, s = spec(x, 0.0, 0.015)
        m = f > 3000.0
        for hz in (f0() * r for r in (1, 2, 3, 4, 5, 6, 6.4, 17.6)):
            m &= np.abs(f - hz) > 0.03 * hz
        return float(10 * np.log10(max(s[m].sum(), 1e-30)))

    def octave(x):
        """the line an octave under the note, dB, 0.05-0.5 s"""
        f, s = spec(x, 0.05, 0.5)
        hz = f0() / 2.0
        return float(10 * np.log10(max(s[(f > hz * 0.98) & (f < hz * 1.02)].sum(), 1e-30)))

    def release(x):
        """dB the note falls in the 0.4 s after its key comes up"""
        return level(x, HOLD - 0.1, HOLD) - level(x, HOLD + 0.3, HOLD + 0.4)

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

    render(1.0)
    bad = 0
    v = call({"call": "voicing", "row": 0})["voicing"]
    have = {k["name"]: k for k in v["knobs"]}
    ok = "ring" in have and ("pin" in have or "thumb" in have) and not any(k["own"] for k in v["knobs"])
    print("program %d's knobs:" % prog, ", ".join("%s %s [%s..%s]" % (k["name"], k["text"], k["lo"], k["hi"])
                                                 for k in v["knobs"]), "ok" if ok else "WRONG")
    bad += not ok

    def case(name, knob, val, measure, expect, at=None):
        nonlocal bad
        if knob not in have:
            return
        key[0] = at or KEY.get(prog, 72)
        m0 = measure(pluck())
        call({"call": "voicing_set", "row": 0, "k": have[knob]["k"], "v": val})
        vv, took = settle(have[knob]["k"])
        own = [x for x in vv["knobs"] if x["k"] == have[knob]["k"]][0]
        m1 = measure(pluck())
        good = took is not None and own["own"] and expect(m0, m1)
        print("  %-26s rebuilt in %s s, at %s: %.4g -> %.4g  %s" % (
            name, "%.1f" % took if took is not None else "never", own["text"], m0, m1, "ok" if good else "WRONG"))
        bad += not good
        call({"call": "voicing_forget", "row": 0, "k": -1})
        render(0.1)
        settle()
        back = measure(pluck())
        if abs(back - m0) > 0.3 * max(abs(m1 - m0), 1e-9) and abs(back - m0) > 0.02 * max(abs(m0), 1e-9):
            print("     put back: %.4g, plain %.4g  WRONG" % (back, m0))
            bad += 1

    case("RING x2 (fall, dB/s)", "ring", 2.0, ring, lambda a, b: b < 0.75 * a)
    for kn in ("pin", "thumb"):
        case("%s +12 (snap, dB)" % kn.upper(), kn, 12.0, snap, lambda a, b: b > a + 6.0)
        case("%s -18 (snap, dB)" % kn.upper(), kn, -18.0, snap, lambda a, b: b < a - 6.0)
    case("TOOTH +18 (octave below, dB)", "tooth", 18.0, octave, lambda a, b: abs((b - a) - 18.0) < 2.0, at=TOOTH_KEY)
    if "damper" in have:
        case("DAMPER x0.25 (release, dB)", "damper", 0.25 * have["damper"]["v"], release, lambda a, b: b > 1.5 * a)
    d.nv_host_close(h)
    return bad


def main(argv):
    nvx = argv[1]
    progs = [int(p) for p in argv[2:]] or [10, 108]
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
    for p in progs:
        bad += run(d, nvx, p)
    print("%d wrong" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
