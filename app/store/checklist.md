# Clavitone for iPad (and iPhone): App Store release checklist

Started 2026-11-30. [x] done, [ ] to do; who does it in brackets.

## Done

- [x] Trademark owners checked in the USPTO register (TSDR), recorded in
      licences.md L13 -- several earlier notes corrected (Wurlitzer, Simmons,
      Sound Canvas dead). The naming rule unchanged: "after the X", never ours.
- [x] Store listing drafted: app/store/listing.md (name, subtitle,
      promotional text, description with the disclaimer, keywords without
      trademarks, category, age rating, screenshot plan) -- lengths counted.
- [x] Privacy: app/store/privacy.md -- the App Privacy answers ("Data Not
      Collected"), a privacy policy to host; the code checked: no network.
- [x] Privacy manifest: ios/PrivacyInfo.xcprivacy (file timestamps,
      boot time), from the archives' own symbols.
- [x] Info.plist for submission: no-encryption declaration, music
      category, version 1.0 build 1 (ios/project.yml).
- [x] The sound data inside the app, packed (2026-12-01): sound.nvz holds
      both exports in 29 MB (examples/nvx_pack.py; they were 2.6 GB, 93%
      zeros), unpacked once on the device into Application Support with its
      zeros as holes (native/nvz.h: about 0.95 GB on disk). No download server
      or asset packs needed; the app works offline from the first launch.
- [x] Review notes: app/store/review-notes.md.
- [x] Portable code: the iOS archives are built for generic arm64 (no
      -march=native, which only the Mac and Linux builds use). The GPU
      kernel is compiled from its Metal source on the device, which the
      store allows (it is not downloaded code).

## Needs Ben

- [ ] (Ben) Join the Apple Developer Program (paid; the free Personal Team
      cannot distribute) and send the Team ID -- it replaces
      DEVELOPMENT_TEAM in ios/project.yml.
- [ ] (Ben) App Store Connect: create the app (bundle ID com.clavitone.app,
      name "Clavitone" -- both must be free).
- [ ] (Ben) Price; support URL; a contact address; host the privacy policy
      (app/store/privacy.md) at a public URL.
- [ ] (Ben) A lawyer reads licences.md L13 (makers' names, the synth
      card's layout) and L14 (players' names on brass setups).
- [ ] (Ben) Arturo Sandoval: ask his manager before his name ships in a
      setup's description (L14) -- or ship without it.
- [ ] (Ben) Demo songs? Reviewers can play the on-screen keys, but a few
      MIDI files make the app sing on first launch. Ben's own pieces
      (monocas2, the riffsym set) are his to include; nothing else.
- [ ] (Ben) The oldest/smallest device to support: iOS 17 is the floor now;
      test the release build on the lowest-memory iPad you want to sell to.

## Then (Claude, once the account exists)

- [ ] Fresh exports of the release tree, made on the Mac (the update
      recipe in memory: native_export.py under memcap), into ~/nvx, and
      packed: examples/nvx_pack.py ~/nvx/sound.nvz live=~/nvx/live.nvx
      file=~/nvx/file.nvx --check.
- [ ] Archive: xcodebuild archive, Release, the paid team's signing; check
      the .app's size (about 60 MB) and the unpacked data on a device.
- [ ] Upload to TestFlight; install on Ben's iPad from TestFlight; run the
      live checks' device pass (log lines: blocks, underruns, memory).
- [ ] Screenshots: iPad 13" 2752 x 2064, iPhone 6.9" 2868 x 1320 (landscape),
      from the simulator with a scripted card tour (examples/nui_tour.py's
      states), captions per listing.md.
- [ ] Submit for review with the notes; answer the age questionnaire (4+).
