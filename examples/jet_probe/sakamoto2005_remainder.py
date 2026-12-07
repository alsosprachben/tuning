"""Sakamoto's pipe started on its measured foot pressure, one jet-side change at a time: the sounding pitch against
the first resonance, the ground tone's rise. env: BEARD EARS (shares of the mouth's width), GRS PHS (growth, phase
scales), GAIN (the jet's flow gain), SPREAD (TURB_SPREAD), OFF."""
import sys, os, math
sys.path[:0] = ["examples", "."]
import numpy as np, fluepipe_sim as F, jetwave as JW
src = open("examples/jet_probe/sakamoto2005_start.py").read()
src = src[:src.index("win = int(8 * fs / f0)")]
src = src.replace('end="open",', 'end="open", beard=float(os.environ.get("BEARD", "0")), ears=float(os.environ.get("EARS", "0")),', 1)
F.JET_FLOW_G *= float(os.environ.get("GAIN", "1"))
if "SPREAD" in os.environ: JW.TURB_SPREAD = float(os.environ["SPREAD"])
# the pipe's length is the bare pipe's: found once, kept when the mouth is loaded
tl = F.tuned_length; memo = {}
def tuned(g, f0):
    if "L" not in memo:
        s0 = dict(g["s"], beard=0.0, ears=0.0); memo["L"] = tl(dict(g, s=s0), f0)
    return memo["L"]
F.tuned_length = tuned
sys.argv = ["x", "265", "-1"]
import io, contextlib
with contextlib.redirect_stdout(io.StringIO()):
    exec(src)
f1 = md[0][0]
tail = qrec[int(0.45 * fs):]
sp = np.abs(np.fft.rfft(tail * np.hanning(len(tail)), 1 << 21)); fr = np.fft.rfftfreq(1 << 21, dt)
lo, hi = np.searchsorted(fr, [150, 240]); i1 = lo + int(np.argmax(sp[lo:hi])); fs1 = fr[i1]
lo2, hi2 = np.searchsorted(fr, [340, 440]); a2 = sp[lo2:hi2].max()
# the ground tone's envelope: 4-period windows
w4 = int(4 * fs / fs1); hop = int(fs / fs1); ph_ = np.exp(-2j * math.pi * fs1 * np.arange(w4) * dt) * np.hanning(w4)
env = np.array([abs(np.sum(qrec[j:j + w4] * ph_)) for j in range(0, len(qrec) - w4, hop)]); tt = (np.arange(len(env)) * hop + w4 / 2) * dt
fin = env[-20:].mean()
t = [tt[np.argmax(env > x * fin)] for x in (0.1, 0.5, 0.9)]
print("%-34s resonance %.1f Hz  sounds %.1f Hz (%+.0f cents)  octave %+.0f dB  ground tone to 10/50/90%%: %.3f %.3f %.3f s  flow %.2e" % (
    " ".join("%s=%s" % (k_, os.environ[k_]) for k_ in ("BEARD", "EARS", "GRS", "PHS", "GAIN", "SPREAD", "OFF") if k_ in os.environ) or "bare",
    f1, fs1, 1200 * math.log2(fs1 / f1), 20 * math.log10(a2 / sp[i1] + 1e-12), t[0], t[1], t[2], fin), flush=True)
