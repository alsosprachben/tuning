#!/usr/bin/env python3
"""Is a part's own bus made once, not at every block, when its setting holds a NaN?

    python3 examples/efx_reverb_bypass_check.py NVLIVE LIVE.nvx [FILE.mid]

The insertion Reverb with HF Damp at Bypass (a NaN in the chain's record, never equal to
itself): compared as numbers, the bus was made again at every block and the live engine ran
out of time on silence (a file that selects it, then every block after). nvlive --test plays
the file (default: one made here -- a GS reset, the Reverb, HF Damp 127, a phrase on part 1)
with NV_BUS_TRACE, and the makings are counted: right when the bus was made, and at most a
few times (a type, a knob), with a NaN in its setting seen (the case was met).
"""
import os
import subprocess
import sys
import tempfile

import mido


def gs(addr, data):
    body = list(addr) + list(data)
    return mido.Message('sysex', data=[0x41, 0x10, 0x42, 0x12] + body + [(128 - sum(body) % 128) % 128])


def make(path):
    m = mido.MidiFile(ticks_per_beat=480)
    t = mido.MidiTrack()
    m.tracks.append(t)
    t.append(gs((0x40, 0x00, 0x7F), [0x00]))            # GS reset
    t.append(gs((0x40, 0x03, 0x00), [0x01, 0x55]))      # the insertion effect: Reverb
    t.append(gs((0x40, 0x03, 0x06), [0x7F]))            # its parameter 4, HF Damp: Bypass
    t.append(gs((0x40, 0x41, 0x22), [0x01]))            # part 1 on the effect
    t.append(mido.Message('program_change', channel=0, program=0, time=240))
    for n in (60, 64, 67, 72):
        t.append(mido.Message('note_on', channel=0, note=n, velocity=96, time=120))
        t.append(mido.Message('note_off', channel=0, note=n, time=360))
    t.append(mido.Message('note_on', channel=0, note=48, velocity=1, time=4800))    # (silence after: the tail's blocks)
    t.append(mido.Message('note_off', channel=0, note=48, time=120))
    m.save(path)


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    nvlive, nvx = sys.argv[1], sys.argv[2]
    d = tempfile.mkdtemp(prefix="busnan")
    mid = sys.argv[3] if len(sys.argv) > 3 else os.path.join(d, "reverb_bypass.mid")
    if len(sys.argv) <= 3:
        make(mid)
    r = subprocess.run([nvlive, nvx, "--test", mid, os.path.join(d, "out.wav"), "--programs", "--cpu",
                        "--messenger-out=none", "--no-register", "--seconds=12"],
                       env=dict(os.environ, NV_BUS_TRACE="1"), capture_output=True, text=True, errors="replace")
    made = [l for l in r.stderr.splitlines() if "the part's bus made" in l]
    nan = any("a NaN" in l for l in made)
    ok = r.returncode == 0 and 1 <= len(made) <= 8 and (nan or len(sys.argv) > 3)
    print("the bus made %d time(s)%s; nvlive rc %d" % (len(made), ", a NaN in its setting" if nan else "", r.returncode))
    for l in made[:3] + r.stderr.splitlines()[-2:]:
        print("   " + l[:160])
    print("OK" if ok else "WRONG")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
