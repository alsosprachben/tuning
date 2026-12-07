import sys, math
sys.path[:0] = ["examples", "."]
import numpy as np, fluepipe_sim as F
PI = F.PI
db = lambda x: " ".join("%5.0f" % v for v in 20*np.log10(np.abs(x[:6])/abs(x[0]) + 1e-30))
for stop in sys.argv[1:]:
    f0 = 261.63
    r = F.steady(stop, f0, nh=16, npts=512); g = r[3]["g"]; Q = r[3]["Q"]; fr = r[0]; nh = len(Q)
    B, W, h = g["B"], g["W"], g["h"]; Sm = B*W; uj = math.sqrt(2*g["p"]/F.RHO); w = 2*math.pi*fr; m = np.arange(1, nh+1)
    b = 0.4*h + F.JET_SPREAD*W; y0 = g["s"].get("offset", 0.1)*h
    v = Q/Sm; xb = F.jet_break(v[0], w, h, uj, W)
    eh = F.jet_eta(v, m, w, h, uj, W, xb)
    def synth(H, n=512):
        sp = np.zeros(n//2+1, complex); sp[1:nh+1] = H*n/2; return np.fft.irfft(sp, n)
    harm = lambda xt: np.fft.rfft(xt)[1:nh+1]*2/len(xt)
    qin = harm(F.lip_flow(synth(eh), y0, B, b, uj, h, W, xb))
    dd = 4/math.pi*math.sqrt(2*h*W); kdrv = F.RHO*dd/Sm; kv = 0.5*F.RHO/(F.ALPHA_VC*Sm)**2
    qt = synth(Q); loss = harm(kv*qt*np.abs(qt)); drive = 1j*m*w*kdrv*qin
    secs_, end = F._sections(g, r[3]["L"]); am = math.sqrt(Sm/math.pi); fm = m*fr
    Y = 1.0/(PI.input_impedance(fm, secs_, end) + PI.radiation(2*math.pi*fm, am) + 1j*2*math.pi*fm*F.RHO*F.LIP_THICK_M/Sm)
    print(stop, "at %.0f Hz, harmonics 1-6, dB re the fundamental's" % fr)
    print("  jet's deflection at the lip   ", db(eh))
    print("  jet's flow into the pipe      ", db(qin))
    print("  drive pressure (x harmonic no)", db(drive))
    print("  vortex loss pressure          ", db(loss), "  (re drive h1: %.0f dB)" % (20*np.log10(abs(loss[0])/abs(drive[0]))))
    print("  drive less loss               ", db(drive - loss))
    print("  pipe's admittance             ", db(Y))
    print("  mouth flow Q                  ", db(Q))
    print("  radiated (x harmonic no)      ", " ".join("%5.0f" % x for x in r[1][:6]))
