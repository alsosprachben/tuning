"""A PIANO's KNOBS, LIVE (piano_knobs.py; the host's set_voicing): through the
host library in step (ctypes, no device), a part on the grand --

- its knobs as the VOICE card reads them (voicing): the grand's seven, each
  at the voice's value, none its own, the patch not building;
- a knob turned (voicing_set): the patch rebuilt (seen building, then in), the
  knob its own at the value set, and the note struck after it changed the
  way the knob says -- the felt harder: brighter; the lid shut: darker;
- put back (voicing_forget): the note as it was before any knob moved;
- a program change: the knobs gone (another instrument's, as a cabinet's).

Brightness is the spectrum's centroid over a note's first 0.4 s.

    python3 examples/voicing_live_check.py EXPORT.nvx [PROGRAM]

PROGRAM 24 or 25 (the nylon, the steel-string): STRINGS, PLUCK and BODY; plucked
by the bridge, brighter; the strings dead, darker late; the body bigger, darker.

PROGRAM 27 or 33 (an electric guitar, a bass): PICK, STRINGS and TONE; the
pick at the bridge, brighter; the strings dead, darker; the tone pot all the
way down, darker.

PROGRAM 6 (the harpsichord): PLUCK and DAMPER; the quills near the string's
end, brighter -- the lower 8' and, drawn alone, the 4' (another rank's string,
on the organ's copy; the registration kept through the knob); the dampers
slow, the release louder 30-130 ms after the key-up.

PROGRAM 40 or 48 (a violin section, the string ensemble): BOW, PLAYERS, SPREAD,
VIBRATO and BODY; bowed by the bridge, brighter; the body bigger, darker; one
player, as loud (within 2 dB) and the beating gone from its level (the 20 ms
level's swing 0.5-1.5 s into a held note, less than half); the desks further
apart and the vibrato deeper, the fourth harmonic's line wider (its spread
within +-80 cents, in cents).

PROGRAM 56, 57, 60 or 61 (the trumpet, trombone, horn, the brass section): BUZZ,
BELL, BORE, the mouthpiece's CUP, CUP_WIDTH, THROAT, SHAPE (and the section's
PLAYERS, SPREAD, VIBRATO, as the strings'): the lips tight, brighter; the cup
deeper, darker; the bell smaller, brighter; the bore smaller, a held note leaned
on (aftertouch) brighter; the throat open, brighter; a V cup, brighter; a chip
(two knobs in one call) both its own, one rebuild, the family reported.

FROM MIDI (brass programs): a route from CC 20 onto BELL (nv.h NV_DST_VOICE),
swept and left at 127 -- the knob its own at the top of its range, once it rests,
and the route's words naming it; the VOICE NRPN (MSB 0x30, LSB the knob) setting
BORE to its middle (8192 of 16383) -- the knob there as the card's scale puts it.

PROGRAM 4 (the Rhodes) instead: its four knobs; the swing wider and the
pickup closer, brighter; the tone bar up, its bell heard in the attack (a
12 ms ring: the first 50 ms changed by more than -30 dB re the note).
"""
import ctypes
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)


