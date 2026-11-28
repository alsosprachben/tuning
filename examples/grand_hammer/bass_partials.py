"""THE BASS, PARTIAL BY PARTIAL (2026-11-28): how uneven a real grand's bass
partials are -- each one's level and decay -- against ours, and whether the
unevenness belongs to the body (the same absolute Hz across keys) or to each
string (not).

    python3 examples/grand_hammer/bass_partials.py [--dyn=2] [--out=DIR]

For each of VCSL's Steinway B bass keys (A#0-C3, every whole tone; the
NoSus close takes, layer vl<dyn+1>) and our grand (program 0) at that key
and layer's velocity: the partial ladder (robust_ladder: f0 and B searched
together), then each partial's level over time from a short-time spectrum
(0.25 s Hann, 25 ms hop; the partial's peak within a fifth of f0 of its
place), and from that track

  L0     its early level, dB re the note's loudest partial (0.05-0.3 s max)
  D1     its prompt decay, dB/s (a line through 0.3-2.5 s: beats average out)
  D2     its late decay, dB/s (3-8 s), where it stays 10 dB over the floor

Then the UNEVENNESS: each key's L0 and D1 against a smooth curve through
them (a cubic in log n for the level, a quadratic in log Hz for the decay)
-- the residuals' spread in dB and dB/s, the real's and ours -- and THE
BODY's SIGN: the residuals of different keys laid on one Hz grid (25 Hz
bins, 50-1500 Hz) and correlated, key against key. A body's modes lift or
damp the same Hz whatever the key (correlated); a string's own losses do
not. Writes DIR/bass_partials.json and prints the summary.
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "examples"))
sys.path.insert(0, os.path.join(HERE, "examples", "grand_hammer"))

import upright_fit as U  # noqa: E402
import robust_ladder as RL  # noqa: E402

KEYS = ["A#0", "C1", "D1", "E1", "F#1", "G#1", "A#1", "C2", "D2", "E2", "F#2", "G#2", "A#2", "C3"]
FMAX = 4000.0


def key_num(nm):
    return (int(nm[-1]) + 1) * 12 + {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[nm[0]] + (1 if "#" in nm else 0)


def tracks(x, sr, f0, B):
    """{n: (fn, t[], dB[])} for the partials under FMAX"""
    t0 = U.onset(x, sr)
    win, hop = int(0.25 * sr), int(0.025 * sr)
    w = np.hanning(win)
    nfft = 1 << 15
    f = np.fft.rfftfreq(nfft, 1.0 / sr)
    frames = range(t0, min(len(x) - win, t0 + int(8.5 * sr)), hop)
    S = np.array([np.abs(np.fft.rfft(x[i:i + win] * w, nfft)) for i in frames])
    t = np.array([(i - t0) / sr for i in frames])
    out = {}
    for n in range(1, 81):
        fn = n * f0 * np.sqrt(1 + B * n * n)
        if fn > FMAX:
            break
        m = (f > fn - 0.2 * f0) & (f < fn + 0.2 * f0)
        out[n] = (fn, t, 20 * np.log10(S[:, m].max(axis=1) + 1e-12))
    return out


def fit(tr):
    """{n: (fn, L0, D1, D2)}: early level, prompt and late decay; the floor
    from the last half second of the whole track's quietest partials"""
    floor = np.median([np.median(d[-20:]) for _, (_, _, d) in tr.items()])
    res = {}
    for n, (fn, t, d) in tr.items():
        L0 = d[(t >= 0.05) & (t <= 0.3)].max()
        a = (t >= 0.3) & (t <= 2.5) & (d > floor + 10)
        D1 = -np.polyfit(t[a], d[a], 1)[0] if a.sum() > 10 else np.nan
        b = (t >= 3.0) & (t <= 8.0) & (d > floor + 10)
        D2 = -np.polyfit(t[b], d[b], 1)[0] if b.sum() > 20 else np.nan
        res[n] = (fn, L0, D1, D2)
    top = max(v[1] for v in res.values())
    return {n: (fn, L0 - top, D1, D2) for n, (fn, L0, D1, D2) in res.items()}


def resid(fs, ys, x_of, deg):
    ok = np.isfinite(ys)
    if ok.sum() < deg + 3:
        return np.full_like(ys, np.nan)
    p = np.polyfit(x_of(fs[ok]), ys[ok], deg)
    r = np.full_like(ys, np.nan)
    r[ok] = ys[ok] - np.polyval(p, x_of(fs[ok]))
    return r


