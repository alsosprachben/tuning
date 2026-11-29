"""(2026-11-28, second pass: weighted by the louder of ours and the take,
under the fundamental left out; the phantoms from the string and the
measured stiffness in place.)

THE GRAND'S FELT REFITTED ON A STIFF STRING (2026-11-28; from
grand_bright_fit.py). The hammer now meets the string's modes at their
stretched frequencies and reads each partial's share there
(hammer_stiff_string); the felt was fitted to the ideal string, each share
at h f0, on E1-C6 only -- so the deep bass came out 13-33 dB short at
50-200 Hz, 5-17 dB dark at 400-1600 Hz and bright on top at A#0. Refitted
over A#0-C7 (14 of VCSL's Steinway keys), half octaves from 50 Hz, with the
board's low radiation cut (board_low_hz, board_low_order) beside the felt.

The grand's felt refitted for brightness without jumps in its touch.

Ben (2026-11-21), on the grand after the worn layer was hardened: "very quiet
to the touch, and then suddenly get very loud" -- the layer engaged like a
wall (E4 +9 dB in one velocity step). Taken out, the touch was even but the
grand was 7-13 dB short above 1 kHz, E2-C4, against both VCSL's Steinway B
and GU ("the grand could definitely be brighter").

Fitted on renders: each note's band levels (half octaves, 100 Hz - 11 kHz,
dB re the note's own energy, its first 0.4 s), ours less the Steinway's, at
three dynamics (v40/80/120), weighted where the take has energy; plus a
penalty on any kink in the K loudness by velocity (32..120 by 8) at the keys
where the jumps were heard.

    python3 examples/grand_hammer/grand_bright_fit.py [maxfev] [--resume]
"""
import sys, os, json, time
import numpy as np
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "examples"))
os.environ.setdefault("TUNING_REFLECT", "0")
os.environ.setdefault("TUNING_MASTER_DB", "-14")

# (PIANO=upright: UprightPianoProperties on program 1 against VSCO 2's upright, its keys a major third apart)
PIANO = os.environ.get("PIANO", "grand")
# (PIANO=cp80: ElectricGrandProperties on program 2 against Greg Sullivan's CP-80, every key it has, each
#  layer at its own velocity -- upright_fit.vel_for -- and a key missing a layer left out of it)
KEYS = ((21, 25, 29, 33, 37, 41, 45, 49, 53, 57, 61, 65, 69, 73, 77, 81, 85, 89, 93) if PIANO == "upright"
        else tuple(sorted(__import__("upright_fit")._cp80_map())) if PIANO == "cp80" else (22, 26, 30, 36, 40, 46, 52, 58, 64, 70, 76, 84, 90, 96))
PROGRAM = {"upright": 1, "cp80": 2}.get(PIANO, 0)


def _cls():
    import tonelib as T
    return {"upright": T.UprightPianoProperties, "cp80": T.ElectricGrandProperties}.get(PIANO, T.GrandPianoProperties)
DYNS = {1: 40, 2: 80, 3: 120}
CURVE_KEYS = (52, 64, 66, 68, 72)
CURVE_VELS = tuple(range(32, 121, 8))
# (FIT_EDGE_LO=20: the half octaves from 20 Hz -- from 50 the bottom three
#  keys' fundamentals (A#0 29, D1 37, F#1 46 Hz) were never in the fit, and it
#  made the board's low cut gentle, taking 15-20 dB off their strongest
#  partials at 70-90 Hz; 2026-11-28)
_EDGE_LO = float(os.environ.get("FIT_EDGE_LO", "50"))
EDGES = _EDGE_LO * 2.0 ** (np.arange(0, 1 + int(round(2 * np.log2(9100.0 / _EDGE_LO)))) / 2.0)   # .. 9.1 kHz
WIN = 0.4

# (attribute, low, high): the felt, its memory, its blow, the worn layer
PARAMS = [("hammer_u10_mm", 0.1, 3.0), ("hammer_logk_slope", 0.2, 1.6),
          ("hammer_p_lo", 1.8, 4.5), ("hammer_p_hi", 2.2, 5.0),
          ("hammer_speed_lo", 0.3, 1.5), ("tonal_dampening", 0.1, 1.5),
          ("hammer_alpha", 0.05, 0.95), ("strike_depth", 0.5, 1.0),
          ("hammer_core_mm", 0.0, 3.0), ("hammer_core_logk", 14.0, 18.5),
          ("hammer_logk_curve", -0.1, 0.2), ("lid_db", 0.0, 9.0),
          ("board_low_hz", 15.0, 250.0), ("board_low_order", 0.5, 8.0), ("board_floor_hz", 20.0, 90.0), ("board_floor_order", 1.0, 12.0),
          # (the worn layer's depth away from its centre too: held at 1 mm,
          # it sat 0.22 mm under C4's felt and every blow, the softest too,
          # met it -- the brightness flat with velocity, 2026-11-28)
          ("hammer_core_edge_mm", 0.0, 6.0)]
