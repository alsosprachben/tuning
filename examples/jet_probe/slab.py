"""Rayleigh's top-hat (slab) jet, sinuous mode, spatial: (Om - K)^2 tanh K + Om^2 = 0,
K = k l (complex), Om = w l / V, l the half thickness. Wave e^{i(wt - kx)}: grows where Im K > 0."""
import numpy as np
def solve(Om):
    K = Om ** (2 / 3.0) * np.exp(1j * np.pi / 3)
    for _ in range(60):
        t = np.tanh(K); f = (Om - K) ** 2 * t + Om ** 2
        df = -2 * (Om - K) * t + (Om - K) ** 2 * (1 - t * t)
        K = K - f / df
    return K
OMS = np.geomspace(1e-4, 3.0, 200)
KS = np.array([solve(o) for o in OMS])
def law(w, l, V):
    """(mu 1/m, phase speed m/s) at angular frequency w"""
    Om = np.clip(np.asarray(w, float) * l / V, OMS[0], OMS[-1])
    Kr = np.interp(Om, OMS, KS.real); Ki = np.interp(Om, OMS, KS.imag)
    return Ki / l, V * Om / Kr
if __name__ == "__main__":
    for o in (0.001, 0.01, 0.03, 0.1, 0.3, 1.0, 3.0):
        K = solve(o); print("Om %.3f  K %.4f%+.4fi  u/V %.3f  growth per radian %.2f" % (o, K.real, K.imag, o / K.real, K.imag / K.real))
