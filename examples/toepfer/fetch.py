#!/usr/bin/env python3
"""Fetch pages of Töpfer's Lehrbuch der Orgelbaukunst, Theil 2 (Weimar 1855) from the Bayerische
Staatsbibliothek's scan (bsb10599618): each image's text layer (hOCR) and, with --image, the page.

    python3 examples/toepfer/fetch.py OUTDIR 205 206 207 [--image]

OUTDIR is a directory of its own, outside the repository: what is fetched is untrusted, read only
by hocr_text.py and cols.py (python3 -I), never run. Printed page + 34 = image number in the first
Abtheilung, + 52 from p. 468. The library marks its scans NoC-NC (no copyright, non-commercial use):
nothing fetched is committed or shipped -- only the figures read from the pages, which are the book's.
"""
import os
import subprocess
import sys

BOOK = "bsb10599618"


def main(out, images, want_image):
    os.makedirs(out, exist_ok=True)
    for i in images:
        jobs = [("ocr%d.raw" % i, "https://api.digitale-sammlungen.de/ocr/%s/%d" % (BOOK, i))]
        if want_image:
            jobs.append(("p%d.jpg" % i, "https://api.digitale-sammlungen.de/iiif/image/v2/%s_%05d/full/full/0/default.jpg" % (BOOK, i)))
        for name, url in jobs:
            path = os.path.join(out, name)
            if not (os.path.exists(path) and os.path.getsize(path) > 1000):
                subprocess.run(["curl", "-fsS", "--max-time", "60", "-A", "curl", "-o", path, url], check=True)
            print(path)


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    main(a[0], [int(x) for x in a[1:]], "--image" in sys.argv)
