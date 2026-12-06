"""dark vertical ticks in a band of a plate scan: python3 -I ticks.py IMG x0 x1 y0 y1 [thresh]"""
import sys
import numpy as np
from PIL import Image
im = np.asarray(Image.open(sys.argv[1]).convert("L"), float)
x0, x1, y0, y1 = (int(v) for v in sys.argv[2:6])
th = float(sys.argv[6]) if len(sys.argv) > 6 else 0.8
band = im[y0:y1, x0:x1]
bg = np.median(band)
dark = (band < bg - 35).mean(axis=0)          # share of the band's height that is dark, per column
xs = []
i = 0
while i < len(dark):
    if dark[i] >= th:
        j = i
        while j < len(dark) and dark[j] >= th * 0.6:
            j += 1
        w = dark[i:j]
        xs.append(x0 + i + float((w * np.arange(len(w))).sum() / w.sum()))
        i = j
    else:
        i += 1
print(len(xs), "ticks:", " ".join("%.1f" % x for x in xs))
