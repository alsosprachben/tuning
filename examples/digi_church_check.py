#!/usr/bin/env python3
"""DIGI CHURCH, LIVE (GS 16.29: a synth fitted to an organ pipe; sc88_synth.py, native natural.h's pipe
model, hostsession.cpp's nv_pipe_synth_fit). Through the host library in step (ctypes, no device,
--dry), a part on 16.29 --
- it is a synth: its NATURAL VOICE is the organ pipe's (SCALE, MOUTH, CUT-UP, WINDWAY, PRESSURE,
  each at 0: the pipe as built), and its panel is the patch's, no knob its own;
- the patch IS the fit of the pipe as built (examples/digi_church_fit.py's, run again here);
- a pipe knob turned: the pipe simulated again and the panel fitted again (waited for) -- the
  synth's knobs moved and shown as moved, the sound moved the way this pipe's does (a narrower SCALE
  keener, a wider rounder, a lower CUT-UP and less PRESSURE softer); the card says SIMULATING THE PIPE meanwhile;
- a panel knob set by hand stays the hand's through the next fit;
- put back (natural_forget): the patch's panel, the sound as it was;
- another synth organ (16.30) has no pipe knobs.
    python3 examples/digi_church_check.py LIVE_EXPORT.nvx
"""
import ctypes
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
KNOBS = ("pipe_scale", "pipe_mouth", "pipe_windway")
GONE = ("pipe_cutup", "pipe_pressure")       # (they moved the pipe's level alone: hostsession.cpp's BENCH_KNOB)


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
    av = [b"nvlive", nvx.encode(), b"--program=16", b"--cpu", b"--no-pipeline", b"--no-register", b"--reg-sync",
          b"--no-governor", b"--no-drums", b"--dry"]
    h = d.nv_host_open_args(len(av), (cp * len(av))(*av), ctypes.create_string_buffer(256), 256)
    assert h, "the host refused"
    d.nv_host_start(h)
    w = d.nv_ui_watch_new()
    blk, sr = d.nv_host_block(h), d.nv_host_rate(h)
    L = np.zeros(blk, np.float32)
    R = np.zeros(blk, np.float32)
    wrong = []

    def say(ok, what):
        print("  %s %s" % ("ok   " if ok else "WRONG", what))
        if not ok:
            wrong.append(what)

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

    def program(bank, prog):
        d.nv_host_midi(h, bytes([0xB0, 0, bank]), 3)
        d.nv_host_midi(h, bytes([0xB0, 32, 0]), 3)
        d.nv_host_midi(h, bytes([0xC0, prog]), 2)
        for _ in range(60):
            render(0.25)
            time.sleep(0.02)

    def note(key=60, sec=2.0):
        """a held key: its level (dB) and its harmonics 2-8 against its fundamental (dB)"""
        d.nv_host_midi(h, bytes([0x90, key, 100]), 3)
        x = render(sec)[int(0.8 * sr):]
        d.nv_host_midi(h, bytes([0x80, key, 0]), 3)
        render(1.5)
        n = 1 << 18
        s = np.abs(np.fft.rfft(x * np.hanning(len(x)), n))
        f = np.fft.rfftfreq(n, 1.0 / sr)
        i0 = np.argmax(s * ((f > 200) & (f < 330)))
        f0 = f[i0]
        pk = lambda m: np.max(s[(f > m * f0 * 0.97) & (f < m * f0 * 1.03)])
        up = np.sqrt(sum(pk(m) ** 2 for m in range(2, 9)))
        return 20 * np.log10(np.sqrt(np.mean(x * x)) + 1e-12), 20 * np.log10(up / pk(1) + 1e-12)

    def nat():
        return call({"call": "natural", "row": 0}).get("natural", {})

    import moog
    KEYS = list(moog.PANEL)

    def panel():
        # (the panel is read between two blocks: the audio run while it is asked)
        import threading
        box = []
        th = threading.Thread(target=lambda: box.append(call({"call": "synth", "row": 0})))
        th.start()
        while th.is_alive():
            render(0.02)
        th.join()
        sy = box[0].get("synth", {})
        pn, own = sy.get("pn") or [], sy.get("own") or []
        return {KEYS[i]: {"v": pn[i], "own": own[i], "k": i} for i in range(min(len(pn), len(KEYS)))}

    def settle(want, sec=60.0):
        """the fit waited for: `want(panel)` true"""
        t0 = time.time()
        while time.time() - t0 < sec:
            render(0.25)
            time.sleep(0.05)
            if want(panel()):
                render(0.5)
                return time.time() - t0
        return sec

    program(29, 16)
    n0 = nat()
    ks = {k["name"]: k for k in n0.get("knobs") or []}
    say(n0.get("model") == "pipe" and all(k in ks for k in KNOBS) and not any(k in ks for k in GONE) and all(ks[k]["x"] == 0 for k in ks),
        "its natural voice is the organ pipe's: %s, each at 0" % ", ".join(ks))
    p0 = panel()
    if not p0 or "cutoff" not in p0:
        print("   (the panel's knobs: %s)" % str(call({"call": "synth", "row": 0}))[:300])
        print("digi church: 1 wrong")
        return 1
    say(not any(k.get("own") for k in p0.values()), "its panel is the patch's: no knob its own")
    import digi_church_fit as F
    rank = json.load(open(os.path.join(HERE, "ui", "organs", "audsley.json")))["ranks"][F.RANK]
    fit = F.fit(rank)
    off = {k: (v, p0[k]["v"]) for k, v in fit.items() if abs(p0[k]["v"] - v) > 2e-4}
    say(not off, "the patch is the fit of the pipe as built (%d knobs%s)" % (len(fit), ": off " + str(off) if off else ""))
    err = F.error(rank, fit)
    say(max(e for _, e, _ in err) < 3.0, "the fit: %s dB rms by key, the oscillators and ladder computed again in Python"
        % ", ".join("%.1f" % e for _, e, _ in err))
    built = note()
    FIT = ("osc1_wave", "osc2_wave", "osc2_level", "cutoff")
    moved = lambda p: any(abs(p[k]["v"] - p0[k]["v"]) > 1e-6 for k in FIT)

    def turn(name, x):
        call({"call": "natural_set", "row": 0, "name": name, "x": x})
        s = settle(moved)
        return note(), s, panel()

    def back(name):
        call({"call": "natural_forget", "row": 0, "name": name})
        return settle(lambda p: not moved(p), 10.0)

    def show(p):
        return ", ".join("%s %.2f" % (k, p[k]["v"]) for k in FIT + ("kb_track",))
    print("        as built: " + show(p0))
    # (the pipe is its own voicer's -- the toe closed where it would overblow, the mouth no higher than the wind
    #  crosses in time: fluepipe_sim's carried jet -- so CUT-UP up and PRESSURE up soon add nothing; the other way speaks)
    (lv, br), s, p = turn("pipe_scale", -0.6)
    say(moved(p) and br > built[1] + 0.3, "SCALE narrower: fitted again in %.0f s (%s), keener: upper harmonics %+.1f dB against the fundamental"
        % (s, show(p), br - built[1]))
    say(all(p[k].get("own") for k in FIT if abs(p[k]["v"] - p0[k]["v"]) > 1e-6), "the panel shows the fitted knobs as moved")
    back("pipe_scale")
    (lv, br), s, p = turn("pipe_scale", 0.5)
    say(br < built[1] - 1.0, "SCALE wider: rounder, upper harmonics %+.1f dB (%s)" % (br - built[1], show(p)))
    back("pipe_scale")
    b = note()
    say(abs(b[0] - built[0]) < 0.05 and abs(b[1] - built[1]) < 0.05 and not any(k.get("own") for k in panel().values()),
        "put back: the patch's panel, the sound as it was (%+.2f dB, %+.2f dB)" % (b[0] - built[0], b[1] - built[1]))
    lvl = lambda q: abs(q["osc1_level"]["v"] - p0["osc1_level"]["v"]) > 1e-6
    call({"call": "natural_set", "row": 0, "name": "pipe_mouth", "x": -0.6})
    settle(lvl)
    (lv, br), p = note(), panel()
    say(lv < built[0] - 1.0, "MOUTH narrower: softer, %+.1f dB (OSC 1 LEVEL %.2f)" % (lv - built[0], p["osc1_level"]["v"]))
    back("pipe_mouth")
    settle(lambda q: not lvl(q), 10.0)
    call({"call": "natural_set", "row": 0, "name": "pipe_windway", "x": -0.6})
    s = settle(lvl)
    (lv, br), p = note(), panel()
    say(lv < built[0] - 0.5, "WINDWAY narrower: softer, %+.1f dB (OSC 1 LEVEL %.2f)" % (lv - built[0], p["osc1_level"]["v"]))
    # a hand's knob stays the hand's
    call({"call": "synth_set", "row": 0, "knob": p0["cutoff"]["k"], "v": 0.5})
    render(0.5)
    call({"call": "natural_set", "row": 0, "name": "pipe_scale", "x": 0.5})
    settle(lambda q: abs(q["osc1_wave"]["v"] - p["osc1_wave"]["v"]) > 1e-6 or abs(q["osc2_wave"]["v"] - p["osc2_wave"]["v"]) > 1e-6, 20.0)
    render(1.0)
    say(abs(panel()["cutoff"]["v"] - 0.5) < 1e-6, "CUTOFF set by hand stays the hand's through the next fit (%.2f)" % panel()["cutoff"]["v"])
    # the card told while the pipe is simulated, and nothing to tell after (a pipe that does not speak would be
    # told too -- hostlive.h psy_note 2 -- but on this jet every corner of the knobs speaks: none to test with)
    note_of = lambda: nat().get("note", 0)
    call({"call": "natural_set", "row": 0, "name": "pipe_mouth", "x": -0.5})
    first = note_of()
    t0 = time.time()
    while note_of() == 1 and time.time() - t0 < 60:
        render(0.25)
        time.sleep(0.05)
    say(first == 1 and note_of() == 0, "the card says SIMULATING THE PIPE while it is, and nothing after (%d, %d)" % (first, note_of()))
    program(30, 16)
    say(not (nat().get("knobs") or []) or nat().get("model") != "pipe", "another synth organ (16.30) has no pipe knobs")
    d.nv_host_close(h)
    print("digi church: %d wrong" % len(wrong))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
