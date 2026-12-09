#!/usr/bin/env python3
"""THE ORGAN CONSOLE, checked across the engines.

    python3 examples/organ_console_check.py boxes [--engines=py,pynative,nvrender,live,nvlive] [--keep DIR]
    python3 examples/organ_console_check.py run SCRIPT [ARGS...]    (SCRIPT on the test organ)

THE TEST ORGAN: the church organ (program 19) with its divisions in three
swell boxes -- the Swell (division 2) in box 1 on CC7, the Positive (1) in
box 2 on CC11, the Pedal (3) in box 3 on CC3, each box built differently
(swellbox_more) -- its stop word moved to CC102-105 (CC11 a pedal now), and
its Tremulant shaking the Pedal's chest too (tremulant_more). Never a
program: it exists only in the processes this script starts (`run`), the
exporter's included, so an export made through it is the test organ's.

BOXES: three renders, each one stop drawn -- the gamba (box 1), the flute
(box 2), the bourdon (box 3) -- a held chord, the three pedals closed one
after another (CC7 at 1.5 s, CC11 at 3.5 s, CC3 at 5.5 s). A stop's level
falls when its own pedal closes, and only then; every engine's levels agree
with the Python file renderer's in its steps (within TOL_DB).
"""
import os
import runpy
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

WORD_CCS = (102, 103, 104, 105)
BOX_CCS = (7, 11, 3)
CLOSE_AT = (1.5, 3.5, 5.5)        # each pedal closes over half a second from here
END = 8.0
CHORD = (45, 57, 64)
STOPS = (("gamba 8", 20, 0), ("flute 8", 6, 1), ("bourdon 16", 12, 2))   # (name, bit, its box)
WINDOWS = ((0.6, 1.4), (2.4, 3.4), (4.4, 5.4), (6.4, 7.4))  # before, after each close
# (1.25: nvlive's gamba closes 12.7 dB to live.py's 14.3 on the plain church
#  organ too -- one box, CC7, as it always was: --plain shows it)
TOL_DB = 1.25
SAME_DB = -100.0
HELD_DB = -100.0
SR = 48000


COUPLERS = (("swell to great", (2,), 0, 0), ("swell to great 4", (2,), 0, 12), ("great to pedal", (0,), 3, 0))
DERIVED = ("octave 4 derived", "principal 8", 12)       # (Great: the principal's pipes an octave up)


def test_organ():
    """Make the church organ the test organ, in this process (not with
    CONSOLE_PLAIN=1: the church organ as it is, to tell the boxes' doing from
    what the engines already differ by). CONSOLE_KIND=console: a console
    as well -- a keyboard a division (Great, Positive, Swell, Pedal), three
    coupler tabs, and a derived Octave 4 on the Principal's pipes."""
    import tonelib as T
    import patch_map as PM
    # (GM 19 is a pull of Audsley's organ since 2026-12-09: here it is the organ these tests were
    #  written on -- the pipe kinds' organ, FlueOrganProperties, patch_map's 19.99 -- in this process)
    PM._fill(19, 19, T.FlueOrganProperties)
    if os.environ.get("CONSOLE_PLAIN") == "1":
        return
    c = T.FlueOrganProperties
    if os.environ.get("CONSOLE_KIND") == "console" and not any(r[0] == DERIVED[0] for r in c.stop_ranks):
        src = next(r for r in c.stop_ranks if r[0] == DERIVED[1])
        c.stop_ranks = list(c.stop_ranks) + [(DERIVED[0],) + tuple(src[1:])] + [(t, None, 0.0) for t, *_ in COUPLERS]
        c.rank_divisions = dict(c.rank_divisions, **{DERIVED[0]: 0})
        c.keyboards = (("Great", (0,)), ("Positive", (1,)), ("Swell", (2,)), ("Pedal", (3,)))
        c.couplers = COUPLERS
        c.rank_pipes = {DERIVED[0]: (DERIVED[1], DERIVED[2])}
    c.stop_word_ccs = WORD_CCS
    c.swell_divisions = (2, 1, 3)
    c.swell_box_of = (0, 1, 2)
    c.swell_box_ccs = BOX_CCS
    c.swellbox_more = ({'shutter_m2': c.swellbox_shutter_m2 * 0.6, 'wall_kg_m2': c.swellbox_wall_kg_m2 * 1.5},
                       {'surface_m2': c.swellbox_surface_m2 * 0.5, 'alpha': c.swellbox_alpha * 1.4})
    c.tremulant_more = (("tremulant", (3,)),)


