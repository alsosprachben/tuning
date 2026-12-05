#!/usr/bin/env python3
"""A USER ORGAN PLAYABLE (Ben, 2026-12-04: "continue with organ building" -- the
host step before the builder card): an organ described by JSON
(organ_construct.describe_organ), kept in organs.json beside the session, built
on the device on a built-in organ's frame (nv_uorgan_build), picked on a part
like any patch, with its STOPS card and its place in the session.

Through the host library in step (ctypes, no device, --dry), as the app, one
host a process:
  same     Audsley's own description saved as an organ on his frame (19.40) and
           picked: its card the same tabs as 19.40's, a key held on a
           registration sounding as on 19.40 itself (a host of its own);
  trimmed  his organ less its Trumpet, its Grand Viol renamed "my viol 8": the
           card lists exactly its stops; "my viol 8" drawn sounds, nothing
           drawn is silent; the part named as the organ;
  session  written: the part's "organ" its id, organs.json beside it; read
           again by a host of its own: the same organ, its stops as drawn,
           sounding;
  delete   organ_delete: gone from the list and the picker.

    python3 examples/user_organ_check.py EXPORT.nvx
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "examples"))

REG = {"major flute 8"}     # (one stop: two beat, a few dB from one take to the next)


def describe():
    import organ_construct as OC
    return json.loads(OC.organ_json("audsley"))


def trimmed(d):
    d = json.loads(json.dumps(d))
    ren = {"grand viol 8": "my viol 8"}
    d["stops"] = [dict(s, name=ren.get(s["name"], s["name"])) for s in d["stops"] if s["name"] != "trumpet 8"]
    d["stop_rows"] = [[ren.get(n, n) for n in r if n != "trumpet 8"] for r in d["stop_rows"]]
    d["crescendo_order"] = [ren.get(n, n) for n in d["crescendo_order"] if n != "trumpet 8"]
    return d


def host(nvx, session, load=False):
    from console_parts_check import Host
    return Host(nvx, ["--no-drums"], session=session, load=load)


def play(H, row, on, sec=2.0):
    """registration on drawn through the card, a key held: (level dB, the render)"""
    st = H.call({"call": "stops", "row": row})["stops"]
    H.call({"call": "stops_set", "row": row, "drawn": [1 if n in on else 0 for n in st["names"]]})
    H.render(0.7)
    H.d.nv_host_midi(H.h, bytes([0x90, 60, 100]), 3)
    x = H.render(sec)
    H.d.nv_host_midi(H.h, bytes([0x80, 60, 0]), 3)
    H.render(1.0)
    y = x[int(0.25 * H.sr):]
    return float(10 * np.log10(max(np.mean(y * y), 1e-30))), x


def bands(x, sr):
    """octave bands' levels, dB, 125 Hz to 8 kHz, of the held part (0.25 s on)"""
    y = x[int(0.25 * sr):]
    f = np.fft.rfftfreq(len(y), 1.0 / sr)
    p = np.abs(np.fft.rfft(y * np.hanning(len(y)))) ** 2
    return np.array([10 * np.log10(p[(f >= c / 1.414) & (f < c * 1.414)].sum() + 1e-30)
                     for c in (125, 250, 500, 1000, 2000, 4000, 8000)])


def pick_of(H, test):
    return next((p["pick"] for p in H.call({"call": "patches"})["patches"] if test(p)), None)


def one_builtin(nvx, d, out):
    H = host(nvx, os.path.join(d, "s_builtin.json"))
    H.render(0.5)
    H.call({"call": "part_pick", "row": 0, "pick": pick_of(H, lambda p: p["program"] == 19 and p["variation"] == 40
                                                          and not p.get("user"))})
    H.until(lambda: H.parts()[0].get("program") == 19)
    H.call({"call": "part_set", "row": 0, "channel": 0})
    H.render(0.5)
    st = H.call({"call": "stops", "row": 0})["stops"]
    lv, x = play(H, 0, REG, 3.0)
    np.save(out, x)
    json.dump({"names": st["names"], "rows": st["rows"], "level": lv}, open(out + ".json", "w"))
    return 0


