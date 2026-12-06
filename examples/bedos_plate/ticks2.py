"""ticks in a slanted ruler: python3 -I ticks2.py IMG x0 x1 ya yb slope [thresh] -- the band ya..yb at x0, its rows y + slope (x - x0)"""
import sys
import numpy as np
from PIL import Image
im = np.asarray(Image.open(sys.argv[1]).convert("L"), float)
x0, x1, ya, yb = (int(v) for v in sys.argv[2:6])
sl = float(sys.argv[6]); th = float(sys.argv[7]) if len(sys.argv) > 7 else 0.8
bg = np.median(im[ya:yb, x0:x1])
dark = np.array([(im[int(round(ya + sl * (x - x0))):int(round(yb + sl * (x - x0))), x] < bg - 35).mean() for x in range(x0, x1)])
xs, i = [], 0
while i < len(dark):
    if dark[i] >= th:
        j = i
        while j < len(dark) and dark[j] >= th * 0.6:
            j += 1
        w = dark[i:j]; xs.append(x0 + i + float((w * np.arange(len(w))).sum() / w.sum())); i = j
    else:
        i += 1
print(len(xs), "ticks:", " ".join("%.1f" % x for x in xs))
