#!/usr/bin/env python3
"""THE PIPE BENCH, LIVE (GS 16.29 "Digi Church", tonelib.DigiChurchProperties: one pipe as an
instrument; native hostsession.cpp's bench). Through the host library in step (ctypes, no device,
--dry), a part on 16.29 --
- its VOICE card's knobs: SCALE, MOUTH, CUT-UP, WINDWAY and PRESSURE among them, each the pipe's
  value as built, none its own;
- as built it is the church organ's Grand Principal 8 alone (19 with that stop only: the same sound);
- each knob turned: the pipe simulated again (waited for), and the sound moved the way a pipe's does
  -- a higher CUT-UP duller (its upper harmonics down against its fundamental), a narrower SCALE
  keener (up), more PRESSURE louder; a setting asked twice is one organ (no second voicing);
- put back (voicing_forget): the sound as built;
- the part moved to another program and back: the other program its own sound, the bench's setting
  kept where the part keeps its knobs.
    python3 examples/pipe_bench_check.py LIVE_EXPORT.nvx
"""
import ctypes
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
KNOBS = ("pipe_scale", "pipe_mouth", "pipe_cutup", "pipe_windway", "pipe_pressure")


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

    def knobs():
        return {k["name"]: k for k in call({"call": "voicing", "row": 0}).get("voicing", {}).get("knobs", [])}

    def settle(sec=60.0):
        """the bench's voicing waited for: the part built again"""
        t0 = time.time()
        while time.time() - t0 < sec:
            render(0.25)
            time.sleep(0.05)
            if time.time() - t0 > 1.0 and not call({"call": "voicing", "row": 0}).get("voicing", {}).get("building"):
                if time.time() - t0 > settle.least:
                    return time.time() - t0
        return sec
    settle.least = 6.0

    # as built: the church organ's Grand Principal 8 alone
    program(0, 19)
    names = call({"call": "stops", "row": 0})["stops"]["names"]
    call({"call": "stops_set", "row": 0, "drawn": [1 if n == "grand principal 8" else 0 for n in names]})
    render(0.5)
    ref = note()
    program(29, 16)
    built = note()
    say(abs(built[0] - ref[0] + 0.0) < 3.0 and abs(built[1] - ref[1]) < 0.5,
        "as built it is the Grand Principal 8 alone: level %+.2f dB of it (the programs' trims apart), its harmonics %+.2f dB"
        % (built[0] - ref[0], built[1] - ref[1]))
    ks = knobs()
    say(all(k in ks for k in KNOBS), "its card has SCALE, MOUTH, CUT-UP, WINDWAY, PRESSURE (%s)" % ", ".join(sorted(ks)))
    if not all(k in ks for k in KNOBS):
        print("the pipe bench: %d wrong" % len(wrong))
        return 1
    for k in KNOBS:
        print("        %-14s %-10s %g .. %g" % (k, ks[k].get("words", ""), ks[k].get("lo", 0), ks[k].get("hi", 0)))
    v0 = {k: ks[k]["v"] for k in KNOBS}

    def turn(name, v):
        call({"call": "voicing_set", "row": 0, "k": ks[name]["k"], "v": v})
        s = settle()
        return note(), s

    (lv, br), s = turn("pipe_cutup", v0["pipe_cutup"] * 1.6)
    say(br < built[1] - 1.0, "CUT-UP x1.6: duller, its upper harmonics %+.1f dB against its fundamental (heard in %.0f s)" % (br - built[1], s))
    call({"call": "voicing_forget", "row": 0, "k": ks["pipe_cutup"]["k"]})
    settle()
    back = note()
    say(abs(back[0] - built[0]) < 0.05 and abs(back[1] - built[1]) < 0.05, "put back: as built (%+.2f dB, %+.2f dB)" % (back[0] - built[0], back[1] - built[1]))
    # (a hair's turn is a hair's change: the bench's pipe a rank of its own, its speech scaled -- no jump from the pipe as built)
    (lv, br), s = turn("pipe_cutup", v0["pipe_cutup"] * 1.01)
    say(abs(lv - built[0]) < 0.5 and abs(br - built[1]) < 0.5, "CUT-UP x1.01: next to as built (%+.2f dB, its harmonics %+.2f dB)" % (lv - built[0], br - built[1]))
    call({"call": "voicing_forget", "row": 0, "k": ks["pipe_cutup"]["k"]})
    settle()
    (lv, br), s = turn("pipe_scale", v0["pipe_scale"] / 1.5)
    say(br > built[1] + 1.0, "SCALE / 1.5: keener, its upper harmonics %+.1f dB (%.0f s)" % (br - built[1], s))
    call({"call": "voicing_forget", "row": 0, "k": ks["pipe_scale"]["k"]})
    settle()
    (lv, br), s = turn("pipe_pressure", v0["pipe_pressure"] * 1.6)
    say(lv > built[0] + 1.0, "PRESSURE x1.6: louder, %+.1f dB (%.0f s)" % (lv - built[0], s))
    # another program and back: its own sound there, the setting here again
    program(0, 19)
    call({"call": "stops_set", "row": 0, "drawn": [1 if n == "grand principal 8" else 0 for n in names]})
    render(0.5)
    other = note()
    say(abs(other[0] - ref[0]) < 0.05 and abs(other[1] - ref[1]) < 0.05,
        "the part on the church organ again: its own principal (%+.2f dB, %+.2f dB of it before)" % (other[0] - ref[0], other[1] - ref[1]))
    d.nv_host_close(h)
    print("the pipe bench: %d wrong" % len(wrong))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
