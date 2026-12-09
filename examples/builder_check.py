#!/usr/bin/env python3
"""THE BUILDER CARD BY LAYERS, ON THE HOST (Ben 2026-12-05: "orthogonal pipes, ranks, and divisions,
then a stop assigns the rank to an organ division, which was assigned to an organ"; "Why do we select
size, pick 32, then select a 32 footer, then get asked the size again?"; "We need a bank space for
user organs"; SOLO "pull that and push all others"). native/organlib.h + builderhost.inc.

Through the host library in step (ctypes, no device, --dry), as the app:
  open      on 19.40 the card opens on nothing of mine: the part still 19.40 Audsley, no draft;
  lists     every built-in pipe, rank and division listed (Audsley's, the French and the German organ's), each
            pipe's type the device's and pipe_types.py's alike;
  32'       a trumpet pipe at 32' from Audsley's Trumpet 8 (the length asked there, once), a rank
            of it, a new organ "Test" (the user bank's first slot, 19.100), Audsley's Pedal, the
            rank placed on it -- no length asked: voiced, the part on it, c' sounding C at 65 Hz,
            the display 019.100 named Test;
  solo      a built-in Major Flute 8 on the German organ's Hauptwerk beside it: SOLO draws one alone;
  clear     the Pedal cleared (its trumpet gone), UNDO puts it back;
  in use    deleting the 32' pipe refused (its rank uses it), the built-in Trumpet refused;
  pipe      the pipe's construction set as it is: the organ as it was; its resonator's top
            halved: voiced again, its brightness moved;
  undo      UNDO: the pipe's change taken back, in layers.json and in its sound;
  saved     no SAVE: organs.json the organ's record with its stops (slot 0), layers.json the pipe
            and rank; the card closed (its bank build); the session read again in a new host: the
            organ in the bank, built, playing;
  room      an organ of Audsley's seven divisions built to 40 built-in stops on their own
            chests (nothing to voice): built, the room left;
  old       an organs.json from before the layers (a description on a frame) read: its record
            made, its unchanged ranks the built-ins', its changed one the player's.

    python3 examples/builder_check.py EXPORT.nvx
"""
import json
import os
import sys
import tempfile
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "examples"))


def wait_voiced(H, secs=300):
    """until the job is done and the part plays what it built: (seconds, state)"""
    t0 = time.time()
    s = {}
    while time.time() - t0 < secs:
        H.render(0.2)
        s = H.call({"call": "draft"})["draft"]
        if s.get("error") or (not s.get("busy") and s.get("playing")):
            break
    return time.time() - t0, s


def held(H, sec=2.5, key=60):
    """a key held: (level dB, lowest strong partial Hz, spectral centre Hz)"""
    H.render(0.7)
    H.d.nv_host_midi(H.h, bytes([0x90, key, 100]), 3)
    x = H.render(sec)
    H.d.nv_host_midi(H.h, bytes([0x80, key, 0]), 3)
    H.render(1.0)
    y = x[int(0.4 * H.sr):]
    P = np.abs(np.fft.rfft(y * np.hanning(len(y))))
    f = np.fft.rfftfreq(len(y), 1.0 / H.sr)
    lv = float(10 * np.log10(max(np.mean(y * y), 1e-30)))
    low = float(f[np.argmax((P > P.max() * 0.1) & (f > 20))])
    cen = float((P * f).sum() / max(P.sum(), 1e-30))
    return lv, low, cen


def drawn(H, row=0):
    st = H.call({"call": "stops", "row": row})["stops"]
    return [n for n, d in zip(st["names"], st.get("drawn", [])) if d]


