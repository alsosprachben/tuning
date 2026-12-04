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
SR = 48000


def test_organ():
    """Make the church organ the test organ, in this process (not with
    CONSOLE_PLAIN=1: the church organ as it is, to tell the boxes' doing from
    what the engines already differ by)."""
    if os.environ.get("CONSOLE_PLAIN") == "1":
        return
    import tonelib as T
    c = T.FlueOrganProperties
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
    p = os.path.join(d, "test%s.nvx" % ("_live" if live else ""))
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


def eng_live(ev, bit):
    """live.py through live.Live (no device), the test organ in this process."""
    os.environ.update(ENV)
    os.environ["TUNING_NATIVE_TONE"] = "off"
    test_organ()
    import blockrender as B
    B.set_sample_rate(SR)
    B.BLK = 128
    import live as L
    part = L.Part(L.patch_for(19, False, "hybrid440"))
    lv = L.Live(program=19, rate=SR, frames=128, capacity=65536, verbose=False, threads=1, gpu=False,
                tuner="hybrid440", parts=[part])
    lv.parts[0].patch.warm()
    import patchsync
    patchsync.sync(lv)
    lv.slab.shed = lambda n, frac: 0
    out, e = [], 0
    for b in range(int(END * SR) // 128):
        while e < len(ev) and int(ev[e][0] * SR) // 128 <= b:
            lv.on_midi(ev[e][1])
            e += 1
        if b == int(0.05 * SR) // 128:        # (the stop drawn as the panel draws it, nvlive's --stops-at)
            lv.set_stops(lv.parts[0], {part.patch.rank_names[bit]})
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


def main(argv):
    if len(argv) > 1 and argv[1] == "run":
        if argv[2] == "--live-npy":            # (live.py on the test organ, its output saved)
            mid, out, bit = argv[3], argv[4], int(argv[5])
            ev = score(mid, bit)
            np.save(out, eng_live(ev, bit))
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
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