if PIANO == "cp80":
    # (an electric grand: no board to radiate through (its low cut off), no lid, and the leather hammer it
    #  was fitted with has no worn layer -- those left as they are)
    PARAMS = [q for q in PARAMS if q[0] not in ("board_low_hz", "board_low_order", "board_floor_hz", "board_floor_order", "lid_db", "hammer_core_mm",
                                               "hammer_core_logk", "hammer_core_edge_mm")]
    # (...and leather's exponent is low: 1.3-1.9 at its fit, under the felts' range)
    PARAMS = [("hammer_p_lo", 1.0, 4.5) if q[0] == "hammer_p_lo" else ("hammer_p_hi", 1.2, 5.0) if q[0] == "hammer_p_hi"
              else q for q in PARAMS]
    # (...and its hammer near rigid -- 0.005 mm under 10 N at its fit: the squeeze in log10 mm, so the fit
    #  can keep it so or soften it by decades)
    PARAMS = [("hammer_log_u10", -3.0, 0.5) if q[0] == "hammer_u10_mm" else q for q in PARAMS]
# (FIT_ONLY=a,b: only those settings fitted, the rest held as the class has them)
if os.environ.get("FIT_ONLY"):
    PARAMS = [q for q in PARAMS if q[0] in os.environ["FIT_ONLY"].split(",")]
LOG = os.environ.get("FIT_LOG", os.path.join(HERE, "grand_stiff_fit.log"))


def bands(x, sr):
    x = np.asarray(x, np.float64)
    i = int(np.argmax(np.abs(x) > np.abs(x).max() * 0.05))
    s = x[i:i + int(WIN * sr)]
    P = np.abs(np.fft.rfft(s * np.hanning(len(s)))) ** 2
    f = np.fft.rfftfreq(len(s), 1.0 / sr)
    tot = P[(f > 25) & (f < 16000)].sum() + 1e-30
    return np.array([10 * np.log10(P[(f >= a) & (f < b)].sum() / tot + 1e-6)
                     for a, b in zip(EDGES[:-1], EDGES[1:])])


def _setup(vals):
    """the settings onto the class -- the felt by its squeeze: hammer_u10_mm,
    how far A4's felt gives under 10 N, sets hammer_logk with A4's exponent,
    so the stiffness and the exponent no longer trade against each other"""
    import tonelib as T
    G = _cls()
    d = dict(zip([n for n, _, _ in PARAMS], [float(v) for v in vals]))
    if "hammer_log_u10" in d:
        d["hammer_u10_mm"] = 10.0 ** d.pop("hammer_log_u10")
    for n, v in d.items():
        if n != "hammer_u10_mm":
            setattr(G, n, v)
    if "hammer_u10_mm" in d:
        u = np.log(440.0 / 27.5) / np.log(4186.0 / 27.5)
        pa = G.hammer_p_lo + (G.hammer_p_hi - G.hammer_p_lo) * u
        G.hammer_logk = float(np.log10(10.0) - pa * np.log10(d["hammer_u10_mm"] * 1e-3))


def _job(args):
    vals, kind, key, vel = args
    _setup(vals)
    import upright_fit as U
    import sfx_levels as S
    x, sr = U.render(PROGRAM, key, vel, WIN + 0.1 if kind == "b" else 1.2)
    if kind == "b":
        return bands(x, sr)
    return S.levels([x], sr)[1]


def targets():
    """{(key, dyn): the take's bands}, and VEL[(key, dyn)] the velocity ours plays it at"""
    import upright_fit as U
    U.REF[0] = {"upright": "upright", "cp80": "cp80"}.get(PIANO, "steinway")
    out = {}
    for d in DYNS:
        R = U.recordings(d)
        for k in KEYS:
            if k not in R:
                continue
            x, sr = U.load(R[k])
            out[(k, d)] = bands(x, sr)
            VEL[(k, d)] = U.vel_for(k, d) if PIANO == "cp80" else DYNS[d]
    return out


