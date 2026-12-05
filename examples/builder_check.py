#!/usr/bin/env python3
"""THE BUILDER CARD's DRAFT, ON THE HOST (Ben, 2026-12-04: "make the builder card. Are we
going to be able to change the voicing properties?"): an organ opened to be voiced (a copy
of Audsley's shipped description, ui/organs/audsley.json), played at once on the part; a
rank voiced again from a changed construction on the host's own thread (nv_uorgan_rank_voice),
its gain by the gain rule, the part playing the new organ; saved as one of mine; reverted.

Through the host library in step (ctypes, no device, --dry), as the app:
  opened    organ_draft {frame [19, 40]}: part 1 plays the draft, its card 19.40's tabs, a key
            held on the Major Flute within 1 dB of 19.40's own (octave bands within 2 dB);
  same      the Major Flute voiced again from its own construction: every rank's gain and
            tables as opened, to the bit;
  cut-up    its cut-up raised (1/3 -> 1/2 of the mouth): voiced in seconds, its upper
            harmonics down (h3-h8 against h1, at c'), its gain moved by the rule, the part
            playing it once built (the draft's "playing"), its stops as the player drew them, its
            octave bands above 1 kHz down against "opened";
  saved     draft_save: organs.json has it, its Major Flute's construction the raised cut-up;
  revert    draft_revert: every rank as opened, nothing voiced;
  new stop  the Major Flute's rank copied at 4' (draft_add): voiced for its pitch, on the STOPS card,
            drawn alone an octave up; removed, the organ as it was;
  built up  every stop's pipe type the device's and pipe_types.py's alike; a stopped flute 4'
            from its base pipe (draft_new): voiced, an octave up; changed to 8' in place
            (draft_restop): re-voiced, an octave down, its label 8; removed, the organ as it was;
  scratch   an empty organ on Audsley's console (its tabs, no ranks, the room left) and a stopped
            flute 8' built up in it from its type's base pipe, played;
  reference the Major Principal's cut-up raised: every rank whose speech is scaled from its
            ("modes") follows, the rest kept; put back, every rank as opened to the bit.

    python3 examples/builder_check.py EXPORT.nvx
"""
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "examples"))

FLUTE = "AudsleyMajorFluteProperties"