def main(argv):
    nvx = argv[1]
    prog = int(argv[2]) if len(argv) > 2 else 0
    import native as N
    d = N.lib()
    vp, cp, ci = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
    d.nv_host_open_args.restype = vp
    d.nv_host_open_args.argtypes = [ci, ctypes.POINTER(cp), cp, ci]
    for f, a in (("nv_host_start", [vp]), ("nv_host_block", [vp]), ("nv_host_rate", [vp]),
                 ("nv_host_render", [vp, vp, vp, ci]), ("nv_host_midi", [vp, ctypes.c_char_p, ci])):
        getattr(d, f).argtypes = a
    d.nv_ui_watch_new.restype = vp
    d.nv_ui_call.restype = ctypes.c_void_p
    d.nv_ui_call.argtypes = [vp, vp, cp]
    d.nv_ui_free.argtypes = [vp]
    av = [b"nvlive", nvx.encode(), ("--program=%d" % prog).encode(), b"--cpu", b"--no-pipeline", b"--no-register",
          b"--no-drums", b"--reg-sync", b"--no-governor"]
    h = d.nv_host_open_args(len(av), (cp * len(av))(*av), ctypes.create_string_buffer(256), 256)
    assert h, "the host refused"
    d.nv_host_start(h)
    w = d.nv_ui_watch_new()
    blk, sr = d.nv_host_block(h), d.nv_host_rate(h)
    L = np.zeros(blk, np.float32)
    R = np.zeros(blk, np.float32)

    def call(o):
        p = d.nv_ui_call(h, w, json.dumps(o).encode())
        r = json.loads(ctypes.string_at(p).decode())
        d.nv_ui_free(p)
        return r

    def render(sec):
        out = []
        for _ in range(max(1, int(sec * sr) // blk)):
            d.nv_host_render(h, L.ctypes.data, R.ctypes.data, blk)
            out.append(L + R)
        return np.concatenate(out)

    def strike(key, vel=100, hold=0.5):
        d.nv_host_midi(h, bytes([0x90, key, vel]), 3)
        x = render(hold)
        d.nv_host_midi(h, bytes([0x80, key, 0]), 3)
        render(1.0)
        return x

    def bright(x, win=0.4):
        x = x[:int(win * sr)] * np.hanning(int(win * sr))
        s = np.abs(np.fft.rfft(x)) ** 2
        f = np.fft.rfftfreq(len(x), 1.0 / sr)
        return float((s * f).sum() / max(1e-30, s.sum()))

    def highs(x, win=0.4):
        """the share of the note's power above 1.5 kHz, in thousandths (a tone
        pot turned down: its capacitor's resonance can lift the mids a bass
        lives in, so the centroid alone can rise while the highs go)"""
        x = x[:int(win * sr)] * np.hanning(int(win * sr))
        s = np.abs(np.fft.rfft(x)) ** 2
        f = np.fft.rfftfreq(len(x), 1.0 / sr)
        return float(1000.0 * s[f > 1500.0].sum() / max(1e-30, s.sum()))

    def settle(k=None):
        """until the patch is in: (its knobs then, the seconds it took, whether
        it was seen building) -- k: the knob just set, its own once posted"""
        t0, saw = time.time(), False
        while time.time() - t0 < 60:
            render(0.02)
            v = call({"call": "voicing", "row": 0})["voicing"]
            saw = saw or v["building"]
            mine = k is None or any(x["k"] == k and x["own"] for x in v["knobs"])
            if mine and not v["building"] and (saw or k is None or time.time() - t0 > 2.0):
                took = time.time() - t0
                render(0.1)     # (the patch built is handed to the audio a block or two after: then strike)
                return v, took, saw
        return v, None, saw

    render(1.0)
    bad = 0
    v = call({"call": "voicing", "row": 0})["voicing"]
    names = [k["name"] for k in v["knobs"]]
    want = {0: ["felt", "felt_left", "strike", "unison", "lid", "board"], 4: ["tine", "gap", "swing", "tonebar"],
            6: ["pluck", "damper"], 24: ["strings", "pluck", "body"], 25: ["strings", "pluck", "body"],
            40: ["body", "bow", "players", "spread", "vibrato"], 48: ["body", "bow", "players", "spread", "vibrato"],
            56: ["buzz", "cup", "bell", "bore", "cup_width", "throat", "shape"], 57: ["buzz", "cup", "bell", "bore", "cup_width", "throat", "shape"], 60: ["buzz", "cup", "bell", "bore", "cup_width", "throat", "shape"],
            61: ["players", "spread", "vibrato"] + ["buzz", "cup", "bell", "bore", "cup_width", "throat", "shape"],
            65: ["throat", "lay", "baffle", "holes"], 73: ["jet", "air", "holes"], 77: ["air"]}.get(
        prog, ["pick", "strings", "tone"])
    ok = names == want and not any(k["own"] for k in v["knobs"])
    ok = ok and all(abs(k["v"] - k["v0"]) < 1e-12 and k["lo"] <= k["v"] <= k["hi"] for k in v["knobs"])
    print("the voice's knobs:", ", ".join("%s %s" % (k["name"], k["text"]) for k in v["knobs"]), "ok" if ok else "WRONG")
    bad += not ok
    kn = {k["name"]: k for k in v["knobs"]}
    keys = {0: (60, 84), 4: (48, 60, 72), 6: (48, 60, 72), 24: (40, 52, 64), 25: (40, 52, 64), 40: (55, 67, 79),
            48: (55, 67, 79), 56: (60, 67, 74), 57: (43, 50, 57), 60: (50, 57, 64), 61: (48, 60, 72), 65: (61, 68, 75), 73: (67, 72, 79), 77: (62, 67, 74)}.get(prog, (40, 52, 64) if prog < 32 else (28, 40))
    base = {key: bright(strike(key)) for key in keys}
    print("plain: brightness %s" % ", ".join("key %d %.0f Hz" % kv for kv in base.items()))

    def case(name, k, val, key, darker, win=0.4, late=False, hi=False, fresh=False):
        """... late: the brightness of 0.4 s two seconds into a held note (a
        bass's strings: their loss shows as the note goes on); hi: the
        highs' share (highs) and not the centroid"""
        nonlocal bad
        tail = int(0.4 * sr)
        x_plain = strike(key, hold=2.4 if late else 0.5) if win != 0.4 or late or hi or fresh else None
        b_plain = (highs(x_plain) if hi else bright(x_plain[-tail:]) if late else bright(x_plain, win)
                   if win != 0.4 or fresh else base[key])
        call({"call": "voicing_set", "row": 0, "k": k, "v": val})
        v, took, b0 = settle(k)
        own = [x for x in v["knobs"] if x["k"] == k][0]
        x = strike(key, hold=2.4 if late else 0.5)
        b = highs(x) if hi else bright(x[-tail:]) if late else bright(x, win)
        moved = b < 0.98 * b_plain if darker else b > 1.02 * b_plain
        if win != 0.4:          # (a brief part of the attack: how much the note changed there, re the note)
            n = int(win * sr)
            dd = 10 * np.log10(np.sum((x[:n] - x_plain[:n]) ** 2) / max(1e-30, np.sum(x_plain[:n] ** 2)))
            moved = dd > -30.0
        ok = b0 and took is not None and own["own"] and abs(own["v"] - val) < 1e-9 and moved
        print("%-14s building %s, rebuilt in %s s, its own %s at %s; key %d %s %.3g %s (plain %.3g)  %s" % (
            name, b0, "%.1f" % took if took is not None else "never", own["own"], own["text"], key,
            "highs" if hi else "brightness", b, "/1000" if hi else "Hz", b_plain,
            "ok" if ok else "WRONG"))
        if win != 0.4:
            print("               (the first %.0f ms changed by %.1f dB re the note)" % (win * 1000, dd))
        bad += not ok
        call({"call": "voicing_forget", "row": 0, "k": -1})
        render(0.1)
        settle()

    def held(key):
        """a bowed note held 1.6 s: its steady part, 0.5-1.5 s (a section's attack
        differs strike to strike, its players' vibratos running on)"""
        d.nv_host_midi(h, bytes([0x90, key, 90]), 3)
        x = render(1.6)
        d.nv_host_midi(h, bytes([0x80, key, 0]), 3)
        render(1.2)
        return x[int(0.5 * sr):int(1.5 * sr)].astype(np.float64)

    def steady(key):
        """(a section's over three takes: its players' vibratos run on, so one take's
        brightness wanders by a third)"""
        return float(np.mean([bright(held(key), 1.0) for _ in range(3 if prog in (40, 48, 61) else 1)]))

    bowed = prog in (40, 48)
    brass = 56 <= prog <= 61
    sax = prog == 65
    flute = prog in (73, 77)
    sect = prog in (40, 48, 61)
    base_h = {key: steady(key) for key in keys} if bowed or brass or sax or flute else {}
    g = keys[1]

    def level(x):
        return 10 * np.log10(max(1e-30, np.mean(x ** 2)))

    def swing(x):
        """the 20 ms level's swing: its standard deviation over its mean"""
        n = int(0.02 * sr)
        e = np.sqrt(np.mean(x[:len(x) // n * n].reshape(-1, n) ** 2, axis=1))
        return float(np.std(e) / max(1e-30, np.mean(e)))

    def line(x, key):
        """the fourth harmonic's spread, cents: its power's deviation within +-80 c"""
        f4 = 4 * 440.0 * 2 ** ((key - 69) / 12.0)
        N_ = 8 * len(x)
        sp = np.abs(np.fft.rfft(x * np.hanning(len(x)), N_)) ** 2
        f = np.fft.rfftfreq(N_, 1.0 / sr)
        m = (f > f4 * 2 ** (-80 / 1200.0)) & (f < f4 * 2 ** (80 / 1200.0))
        c = 1200 * np.log2(f[m] / f4)
        w = sp[m] / sp[m].sum()
        mu = (w * c).sum()
        return float(np.sqrt((w * (c - mu) ** 2).sum()))

    def knob(name, k, val, test, take=None):
        nonlocal bad
        take = take or takes
        x0 = take()
        call({"call": "voicing_set", "row": 0, "k": k, "v": val})
        v, took, b0 = settle(k)
        own = [x for x in v["knobs"] if x["k"] == k][0]
        x1 = take()
        ok_, what = test(x0, x1)
        ok = b0 and took is not None and own["own"] and abs(own["v"] - val) < 1e-9 and ok_
        print("%-14s building %s, rebuilt in %s s, its own %s at %s; key %d %s  %s" % (
            name, b0, "%.1f" % took if took is not None else "never", own["own"], own["text"], g, what,
            "ok" if ok else "WRONG"))
        bad += not ok
        call({"call": "voicing_forget", "row": 0, "k": -1})
        render(0.1)
        settle()

    def br(x):
        return bright(x, len(x) / float(sr))

    def brighter(r):
        return lambda a, b: (br(b) > r * br(a) if r > 1 else br(b) < r * br(a),
                             "brightness %.0f Hz (plain %.0f)" % (br(b), br(a)))

    def takes():
        """a section's steady part over three takes end to end (one take's brightness wanders
        by a third, its players' vibratos running on); a soloist's one"""
        return np.concatenate([held(g) for _ in range(3 if sect else 1)])

    def three():
        """the three keys' steady parts, twice, end to end: a section's level beats, so over more of it"""
        return np.concatenate([held(key) for key in keys for _ in range(2)])

    def section_knobs():
        lv0 = level(three())

        def solo(a, b):
            dl = level(three()) - lv0
            return (abs(dl) < 2.0 and swing(b) < 0.5 * swing(a),
                    "level %+.1f dB over three keys, swing %.3f (plain %.3f)" % (dl, swing(b), swing(a)))
        knob("one player", 19, 1.0, solo)
        knob("desks apart", 20, kn["spread"]["v0"] + 15.0, lambda a, b: (
            line(b, g) > 1.1 * line(a, g), "h4's line %.1f c (plain %.1f)" % (line(b, g), line(a, g))))
        knob("vibrato deep", 21, kn["vibrato"]["v0"] * 3.0, lambda a, b: (
            line(b, g) > 1.1 * line(a, g), "h4's line %.1f c (plain %.1f)" % (line(b, g), line(a, g))))

    if prog == 0:
        # (at C4: since the 2026-11-28 refit the grand's worn layer sits buried under a soft
        # felt, so the felt is V-shaped -- softer reaches the layer and brightens -- and at
        # C6 a harder felt barely moves it; the lid's shelf from 2.5 kHz shows at C4 too)
        case("felt harder", 0, kn["felt"]["v0"] + 1.0, 60, False)
        case("lid shut", 4, -9.0, 60, True)
        case("board lower", 5, kn["board"]["v0"] * 0.5, 60, True)
    elif prog == 6:
        case("pluck nasal", 15, 0.05, 60, False)
        # (the 4' alone: another rank's string, the organ's pipe -- the knob
        # reaching it through the organ's copy)
        call({"call": "stops_set", "row": 0, "drawn": [0, 0, 1, 0]})
        render(0.3)
        settle()
        case("pluck nasal 4'", 15, 0.06, 60, False, fresh=True)
        call({"call": "stops_set", "row": 0, "drawn": [1, 0, 0, 0]})
        render(0.3)
        settle()

        def tail_db(key):
            """the release: 30-130 ms after the key-up against the last 50 ms held, dB"""
            d.nv_host_midi(h, bytes([0x90, key, 100]), 3)
            x = render(0.5)
            d.nv_host_midi(h, bytes([0x80, key, 0]), 3)
            y = render(0.4)
            render(0.6)
            a = np.mean(x[-int(0.05 * sr):].astype(np.float64) ** 2)
            b = np.mean(y[int(0.03 * sr):int(0.13 * sr)].astype(np.float64) ** 2)
            return 10 * np.log10(max(1e-30, b) / max(1e-30, a))
        t_plain = tail_db(60)
        call({"call": "voicing_set", "row": 0, "k": 16, "v": kn["damper"]["v0"] * 4.0})
        v, took, b0 = settle(16)
        own = [x for x in v["knobs"] if x["k"] == 16][0]
        t_slow = tail_db(60)
        ok = b0 and took is not None and own["own"] and t_slow > t_plain + 3.0
        print("dampers slow   its own %s at %s; key 60's release %.1f dB re the held note (plain %.1f)  %s" % (
            own["own"], own["text"], t_slow, t_plain, "ok" if ok else "WRONG"))
        bad += not ok
        call({"call": "voicing_forget", "row": 0, "k": -1})
        render(0.1)
        settle()
    elif prog in (40, 48):
        knob("bow at bridge", 18, kn["bow"]["v0"] + 0.6, brighter(1.05))
        def hill(x):
            """the share of the steady part's power over 2 kHz, thousandths: where a violin's
            bridge hill (2.3 kHz) lifts it -- a bigger body moves the hill down and out of it
            (the centroid needn't follow: the hill's new place lifts the partials under it)"""
            s_ = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
            f_ = np.fft.rfftfreq(len(x), 1.0 / sr)
            return float(1000.0 * s_[f_ > 2000.0].sum() / max(1e-30, s_.sum()))
        knob("body bigger", 17, kn["body"]["v0"] * 0.6, lambda a, b: (
            hill(b) < 0.9 * hill(a), "over 2 kHz %.1f/1000 (plain %.1f)" % (hill(b), hill(a))))
        section_knobs()
    elif brass:
        def push():
            """a held note leaned on (channel aftertouch, full): its steady part under the pressure
            -- live, a player's effort is the pressure (live._press_tilt)"""
            d.nv_host_midi(h, bytes([0x90, g, 90]), 3)
            render(0.3)
            d.nv_host_midi(h, bytes([0xD0, 127]), 2)
            x = render(1.3)
            d.nv_host_midi(h, bytes([0xD0, 0]), 2)
            d.nv_host_midi(h, bytes([0x80, g, 0]), 3)
            render(1.2)
            return x[int(0.2 * sr):int(1.2 * sr)].astype(np.float64)
        def over1k(x):
            """the share of the steady part's power over 1 kHz, thousandths: where a
            mouthpiece acts (it pops near 0.8-1.2 kHz) -- a horn's sound lives under it,
            so its centroid hardly moves while this does"""
            s_ = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
            f_ = np.fft.rfftfreq(len(x), 1.0 / sr)
            return float(1000.0 * s_[f_ > 1000.0].sum() / max(1e-30, s_.sum()))

        def highs1k(r):
            return lambda a, b: (over1k(b) > r * over1k(a) if r > 1 else over1k(b) < r * over1k(a),
                                 "over 1 kHz %.1f/1000 (plain %.1f)" % (over1k(b), over1k(a)))

        def pushes():
            return np.concatenate([push() for _ in range(3 if sect else 1)])
        knob("lips tight", 22, kn["buzz"]["v0"] + 0.8, brighter(1.05))
        knob("cup deeper", 23, kn["cup"]["v0"] * 1.3, highs1k(0.98))
        knob("bell smaller", 24, kn["bell"]["v0"] * 0.75, brighter(1.05))
        # (a narrower bore opens a pushed note: its centroid, or where most of it is
        # already over 1 kHz -- a trumpet's 93% -- its share there)
        knob("bore smaller", 25, kn["bore"]["v0"] * 0.9, lambda a, b: (
            br(b) > 1.003 * br(a) or over1k(b) > 1.01 * over1k(a),
            "brightness %.0f Hz (plain %.0f), over 1 kHz %.1f/1000 (plain %.1f)" % (br(b), br(a), over1k(b), over1k(a))),
            take=pushes)
        knob("throat open", 27, kn["throat"]["v0"] * 1.25, highs1k(1.02))
        # (the other shape: the spectrum over 1 kHz moved -- which way is the two
        # resonators' trade: a V holds less air and pops higher, a bowl rings sharper)
        knob("cup reshaped", 28, 1.0 if kn["shape"]["v0"] < 0.5 else 0.0, lambda a, b: (
            abs(over1k(b) / max(1e-9, over1k(a)) - 1.0) > 0.02,
            "over 1 kHz %.1f/1000 (plain %.1f)" % (over1k(b), over1k(a))))
        # A CHIP: several knobs in one call, one rebuild (voicing_set's "set")
        x0 = takes()
        call({"call": "voicing_set", "row": 0, "set": [[23, kn["cup"]["v0"] * 0.85], [26, kn["cup_width"]["v0"] * 0.95]]})
        v, took, b0 = settle(26)
        own = {x["k"]: x for x in v["knobs"] if x["own"]}
        x1 = takes()
        ok = (b0 and took is not None and set(own) == {23, 26} and abs(own[23]["v"] - kn["cup"]["v0"] * 0.85) < 1e-9
              and v.get("brass_family", 0) == (0 if sect else {56: 1, 57: 3, 60: 5}.get(prog, -1)))
        print("a chip (2)     building %s, rebuilt in %s s, its own %s; family %s; brightness %.0f Hz (plain %.0f)  %s" % (
            b0, "%.1f" % took if took is not None else "never", sorted(own), v.get("brass_family"), br(x1), br(x0),
            "ok" if ok else "WRONG"))
        bad += not ok
        call({"call": "voicing_forget", "row": 0, "k": -1})
        render(0.1)
        settle()
        if sect:
            section_knobs()
        # FROM MIDI: a route onto a VOICE knob, and the VOICE NRPN
        def knob_now(name):
            return [x for x in call({"call": "voicing", "row": 0})["voicing"]["knobs"] if x["name"] == name][0]

        def scaled(k, t):
            return k["lo"] * (k["hi"] / k["lo"]) ** t if k["log"] and k["lo"] > 0 else k["lo"] + (k["hi"] - k["lo"]) * t
        kb = knob_now("bell")
        r = call({"call": "route_add", "r": [0, 20, 0x4000 + kb["k"], 0, -1, 0, 1]})
        words = [x.get("text", "") for x in r.get("control", {}).get("routes", [])] or \
                [x.get("text", "") for x in call({"call": "control", "open": 1})["control"].get("routes", [])]
        for v in list(range(0, 128, 8)) + [127]:
            d.nv_host_midi(h, bytes([0xB0, 20, v]), 3)
            render(0.01)
        v, took, b0 = settle(kb["k"])
        got = knob_now("bell")
        ok = got["own"] and abs(got["v"] - scaled(kb, 1.0)) < 1e-6 * max(1.0, abs(got["v"])) and any("voice bell" in w for w in words)
        print("CC20 -> BELL   its own %s at %s (the range's top %.4g); the route: %s  %s" % (
            got["own"], got["text"], scaled(kb, 1.0), [w for w in words if "voice" in w], "ok" if ok else "WRONG"))
        bad += not ok
        call({"call": "route_remove", "i": 0})
        call({"call": "voicing_forget", "row": 0, "k": -1})
        render(0.1)
        settle()
        ko = knob_now("bore")
        for m in ((0xB0, 99, 0x30), (0xB0, 98, ko["k"]), (0xB0, 6, 64), (0xB0, 38, 0)):
            d.nv_host_midi(h, bytes(m), 3)
            render(0.01)
        v, took, b0 = settle(ko["k"])
        got = knob_now("bore")
        want = scaled(ko, 8192 / 16383.0)
        ok = got["own"] and abs(got["v"] - want) < 1e-6 * max(1.0, abs(want))
        print("NRPN -> BORE   its own %s at %s (the middle of its range: %.4g)  %s" % (
            got["own"], got["text"], want, "ok" if ok else "WRONG"))
        bad += not ok
        call({"call": "voicing_forget", "row": 0, "k": -1})
        render(0.1)
        settle()
    elif flute:
        # (Fletcher & Douglas's jet: centred, the even harmonics go; far off centre, brighter)
        def h2(x):
            """the 2nd harmonic re the 1st, dB, of the steady part"""
            f1 = 440.0 * 2 ** ((g - 69) / 12.0)
            N_ = 4 * len(x)
            sp = np.abs(np.fft.rfft(x * np.hanning(len(x)), N_))
            f = np.fft.rfftfreq(N_, 1.0 / sr)
            a = [sp[(f > f1 * (k - 0.2)) & (f < f1 * (k + 0.2))].max() for k in (1, 2)]
            return float(20 * np.log10(a[1] / a[0]))
        if "jet" in kn:
            knob("jet centred", 31, 0.0, lambda a, b: (h2(b) < h2(a) - 6.0, "h2 %.1f dB re h1 (plain %.1f)" % (h2(b), h2(a))))
        if "holes" in kn:
            # (a flute's tone holes: the lattice's cutoff alone -- no formants to move, so
            # gentler than a reed's: the byte check's +7% at x1.6)
            knob("holes big", 61, kn["holes"]["v0"] * 1.6, brighter(1.03), take=lambda: held(keys[2]))
            knob("holes small", 61, kn["holes"]["v0"] * 0.75, brighter(0.99), take=lambda: held(keys[2]))
            knob("jet far off", 31, 2.0, brighter(1.02))

        def gaps(x):
            """the breath: the spectrum midway between the harmonics (their middle
            40%, median, h1-h8), dB re the fundamental's peak"""
            f1 = 440.0 * 2 ** ((g - 69) / 12.0)
            sp = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
            f = np.fft.rfftfreq(len(x), 1.0 / sr)
            h1 = sp[(f > f1 * 0.9) & (f < f1 * 1.1)].max()
            ph = (f / f1) % 1.0
            m = (ph > 0.3) & (ph < 0.7) & (f > f1) & (f < 9 * f1)
            return float(10 * np.log10(np.median(sp[m]) / h1))
        knob("air up", 32, 15.0, lambda a, b: (gaps(b) > gaps(a) + 6.0,
                                               "breath %.1f dB re h1 (plain %.1f)" % (gaps(b), gaps(a))))
    elif sax:
        # (Ozdemir et al.'s measured mouthpiece: a long lay, a high baffle brighter; an open throat darker)
        knob("lay long", 29, 24.0, brighter(1.01))       # (the measured +4%, softened through the body: +1.5%)
        knob("baffle high", 30, 5.0, brighter(1.02))
        knob("throat open", 27, 8.0, brighter(0.98))
        # (its tone holes: the lattice's cutoff and the formants with it -- measured at
        # the top key: at the middle one the lattice's rise and the formants' move
        # cancel, the model's +3% there, ~0 through the room)
        hi_take = lambda: held(keys[2])
        knob("holes big", 61, kn["holes"]["v0"] * 1.6, brighter(1.1), take=hi_take)
        knob("holes small", 61, kn["holes"]["v0"] * 0.75, brighter(0.95))
    elif prog in (24, 25):
        g = keys[1]
        case("pluck at bridge", 15, 1.0 / 16.0, g, False)
        case("strings dead", 13, kn["strings"]["v0"] * 5.0, g, True, late=True)
        case("body bigger", 17, kn["body"]["v0"] * 0.6, keys[0], True)
    elif prog != 4:
        g = keys[1]
        case("pick at bridge", 12, 0.06, g, False)
        case("strings dead", 13, kn["strings"]["v0"] * 5.0, g, True, late=True)
        case("tone down", 14, 0.004, g, True, hi=True)
    else:
        case("swing wider", 9, kn["swing"]["v0"] * 1.8, 60, False)
        case("pickup closer", 8, kn["gap"]["v0"] * 0.5, 48, False)
        case("tone bar up", 10, kn["tonebar"]["v0"] * 4.0, 72, False, 0.05)
    after = {key: steady(key) if bowed or brass or sax or flute else bright(strike(key)) for key in keys}
    v = call({"call": "voicing", "row": 0})["voicing"]
    # (a section's: its players' vibratos run on, so no two strikes are alike --
    # its plain notes' steady brightness spans some 30%: the knobs' state is the check)
    # (a section's steady brightness wanders even over three takes -- the violins'
    # key 55 from 450 to 650 Hz across one session's runs, its players' vibratos
    # running on: the knobs' state is the check there, the brightness a gross one)
    # (...and a breathy flute's -- the shakuhachi's tone is mostly its breath, random
    # strike to strike: its plain notes' brightness spans some 6%)
    ref, tol = (base_h, 0.5) if sect else (base_h, 0.1) if flute else (base_h, 0.02) if brass or sax else (base, 0.01)
    ok = all(abs(after[k] - ref[k]) < tol * ref[k] for k in ref) and not any(x["own"] for x in v["knobs"])
    print("put back: brightness %s  %s" % (", ".join("key %d %.0f Hz" % kv for kv in after.items()), "ok" if ok else "WRONG"))
    bad += not ok
    # A PROGRAM CHANGE is another instrument: its knobs go (as its cabinet does)
    k4 = {0: 4, 4: 9, 24: 17, 25: 17, 40: 18, 48: 18, 65: 29, 73: 31, 77: 32}.get(prog, 22 if brass else 12)
    call({"call": "voicing_set", "row": 0, "k": k4, "v": {0: -6.0, 4: kn["swing"]["v0"] * 1.5 if prog == 4 else 0.0,
                                                          24: kn["body"]["v0"] * 0.8 if prog in (24, 25) else 0.0,
                                                          25: kn["body"]["v0"] * 0.8 if prog in (24, 25) else 0.0,
                                                          40: kn["bow"]["v0"] + 0.4 if prog in (40, 48) else 0.0,
                                                          48: kn["bow"]["v0"] + 0.4 if prog in (40, 48) else 0.0}.get(
        prog, kn["buzz"]["v0"] + 0.4 if brass else 23.0 if sax else (1.0 if prog == 73 else 6.0) if flute else 0.1)})
    settle(k4)
    d.nv_host_midi(h, bytes([0xC0, prog]), 2)
    render(0.2)
    v, took, _ = settle()
    ok = not any(x["own"] for x in v["knobs"])
    print("program change: its knobs %s  %s" % ("gone" if ok else "kept", "ok" if ok else "WRONG"))
    bad += not ok
    print("%d wrong" % bad)
    sys.stdout.flush()
    os._exit(bad)


if __name__ == '__main__':
    main(sys.argv)
