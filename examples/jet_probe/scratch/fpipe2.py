import sys, math
sys.path[:0] = ["examples", "."]
import numpy as np, fluepipe_sim as F
PI = F.PI
a = math.sqrt(0.04 * 0.04 / math.pi); L = 0.46; Sp = math.pi * a * a
for W in (0.005, 0.010, 0.015):
    Sm = 0.04 * W; am = math.sqrt(Sm / math.pi)
    f = np.linspace(150, 1300, 46001); w = 2 * math.pi * f
    secs, end = [PI.cylinder(L, a)], ("open",)
    Zr = PI.radiation(w, am) + 1j * w * F.RHO * F.LIP_THICK_M / Sm
    d_now = float(np.imag(Zr[0]) / (w[0] * F.RHO) * Sp)          # the mouth's correction now, as pipe length
    d_if = 2.3 * a * a / math.sqrt(Sm)                           # Ingerslev & Frobenius
    Zm = Zr + 1j * w * F.RHO * (d_if - d_now) / Sp
    md = PI.modes(f, 1.0 / (PI.input_impedance(f, secs, end) + Zm), nmax=4)
    print("cut-up %2.0f mm: mouth correction %.0f -> %.0f mm | " % (1e3 * W, 1e3 * d_now, 1e3 * d_if) + "  ".join("%.1f Hz Q %.0f" % (m[0], m[1]) for m in md[:3]) + " | %+.0f, %+.0f cents" % (
        1200 * math.log2(md[1][0] / md[0][0] / 2), 1200 * math.log2(md[2][0] / md[0][0] / 3)))
print("Fletcher 1976, measured (cut-up 10 mm): 321.5, 655.7, 991.5 Hz; Q 50, ?, 42 | +34, +48 cents")
