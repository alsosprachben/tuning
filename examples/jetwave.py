#!/usr/bin/env python3
"""THE FLUE JET'S WAVE, FROM ITS PROFILE AND ITS VISCOSITY (2026-12-06, Ben: "We need to add the proper
physics. That is always the problem").

An organ's windway is short -- about its metal's thickness -- so its jet leaves FLAT (a top-hat with thin
shear layers), not the recorder's long-windway Poiseuille/Bickley jet. Viscosity (and, at high Reynolds
numbers, turbulence) thickens the shear layers on the way to the lip until they meet and the jet is
Bickley's. At every point the jet's sinuous wave grows and travels as Rayleigh's equation gives for the
profile it has there (examples/jet_probe/rayleigh.py: the table K(r, Om), r = shear thickness / half width,
Om = w lJ / V, lengths in the momentum half-width lJ): long waves ride on the momentum flux alone (K^3 =
-Om^2: the voicers' Ising number is this law's phase condition), short ones stop growing once the shear
layer is as thick as they are long.

    march(w, h, V0, W, ...) -> growth exponent, phase (rad), the jet at the lip
"""
import json
import math
import os

import numpy as np

# THE WAVE'S SPEED x WAVE_SLOW: a trial's (2026-12-06), kept at 1. Slowed 1.5x it gave a measured string pipe
# (Sakamoto 2005, jet_probe/sakamoto2005*.py) its ground tone from cold where the wave as computed went to the
# octave -- but Fletcher's smooth pipe then lost 15 dB at 150 Pa. What the string pipe has and Fletcher's has not
# is NICKS: its jet turbulent from the flue (NICKS below), which does the same with the wave as computed.
WAVE_SLOW = float(os.environ.get("JET_WAVE_SLOW", "1.0"))
# NICKING (the voicer's cuts in the languid's edge): the share of the sheet turbulent FROM THE FLUE, whatever its
# Reynolds number -- the pipe being solved's (fluepipe_sim.geometry sets it from the stop's "nicks", 0 a smooth
# windway, 1 a nicked one). A turbulent sheet spreads and slows on its way to the lip: the wave arrives later
# and the short waves are no longer the most amplified. Sakamoto's pipe I (Re 900: laminar by TURB_RE) nicked,
# spread 0.25: the ground tone from cold at 150, 265 and 290 Pa in 0.2 s (measured 0.17 s at 265), the octave
# rising beside it; smooth, or nicked at spread 0.15: the octave from 180 Pa.
NICKS = [0.0]
# THE HARMONIC BRIDGE (2026-12-07): the pipe being solved's wave SLOW[0] times later at the lip. A cross-section
# flow simulation of a string pipe's mouth (~/Documents/refs/pipe_parts/lbm/mouth_lbm.py: lattice Boltzmann, the
# pipe's sound imposed through the mouth, the pressure the jet builds inside read against it; mouth 8.7 mm,
# windway 0.65 mm, 20 m/s) gave the jet's part of that pressure, as (in phase with the flow, with its rate),
# Pa per m/s -- bare: ground tone (-0.7, -5.0), octave (-10.8, -11.1); a 6 mm roller before the lower lip:
# (-3.3, +0.3) and (+13.7, +3.9). The same size, turned ~80 degrees at the ground tone and ~155 at the octave:
# a delay of about 1.1 ms more at both, as long again as the jet's own crossing. So the bare pipe feeds its
# octave and the bridged one its ground tone -- Audsley's voicers: "a string-toned pipe is first made too quick
# of speech, and then curbed back to the ground tone ... by placing the harmonic-bridge in correct position".
# Two-dimensional, one roller, one position: the factor is the voicer's (he moves the bridge)
SLOW = [1.0]
NU = 1.5e-5                     # air's kinematic viscosity, m^2/s
WINDWAY_LEN = 3.0               # the windway's length over its height (an organ's: languid edge to lower lip)
SHEAR_K = 7.0                   # d(delta^2)/dx = SHEAR_K nu / V (an erf layer 2 pi; Bickley's far field 8)
TURB_RE = (1500.0, 4000.0)      # the jet's Reynolds number V h / nu where it begins / is fully turbulent
TRANS_N = 6.0                   # the sheet turbulent where its most amplified wave has grown e^this (natural_break)
BREAK_AT = 1.0                  # the wave's height over the shear thickness where the sheet rolls up
TURB_SPREAD = float(os.environ.get("TURB_SPREAD", "0.25"))   # a turbulent jet's shear thickness per metre travelled (0.15, Fletcher's ~5 degrees, until 2026-12-06: NICKS)

