#!/usr/bin/env python3
"""THE DISPLAY's LOAD READOUT HOLDS ITS PLACE (nui/panel.h: load_block, the
laptop's and the iPad's; load_line, the phone's): the CPU's share, the voices
sounding, the warning under or before them -- in every layout and language,

  - a number changing moves nothing: each label where it was, each number
    ending where it ended, at 8% and 7 voices as at 100% and 12345 ("the words
    around the CPU and voice totals move, because the numbers don't have
    padding" -- Ben, three times);
  - the numbers end where the display's text ends: as far from its right edge
    as the part's line starts from its left;
  - a warning never takes the load's place: with an underrun count lit the
    phone still shows its CPU and voices, the warning before them ("when the
    amber shows underruns on the iPhone, the cpu display is overwritten");
  - nothing in the display cut, on anything, crowded or spilling (the text
    audit; what it finds elsewhere on the screen is listed, not counted).

    python3 examples/nui_load_check.py EXPORT.nvx OUTDIR [--lang=en,de,es,fr,ja] [--layouts=NAME,...]

Headless (SDL's offscreen driver), silent (ALSA's null device), a session of
its own. One run a layout and language: a script's "meters JSON" steps put
the figures over the engine's, a shot each (OUTDIR/*.png: the display),
every text's box read from the audit (NUI_TEXT_AUDIT_ALL). Exit 1 if
anything is off.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (name, NUI_LAYOUT, NUI_SIZE, NUI_SAFE, the display's X, W and its text's inset, its Y and H -- panel.h's, in
#  design units -- and the display's part of the shot, for the eye)
LAYOUTS = [
    ("laptop", "laptop", "1920x1080", None, 26.0, 1424.0, 14.0, 22.0, 232.0, (0.0, 0.0, 0.78, 0.25)),
    ("ipad_mini", "ipad", "2266x1488", None, 14.0, 790.0, 8.0, 12.0, 140.0, (0.0, 0.0, 0.73, 0.22)),
    ("ipad_11", "ipad", "2360x1640", None, 14.0, 790.0, 8.0, 12.0, 140.0, (0.0, 0.0, 0.73, 0.22)),
    ("phone_promax", "phone", "2868x1320", "186,0,2496,1257", 6.0, 560.0, 8.0, 4.0, 48.0, (0.0, 0.0, 1.0, 0.09)),
    ("phone_small", "phone", "2340x1080", "141,0,2058,1017", 6.0, 560.0, 8.0, 4.0, 48.0, (0.0, 0.0, 1.0, 0.09)),
]
# (a state: the figures, the load's percent, the voices, a warning's count -- the CPU alone at rest, the GPU's label when busy)
STATES = [
    ("idle", dict(gpu=False, ms_mean=0.21, budget_ms=2.667, voices=7, underruns=0), 8, 7, 0),
    ("busy", dict(gpu=True, ms_mean=2.667, budget_ms=2.667, voices=12345, underruns=0), 100, 12345, 0),
    ("warn", dict(gpu=True, ms_mean=2.667, budget_ms=2.667, voices=12345, underruns=12), 100, 12345, 12),
]
EPS = 0.26      # (design units: a quarter of one -- under a pixel on every screen)


def table(lang):
    if lang == "en":
        return {}
    with open(os.path.join(HERE, "ui", "lang", lang + ".json"), encoding="utf-8") as f:
        return json.load(f)


def audit_sections(path):
    """the audit's shots in order: (texts {string: [(x0, y0, x1, y1)]}, faults [line])"""
    out = []
    if not os.path.exists(path):
        return out
    for ln in open(path, encoding="utf-8", errors="replace").read().split("\n"):
        if ln.startswith("== "):
            out.append(({}, []))
        elif out and ln.startswith("TEXT\t"):
            _, s, box = ln.split("\t")
            xy, wh = box.split(" ")
            x, y = (float(v) for v in xy.split(","))
            w, h = (float(v) for v in wh.split("x"))
            out[-1][0].setdefault(s, []).append((x, y, x + w, y + h))
        elif out and ln.strip():
            out[-1][1].append(ln)
    return out


