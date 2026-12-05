#!/usr/bin/env python3
"""KEYBOARDS AS PARTS (Ben, 2026-12-04, "plan 3": Audsley's console played the
Wurlitzer's way -- a part a keyboard, each on its own channel with its own
STOPS card -- still one organ: one wind, the couplers, a pipe once).

Through the host library in step (ctypes, no device, --dry), as the app:
  - part 1 picked to 19.40 on channel 1: the console's owner, the First Organ;
    its card lists the First's tabs and the couplers onto it, ALL the jamb;
  - a layer of it (the same organ) joins as the Second, on channel 2 its own;
    its card the Second's tabs and couplers onto it;
  - a Second stop drawn on its card sounds from channel 2, not from 1 -- until
    "II.1 to I"/"II.2 to I" is drawn on part 1's card;
  - every stop retired: both silent (a console's empty registration);
  - the keyboard part muted: its keyboard silent; unmuted: back;
  - its LEVEL and KEY turned: the console's (the first part's) move, both keyboards;
  - session written and read again: the keyboard part still the Second;
  - the keyboard part picked to the piano: it leaves, plays the piano on 2.

    python3 examples/console_parts_check.py EXPORT.nvx
"""
import ctypes
import json
import os
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)


class Host:
    def __init__(self, nvx, extra=(), session=None, load=False):
        import native as N
        d = self.d = N.lib()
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
        av = [b"nvlive", nvx.encode(), b"--cpu", b"--no-pipeline", b"--no-register", b"--reg-sync",
              b"--no-governor", b"--dry"] + [x.encode() for x in extra]
        if "--gpu" in extra or any(x.startswith("--gpu-") for x in extra):     # (a device's GPU: --cpu left out)
            av = [a for a in av if a not in (b"--cpu", b"--gpu")]
        self.h = d.nv_host_open_args(len(av), (cp * len(av))(*av), ctypes.create_string_buffer(256), 256)
        assert self.h, "the host refused"
        if session:                             # (the app's: its session's path, read at the start)
            d.nv_host_set_session_path.argtypes = [vp, cp]
            d.nv_host_set_session_path(self.h, session.encode())
            if load:
                d.nv_host_session_load.argtypes = [vp]
                d.nv_host_session_load(self.h)
        d.nv_host_start(self.h)
        self.w = d.nv_ui_watch_new()
        self.blk, self.sr = d.nv_host_block(self.h), d.nv_host_rate(self.h)
        self.L = np.zeros(self.blk, np.float32)
        self.R = np.zeros(self.blk, np.float32)

    def call(self, o):
        p = self.d.nv_ui_call(self.h, self.w, json.dumps(o).encode())
        r = json.loads(ctypes.string_at(p).decode())
        self.d.nv_ui_free(p)
        return r

    def render(self, sec):
        out = []
        for _ in range(max(1, int(sec * self.sr) // self.blk)):
            self.d.nv_host_render(self.h, self.L.ctypes.data, self.R.ctypes.data, self.blk)
            out.append(self.L + self.R)
        return np.concatenate(out).astype(np.float64)

    def parts(self):
        return self.call({"call": "parts"})["parts"]

    def until(self, test, sec=120):
        for _ in range(int(sec / 0.5)):
            if test():
                return True
            self.render(0.5)
        return False

    def held(self, ch, note=60, sec=1.5):
        """a key held on channel ch: its level, dB, from 0.25 s to sec"""
        self.d.nv_host_midi(self.h, bytes([0x90 | ch, note, 100]), 3)
        x = self.render(sec)
        self.d.nv_host_midi(self.h, bytes([0x80 | ch, note, 0]), 3)
        self.render(1.5)
        y = x[int(0.25 * self.sr):]
        return float(10 * np.log10(max(np.mean(y * y), 1e-30)))

    def tabs(self, row, all_=False):
        st = self.call({"call": "stops", "row": row, "all": int(all_)})["stops"]
        names = st["names"]
        return st, names, [names[i] for line in st["rows"] for g in line for i in g]

    def draw(self, row, names, on):
        self.call({"call": "stops_set", "row": row, "drawn": [1 if n in on else 0 for n in names]})
        self.render(0.5)


SESSION = os.path.join(tempfile.mkdtemp(), "session.json")


def reload(nvx, path):
    """a host reading the session: part 2 still the Second, sounding its stop from channel 2"""
    H = Host(nvx, ["--no-drums"], session=path, load=True)
    ok = H.until(lambda: len(H.parts()) > 1 and H.parts()[1].get("program") == 19 and H.parts()[0].get("program") == 19)
    H.render(1.0)
    p1 = H.parts()[1]
    _, names, _ = H.tabs(1)
    drawn = H.call({"call": "stops", "row": 1})["stops"]["drawn"]
    on = {n for n, x in zip(names, drawn) if x}
    l2 = H.held(1)
    good = ok and p1.get("joined") == 0 and p1.get("keyboard") == 1 and "geigenprincipal 8" in on and l2 > -70
    print("  %s the session read again: part 2 the Second, its stops %s, channel 2 %.1f dB"
          % ("ok   " if good else "WRONG", sorted(on), l2))
    H.d.nv_host_close(H.h)
    return 0 if good else 1


def main(argv):
    nvx = argv[1]
    if "--reload" in argv:
        return reload(nvx, argv[argv.index("--reload") + 1])
    import tonelib as T
    O = T.AudsleyOrganProperties
    div = O.rank_divisions
    first = {n for n, d in div.items() if d in O.keyboards[0][1]}
    second = {n for n, d in div.items() if d in O.keyboards[1][1]}
    cpl_to = {c[0]: c[2] for c in O.couplers}
    wrong = 0

    def want(ok, what):
        nonlocal wrong
        wrong += not ok
        print("  %s %s" % ("ok   " if ok else "WRONG", what))

    H = Host(nvx, ["--no-drums"], session=SESSION)
    H.render(0.5)
    pick = next(p["pick"] for p in H.call({"call": "patches"})["patches"]
                if p["program"] == 19 and p["variation"] == 40 and not p["drums"])
    H.call({"call": "part_pick", "row": 0, "pick": pick})
    H.until(lambda: H.parts()[0].get("program") == 19)
    H.call({"call": "part_set", "row": 0, "channel": 0})
    H.render(0.5)
    p0 = H.parts()[0]
    want(p0.get("keyboard") == 0 and "joined" not in p0, "part 1 on 19.40: the console's own, the First (%s)"
         % {k: p0.get(k) for k in ("keyboard", "joined")})
    st, names, shown = H.tabs(0)
    exp = [n for n in shown if not (n in first or cpl_to.get(n) == 0)]
    want(not exp and shown, "part 1's card: the First's tabs and couplers onto it (%d tabs%s)"
         % (len(shown), ", strangers %s" % exp if exp else ""))
    _, _, every = H.tabs(0, True)
    want(len(every) == len(names), "ALL: the whole jamb (%d of %d)" % (len(every), len(names)))
    H.tabs(0)                                   # (the card back to its keyboard)

    # A LAYER (the same organ) JOINS: the Second, then its own channel
    H.call({"call": "part_layer", "row": 0})
    H.until(lambda: len(H.parts()) > 1)
    H.render(0.5)
    H.call({"call": "part_set", "row": 1, "channel": 1})
    H.render(0.5)
    p1 = H.parts()[1]
    want(p1.get("joined") == 0 and p1.get("keyboard") == 1, "a layer of it joins: the Second, on channel 2 (%s)"
         % {k: p1.get(k) for k in ("keyboard", "joined", "channel")})
    want(H.parts()[0].get("keyboards", [None])[:2] == [0, 1], "part 1's keyboards: channel 1, channel 2 (%s)"
         % H.parts()[0].get("keyboards"))
    _, _, shown1 = H.tabs(1)
    exp = [n for n in shown1 if not (n in second or cpl_to.get(n) == 1)]
    want(not exp and shown1, "part 2's card: the Second's tabs and couplers onto it (%d tabs%s)"
         % (len(shown1), ", strangers %s" % exp if exp else ""))

    # A SECOND STOP: from channel 2, not from 1 -- until coupled
    H.draw(1, names, {"geigenprincipal 8"})
    a2, a1 = H.held(1), H.held(0)
    want(a2 > -70 and a1 < -100, "Geigenprincipal alone: channel 2 %.1f dB, channel 1 %.1f dB" % (a2, a1))
    H.draw(0, names, {"geigenprincipal 8", "II.1 to I", "II.2 to I"})
    c1 = H.held(0)
    want(c1 > -70, "...II to I drawn on part 1's card: channel 1 %.1f dB" % c1)
    H.draw(0, names, set())
    e1, e2 = H.held(0), H.held(1)
    want(e1 < -100 and e2 < -100, "every stop retired: silent (%.1f, %.1f dB)" % (e1, e2))
    H.draw(0, names, {"major principal 8", "geigenprincipal 8"})
    H.call({"call": "part_set", "row": 1, "muted": 1})
    H.render(0.3)
    m2, m1 = H.held(1), H.held(0)
    want(m2 < -100 and m1 > -70, "part 2 muted: channel 2 %.1f dB, channel 1 %.1f dB" % (m2, m1))
    H.call({"call": "part_set", "row": 1, "muted": 0})
    H.render(0.3)
    u2 = H.held(1)
    want(u2 > -70, "unmuted: channel 2 %.1f dB" % u2)

    # LEVEL AND KEY: a keyboard part's are its console's -- the first part's, which every keyboard plays at
    H.call({"call": "part_set", "row": 1, "level_db": -12})
    H.render(0.5)
    v2, v1 = H.held(1), H.held(0)
    ps = H.parts()
    want(abs((v2 - u2) + 12) < 1 and abs((v1 - m1) + 12) < 1 and ps[0].get("level_db") == -12
         and ps[1].get("level_db") == -12, "part 2's LEVEL -12: the console's, both keyboards %+.1f, %+.1f dB (%s)"
         % (v2 - u2, v1 - m1, [p.get("level_db") for p in ps[:2]]))
    H.call({"call": "part_set", "row": 1, "level_db": 0, "transpose": 12})
    H.render(0.5)
    ps = H.parts()
    want(ps[0].get("transpose") == 12 and ps[1].get("transpose") == 12 and ps[0].get("level_db") == 0,
         "part 2's KEY +12: the console's (%s)" % [(p.get("level_db"), p.get("transpose")) for p in ps[:2]])
    H.call({"call": "part_set", "row": 0, "transpose": 0})
    H.render(0.5)

    # THE SESSION: written, then read again by a host of its own (--reload)
    H.d.nv_host_session_save.argtypes = [ctypes.c_void_p]
    H.d.nv_host_session_save(H.h)
    sparts = json.load(open(SESSION)).get("parts", [])
    want(len(sparts) >= 2 and sparts[1].get("keyboard") == 1, "the session: part 2 the Second (%s)"
         % [{k: p.get(k) for k in ("program", "bank", "channel", "keyboard")} for p in sparts])
    import shutil
    import subprocess
    again = SESSION + ".again.json"
    shutil.copy(SESSION, again)
    r = subprocess.run([sys.executable, os.path.abspath(__file__), nvx, "--reload", again], capture_output=True,
                       text=True)
    print("\n".join(x for x in r.stdout.splitlines() if x.startswith("  ")))
    wrong += r.returncode != 0

    # LEAVING: part 2 picked to the piano
    H.call({"call": "part_pick", "row": 1, "pick": 0})
    H.until(lambda: H.parts()[1].get("program") == 0)
    H.render(0.5)
    p1 = H.parts()[1]
    l2 = H.held(1)
    want("joined" not in p1 and l2 > -70, "part 2 picked to the piano: its own again, channel 2 %.1f dB (%s)"
         % (l2, {k: p1.get(k) for k in ("program", "keyboard", "joined")}))
    want(all(c < 0 for c in H.parts()[0].get("keyboards", [])[1:]), "part 1's keyboards: its own alone (%s)"
         % H.parts()[0].get("keyboards"))
    H.d.nv_host_close(H.h)
    print("keyboards as parts: %d wrong" % wrong)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
