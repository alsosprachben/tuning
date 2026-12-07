"""A DIRECT TIME-DOMAIN START of Sakamoto's pipe I (no harmonics imposed): the pipe as its modes (each a resonance
of the mouth flow, at its own frequency), the carried jet as two filters of the mouth's acoustic displacement
(the delayed sheet, the growing wave under its ceiling), the lip's flow and the mouth's loss the model's own.
    python3 td.py PRESSURE [rise_s] [lip]   -> the harmonics' build-up, which regime it ends in."""
import sys, math
sys.path[:0] = ["examples", "."]
import os
import numpy as np, fluepipe_sim as F
F.CUT_PHASE_MAX = 99.0
P = float(sys.argv[1]); rise = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
d = 0.0436; f0 = 195.8
s = dict(d_c=d, halve=1e9, mouth=0.0321 / (math.pi * d), cutup=8.7 / 32.1, flue=0.65e-3 / d, pressure=P, end="open", offset=float(os.environ.get("OFF", "1.0")), ising=99.0, windway_min=1e-4, nicks=float(os.environ.get('NICKS', '1')))
g = F.geometry(s, f0); L, md = F.pipe_modes(g, f0)
md = [x for x in md if x[0] < 4000.0]
B, W, h = g["B"], g["W"], g["h"]; Sm = B * W
b = 0.4 * h + F.JET_SPREAD * W; y0 = s["offset"] * h
kdrv = F.RHO * (4 / math.pi * math.sqrt(2 * h * W)) / Sm
kv = 0.5 * F.RHO / (F.ALPHA_VC * Sm) ** 2
uj = math.sqrt(2 * g["p"] / F.RHO)
fs = 40960 * 2; N = 8192; df = fs / N
k = np.arange(1, N // 2 + 1); om = 2 * math.pi * df * k
gro, ph, dlip = F.jet_march(om, h, uj, W, None)
import os
ph = ph * float(os.environ.get('PHS', '1')); gro = gro * float(os.environ.get('GRS', '1'))
lp = 1.0 / (1.0 + (k * df / 5000.0) ** 6)
Td = np.concatenate(([1.0], np.exp(-1j * ph) * lp))
Tw = np.concatenate(([0.0], F.JET_WAVE_G * (np.cosh(np.minimum(gro, 30.0)) - 1.0) * np.exp(-1j * ph) * lp))
kd = np.fft.irfft(Td, N); kw = np.fft.irfft(Tw, N)
nt = int(0.012 * fs)
print("foot %.0f Pa uj %.1f; modes %s; kernels' energy inside 12 ms: %.3f %.3f; delay peak %.2f ms, wave peak %.2f ms" % (
    g["p"], uj, " ".join("%.0f" % x[0] for x in md[:6]), np.sum(kd[:nt] ** 2) / np.sum(kd ** 2), np.sum(kw[:nt] ** 2) / np.sum(kw ** 2),
    1e3 * np.argmax(np.abs(kd)) / fs, 1e3 * np.argmax(np.abs(kw)) / fs))
kd = kd[:nt][::-1].copy(); kw = kw[:nt][::-1].copy()
c = F.JET_WAVE_SAT * float(np.atleast_1d(dlip)[0] if np.ndim(dlip) else dlip)
wn = np.array([2 * math.pi * x[0] for x in md]); qn = np.array([x[1] for x in md]); An = np.array([x[2] for x in md])
dt = 1.0 / fs; n = int((0.5 + abs(rise)) * fs)
wst = np.zeros(len(md)); qst = np.zeros(len(md))        # w_n and its rate q_n (the mode's share of the mouth flow)
xi = np.zeros(n + nt); eta = np.zeros(n + nt); qrec = np.zeros(n)
per = int(fs / f0); qin_prev = 0.0; x_i = 0.0
rng = np.random.default_rng(1); roll = F._roll_of(g) * F.JET_ROLL
import builtins
for i in range(n):
    t = i * dt
    pf = 1.0 if rise <= 0 else min(1.0, t / rise)
    if rise < 0:            # the MEASURED foot pressure (fig. 6): 125 Pa in 10 ms, 190 at 35 ms, 265 at 150 ms
        pf = float(np.interp(t, [0.0, 0.010, 0.035, 0.150], [0.0, 125 / 265.0, 190 / 265.0, 1.0]))
    q = float(qst.sum())
    x_i += q / Sm * dt; xi[nt + i] = x_i
    seg = xi[i + 1:nt + i + 1]
    wave = float(kw @ seg); wave = 0.5 * c * math.tanh(2.0 * wave / c)
    e = x_i - float(kd @ seg) - wave
    eta[nt + i] = e
    lo = max(nt, nt + i - per)
    buf = eta[lo:nt + i + 1] if i > 2 else np.array([0.0, e])
    qin = float(F.lip_flow(buf, y0, B, b, uj * math.sqrt(pf) + 1e-9, h, W, None, F._roll_of(g))[-1]) + 1e-9 * rng.standard_normal()
    dp = kdrv * (qin - qin_prev) / dt - kv * q * abs(q)
    qin_prev = qin
    # each mode: w'' + (wn/Q) w' + wn^2 w = A dp, its flow q = w'  (semi-implicit)
    qst = (qst + dt * (An * dp - wn ** 2 * wst)) / (1.0 + dt * wn / qn)
    wst = wst + dt * qst
    qrec[i] = q
    if not np.isfinite(q) or abs(q) > 1e3: print("blew up at %.3f s" % t); break
win = int(8 * fs / f0)
for t0 in (0.03, 0.06, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5 + abs(rise) - 0.001):
    j = int(t0 * fs); seg = qrec[max(0, j - win):j]
    if len(seg) < win: continue
    sp = np.abs(np.fft.rfft(seg * np.hanning(win))); fr = np.fft.rfftfreq(win, dt)
    pk = [(fr[a], sp[a]) for a in range(2, len(sp) - 1) if sp[a] > sp[a - 1] and sp[a] >= sp[a + 1] and fr[a] < 1300]
    pk = sorted(pk, key=lambda x: -x[1])[:4]
    top = pk[0][1] if pk else 1.0
    print("%.2f s: rms flow %.2e | %s" % (t0, float(np.sqrt(np.mean(seg ** 2))), "  ".join("%.0f Hz %+.0f dB" % (f, 20 * math.log10(a / top + 1e-12)) for f, a in sorted(pk))), flush=True)
