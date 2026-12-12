#!/bin/bash
# THE MAC APP FOR THE MAC APP STORE, signed and packaged: run in a Terminal of the Mac's own
# session (the signing keys are in the login keychain: over ssh codesign cannot use them).
#
#     app/mac/store.sh BUILD PROFILE [EXPORTS_DIR]
#
#   BUILD        the build number, raised with every upload (CFBundleVersion)
#   PROFILE      the Mac App Store provisioning profile for com.clavitone.app
#                (developer.apple.com > Profiles > + > Mac App Store Connect), downloaded
#   EXPORTS_DIR  where live.nvx and file.nvx are (default ~/nvx)
#
# It wants two certificates in the keychain (Xcode > Settings > Accounts > Manage
# Certificates > +): "Apple Distribution" and "Mac Installer Distribution" (listed as
# "3rd Party Mac Developer Installer"). Out: app/dist/Clavitone-VERSION-BUILD.pkg, which
# Transporter (or xcrun altool --upload-package) sends to App Store Connect.
set -e
cd "$(dirname "$0")/../.."
BUILD="$1"; PROFILE="$2"; EXPORTS="${3:-$HOME/nvx}"
export TUNING_MACOS_MIN="${TUNING_MACOS_MIN:-14.0}"      # (the oldest macOS it is offered for; the exports made under it: see app/bundle.py)
[ -n "$BUILD" ] && [ -f "$PROFILE" ] || { sed -n 2,16p "$0"; exit 1; }
APP=$(security find-identity -v -p codesigning | sed -n 's/.*"\(Apple Distribution: [^"]*\)".*/\1/p' | head -1)
INS=$(security find-identity -v | sed -n 's/.*"\(3rd Party Mac Developer Installer: [^"]*\)".*/\1/p' | head -1)
[ -n "$APP" ] || { echo "no \"Apple Distribution\" certificate in the keychain"; exit 1; }
[ -n "$INS" ] || { echo "no \"3rd Party Mac Developer Installer\" certificate in the keychain"; exit 1; }
TEAM=$(echo "$APP" | sed -n 's/.*(\([A-Z0-9]*\))$/\1/p')
PY=python3; [ -x "$HOME/repos/tuning-port/.venv/bin/python" ] && PY="$HOME/repos/tuning-port/.venv/bin/python"
export PATH=/opt/homebrew/bin:$PATH
"$PY" app/bundle.py --store --build="$BUILD" --exports="$EXPORTS" --sign="$APP" --team="$TEAM" --profile="$PROFILE" --pkg="$INS"