def score(path, bit):
    import mido
    m = mido.MidiFile(ticks_per_beat=480)
    t = mido.MidiTrack()
    m.tracks.append(t)
    tpq = 960                       # ticks a second at 120 bpm
    ev = [(0.0, mido.Message("program_change", program=19))]
    for i, cc in enumerate(WORD_CCS):
        ev.append((0.0, mido.Message("control_change", control=cc, value=(1 << bit >> (7 * i)) & 0x7F)))
    for cc in BOX_CCS:
        ev.append((0.0, mido.Message("control_change", control=cc, value=127)))
    for n in CHORD:
        ev.append((0.2, mido.Message("note_on", note=n, velocity=100)))
    for cc, at in zip(BOX_CCS, CLOSE_AT):     # each pedal closed over half a second
        for k in range(1, 9):
            ev.append((at + 0.5 * k / 8, mido.Message("control_change", control=cc, value=127 - 127 * k // 8)))
    for n in CHORD:
        ev.append((END - 0.3, mido.Message("note_off", note=n, velocity=0)))
    ev.sort(key=lambda e: e[0])
    now = 0
    for at, msg in ev:
        tk = int(round(at * tpq))
        msg.time = tk - now
        now = tk
        t.append(msg)
    m.save(path)
    return ev


def levels(xs):
    """dB in each window, a mono mix: xs = (samples, rate)."""
    x, sr = xs
    x = np.asarray(x, float)
    if x.ndim > 1:
        x = x.mean(axis=1)
    return [10 * np.log10(np.mean(x[int(a * sr):int(b * sr)] ** 2) + 1e-20) for a, b in WINDOWS]


def levels_in(xs, win):
    """dB over one window, a mono mix: xs = (samples, rate)."""
    x, sr = xs
    x = np.asarray(x, float)
    if x.ndim > 1:
        x = x.mean(axis=1)
    return 10 * np.log10(np.mean(x[int(win[0] * sr):int(win[1] * sr)] ** 2) + 1e-30)


def read_wav(path):
    from scipy.io import wavfile
    sr, x = wavfile.read(path)
    if x.dtype.kind == 'i':
        x = x / float(np.iinfo(x.dtype).max)
    return x, sr


ENV = dict(TUNING_REFLECT="0", TUNING_REGISTER="0")


def run_self(args, env=None):
    e = dict(os.environ, **ENV)
    e.update(env or {})
    subprocess.run([sys.executable, os.path.abspath(__file__), "run"] + args, env=e, check=True,
                   stdout=subprocess.DEVNULL)


def eng_py(mid, wav, d, native):
    run_self([os.path.join(HERE, "blockrender.py"), mid, wav, "hybrid440"],
             {"TUNING_NATIVE_TONE": "on" if native else "off"})
    return read_wav(wav)


def nvx(d, live):
    p = os.path.join(d, "test%s%s.nvx" % ("_" + os.environ["CONSOLE_KIND"] if os.environ.get("CONSOLE_KIND") else "",
                                            "_live" if live else ""))
    if not os.path.exists(p):
        run_self([os.path.join(HERE, "examples", "native_export.py"), p] + (["--live"] if live else []))
    return p


def eng_nvrender(mid, wav, d):
    import native as N
    subprocess.run([N.build_nvrender(), nvx(d, False), mid, wav, "--tuner=hybrid440"], check=True, stdout=subprocess.DEVNULL,
                   env=dict(os.environ, **ENV))
    return read_wav(wav)


def eng_nvlive(mid, wav, d, bit):
    import native as N
    # (live draws stops from its panel, not the file's stop word: --stops-at, as the panel posts it)
    subprocess.run([N.build_nvlive(), nvx(d, True), "--test", mid, wav, "--seconds=%g" % END,
                    "--device=null", "--programs", "--stops-at=0.05:%d" % (1 << bit)], check=True, stdout=subprocess.DEVNULL,
                   env=dict(os.environ, **ENV))
    return read_wav(wav)


def eng_live(ev, stops, keyboards=None, end=END, changes=()):
    """live.py through live.Live (no device), the test organ in this process:
    stops (names) drawn as the panel draws them, keyboards the part's channels."""
    os.environ.update(ENV)
    os.environ["TUNING_NATIVE_TONE"] = "off"
    test_organ()
    import blockrender as B
    B.set_sample_rate(SR)
    B.BLK = 128
    import live as L
    part = L.Part(L.patch_for(19, False, "hybrid440"), channel=(keyboards[0] if keyboards else None))
    part.keyboards = list(keyboards) if keyboards else None
    lv = L.Live(program=19, rate=SR, frames=128, capacity=65536, verbose=False, threads=1, gpu=False,
                tuner="hybrid440", parts=[part])
    lv.parts[0].patch.warm()
    import patchsync
    patchsync.sync(lv)
    lv.slab.shed = lambda n, frac: 0
    out, e = [], 0
    for b in range(int(end * SR) // 128):
        while e < len(ev) and int(ev[e][0] * SR) // 128 <= b:
            lv.on_midi(ev[e][1])
            e += 1
        if b == int(0.05 * SR) // 128:        # (the stop drawn as the panel draws it, nvlive's --stops-at)
            lv.set_stops(lv.parts[0], set(stops))
        for at, st in changes:                  # (...and changed, as the panel would)
            if b == int(at * SR) // 128:
                lv.set_stops(lv.parts[0], set(st))
        out.append(np.frombuffer(lv.callback(None, 128, None, 0)[0], np.float32).reshape(-1, 2))
    if lv.cb_exceptions:
        raise SystemExit("live's callback raised: %s" % lv.last_error)
    return np.concatenate(out)


def boxes(opt):
    engines = opt.get("engines", "py,pynative,nvrender,live,nvlive").split(",")
    if "plain" in opt:
        os.environ["CONSOLE_PLAIN"] = "1"
    d = opt.get("keep") or tempfile.mkdtemp(prefix="console_")
    os.makedirs(d, exist_ok=True)
    bad = 0
    for name, bit, box in STOPS:
        mid = os.path.join(d, "box_%s.mid" % name.split()[0])
        ev = score(mid, bit)
        res = {}
        for eng in engines:
            wav = os.path.join(d, "box_%s_%s.wav" % (name.split()[0], eng))
            if eng == "py":
                x = eng_py(mid, wav, d, False)
            elif eng == "pynative":
                x = eng_py(mid, wav, d, True)
            elif eng == "nvrender":
                x = eng_nvrender(mid, wav, d)
            elif eng == "nvlive":
                x = eng_nvlive(mid, wav, d, bit)
            elif eng == "live":
                # (its own process: the test organ and live's state kept out of this one)
                p = os.path.join(d, "box_%s_live.npy" % name.split()[0])
                run_self(["--live-npy", mid, p, str(bit)])
                x = (np.load(p), SR)
            res[eng] = levels(x)
        # each window re the one before: only its own box's pedal moves this stop
        for eng, lv_ in res.items():
            steps = [lv_[i + 1] - lv_[i] for i in range(3)]
            ok = all((s < -3.0) if i == box else (abs(s) < 1.0) for i, s in enumerate(steps))
            bad += not ok
            print("  %-10s %-9s level %6.1f dB, closing box 1/2/3: %+5.1f %+5.1f %+5.1f dB  %s"
                  % (name, eng, lv_[0], steps[0], steps[1], steps[2], "ok" if ok else "WRONG"))
        # ...and like the Python file render, each box's step in every engine (steps,
        # not levels: live has no normalise, and live.py and nvlive already differ
        # by 1-5 dB a stop on the plain church organ -- --plain shows it)
        for eng, lv_ in res.items():
            ref = res.get("py") or res.get("live")
            if ref is None or ref is lv_:
                continue
            dd = max(abs(a - b) for a, b in zip(np.diff(lv_), np.diff(ref)))
            if dd > TOL_DB:
                bad += 1
                print("  %-10s %-9s differs by %.2f dB  WRONG" % (name, eng, dd))
    print("boxes: %d wrong (renders in %s)" % (bad, d))
    return 1 if bad else 0


def score_multi(path, stops, holds, changes=(), end=4.0):
    """A console score: program 19 on the four keyboards' channels, the stop
    word drawing `stops` (names) on the first, and holds [(channel, key, on,
    off)]."""
    import mido
    import tonelib as T
    names = [r[0] for r in T.FlueOrganProperties.stop_ranks]
    ev = [(0.0, mido.Message("program_change", channel=c, program=19)) for c in range(4)]
    for at, st in ((0.0, stops),) + tuple(changes):      # (the stop word, at the start and as it changes)
        word = sum(1 << names.index(n) for n in st)
        ev += [(at, mido.Message("control_change", channel=0, control=cc, value=(word >> (7 * i)) & 0x7F))
               for i, cc in enumerate(WORD_CCS)]
    for c, k, on, off in holds:
        ev.append((on, mido.Message("note_on", channel=c, note=k, velocity=100)))
        ev.append((off, mido.Message("note_off", channel=c, note=k, velocity=0)))
    ev.append((end, mido.Message("control_change", channel=0, control=WORD_CCS[0], value=word & 0x7F)))
    ev.sort(key=lambda e: e[0])
    m = mido.MidiFile(ticks_per_beat=480)
    t = mido.MidiTrack()
    m.tracks.append(t)
    now = 0
    for at, msg in ev:
        tk = int(round(at * 960))
        msg.time = tk - now
        now = tk
        t.append(msg)
    m.save(path)
    return [(at, msg) for at, msg in ev]


# (name, X: stops and holds, Y: stops and holds the same pipes plainly -- or None: X silent)
CASES = (
    ("derived stop", (("principal 8", DERIVED[0]), ((0, 60, 0.2, 3.0), (0, 72, 0.2, 3.0))),
     (("principal 8",), ((0, 60, 0.2, 3.0), (0, 72, 0.2, 3.0), (0, 84, 0.2, 3.0)))),
    ("octave coupler", (("gamba 8", "swell to great 4"), ((0, 60, 0.2, 3.0), (2, 72, 0.2, 3.0))),
     (("gamba 8",), ((2, 72, 0.2, 3.0),))),
    ("handover", (("gamba 8", "swell to great 4"), ((0, 60, 0.2, 2.0), (2, 72, 1.0, 3.0))),
     (("gamba 8",), ((2, 72, 0.2, 3.0),))),
    ("unison coupler", (("gamba 8", "swell to great"), ((0, 72, 0.2, 3.0),)),
     (("gamba 8",), ((2, 72, 0.2, 3.0),))),
    ("great to pedal", (("principal 8", "great to pedal"), ((3, 48, 0.2, 3.0), (0, 48, 0.2, 3.0))),
     (("principal 8",), ((0, 48, 0.2, 3.0),))),
    ("keyboards apart", (("gamba 8",), ((0, 60, 0.2, 3.0),)), None),
    # (no stop drawn on a console: silence, not the crescendo's first -- Ben, 2026-12-04)
    ("no stops drawn", ((), ((0, 60, 0.2, 3.0), (2, 72, 0.2, 3.0), (3, 48, 0.2, 3.0))), None),
    ("coupler drawn late", (("gamba 8",), ((0, 60, 0.2, 3.0), (2, 72, 0.2, 3.0)), ((1.0, ("gamba 8", "swell to great 4")),)),
     (("gamba 8",), ((2, 72, 0.2, 3.0),))),
)


# (name, stops and holds, the window and the same pipes played plainly: X's level there
#  within LEVEL_DB of Y's -- a rank held past its holder would sound on in X)
LEVEL_CASES = (
    ("two stops, one key", (("principal 8", "gamba 8", "swell to great"), ((0, 72, 0.2, 1.0), (2, 72, 0.5, 3.0))),
     (1.6, 2.8), (("principal 8", "gamba 8"), ((0, 72, 0.2, 1.0), (2, 72, 0.5, 3.0)))),
)
LEVEL_DB = 0.5


def render_case(eng, tag, side, case, d):
    """One side of a console case in one engine: (samples, rate)."""
    mid = os.path.join(d, "%s_%s.mid" % (tag, side))
    ev = score_multi(mid, *case)
    changes = case[2] if len(case) > 2 else ()
    if eng == "live":
        import json
        js = os.path.join(d, "%s_%s.json" % (tag, side))
        json.dump(dict(ev=[(t, list(m.bytes())) for t, m in ev], stops=list(case[0]),
                       changes=[(t, list(st)) for t, st in changes],
                       keyboards=[0, 1, 2, 3], end=4.5), open(js, "w"))
        npy = os.path.join(d, "%s_%s_live.npy" % (tag, side))
        run_self(["--live-npy", js, npy, "0"], {"CONSOLE_KIND": "console"})
        return np.load(npy), SR
    wav = os.path.join(d, "%s_%s_%s.wav" % (tag, side, eng))
    if eng == "nvlive":
        # (the stops as the panel posts them, by their bits; the part a console on channels 0-3)
        import native as N
        import tonelib as T
        names = [r[0] for r in T.FlueOrganProperties.stop_ranks]
        word = lambda st: sum(1 << names.index(n) for n in st)
        at = ",".join("%g:%d" % (t, word(st)) for t, st in ((0.05, case[0]),) + tuple(changes))
        subprocess.run([N.build_nvlive(), nvx(d, True), "--test", mid, wav, "--seconds=4.5", "--device=null",
                        "--programs", "--keyboards=0,1,2,3", "--stops-at=" + at], check=True,
                       stdout=subprocess.DEVNULL, env=dict(os.environ, **ENV))
        return read_wav(wav)
    if eng == "nvrender":
        return eng_nvrender(mid, wav, d)
    return eng_py(mid, wav, d, eng == "pynative")


def console(opt):
    """Each case's X against its Y, byte for byte, in each engine."""
    os.environ["CONSOLE_KIND"] = "console"
    test_organ()
    engines = opt.get("engines", "py,pynative").split(",")
    d = opt.get("keep") or tempfile.mkdtemp(prefix="console_")
    os.makedirs(d, exist_ok=True)
    bad = 0
    for name, x, y in CASES:
        tag = name.replace(" ", "_")
        for eng in engines:
            got = {}
            for side, case in (("X", x), ("Y", y)):
                if case is not None:
                    got[side] = render_case(eng, tag, side, case, d)
            xs = got["X"][0].astype(float)
            if eng in ("live", "nvlive") and xs.ndim > 1:
                xs = xs.mean(axis=1)
            if y is None:
                lv_ = 10 * np.log10(np.mean(xs ** 2) + 1e-30) if xs.size else -np.inf   # (no note at all: empty)
                ok = lv_ < -100.0
                print("  %-16s %-9s %s (%.0f dB)" % (name, eng, "silent" if ok else "SOUNDS  WRONG", lv_))
            else:
                ys = got["Y"][0].astype(float)
                if eng in ("live", "nvlive") and ys.ndim > 1:
                    ys = ys.mean(axis=1)
                same = xs.shape == ys.shape and np.array_equal(xs, ys)
                n = min(len(xs), len(ys))
                dd = 10 * np.log10(np.mean((xs[:n] - ys[:n]) ** 2) + 1e-30) - 10 * np.log10(np.mean(ys ** 2) + 1e-30)
                # (the same pipes to the last bits -- a doubled pipe would be near 0 dB; a gate
                #  through a coupler's tab is its stop's row times the tab's, rounded once more)
                ok = same or (xs.shape == ys.shape and dd < SAME_DB)
                # (...and SOUNDING all the while it is held: silence equals silence --
                #  live's pipes once swept after a block passed this as bit-identical)
                _held = [levels_in((ys, got["Y"][1]), (t, t + 0.25)) for t in np.arange(0.4, 2.6, 0.25)]
                if min(_held) < HELD_DB:
                    ok = False
                    print("  %-16s %-9s Y falls silent while held (%.0f dB)  WRONG" % (name, eng, min(_held)))
                elif not ok:
                    lx, ly = (10 * np.log10(np.mean(v ** 2) + 1e-30) for v in (xs, ys))
                    print("  %-16s %-9s DIFFERS: X %.2f dB, Y %.2f dB, difference %.1f dB re Y  WRONG"
                          % (name, eng, lx, ly, dd))
                else:
                    print("  %-16s %-9s the same pipes, %s" % (name, eng, "bit-identical" if same
                                                                  else "%.0f dB apart" % dd))
            bad += not ok
    for name, x, win, y in LEVEL_CASES:
        tag = name.replace(" ", "_").replace(",", "")
        for eng in engines:
            got = {}
            for side, case in (("X", x), ("Y", y)):
                got[side] = render_case(eng, tag, side, case, d)
            lx, ly = (levels_in(got[k], win) for k in ("X", "Y"))
            ok = abs(lx - ly) < LEVEL_DB and ly > HELD_DB
            bad += not ok
            print("  %-16s %-9s %.1f..%.1f s: %.2f dB, the pipes alone %.2f dB  %s"
                  % (name, eng, win[0], win[1], lx, ly, "ok" if ok else "WRONG"))
    print("console: %d wrong (renders in %s)" % (bad, d))
    return 1 if bad else 0


def main(argv):
    if len(argv) > 1 and argv[1] == "run":
        if argv[2] == "--live-npy":            # (live.py on the test organ, its output saved)
            mid, out, bit = argv[3], argv[4], int(argv[5])
            if mid.endswith(".json"):          # (a console case: its events, stops and keyboards)
                import json
                import mido
                cs = json.load(open(mid))
                os.environ["CONSOLE_KIND"] = "console"
                ev = [(t, mido.Message.from_bytes(b)) for t, b in cs["ev"]]
                np.save(out, eng_live(ev, cs["stops"], cs["keyboards"], cs["end"], cs.get("changes", ())))
                return 0
            ev = score(mid, bit)
            import tonelib as T
            test_organ()
            np.save(out, eng_live(ev, [[r[0] for r in T.FlueOrganProperties.stop_ranks][bit]]))
            return 0
        test_organ()
        sys.argv = argv[2:]
        sys.path.insert(0, os.path.dirname(os.path.abspath(argv[2])))
        runpy.run_path(argv[2], run_name="__main__")
        return 0
    args = [a for a in argv[1:] if not a.startswith("--")]
    opt = dict(a[2:].split("=", 1) if "=" in a else (a[2:], "") for a in argv[1:] if a.startswith("--"))
    if args and args[0] == "boxes":
        return boxes(opt)
    if args and args[0] == "console":
        return console(opt)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
