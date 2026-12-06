"""THE JET'S WAVE FROM ITS PROFILE: Rayleigh's equation, sinuous mode, spatial (real w, complex k), for the
family U(y) / V = [tanh((y + l) / d) - tanh((y - l) / d)] / (2 tanh(l / d)): r = d / l -> 0 the top-hat jet a
short windway makes (Rayleigh's slab), r -> infinity Bickley's sech^2 (a long windway's, or any jet far
enough downstream). Lengths in units of the momentum half-width lJ = integral_0^inf (U / V)^2 dy (the slab's
l): the long-wave law K^3 = -Om^2 is then the same for every profile.
    phi'' = (k^2 + U'' / (U - w / k)) phi,  phi'(0) = 0,  phi ~ e^(-k y) outside.
    python3 examples/jet_probe/rayleigh.py OUT.json      the table {r: [[Om, Kr, Ki], ...]}"""
import sys, json, math, cmath
import numpy as np

def profile(r, n=4000):
    """y (in lJ), U, U'' on a grid to where the jet is gone; r = d / l (None: Bickley)"""
    if r is None:
        d = 1.0; ymax = 14.0
        y = np.linspace(0, ymax, n)
        U = 1 / np.cosh(y) ** 2
        Upp = (4 * np.sinh(y) ** 2 - 2) / np.cosh(y) ** 4
    else:
        l = 1.0; d = r
        ymax = l + 14 * d
        y = np.linspace(0, ymax, n)
        t1, t2 = np.tanh((y + l) / d), np.tanh((y - l) / d)
        nrm = 2 * math.tanh(l / d)
        U = (t1 - t2) / nrm
        Upp = (-2 * t1 * (1 - t1 ** 2) + 2 * t2 * (1 - t2 ** 2)) / d ** 2 / nrm
    lJ = np.trapz(U ** 2, y)
    return y / lJ, U, Upp * lJ ** 2

def shoot(K, Om, y, U, Upp):
    """phi'(0) / phi(0) integrating inward from the far field (RK4 on the grid's half steps by interpolation
    of the coefficient at midpoints: the grid is fine)"""
    c = Om / K
    q = K * K + Upp / (U - c)
    n = len(y)
    h = -(y[1] - y[0])
    phi, dph = 1.0 + 0j, -K
    for i in range(n - 1, 0, -1):
        q0, q1 = q[i], q[i - 1]
        qm = 0.5 * (q0 + q1)
        k1p, k1d = dph, q0 * phi
        k2p, k2d = dph + 0.5 * h * k1d, qm * (phi + 0.5 * h * k1p)
        k3p, k3d = dph + 0.5 * h * k2d, qm * (phi + 0.5 * h * k2p)
        k4p, k4d = dph + h * k3d, q1 * (phi + h * k3p)
        phi += h / 6 * (k1p + 2 * k2p + 2 * k3p + k4p)
        dph += h / 6 * (k1d + 2 * k2d + 2 * k3d + k4d)
        s = abs(phi)
        if s > 1e100:
            phi /= s; dph /= s
    return dph / phi

def solve(Om, K0, prof):
    y, U, Upp = prof
    K = K0
    f0 = shoot(K, Om, y, U, Upp)
    K1 = K * (1 + 1e-3)
    for _ in range(40):
        f1 = shoot(K1, Om, y, U, Upp)
        if abs(f1 - f0) < 1e-300:
            break
        K2 = K1 - f1 * (K1 - K) / (f1 - f0)
        if abs(K2 - K1) > 0.3 * abs(K1):
            K2 = K1 + 0.3 * abs(K1) * (K2 - K1) / abs(K2 - K1)
        K, f0, K1 = K1, f1, K2
        if abs(K1 - K) < 1e-7 * abs(K1):
            break
    return K1, abs(shoot(K1, Om, y, U, Upp))

RS = (0.05, 0.1, 0.2, 0.35, 0.5, 0.75, 1.0, 1.5, 2.5, None)
OMS = np.geomspace(1e-3, 4.0, 60)

def slab(Om):
    K = Om ** (2 / 3.0) * cmath.exp(1j * math.pi / 3)
    for _ in range(60):
        t = cmath.tanh(K); f = (Om - K) ** 2 * t + Om ** 2
        K = K - f / (-2 * (Om - K) * t + (Om - K) ** 2 * (1 - t * t))
    return K

def table():
    """each profile's branch followed from Om 0.02 (started on the slab's root) both ways; a point is kept
    while the mode grows and the shot closes"""
    out = {}
    i0 = int(np.argmin(abs(OMS - 0.02)))
    for r in RS:
        prof = profile(r, 2500)
        got = {}
        for rng in (range(i0, len(OMS)), range(i0 - 1, -1, -1)):
            K = slab(OMS[i0]) if rng[0] == i0 else complex(*got[i0])
            for i in rng:
                K, res = solve(OMS[i], K, prof)
                if not (K.imag > 1e-4 and K.real > 0 and res < 1e-3):
                    break
                got[i] = (K.real, K.imag)
        rows = [[float(OMS[i]), got[i][0], got[i][1]] for i in sorted(got)]
        out["bickley" if r is None else "%g" % r] = rows
        print("r %-8s %2d points, Om %.4f to %.3f: " % ("bickley" if r is None else r, len(rows), rows[0][0], rows[-1][0]) +
              "  ".join("Om %.3g u/V %.2f g/rad %.2f" % (a, a / b, c / b) for a, b, c in rows[::9]), flush=True)
    return out

if __name__ == "__main__":
    t = table()
    json.dump(t, open(sys.argv[1], "w"))
