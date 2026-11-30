#!/usr/bin/env python3
"""A KIT's KNOBS, LIVE (piano_knobs' drum families; the host's set_voicing on a
drum part): through the host library in step (ctypes, no device), a drum part
on a set (Standard by default) --
- its knobs as the VOICE card reads them: TUNE MUFFLE STICK WIRES TIP RING
  CLOSED, each at its relative centre (1, or 0 dB), none its own;
- each turned, the kit rebuilt, and its family's key moved the way the knob
  says: TUNE up, the low tom's pitch up by the ratio (within 3%); MUFFLE, the
  tom shorter; STICK hard, the tom's highs up (its click); WIRES off, the snare's highs
  gone; TIP felt, the crash darker; RING longer, the crash's tail louder;
  CLOSED tighter, the open hat shorter;
- a key of another family untouched by it (within 1%: the kick under TIP);
- put back (voicing_forget): the key as it was.
    python3 examples/drum_knobs_live_check.py EXPORT.nvx [SET]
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
    kit = int(argv[2]) if len(argv) > 2 else 0
    import native as N
    d = N.lib()
    vp, cp, ci = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
    d.nv_host_open_args.restype = vp
    d.nv_host_open_args.argtypes = [ci, ctypes.POINTER(cp), cp, ci]
    for f, a in (("nv_host_start", [vp]), ("nv_host_block", [vp]), ("nv_host_rate", [vp]),
                 ("nv_host_render", [vp, vp, vp, ci]), ("nv_host_midi", [vp, ctypes.c_char_p, ci])):
        getattr(d, f).argtypes = a
    d.nv_ui_watch_new.restype = vp
    d.nv_ui_call.restype = ctypes.c_void_p
    d.nv_ui_call.argtypes = [vp, vp, cp]
    d.nv_ui_free.argtypes = [vp]
    av = [b"nvlive", nvx.encode(), ("--program=%d" % kit).encode(), b"--drums", b"--cpu", b"--no-pipeline",
          b"--no-register", b"--reg-sync", b"--no-governor"]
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
        return np.concatenate(out)

    def strike(key, vel=100, sec=2.5):
        d.nv_host_midi(h, bytes([0x99, key, vel]), 3)
        x = render(0.1)
        d.nv_host_midi(h, bytes([0x89, key, 0]), 3)
        x = np.concatenate([x, render(sec)])
        render(2.0)
        return x.astype(np.float64)

    def spec(x, a=0.0, b=0.4):
        y = x[int(a * sr):int(b * sr)]
        y = y * np.hanning(len(y))
        s = np.abs(np.fft.rfft(y, 1 << 17)) ** 2
        return np.fft.rfftfreq(1 << 17, 1.0 / sr), s

    def bright(x):
        f, s = spec(x)
        return float((s * f).sum() / max(1e-30, s.sum()))

    def highs(x):
        f, s = spec(x)
        return float(1000.0 * s[f > 3000.0].sum() / max(1e-30, s.sum()))

    def pitch(x):
        """the strongest peak 40-400 Hz over the first 0.3 s"""
        f, s = spec(x, 0.0, 0.3)
        b = (f > 40) & (f < 400)
        return float(f[b][np.argmax(s[b])])

    def length(x, db=-30.0):
        """seconds until the 10 ms level stays under db re its peak"""
        e = np.sqrt(np.convolve(x * x, np.ones(int(0.01 * sr)) / int(0.01 * sr), "same")) + 1e-12
        lv = 20 * np.log10(e / e.max())
        over = np.flatnonzero(lv > db)
        return float(over[-1] / sr) if len(over) else 0.0

    def tail(x):
        """the level 1-2.5 s after the strike, dB re the first 0.2 s"""
        a = np.mean(x[:int(0.2 * sr)] ** 2)
        t = np.mean(x[int(1.0 * sr):int(2.5 * sr)] ** 2)
        return float(10 * np.log10(max(t, 1e-30) / max(a, 1e-30)))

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
                return v, took, saw
        return v, None, saw

    render(1.0)
    bad = 0
    v = call({"call": "voicing", "row": 0})["voicing"]
    names = [k["name"] for k in v["knobs"]]
    want = ["tune", "muffle", "stick", "wires", "tip", "ring", "closed"]
    ok = names == want and not any(k["own"] for k in v["knobs"])
    ok = ok and all(abs(k["v"] - k["v0"]) < 1e-12 and k["lo"] <= k["v"] <= k["hi"] for k in v["knobs"])
    print("the kit's knobs:", ", ".join("%s %s [%s..%s]" % (k["name"], k["text"], k["lo"], k["hi"]) for k in v["knobs"]),
          "ok" if ok else "WRONG")
    bad += not ok
    kn = {k["name"]: k["k"] for k in v["knobs"]}
    TOM, SNARE, KICK, CRASH, OPEN = 45, 38, 36, 49, 46

    def case(name, knob, val, key, measure, expect, other=None):
        """knob to val: key's measure against the plain kit's, expect(plain, voiced) true;
        other: a key of another family, its brightness within 1% of the plain's"""
        nonlocal bad
        x0 = strike(key)
        m0 = measure(x0)
        o0 = bright(strike(other)) if other else None
        call({"call": "voicing_set", "row": 0, "k": kn[knob], "v": val})
        vv, took, saw = settle(kn[knob])
        own = [x for x in vv["knobs"] if x["k"] == kn[knob]][0]
        m1 = measure(strike(key))
        o1 = bright(strike(other)) if other else None
        good = took is not None and own["own"] and expect(m0, m1)
        if other:
            good = good and abs(o1 - o0) <= 0.01 * o0
        print("%-26s rebuilt in %s s, its own %s at %s; key %d %.4g -> %.4g%s  %s" % (
            name, "%.1f" % took if took is not None else "never", own["own"], own["text"], key, m0, m1,
            "; key %d %.4g -> %.4g" % (other, o0, o1) if other else "", "ok" if good else "WRONG"))
        bad += not good
        call({"call": "voicing_forget", "row": 0, "k": -1})
        render(0.1)
        settle()
        # (put back: as the plain kit's, within the key's own spread stroke to
        # stroke -- a snare's wires and a hat's chick are never twice the same)
        back = measure(strike(key))
        if abs(back - m0) > 0.4 * max(abs(m1 - m0), 1e-9) and abs(back - m0) > 0.02 * max(abs(m0), 1e-9):
            print("   put back: key %d %.4g, plain %.4g  WRONG" % (key, back, m0))
            bad += 1

    case("TUNE 1.19 (pitch)", "tune", 1.19, TOM, pitch, lambda a, b: abs(b / a / 1.19 - 1.0) < 0.03, other=CRASH)
    case("MUFFLE 4 (length)", "muffle", 4.0, TOM, length, lambda a, b: b < 0.8 * a)
    case("STICK +12 (highs)", "stick", 12.0, TOM, highs, lambda a, b: b > 1.3 * a, other=CRASH)
    case("WIRES -30 (highs)", "wires", -30.0, SNARE, highs, lambda a, b: b < 0.5 * a, other=TOM)
    case("TIP -4 (brightness)", "tip", -4.0, CRASH, bright, lambda a, b: b < 0.9 * a, other=KICK)
    case("RING 2 (tail)", "ring", 2.0, CRASH, tail, lambda a, b: b > a + 3.0)
    case("CLOSED 3 (length)", "closed", 3.0, OPEN, length, lambda a, b: b < 0.8 * a, other=CRASH)
    print("%d wrong" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
