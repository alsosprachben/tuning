#!/bin/bash
# the simulator: the app installed (unsigned build, au/ios_build.sh), then run as CLAV_AU_CHECK=1 --
# it loads its own Audio Unit extension as a host does and reports on stderr
export PATH=/opt/homebrew/bin:$PATH
APP=~/nvx/au_ios_dd/Build/Products/Debug-iphonesimulator/Clavitone.app
DEV="${1:-iPad mini (A20 Pro)}"
xcrun simctl boot "$DEV" 2>/dev/null
xcrun simctl bootstatus "$DEV" > /dev/null 2>&1
xcrun simctl install "$DEV" "$APP" || exit 1
perl -e 'select(undef,undef,undef,3)'
SIMCTL_CHILD_CLAV_AU_CHECK=1 perl -e 'alarm 150; exec @ARGV' xcrun simctl launch --console-pty "$DEV" com.clavitone.app 2>&1 | grep -a -E "au-check|clavitone unit" | head -8 | cut -c1-200
echo "launch ended: $?"
xcrun simctl terminate "$DEV" com.clavitone.app 2>/dev/null
xcrun simctl shutdown "$DEV"
