import sys, math
sys.path[:0] = ["examples", "."]
import numpy as np, fluepipe_sim as F
PI = F.PI
for stop in sys.argv[1:]:
    for f0 in (65.41, 261.63, 1046.5):
        r = F.steady(stop, f0, nh=16); g = r[3]["g"]; Q = r[3]["Q"]; fr = r[0]; nh = len(Q)
        B, W, h, a = g["B"], g["W"], g["h"], g["a"]; Sm = B*W; uj = math.sqrt(2*g["p"]/F.RHO); m = np.arange(1, nh+1); w = 2*math.pi*fr*m
        secs_, end = F._sections(g, r[3]["L"]); er = F.end_ratio(secs_, end, m*fr)
        am = math.sqrt(Sm/math.pi)
        Rm = np.real(PI.radiation(w, am))
        # radiated power: the mouth's flow into its radiation resistance, the open end's likewise (its flow er x the mouth's, its piston the bore)
        Pm = 0.5*np.sum(Rm*np.abs(Q)**2)
        Re_ = np.real(PI.radiation(w, a)) if g["end"] != "stopped" else 0*w
        Pe = 0.5*np.sum(Re_*np.abs(Q*er)**2)
        # by the far field instead: monopoles of strength w Q (and er w Q): P = rho w^2 |Q|^2 / (8 pi c)
        Pff = np.sum(F.RHO*w**2*(np.abs(Q)**2 + np.abs(Q*er)**2)/(8*math.pi*343.0))
        Pj = 0.5*F.RHO*uj**3*h*B
        v1 = abs(Q[0])/Sm
        print("%-14s %6.1f Hz: jet power %.3g W (uj %.1f, windway %.2f x %.0f mm), radiated %.3g W (far-field sum %.3g) -> efficiency %.2f %% ; mouth velocity %.1f m/s = %.2f uj; SPL at 1 m ~ %.0f dB" % (
            stop, f0, Pj, uj, 1e3*h, 1e3*B, Pm+Pe, Pff, 100*(Pm+Pe)/Pj, v1, v1/uj, 10*math.log10(max(Pff,1e-30)/(4*math.pi)/1e-12)), flush=True)