def main_host(nvx, d):
    """the same, trimmed, session, delete: how many wrong"""
    wrong = 0

    def want(ok, what):
        nonlocal wrong
        wrong += not ok
        print("  %s %s" % ("ok   " if ok else "WRONG", what))

    sess = os.path.join(d, "session.json")
    H = host(nvx, sess)
    H.render(0.5)
    desc = describe()
    r = H.call({"call": "organ_save", "name": "Audsley again", "frame": [19, 40], "desc": desc})
    want(r.get("ok", True) and r.get("pick", -1) >= 0x10000, "Audsley's description saved as an organ (%s)"
         % {k: r.get(k) for k in ("id", "pick", "error")})
    same_id = r.get("id")
    lst = H.call({"call": "organs"})["organs"]
    want(len(lst) == 1 and lst[0]["stops"] == 61, "the list: %s" % [(o["id"], o["name"], o["stops"]) for o in lst])
    pk = pick_of(H, lambda p: p.get("organ") == same_id)
    want(pk == r.get("pick"), "in the picker as %s" % pk)
    H.call({"call": "part_pick", "row": 0, "pick": pk})
    H.until(lambda: H.parts()[0].get("name", "").startswith("Audsley again"))
    H.call({"call": "part_set", "row": 0, "channel": 0})
    H.render(0.5)
    p0 = H.parts()[0]
    want(p0.get("program") == 19 and p0.get("name", "").startswith("Audsley again"), "part 1 plays it (%s)"
         % {k: p0.get(k) for k in ("program", "variation", "name", "keyboard")})
    st = H.call({"call": "stops", "row": 0})["stops"]
    ref = json.load(open(os.path.join(d, "builtin.npy.json")))
    want(st["names"] == ref["names"] and st["rows"] == ref["rows"], "its card: 19.40's tabs and rows (%d)"
         % len(st["names"]))
    lv, x = play(H, 0, REG, 3.0)
    y = np.load(os.path.join(d, "builtin.npy"))
    bx, by = bands(x, H.sr), bands(y, H.sr)
    worst = float(np.max(np.abs(bx - by)))
    want(abs(lv - ref["level"]) < 1.0 and worst < 2.0,
         "a key held on the Major Flute: %.1f dB against 19.40's %.1f, its octave bands within %.1f dB"
         % (lv, ref["level"], worst))

    # A TRIMMED ORGAN: no Trumpet, the Grand Viol renamed
    r = H.call({"call": "organ_save", "name": "Trimmed", "frame": [19, 40], "desc": trimmed(desc)})
    tid = r.get("id")
    want(r.get("pick", -1) >= 0x10000 and tid != same_id, "the trimmed organ saved (%s)"
         % {k: r.get(k) for k in ("id", "pick", "error")})
    H.call({"call": "part_pick", "row": 0, "pick": r.get("pick")})
    H.until(lambda: H.parts()[0].get("name", "").startswith("Trimmed"))
    H.render(0.5)
    st = H.call({"call": "stops", "row": 0})["stops"]
    names = st["names"]
    want(len(names) == 60 and "trumpet 8" not in names and "my viol 8" in names and "grand viol 8" not in names,
         "its card: %d tabs, no Trumpet, \"my viol 8\"" % len(names))
    lv, _ = play(H, 0, {"my viol 8"})
    want(lv > -70, "\"my viol 8\" drawn: %.1f dB" % lv)
    lz, _ = play(H, 0, set())
    want(lz < -100, "nothing drawn: %.1f dB" % lz)
    play(H, 0, {"my viol 8", "major flute 8"})

    # A BAD DESCRIPTION: refused with the builder's words, nothing kept
    bad = json.loads(json.dumps(desc))
    bad["stops"][0]["rank"] = "NoSuchRankProperties"
    r = H.call({"call": "organ_save", "name": "Bad", "frame": [19, 40], "desc": bad})
    want(r.get("error") and len(H.call({"call": "organs"})["organs"]) == 2, "a bad description refused: %s"
         % r.get("error"))

    # THE SESSION
    import ctypes
    H.d.nv_host_session_save.argtypes = [ctypes.c_void_p]
    H.d.nv_host_session_save(H.h)
    sp = json.load(open(sess))["parts"]
    og = json.load(open(os.path.join(d, "organs.json")))["organs"]
    want(sp[0].get("organ") == tid and sp[0].get("program") == 19 and sp[0].get("bank") == 40,
         "the session: part 1 %s" % {k: sp[0].get(k) for k in ("program", "bank", "organ", "drawn")})
    want([o["id"] for o in og] == [same_id, tid], "organs.json: %s" % [o["id"] for o in og])
    again = os.path.join(d, "again")
    os.makedirs(again)
    for f in ("session.json", "organs.json"):
        shutil.copy(os.path.join(d, f), again)
    r = subprocess.run([sys.executable, os.path.abspath(__file__), nvx, "--reload", os.path.join(again, "session.json")],
                       capture_output=True, text=True)
    print("\n".join(x for x in r.stdout.splitlines() if x.startswith("  ")))
    wrong += r.returncode != 0

    # ITS CONSOLE: a layer of it joins as its Second; a part on the frame (19.40) is a console of its own
    H.call({"call": "part_layer", "row": 0, "keyboard": 1})
    H.until(lambda: len(H.parts()) > 1 and H.parts()[1].get("program") == 19)
    H.render(1.0)
    p1 = H.parts()[1]
    want(p1.get("joined") == 0 and p1.get("keyboard") == 1, "a layer of it joins: its Second (%s)"
         % {k: p1.get(k) for k in ("name", "joined", "keyboard", "channel")})
    H.draw(1, names, {"my viol 8", "major flute 8", "geigenprincipal 8"})
    l2 = H.held(p1["channel"])
    want(l2 > -70, "its Second's stop from channel %d: %.1f dB" % (p1["channel"] + 1, l2))
    H.call({"call": "part_layer", "row": 0})
    H.until(lambda: len(H.parts()) > 2)
    H.render(0.5)
    H.call({"call": "part_pick", "row": 2, "pick": pick_of(H, lambda p: p["program"] == 19 and p["variation"] == 40
                                                          and not p.get("user"))})
    H.until(lambda: H.parts()[2].get("name", "").startswith("Audsley"))
    H.render(1.0)
    p2 = H.parts()[2]
    want(p2.get("joined", -1) < 0 and p2.get("keyboard") == 0, "a part on 19.40 beside it: a console of its own (%s)"
         % {k: p2.get(k) for k in ("name", "joined", "keyboard")})

    # DELETE
    r = H.call({"call": "organ_delete", "id": same_id})
    lst = H.call({"call": "organs"})["organs"]
    want([o["id"] for o in lst] == [tid] and pick_of(H, lambda p: p.get("organ") == same_id) is None,
         "organ_delete: the list %s" % [o["id"] for o in lst])
    H.d.nv_host_close(H.h)
    return wrong


