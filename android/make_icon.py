#!/usr/bin/env python3
"""The Android launcher icon, from the app's own (examples/app_icon.py's knob):

    python3 android/make_icon.py

An adaptive icon (Android 8+; the app's floor is 10): res/mipmap-anydpi-v26/
ic_launcher.xml names a background colour (res/values/ic_launcher.xml, the
panel's graphite) and a foreground, res/mipmap-xxxhdpi/ic_launcher_foreground.png
(432 px = the 108 dp canvas). A launcher shows the middle 72 dp under its own
mask, and promises only the middle 66 dp: the knob's knurled ring is scaled to
62% of the canvas so every mask keeps it whole, and the square icon's corners
are faded into the background colour outside the ring.
Rerun after examples/app_icon.py makes a new icon."""
import os

from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(HERE), "ios", "Assets.xcassets", "AppIcon.appiconset", "AppIcon-1024.png")
BG = (46, 50, 55)                 # the panel around the knob (the icon's own edge is 44..50, 47..54, 51..59)
CANVAS, RING, CUT = 432, 0.62, 1.09   # app_icon.py cuts the square 1.09 of the ring's radius out


def main():
    icon = Image.open(SRC).convert("RGB")
    side = round(CANVAS * RING * CUT)                     # the whole square icon, its ring 62% of the canvas
    small = icon.resize((side, side), Image.LANCZOS)
    # keep the ring and a little panel, fade the rest: a round mask, soft over 4% of the ring's radius
    big = 4
    mask = Image.new("L", (side * big, side * big), 0)
    r = side * big / 2 / CUT * 1.05
    c = side * big / 2
    ImageDraw.Draw(mask).ellipse((c - r, c - r, c + r, c + r), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(side * big * 0.01)).resize((side, side), Image.LANCZOS)
    fg = Image.new("RGBA", (CANVAS, CANVAS), BG + (0,))
    small = small.convert("RGBA")
    small.putalpha(mask)
    at = (CANVAS - side) // 2
    fg.alpha_composite(small, (at, at))
    out = os.path.join(HERE, "res", "mipmap-xxxhdpi", "ic_launcher_foreground.png")
    fg.save(out, optimize=True)
    with open(os.path.join(HERE, "res", "values", "ic_launcher.xml"), "w") as f:
        f.write('<?xml version="1.0" encoding="utf-8"?>\n<resources>\n'
                '    <color name="ic_launcher_background">#%02x%02x%02x</color>\n</resources>\n' % BG)
    with open(os.path.join(HERE, "res", "mipmap-anydpi-v26", "ic_launcher.xml"), "w") as f:
        f.write('<?xml version="1.0" encoding="utf-8"?>\n'
                '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
                '    <background android:drawable="@color/ic_launcher_background" />\n'
                '    <foreground android:drawable="@mipmap/ic_launcher_foreground" />\n'
                '</adaptive-icon>\n')
    print(out)


if __name__ == "__main__":
    main()