VEL = {}


def score(vals, pool, tgt, detail=False):
    pairs = sorted(tgt)
    jobs = [(vals, "b", k, VEL[(k, d)]) for k, d in pairs]
    jobs += [(vals, "c", k, v) for k in CURVE_KEYS for v in CURVE_VELS]
    res = pool.map(_job, jobs)
    nb = len(pairs)
    spec = 0.0
    per = {}
    for (_, _, k, v), b, d in zip(jobs[:nb], res[:nb], [d for _, d in pairs]):
        t = tgt[(k, d)]
        # (weighted by the LOUDER of the two -- ours bright where the take is
        # quiet counts, which weighting by the take let pass: the soft notes
        # 15-39 dB bright over 1 kHz -- and only bands a partial reaches:
        # under the fundamental is the action's thump and the room)
        w = np.clip((np.maximum(t, b) + 40.0) / 20.0, 0.0, 1.0)
        w = w * (EDGES[1:] > 0.85 * 440.0 * 2.0 ** ((k - 69) / 12.0))
        e = (b - t) * w
        spec += float(np.sum(e ** 2) / max(np.count_nonzero(w), 1))
        hi = EDGES[:-1] >= 1000
        per[(k, d)] = float(10 * np.log10(np.sum(10 ** (b[hi] / 10)))
                            - 10 * np.log10(np.sum(10 ** (t[hi] / 10))))
    spec /= nb
    kinks = 0.0
    curves = {}
    L = res[nb:]
    for j, k in enumerate(CURVE_KEYS):
        c = np.array(L[j * len(CURVE_VELS):(j + 1) * len(CURVE_VELS)])
        curves[k] = c
        d2 = c[2:] - 2 * c[1:-1] + c[:-2]
        kinks += float(np.sum(np.maximum(np.abs(d2) - 0.7, 0.0) ** 2))
    total = spec + 4.0 * kinks
    if detail:
        return total, spec, kinks, per, curves
    return total, spec, kinks


def residuals(vals, pool, tgt):
    """every band's weighted error, ours less the take's (score's), as one vector"""
    pairs = sorted(tgt)
    jobs = [(vals, "b", k, VEL[(k, d)]) for k, d in pairs]
    res = pool.map(_job, jobs)
    out = []
    for (_, _, k, v), b, d in zip(jobs, res, [d for _, d in pairs]):
        t = tgt[(k, d)]
        w = np.clip((np.maximum(t, b) + 40.0) / 20.0, 0.0, 1.0)
        w = w * (EDGES[1:] > 0.85 * 440.0 * 2.0 ** ((k - 69) / 12.0))
        out.append((b - t) * w)
    return np.concatenate(out)


def u10_of(G):
    """A4's felt squeeze under 10 N (mm), from the class's K and exponent"""
    u = np.log(440.0 / 27.5) / np.log(4186.0 / 27.5)
    pa = G.hammer_p_lo + (G.hammer_p_hi - G.hammer_p_lo) * u
    return float(10.0 ** ((np.log10(10.0) - G.hammer_logk) / pa) * 1e3)


