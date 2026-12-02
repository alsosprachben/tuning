#!/usr/bin/env python3
"""THE ORCHESTRA HIT's SECTIONS AND A LAYERED VARIATION's LAYERS, LIVE
(piano_knobs' _hit; nv_host::layer_knobs; the VOICE card's mixer): through
the host library in step (ctypes, no device, --dry) --
- program 55: its knobs as the card reads them -- each rank's level
  (section1-7, each named by its stop), the timpani's and the cymbal's level
  and switch -- and each moved, the hit rebuilt, the sound moved as it says:
  BASSES -12 dB: the band two octaves under the key (the basses' rank) at
  least 6 dB lower;
  the BASSES' switch (its stop, stops_set): that band at least 10 dB lower;
  TIMPANI off (the ranks and the cymbal off, it +12 dB): its second mode
  SHOWN, not judged -- as fitted it sits some 12 dB under the hit's noise
  bloom at its own frequency, and live's hit is over by 0.4 s (a file's
  rings on): the knob's class is checked exact by piano_knobs_check; CYMBAL off (the ranks off): the share over 5 kHz in the first 0.4 s
  at least 10 dB lower;
- Impact Hit (55, bank 8: the hit, a timpani two octaves down, the
  Orchestra set's bass drum, a brass stab): its four layers named; LAYER 2
  (the timpani) heard alone (the others off), then off: at least 20 dB lower;
  LAYER 1 (the hit) -12 dB, the hit's strings' band (the key's own
  fundamental, first 0.2 s) at least 6 dB lower;
- each put back (voicing_forget, the stop drawn again): as it was.
    python3 examples/hit_knobs_live_check.py EXPORT.nvx
"""
import ctypes
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
KEY = 60


