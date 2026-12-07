import sys, math
sys.path[:0] = ["examples", "."]
import numpy as np, fluepipe_sim as F
PI = F.PI
for stop in sys.argv[1:]:
    for f0 in (130.81, 261.63):
        r = F.steady(stop, f0, nh=8); g = r[3]["g"]; fr = r[0]
        L, md = F.pipe_modes(g, f0)
        a = g["a"]; Sm = g["B"] * g["W"]
        secs_, end = F._sections(g, r[3]["L"])
        m = np.arange(1, 7); fm = m * fr
        am = math.sqrt(Sm / math.pi)
        Zm = PI.radiation(2 * math.pi * fm, am) + 1j * 2 * math.pi * fm * F.RHO * F.LIP_THICK_M / Sm
        Y = 1.0 / (PI.input_impedance(fm, secs_, end) + Zm)
        print("%-14s %6.1f Hz: L %.3f m, 2a %.0f mm, mouth %.0fx%.0f mm (area %.2f of the bore) | played %+.0f c re mode 1" % (stop, f0, r[3]["L"], 2e3*a, 1e3*g["B"], 1e3*g["W"], Sm/(math.pi*a*a), 1200*math.log2(fr/md[0][0])))
        print("   modes: " + "  ".join("%.0f Hz (%+.0f c re %d f, Q %.0f)" % (x[0], 1200*math.log2(x[0]/(round(x[0]/fr)*fr)), round(x[0]/fr), x[1]) for x in md[:5]))
        print("   |Y| at harmonics re h1 (dB): " + " ".join("%.0f" % (20*np.log10(abs(y)/abs(Y[0]))) for y in Y))