def main_lsq(argv):
    """least squares on the band errors (scipy trf, every setting at once,
    the Jacobian by finite steps); the touch curve's kinks checked at the end"""
    from scipy.optimize import least_squares
    import tonelib as T
    G = _cls()
    # (FIT_START={json}: settings put on the class before the fit starts from it)
    for n, v in json.loads(os.environ.get("FIT_START", "{}")).items():
        setattr(G, n, v)
    x0 = np.array([u10_of(G) if n == "hammer_u10_mm" else np.log10(u10_of(G)) if n == "hammer_log_u10"
                   else (getattr(G, n) if getattr(G, n) is not None else 1.0) for n, _, _ in PARAMS], float)
    if "--resume" in argv and os.path.exists(LOG):
        rows = [json.loads(l) for l in open(LOG) if l.startswith("{")]
        if rows:
            x0 = np.array(min(rows, key=lambda r: r["total"])["vals"], float)
    lo = np.array([p[1] for p in PARAMS]); hi = np.array([p[2] for p in PARAMS])
    tgt = targets()
    nev = [0]
    with Pool(int(os.environ.get("WORKERS", "6"))) as pool:
        def f(z):
            vals = lo + (hi - lo) * z
            r = residuals(vals, pool, tgt)
            nev[0] += 1
            tot = float(np.sum(r * r))
            with open(LOG, "a") as fh:
                fh.write(json.dumps({"total": tot, "rms": float(np.sqrt(np.mean(r[r != 0] ** 2))),
                                     "vals": [float(v) for v in vals]}) + "\n")
            print("eval %d rms %.3f dB" % (nev[0], np.sqrt(np.mean(r[r != 0] ** 2))), flush=True)
            return r
        z0 = (np.clip(x0, lo, hi) - lo) / (hi - lo)
        sol = least_squares(f, np.clip(z0, 1e-3, 1 - 1e-3), bounds=(0.0, 1.0), method="trf", diff_step=0.03,
                            x_scale=1.0, max_nfev=int(next((a for a in argv[1:] if a.isdigit()), 12)))
        vals = lo + (hi - lo) * sol.x
        tot, sp, kk, per, curves = score(vals, pool, tgt, detail=True)
    print("FINAL spectrum %.3f kinks %.3f" % (sp, kk))
    print("above 1 kHz, ours less Steinway (v40/v80/v120):")
    for k in KEYS:
        print("  key %d: %s" % (k, " ".join(("%+5.1f" % per[(k, d)]) if (k, d) in per else "   . " for d in DYNS)))
    _setup(vals)
    out = {n: float(v) for (n, _, _), v in zip(PARAMS, vals) if n not in ("hammer_u10_mm", "hammer_log_u10")}
    out["hammer_logk"] = float(G.hammer_logk)
    print("VALS " + json.dumps(out))


def main(argv):
    maxfev = int(next((a for a in argv[1:] if a.isdigit()), 300))
    import tonelib as T
    G = _cls()
    x0 = np.array([getattr(G, n) if getattr(G, n) is not None else 1.0 for n, _, _ in PARAMS], float)
    if "--resume" in argv and os.path.exists(LOG):
        rows = [json.loads(l) for l in open(LOG) if l.startswith("{")]
        if rows:
            x0 = np.array(min(rows, key=lambda r: r["total"])["vals"], float)
    lo = np.array([p[1] for p in PARAMS]); hi = np.array([p[2] for p in PARAMS])
    tgt = targets()
    best = [np.inf, x0]
    with Pool(int(os.environ.get("WORKERS", "6"))) as pool:
        def f(z):
            vals = lo + (hi - lo) * np.clip(z, 0.0, 1.0)
            t0 = time.time()
            tot, sp, kk = score(vals, pool, tgt)
            pen = 100.0 * float(np.sum(np.maximum(np.abs(z - 0.5) - 0.5, 0.0) ** 2))
            with open(LOG, "a") as fh:
                fh.write(json.dumps({"total": tot + pen, "spec": sp, "kinks": kk,
                                     "vals": [float(v) for v in vals], "s": round(time.time() - t0, 1)}) + "\n")
            if tot + pen < best[0]:
                best[0], best[1] = tot + pen, vals
                print("best %.3f (spectrum %.3f, kinks %.3f): %s" % (
                    tot + pen, sp, kk, " ".join("%s=%.4g" % (n, v) for (n, _, _), v in zip(PARAMS, vals))), flush=True)
            return tot + pen
        from scipy.optimize import minimize
        z0 = (np.clip(x0, lo, hi) - lo) / (hi - lo)
        minimize(f, z0, method="Powell", options={"maxfev": maxfev, "xtol": 1e-3, "ftol": 1e-4})
        tot, sp, kk, per, curves = score(best[1], pool, tgt, detail=True)
    print("FINAL %.3f spectrum %.3f kinks %.3f" % (tot, sp, kk))
    print("above 1 kHz, ours less Steinway (v40/v80/v120):")
    for k in KEYS:
        print("  key %d: %s" % (k, " ".join(("%+5.1f" % per[(k, d)]) if (k, d) in per else "   . " for d in DYNS)))
    for k, c in curves.items():
        print("  curve %d steps: %s" % (k, " ".join("%+.1f" % v for v in np.diff(c))))
    print("VALS " + json.dumps({n: float(v) for (n, _, _), v in zip(PARAMS, best[1])}))


if __name__ == "__main__" and "--lsq" in sys.argv:
    main_lsq(sys.argv)
    sys.exit(0)
if __name__ == "__main__":
    main(sys.argv)
