#!/usr/bin/env python3
"""A SYNTH's NATURAL VOICE, LIVE (native/natural.h; the host's natural_set):
through the host library in step (ctypes, no device, --dry), a part on each
first model's synth --
- its natural knobs as the card reads them ("natural"), none its own;
- each turned, the panel moved as the model says and the sound with it:
  strings (50): BOW +1 the spectrum's centroid at least 15% higher, -1 at
  least 15% lower; PLAYERS -1 the second oscillator silent (its level 0) and
  the detune's beating on the fundamental gone (its envelope's swing at
  least 6 dB less); SPREAD +1 the detune x3;
  clarinet (80): BORE +1 the even harmonics up at least 6 dB on the odd;
  HOLES -1 the centroid at least 15% lower;
  brass (62): BELL +1 (a bigger bell) the centroid at least 15% lower; BUZZ +1 higher;
  a hand-set CUTOFF kept under BELL -1 (the resonance moved, the cutoff not);
  bass (38): TONE -1 the centroid lower; PICK +1 (toward the neck) the first 60 ms' centroid lower;
- every one put back (natural_forget ""): the panel the patch's again;
- a session saved with natural knobs set, opened in a new host: the natural
  knobs and the panel as they were.
    python3 examples/natural_voice_live_check.py EXPORT.nvx
"""
import ctypes
import json
import os
import sys
import tempfile
import threading
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
KEY = 60
MK = ("osc1_octave", "osc1_wave", "osc2_octave", "osc2_wave", "osc2_freq", "tune", "sub_wave", "osc1_level",
      "osc2_level", "sub_level", "noise_level", "cutoff", "resonance", "eg_amount", "kb_track", "mode", "res_bass",
      "f_attack", "f_decay", "f_sustain", "f_release", "a_attack", "a_decay", "a_sustain", "a_release")
K = {n: i for i, n in enumerate(MK)}