def run(nvx, out, lay, lang):
    name, nlay, size, safe, X, W, inset, Y, H, box = lay
    tag = "%s_%s" % (name, lang)
    sess = os.path.join(out, tag + ".session.json")
    with open(sess, "w") as f:
        f.write("{}\n")
    aud = os.path.join(out, tag + ".audit.txt")
    if os.path.exists(aud):
        os.replace(aud, aud + ".prev")
    steps = ["wait 3000"]
    for st, m, _, _, _ in STATES:
        steps += ["meters " + json.dumps(m), "wait 300", "shot " + os.path.join(out, "%s_%s.ppm" % (tag, st))]
    steps.append("quit")
    script = os.path.join(out, tag + ".script.txt")
    with open(script, "w") as f:
        f.write("\n".join(steps) + "\n")
    env = dict(os.environ, SDL_VIDEODRIVER="offscreen", NUI_LAYOUT=nlay, NUI_SIZE=size, NUI_SCRIPT=script,
               NUI_TEXT_AUDIT=aud, NUI_TEXT_AUDIT_ALL="1", NUI_LANG=lang)
    if safe:
        env["NUI_SAFE"] = safe
    with open(os.path.join(out, tag + ".log"), "w") as log:
        rc = subprocess.run([os.path.join(HERE, "nvlive"), nvx, "--session=" + sess, "--app-windowed", "--midi=/dev/null",
                             "--device=null"], env=env, stdout=log, stderr=log, timeout=300).returncode
    try:
        from PIL import Image
        for st, _, _, _, _ in STATES:
            p = os.path.join(out, "%s_%s.ppm" % (tag, st))
            if os.path.exists(p):
                im = Image.open(p)
                w, h = im.size
                im.crop((int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h))).save(p[:-4] + ".png")
    except ImportError:
        pass
    for st, _, _, _, _ in STATES:               # (a frame is 11 MB: 75 of them a run)
        p = os.path.join(out, "%s_%s.ppm" % (tag, st))
        if os.path.exists(p):
            os.remove(p)
    return rc, audit_sections(aud)


def one(texts, s, what, bad, rect):
    """the one box of text s in the display (rect: its x0, y0, x1, y1) in a shot -- None, and said, if it is
    not there once (a card under the display may have the same word: a VOIX column)"""
    b = [q for q in texts.get(s, []) if rect[0] - 1 <= q[0] and q[2] <= rect[2] + 1 and rect[1] - 1 <= q[1] and q[3] <= rect[3] + 1]
    if len(b) != 1:
        bad.append("%s: %r drawn %d time(s)" % (what, s, len(b)))
        return None
    return b[0]


