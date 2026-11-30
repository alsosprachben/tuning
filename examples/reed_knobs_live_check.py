#!/usr/bin/env python3
"""THE FREE REEDS' KNOBS, LIVE (piano_knobs' _reed; the host's set_voicing on
a melodic part): through the host library in step (ctypes, no device, --dry),
a part on each free reed -- the accordion (21), the harmonica (22), the
bandoneon (23) -- and a held note:
- its knobs as the VOICE card reads them, none its own;
- each turned, the voice rebuilt, and the note moved the way the knob says:
  MUSETTE x2, the wet reeds' beat twice as fast (within 15%); 0, dry: the
  level's swing at the plain beat's rate down 10 dB; CASE x0.3, the share
  over 2 kHz down 6 dB; OCTAVE +9 dB, the even harmonics up 2 dB; -24, down by
  what +9's rise says the octave reed carries of them (within 0.3 dB; held
  8 s: it beats slowly against them);
  HANDS x0.6, the hands' resonance lower: 350-550 Hz against 650-900 Hz up
  3 dB; AIR +15 dB, the noise between the harmonics up 6 dB or more;
- put back (voicing_forget): the note as it was.
    python3 examples/reed_knobs_live_check.py EXPORT.nvx [PROGRAM ...]
"""
import ctypes
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

KEY = {21: 60, 22: 48, 23: 48}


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

    def hold(sec=3.0):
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

    def beat(x):
        """the held note's level swing's rate, Hz"""
        e = env(x)
        s = np.abs(np.fft.rfft(e * np.hanning(len(e)), 1 << 18))
        f = np.fft.rfftfreq(1 << 18, 1.0 / sr)
        m = (f > 0.5) & (f < 15.0)
        return float(f[m][np.argmax(s[m])])

    def at_beat(x):
        """the level swing at the plain note's beat (bt: the reeds' own), dB"""
        e = env(x)
        s = np.abs(np.fft.rfft(e * np.hanning(len(e)), 1 << 18)) ** 2
        f = np.fft.rfftfreq(1 << 18, 1.0 / sr)
        return db(s[(f > bt[0] - 0.4) & (f < bt[0] + 0.4)].sum())

    def evens(x):
        """the even harmonics' power, 2nd to 12th, dB (8 s held: the octave reed
        2.5 c off each, so a beat of seconds averaged out of the sum)"""
        f, s = spec(x)
        return db(sum(s[(f > k * f0 * 0.99) & (f < k * f0 * 1.01)].sum() for k in range(2, 13, 2)))

    def highs(x):
        """the share over 2 kHz, dB"""
        f, s = spec(x)
        return db(s[f > 2000].sum()) - db(s.sum())

    def hands(x):
        f, s = spec(x)
        return db(s[(f > 350) & (f < 550)].sum()) - db(s[(f > 650) & (f < 900)].sum())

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

    bt, long_ = [0.0], [0.0]
    render(1.0)
    bad = 0
    v = call({"call": "voicing", "row": 0})["voicing"]
    have = {k["name"]: k for k in v["knobs"]}
    ok = bool(have) and not any(k["own"] for k in v["knobs"])
    print("program %d's knobs:" % prog, ", ".join("%s %s [%s..%s]" % (k["name"], k["text"], k["lo"], k["hi"])
                                                 for k in v["knobs"]), "ok" if ok else "WRONG")
    bad += not ok

    def case(name, knob, val, measure, expect):
        nonlocal bad
        if knob not in have:
            return
        m0 = measure(hold())
        call({"call": "voicing_set", "row": 0, "k": have[knob]["k"], "v": val})
        vv, took = settle(have[knob]["k"])
        own = [x for x in vv["knobs"] if x["k"] == have[knob]["k"]][0]
        m1 = measure(hold())
        good = took is not None and own["own"] and expect(m0, m1)
        print("  %-26s rebuilt in %s s, at %s: %.4g -> %.4g  %s" % (
            name, "%.1f" % took if took is not None else "never", own["text"], m0, m1, "ok" if good else "WRONG"))
        bad += not good
        call({"call": "voicing_forget", "row": 0, "k": -1})
        render(0.1)
        settle()
        back = measure(hold())
        if abs(back - m0) > 0.3 * max(abs(m1 - m0), 1e-9) and abs(back - m0) > 0.02 * max(abs(m0), 1e-9):
            print("     put back: %.4g, plain %.4g  WRONG" % (back, m0))
            bad += 1

    mu = have.get("musette", {}).get("v", 0.0)
    if mu:
        bt[0] = beat(hold())
    case("MUSETTE x2 (beat, Hz)", "musette", 2.0 * mu, beat, lambda a, b: abs(b / a - 2.0) < 0.3)
    case("MUSETTE dry (at its beat, dB)", "musette", 0.0, at_beat, lambda a, b: b < a - 10.0)
    case("CASE x0.3 (over 2 kHz, dB)", "case", 0.3 * have.get("case", {}).get("v", 0.0), highs, lambda a, b: b < a - 6.0)
    long_[0] = 8.0
    # (+9 first: its rise gives the octave reed's share of the evens, q --
    # (1 + 7.94 q) / (1 + q) -- and so the drop -24 must make, 1 / (1 + q):
    # in the bass the main reed's own evens carry most of it)
    q = [None]

    def up(a, b):
        r = 10.0 ** ((b - a) / 10.0)
        q[0] = (r - 1.0) / (10.0 ** 0.9 - r) if r < 10.0 ** 0.9 else None
        return b > a + 2.0
    case("OCTAVE +9 (evens, dB)", "octave", 9.0, evens, up)
    case("OCTAVE -24 (evens, dB)", "octave", -24.0, evens,
         lambda a, b: q[0] is not None and b < a - 0.2 and abs((a - b) - 10.0 * np.log10(1.0 + q[0])) < 0.3)
    long_[0] = 0.0
    case("HANDS x0.6 (low/high)", "hands", 0.6 * have.get("hands", {}).get("v", 0.0), hands, lambda a, b: b > a + 3.0)
    case("AIR +15 (between)", "air", 15.0, gaps, lambda a, b: b > a + 6.0)
    d.nv_host_close(h)
    return bad


def main(argv):
    nvx = argv[1]
    progs = [int(p) for p in argv[2:]] or [21, 22, 23]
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
