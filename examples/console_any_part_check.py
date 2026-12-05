#!/usr/bin/env python3
"""A CONSOLE ORGAN ON ANY PART (Ben, 2026-12-04: the Standard kit's part on
channel 10 picked to Audsley's organ, 19.40 -- "only an attack, then an abrupt
end"): the native engine kept ONE list of a console's held keys and pipes, and
the block's sweep tested every pipe against the patch it had in use -- the
first part's -- so a console on any other part had its pipes let go a block
after they spoke. Now each part's own, as live.console[pid].

Through the host library in step (ctypes, no device, --dry), as the app: the
first part and the drum part (channel 10) each picked to 19.40 from the
picker's list, stops drawn through the STOPS card's call (stops_set) and read
back as the card reads them, a key held 2 s on each registration -- it must
sound at 0.25 s (over -80 dB: the fault was silent by then) and
hold (its level at 1.75 s within 10 dB of its level at 0.25 s:
two stops beat a few dB; the fault fell to silence) and the card
must read the stops as set.

    python3 examples/console_any_part_check.py EXPORT.nvx
"""
import ctypes
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

REGISTRATIONS = (["major principal 8"], ["grand viol 8"], ["major principal 8", "grand viol 8"], ["trumpet 8"],
                 ["major flute 8"])


def one(nvx, row, ch):
    """A host, part row picked to 19.40 and played on channel ch: how many wrong."""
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
    av = [b"nvlive", nvx.encode(), b"--cpu", b"--no-pipeline", b"--no-register", b"--reg-sync", b"--no-governor",
          b"--dry"]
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

    def db(x, t):
        y = x[int(t * sr):int((t + 0.25) * sr)]
        return float(10 * np.log10(max(np.mean(y * y), 1e-30)))

    render(0.5)
    pick = next(p["pick"] for p in call({"call": "patches"})["patches"]
                if p["program"] == 19 and p["variation"] == 40 and not p["drums"])
    call({"call": "part_pick", "row": row, "pick": pick})
    for _ in range(240):                    # (the organ built on the builder: until the part has it)
        if call({"call": "parts"})["parts"][row].get("program") == 19:
            break
        render(0.5)
    render(0.5)
    wrong = 0
    names = call({"call": "stops", "row": row})["stops"]["names"]
    if len(names) < 61:
        print("  WRONG row %d: the card reads %d stops, not Audsley's" % (row, len(names)))
        return 1
    for want in REGISTRATIONS:
        call({"call": "stops_set", "row": row, "drawn": [1 if n in want else 0 for n in names]})
        render(0.7)
        got = [n for n, x in zip(names, call({"call": "stops", "row": row})["stops"]["drawn"]) if x]
        d.nv_host_midi(h, bytes([0x90 | ch, 60, 100]), 3)
        x = render(2.0)
        d.nv_host_midi(h, bytes([0x80 | ch, 60, 0]), 3)
        render(1.5)
        a, b = db(x, 0.25), db(x, 1.75)
        ok = got == want and a > -80.0 and b > a - 10.0      # (sounding at 0.25 s, still at 1.75)
        wrong += not ok
        print("  %s row %d ch %2d %-34s card %s, held %.1f -> %.1f dB" % ("ok   " if ok else "WRONG", row, ch + 1,
                                                                          "+".join(want),
                                                                          "as set" if got == want else got, a, b))
    d.nv_host_close(h)
    return wrong


def main(argv):
    nvx = argv[1]
    if len(argv) > 3:                       # (one part, in a process of its own: one host a process)
        return min(one(nvx, int(argv[2]), int(argv[3])), 100)
    import subprocess
    wrong = sum(subprocess.run([sys.executable, os.path.abspath(__file__), nvx, r, c]).returncode
                for r, c in (("0", "0"), ("1", "9")))
    print("console on any part: %d wrong" % wrong)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
