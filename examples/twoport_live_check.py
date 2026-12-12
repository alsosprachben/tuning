#!/usr/bin/env python3
"""Does the live engine play a two-port file's port B?

    python3 examples/twoport_live_check.py NVLIVE LIVE.nvx [--app=OUTDIR]

A file of two ports (FF 21): port A's channel 1 a piano's C4, port B's channel 1 a flute's C5
(its own program change), port B's channel 10 a snare; and port A's part 9 switched to a drum
part by the file's own exclusive (use for rhythm part), its set chosen, a snare. The reader gives port B channels 16-31;
a part on each (a session of 32, the drum sets on channel 10 of each port, as the Files card's
PLAY LIVE lays a two-port file out) must take its own port's notes and no other's. nvlive
--test plays it with NV_PART_TRACE (who takes each note): right when port A's note goes to the
one part on channel 0, port B's to the one on channel 16 on the flute, the snare to the drum
set on channel 25 -- and the flute is heard at its pitch (the render's spectrum, 523 Hz).
The session is a copy made here: nvlive writes its session back at the end.

--app=OUTDIR: the Files card's PLAY LIVE too -- the app run headless and silent with a script
(examples/device_settings_check.py's run), the file played: the player itself must lay out a
part for each of port B's channels the file uses (channels 16 and 25 here), build port B's
flute ahead, and the same three notes go each to its one part.
"""
import json
import os
import re
import struct
import subprocess
import sys
import tempfile

import mido
import numpy as np


def make(path):
    m = mido.MidiFile(type=1, ticks_per_beat=480)
    t = mido.MidiTrack()
    m.tracks.append(t)
    t.append(mido.MetaMessage('set_tempo', tempo=500000))
    a = mido.MidiTrack()
    m.tracks.append(a)
    a.append(mido.MetaMessage('midi_port', port=0))
    a += [mido.Message('program_change', channel=0, program=0, time=480),
          mido.Message('note_on', channel=0, note=60, velocity=100, time=480),
          mido.Message('note_off', channel=0, note=60, time=1920)]
    b = mido.MidiTrack()
    m.tracks.append(b)
    b.append(mido.MetaMessage('midi_port', port=1))
    b += [mido.Message('program_change', channel=0, program=73, time=480),
          mido.Message('note_on', channel=0, note=72, velocity=100, time=3360),
          mido.Message('note_off', channel=0, note=72, time=1920)]
    d = mido.MidiTrack()
    m.tracks.append(d)
    d.append(mido.MetaMessage('midi_port', port=1))
    d += [mido.Message('note_on', channel=9, note=38, velocity=110, time=6720),
          mido.Message('note_off', channel=9, note=38, time=240)]
    # (port A's part 9 made a drum part by the file -- GS's "use for rhythm part", 40 19 15 -- then its
    #  drum set chosen and a snare: the live engine must be told, or the snare plays a guitar)
    r = mido.MidiTrack()
    m.tracks.append(r)
    r.append(mido.MetaMessage('midi_port', port=0))
    body = [0x40, 0x19, 0x15, 0x02]
    r += [mido.Message('sysex', data=[0x41, 0x10, 0x42, 0x12] + body + [(128 - sum(body) % 128) % 128], time=240),
          mido.Message('program_change', channel=8, program=25, time=480),
          mido.Message('note_on', channel=8, note=38, velocity=110, time=6960),
          mido.Message('note_off', channel=8, note=38, time=240)]
    m.save(path)


def session(path):
    parts = [{"program": 0, "drums": c % 16 == 9, "channel": c, "lo": 0, "hi": 127, "transpose": 0,
              "level_db": 0.0, "muted": False, "drawn": []} for c in range(32)]
    json.dump({"parts": parts, "std_map": 0}, open(path, "w"))


