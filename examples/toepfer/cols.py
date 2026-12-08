#!/usr/bin/env python3
"""hOCR page of a number table -> its columns: every number token (digits,comma,digits) with its x and y,
grouped into columns by x gaps, each column listed top to bottom.
    python3 -I cols.py PAGE.hocr [min_gap_px]"""
import re, sys, html
s = open(sys.argv[1], encoding="utf-8", errors="replace").read()
gap = int(sys.argv[2]) if len(sys.argv) > 2 else 60
toks = []
for w in re.finditer(r'<span class="ocrx_word" title="bbox (\d+) (\d+) (\d+) (\d+)[^"]*">(.*?)</span>', s, re.S):
    t = html.unescape(re.sub(r"<[^>]+>", "", w.group(5))).strip()
    if re.fullmatch(r"\d+[,.]\d+", t):
        toks.append(((int(w.group(1)) + int(w.group(3))) / 2, (int(w.group(2)) + int(w.group(4))) / 2, t.replace(",", ".")))
toks.sort()
cols, cur = [], []
for t in toks:
    if cur and t[0] - cur[-1][0] > gap:
        cols.append(cur); cur = []
    cur.append(t)
if cur: cols.append(cur)
for c in cols:
    c.sort(key=lambda t: t[1])
    print("x~%d n=%d: %s" % (sum(t[0] for t in c) / len(c), len(c), " ".join(t[2] for t in c)))
