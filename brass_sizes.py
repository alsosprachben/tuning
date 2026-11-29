"""THE BRASS' STANDARD SIZES (Ben, 2026-11-29: "for trumpet and brass, there
are standard bore sizes and standard mouthpiece sizes. We should be able to
select common sizes that go into manufacturing") -- the bores, bells and
mouthpieces makers build, by family, for the VOICE card's chips; and the
SETUPS, the three together as a known player had them.

A size is a dimension, and it moves the voice through the class's physics
(tonelib.SynthProperties.bore_gain's mouthpiece, the BORE and BELL knobs:
piano_knobs), against the instrument the voice was fitted to -- each
class's own bore_in, bell_in and mouthpiece (tonelib).

MOUTHPIECES (cup diameter, depth and throat, mm; the mouthpiece's length,
mm; the cup's shape, 0 a bowl to 1 a V): Marcinkiewicz's published tables,
the one maker whose sheets give every family's sizes in numbers, read by
examples/mouthpiece_tables.py (its rows printed there, with the source's
own comparison to the sizes they play like). Each chip's words are the
source's dimensions and depth; the comparison is a description, never our
label (licences.md L13).

SETUPS (licences.md L14): a generic label; a player's name only in the
description, purely factual: "Based on public knowledge of the setup
[artist] has played" (Ben, 2026-11-29; "played" for a player no longer
living) -- never a "signature" (Ben: a maker gives an artist a horn;
"signature" is an endorsement). Each sourced.
"""

MP_SOURCE = "https://mouthpieceexpress.com/blogs/specs/marcinkiewicz-%s-mouthpiece-specs"

# (label, cup mm, depth mm, throat mm, length mm, shape, the source's comparison)
MOUTHPIECES = {
    'trumpet': (
        ("17.7 deep", 17.73, 13.08, 3.66, 87.63, 0.0, "Bach 5B expanded rim"),
        ("17.4 deep", 17.35, 13.08, 3.66, 87.63, 0.0, "Bach 5B"),
        ("17.3 med-deep", 17.27, 12.60, 3.66, 87.63, 0.0, "Bach 7B"),
        ("17.2 medium+", 17.20, 12.42, 3.66, 87.63, 0.0, "Bach 5C"),
        ("17.2 medium", 17.20, 12.12, 3.66, 87.63, 0.0, "Bach 7C"),
        ("16.8 medium", 16.84, 11.97, 3.66, 87.63, 0.0, "Bach 10-1/2C"),
        ("16.8 med-shallow", 16.84, 11.43, 3.66, 87.63, 0.0, "smaller than Bach 10-1/2C"),
        ("16.3 shallow", 16.31, 11.10, 3.66, 87.63, 0.0, "Bach 7E or Schilke 13A4A"),
        ("16.3 x-shallow", 16.31, 10.92, 3.66, 87.63, 0.0, "Bach 7E or Schilke 13A4A"),
        ("17.6 deep, open", 17.58, 13.03, 3.78, 87.63, 0.0, "Bach 1B, Monette B1-1"),
        ("17.5 medium, open", 17.45, 12.42, 3.78, 87.63, 0.0, "Bach 1-1/2C, Stork 2C"),
    ),
    'flugelhorn': (
        ("17.3 deep V", 17.25, 13.89, 4.09, 69.85, 1.0, "Bach 3FL"),
        ("17.3 medium V", 17.25, 13.13, 4.09, 69.85, 1.0, "Bach 5FL"),
        ("17.3 V", 17.25, 12.04, 4.09, 69.85, 1.0, "Bach 7FL"),
        ("17.9 deep V", 17.93, 13.64, 4.39, 69.85, 1.0, "Bach 3FL"),
        ("16.7 x-deep V", 16.74, 15.90, 4.39, 72.64, 1.0, "the source's Bobby Shew model"),
    ),
    'tenor_trombone': (
        ("25.6 deep", 25.55, 29.21, 6.63, 80.52, 0.0, "Bach 5G"),
        ("25.8 med-deep", 25.78, 27.51, 6.53, 80.52, 0.0, "Bach 3"),
        ("26.1 large", 26.06, 26.59, 6.76, 80.52, 0.0, "Bach 6-1/2AL"),
        ("25.9 medium", 25.93, 25.27, 6.63, 80.52, 0.0, "Bach 4"),
        ("25.4 med-small", 25.37, 22.05, 5.94, 80.52, 0.0, "Bach 11C"),
        ("25.1 small", 25.10, 20.47, 5.94, 80.52, 0.0, "Bach 12C"),
    ),
    'bass_trombone': (
        ("28.2 x-large", 28.19, 31.45, 7.14, 80.52, 0.0, "Bach 1-1/2G oversized"),
        ("27.8 large", 27.84, 30.56, 7.14, 80.52, 0.0, "Bach 1-1/2G"),
        ("27.8 med-large", 27.84, 29.29, 7.14, 80.52, 0.0, "Bach 2"),
        ("26.1 tenor-large", 26.06, 26.59, 6.76, 80.52, 0.0, "Bach 6-1/2AL"),
    ),
    'horn': (
        ("17.9 deep", 17.91, 25.55, 5.79, 63.50, 1.0, "Schilke 32"),
        ("17.9 med-deep", 17.91, 25.20, 5.41, 63.50, 1.0, "Giardinelli C4"),
        ("17.8 medium", 17.75, 24.74, 5.11, 63.50, 1.0, "larger than Giardinelli C10"),
        ("17.6 medium", 17.58, 24.51, 4.98, 63.50, 1.0, "Giardinelli C10"),
        ("17.6 med-shallow", 17.58, 24.28, 4.85, 63.50, 1.0, "Holton Farkas MDC"),
        ("17.4 shallow", 17.42, 24.50, 4.70, 63.50, 1.0, "Bach 7"),
    ),
    'tuba': (
        ("33.6 x-deep", 33.60, 41.45, 8.33, 96.52, 0.0, "Conn Helleberg"),
        ("33.6 deep", 33.60, 38.91, 8.33, 96.52, 0.0, "Conn Helleberg"),
        ("33.7 medium", 33.66, 35.99, 7.67, 96.52, 0.0, "Miraphone C3"),
        ("32.8 medium", 32.77, 36.65, 8.20, 96.52, 0.0, "Bach 18"),
        ("32.4 shallow", 32.44, 31.04, 8.33, 96.52, 0.0, "the source's ST 4"),
    ),
}