def main_host(nvx, d):
    import user_organ_check as U
    wrong = 0

    def want(ok, what):
        nonlocal wrong
        wrong += not ok
        print("  %s %s" % ("ok   " if ok else "WRONG", what), flush=True)

    H = U.host(nvx, os.path.join(d, "session.json"))
    H.render(0.5)
    r = H.call({"call": "organ_draft", "row": 0, "frame": [19, 40]})
    want(r.get("ok", True) and r.get("draft", {}).get("on"), "a copy of Audsley's opened (%s)" % r.get("error", "ok"))
    first = r.get("draft", {})
    H.until(lambda: H.parts()[0].get("name", "").startswith("My Audsley organ"))
    H.call({"call": "part_set", "row": 0, "channel": 0})
    H.render(0.5)
    st = H.call({"call": "stops", "row": 0})["stops"]
    ref = json.load(open(os.path.join(d, "builtin.npy.json")))
    want(st["names"] == ref["names"], "part 1 plays it (%s), its card 19.40's tabs (%d)"
         % (H.parts()[0].get("name"), len(st["names"])))
    lv0, x0 = U.play(H, 0, U.REG, 3.0)
    b0 = U.bands(x0, H.sr)
    worst = float(np.max(np.abs(b0 - U.bands(np.load(os.path.join(d, "builtin.npy")), H.sr))))
    want(abs(lv0 - ref["level"]) < 1.0 and worst < 2.0, "the Major Flute: %.1f dB against 19.40's %.1f, bands within %.1f dB"
         % (lv0, ref["level"], worst))

    def voice(build, what):
        t0 = time.time()
        r = H.call({"call": "rank_voice", "rank": FLUTE, "build": build})
        if not r.get("ok", True):
            want(False, "%s: %s" % (what, r.get("error")))
            return None
        while True:
            H.render(0.1)
            s = H.call({"call": "draft", "full": 0})["draft"]
            if not s.get("busy") and (s.get("error") or s.get("playing")):
                break
            if time.time() - t0 > 300:
                want(False, "%s: still voicing (or the part not on it) after 300 s" % what)
                return None
        H.render(0.5)
        return s, time.time() - t0

    # THE SAME CONSTRUCTION: nothing moves
    b = first["ranks"][FLUTE]["build"]
    got = voice(b, "the same construction")
    if got:
        s = H.call({"call": "draft"})["draft"]
        same = all(s["ranks"][k]["gain"] == v["gain"] for k, v in first["ranks"].items())
        want(same and not s.get("error") and not s["dirty"] is None, "the same construction: every gain as opened (%s)"
             % s.get("error", "no error"))

    # THE CUT-UP RAISED
    nb = json.loads(json.dumps(b))
    nb["pipe"]["cutup"] = 0.5
    got = voice(nb, "the cut-up raised")
    if got:
        s, sec = got
        full = H.call({"call": "draft"})["draft"]
        g0, g1 = first["ranks"][FLUTE]["gain"], full["ranks"][FLUTE]["gain"]
        others = all(full["ranks"][k]["gain"] == v["gain"] for k, v in first["ranks"].items() if k != FLUTE)
        want(not s.get("error") and g1 != g0 and others and full["ranks"][FLUTE]["voiced"],
             "the cut-up raised: voiced in %.1f s, its gain %.4g -> %.4g (%+.1f dB), the others' kept (%s)"
             % (sec, g0, g1, 20 * math.log10(g1 / g0) if g0 and g1 else 0, s.get("error", "no error")))
        st = H.call({"call": "stops", "row": 0})["stops"]
        kept = {n for n, x in zip(st["names"], st["drawn"]) if x}
        want(kept == U.REG, "the player's stops kept through it: %s" % sorted(kept))
        lv1, x1 = U.play(H, 0, U.REG, 3.0)
        b1 = U.bands(x1, H.sr)
        rel = (b1 - b1[2]) - (b0 - b0[2])       # (each band against 500 Hz, against as opened)
        want(rel[3:].mean() < -1.0, "the part plays it: %.1f dB (was %.1f), bands 1-8 kHz against 500 Hz moved %s dB"
             % (lv1, lv0, [round(v, 1) for v in rel[3:]]))

    # SAVED
    r = H.call({"call": "draft_save", "name": "Cut-up flute"})
    lst = H.call({"call": "organs"})["organs"]
    oid = r.get("draft", {}).get("id")
    got = H.call({"call": "organ_get", "id": oid}) if oid else {}
    fb = got.get("desc", {}).get("ranks", {}).get(FLUTE, {}).get("build", {})
    want(r.get("ok", True) and len(lst) == 1 and lst[0]["name"] == "Cut-up flute" and fb.get("pipe", {}).get("cutup") == 0.5,
         "saved: the list %s, its Major Flute's cut-up %s" % ([o["name"] for o in lst], fb.get("pipe", {}).get("cutup")))
    with open(os.path.join(d, "organs.json")) as f:
        disk = json.load(f)
    want(len(disk["organs"]) == 1, "organs.json beside the session: %d organ(s), no draft" % len(disk["organs"]))

    # REVERTED
    s = H.call({"call": "draft_revert"})["draft"]
    back = all(s["ranks"][k]["gain"] == v["gain"] and not s["ranks"][k]["voiced"] for k, v in first["ranks"].items())
    want(back and s["dirty"], "reverted: every rank as opened, nothing voiced, unsaved against the saved one")
    # A NEW STOP: the Major Flute's rank copied at 4' on its own division, voiced for its pitch; drawn alone,
    # a key sounds an octave up; removed, the organ as it was
    r = H.call({"call": "draft_add", "stop": "major flute 8", "pitch": 2.0, "division": 1})
    nm = r.get("name", "")
    want(r.get("ok", True) and nm == "major flute 4" and r.get("draft", {}).get("room") == 1,
         "a new stop added: %r, room for %s more (%s)" % (nm, r.get("draft", {}).get("room"), r.get("error", "ok")))
    if nm:
        t0 = time.time()
        while True:
            H.render(0.1)
            s = H.call({"call": "draft", "full": 0})["draft"]
            if not s.get("busy") and (s.get("error") or s.get("playing")):
                break
            if time.time() - t0 > 300:
                break
        full = H.call({"call": "draft"})["draft"]
        new = next((x for x in full["stops"] if x["name"] == nm), {})
        rk = full["ranks"].get(new.get("voice", ""), {})
        want(not s.get("error") and rk.get("voiced") and rk["build"]["place"]["ratio"] == 2.0,
             "voiced for its pitch in %.1f s: ratio %s, gain %.4g against the 8's %.4g (%s)"
             % (time.time() - t0, rk.get("build", {}).get("place", {}).get("ratio"), rk.get("gain", 0),
                full["ranks"][FLUTE]["gain"], s.get("error", "no error")))
        st = H.call({"call": "stops", "row": 0})["stops"]
        lv4, x4 = U.play(H, 0, {nm}, 2.0)
        y = x4[int(0.25 * H.sr):]
        f = np.fft.rfftfreq(len(y), 1.0 / H.sr)
        P = np.abs(np.fft.rfft(y * np.hanning(len(y))))
        peak = f[np.argmax(P * (f > 100))]
        want(nm in st["names"] and abs(peak / 523.25 - 1) < 0.03 and lv4 > -70,
             "on the STOPS card, drawn alone: %.1f dB, its strongest partial %.0f Hz (c'' 523)" % (lv4, peak))
        r = H.call({"call": "draft_stop", "stop": nm, "remove": 1})
        full = r.get("draft", {})
        want(len(full.get("stops", [])) == len(first["stops"]) and full.get("room") == 2,
             "removed: %d stops again, room for %s" % (len(full.get("stops", [])), full.get("room")))
        H.call({"call": "draft_revert"})
        H.render(1.0)

    # BUILT UP: each stop's pipe type as the device gives it, the Python classifier's; a stopped flute 4'
    # from its type's base pipe, voiced, an octave up drawn alone; removed, the organ as it was
    import pipe_types as PT
    full = H.call({"call": "draft"})["draft"]
    off = [x["name"] for x in full["stops"] if x.get("type") and x["type"] != PT.type_of(full["ranks"][x["voice"]]["build"])]
    typed = sum(1 for x in full["stops"] if x.get("type"))
    want(not off and typed > 40, "pipe types: %d stops typed, the device's and pipe_types.py's agree%s"
         % (typed, "" if not off else " except " + ", ".join(off)))
    r = H.call({"call": "draft_new", "type": "stopped", "pitch": 2.0, "division": 1})   # (keyboard I's: the part's)
    nm = r.get("name", "")
    want(r.get("ok", True) and nm == "stopped flute 4", "built up: %r (%s)" % (nm, r.get("error", "ok")))
    if nm:
        t0 = time.time()
        while True:
            H.render(0.1)
            s = H.call({"call": "draft", "full": 0})["draft"]
            if not s.get("busy") and (s.get("error") or s.get("playing")):
                break
            if time.time() - t0 > 300:
                break
        full = H.call({"call": "draft"})["draft"]
        new = next((x for x in full["stops"] if x["name"] == nm), {})
        rk = full["ranks"].get(new.get("voice", ""), {})
        base = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui", "organs",
                                           "pipe_types.json")))["base"]["stopped"]["pipe"]
        want(not s.get("error") and rk.get("voiced") and new.get("type") == "stopped" and rk["build"]["pipe"] == base,
             "voiced from the base pipe in %.1f s: type %s, gain %.4g (%s)"
             % (time.time() - t0, new.get("type"), rk.get("gain", 0), s.get("error", "no error")))
        lv4, x4 = U.play(H, 0, {nm}, 2.0)
        y = x4[int(0.25 * H.sr):]
        f = np.fft.rfftfreq(len(y), 1.0 / H.sr)
        P = np.abs(np.fft.rfft(y * np.hanning(len(y))))
        peak = f[np.argmax(P * (f > 100))]
        want(abs(peak / 523.25 - 1) < 0.03 and lv4 > -70, "drawn alone: %.1f dB, its strongest partial %.0f Hz (c'' 523)" % (lv4, peak))
        # CHANGED IN PLACE (draft_restop): the same stop at 8', re-voiced; its label's number follows
        r = H.call({"call": "draft_restop", "stop": nm, "pitch": 1.0, "division": 1})
        t0 = time.time()
        while r.get("ok", True):
            H.render(0.1)
            s = H.call({"call": "draft", "full": 0})["draft"]
            if not s.get("busy") and (s.get("error") or s.get("playing")):
                break
            if time.time() - t0 > 300:
                break
        full = H.call({"call": "draft"})["draft"]
        st8 = next((x for x in full["stops"] if x["name"] == nm), {})
        rk8 = full["ranks"].get(st8.get("voice", ""), {})
        lv8, x8 = U.play(H, 0, {nm}, 2.0)
        y = x8[int(0.25 * H.sr):]
        P = np.abs(np.fft.rfft(y * np.hanning(len(y))))
        peak8 = np.fft.rfftfreq(len(y), 1.0 / H.sr)[np.argmax(P * (np.fft.rfftfreq(len(y), 1.0 / H.sr) > 100))]
        want(r.get("ok", True) and st8.get("label") == "stopped flute 8" and st8.get("pitch") == 1.0
             and rk8.get("build", {}).get("place", {}).get("ratio") == 1.0 and abs(peak8 / 261.63 - 1) < 0.03,
             "changed to 8' in place (%.1f s): label %r, its strongest partial %.0f Hz (c' 262) (%s)"
             % (time.time() - t0, st8.get("label"), peak8, r.get("error", s.get("error", "ok"))))
        r = H.call({"call": "draft_stop", "stop": nm, "remove": 1})
        want(len(r.get("draft", {}).get("stops", [])) == len(first["stops"]), "removed: the organ's stops as they were")
        H.call({"call": "draft_revert"})
        H.render(1.0)

    # THE REFERENCE: the Major Principal's cut-up raised -- the ranks whose speech is scaled from its
    # ("modes") voiced again with it; put back, every rank as opened
    REF = first["ranks"].get("AudsleyOrganProperties")
    deps = [k for k, v in first["ranks"].items() if v["build"]["place"].get("speech") == "modes"]

    def voice_rank(rank, build, what, limit=900):
        t0 = time.time()
        r = H.call({"call": "rank_voice", "rank": rank, "build": build})
        if not r.get("ok", True):
            want(False, "%s: %s" % (what, r.get("error")))
            return None
        while True:
            H.render(0.1)
            s = H.call({"call": "draft", "full": 0})["draft"]
            if not s.get("busy") and (s.get("error") or s.get("playing")):
                return s, time.time() - t0
            if time.time() - t0 > limit:
                want(False, "%s: still voicing after %d s" % (what, limit))
                return None
    if REF:
        rb = json.loads(json.dumps(REF["build"]))
        rb["pipe"]["cutup"] = rb["pipe"]["cutup"] * 1.3
        got = voice_rank("AudsleyOrganProperties", rb, "the reference's cut-up raised")
        if got:
            s, sec = got
            full = H.call({"call": "draft"})["draft"]
            moved = [k for k in deps if full["ranks"][k]["voiced"]
                     and full["ranks"][k]["build"]["place"].get("speech_ref") != first["ranks"][k]["build"]["place"].get("speech_ref")]
            others = all(full["ranks"][k]["gain"] == v["gain"] for k, v in first["ranks"].items()
                         if k not in deps and k != "AudsleyOrganProperties"
                         and not isinstance(v["build"].get("balance"), (int, float)))     # (the pinned follow it)
            want(not s.get("error") and len(moved) == len(deps) and others,
                 "the reference voiced again in %.0f s: %d of %d ranks scaled from its speech followed, the unpinned rest kept (%s)"
                 % (sec, len(moved), len(deps), s.get("error", "no error")))
            got = voice_rank("AudsleyOrganProperties", REF["build"], "the reference put back")
            if got:
                s, sec = got
                full = H.call({"call": "draft"})["draft"]
                back = all(full["ranks"][k]["gain"] == v["gain"] and not full["ranks"][k]["voiced"]
                           and full["ranks"][k]["build"] == v["build"] for k, v in first["ranks"].items())
                want(back, "the reference put back (%.0f s): every rank as opened, to the bit" % sec)
    # FROM SCRATCH: an empty organ on Audsley's console -- its couplers and tremulants, no ranks, the
    # room the stop word and the pipe kinds leave -- and a stopped flute 8' built up in it, played
    r = H.call({"call": "organ_draft", "row": 0, "frame": [19, 40], "empty": 1})
    d = r.get("draft", {})
    typed = [x for x in d.get("stops", []) if x.get("type")]
    want(r.get("ok", True) and not typed and d.get("room", 0) >= 40 and len(d.get("stops", [])) > 0,
         "an empty organ: %d tabs (couplers, tremulants), no ranks, room for %s (%s)"
         % (len(d.get("stops", [])), d.get("room"), r.get("error", "ok")))
    H.render(2.0)
    t0 = time.time()
    r = H.call({"call": "draft_new", "type": "stopped", "pitch": 1.0, "division": 0})
    while r.get("ok", True):
        H.render(0.1)
        s = H.call({"call": "draft", "full": 0})["draft"]
        if not s.get("busy") and (s.get("error") or s.get("playing")):
            break
        if time.time() - t0 > 300:
            break
    full = H.call({"call": "draft"})["draft"]
    H.call({"call": "part_set", "row": 0, "channel": 0})
    lv, xs = U.play(H, 0, {r.get("name", "")}, 2.0)
    y = xs[int(0.25 * H.sr):]
    P = np.abs(np.fft.rfft(y * np.hanning(len(y))))
    f = np.fft.rfftfreq(len(y), 1.0 / H.sr)
    pk = f[np.argmax(P * (f > 100))]
    want(r.get("name") == "stopped flute 8" and lv > -70 and abs(pk / 261.63 - 1) < 0.03 and full.get("room") == d.get("room", 0) - 1,
         "built from scratch in %.1f s: %r, drawn alone %.1f dB, its strongest partial %.0f Hz (c' 262), room %s (%s)"
         % (time.time() - t0, r.get("name"), lv, pk, full.get("room"), r.get("error", s.get("error", "ok"))))
    H.d.nv_host_close(H.h)
    return wrong


def main(argv):
    import user_organ_check as U
    nvx = argv[1]
    if "--main" in argv:
        return min(main_host(nvx, argv[argv.index("--main") + 1]), 100)
    d = tempfile.mkdtemp(prefix="builder_")
    try:
        wrong = subprocess.run([sys.executable, os.path.join(HERE, "examples", "user_organ_check.py"), nvx, "--builtin",
                                d, os.path.join(d, "builtin.npy")]).returncode
        wrong += subprocess.run([sys.executable, os.path.abspath(__file__), nvx, "--main", d]).returncode
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print("builder card's draft: %d wrong" % wrong)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
