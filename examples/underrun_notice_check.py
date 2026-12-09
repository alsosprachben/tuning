#!/usr/bin/env python3
"""THE UNDERRUNS' NOTICE (nui/nui.cpp: underrun_notice): three dropouts in
fifteen seconds and a notice shows at the bottom left for three seconds, its
key opening the Setup card's THIS DEVICE.

    python3 examples/underrun_notice_check.py EXPORT.nvx OUTDIR [--layouts=NAME,...]

Headless, silent, a session of its own, as nui_load_check.py (its layouts and
its audit reader). A script's "meters JSON" steps raise the underrun count:

  - few:   two dropouts -- no notice;
  - burst: the count up by 40 in a quarter second (one stall) -- no notice;
  - many:  three dropouts -- the notice, inside the screen and whole; gone
           four seconds later;
  - go:    its key tapped -- the notice gone and the device's settings shown.

Exit 1 if anything is off.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "examples"))
import nui_load_check as L

KEY, WORD, THERE = "DEVICE SETUP", "UNDERRUNS", "DEVICE BUFFER, IN BURSTS"


def play(nvx, out, lay, tag, steps):
    name, nlay, size, safe = lay[:4]
    tag = "%s_%s" % (name, tag)
    sess = os.path.join(out, tag + ".session.json")
    with open(sess, "w") as f:
        f.write("{}\n")
    aud = os.path.join(out, tag + ".audit.txt")
    if os.path.exists(aud):
        os.remove(aud)
    script = os.path.join(out, tag + ".script.txt")
    shots = [s.split(" ", 1)[1] for s in steps if s.startswith("shot ")]
    with open(script, "w") as f:
        f.write("\n".join(steps + ["quit"]) + "\n")
    env = dict(os.environ, SDL_VIDEODRIVER="offscreen", NUI_LAYOUT=nlay, NUI_SIZE=size, NUI_SCRIPT=script, NUI_TEXT_AUDIT=aud,
               NUI_TEXT_AUDIT_ALL="1", NUI_LANG="en")
    if safe:
        env["NUI_SAFE"] = safe
    with open(os.path.join(out, tag + ".log"), "w") as log:
        subprocess.run([os.path.join(HERE, "nvlive"), nvx, "--session=" + sess, "--app-windowed", "--midi=/dev/null", "--device=null",
                        "--android-rows"], env=env, stdout=log, stderr=log, timeout=300)
    try:
        from PIL import Image
        for p in shots:
            if os.path.exists(p):
                Image.open(p).save(p[:-4] + ".png")
    except ImportError:
        pass
    for p in shots:
        if os.path.exists(p):
            os.remove(p)
    return L.audit_sections(aud)


def rises(n, by=1, gap=700):
    s, c = [], 0
    for _ in range(n):
        c += by
        s += ["meters " + json.dumps({"underruns": c}), "wait %d" % gap]
    return s


def main(argv):
    opt = dict(a[2:].split("=", 1) for a in argv[1:] if a.startswith("--") and "=" in a)
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        print(__doc__)
        return 2
    nvx, out = args
    os.makedirs(out, exist_ok=True)
    want = opt.get("layouts")
    bad = []
    for lay in L.LAYOUTS:
        name = lay[0]
        if want and name not in want.split(","):
            continue
        shot = lambda t: "shot " + os.path.join(out, "%s_%s.ppm" % (name, t))
        base = ["wait 3000", "meters " + json.dumps({"underruns": 0}), "wait 300"]
        few = play(nvx, out, lay, "few", base + rises(2) + [shot("few")])
        burst = play(nvx, out, lay, "burst", base + rises(4, 10, 60) + ["wait 600", shot("burst")])
        many = play(nvx, out, lay, "many", base + rises(3) + [shot("many"), "wait 4000", shot("gone")])
        for what, secs in (("two dropouts", few), ("one stall", burst)):
            if not secs or KEY in secs[-1][0]:
                bad.append("%s: %s: %s" % (name, what, "the notice shown" if secs else "no audit"))
        if len(many) != 2:
            bad.append("%s: three dropouts: %d shots audited" % (name, len(many)))
            continue
        texts, faults = many[0]
        kb, wb = texts.get(KEY, []), [b for b in texts.get(WORD, [])]
        if len(kb) != 1 or not wb:
            bad.append("%s: three dropouts: the key drawn %d time(s), the word %d" % (name, len(kb), len(wb)))
            continue
        for f in faults:                        # (it lies OVER the card: what it covers is not a fault; cut or spilling is)
            if f.startswith("OVERLAP") or f.startswith("SPILL"):    # (...nor its words measured against a key beneath)
                continue
            if KEY in f or ("\t" + WORD + "\t") in f + "\t":
                bad.append("%s: %s" % (name, f.replace("\t", " | ")))
        if KEY in many[1][0]:
            bad.append("%s: the notice still there four seconds later" % name)
        x0, y0, x1, y1 = kb[0]
        if min(x0, wb[0][0]) < 0 or wb[0][2] > x0 or y0 < 0:
            bad.append("%s: the notice's word %r and key %r: off the screen, or one over the other" % (name, wb[0], kb[0]))
        go = play(nvx, out, lay, "go", base + rises(3) + ["tap %.1f %.1f" % ((x0 + x1) / 2, (y0 + y1) / 2), "wait 800", shot("go")])
        if not go or KEY in go[-1][0]:
            bad.append("%s: the key tapped: the notice %s" % (name, "still there" if go else "not audited"))
        elif THERE not in go[-1][0]:
            bad.append("%s: the key tapped: the device's settings are not shown" % name)
        print("%s: the notice's key at %.0f,%.0f to %.0f,%.0f" % (name, x0, y0, x1, y1), flush=True)
    for b in bad:
        print("WRONG " + b)
    print("underrun notice check: %d wrong" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
