#!/usr/bin/env python3
"""THE NATIVE INTERFACE's TOUR: every card, in the states that change what
it shows, in both layouts -- each frame's text audited (nui.cpp's
NUI_TEXT_AUDIT): a text cut with an ellipsis (CUT), two texts on each other
(OVERLAP), two on one line closer than a space
(CROWD), a text past the edge of its button, pocket or plate (SPILL).

    python3 examples/nui_tour.py EXPORT.nvx OUTDIR [--layout=laptop|ipad|both]
                                 [--session=SESSION.json] [--keep-ppm] [--states=NAME,...]

Headless (SDL's offscreen driver), silent (ALSA's null device), on a COPY of
the session (nvlive saves its session at exit). The part on row 1 is set to
each state's patch by the engine's own call (part_pick, by the patches
call's pick numbers, read from an engine opened here); the cards are reached
by tapping their keys, as a finger would. Writes OUTDIR/LAYOUT/*.png and
OUTDIR/audit.txt, prints the counts; exit 1 if anything was found.
"""
import ctypes
import json
import os

os.environ.setdefault("FLUE_JET", "carried")    # (the organs are built on the carried jet: organ_construct.jet_guard)
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

CARDS = ["parts", "scenes", "library", "stops", "builder", "piano", "voice", "play", "seq", "amp", "effects", "matrix", "channels",
         "tuning", "control", "files", "setup"]
# (each state: the patch put on part 1, and the cards whose look it changes -- every card for the first)
STATES = [
    ("lead", dict(program=84, variation=0), CARDS),
    ("moogbass", dict(program=38, variation=0), ["library", "voice", "amp"]),
    ("synthstrings", dict(program=50, variation=0), ["voice"]),
    ("squarelead", dict(program=80, variation=0), ["voice"]),
    ("synthbrass", dict(program=62, variation=0), ["voice"]),
    ("drawbar", dict(program=16, variation=0), ["stops", "amp", "piano"]),
    ("church", dict(program=19, variation=0), ["stops"]),
    ("digichurch", dict(program=16, variation=29), ["voice"]),      # (a synth fitted to a pipe: the pipe's knobs)
    ("voicedpipe", dict(program=19, variation=43), ["voice"]),      # (the pipe bench)
    ("audsley", dict(program=19, variation=40), ["stops", "parts"]),     # (a console organ: the card its part's keyboard's)
    ("french", dict(program=19, variation=41), ["stops", "builder", "tuning"]),   # (the French organ: its jamb, its layers listed, Bédos' temperament)
    ("german", dict(program=19, variation=42), ["stops", "builder"]),   # (the German organ: its 48 tabs on four keyboards, its layers listed)
    ("myorgan", dict(pick=0x10000), ["library", "parts", "stops"]),   # (a user organ: organs.json's first, MY ORGANS)
    ("organ40", dict(program=19, variation=40), ["library"]),      # (a bank of a program: the Organ family, 19 lit, its banks)
    ("harmonium", dict(program=20, variation=0), ["stops"]),
    ("piano", dict(program=0, variation=0), ["piano", "voice", "amp", "library"]),
    ("upright", dict(program=1, variation=0), ["voice"]),
    ("cp80", dict(program=2, variation=0), ["voice"]),
    ("rhodes", dict(program=4, variation=0), ["voice"]),
    ("fortepiano", dict(program=0, variation=40), ["voice", "piano", "tuning"]),
    ("wurli", dict(program=5, variation=0), ["voice"]),
    ("guitar", dict(program=27, variation=0), ["amp", "voice"]),
    ("harpsichord", dict(program=6, variation=0), ["voice"]),
    ("bass", dict(program=33, variation=0), ["voice"]),
    ("vibraphone", dict(program=11, variation=0), ["voice"]),
    ("timpani", dict(program=47, variation=0), ["voice"]),
    ("accordion", dict(program=21, variation=0), ["voice"]),
    ("harmonica", dict(program=22, variation=0), ["voice"]),
    ("bandoneon", dict(program=23, variation=0), ["voice"]),
    ("choir", dict(program=52, variation=0), ["voice"]),
    ("harp", dict(program=46, variation=0), ["voice"]),
    ("sitar", dict(program=104, variation=0), ["voice"]),
    ("pizzicato", dict(program=45, variation=0), ["voice"]),
    ("clavinet", dict(program=7, variation=0), ["voice"]),
    ("musicbox", dict(program=10, variation=0), ["voice"]),
    ("kalimba", dict(program=108, variation=0), ["voice"]),
    ("harmonium", dict(program=20, variation=0), ["voice"]),
    ("churchorgan", dict(program=19, variation=0), ["voice"]),
    ("drawbarorgan", dict(program=16, variation=0), ["voice"]),
    ("bagpipe", dict(program=109, variation=0), ["voice"]),
    ("woodblock", dict(program=115, variation=0), ["voice"]),
    ("taiko", dict(program=116, variation=0), ["voice"]),
    ("orchhit", dict(program=55, variation=0), ["voice"]),
    ("impacthit", dict(program=55, variation=8), ["voice"]),
    ("oboe", dict(program=68, variation=0), ["voice"]),
    ("altosax", dict(program=65, variation=0), ["voice"]),
    ("flute", dict(program=73, variation=0), ["voice"]),
    ("clarinet", dict(program=71, variation=0), ["voice"]),
    ("kit", dict(program=0, drums=True), ["play", "seq", "piano", "parts", "voice", "library"]),
    ("userkit", dict(program=64, drums=True), ["play"]),
    ("mt32", dict(family="MT-32"), ["library", "parts"]),
]


