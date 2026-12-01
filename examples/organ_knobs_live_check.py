#!/usr/bin/env python3
"""THE PIPE ORGAN'S KNOBS, LIVE (piano_knobs' _pipe_organ; the host's
set_voicing on its organ's copy, nv_voice_organ): through the host library in
step (ctypes, no device, --dry), a part on the church organ (19) --
- its knobs as the VOICE card reads them (WIND, GROOVE, the Tremulant's
  depth on VIBRATO's index and speed on TREMOLO's), none its own;
- each turned, the organ's copy made again, and the sound moved the way the
  knob says:
  TREMULANT SPEED x1.25: the Swell's gamba with the Tremulant drawn, a held
  note -- its level's swing 1.25 times as fast (within 10%);
  TREMULANT DEPTH x2: the same -- its level's swing (the detrended log
  envelope's spread) at least 1.3 times as deep (the pressure's swing
  doubles; the pipes answer it through their own level law, and the
  regulator restores the mean, so the level's moves less);
  WIND x8: the Hauptwerk's principals and mixture drawn, a held note, then a
  chord under it on the same chest -- the held note's dip as the chord takes
  its wind at least 3 times the plain one's, and over 3 cents;
  GROOVE x0.48: the whole Hauptwerk on one key -- its pitch at least 1 cent
  flatter (a smaller pallet starving the groove);
- put back (voicing_forget): as it was.
    python3 examples/organ_knobs_live_check.py EXPORT.nvx
"""
import ctypes
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

HW = ('principal 8', 'octave 4', 'super octave 2', 'quint 2-2/3', 'mixture III')
HW_ALL = HW + ('principal 16', 'quint 5-1/3', 'trumpet 8')
TREM = ('gamba 8', 'tremulant')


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
    av = [b"nvlive", nvx.encode(), b"--program=19", b"--cpu", b"--no-pipeline", b"--no-register", b"--reg-sync",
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

    def peak(x, f0, span=0.03):
        """the strongest peak's frequency within f0 x (1 +- span), parabolic"""
        n = 1 << 20
        s = np.abs(np.fft.rfft(x * np.hanning(len(x)), n))
        f = np.fft.rfftfreq(n, 1.0 / sr)
        m = np.flatnonzero((f > f0 * (1 - span)) & (f < f0 * (1 + span)))
        i = m[np.argmax(s[m])]
        a, b, c = np.log(s[i - 1:i + 2] + 1e-30)
        return float(f[i] + 0.5 * (a - c) / (a - 2 * b + c) * (f[1] - f[0]))

    def env_db(x):
        n = int(0.01 * sr)
        e = 20 * np.log10(np.sqrt(np.convolve(x * x, np.ones(n) / n, "same")) + 1e-12)
        return e - np.polyval(np.polyfit(np.arange(len(e)), e, 1), np.arange(len(e)))

    def held(key, sec):
        d.nv_host_midi(h, bytes([0x90, key, 100]), 3)
        x = render(sec)
        d.nv_host_midi(h, bytes([0x80, key, 0]), 3)
        render(2.0)
        return x

    def trem_rate():
        draw(TREM)
        e = env_db(held(60, 4.0)[int(1.0 * sr):int(3.8 * sr)])
        s = np.abs(np.fft.rfft(e * np.hanning(len(e)), 1 << 18))
        f = np.fft.rfftfreq(1 << 18, 1.0 / sr)
        m = (f > 2.0) & (f < 12.0)
        return float(f[m][np.argmax(s[m])])

    def trem_depth():
        draw(TREM)
        return float(np.std(env_db(held(60, 4.0)[int(1.0 * sr):int(3.8 * sr)])))

    # (the held note and a chord on its chest whose pipes speak nowhere near it)
    HELD = 69
    f_eq = lambda k: 440.0 * 2 ** ((k - 69) / 12.0)
    chord = [k for k in range(36, 62)
             if all(abs(m * f_eq(k) / f_eq(HELD) - 1.0) > 0.025 for m in range(1, 40))][:8]

    def dip():
        """the held note's pitch, cents, as the chord under it takes the wind"""
        draw(HW)
        d.nv_host_midi(h, bytes([0x90, HELD, 100]), 3)
        a = render(1.5)[int(0.5 * sr):]
        for k in chord:
            d.nv_host_midi(h, bytes([0x90, k, 100]), 3)
        b = render(1.5)[int(0.3 * sr):int(1.3 * sr)]
        for k in chord + [HELD]:
            d.nv_host_midi(h, bytes([0x80, k, 0]), 3)
        render(2.0)
        fa = peak(a, f_eq(HELD), 0.04)       # (the rig's A: live plays at its own, not the organ's Chorton)
        fb = peak(b, fa, 0.01)
        return 1200.0 * np.log2(fb / fa)

    def full_key():
        """one key's pitch, Hz, under the whole Hauptwerk"""
        draw(HW_ALL)
        x = held(60, 2.0)[int(0.8 * sr):int(1.8 * sr)]
        return peak(x, f_eq(60), 0.04)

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
    ok = set(have) == {"wind", "groove", "vibrato", "tremolo"} and not any(k["own"] for k in v["knobs"])
    print("program 19's knobs:", ", ".join("%s %s [%.3g..%.3g]" % (k["name"], k["text"], k["lo"], k["hi"])
                                          for k in v["knobs"]), "ok" if ok else "WRONG")
    bad += not ok
    print("  (the chord under A4: %s)" % chord)

    def case(name, knob, ratio, measure, expect):
        nonlocal bad
        m0 = measure()
        call({"call": "voicing_set", "row": 0, "k": have[knob]["k"], "v": ratio * have[knob]["v"]})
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
        if abs(back_ - m0) > 0.3 * max(abs(m1 - m0), 1e-9) and abs(back_ - m0) > 0.02 * max(abs(m0), 1e-9):
            print("     put back: %.4g, plain %.4g  WRONG" % (back_, m0))
            bad += 1

    case("TREMULANT SPEED x1.25 (Hz)", "tremolo", 1.25, trem_rate, lambda a, b: abs(b / a - 1.25) < 0.125)
    case("TREMULANT DEPTH x2 (dB spread)", "vibrato", 2.0, trem_depth, lambda a, b: b > 1.3 * a)
    case("WIND x8 (held note's dip, c)", "wind", 8.0, dip, lambda a, b: b < 3.0 * a and b < -3.0)
    case("GROOVE x0.48 (one key, Hz)", "groove", 0.48, full_key, lambda a, b: 1200 * np.log2(b / a) < -1.0)
    d.nv_host_close(h)
    print("%d wrong" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
