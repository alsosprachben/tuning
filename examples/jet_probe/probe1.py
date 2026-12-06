import sys, math
sys.path[:0]=["examples",".","../jet"]
import numpy as np
import fluepipe_sim as F, slab
G=F.geometry
def jet_law(w,h,uj,W,disp=None):
    mu,u=slab.law(w,h/2,uj)
    return np.exp(np.minimum(mu*W,F.JET_EXP_MAX)), W/u
F.jet_law=jet_law
form, ratio, ising = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
if form.startswith("nolle"):
    F.JET_MODEL="nolle"; F.JET_SIGN = 1.0 if form.endswith("+") else -1.0; F.JET_G=float(sys.argv[4]) if len(sys.argv)>4 else 1.0
def geo(s,f0,toe=True):
    g=G(s,f0,False); V=math.sqrt(2*g["p"]/F.RHO)
    # cut-up from the Ising number at this W/h: I = V sqrt(h) / (f W^1.5), h = W / ratio -> W = V / (f I sqrt(ratio))
    W=V/(f0*ising*math.sqrt(ratio))
    return dict(g,W=W,h=W/ratio)
F.geometry=geo
print("form %s W/h %g Ising %g"%(form,ratio,ising))
for f0 in (65.4,261.6,1046.5,4186,8372):
    g=geo("principal",f0); V=math.sqrt(2*g["p"]/F.RHO)
    mu,u=slab.law(2*math.pi*f0,g["h"]/2,V)
    try:
        r=F.steady("principal",f0); lv="%6.1f dB"%r[2] if F.sounding(r) else "silent"
    except Exception as e: lv="err "+str(e)[:40]
    print("  %5.0f Hz W %6.2f mm h %.3f mm W/B %.2f  transit %.2f rad growth e^%.1f Re %5.0f  %s"%(f0,1e3*g["W"],1e3*g["h"],g["W"]/g["B"],2*math.pi*f0*g["W"]/u,mu*g["W"],V*g["h"]/1.5e-5,lv),flush=True)