def reload(nvx, path):
    H = host(nvx, path, load=True)
    ok = H.until(lambda: H.parts()[0].get("name", "").startswith("Trimmed"))
    H.render(1.0)
    st = H.call({"call": "stops", "row": 0})["stops"]
    on = {n for n, x in zip(st["names"], st["drawn"]) if x}
    H.d.nv_host_midi(H.h, bytes([0x90, 60, 100]), 3)
    x = H.render(1.5)
    H.d.nv_host_midi(H.h, bytes([0x80, 60, 0]), 3)
    y = x[int(0.25 * H.sr):]
    lv = float(10 * np.log10(max(np.mean(y * y), 1e-30)))
    good = ok and on == {"my viol 8", "major flute 8"} and lv > -70
    print("  %s the session read again: part 1 %s, its stops %s, %.1f dB"
          % ("ok   " if good else "WRONG", H.parts()[0].get("name"), sorted(on), lv))
    H.d.nv_host_close(H.h)
    return 0 if good else 1


def main(argv):
    nvx = argv[1]
    if "--reload" in argv:
        return reload(nvx, argv[argv.index("--reload") + 1])
    if "--builtin" in argv:
        return one_builtin(nvx, argv[argv.index("--builtin") + 1], argv[argv.index("--builtin") + 2])
    if "--main" in argv:
        return min(main_host(nvx, argv[argv.index("--main") + 1]), 100)
    d = tempfile.mkdtemp(prefix="userorgan_")
    try:
        wrong = subprocess.run([sys.executable, os.path.abspath(__file__), nvx, "--builtin", d,
                                os.path.join(d, "builtin.npy")]).returncode
        wrong += subprocess.run([sys.executable, os.path.abspath(__file__), nvx, "--main", d]).returncode
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print("user organ playable: %d wrong" % wrong)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