def check(lay, lang, rc, secs):
    name, nlay, size, safe, X, W, inset, Y, H, box = lay
    T = table(lang)
    bad, other = [], []
    if rc != 0 or len(secs) != len(STATES):
        return ["the run: rc %d, %d of %d shots" % (rc, len(secs), len(STATES))], other

    def in_display(texts, s):
        """is text s (as drawn, or the start of it where it was cut) one of the display's?"""
        for t, bs in texts.items():
            if t == s or (t.endswith("\u2026") and s.startswith(t[:-1])):
                if any(X - 1 <= b[0] and b[2] <= X + W + 1 and Y - 1 <= b[1] and b[3] <= Y + H + 1 for b in bs):
                    return True
        return False
    right = X + W - inset
    rect = (X, Y, X + W, Y + H)
    voices_l = T.get("VOICES", "VOICES")
    under = T.get("UNDERRUNS {0}", "UNDERRUNS {0}")
    fmt = T.get("%s %d%% · %d V", "%s %d%% · %d V")
    seen = {}       # (what: its place in the first state that has it)

    def same(what, v, st):
        if what in seen and abs(seen[what][0] - v) > EPS:
            bad.append("%s moved: %.2f in %s, %.2f in %s" % (what, seen[what][0], seen[what][1], v, st))
        seen.setdefault(what, (v, st))

    for (st, m, cpu, voices, nunder), (texts, faults) in zip(STATES, secs):
        for f in faults:
            w = f.split("\t")
            mine = any(in_display(texts, t) for t in (w[1:3] if w[0] in ("OVERLAP", "CROWD") else w[1:2]))
            (bad if mine else other).append("%s: %s" % (st, f.replace("\t", " | ")))
        # (the part's line: where the display's text starts -- the leftmost text at the display's top that
        #  begins with the word; the PART keys beside the display begin with it too, further right)
        part = sorted(((s, b) for s, bs in texts.items() for b in bs if s.startswith(T.get("PART", "PART")) and b[1] < 60.0),
                      key=lambda sb: sb[1][0])
        warn = under.replace("{0}", str(nunder))
        if nlay == "phone":
            f2 = fmt.replace("%d", "%3d", 1)
            i = f2.find("%d", f2.find("%3d") + 3)
            f2 = f2[:i] + "%4d" + f2[i + 2:]
            line = f2 % ("GPU" if m["gpu"] else "CPU", cpu, min(voices, 9999))
            b = one(texts, line, st + ": the load's line", bad, rect)
            if b:
                same("the load's line's left edge", b[0], st)
                if abs(b[2] - right) > EPS:
                    bad.append("%s: the load ends at %.2f, the display's text at %.2f" % (st, b[2], right))
                wb = texts.get(warn, [])
                if nunder and len(wb) == 1:
                    if wb[0][2] > b[0] - 6:
                        bad.append("%s: the warning (to %.2f) runs into the load (from %.2f)" % (st, wb[0][2], b[0]))
                    if part and part[0][1][2] > wb[0][0] - 6:
                        bad.append("%s: the part's line (to %.2f) runs into the warning (from %.2f)" % (st, part[0][1][2], wb[0][0]))
                elif nunder:
                    bad.append("%s: the warning %r drawn %d time(s)" % (st, warn, len(wb)))
                elif part and part[0][1][2] > b[0] - 6:
                    bad.append("%s: the part's line (to %.2f) runs into the load (from %.2f)" % (st, part[0][1][2], b[0]))
        else:
            lb = one(texts, "GPU+CPU" if m["gpu"] else "CPU", st + ": the load's label", bad, rect)
            vb = one(texts, voices_l, st + ": the voices' label", bad, rect)
            # (a 7 is on the meters too -- channel 7: a number is the one on its label's line)
            nbs = [b for b in texts.get("%d%%" % cpu, []) if lb and abs(b[1] - lb[1]) < 1.0]
            cand = [b for b in texts.get(str(voices), []) if vb and abs(b[1] - vb[1]) < 1.0]
            if len(nbs) != 1:
                bad.append("%s: the load's number %d%% drawn %d time(s) on its line" % (st, cpu, len(nbs)))
            if len(cand) != 1:
                bad.append("%s: the voices' number %d drawn %d time(s) on its line" % (st, voices, len(cand)))
            nb = nbs[0] if len(nbs) == 1 else None
            if lb and vb and nb and len(cand) == 1:
                same("the labels' left edge", lb[0], st)
                same("the voices' label's left edge", vb[0], st)
                if abs(lb[0] - vb[0]) > EPS:
                    bad.append("%s: the two labels start apart (%.2f, %.2f)" % (st, lb[0], vb[0]))
                for what, b in (("the load's number", nb), ("the voices' number", cand[0])):
                    if abs(b[2] - right) > EPS:
                        bad.append("%s: %s ends at %.2f, the display's text at %.2f" % (st, what, b[2], right))
                for what, l, n in (("the load", lb, nb), ("the voices", vb, cand[0])):
                    if n[0] - l[2] < 5:
                        bad.append("%s: %s: its number %.2f after its label" % (st, what, n[0] - l[2]))
                if nunder:
                    wb = one(texts, warn, st + ": the warning", bad, rect)
                    if wb:
                        if abs(wb[0] - lb[0]) > EPS:
                            bad.append("%s: the warning starts at %.2f, the labels at %.2f" % (st, wb[0], lb[0]))
                        if wb[2] > right + EPS:
                            bad.append("%s: the warning runs to %.2f, past the display's text (%.2f)" % (st, wb[2], right))
        if not part:
            bad.append("%s: no part's line" % st)
        elif abs(part[0][1][0] - (X + inset)) > EPS:
            bad.append("%s: the part's line starts at %.2f, not %.2f in from the display's edge" % (st, part[0][1][0] - X, inset))
    return bad, other


def main(argv):
    opt = dict(a[2:].split("=", 1) for a in argv[1:] if a.startswith("--") and "=" in a)
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        print(__doc__)
        return 2
    nvx, out = args
    os.makedirs(out, exist_ok=True)
    langs = opt.get("lang", "en,de,es,fr,ja").split(",")
    only = opt.get("layouts", "").split(",") if opt.get("layouts") else None
    nbad, others = 0, {}
    for lay in LAYOUTS:
        if only and lay[0] not in only:
            continue
        for lang in langs:
            rc, secs = run(nvx, out, lay, lang)
            bad, other = check(lay, lang, rc, secs)
            nbad += len(bad)
            print("%-13s %s: %s" % (lay[0], lang, "ok" if not bad else "%d off" % len(bad)), flush=True)
            for b in bad:
                print("    " + b)
            for o in other:         # (elsewhere on the screen: once each, without its shot's name and its place)
                others.setdefault(" | ".join(o.split(": ", 1)[1].split(" | ")[:3]), set()).add("%s %s" % (lay[0], lang))
    if others:
        print("the audit elsewhere on these screens (not the display's, not counted):")
        for o in sorted(others):
            print("    %s  (%s)" % (o, ", ".join(sorted(others[o]))))
    print("the display's load readout: %d off" % nbad)
    return 1 if nbad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