def main_host(nvx, d):
    import user_organ_check as U
    import pipe_types as PT
    wrong = 0

    def want(ok, what):
        nonlocal wrong
        wrong += not ok
        print("  %s %s" % ("ok   " if ok else "WRONG", what), flush=True)

    sess = os.path.join(d, "session.json")
    H = U.host(nvx, sess)
    H.render(0.5)
    H.call({"call": "part_pick", "row": 0, "pick": U.pick_of(H, lambda p: p["program"] == 19 and p["variation"] == 40
                                                          and not p.get("user"))})
    H.until(lambda: H.parts()[0].get("program") == 19)
    H.call({"call": "part_set", "row": 0, "channel": 0})
    H.render(0.5)
    p0 = H.parts()[0]
    r = H.call({"call": "builder_open", "row": 0})
    H.render(1.0)
    p1 = H.parts()[0]
    want(not r["draft"].get("on") and (p1["program"], p1["variation"], p1["name"]) == (p0["program"], p0["variation"], p0["name"]),
         "on 19.40 the card opens on nothing of mine: the part still %03d.%d %s, no draft" % (p1["program"], p1["variation"], p1["name"]))

    # THE LISTS
    L = H.call({"call": "layers"})["layers"]
    desc = {f: json.load(open(os.path.join(HERE, "ui", "organs", f + ".json"))) for f in ("audsley", "saintguilhem", "german")}
    py = {}
    for src, f in (("audsley", "audsley"), ("french", "saintguilhem"), ("german", "german")):
        for k, rk in PT.ranks_of(desc[f]).items():
            py[src + ":" + k] = PT.type_of(rk["build"])
    agree = sum(1 for p in L["pipes"] if py.get(p["id"]) == p["type"])
    n_fr = sum(1 for k in py if k.startswith("french:"))
    n_de = sum(1 for k in py if k.startswith("german:"))
    n_all = len(py)
    want(len(L["pipes"]) == n_all and len(L["ranks"]) == n_all and len(L["divisions"]) == 15 and agree == len(py) and n_fr > 20 and n_de > 30,
         "listed: %d pipes, %d ranks, %d divisions (Audsley's, the French and the German organ's); %d of %d pipe types as pipe_types.py's"
         % (len(L["pipes"]), len(L["ranks"]), len(L["divisions"]), agree, len(py)))

    # 32': A PIPE, ITS RANK, A NEW ORGAN, A DIVISION, A STOP
    r = H.call({"call": "pipe_new", "type": "trumpet", "length": 0.25, "from": "audsley:AudsleyTrumpetProperties"})
    pid = r.get("id")
    r = H.call({"call": "rank_new", "pipe": pid})
    rid = r.get("id")
    r = H.call({"call": "organ_new", "name": "Test", "row": 0})
    want(r["draft"].get("on") and r["draft"].get("bank") == 100 and not r.get("error"),
         "NEW ORGAN Test: in the user bank at %s (%s)" % (r["draft"].get("bank"), r.get("error", "ok")))
    r = H.call({"call": "organ_division", "add": "audsley:div6"})
    r = H.call({"call": "stop_add", "rank": rid, "division": 0})
    secs, s = wait_voiced(H)
    p2 = H.parts()[0]
    H.call({"call": "stop_solo", "row": 0, "stop": "trumpet 32"})     # (a new stop: pushed in until drawn)
    lv, low, _ = held(H)
    want(r.get("name") == "trumpet 32" and s.get("playing") and abs(low / 65.41 - 1) < 0.03 and lv > -60
         and p2.get("variation") == 100 and p2.get("name") == "Test",
         "trumpet 32' (pipe %s, rank %s) on Test's Pedal: voiced in %.1f s, c' sounds %.1f Hz (C 65.4), %.1f dB; "
         "the part %03d.%d %s (%s)" % (pid, rid, secs, low, lv, p2["program"], p2["variation"], p2["name"],
                                       r.get("error") or s.get("error") or "ok"))

    # SOLO
    H.call({"call": "organ_division", "add": "german:div0"})
    H.call({"call": "stop_add", "rank": "audsley:AudsleyMajorFluteProperties", "division": 1})
    secs, s = wait_voiced(H)
    H.call({"call": "stop_solo", "row": 0, "stop": "major flute 8"})
    H.render(0.5)
    a = drawn(H)
    H.call({"call": "stop_solo", "row": 0, "stop": "trumpet 32"})
    H.render(0.5)
    b = drawn(H)
    want(a == ["major flute 8"] and b == ["trumpet 32"],
         "SOLO: %s, then %s (the Major Flute voiced for the Hauptwerk's wind in %.1f s)" % (a, b, secs))

    # CLEAR + UNDO
    r = H.call({"call": "stops_clear", "division": 0})
    n_clear = [x["name"] for x in r["draft"]["stops"] if x.get("rank")]
    H.render(1.0)
    r = H.call({"call": "undo"})
    n_undo = [x["name"] for x in r["draft"]["stops"] if x.get("rank")]
    wait_voiced(H, 60)
    want(n_clear == ["major flute 8"] and sorted(n_undo) == ["major flute 8", "trumpet 32"],
         "Pedal cleared: %s; UNDO: %s" % (n_clear, n_undo))

    # IN USE
    r1 = H.call({"call": "layer_delete", "id": pid})
    r2 = H.call({"call": "layer_delete", "id": "audsley:AudsleyTrumpetProperties"})
    want(bool(r1.get("error")) and bool(r2.get("error")), "delete refused: %s / %s" % (r1.get("error"), r2.get("error")))

    # PIPE: as it is, then narrowed
    H.call({"call": "stop_solo", "row": 0, "stop": "trumpet 32"})
    lv0, _, c0 = held(H)
    g = H.call({"call": "layer_get", "id": pid})["layer"]
    H.call({"call": "pipe_set", "id": pid, "pipe": g["pipe"]})
    wait_voiced(H, 120)
    lv1, _, c1 = held(H)
    want(abs(lv1 - lv0) < 0.5 and abs(c1 - c0) < 10, "its pipe set as it is: the organ as it was (%+.2f dB, centre %.0f -> %.0f Hz)"
         % (lv1 - lv0, c0, c1))
    p = dict(g["pipe"])
    p["a_top"] = p.get("a_top", 0.05) * 0.5
    H.call({"call": "pipe_set", "id": pid, "pipe": p})
    secs, s = wait_voiced(H)
    lv2, _, c2 = held(H)
    want(not s.get("error") and abs(c2 - c0) > 20 and abs(lv2 - lv0) < 1.0,
         "its resonator's top halved, HOLD LEVEL on (a new rank's): voiced in %.1f s, brightness %.0f -> %.0f Hz, "
         "its level held %.1f -> %.1f dB (%s)" % (secs, c0, c2, lv0, lv2, s.get("error", "ok")))
    lv_held = lv2

    # UNDO: the pipe's change taken back -- its record, and its sound
    a_half = json.load(open(os.path.join(d, "layers.json")))["pipes"][pid]["pipe"].get("a_top")
    r = H.call({"call": "undo"})
    wait_voiced(H, 60)
    lv4, _, c4 = held(H)
    a_back = json.load(open(os.path.join(d, "layers.json")))["pipes"][pid]["pipe"].get("a_top")
    want(not r.get("error") and a_back == g["pipe"].get("a_top") and a_half != a_back and abs(c4 - c0) < 10 and abs(lv4 - lv0) < 0.5,
         "UNDO: the resonator's top %s -> %s in layers.json, brightness %.0f -> %.0f Hz (was %.0f), %.1f dB (%s)"
         % (a_half, a_back, c2, c4, c0, lv4, r.get("error", "ok")))
    lv2 = lv4

    # HOLD LEVEL off: the same change, its loudness the physics'
    r = H.call({"call": "rank_set", "id": rid, "changes": {"hold": False}})
    wait_voiced(H, 120)
    lv5, _, _ = held(H)
    hold_rec = json.load(open(os.path.join(d, "layers.json")))["ranks"][rid]["build"].get("hold")
    H.call({"call": "pipe_set", "id": pid, "pipe": p})
    secs, s = wait_voiced(H)
    lv6, _, c6 = held(H)
    want(not r.get("error") and hold_rec is False and abs(lv5 - lv0) < 0.5 and abs(lv6 - lv0) > 3.0 and abs(c6 - c2) < 15,
         "HOLD LEVEL off (layers.json hold %s): the rank as it was (%.1f dB), the top halved again %.1f dB -- its "
         "level the pipe's, %.1f dB from the held %.1f (%s)" % (hold_rec, lv5, lv6, lv6 - lv_held, lv_held,
                                                                 r.get("error") or s.get("error") or "ok"))
    H.call({"call": "undo"})
    wait_voiced(H, 60)

    # SAVED AS IT WENT (no SAVE): organs.json the organ's record with its stops; the card closed: built
    og = json.load(open(os.path.join(d, "organs.json")))
    ly = json.load(open(os.path.join(d, "layers.json")))
    o = og["organs"][0] if og.get("organs") else {}
    n_st = len([x for x in o.get("layout", {}).get("stops", []) if x.get("kind") in ("rank", "mixture")])
    want(o.get("slot") == 0 and n_st == 2 and pid in ly.get("pipes", {}) and rid in ly.get("ranks", {}),
         "saved as it went: organs.json Test in slot %s, %d stops in its record; layers.json %d pipe(s), %d rank(s)"
         % (o.get("slot"), n_st, len(ly.get("pipes", {})), len(ly.get("ranks", {}))))
    H.call({"call": "builder_close"})
    H.render(0.5)
    H.d.nv_host_close(H.h)
    H = U.host(nvx, sess)
    H.render(0.5)
    org = [x for x in H.call({"call": "organs"})["organs"] if x["name"] == "Test"]
    ok = bool(org) and org[0].get("built") and org[0].get("bank") == 100
    lv3 = low3 = 0.0
    if ok:
        H.call({"call": "part_pick", "row": 0, "pick": org[0]["pick"]})
        H.until(lambda: H.parts()[0].get("name") == "Test")
        H.call({"call": "part_set", "row": 0, "channel": 0})
        H.call({"call": "builder_open", "row": 0})
        wait_voiced(H, 60)                      # (opened: the part moved to the draft's build)
        H.call({"call": "stop_solo", "row": 0, "stop": "trumpet 32"})
        lv3, low3, c3 = held(H)
        ok = abs(low3 / 65.41 - 1) < 0.03 and abs(lv3 - lv2) < 1.5
    want(ok, "read again: Test at 19.%s, built, its trumpet 32' %.1f Hz %.1f dB (saved %.1f dB)"
         % (org[0].get("bank") if org else "-", low3, lv3, lv2))

    # ROOM: 40 built-in stops on Audsley's seven divisions
    H.call({"call": "organ_new", "name": "Big", "row": 0})
    for i in range(7):
        H.call({"call": "organ_division", "add": "audsley:div%d" % i})
    ad = desc["audsley"]
    placed = 0
    errs = set()
    for st in ad["stops"]:
        if st["kind"] not in ("rank", "mixture") or st.get("borrow") or placed >= 40:
            continue
        rk = "audsley:" + (st["rank"] or ad["name"])
        r = H.call({"call": "stop_add", "rank": rk, "division": st["division"]})
        placed += not r.get("error")
        if r.get("error"):
            errs.add(r["error"])
    # (added with no block between them: each pick to the organ as it then was finds it gone -- the last install
    #  picks the row again, draft_install's "sent"; a 40-stop organ's voice takes its time to come in)
    t_in = 0.0
    while t_in < 90 and not H.call({"call": "draft"})["draft"].get("playing"):
        H.render(1.0)
        t_in += 1.0
    s = H.call({"call": "draft"})["draft"]
    want(placed == 40 and len([x for x in s["stops"] if x.get("rank")]) == 40 and s.get("playing") and not s.get("busy") and s.get("room", 0) > 0,
         "an organ of Audsley's 7 divisions, 40 built-in stops on their own chests, added with no block between them: "
         "%d placed, the part on it, %s voicing, room %s %s"
         % (placed, "still" if s.get("busy") else "nothing", s.get("room"), sorted(errs)))

    # THE FRENCH ORGAN's: its Grand-Orgue brings both tremblants, each its own kind; the Grand Cornet its Bourdon
    # row (at c'' the 8' sounds, not the 4'); the part in Dom Bédos' temperament (at the rig's A)
    H.call({"call": "organ_new", "name": "Fran", "row": 0})
    H.call({"call": "organ_division", "add": "french:div0"})
    r = H.call({"call": "stop_add", "rank": "french:SaintGuilhemGrandCornetProperties", "division": 0})
    secs, s = wait_voiced(H)
    og = json.load(open(os.path.join(d, "organs.json")))["organs"]
    lay = [o for o in og if o.get("name") == "Fran"][0]["layout"]
    trem = [(x["name"], x.get("tremulant", {}).get("kind"), x.get("divisions")) for x in lay["stops"] if x["kind"] == "tremulant"]
    brought = [(x["name"], x.get("brought_by")) for x in lay["stops"] if x.get("brought_by")]
    cn = r.get("name")
    H.call({"call": "stop_solo", "row": 0, "stop": cn})
    H.render(0.5)
    def held1(key, sec=2.5):
        H.render(0.7)
        H.d.nv_host_midi(H.h, bytes([0x90, key, 100]), 3)
        x = H.render(sec)
        H.d.nv_host_midi(H.h, bytes([0x80, key, 0]), 3)
        H.render(1.0)
        return x[int(0.4 * H.sr):]
    y = held1(72)
    P = np.abs(np.fft.rfft(y * np.hanning(len(y))))
    f = np.fft.rfftfreq(len(y), 1.0 / H.sr)
    low = float(f[np.argmax((P > P.max() * 0.1) & (f > 20))])
    nat = H.call({"call": "tuning", "row": 0})["tuning"]["part"].get("natural")     # (played at the rig's A)
    c2 = 523.251
    want(trem == [("tremulant", "flap", [0]), ("tremulant fort", "valve", [0])] and len(brought) == 1 and brought[0][1] == cn
         and len([x for x in s["stops"] if x.get("rank")]) == 1 and abs(low / c2 - 1) < 0.02 and nat == "bedos",
         "the French Grand-Orgue in an organ of mine: tremulants %s; the Grand Cornet (%s) brings %s, the draft lists %d stops with its tremulants; "
         "c'' sounds from %.1f Hz (the 8': %.1f); the part's own temperament %s"
         % (trem, cn, brought, len(s["stops"]), low, c2, nat))

    # A FRENCH PIPE HAS ITS DIAMETER (Ben: "Why doesn't a french pipe have a diameter?"): the Prestant's, on its
    # rank's straight line; a new pipe from it a fifth wider, its rank placed: voiced with the new jet, sounding,
    # its tone moved
    L = H.call({"call": "layers"})["layers"]
    fp = next(x for x in L["pipes"] if x["id"] == "french:SaintGuilhemPrestantProperties")
    d0 = H.call({"call": "layer_get", "id": fp["id"]})["layer"]["pipe"].get("d")
    r = H.call({"call": "pipe_new", "type": fp["type"], "length": 2.0, "from": fp["id"]})
    pid2 = r.get("id")
    rid2 = H.call({"call": "rank_new", "pipe": pid2}).get("id")
    r = H.call({"call": "stop_add", "rank": rid2, "division": 0})
    nm2 = r.get("name")
    secs_a, sa = wait_voiced(H)
    H.call({"call": "stop_solo", "row": 0, "stop": nm2})
    lv_a, low_a, cen_a = held(H)
    g = H.call({"call": "layer_get", "id": pid2})["layer"]
    p = dict(g["pipe"])
    p["d"] = p["d"] * 1.5
    r2 = H.call({"call": "pipe_set", "id": pid2, "pipe": p})
    secs_b, sb = wait_voiced(H)
    H.call({"call": "stop_solo", "row": 0, "stop": nm2})
    lv_b, low_b, cen_b = held(H)
    want(bool(d0) and d0 > 0.05 and not r.get("error") and not sa.get("error") and not sb.get("error") and lv_a > -60 and lv_b > -60
         and abs(low_a / 523.25 - 1) < 0.03 and abs(cen_b - cen_a) > 15,
         "the French Prestant's pipe: %.1f mm at the reference C; a new pipe from it (%s), its rank placed: voiced in %.1f s, "
         "c' sounds %.1f Hz, %.1f dB, centre %.0f Hz; half as wide again: voiced in %.1f s, %.1f dB, centre %.0f Hz (%s)"
         % ((d0 or 0) * 1e3, pid2, secs_a, low_a, lv_a, cen_a, secs_b, lv_b, cen_b,
            r.get("error") or sa.get("error") or r2.get("error") or sb.get("error") or "ok"))

    # OLD: an organs.json from before the layers
    H.d.nv_host_close(H.h)
    d2 = tempfile.mkdtemp(prefix="builder_old_")
    od = json.loads(json.dumps(desc["audsley"]))
    od["ranks"]["AudsleyMajorFluteProperties"]["build"]["pipe"]["cutup"] *= 1.2
    json.dump({"organs": [{"id": "organ-1", "name": "Old one", "frame": [19, 40], "desc": od}]},
              open(os.path.join(d2, "organs.json"), "w"))
    H = U.host(nvx, os.path.join(d2, "session.json"))
    H.render(0.5)
    org = H.call({"call": "organs"})["organs"]
    og2 = json.load(open(os.path.join(d2, "organs.json")))
    p_ly = os.path.join(d2, "layers.json")
    ly2 = json.load(open(p_ly)) if os.path.exists(p_ly) else {}
    lay = og2["organs"][0].get("layout", {})
    mine = [st["rank"] for st in lay.get("stops", []) if str(st.get("rank", "")).startswith("my:")]
    want(bool(org) and org[0].get("built") and org[0].get("bank") == 100 and len(ly2.get("ranks", {})) == 1 and len(mine) == 1,
         "an old organ read: built at 19.%s; %d rank(s) of the player's (the Major Flute, its cut-up raised), the rest built-ins'"
         % (org[0].get("bank") if org else "-", len(ly2.get("ranks", {}))))
    H.d.nv_host_close(H.h)

    # RETIRED: an organ saved on the church organ's pipes, divisions and frame (ui/organs/baroque.json,
    # gone 2026-12-09: its description as it was, from the repository's history)
    import subprocess
    old = json.loads(subprocess.run(["git", "-C", HERE, "show", "edabb4e~1:ui/organs/baroque.json"],
                                    capture_output=True, text=True, check=True).stdout)
    keep = {"principal 8": 0, "flute 8": 0, "gamba 8": 0, "subbass 16": 1}
    stops = []
    for st in old["stops"]:
        if st["name"] in keep:
            st = dict(st, division=keep[st["name"]], rank="church:" + (st.get("rank") or old["name"]), **({} if st.get("rank") else {"host_null": True}))
            stops.append(st)
    con = {k: v for k, v in old["console"].items()
           if k not in ("divisions", "keyboards", "swell_divisions", "swell_box_of", "case_spread", "case_projection")}
    lay = {"name": old["name"], "kind": old["kind"], "voicing": old["voicing"], "host": "church:" + old["name"],
           "divisions": ["church:div0", "church:div3"], "console": con, "stops": stops, "stop_rows": [], "crescendo_order": []}
    d3 = tempfile.mkdtemp(prefix="builder_church_")
    json.dump({"organs": [{"id": "organ-1", "name": "Chapel", "frame": [19, 0], "slot": 0, "layout": lay, "desc": {}}]},
              open(os.path.join(d3, "organs.json"), "w"))
    H = U.host(nvx, os.path.join(d3, "session.json"))
    H.render(0.5)
    org = H.call({"call": "organs"})["organs"]
    og3 = json.load(open(os.path.join(d3, "organs.json")))["organs"][0]
    rk = sorted(st["rank"] for st in og3["layout"]["stops"])
    want(bool(org) and org[0].get("built") and og3["frame"] == [19, 40] and og3["layout"]["divisions"] == ["audsley:div0", "audsley:div6"]
         and rk == ["audsley:AudsleyBourdonProperties", "audsley:AudsleyLieblichgedeckt8Properties", "audsley:AudsleyOrganProperties",
                    "audsley:AudsleyViolaDaGambaProperties"],
         "an organ saved on the church organ's pipes read: built %s on frame %s, divisions %s, ranks %s"
         % (bool(org and org[0].get("built")), og3["frame"], og3["layout"]["divisions"], [r.split(":")[1][7:-10] for r in rk]))
    H.d.nv_host_close(H.h)
    return wrong


def main(argv):
    nvx = argv[1] if len(argv) > 1 else os.path.expanduser("~/nvx/live.nvx")
    d = tempfile.mkdtemp(prefix="builder_")
    wrong = main_host(nvx, d)
    print("builder card by layers: %d wrong" % wrong, flush=True)
    sys.stdout.flush()
    os._exit(1 if wrong else 0)


if __name__ == "__main__":
    main(sys.argv)
