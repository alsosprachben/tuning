#!/usr/bin/env python3
"""THE HARMONIUM'S KNOBS, LIVE (piano_knobs' _harmonium; the host's
set_voicing on its organ's copy, nv_voice_organ): through the host library in
step (ctypes, no device, --dry), a part on the harmonium (20) --
- its knobs as the VOICE card reads them, none its own;
- each turned, the organ's copy made again, and the sound moved the way the
  knob says:
  RESERVOIR x4 / x0.25: a full chord with the speaking stops drawn and CC11
  high -- the reeds draw more than the pumps give, so the reservoir empties
  and the wind sags to what the pumps hold; a bigger reservoir holds the
  first wind longer: the chord's level 0.5-1 s on up 3 dB, a smaller one
  down 2 dB;
  TREMOLO x1.8: the Tremolo stop drawn, a held note -- its level's swing
  1.8 times as fast (within 10%);
  METAPHONE x0.4: the back stops and both Metaphones drawn, a held chord --
  the share over 2 kHz down 2 dB (a heavier felt);
- put back (voicing_forget): as it was.
    python3 examples/harmonium_knobs_live_check.py EXPORT.nvx
"""
import ctypes
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

OFF = ('tremolo', 'percussion', 'prolong', 'grand', 'expression', 'sourdine', 'metaphone', 'forte')


def main(argv):
    nvx = argv[1]
    import native as N
    import tonelib as T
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
    av = [b"nvlive", nvx.encode(), b"--program=20", b"--cpu", b"--no-pipeline", b"--no-register", b"--reg-sync",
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
    host = T.ReedOrganFreeProperties
    back = {r[0] for r in host.stop_ranks if getattr(T.harmonium_stop_class(host, r), 'box_back', False)}
    speaking = [0 if n.startswith(OFF) else 1 for n in names]
    with_trem = [1 if n in ('cor anglais 1', 'flute 1', 'tremolo') else 0 for n in names]
    with_meta = [1 if (n in back or n.startswith('metaphone')) else 0 for n in names]
    no_meta = [1 if n in back else 0 for n in names]

    def level(x, a, b):
        y = x[int(a * sr):int(b * sr)]
        return float(10 * np.log10(max(np.mean(y * y), 1e-30)))

    def play(keys, sec, cc11=110, rest=1.0):
        d.nv_host_midi(h, bytes([0xB0, 11, cc11]), 3)
        render(rest)
        for k in keys:
            d.nv_host_midi(h, bytes([0x90, k, 100]), 3)
        x = render(sec)
        for k in keys:
            d.nv_host_midi(h, bytes([0x80, k, 0]), 3)
        render(3.0)
        return x[int(np.argmax(np.abs(x) > 1e-3 * np.abs(x).max())):]

    def sag(drawn):
        call({"call": "stops_set", "row": 0, "drawn": drawn})
        render(0.3)
        # (every measure with the same history: a knob's rebuild makes the chest
        # anew, full, where a plain one carries the last chord's -- so a chord
        # first, the pumps' time to refill, then the one measured)
        keys = [36, 43, 48, 55, 60, 64, 67, 72]
        play(keys, 2.0, rest=1.0)
        return level(play(keys, 2.0, rest=8.0), 0.5, 1.0)

    def swing(drawn):
        """the held note's level swing's rate, Hz"""
        call({"call": "stops_set", "row": 0, "drawn": drawn})
        render(0.3)
        x = play([60], 3.5, 64)
        n = int(0.01 * sr)
        e = np.log(np.sqrt(np.convolve(x * x, np.ones(n) / n, "same"))[int(0.8 * sr):int(3.3 * sr)] + 1e-12)
        e = e - np.polyval(np.polyfit(np.arange(len(e)), e, 1), np.arange(len(e)))
        s = np.abs(np.fft.rfft(e * np.hanning(len(e)), 1 << 18))
        f = np.fft.rfftfreq(1 << 18, 1.0 / sr)
        m = (f > 1.5) & (f < 15.0)
        return float(f[m][np.argmax(s[m])])

    def highs(drawn):
        call({"call": "stops_set", "row": 0, "drawn": drawn})
        render(0.3)
        x = play([60, 64, 67], 2.0, 80)[int(0.3 * sr):int(1.8 * sr)]
        x = x * np.hanning(len(x))
        s = np.abs(np.fft.rfft(x)) ** 2
        f = np.fft.rfftfreq(len(x), 1.0 / sr)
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
    ok = set(have) == {"reservoir", "tremolo", "metaphone"} and not any(k["own"] for k in v["knobs"])
    print("program 20's knobs:", ", ".join("%s %s [%s..%s]" % (k["name"], k["text"], k["lo"], k["hi"])
                                          for k in v["knobs"]), "ok" if ok else "WRONG")
    bad += not ok

    def case(name, knob, ratio, measure, expect):
        nonlocal bad
        m0 = measure()
        call({"call": "voicing_set", "row": 0, "k": have[knob]["k"], "v": ratio * have[knob]["v"]})
        vv, took = settle(have[knob]["k"])
        own = [x for x in vv["knobs"] if x["k"] == have[knob]["k"]][0]
        m1 = measure()
        good = took is not None and own["own"] and expect(m0, m1)
        print("  %-28s rebuilt in %s s, at %s: %.4g -> %.4g  %s" % (
            name, "%.1f" % took if took is not None else "never", own["text"], m0, m1, "ok" if good else "WRONG"))
        bad += not good
        call({"call": "voicing_forget", "row": 0, "k": -1})
        render(0.1)
        settle()
        back_ = measure()
        if abs(back_ - m0) > 0.3 * max(abs(m1 - m0), 1e-9) and abs(back_ - m0) > 0.02 * max(abs(m0), 1e-9):
            print("     put back: %.4g, plain %.4g  WRONG" % (back_, m0))
            bad += 1

    case("RESERVOIR x4 (chord, dB)", "reservoir", 4.0, lambda: sag(speaking), lambda a, b: b > a + 3.0)
    case("RESERVOIR x0.25 (chord, dB)", "reservoir", 0.25, lambda: sag(speaking), lambda a, b: b < a - 2.0)
    case("TREMOLO x1.8 (swing, Hz)", "tremolo", 1.8, lambda: swing(with_trem), lambda a, b: abs(b / a - 1.8) < 0.18)
    m_on = highs(with_meta)
    m_off = highs(no_meta)
    print("  (the Metaphone drawn: over 2 kHz %.1f dB, not drawn %.1f)" % (m_on, m_off))
    case("METAPHONE x0.4 (over 2 kHz, dB)", "metaphone", 0.4, lambda: highs(with_meta), lambda a, b: b < a - 2.0)
    d.nv_host_close(h)
    print("%d wrong" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
