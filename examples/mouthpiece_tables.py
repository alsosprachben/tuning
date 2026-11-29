#!/usr/bin/env python3
"""THE MOUTHPIECES' DIMENSIONS, from the makers' published spec tables.

    python3 examples/mouthpiece_tables.py CACHE_DIR [--print]

Mouthpiece Express hosts the makers' own spec sheets
(https://mouthpieceexpress.com/blogs/specs). Marcinkiewicz's give every
family's sizes in numbers -- inside cup diameter, cup depth, the drill
venturi (the throat), the length -- with each row compared to the big
maker's size it plays like ("Comparison by cup depth only"); the others
give a cup diameter and the depth as a word. This fetches the pages (once,
into CACHE_DIR), reads their tables, and prints brass_sizes.MOUTHPIECES'
rows: (cup mm, depth mm, throat mm, length mm, the maker's comparison),
by family, as the page has them.

Facts only -- dimensions -- and the comparison kept as the source's words
(a description, never our label: licences.md L13). One known slip on the
pages: Marcinkiewicz's trumpet 6/10-1/2C prints "0.453 in. (11.97 mm)";
the millimetres fit the run of sizes (12.07, 11.97, 11.51), so the mm are
read, as they are everywhere here.
"""
import html.parser
import os
import re
import sys
import time
import urllib.request

BASE = "https://mouthpieceexpress.com/blogs/specs/"
PAGES = {   # family: (page, the shape its cups are)
    'trumpet': ('marcinkiewicz-trumpet-mouthpiece-specs', 'bowl'),
    'flugelhorn': ('marcinkiewicz-flugelhorn-mouthpiece-specs', 'v'),
    'tenor_trombone': ('marcinkiewicz-tenor-trombone-mouthpiece-specs', 'bowl'),
    'bass_trombone': ('marcinkiewicz-bass-trombone-mouthpiece-specs', 'bowl'),
    'horn': ('marcinkiewicz-horn-mouthpiece-specs', 'v'),
    'tuba': ('marcinkiewicz-tuba-mouthpiece-specs', 'bowl'),
}


class Tables(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables, self.row, self.cell, self.depth = [], None, None, 0

    def handle_starttag(self, t, a):
        if t == 'table':
            self.tables.append([])
            self.depth += 1
        elif t == 'tr' and self.depth:
            self.row = []
        elif t in ('td', 'th') and self.row is not None:
            self.cell = []

    def handle_endtag(self, t):
        if t == 'table':
            self.depth -= 1
        elif t in ('td', 'th') and self.cell is not None:
            self.row.append(' '.join(''.join(self.cell).split()))
            self.cell = None
        elif t == 'tr' and self.row is not None:
            if any(self.row):
                self.tables[-1].append(self.row)
            self.row = None

    def handle_data(self, d):
        if self.cell is not None:
            self.cell.append(d)


def fetch(cache, page):
    path = os.path.join(cache, page + '.html')
    if not os.path.exists(path):
        req = urllib.request.Request(BASE + page, headers={'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64)'})
        with urllib.request.urlopen(req, timeout=30) as r:
            open(path, 'wb').write(r.read())
        time.sleep(1.0)
    return open(path, encoding='utf-8', errors='replace').read()


def mm(cell):
    m = re.findall(r'(\d+\.\d+)\s*mm', cell)
    return float(m[-1]) if m else None


def rows(text):
    """every row with a cup, a depth and a venturi in mm: (model, cup, depth, throat, length, comparison)"""
    p = Tables()
    p.feed(text)
    out = []
    for t in p.tables:
        hdr = None
        for r in t:
            if any('depth' in c.lower() for c in r):
                hdr = [c.lower() for c in r]
                continue
            if hdr is None or len(r) < 4:
                continue

            def col(key):
                for i, c in enumerate(hdr):
                    if key in c and i < len(r):
                        return r[i]
                return ''
            cup, dep, thr, ln = mm(col('inside')), mm(col('depth')), mm(col('venturi')), mm(col('length'))
            # (a row whose venturi cell is missing reads the depth there, a throat of 29 mm;
            # a length under 50 mm is the depth again: kept out, and the length dropped)
            if cup and dep and thr and thr < 15.0:
                ln = ln if ln and ln > 50.0 else None
                model = r[1] if 'designer' in hdr[0] and len(r) > 1 else r[0]
                out.append((model, cup, dep, thr, ln, col('compar')))
    return out


def main(argv):
    cache = argv[1]
    os.makedirs(cache, exist_ok=True)
    print("MOUTHPIECES_SOURCE = {")
    for fam, (page, shape) in PAGES.items():
        print("    %r: (%r, %r)," % (fam, BASE + page, shape))
    print("}")
    print("MOUTHPIECES_MEASURED = {   # (model, cup mm, depth mm, throat mm, length mm, the source's comparison)")
    for fam, (page, shape) in PAGES.items():
        seen = set()
        print("    %r: (" % fam)
        for model, cup, dep, thr, ln, cmp_ in rows(fetch(cache, page)):
            key = (cup, dep, thr)
            if key in seen or model.upper().startswith('CH ') or model.upper().startswith('C.H.'):
                continue            # (the same cup again, or the heavy "CH" bodies of a size)
            seen.add(key)
            print("        (%r, %.2f, %.2f, %.2f, %s, %r)," % (model, cup, dep, thr, "%.2f" % ln if ln else None, cmp_))
        print("    ),")
    print("}")


if __name__ == '__main__':
    main(sys.argv)