# (more of a card, by taps in the layout's design units, for the first state only)
EXTRA = {
    ("laptop", "tuning", "fortepiano"): [("part", [(560, 456)]),       # (THIS PART: the fortepiano's own)
                                         ("key", [(1290, 366)]), ("keyg", [(1594, 524)])],   # (CLAVITONE, then G on it)
    ("ipad", "tuning", "fortepiano"): [("part", [(465, 328)]), ("key", [(591, 238)]), ("keyg", [(697, 377)])],
    ("ipad", "tuning", "french"): [("key", [(591, 238)]), ("keyb", [(72, 327)]), ("keybg", [(697, 377)])],   # (the French organ's own temperament on the key page)
    ("ipad", "voice", "lead"): [("page2", [(617, 235)])],      # (a synth with no natural voice: its PANEL)
    ("laptop", "voice", "moogbass"): [("panel", [(368, 364)])],   # (NATURAL VOICE, then PANEL)
    ("ipad", "voice", "moogbass"): [("panel", [(227, 238)])],
    ("ipad", "setup", "lead"): [("device", [(787, 238)])],         # (THIS DEVICE: its third page)
    ("laptop", "play", "lead"): [("vel", [(1184, 364)])],          # (VEL: how hard a touch plays, the keys and pads alike or not)
    ("laptop", "play", "kit"): [("vel", [(1656, 364)]), ("key", [(1656, 364), "press 110 470 200", (1824, 364)])],   # (VEL; VEL shut, a pad struck, then KEY)
    ("laptop", "play", "userkit"): [("key", ["press 110 480 200", (1824, 364)])],
    ("ipad", "seq", "kit"): [("play", [(90, 285)]), ("stopped", [(90, 285)])],
    ("laptop", "seq", "kit"): [("play", [(119, 430)]), ("stopped", [(119, 430)])],
    ("laptop", "effects", "lead"): [("series", [(138, 542)]), ("multi", [(320, 542)]), ("parallel", [(518, 542)]),
                                    ("delay", [(330, 510)])],
}


def picks(nvx):
    """the engine's patches (the patches call): their pick numbers by program, variation, drums, family"""
    import native as N
    so = N.lib()
    so.nv_host_open_args.restype = ctypes.c_void_p
    so.nv_host_open_args.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_char_p), ctypes.c_char_p, ctypes.c_int]
    so.nv_ui_call.restype = ctypes.c_void_p
    so.nv_ui_call.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p]
    so.nv_ui_free.argtypes = [ctypes.c_void_p]
    so.nv_host_close.argtypes = [ctypes.c_void_p]
    av = [b"nvlive", nvx.encode(), b"--program=0", b"--cpu", b"--no-pipeline", b"--no-register", b"--no-drums"]
    h = so.nv_host_open_args(len(av), (ctypes.c_char_p * len(av))(*av), ctypes.create_string_buffer(256), 256)
    assert h, "the engine would not open"
    p = so.nv_ui_call(h, None, b'{"call":"patches"}')
    out = json.loads(ctypes.string_at(p).decode())["patches"]
    so.nv_ui_free(p)
    so.nv_host_close(h)
    return out


def pick_for(ps, want):
    if "pick" in want:                  # (a pick as it is: the player's own organ, organs.json's)
        return want["pick"]
    for p in ps:
        if "family" in want:
            if want["family"].lower() in json.dumps(p).lower():
                return p["pick"]
            continue
        if bool(p.get("drums")) == bool(want.get("drums")) and p["program"] == want["program"] and \
                (want.get("drums") or p.get("variation", 0) == want.get("variation", 0)):
            return p["pick"]
    raise SystemExit("no patch for %r" % want)


