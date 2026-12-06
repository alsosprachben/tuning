import numpy as np
bot = [241.0,257.0,271.0,285.0,301.0,319.5,337.5,357.4,379.0,401.5,424.5,450.0,477.0,506.5,537.0,567.0,601.5,639.0,679.0,717.4,762.5,806.0,850.0,903.0,957.0,1015.9,1074.0,1131.5,1207.0,1276.5,1350.0,1408.5,1494.5,1583.5,1672.5,1781.0,1887.0,1992.5]
mid = [1851.5,1724.5,1582.0,1429.5,1301.5,1130.0,940.5,763.0,571.0,337.0,104.5]
top = [349.5,599.0]
L = [x-119 for x in bot] + [1873.5+1992.5-x for x in mid] + [1873.5+1888+x-104.5 for x in top]
L = np.array(L); n = np.arange(len(L))
from scipy.optimize import least_squares
f = lambda p: p[0]*2**(n*p[2]/12) - p[1] - L
s = least_squares(f, [150, 30, 1.0]).x
print(len(L), "A %.1f c %.1f px, octave stretch %.3f" % tuple(s))
print("resid px:", " ".join("%+.0f" % v for v in -f(s)))
SC = 0.338
print("mm:", " ".join("%.0f" % (v*SC) for v in L[::-1]))
