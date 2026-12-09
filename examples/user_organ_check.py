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
  delete   organ_delete: gone from the list and the picker;
  bank     read again, program 19 under bank 100 + its slot (MIDI's bank select, a keyboard's
           or a file's) plays it, its card and a stop sounding; an empty slot, bank 0, and
           another program under its bank do not;
  heard    a file selecting that bank rendered as heard (the Files card's: organs.json copied
           beside its session) sounds unlike bank 0's church organ; with no organs.json, as it.

    python3 examples/user_organ_check.py EXPORT.nvx
"""
import json
import os

os.environ.setdefault("FLUE_JET", "carried")    # (the organs are built on the carried jet: organ_construct.jet_guard)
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
    wrong = 0 if good else 1

    # THE USER BANK FROM MIDI: program 19 under bank 100 + its slot plays the organ there (a
    # keyboard's or a file's bank select, on the block's thread: organs.json read with the
    # session); an empty slot the program's own; bank 0 the capital
    def want(ok, what):
        nonlocal wrong
        wrong += not ok
        print("  %s %s" % ("ok   " if ok else "WRONG", what))

    og = json.load(open(os.path.join(os.path.dirname(path), "organs.json")))["organs"]
    slot = next(o["slot"] for o in og if o["name"] == "Trimmed")
    ch = H.parts()[0].get("channel", 0)
    ch = ch if isinstance(ch, int) and 0 <= ch < 16 else 0

    def select(msb, prog=19):
        H.d.nv_host_midi(H.h, bytes([0xB0 | ch, 0, msb]), 3)
        H.d.nv_host_midi(H.h, bytes([0xB0 | ch, 32, 0]), 3)
        H.d.nv_host_midi(H.h, bytes([0xC0 | ch, prog]), 2)
        H.render(0.3)

    select(0)
    ok = H.until(lambda: not H.parts()[0].get("name", "").startswith("Trimmed"), 60)
    p0 = H.parts()[0]
    want(ok and p0.get("program") == 19, "bank 0, program 19: the church organ (%s)"
         % {k: p0.get(k) for k in ("program", "variation", "name")})
    select(100 + slot)
    ok = H.until(lambda: H.parts()[0].get("name", "").startswith("Trimmed"), 60)
    H.render(1.0)
    p0 = H.parts()[0]
    names = H.call({"call": "stops", "row": 0})["stops"]["names"]
    want(ok and len(names) == 60 and "my viol 8" in names, "bank %d, program 19: Trimmed, its own card (%s, %d tabs)"
         % (100 + slot, {k: p0.get(k) for k in ("program", "variation", "name")}, len(names)))
    lv, _ = play(H, 0, {"my viol 8"}, 1.5)
    want(lv > -70, "its \"my viol 8\" from the bank select: %.1f dB" % lv)
    empty = next(b for b in range(125, 99, -1) if b - 100 not in {o["slot"] for o in og})
    select(empty)
    ok = H.until(lambda: not H.parts()[0].get("name", "").startswith("Trimmed"), 60)
    p0 = H.parts()[0]
    want(ok and p0.get("program") == 19, "bank %d, an empty slot: program 19's own (%s)"
         % (empty, {k: p0.get(k) for k in ("program", "variation", "name")}))
    select(100 + slot, 20)
    H.until(lambda: H.parts()[0].get("program") == 20, 60)
    p0 = H.parts()[0]
    want(p0.get("program") == 20 and not p0.get("name", "").startswith("Trimmed"),
         "bank %d, program 20: not the user bank's (%s)" % (100 + slot, {k: p0.get(k) for k in ("program", "name")}))
    H.d.nv_host_close(H.h)
    return wrong


def bank_mid(path, msb):
    """a chord on channel 1 under bank msb, program 19 (CC0, CC32 0, then the program)"""
    import mido
    m = mido.MidiFile(type=0, ticks_per_beat=480)
    t = mido.MidiTrack()
    m.tracks.append(t)
    t.append(mido.MetaMessage("set_tempo", tempo=500000, time=0))
    t.append(mido.Message("control_change", channel=0, control=0, value=msb, time=0))
    t.append(mido.Message("control_change", channel=0, control=32, value=0, time=0))
    t.append(mido.Message("program_change", channel=0, program=19, time=0))
    for n in (48, 60, 64, 67):
        t.append(mido.Message("note_on", channel=0, note=n, velocity=100, time=480 if n == 48 else 0))
    for i, n in enumerate((48, 60, 64, 67)):
        t.append(mido.Message("note_off", channel=0, note=n, velocity=0, time=2400 if i == 0 else 0))
    m.save(path)


def wav_bands(path, t0=1.2, t1=5.5):
    from scipy.io import wavfile
    sr, x = wavfile.read(path)
    x = x.astype(np.float64)
    x = x.mean(axis=1) if x.ndim > 1 else x
    return bands(x[int(t0 * sr):int(t1 * sr)], sr)


def best(nvx, fx, d):
    """a FILE selecting the user bank, rendered BEST QUALITY (the Files card's: nvrender in the
    host, the user bank written beside it -- uorgfile.h): bank 100 + Trimmed's slot sounds unlike
    bank 0's church organ, and as its own render as heard does; with no organ of the player's,
    as bank 0's. Its registration the one drawn on the session's part playing it (remembered:
    uorg_remember)"""
    import ctypes
    from console_parts_check import Host
    og = json.load(open(os.path.join(d, "organs.json")))["organs"]
    slot = next(o["slot"] for o in og if o["name"] == "Trimmed")
    out = {}
    for name, organs in (("with", True), ("without", False)):
        w = os.path.join(d, "best_" + name)
        os.makedirs(os.path.join(w, "renders"), exist_ok=True)
        shutil.copy(os.path.join(d, "session.json"), w)
        if organs:
            for f in ("organs.json", "layers.json"):
                if os.path.exists(os.path.join(d, f)):
                    shutil.copy(os.path.join(d, f), w)
        H = Host(nvx, ["--no-drums"], session=os.path.join(w, "session.json"), load=True)
        H.d.nv_ui_files_config.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
        H.d.nv_ui_files_config(fx.encode(), os.path.join(w, "renders").encode())
        H.render(0.5)
        for tag, msb in (("user", 100 + slot), ("capital", 0)):
            if tag == "capital" and not organs:
                continue
            m = os.path.join(w, "%s.mid" % tag)
            bank_mid(m, msb)
            H.call({"call": "file_render", "path": m, "mode": "auto", "kind": "best", "whole": 1})
            st = {}
            for _ in range(1200):
                H.render(0.2)
                st = H.call({"call": "files"})["files"]["render"]
                if not st.get("busy"):
                    break
            if not st.get("out") or not os.path.exists(st["out"]) or st.get("msg") != "rendered":
                print("  WRONG best render %s %s: %s / %s" % (name, tag, st.get("msg"), st.get("last")))
                out[(name, tag)] = None
            else:
                out[(name, tag)] = wav_bands(st["out"])
        H.d.nv_host_close(H.h)
    a, b, c = out.get(("with", "user")), out.get(("with", "capital")), out.get(("without", "user"))
    def heard_of(n):
        f = os.path.join(d, "heard_" + n, "out.wav")
        return wav_bands(f) if os.path.exists(f) else None
    h, hc = heard_of("user"), heard_of("capital")
    if a is None or b is None or c is None:
        return 1
    dab, dcb = float(np.max(np.abs(a - b))), float(np.max(np.abs(c - b)))
    def shape(x, y):                    # (the octave bands' shapes, 125 Hz-4 kHz: each against its loudest)
        return float(np.max(np.abs((x - x.max()) - (y - y.max()))[:6]))
    dah = shape(a, h) if h is not None else 99.0
    dbase = shape(b, hc) if hc is not None else 0.0     # (the two engines on the church organ: their own difference)
    wrong = 0
    for ok, what in ((dab > 3.0, "a file's bank %d, program 19, best quality: Trimmed -- its octave bands %.1f dB from "
                                 "bank 0's church organ" % (100 + slot, dab)),
                     (dah < dbase + 3.0, "...its octave bands' shape as its render as heard (within %.1f dB, 125 Hz-4 kHz; "
                                         "the church organ's two renders %.1f dB apart)" % (dah, dbase)),
                     (dcb < 1.0, "the same file with no organs of the player's: the church organ (%.1f dB from bank 0's)" % dcb)):
        wrong += not ok
        print("  %s %s" % ("ok   " if ok else "WRONG", what))
    return wrong


def heard(nvx, d):
    """a FILE selecting the user bank, rendered as heard (fileplay's Render: nvlive --test on a
    session copied to a folder of its own, organs.json and layers.json beside it): bank 100 +
    Trimmed's slot sounds unlike bank 0's church organ; without organs.json, as bank 0's"""
    import mido
    from scipy.io import wavfile
    og = json.load(open(os.path.join(d, "organs.json")))["organs"]
    slot = next(o["slot"] for o in og if o["name"] == "Trimmed")

    def render(name, msb, organs):
        w = os.path.join(d, "heard_" + name)
        os.makedirs(w, exist_ok=True)
        shutil.copy(os.path.join(d, "session.json"), w)
        for f in ("organs.json", "layers.json") if organs else ():
            if os.path.exists(os.path.join(d, f)):
                shutil.copy(os.path.join(d, f), w)
        bank_mid(os.path.join(w, "in.mid"), msb)
        out = os.path.join(w, "out.wav")
        r = subprocess.run([os.path.join(HERE, "nvlive"), nvx, "--test", os.path.join(w, "in.mid"), out,
                            "--session=" + os.path.join(w, "session.json"), "--programs", "--cpu"],
                           capture_output=True, text=True)
        if r.returncode or not os.path.exists(out):
            print(r.stderr[-2000:])
            return None
        sr, x = wavfile.read(out)
        x = x.astype(np.float64)
        x = x.mean(axis=1) if x.ndim > 1 else x
        x /= 32768.0 if x.dtype != np.float32 and np.abs(x).max() > 2 else 1.0
        return bands(x[int(1.2 * sr):int(5.5 * sr)], sr)

    a = render("user", 100 + slot, True)
    b = render("capital", 0, True)
    c = render("none", 100 + slot, False)
    wrong = 0
    if a is None or b is None or c is None:
        print("  WRONG a render as heard failed")
        return 1
    dab, dcb = float(np.max(np.abs(a - b))), float(np.max(np.abs(c - b)))
    for ok, what in ((dab > 3.0, "a file's bank %d, program 19, as heard: Trimmed -- its octave bands %.1f dB from "
                                 "bank 0's church organ" % (100 + slot, dab)),
                     (dcb < 1.0, "the same file with no organs.json: the church organ (%.1f dB from bank 0's)" % dcb)):
        wrong += not ok
        print("  %s %s" % ("ok   " if ok else "WRONG", what))
    return wrong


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
        wrong += heard(nvx, d)
        fx = os.environ.get("NV_FILE_EXPORT", os.path.expanduser("~/nvx/file.nvx"))
        if os.path.exists(fx):
            wrong += best(nvx, fx, d)
        else:
            print("  (no file export at %s: best quality not checked)" % fx)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print("user organ playable: %d wrong" % wrong)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
