# Clavitone: privacy (draft, 2026-11-30)

## The facts (checked in the code, 2026-11-30)

- No network: neither our libraries nor SDL3 call sockets, name lookups or
  URL sessions (`nm -u` on the iOS archives; a source search of native/,
  nui/, ios/). The only "connect" is to a MIDI device.
- No accounts, no analytics, no advertising, no crash reporter, no third-party
  SDK beyond SDL3 (input, window, audio timing) and Dear ImGui (drawing).
- What the app keeps, on the device only, in its Documents (visible in the
  Files app): the session (its settings), the MIDI files the user picked,
  the renders it made, and its own log (nvlive.log: the engine's start,
  timing and memory lines -- no personal data).
- Required-reason APIs: declared in ios/PrivacyInfo.xcprivacy.

## App Store Connect: App Privacy answers

- "Do you or your third-party partners collect data from this app?" -- **No.**
- Resulting label: **Data Not Collected.**
- Tracking: **No** (no App Tracking Transparency prompt needed).

## Privacy policy (host at a public URL; App Store Connect requires one)

> **Clavitone Privacy Policy**
>
> Clavitone does not collect, store on any server, share or sell any
> information about you.
>
> The app makes no network connections. It has no accounts, analytics,
> advertising or tracking.
>
> Everything Clavitone saves -- your settings, the MIDI files you open and
> the audio files you render -- stays on your device, in the app's own
> folder, which you can see and delete in the Files app. Deleting the app
> deletes them.
>
> Questions: [contact address, TO DECIDE]
>
> Last updated: [date of publication]
