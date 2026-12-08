# Clavitone: notes for App Review (paste into "Notes" in App Store Connect)

    Clavitone is a self-contained sound module: every instrument is
    synthesized on the device from physical models. It needs no account,
    network or purchase inside the app.

    To hear it: open the app, choose the PLAY card along the top and play
    the on-screen keyboard. Choose another instrument with the PART arrows
    or the LIBRARY card; the VOICE card changes the instrument's physical
    properties. A USB MIDI keyboard works too (any class-compliant one),
    or a Bluetooth one.

    To see the organ builder: on the LIBRARY card choose a pipe organ
    (program 19: the church organ, or its variations 40 and 41), open the
    BUILDER card, press NEW ORGAN and name it, add a division on DIVISIONS,
    choose a rank on RANKS and press ADD STOP. The organ is built on the
    device; nothing is downloaded. The TUNING card's CLAVITONE page shows
    the app's own family of tunings.

    Bluetooth: the Setup card's BLUETOOTH MIDI button opens the system's
    pairing sheet for wireless MIDI keyboards and adapters. That is the
    app's only use of Bluetooth; nothing is sent anywhere else.

    The app is landscape only, on iPad and iPhone. It plays audio in the
    background so that a connected keyboard keeps sounding (UIBackgroundModes
    audio).

    The sound data is in the app (about 65 MB) and read in place; the first
    notes of each instrument are built as they are played.

(If demo songs are bundled -- see the checklist -- add: "The FILES card
lists demo MIDI files; tap one and PLAY.")