_T = None


def _table():
    global _T
    if _T is None:
        d = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "jet_probe", "rayleigh_table.json")))
        rs, rows = [], []
        for k, v in d.items():
            rs.append(1e3 if k == "bickley" else float(k))
            rows.append(np.array(v))
        o = np.argsort(rs)
        _T = (np.array(rs)[o], [rows[i] for i in o])
    return _T


def _slab(Om):
    K = Om ** (2 / 3.0) * np.exp(1j * math.pi / 3)
    for _ in range(40):
        t = np.tanh(K)
        f = (Om - K) ** 2 * t + Om ** 2
        K = K - f / (-2 * (Om - K) * t + (Om - K) ** 2 * (1 - t * t))
    return K


def _row(i, Om):
    """(Kr, Ki) of profile i at Om (array): the table's; under its low end the long-wave law (the slab's, the
    same for every profile); past its last growing point no growth, the wave riding on at that speed"""
    rs, rows = _table()
    t = rows[i]
    lo = 0.012 if rs[i] <= 0.1 else t[0, 0]         # (the thin shear layers' long waves: unresolved in the table)
    m = t[:, 0] >= lo
    om, kr, ki = t[m, 0], t[m, 1], t[m, 2]
    Om = np.asarray(Om, float)
    Kr = np.interp(Om, om, kr)
    Ki = np.interp(Om, om, ki)
    low = Om < om[0]
    if low.any():
        ks = _slab(np.maximum(Om[low], 1e-9))
        k0 = _slab(om[0])
        Kr[low] = ks.real * kr[0] / k0.real
        Ki[low] = ks.imag * ki[0] / k0.imag
    hi = Om > om[-1]
    Kr[hi] = Om[hi] * kr[-1] / om[-1]
    Ki[hi] = 0.0
    return Kr, Ki


def K_of(r, Om):
    """the wave's K = k lJ (real, imaginary parts) for the profile r at Om: between the table's profiles by log r"""
    rs, _ = _table()
    r = min(max(r, rs[0]), rs[-2] * 2)
    lr = np.log(np.minimum(rs, rs[-2] * 2))
    j = int(np.clip(np.searchsorted(lr, math.log(r)) - 1, 0, len(rs) - 2))
    a = (math.log(r) - lr[j]) / (lr[j + 1] - lr[j]) if lr[j + 1] > lr[j] else 0.0
    a = min(max(a, 0.0), 1.0)
    k0, k1 = _row(j, Om), _row(j + 1, Om)
    return (1 - a) * k0[0] + a * k1[0], (1 - a) * k0[1] + a * k1[1]


def _F(r):
    """lJ / l of the family's profile (centre velocity 1): 1 for the top-hat, 2r/3 for Bickley's"""
    y = np.linspace(0, 1 + 14 * r, 4000)
    U = (np.tanh((y + 1) / r) - np.tanh((y - 1) / r)) / (2 * math.tanh(1 / r))
    return float(np.trapz(U ** 2, y))


_FR = np.geomspace(0.02, 50, 80)
_FV = np.array([_F(r) for r in _FR])


def state(x, h, V0, nu=NU, xb=None):
    """the jet x metres from the flue: (centre velocity, l, delta, lJ, r). xb: where the sheet has broken
    up (breakdown's), spreading as a turbulent jet from there"""
    l = 0.5 * h
    re = V0 * h / nu
    turb = min(max((re - TURB_RE[0]) / (TURB_RE[1] - TURB_RE[0]), 0.0), 1.0)
    turb = max(turb, NICKS[0])
    d0 = 1.5 * math.sqrt(nu * WINDWAY_LEN * h / V0)
    xt = turb * x
    if xb is not None:
        xt = max(xt, x - xb)
    d = math.sqrt(d0 * d0 + SHEAR_K * nu * x / V0) + TURB_SPREAD * xt
    r0, r = d0 / l, d / l
    f0, f = float(np.interp(r0, _FR, _FV)), float(np.interp(r, _FR, _FV))
    # the momentum flux 2 lJ V^2 kept: the core's speed holds while there is a core (the jet narrowing a
    # little as its edges smear), then falls as the jet widens
    V = V0 * min(1.0, math.sqrt(f0 / f))
    return V, l, d, l * f0 * (V0 / V) ** 2, r


_GROW = {}