# the bores makers build, inches (trumpet: S .438 / .445, M .453, ML .459, L .462, .464, XL .468)
BORES = {
    'trumpet': (0.438, 0.445, 0.453, 0.459, 0.462, 0.464, 0.468),
    'flugelhorn': (0.413,),
    'tenor_trombone': (0.500, 0.508, 0.525, 0.547),
    'bass_trombone': (0.562, 0.578),
    'horn': (0.468,),
    'tuba': (0.689, 0.750, 0.787, 0.835),
}
# the bells, inches
BELLS = {
    'trumpet': (4.5, 4.75, 4.8, 4.875, 5.0, 5.25),
    'flugelhorn': (6.0, 6.1),
    'tenor_trombone': (7.5, 7.875, 8.0, 8.5),
    'bass_trombone': (9.5, 10.0),
    'horn': (12.0, 12.25),
    'tuba': (15.0, 16.5, 17.7, 19.7),
}

# SETUPS: (label, family, {knob: value}, description, source). The
# description ends, where a player is named, "Based on public knowledge of
# the setup [artist] has played." The knobs as
# piano_knobs names them: bore (in), bell (in), and the mouthpiece's cup
# (depth mm), cup_width (mm), throat (mm), shape (0 bowl .. 1 V). A setup
# names only what its source says; the rest stays the voice's own.
SETUPS = (
    ("SCREAMER", 'trumpet',
     dict(cup_width=15.54, cup=10.92, throat=3.66, shape=0.0),
     "A small, very shallow cup for the extreme high register. Based on public knowledge of the setup Bill Chase played.",
     # Schilke's own spec names its 6A4a an "ARTIST MODEL - Developed for Bill
     # Chase. A small shallow 'A' cup with cushion #4 rim for extremely high
     # register work" (15.99 mm, #27 throat). In Marcinkiewicz's numbers: its
     # shallowest cup (10.92 mm, compared there to Schilke's 13A4A), 0.77 mm
     # narrower -- Schilke's 6 against its 13 (15.99 against 16.76 mm)
     "https://mouthpieceexpress.com/blogs/specs/schilke-trumpet-mouthpiece-specs"),
    ("BIG BORE", 'trumpet',
     dict(bore=0.465, bell=5.25, cup_width=17.30, cup=12.12, throat=3.66, shape=0.0),
     "A large bore and bell under a medium-large cup: a big, open lead sound.",
     # Ben's first-hand account (Arturo Sandoval showed him a 3C; a larger bore);
     # the bore and bell are the Carol Brass trumpet made with him (.465", 5.25").
     # The 3C in Marcinkiewicz's numbers: its 7C-comparable cup (17.20, 12.12),
     # 0.10 mm wider -- Bach's 3C against its 7C (16.30 against 16.20 mm).
     # NO NAME until Ben has asked his manager (licences.md L14)
     "https://www.trevorjonesltd.co.uk/shop/?p=35647"),
    ("SMALL BORE", 'tenor_trombone',
     dict(bore=0.508, bell=7.875, cup_width=25.10, cup=20.47, throat=5.94, shape=0.0),
     "The jazz tenor: a small bore and bell, a small shallow cup -- bright and agile.", ""),
    ("LARGE BORE", 'tenor_trombone',
     dict(bore=0.547, bell=8.5, cup_width=25.55, cup=29.21, throat=6.63, shape=0.0),
     "The orchestral tenor: a large bore and bell, a large deep cup -- broad and dark.", ""),
)