def main(argv):
    nvx = argv[1]
    import native as N
    d = N.lib()
    vp, cp, ci = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
    d.nv_host_open_args.restype = vp
    d.nv_host_open_args.argtypes = [ci, ctypes.POINTER(cp), cp, ci]
    for f, a in (("nv_host_start", [vp]), ("nv_host_block", [vp]), ("nv_host_rate", [vp]),
                 ("nv_host_render", [vp, vp, vp, ci]), ("nv_host_midi", [vp, ctypes.c_char_p, ci]),
                 ("nv_host_close", [vp]), ("nv_host_session_save", [vp]), ("nv_host_session_load", [vp])):
        getattr(d, f).argtypes = a
    d.nv_ui_watch_new.restype = vp
    d.nv_ui_call.restype = vp
    d.nv_ui_call.argtypes = [vp, vp, cp]
    d.nv_ui_free.argtypes = [vp]
    d.nv_host_set_session_path.argtypes = [vp, cp]
    sess = os.path.join(tempfile.mkdtemp(prefix="natural_"), "session.json")
    with open(sess, "w") as fh:
        fh.write("{}\n")
    bad = 0

    def opened(prog):
        av = [b"nvlive", nvx.encode(), b"--program=%d" % prog, b"--cpu", b"--no-pipeline", b"--no-register",
              b"--reg-sync", b"--no-governor", b"--no-drums", b"--dry"]
        h = d.nv_host_open_args(len(av), (cp * len(av))(*av), ctypes.create_string_buffer(256), 256)
        assert h, "the host refused"
        d.nv_host_set_session_path(h, sess.encode())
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

        def beside(o):
            """a call that waits on the audio thread (a panel read): blocks run beside it"""
            got = []
            t = threading.Thread(target=lambda: got.append(call(o)))
            t.start()
            while t.is_alive():
                render(0.01)
            t.join()
            return got[0]

        def panel():
            s = beside({"call": "synth", "row": 0, "layer": 0})["synth"]
            return np.array(s["pn"]), np.array(s["own"])

        def note(sec=1.6):
            d.nv_host_midi(h, bytes([0x90, KEY, 100]), 3)
            x = render(sec)
            d.nv_host_midi(h, bytes([0x80, KEY, 0]), 3)
            render(1.2)
            return x

        render(1.0)
        panel()                                 # (a first read: the cache filled)
        return h, call, render, beside, panel, note, sr

    f0 = 440.0 * 2 ** ((KEY - 69) / 12.0)

    def centroid(t0, t1):
        def m(x, sr):
            seg = x[int(t0 * sr):int(t1 * sr)]
            s = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) ** 2
            f = np.fft.rfftfreq(len(seg), 1.0 / sr)
            return float((s * f).sum() / (s.sum() + 1e-30))
        return m

    def even_odd(x, sr):
        seg = x[int(0.3 * sr):int(1.3 * sr)]
        s = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), 1 << 18)) ** 2
        f = np.fft.rfftfreq(1 << 18, 1.0 / sr)

        def h(n):
            return s[(f > n * f0 * 0.98) & (f < n * f0 * 1.02)].max()
        return 10 * np.log10(sum(h(n) for n in (2, 4, 6)) / sum(h(n) for n in (1, 3, 5)))

    def beat_swing(x, sr):
        """the fundamental's envelope's swing, dB (the detune's beating)"""
        seg = x[int(0.4 * sr):int(1.6 * sr)]
        n = np.arange(len(seg))
        z = seg * np.exp(-2j * np.pi * f0 * n / sr)
        k = int(0.02 * sr)
        e = np.abs(np.convolve(z, np.ones(k) / k, "valid"))
        e = 20 * np.log10(e + 1e-12)
        return float(np.percentile(e, 95) - np.percentile(e, 5))

    def program(prog, cases, after=None):
        nonlocal bad
        h, call, render, beside, panel, note, sr = opened(prog)
        nat = beside({"call": "natural", "row": 0})["natural"]
        names = [k["name"] for k in nat.get("knobs") or []]
        ok = nat.get("model") is not None and not any(k["own"] for k in nat["knobs"]) and nat["synth"] > 0
        print("program %d: %s (after the %s), knobs %s  %s" % (prog, nat.get("model"), nat.get("instrument"),
                                                              ", ".join(names), "ok" if ok else "WRONG"))
        bad += not ok
        pn0, own0 = panel()
        for label, sets, measure, test, check in cases:
            m0 = measure(note(), sr) if measure else 0.0
            for nm, x in sets:
                call({"call": "natural_set", "row": 0, "name": nm, "x": x})
            render(0.3)
            pn1, own1 = panel()
            m1 = measure(note(), sr) if measure else 0.0
            good = (test is None or test(m0, m1)) and (check is None or check(pn0, pn1))
            print("  %-36s %s  %s" % (label, "%.4g -> %.4g" % (m0, m1) if measure else "(the panel)",
                                       "ok" if good else "WRONG"))
            bad += not good
            call({"call": "natural_forget", "row": 0, "name": ""})
            render(0.3)
            pb, ob = panel()
            if np.abs(pb - pn0).max() > 1e-12 or (ob != own0).any():
                print("     put back: the panel differs at %s  WRONG" % [MK[i] if i < len(MK) else i for i in
                                                                         np.flatnonzero((np.abs(pb - pn0) > 1e-12) | (ob != own0))])
                bad += 1
        if after:
            after(call, render, beside, panel, note, sr, pn0)
        d.nv_host_close(h)

    up = lambda r: (lambda a, b: b > a * r)
    down = lambda r: (lambda a, b: b < a * r)
    whole = centroid(0.3, 1.5)

    program(50, [
        ("BOW +1 (centroid, Hz)", [("bow", 1.0)], whole, up(1.15), None),
        ("BOW -1 (centroid, Hz)", [("bow", -1.0)], whole, down(0.85), None),
        ("PLAYERS -1 (beating swing, dB)", [("players", -1.0)], beat_swing, lambda a, b: b < a - 6.0,
         lambda p0, p1: p1[K["osc2_level"]] == 0.0),
        ("SPREAD +1 (the detune x3)", [("spread", 1.0)], None, None,
         lambda p0, p1: abs((p1[K["osc2_freq"]] - 0.5) - 3 * (p0[K["osc2_freq"]] - 0.5)) < 1e-9),
    ])
    program(80, [
        ("BORE +1 (even on odd, dB)", [("bore", 1.0)], even_odd, lambda a, b: b > a + 6.0, None),
        ("HOLES -1 (centroid, Hz)", [("holes", -1.0)], whole, down(0.85), None),
    ])

    def hand_kept(call, render, beside, panel, note, sr, pn0):
        nonlocal bad
        v = pn0[K["cutoff"]] - 0.1
        call({"call": "synth_set", "row": 0, "layer": 0, "knob": K["cutoff"], "v": v})
        render(0.2)
        call({"call": "natural_set", "row": 0, "name": "bell", "x": -1.0})
        render(0.3)
        p1, o1 = panel()
        good = abs(p1[K["cutoff"]] - v) < 1e-12 and p1[K["resonance"]] > pn0[K["resonance"]] + 0.01
        print("  %-36s cutoff %.4g (set %.4g), resonance %.4g -> %.4g  %s" % (
            "a hand-set CUTOFF under BELL -1", p1[K["cutoff"]], v, pn0[K["resonance"]], p1[K["resonance"]],
            "ok" if good else "WRONG"))
        bad += not good

    program(62, [
        ("BELL +1 (centroid, Hz)", [("bell", 1.0)], whole, down(0.85), None),
        ("BUZZ +1 (centroid, Hz)", [("buzz", 1.0)], whole, up(1.05), None),
    ], hand_kept)
    program(38, [
        ("TONE -1 (centroid, Hz)", [("tone", -1.0)], whole, down(0.9), None),
        ("PICK +1 (first 60 ms' centroid, Hz)", [("pick", 1.0)], centroid(0.0, 0.06), down(0.95), None),
    ])

    # THE SESSION: program 62, BELL -0.6 and a hand-set cutoff, saved; a new host opens it
    h, call, render, beside, panel, note, sr = opened(62)
    pn0, _ = panel()
    cut = pn0[K["cutoff"]] - 0.1
    call({"call": "synth_set", "row": 0, "layer": 0, "knob": K["cutoff"], "v": cut})
    call({"call": "natural_set", "row": 0, "name": "bell", "x": -0.6})
    render(0.3)
    pset, oset = panel()
    d.nv_host_session_save(h)
    d.nv_host_close(h)
    with open(sess) as fh:
        p0 = json.load(fh)["parts"][0]
    h, call, render, beside, panel, note, sr = opened(62)
    d.nv_host_session_load(h)
    render(1.0)
    pl, ol = panel()
    nat = beside({"call": "natural", "row": 0})["natural"]
    x = {k["name"]: k["x"] for k in nat["knobs"]}
    good = (abs(x.get("bell", 0) + 0.6) < 1e-12 and np.abs(pl - pset).max() < 1e-9
            and p0.get("natural", {}).get("bell") == -0.6 and "cutoff" in p0.get("natural_hand", []))
    print("session: saved %s, hand %s; opened again: BELL %.3g, the panel %s  %s" % (
        p0.get("natural"), p0.get("natural_hand"), x.get("bell", 0),
        "as it was" if np.abs(pl - pset).max() < 1e-9 else "differs", "ok" if good else "WRONG"))
    bad += not good
    # (...and the hand-set cutoff still the hand's: BELL moved again leaves it)
    call({"call": "natural_set", "row": 0, "name": "bell", "x": 1.0})
    render(0.3)
    p2, _ = panel()
    good = abs(p2[K["cutoff"]] - cut) < 1e-12
    print("  after it, BELL +1: the hand's cutoff %.4g (set %.4g)  %s" % (p2[K["cutoff"]], cut, "ok" if good else "WRONG"))
    bad += not good
    d.nv_host_close(h)
    print("%d wrong" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
