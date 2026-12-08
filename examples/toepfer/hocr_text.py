#!/usr/bin/env python3
"""hOCR page -> its lines as text, in reading order, each line's words placed by their x (columns survive).
    python3 -I hocr_text.py PAGE.hocr [chars_per_1000px]"""
import re, sys, html
s = open(sys.argv[1], encoding="utf-8", errors="replace").read()
k = float(sys.argv[2]) if len(sys.argv) > 2 else 95.0
pw = int(re.search(r'ocr_page"[^>]*bbox 0 0 (\d+)', s).group(1))
lines = []
for m in re.finditer(r'<span class="ocr_line" title="bbox (\d+) (\d+) (\d+) (\d+)[^"]*">(.*?)</span>\s*(?=<span class="ocr_line"|</p>)', s, re.S):
    y = (int(m.group(2)) + int(m.group(4))) / 2
    ws = [(int(w.group(1)), html.unescape(re.sub(r"<[^>]+>", "", w.group(2))))
          for w in re.finditer(r'<span class="ocrx_word" title="bbox (\d+)[^"]*">(.*?)</span>', m.group(5), re.S)]
    lines.append((y, ws))
lines.sort(key=lambda l: l[0])
for y, ws in lines:
    out = ""
    for x, t in sorted(ws):
        col = int(x * k / 1000)
        out = out + " " * max(1, col - len(out)) if out else " " * col
        out += t
    print(out.rstrip())
