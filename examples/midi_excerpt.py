#!/usr/bin/env python3
"""A window of a MIDI file that still sounds as it does in the whole file.

    midi_excerpt.py IN.mid OUT.mid --from=SECONDS --to=SECONDS

Everything but notes that comes before the window (resets, program changes,
controllers, RPNs, a GS file's part setup) is kept, in its order across the
tracks, squeezed into the first half second; the notes that START inside the
window follow at their own times; what comes after is dropped. Tracks and
their ports are kept (a two-port GS file stays two-port). Written at a fixed
tempo (the file's tempo map is in the times).
"""
import sys

import mido

LEAD = 0.5


def main(argv):
    pos = [a for a in argv if not a.startswith("--")]
    opt = dict(a[2:].split("=", 1) for a in argv if a.startswith("--") and "=" in a)
    t0, t1 = float(opt["from"]), float(opt["to"])
    m = mido.MidiFile(pos[0])
    evs = []
    for ti, tr in enumerate(m.tracks):
        tk = 0
        for i, msg in enumerate(tr):
            tk += msg.time
            evs.append((tk, ti, i, msg))
    evs.sort(key=lambda e: (e[0], e[1], e[2]))
    tempo, last, sec = 500000, 0, 0.0
    per = [[] for _ in m.tracks]
    on = {}
    for tk, ti, i, msg in evs:
        sec += mido.tick2second(tk - last, m.ticks_per_beat, tempo)
        last = tk
        if msg.type == "set_tempo":
            tempo = msg.tempo
            continue
        if msg.type == "end_of_track":
            continue
        is_on = msg.type == "note_on" and msg.velocity > 0
        is_off = msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0)
        if is_on:
            if t0 <= sec < t1:
                on[(ti, msg.channel, msg.note)] = on.get((ti, msg.channel, msg.note), 0) + 1
                per[ti].append((LEAD + sec - t0, msg))
            continue
        if is_off:
            k = (ti, msg.channel, msg.note)
            if on.get(k):
                on[k] -= 1
                per[ti].append((LEAD + min(sec, t1) - t0, msg))
            continue
        if sec >= t1:
            continue
        per[ti].append((LEAD * sec / t0 if sec < t0 else LEAD + sec - t0, msg))
    out = mido.MidiFile(ticks_per_beat=960, type=m.type)
    for ti, lst in enumerate(per):
        tr = mido.MidiTrack()
        out.tracks.append(tr)
        if ti == 0:
            tr.append(mido.MetaMessage("set_tempo", tempo=500000, time=0))
        prev = 0
        for s, msg in lst:
            tk = int(round(s * 1920))
            tr.append(msg.copy(time=max(0, tk - prev)))
            prev = max(prev, tk)
        end = int(round((LEAD + t1 - t0) * 1920))
        for (tj, ch, note), n in on.items():
            for _ in range(n if tj == ti else 0):
                tr.append(mido.Message("note_off", channel=ch, note=note, time=max(0, end - prev)))
                prev = max(prev, end)
    out.save(pos[1])
    print("%s: %.1f s, %d tracks" % (pos[1], out.length, len(out.tracks)))


if __name__ == "__main__":
    main(sys.argv[1:])