def tab_xy(layout, i):
    """a card key's centre, in the layout's design units (nui.cpp's draw)"""
    n = len(CARDS)
    if layout == "ipad":
        w = (1113 - 4 * n - 44) / n
        return 10 + i * (w + 4) + w / 2, 182
    w = (1892 - 8 * n - 56) / n
    return 14 + i * (w + 8) + w / 2, 299


def help_xy(layout):
    n = len(CARDS)
    if layout == "ipad":
        w = (1113 - 4 * n - 44) / n
        return 10 + n * (w + 4) + 22, 182
    w = (1892 - 8 * n - 56) / n
    return 14 + n * (w + 8) + 28, 299


def tour(nvx, out, layout, session, ps, keep_ppm):
    d = os.path.join(out, layout)
    os.makedirs(d, exist_ok=True)
    sess = os.path.join(d, "session.json")
    if session and os.path.exists(session):
        shutil.copy(session, sess)
    else:
        with open(sess, "w") as fh:
            fh.write("{}\n")
    # THE PLAYER's OWN ORGAN beside it (the myorgan state's): Audsley's described,
    # less its Trumpet, on his frame
    sys.path.insert(0, os.path.join(HERE, "examples"))
    import organ_construct as OC
    desc = json.loads(OC.organ_json("audsley"))
    desc["stops"] = [x for x in desc["stops"] if x["name"] != "trumpet 8"]
    desc["stop_rows"] = [[n for n in r if n != "trumpet 8"] for r in desc["stop_rows"]]
    desc["crescendo_order"] = [n for n in desc["crescendo_order"] if n != "trumpet 8"]
    with open(os.path.join(d, "organs.json"), "w") as fh:
        json.dump({"organs": [{"id": "organ-1", "name": "Chapel in the attic", "frame": [19, 40], "desc": desc}]}, fh)
    steps = ["wait 3000"]
    shots = []
    for name, want, cards in STATES:
        # (an organ is built before it plays, and its part's words change then: the Library's shot waits for it)
        slow = cards[:1] == ["library"] and (want.get("pick") or (want.get("program") == 19 and want.get("variation", 0) >= 40))
        steps += ['call {"call":"part_pick","row":0,"pick":%d}' % pick_for(ps, want), "wait %d" % (6000 if slow else 600)]
        for c in cards:
            x, y = tab_xy(layout, CARDS.index(c))
            ppm = os.path.join(d, "%s_%s.ppm" % (name, c))
            steps += ["tap %.0f %.0f" % (x, y), "wait 500", "shot " + ppm]
            shots.append(ppm)
            # (what a card hides behind a touch: the iPad's second Synth page, the insertion
            #  families with the longest type names)
            for extra, taps in EXTRA.get((layout, c, name), []):
                ppm = os.path.join(d, "%s_%s_%s.ppm" % (name, c, extra))
                for t in taps:
                    steps += [t if isinstance(t, str) else "tap %.0f %.0f" % t, "wait 400"]   # (a step as it is: "press X Y MS")
                steps += ["shot " + ppm]
                shots.append(ppm)
    # THE ORGAN BUILDER, layer by layer: on the part's built-in organ, browsing (PIPES, a built-in
    # pipe's values); then a new organ of mine -- a 32' trumpet pipe from Audsley's Trumpet, a rank of
    # it, Audsley's Pedal, the stop on it -- and its pipe (knobs), rank, divisions, the stop; TYPE open
    # (the list's first row's centre; the TYPE key's)
    B = {"laptop": dict(row=(344, 585, 46), stop=(344, 583), find=(132, 534), div=(826, 599)),
         "ipad": dict(row=(220, 454, 40), stop=(220, 442), find=(80, 404), div=(564, 456))}[layout]

    def shot(nm):
        ppm = os.path.join(d, "builder_%s.ppm" % nm)
        steps.append("shot " + ppm)
        shots.append(ppm)
    builder = "tap %.0f %.0f" % tab_xy(layout, CARDS.index("builder"))
    parts = "tap %.0f %.0f" % tab_xy(layout, CARDS.index("parts"))
    steps += ['call {"call":"draft_close"}', builder, "wait 500", "page 0", "wait 300"]
    shot("browse")
    steps += ["tap %.0f %.0f" % B["row"][:2], "wait 400"]
    shot("pipe_builtin")
    steps += ['call {"call":"organ_new","name":"Test","row":0}',
              'call {"call":"pipe_new","type":"trumpet","length":0.25,"from":"audsley:AudsleyTrumpetProperties"}',
              'call {"call":"rank_new","pipe":"my:p1"}',
              'call {"call":"organ_division","add":"audsley:div6"}',
              'call {"call":"stop_add","rank":"my:r1","division":0}',
              'call {"call":"division_new","from":"audsley:div0"}', "wait 4000",
              parts, "wait 300", builder, "wait 500", "page 0", "wait 300", "tap %.0f %.0f" % B["row"][:2], "wait 400"]
    shot("pipe_mine")
    steps += ["page 1", "wait 300", "tap %.0f %.0f" % B["row"][:2], "wait 400"]
    shot("rank_mine")
    steps += ["tap %.0f %.0f" % B["div"], "wait 400"]     # (the rank's division key: its choices)
    shot("rank_divs")
    steps += ["tap %.0f %.0f" % B["div"], "wait 300"]
    steps += ["page 2", "wait 300", "tap %.0f %.0f" % B["row"][:2], "wait 400"]
    shot("division")
    steps += ["page 3", "wait 300", "tap %.0f %.0f" % B["stop"], "wait 400"]
    shot("stop")
    steps += ["page 0", "wait 300", "tap %.0f %.0f" % B["find"], "wait 400"]
    shot("find_types")
    steps += ["tap %.0f %.0f" % B["find"], "wait 300"]
    x, y = help_xy(layout)
    ppm = os.path.join(d, "help.ppm")
    steps += ["tap %.0f %.0f" % (x, y), "wait 500", "shot " + ppm, "quit"]
    shots.append(ppm)
    script = os.path.join(d, "script.txt")
    with open(script, "w") as fh:
        fh.write("\n".join(steps) + "\n")
    rep = os.path.join(d, "audit.txt")
    if os.path.exists(rep):
        os.remove(rep)
    size = "2266x1488" if layout == "ipad" else "1920x1080"
    if layout == "laptop" and os.environ.get("NUI_TOUR_SIZE"):     # (a Mac's window: its shape, at its Retina pixels)
        size = os.environ["NUI_TOUR_SIZE"]
    env = dict(os.environ, SDL_VIDEODRIVER="offscreen", NUI_SIZE=size, NUI_SCRIPT=script, NUI_TEXT_AUDIT=rep,
               NUI_LAYOUT=layout)
    with open(os.path.join(d, "run.log"), "w") as log:
        rc = subprocess.run([os.path.join(HERE, "nvlive"), nvx, "--session=" + sess, "--app-windowed",
                             "--midi=/dev/null", "--device=null"], env=env, stdout=log, stderr=log,
                            timeout=900).returncode
    from PIL import Image
    for s in shots:
        if os.path.exists(s):
            Image.open(s).save(s[:-4] + ".png")
            if not keep_ppm:
                os.remove(s)
    return rc, rep


