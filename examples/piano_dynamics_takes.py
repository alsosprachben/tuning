#!/usr/bin/env python3
"""Listening takes for the grand's dynamics: one MIDI excerpt, three renders.

    piano_dynamics_takes.py IN.mid OUTDIR [--secs=60] [--name=take]

  a  the grand as it stands
  b  the trial (TUNING_PIANO_DYN): the strings sharing the hammer's phase, the
     blow's speed from the note's level, the register to the measured grand's;
     General MIDI's range
  c  the trial at the pianos' own range (natural_velocity; b sets TUNING_NATURAL_VELOCITY=0)

Each through the piano's chamber (render-space.sh's: sox reverb 60 20 100 100
0 -6), to mp3. The excerpt is the file's first --secs seconds, its notes ended
there. One render at a time, each under its own memory cap.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def cut(src, dst, secs):
    import mido
    m = mido.MidiFile(src)
    out = mido.MidiFile(ticks_per_beat=m.ticks_per_beat, type=m.type)
    for tr in m.tracks:
        t = mido.MidiTrack()
        out.tracks.append(t)
        now, tempo, on = 0.0, 500000, set()
        for msg in tr:
            dt = mido.tick2second(msg.time, m.ticks_per_beat, tempo)
            if now + dt > secs:
                break
            now += dt
            if msg.type == "set_tempo":
                tempo = msg.tempo
            if msg.type == "note_on" and msg.velocity > 0:
                on.add((msg.channel, msg.note))
            elif msg.type in ("note_off", "note_on"):
                on.discard((msg.channel, msg.note))
            t.append(msg)
        for i, (ch, n) in enumerate(sorted(on)):
            t.append(mido.Message("note_off", channel=ch, note=n, time=0))
        t.append(mido.Message("control_change", channel=0, control=64, value=0, time=0))
    out.save(dst)


def main(argv):
    pos = [a for a in argv if not a.startswith("--")]
    opt = dict(a[2:].split("=", 1) for a in argv if a.startswith("--") and "=" in a)
    src, outdir = pos[0], pos[1]
    secs, name = float(opt.get("secs", 60)), opt.get("name", "take")
    os.makedirs(outdir, exist_ok=True)
    mid = os.path.join(outdir, name + ".mid")
    cut(src, mid, secs)
    takes = (("a_as_it_stands", {}), ("b_trial_gm_range", {"TUNING_PIANO_DYN": "1", "TUNING_NATURAL_VELOCITY": "0"}),
             ("c_trial_natural_range", {"TUNING_PIANO_DYN": "1"}))
    for tag, env in takes:
        wav = os.path.join(outdir, "%s_%s.wav" % (name, tag))
        e = dict(os.environ)
        e.update(env)
        subprocess.check_call(["systemd-run", "--user", "--scope", "-q", "-p", "MemoryMax=3.5G", sys.executable,
                               os.path.join(HERE, "blockrender.py"), mid, wav], env=e, cwd=HERE,
                              stdout=subprocess.DEVNULL)
        wet = wav[:-4] + "_room.wav"
        subprocess.check_call(["sox", wav, wet, "pad", "0", "5", "reverb", "60", "20", "100", "100", "0", "-6.0"])
        mp3 = wav[:-4] + ".mp3"
        subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", wet, "-b:a", "256k", mp3])
        os.remove(wav)
        os.remove(wet)
        print(mp3, flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
