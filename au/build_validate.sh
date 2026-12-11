#!/bin/bash
export PATH=/opt/homebrew/bin:$PATH
# build the Audio Unit extension in the worktree given and run Apple's validation on it
# (auval sees a version-3 unit only inside the desktop session: a one-off launchd job there)
W="$1"; cd "$W/au" || exit 1
xcodegen > ~/nvx/au_xcodegen.log 2>&1
xcodebuild -project ClavitoneAU.xcodeproj -scheme ClavitoneAUHost -configuration Release -derivedDataPath build build > ~/nvx/au_xcodebuild.log 2>&1
grep -E "BUILD (SUCCEEDED|FAILED)|error:" ~/nvx/au_xcodebuild.log | head -5 | cut -c1-200
APPEX="$W/au/build/Build/Products/Release/ClavitoneAUHost.app/Contents/PlugIns/ClavitoneAUExtension.appex"
[ -d "$APPEX" ] || APPEX="$W/au/build/Build/Products/Release/ClavitoneAUExtension.appex"
pluginkit -a "$APPEX"
P=~/nvx/au_auval_job.plist
cat > $P <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.clavitone.auvaljob</string>
<key>ProgramArguments</key><array><string>/usr/bin/auval</string><string>-v</string><string>aumu</string><string>Clav</string><string>Clvt</string></array>
<key>RunAtLoad</key><true/>
<key>StandardOutPath</key><string>$HOME/nvx/au_auval.log</string>
<key>StandardErrorPath</key><string>$HOME/nvx/au_auval.log</string>
</dict></plist>
PL
: > ~/nvx/au_auval.log
launchctl bootout gui/$(id -u)/com.clavitone.auvaljob 2>/dev/null
launchctl bootstrap gui/$(id -u) $P
for i in $(seq 1 90); do
  grep -q "AU VALIDATION\|didn't find\|FATAL" ~/nvx/au_auval.log && break
  perl -e 'select(undef,undef,undef,2)'
done
launchctl bootout gui/$(id -u)/com.clavitone.auvaljob 2>/dev/null
grep -E "VALIDATION|FAIL|WARNING|didn't find|Time to open|cold" ~/nvx/au_auval.log | head -12 | cut -c1-150
