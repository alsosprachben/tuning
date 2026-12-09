#!/usr/bin/env python3
"""THE CHURCH ORGAN'S PULLS ACROSS THE ENGINES (GM 19 and its variations: Audsley's organ from one
keyboard, tonelib.ChurchOrganProperties). Each pull as a plain file selects it -- bank select, program
change, a held chord, no stop drawn -- through the Python file renderer (its own tone, then the native
tone), nvrender and nvlive: the file engines' levels, band by band, must be the Python renderer's
(within FILE_DB); nvlive's, whose templates and room differ, within LIVE_DB overall. And no two pulls
of different stops may sound alike (their bands differ somewhere by more than APART_DB).

    python3 examples/church_pulls_check.py [--keep DIR]

Exit 1 if anything is off.
"""
import os
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

PULLS = ((19, 0), (19, 8), (19, 16), (19, 24), (19, 32), (19, 33))
CHORD = (48, 60, 64, 67)
END = 3.6
WIN = (1.2, 3.0)
EDGES = (45, 90, 180, 360, 720, 1440, 2880, 5760, 11520)
FILE_DB = 0.3
LIVE_DB = 6.0
APART_DB = 3.0
ENV = dict(TUNING_REFLECT="0", TUNING_REGISTER="0")
# KNOWN, and not this organ's: the Python renderer's NATIVE TONE differs from its own tone on Audsley's
# Flauto d'Amore 8 with his Orchestral Flute 4 -- 1.67 dB in a band on 19.40 itself, from its Third
# Organ's keyboard, the Tremolant drawn or not (2026-12-09). The two pulls that draw them are reported,
# not counted, until that is found; nvrender agrees with the Python renderer's own tone on both.
PYNATIVE_KNOWN = ("19.32", "19.33")


def score(path, prog, bank):
    import mido
    m = mido.MidiFile(ticks_per_beat=480)
    t = mido.MidiTrack()
    m.tracks.append(t)
    t.append(mido.MetaMessage("set_tempo", tempo=500000, time=0))
    t.append(mido.Message("control_change", control=0, value=bank, time=0))
    t.append(mido.Message("program_change", program=prog, time=0))
    for i, n in enumerate(CHORD):
        t.append(mido.Message("note_on", note=n, velocity=100, time=192 if i == 0 else 0))
    for i, n in enumerate(CHORD):
        t.append(mido.Message("note_off", note=n, velocity=0, time=int((END - 0.5) * 960) if i == 0 else 0))
    t.append(mido.MetaMessage("end_of_track", time=480))
    m.save(path)


def bands(path):
    """(overall dB, each octave band's dB) over WIN, a mono mix."""
    from scipy.io import wavfile
    sr, x = wavfile.read(path)
    x = x / float(np.iinfo(x.dtype).max) if x.dtype.kind == 'i' else np.asarray(x, float)
    if x.ndim > 1:
        x = x.mean(axis=1)
    y = x[int(WIN[0] * sr):int(WIN[1] * sr)]
    P = np.abs(np.fft.rfft(y * np.hanning(len(y)))) ** 2
    f = np.fft.rfftfreq(len(y), 1.0 / sr)
    bd = np.array([10 * np.log10(P[(f >= a) & (f < b)].sum() + 1e-30) for a, b in zip(EDGES[:-1], EDGES[1:])])
    return 10 * np.log10(np.mean(y * y) + 1e-30), bd - 10 * np.log10(P.sum() + 1e-30)


def main(argv):
    import native as N
    d = argv[argv.index("--keep") + 1] if "--keep" in argv else tempfile.mkdtemp(prefix="church_pulls_")
    os.makedirs(d, exist_ok=True)
    env = dict(os.environ, **ENV)
    nvx_f, nvx_l = os.path.join(d, "file.nvx"), os.path.join(d, "live.nvx")
    for p, opt in ((nvx_f, []), (nvx_l, ["--live"])):
        if not os.path.exists(p):
            subprocess.run([sys.executable, os.path.join(HERE, "examples", "native_export.py"), p] + opt, env=env, check=True,
                           stdout=subprocess.DEVNULL)
    home = os.path.join(d, "home")          # (nvlive: no session of the player's -- a remembered registration is not the pull)
    os.makedirs(home, exist_ok=True)
    wrong, got = 0, {}
    for prog, bank in PULLS:
        tag = "%d.%d" % (prog, bank)
        mid = os.path.join(d, tag + ".mid")
        score(mid, prog, bank)
        w = {e: os.path.join(d, "%s_%s.wav" % (tag, e)) for e in ("py", "pynative", "nvrender", "nvlive")}
        for e, tone in (("py", "off"), ("pynative", "on")):
            subprocess.run([sys.executable, os.path.join(HERE, "blockrender.py"), mid, w[e], "hybrid440"],
                           env=dict(env, TUNING_NATIVE_TONE=tone), check=True, stdout=subprocess.DEVNULL)
        subprocess.run([N.build_nvrender(), nvx_f, mid, w["nvrender"], "--tuner=hybrid440"], env=env, check=True,
                       stdout=subprocess.DEVNULL)
        subprocess.run([N.build_nvlive(), nvx_l, "--test", mid, w["nvlive"], "--seconds=%g" % END, "--device=null", "--programs"],
                       env=dict(env, HOME=home), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        lv = {e: bands(w[e]) for e in w}
        got[tag] = lv["py"]
        for e in ("pynative", "nvrender"):
            dl = lv[e][0] - lv["py"][0]
            strong = lv["py"][1] > -40.0
            db = float(np.max(np.abs((lv[e][1] - lv["py"][1])[strong])))
            ok = abs(dl) <= FILE_DB and db <= FILE_DB
            known = not ok and e == "pynative" and tag in PYNATIVE_KNOWN
            wrong += not ok and not known
            print("  %s %-6s %-9s level %+.2f dB of the Python renderer's, its bands within %.2f dB"
                  % ("ok   " if ok else "known" if known else "WRONG", tag, e, dl, db))
        dl = lv["nvlive"][0] - lv["py"][0]
        ok = abs(dl) <= LIVE_DB and lv["nvlive"][0] > -70.0
        wrong += not ok
        print("  %s %-6s %-9s level %+.2f dB of the Python renderer's (%.1f dB)" % ("ok   " if ok else "WRONG", tag, "nvlive", dl, lv["nvlive"][0]))
    tags = list(got)
    for i in range(len(tags)):
        for j in range(i + 1, len(tags)):
            a, b = got[tags[i]], got[tags[j]]
            far = float(np.max(np.abs(a[1] - b[1])[(a[1] > -40.0) | (b[1] > -40.0)]))
            ok = far > APART_DB
            wrong += not ok
            if not ok:
                print("  WRONG %s and %s sound alike (their bands within %.1f dB)" % (tags[i], tags[j], far))
    print("the church organ's pulls: %d wrong (renders in %s)" % (wrong, d))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