def peak_hz(path, t0, t1):
    d = open(path, "rb").read()
    i = d.find(b"fmt ")
    fmt, ch, sr = struct.unpack("<HHI", d[i + 8:i + 16])
    bits = struct.unpack("<H", d[i + 22:i + 24])[0]
    j = d.find(b"data")
    raw = d[j + 8:]
    b = bits // 8 * ch
    x = np.frombuffer(raw[:len(raw) // b * b], dtype=np.float32 if fmt == 3 else np.int16).reshape(-1, ch)
    s = x[int(t0 * sr):int(t1 * sr)].astype(float).mean(1)
    if not len(s):
        return 0.0, -999.0
    S = abs(np.fft.rfft(s * np.hanning(len(s))))
    return float(np.argmax(S) * sr / len(s)), float(20 * np.log10(np.sqrt((s ** 2).mean()) + 1e-12))


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    nvlive, nvx = sys.argv[1], sys.argv[2]
    d = tempfile.mkdtemp(prefix="twoport")
    mid, ses, out = (os.path.join(d, n) for n in ("twoport.mid", "session.json", "out.wav"))
    make(mid)
    session(ses)
    r = subprocess.run([nvlive, nvx, "--test", mid, out, "--session=" + ses, "--programs", "--cpu",
                        "--messenger-out=none", "--no-register", "--seconds=10"],
                       env=dict(os.environ, NV_PART_TRACE="1"), capture_output=True, text=True, errors="replace")
    took = {}
    for l in r.stderr.splitlines():
        g = re.match(r"nvlive: channel (\d+) key (\d+): (\d+) of \d+ patch\(es\) take it:(.*)", l)
        if g and (int(g.group(1)), int(g.group(2))) not in took:        # (its note-on: the first told)
            took[(int(g.group(1)), int(g.group(2)))] = (int(g.group(3)), g.group(4).strip())
    hz, db = peak_hz(out, 4.3, 5.3) if r.returncode == 0 else (0.0, -999.0)
    want = {(0, 60): "(ch 0, program 0)", (16, 72): "(ch 16, program 73)", (25, 38): "(ch 25, drum set",
            (8, 38): "(ch 8, drum set 25)"}
    bad = []
    for k, w in want.items():
        n, who = took.get(k, (0, "never told"))
        if n != 1 or w not in who:
            bad.append("channel %d key %d: %d part(s) took it: %s" % (k[0], k[1], n, who))
    if not (500.0 < hz < 550.0 and db > -70.0):
        bad.append("port B's flute not heard: %.0f Hz at %.1f dB (523 Hz wanted)" % (hz, db))
    if r.returncode != 0:
        bad.append("nvlive ended %d" % r.returncode)
    print("port A's note, port B's note, port B's snare: %s; the flute %.0f Hz at %.1f dB"
          % (", ".join("%d part" % took.get(k, (0, ""))[0] for k in want), hz, db))
    for b in bad:
        print("   " + b[:200])
    app = [x[6:] for x in sys.argv[3:] if x.startswith("--app=")]
    if app:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from device_settings_check import run
        os.makedirs(app[0], exist_ok=True)
        open(os.path.join(app[0], "session.json"), "w").write("{}\n")
        os.environ["NV_PART_TRACE"] = "1"
        rc, text, rp = run(nvx, app[0], "twoport", ["wait 2000", 'call {"call":"file_play","path":%s,"mode":"auto","from":0}'
                                                     % json.dumps(mid), "wait 14000", 'call {"call":"file_stop"}', "wait 500"])
        took = {}
        for l in text.splitlines():
            g = re.match(r"nvlive: channel (\d+) key (\d+): (\d+) of \d+ patch\(es\) take it:(.*)", l)
            if g and (int(g.group(1)), int(g.group(2))) not in took:
                took[(int(g.group(1)), int(g.group(2)))] = (int(g.group(3)), g.group(4).strip())
        n0 = len(bad)
        for k, w in want.items():
            n, who = took.get(k, (0, "never told"))
            if n != 1 or w not in who:
                bad.append("PLAY LIVE: channel %d key %d: %d part(s) took it: %s" % (k[0], k[1], n, who))
        if rc != 0:
            bad.append("PLAY LIVE: the app ended %d" % rc)
        if "0 note(s) asked of a template not built" not in text:
            bad.append("PLAY LIVE: notes asked of a template not built (port B's sounds not built ahead)")
        print("PLAY LIVE: %s" % ("each note to its one part" if len(bad) == n0 else "wrong"))
        for b in bad[n0:]:
            print("   " + b[:200])
    print("OK" if not bad else "WRONG")
    sys.exit(0 if not bad else 1)


if __name__ == "__main__":
    main()
