"""THE BASS'S TWO STAGES (2026-11-28): each partial's level over 0.1-8 s fitted
as a fast stage and a slow tail (fast dB/s, tail dB/s, tail share, the tail's
waver), medians by band, for VCSL's Steinway (vl3) and ours at v80.

    cd examples && TS_KEYS=22,24,26 python3 grand_hammer/twostage_fit.py [ours]
"""
import sys, os, json
sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.join(os.getcwd(), 'grand_hammer')); sys.path.insert(0, os.path.dirname(os.getcwd()))
import numpy as np, upright_fit as U, tonelib as T, robust_ladder as RL, bass_partials as BP
from scipy.optimize import least_squares
KEYSET = set(int(a) for a in os.environ.get('TS_KEYS', '22,24,26,28,30').split(','))
# (PIANO=upright: VSCO 2's upright at dyn 2 and program 1, its keys a major third apart, TS_KEYS of them)
PIANO = os.environ.get('PIANO', 'grand')
# (PIANO=cp80: Sullivan's CP-80 at its middle layer, program 2 at that layer's velocity)
if PIANO in ('upright', 'cp80'):
    U.REF[0] = PIANO
    _UR = U.recordings(2)
keys = [(str(k), k) for k in sorted(_UR) if k in KEYSET] if PIANO in ('upright', 'cp80') else [(nm, k) for nm, k in [('A#0', 22), ('C1', 24), ('D1', 26), ('E1', 28), ('F#1', 30), ('G#1', 32), ('A#1', 34), ('C2', 36), ('D2', 38), ('E2', 40), ('F#2', 42), ('G#2', 44), ('A#2', 46), ('C3', 48)] if k in KEYSET]
BANDS = ((0, 50), (50, 75), (75, 110), (110, 160), (160, 240), (240, 360), (360, 540), (540, 800), (800, 1200), (1200, 1800), (1800, 2700), (2700, 4000))
def fit2(t, d, floor):
    m = (t >= 0.1) & (t <= 8.0) & (d > floor + 8)
    if m.sum() < 30: return None
    t, d = t[m], d[m]
    d0 = d[:4].max()
    def model(p):
        a, b, s = p        # fast, tail dB/s (amplitude), tail share
        A = (1 - s) * 10 ** (-a * (t - t[0]) / 20) + s * 10 ** (-b * (t - t[0]) / 20)
        return d0 + 20 * np.log10(A + 1e-12)
    best = None
    for a0 in (2, 6, 12):
        for s0 in (0.05, 0.2, 0.5):
            try:
                r = least_squares(lambda p: model(p) - d, [a0, a0 / 5, s0], bounds=([0, -2, 0.001], [80, 40, 0.999]))
            except Exception:
                continue
            if best is None or r.cost < best.cost: best = r
    a, b, s = best.x
    if b > a: a, b, s = b, a, 1 - s
    res = model(best.x) - d
    return a, b, s, float(np.std(res[t >= 3.0])) if (t >= 3.0).sum() > 10 else np.nan
def run(who, render):
    rows = []
    for nm, k in keys:
        if render:
            x, sr = U.render({'upright': 1, 'cp80': 2}.get(PIANO, 0), k, U.vel_for(k, 2) if PIANO == 'cp80' else 80, secs=10.0)
        else:
            x, sr = U.load(_UR[k] if PIANO in ('upright', 'cp80') else os.path.join(U.STEINWAY, 'JHPiano_NoSus_Close_%s_vl3_rr1.wav' % nm))
        _, f0, B = RL.ladder(x, sr, k)
        tr = BP.tracks(x, sr, f0, B)
        floor = np.median([np.median(d[-20:]) for _, (_, _, d) in tr.items()])
        p = {'upright': T.UprightPianoProperties, 'cp80': T.ElectricGrandProperties}.get(PIANO, T.GrandPianoProperties)(
            f0, attack_volume=(80 / 127) ** 2)
        for n, (fn, t, d) in tr.items():
            r = fit2(t, d, floor)
            if r is None: continue
            rows.append(dict(f=fn, n=n, fast=r[0], tail=r[1], share=r[2], waver=r[3], law=2 * p._harmonic_decay(n)))
    print(who)
    print('  band Hz    fast   tail   share  waver   law')
    out = []
    for lo, hi in BANDS:
        s = [r for r in rows if lo <= r['f'] < hi]
        if not s: continue
        md = lambda k: float(np.nanmedian([r[k] for r in s]))
        out.append((np.sqrt(max(lo, 30) * hi), md('fast'), md('tail'), md('share'), md('waver'), md('law')))
        print('  %4d-%-5d %6.2f %6.2f %6.3f %6.2f %6.2f' % (lo, hi, *out[-1][1:]))
    sys.stdout.flush()
    return out
if __name__ == '__main__':
    real = run('real', False)
    if os.environ.get('TS_OUT'):                  # (the take's medians, for a polar_table)
        json.dump(real, open(os.environ['TS_OUT'], 'w'))
    if len(sys.argv) > 1:
        run('ours', True)