def main(argv):
    opt = {a[2:].split("=", 1)[0]: (a.split("=", 1)[1] if "=" in a else True) for a in argv if a.startswith("--")}
    args = [a for a in argv if not a.startswith("--")]
    if len(args) < 2:
        print(__doc__)
        return 2
    nvx, out = os.path.abspath(args[0]), os.path.abspath(args[1])
    if opt.get("states"):               # (--states=a,b: those states alone, in their order)
        global STATES
        keep = str(opt["states"]).split(",")
        STATES = [st for st in STATES if st[0] in keep]
    layouts = ["laptop", "ipad"] if opt.get("layout", "both") == "both" else [opt["layout"]]
    ps = picks(nvx)
    total = {"CUT": 0, "OVERLAP": 0, "CROWD": 0, "SPILL": 0}
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "audit.txt"), "w") as all_:
        for lay in layouts:
            rc, rep = tour(nvx, out, lay, opt.get("session"), ps, opt.get("keep-ppm"))
            if rc:
                print("%s: nvlive exited %d (see %s/run.log)" % (lay, rc, os.path.join(out, lay)))
            n = {"CUT": 0, "OVERLAP": 0, "CROWD": 0, "SPILL": 0}
            seen = set()
            for line in open(rep) if os.path.exists(rep) else []:
                all_.write(line.replace("== ", "== %s/" % lay, 1) if line.startswith("== ") else line)
                k = line.split("\t", 1)[0]
                if k in n:
                    key = (k, line.split("\t")[1:3] and tuple(line.split("\t")[1:3]))
                    if key not in seen:     # (the same fault on every card: counted once)
                        seen.add(key)
                        n[k] += 1
            print("%s: %d cut, %d overlapping, %d crowded, %d spilling (distinct)" % (lay, n["CUT"], n["OVERLAP"], n["CROWD"], n["SPILL"]))
            for k in n:
                total[k] += n[k]
    print("audit: %s" % os.path.join(out, "audit.txt"))
    return 1 if any(total.values()) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