def _growth(w1, h, V0, W, n, nu):
    """the fundamental's growth exponent and the shear thickness along the unbroken sheet, remembered"""
    key = (round(float(w1), 6), h, V0, W, n, nu, NICKS[0])
    r = _GROW.get(key)
    if r is None:
        if len(_GROW) > 4000:
            _GROW.clear()
        gro, gs, ds = 0.0, [], []
        for i in range(n):
            V, l, d, lJ, rr = state((i + 0.5) * W / n, h, V0, nu)
            Kr, Ki = K_of(rr, np.atleast_1d(w1 * lJ / V))
            gro += float(Ki[0]) / lJ * W / n
            gs.append(gro)
            ds.append(d)
        r = _GROW[key] = (gs, ds)
    return r


def breakdown(w1, h, V0, W, xi, gain=1.0, n=24, nu=NU):
    """WHERE THE SHEET BREAKS UP (2026-12-06, Ben: the new jets "much brighter ... too much"): the distance
    from the flue at which the fundamental's wave, started from the mouth's acoustic displacement xi and
    grown as on the unbroken sheet, stands BREAK_AT shear thicknesses high -- there it rolls up, and from
    there the jet spreads as a turbulent one. W where it never does (a pipe beginning to speak: its sheet
    whole, thin, the wave's growth all there). Continuous in xi"""
    gs, ds = _growth(w1, h, V0, W, n, nu)
    x0, a0 = 0.0, 0.0
    for i in range(n):
        x = (i + 0.5) * W / n
        a = gain * xi * (math.cosh(min(gs[i], 30.0)) - 1.0) / (BREAK_AT * ds[i])
        if a >= 1.0:
            return x0 + (x - x0) * (1.0 - a0) / (a - a0)
        x0, a0 = x, a
    return W


_NAT = {}


def natural_break(h, V0, W, n=24, nu=NU):
    """WHERE THE SHEET BREAKS UP OF ITSELF: a thin sheet amplifies its short waves enormously (C4's, whole
    to the lip, its 16th harmonic e^15) -- it does not arrive whole. Transition as in a boundary layer's
    e^N rule: where the most amplified wave of any frequency has grown e^TRANS_N from the flue. W where none
    does (a slow thick jet: viscosity has smeared its edges first)"""
    key = (h, V0, W, TRANS_N, n, NICKS[0])
    if key in _NAT:
        return _NAT[key]
    w = 2 * math.pi * np.geomspace(0.25 * V0 / W, 4.0 * V0 / h, 48)
    gro = np.zeros(len(w))
    x0, a0, out = 0.0, 0.0, W
    for i in range(n):
        x = (i + 0.5) * W / n
        V, l, d, lJ, r = state(x, h, V0, nu)
        Kr, Ki = K_of(r, w * lJ / V)
        gro += Ki / lJ * W / n
        a = float(gro.max()) / TRANS_N
        if a >= 1.0:
            out = x0 + (x - x0) * (1.0 - a0) / (a - a0)
            break
        x0, a0 = x, a
    if len(_NAT) > 4000:
        _NAT.clear()
    _NAT[key] = out
    return out


def march(w, h, V0, W, n=24, nu=NU, xb=None):
    """the wave's growth exponent and phase (rad) from the flue to the lip at each angular frequency w, and
    the jet's state at the lip"""
    w = np.atleast_1d(np.asarray(w, float))
    xs = (np.arange(n) + 0.5) * W / n
    gro = np.zeros(len(w))
    ph = np.zeros(len(w))
    for x in xs:
        V, l, d, lJ, r = state(x, h, V0, nu, xb)
        Kr, Ki = K_of(r, w * lJ / V)
        gro += Ki / lJ * W / n
        ph += Kr / lJ * W / n
    return gro, ph * WAVE_SLOW * SLOW[0], state(W, h, V0, nu, xb)


if __name__ == "__main__":
    for f0, h, W, p in ((261.63, 0.88e-3, 14.78e-3, 870.0), (261.63, 2.0e-3, 14.78e-3, 400.0), (8372.0, 0.077e-3, 0.89e-3, 870.0),
                        (8372.0, 0.3e-3, 1.1e-3, 870.0), (8372.0, 0.023e-3, 0.38e-3, 870.0)):
        V0 = math.sqrt(2 * p / 1.2)
        g, ph, st = march(2 * math.pi * f0 * np.arange(1, 9), h, V0, W)
        print("%5.0f Hz h %.3f W %.2f mm Re %5.0f | at the lip V %.1f of %.1f m/s, r %.2f | harmonics 1-8: growth e^ %s | phase %s" % (
            f0, h * 1e3, W * 1e3, V0 * h / NU, st[0], V0, st[4], " ".join("%.1f" % x for x in g), " ".join("%.1f" % x for x in ph)))