def body_corr(rows):
    """mean correlation, key against key, of residuals on a common Hz grid (25 Hz bins, 50-1500 Hz)"""
    edges = np.arange(50, 1525, 25)
    grids = []
    for fs, r in rows:
        g = np.full(len(edges) - 1, np.nan)
        for i in range(len(edges) - 1):
            m = (fs >= edges[i]) & (fs < edges[i + 1]) & np.isfinite(r)
            if m.any():
                g[i] = r[m].mean()
        grids.append(g)
    cs = []
    for i in range(len(grids)):
        for j in range(i + 1, len(grids)):
            m = np.isfinite(grids[i]) & np.isfinite(grids[j])
            if m.sum() >= 6:
                cs.append(np.corrcoef(grids[i][m], grids[j][m])[0, 1])
    return (float(np.mean(cs)) if cs else float("nan")), len(cs)


def main(argv):
    opt = dict(a[2:].split("=", 1) for a in argv[1:] if a.startswith("--") and "=" in a)
    dyn = int(opt.get("dyn", 2))
    out = opt.get("out", ".")
    vel = U.VEL[dyn]
    data = {}
    for nm in KEYS:
        key = key_num(nm)
        p = os.path.join(U.STEINWAY, "JHPiano_NoSus_Close_%s_vl%d_rr1.wav" % (nm, dyn + 1))
        xr, sr = U.load(p)
        xo, so = U.render(0, key, vel, secs=10.0)
        row = {}
        for who, x, s in (("real", xr, sr), ("ours", xo, so)):
            _, f0, B = RL.ladder(x, s, key)
            row[who] = dict(f0=f0, B=B, p={int(n): v for n, v in fit(tracks(x, s, f0, B)).items()})
        data[nm] = row
        print("%-4s real f0 %.2f B %.2e (%d partials)   ours f0 %.2f B %.2e (%d)"
              % (nm, row["real"]["f0"], row["real"]["B"], len(row["real"]["p"]), row["ours"]["f0"], row["ours"]["B"],
                 len(row["ours"]["p"])))
        sys.stdout.flush()
    summary = {}
    for who in ("real", "ours"):
        lv, dv, lrows, drows, dmed, d2med = [], [], [], [], [], []
        for nm in KEYS:
            P = data[nm][who]["p"]
            ns = sorted(P)
            fs = np.array([P[n][0] for n in ns])
            L0 = np.array([P[n][1] for n in ns])
            D1 = np.array([P[n][2] for n in ns])
            D2 = np.array([P[n][3] for n in ns])
            rl = resid(np.array(ns, float), L0, np.log, 3)
            rd = resid(fs, D1, np.log, 2)
            lv.append(np.nanstd(rl))
            dv.append(np.nanstd(rd))
            lrows.append((fs, rl))
            drows.append((fs, rd))
            dmed.append(np.nanmedian(D1))
            d2med.append(np.nanmedian(D2))
        lc = body_corr(lrows)
        dc = body_corr(drows)
        summary[who] = dict(level_spread_db=float(np.nanmedian(lv)), decay_spread_dbps=float(np.nanmedian(dv)),
                            level_body_corr=lc[0], decay_body_corr=dc[0], pairs=lc[1],
                            prompt_dbps=float(np.nanmedian(dmed)), late_dbps=float(np.nanmedian(d2med)),
                            per_key=dict(zip(KEYS, [dict(level_spread=float(a), decay_spread=float(b), prompt=float(c), late=float(e))
                                                    for a, b, c, e in zip(lv, dv, dmed, d2med)])))
    print()
    print("%-34s %10s %10s" % ("", "real", "ours"))
    for k, lab in (("level_spread_db", "partial levels off a smooth curve, dB"),
                   ("decay_spread_dbps", "prompt decays off a smooth curve, dB/s"),
                   ("level_body_corr", "level unevenness shared by Hz (r)"),
                   ("decay_body_corr", "decay unevenness shared by Hz (r)"),
                   ("prompt_dbps", "median prompt decay, dB/s"),
                   ("late_dbps", "median late decay, dB/s")):
        print("%-40s %8.2f %8.2f" % (lab, summary["real"][k], summary["ours"][k]))
    print()
    print("per key: level spread dB (real/ours), decay spread dB/s (real/ours), prompt dB/s (real/ours)")
    for nm in KEYS:
        r, o = summary["real"]["per_key"][nm], summary["ours"]["per_key"][nm]
        print("  %-4s %5.1f / %-5.1f  %5.2f / %-5.2f  %5.2f / %-5.2f" % (nm, r["level_spread"], o["level_spread"],
                                                                      r["decay_spread"], o["decay_spread"], r["prompt"], o["prompt"]))
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "bass_partials.json"), "w") as fh:
        json.dump(dict(data={k: {w: dict(f0=v[w]["f0"], B=v[w]["B"], p={str(n): list(map(float, t)) for n, t in v[w]["p"].items()})
                                 for w in v} for k, v in data.items()}, summary=summary), fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
