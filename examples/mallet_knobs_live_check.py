#!/usr/bin/env python3
"""THE MALLETS' KNOBS, LIVE (piano_knobs' _mallet; the host's set_voicing on
a melodic part): through the host library in step (ctypes, no device), a part
on a mallet program (the vibraphone by default) --
- its knobs as the VOICE card reads them, each at its own centre, none its own;
- each turned, the voice rebuilt, and the note moved the way the knob says:
  MALLET hard (x0.2), the strike's centroid up (4%: a bar whose strike one mode carries moves less); soft (x2), down; RING x2, the note's early fall slower (under 0.8 of it: a sum of falls, its fast modes' share moving; dry, no room under it); RESONATOR -20 dB, the
  fundamental down 15 dB and what is over it within 1.5 dB; MOTOR 10 Hz, the
  wheel's pulse at 10 Hz (within 1); DAMPER x4, the fall after key-up slower (under 0.8: the bar's own decay runs under it);
- put back (voicing_forget): the note as it was.
    python3 examples/mallet_knobs_live_check.py EXPORT.nvx [PROGRAM] [KEY]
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
    prog = int(argv[2]) if len(argv) > 2 else 11
    key = int(argv[3]) if len(argv) > 3 else 48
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
    av = [b"nvlive", nvx.encode(), ("--program=%d" % prog).encode(), b"--cpu", b"--no-pipeline",
          b"--no-register", b"--reg-sync", b"--no-governor", b"--no-drums", b"--dry"]
    h = d.nv_host_open_args(len(av), (cp * len(av))(*av), ctypes.create_string_buffer(256), 256)
    assert h, "the host refused"
    d.nv_host_start(h)
    w = d.nv_ui_watch_new()
    blk, sr = d.nv_host_block(h), d.nv_host_rate(h)
    L = np.zeros(blk, np.float32)
    R = np.zeros(blk, np.float32)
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

    def strike(hold=3.0, after=2.0, wheel=0):
        d.nv_host_midi(h, bytes([0xB0, 1, wheel]), 3)
        render(0.05)
        d.nv_host_midi(h, bytes([0x90, key, 100]), 3)
        x = render(hold)
        d.nv_host_midi(h, bytes([0x80, key, 0]), 3)
        x = np.concatenate([x, render(after)])
        d.nv_host_midi(h, bytes([0xB0, 1, 0]), 3)
        render(2.0)
        return x.astype(np.float64)

    def band_db(x, hz, a=0.0, b=0.15):
        y = x[int(a * sr):int(b * sr)]
        y = y * np.hanning(len(y))
        s = np.abs(np.fft.rfft(y, 1 << 17)) ** 2
        f = np.fft.rfftfreq(1 << 17, 1.0 / sr)
        m = (f > hz * 0.97) & (f < hz * 1.03)
        return float(10 * np.log10(max(s[m].sum(), 1e-30)))

    def spec(x, a=0.0, b=0.15):
        y = x[int(a * sr):int(b * sr)]
        y = y * np.hanning(len(y))
        return np.fft.rfftfreq(1 << 17, 1.0 / sr), np.abs(np.fft.rfft(y, 1 << 17)) ** 2

    def upper(x):
        """the strike's centroid, Hz, over its first 150 ms -- wherever its modes are"""
        f, s = spec(x)
        return float((s * f).sum() / max(1e-30, s.sum()))

    def over(x):
        """everything over 1.5 times the note, dB: the modes the resonator leaves"""
        f, s = spec(x)
        return float(10 * np.log10(max(s[f > 1.5 * f0].sum(), 1e-30)))

    def fund(x):
        return band_db(x, f0)

    def env(x):
        e = np.sqrt(np.convolve(x * x, np.ones(int(0.01 * sr)) / int(0.01 * sr), "same")) + 1e-12
        return 20 * np.log10(e / e.max())

    def level(x, a, b):
        y = x[int(a * sr):int(b * sr)]
        return float(10 * np.log10(max(np.mean(y * y), 1e-30)))

    def ring(x):
        """the note's early fall, dB/s, 0.05 to 0.35 s (dry: --dry, no room's tail
        under it)"""
        return (level(x, 0.05, 0.1) - level(x, 0.3, 0.35)) / 0.25

    def release(x, hold=3.0):
        """dB the note falls after its key comes up, over a quarter of the voice's
        own damper time (0.3-1.5 s: a chime's damper is slow)"""
        span = min(1.5, max(0.3, 0.25 * have["damper"]["v"])) if "damper" in have else 0.5
        return level(x, hold - 0.1, hold) - level(x, hold + span - 0.1, hold + span)

    def pulse(x):
        """the held note's level swing's rate, Hz (0.5-2.5 s)"""
        e = np.sqrt(np.convolve(x * x, np.ones(int(0.01 * sr)) / int(0.01 * sr), "same"))[int(0.5 * sr):int(2.5 * sr)]
        e = np.log(e + 1e-12)
        e = e - np.polyval(np.polyfit(np.arange(len(e)), e, 1), np.arange(len(e)))
        s = np.abs(np.fft.rfft(e * np.hanning(len(e)), 1 << 18))
        f = np.fft.rfftfreq(1 << 18, 1.0 / sr)
        m = (f > 0.7) & (f < 15.0)
        return float(f[m][np.argmax(s[m])])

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
    ok = "mallet" in have and "ring" in have and not any(k["own"] for k in v["knobs"])
    print("program %d's knobs:" % prog, ", ".join("%s %s [%s..%s]" % (k["name"], k["text"], k["lo"], k["hi"])
                                                 for k in v["knobs"]), "ok" if ok else "WRONG")
    bad += not ok

    def case(name, knob, val, measure, expect, wheel=0):
        nonlocal bad
        if knob not in have:
            return
        m0 = measure(strike(wheel=wheel))
        call({"call": "voicing_set", "row": 0, "k": have[knob]["k"], "v": val})
        vv, took = settle(have[knob]["k"])
        own = [x for x in vv["knobs"] if x["k"] == have[knob]["k"]][0]
        m1 = measure(strike(wheel=wheel))
        good = took is not None and own["own"] and expect(m0, m1)
        print("%-24s rebuilt in %s s, at %s: %.4g -> %.4g  %s" % (
            name, "%.1f" % took if took is not None else "never", own["text"], m0, m1, "ok" if good else "WRONG"))
        bad += not good
        call({"call": "voicing_forget", "row": 0, "k": -1})
        render(0.1)
        settle()
        back = measure(strike(wheel=wheel))
        if abs(back - m0) > 0.3 * max(abs(m1 - m0), 1e-9) and abs(back - m0) > 0.02 * max(abs(m0), 1e-9):
            print("   put back: %.4g, plain %.4g  WRONG" % (back, m0))
            bad += 1

    case("MALLET x0.2 (centroid)", "mallet", 0.2, upper, lambda a, b: b > 1.04 * a)
    case("MALLET x2 (centroid)", "mallet", 2.0, upper, lambda a, b: b < a)
    case("RING x2 (fall, dB/s)", "ring", 2.0, ring, lambda a, b: b < 0.8 * a)
    case("RESONATOR -20 (fund.)", "resonator", -20.0, fund, lambda a, b: b < a - 15.0)
    case("RESONATOR -20 (over)", "resonator", -20.0, over, lambda a, b: abs(b - a) < 1.5)
    case("MOTOR 10 Hz (pulse)", "motor", 10.0, pulse, lambda a, b: abs(b - 10.0) < 1.0, wheel=127)
    case("DAMPER x4 (release)", "damper", 4.0 * have["damper"]["v"] if "damper" in have else 1.0, release,
         lambda a, b: b < 0.8 * a)
    print("%d wrong" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