def host(d, nvx, bank=0):
    vp, cp, ci = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
    av = [b"nvlive", nvx.encode(), b"--program=55", b"--cpu", b"--no-pipeline", b"--no-register", b"--reg-sync",
          b"--no-governor", b"--no-drums", b"--dry"] + ([b"--bank=%d" % bank] if bank else [])
    h = d.nv_host_open_args(len(av), (cp * len(av))(*av), ctypes.create_string_buffer(256), 256)
    assert h, "the host refused"
    d.nv_host_start(h)
    return h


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
    bad = 0

    def session(bank, cases):
        nonlocal bad
        h = host(d, nvx, bank)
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

        def hit():
            d.nv_host_midi(h, bytes([0x90, KEY, 110]), 3)
            x = render(0.3)
            d.nv_host_midi(h, bytes([0x80, KEY, 0]), 3)
            x = np.concatenate([x, render(2.2)])
            render(1.0)
            return x

        def avg(measure):
            """measure over eight hits, their powers' mean (the bloom's noise draws differ each: over
            four, a stop's 10 dB could read 9.97 -- 2026-12-02, the same engine)"""
            return 10 * np.log10(np.mean([10 ** (measure(hit(), sr) / 10) for _ in range(8)]))

        def settle(k=None):
            t0, saw = time.time(), False
            while time.time() - t0 < 120:
                render(0.02)
                v = call({"call": "voicing", "row": 0})["voicing"]
                saw = saw or v["building"]
                mine = k is None or any(x["k"] == k and x["own"] for x in v["knobs"])
                if mine and not v["building"] and (saw or k is None or time.time() - t0 > 2.0):
                    render(0.1)
                    return v
            return None

        render(1.0)
        v = call({"call": "voicing", "row": 0})["voicing"]
        have = {k["name"]: k for k in v["knobs"]}
        print("bank %d's knobs: %s" % (bank, ", ".join(
            "%s%s %s" % (k["name"], (" (%s)" % k["label"]) if k.get("label") else "", k["text"]) for k in v["knobs"])))
        for name, expect_names, pre, set_, measure, test in cases:
            info = test is None             # (shown, not counted)
            if expect_names is not None:
                ok = all(n in have for n in expect_names)
                print("  %-34s %s" % ("knobs " + ",".join(expect_names), "ok" if ok else "WRONG"))
                bad += not ok
                if not ok:
                    continue
            unpre = [p(call, have) for p in pre]
            if pre:
                settle()
            m0 = avg(measure)
            undo = set_(call, have)
            settle()
            m1 = avg(measure)
            good = info or test(m0, m1)
            print("  %-34s %.4g -> %.4g  %s" % (name, m0, m1, "(shown)" if info else "ok" if good else "WRONG"))
            bad += not good
            undo(call)
            render(0.1)
            settle()
            back = avg(measure)
            if abs(back - m0) > 2.0 and not info:
                print("     put back: %.4g, plain %.4g  WRONG" % (back, m0))
                bad += 1
            for u in reversed(unpre):
                u(call)
            render(0.1)
            settle()
        d.nv_host_close(h)

    def knob(name, val):
        def set_(call, have):
            call({"call": "voicing_set", "row": 0, "k": have[name]["k"], "v": val})
            return lambda call: call({"call": "voicing_forget", "row": 0, "k": have[name]["k"]})
        return set_

    def stop_off(key=None):
        def set_(call, have):
            st = call({"call": "stops", "row": 0})["stops"]
            names, drawn = st["names"], [int(x) for x in st["drawn"]]
            was = list(drawn)
            for j, n in enumerate(names):
                if key is None or n == key:
                    drawn[j] = 0
            call({"call": "stops_set", "row": 0, "drawn": drawn})
            return lambda call: call({"call": "stops_set", "row": 0, "drawn": was})
        return set_

    def band(t0, t1, a, b):
        """a measure: the energy (dB) between a and b Hz from t0 to t1 s after the key"""
        def m(x, sr):
            seg = x[int(t0 * sr):int(t1 * sr)]
            s = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) ** 2
            f = np.fft.rfftfreq(len(seg), 1.0 / sr)
            return 10 * np.log10(s[(f >= a) & (f < b)].sum() + 1e-30)
        return m

    def peak(hz, t0=0.05, t1=0.8):
        """a measure: the spectrum's height (dB) within 0.5% of hz, t0-t1 s after the key"""
        def m(x, sr):
            seg = x[int(t0 * sr):int(t1 * sr)]
            s = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), 1 << 17))
            f = np.fft.rfftfreq(1 << 17, 1.0 / sr)
            return 20 * np.log10(s[(f > hz * 0.995) & (f < hz * 1.005)].max() + 1e-30)
        return m

    f0 = 440.0 * 2 ** ((KEY - 69) / 12.0)
    bass = band(0.02, 0.25, f0 / 4 * 0.97, f0 / 4 * 1.03)
    # (the timpani's second mode: the key moved by octaves into D2-D3, x1.488 --
    # under the hit's noise bloom by some 10 dB, so heard at its own frequency)
    ring = peak(f0 / 2 * 1.4877)
    cym = band(0.0, 0.4, 5000.0, 20000.0)
    whole = band(0.0, 0.5, 20.0, 20000.0)
    own = band(0.02, 0.2, f0 * 0.97, f0 * 1.03)

    # (the timpani and the cymbal each heard alone: the ranks' stops all off first)
    session(0, [
        ("BASSES -12 dB (2 oct down, dB)", ["section1", "section7", "timpani", "timpani_on", "cymbal", "cymbal_on"], [],
         knob("section1", -12.0), bass, lambda a, b: b < a - 6.0),
        ("BASSES' stop off (dB)", None, [], stop_off("bass"), bass, lambda a, b: b < a - 10.0),
        ("TIMPANI off (its 2nd mode, dB)", None, [stop_off(), knob("cymbal_on", 0.0), knob("timpani", 12.0)],
         knob("timpani_on", 0.0), ring, None),
        ("CYMBAL off (over 5 kHz, dB)", None, [stop_off()], knob("cymbal_on", 0.0), cym, lambda a, b: b < a - 10.0),
    ])
    # (a layer heard alone: the others off first)
    session(8, [
        ("LAYER 2 off (timpani alone, dB)", ["layer1", "layer2", "layer3", "layer4", "layer2_on"],
         [knob("layer1_on", 0.0), knob("layer3_on", 0.0), knob("layer4_on", 0.0)],
         knob("layer2_on", 0.0), whole, lambda a, b: b < a - 20.0),
        ("LAYER 1 -12 dB (the hit, dB)", None, [], knob("layer1", -12.0), own, lambda a, b: b < a - 6.0),
    ])
    print("%d wrong" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
