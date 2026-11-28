"""THE FORTEPIANO'S VARIANTS, for the ear (2026-11-28): PleyelProperties under
several sets of settings, each a JSON of its attributes -- a performance's
first SECONDS and fortepiano_ab's touch ladder (C2 C4 C6 at 30 60 90 120),
each through blockrender (the settings set on the class in the render's own
process), roomtail's room and sox.

    python3 examples/grand_hammer/fortepiano_variants.py OUT PERFORMANCE.mid SECONDS NAME=SETTINGS.json ...

OUT/<performance>_<NAME>.mp3 and OUT/ladder_<NAME>.mp3 for each NAME, on
0.40 at the hybrid440 tuner. A JSON of {} plays the class as it stands.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "examples"))

RUN = r"""
import json, os, runpy, sys
sys.path.insert(0, %r)
import tonelib as T
for n, v in json.load(open(%r)).items():
    setattr(T.PleyelProperties, n, tuple(v) if isinstance(v, list) else v)
sys.argv = ['blockrender.py', %r, %r, 'hybrid440']
runpy.run_path(os.path.join(%r, 'blockrender.py'), run_name='__main__')
"""


def render(mid, mp3, settings):
    wav = mp3[:-4] + ".wav"
    subprocess.run([sys.executable, "-c", RUN % (HERE, settings, mid, wav, HERE)], cwd=HERE, check=True,
                   stdout=subprocess.DEVNULL)
    room = wav[:-4] + "_room.wav"
    subprocess.run([sys.executable, os.path.join(HERE, "roomtail.py"), wav, room], check=True,
                   stdout=subprocess.DEVNULL)
    subprocess.run(["sox", room, "-C", "256", mp3], check=True)
    for f in (wav, room):
        os.remove(f)
    print("  " + mp3, flush=True)


def main(argv):
    import bitident as BI
    import fortepiano_ab as F
    out, src, secs = os.path.abspath(argv[1]), argv[2], float(argv[3])
    os.makedirs(out, exist_ok=True)
    name = os.path.splitext(os.path.basename(src))[0][:24]
    cut = os.path.join(out, name + ".excerpt.mid")
    BI.excerpt(src, secs).save(cut)
    perf = os.path.join(out, name + ".fortepiano.mid")
    F.on_tone(cut, perf, 40)
    lad = os.path.join(out, "ladder.mid")
    F.ladder(lad, 40)
    for spec in argv[4:]:
        nm, path = spec.split("=", 1)
        render(lad, os.path.join(out, "ladder_%s.mp3" % nm), os.path.abspath(path))
        render(perf, os.path.join(out, "%s_%s.mp3" % (name, nm)), os.path.abspath(path))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
