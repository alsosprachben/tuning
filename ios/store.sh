#!/bin/bash
# THE iPHONE AND iPAD APP FOR THE APP STORE (and TestFlight), archived, signed and exported:
# run in a Terminal of the Mac's own session (the signing keys are in the login keychain:
# over ssh codesign cannot use them).
#
#     ios/store.sh BUILD [DATA_DIR]
#
#   BUILD     the build number, raised with every upload (CFBundleVersion)
#   DATA_DIR  where live.nvx and file.nvx are (default: ios/.nvdata's folder, else ~/nvx):
#             the exports of THIS tree's build
#
# It wants the device archives built first (libnative-ios-iphoneos.a, libnui-ios-iphoneos.a:
# au/ios_build.sh TREE iphoneos) and, in the keychain, an "Apple Distribution" certificate;
# Xcode's signed-in account makes the store profiles (-allowProvisioningUpdates).
# Out: app/dist/Clavitone-ios-VERSION-BUILD.ipa, which Transporter sends to App Store Connect.
set -e
cd "$(dirname "$0")"
BUILD="$1"
[ -n "$BUILD" ] || { sed -n 2,16p "$0"; exit 1; }
export PATH=/opt/homebrew/bin:$PATH
[ -n "$2" ] && export NV_DATA="$2"
for f in ../libnative-ios-iphoneos.a ../libnui-ios-iphoneos.a; do
    [ -f "$f" ] || { echo "$f is missing: build the device archives first"; exit 1; }
done
VERSION=$(sed -n 's/.*MARKETING_VERSION: *"\([0-9.]*\)".*/\1/p' project.yml | head -1)
TEAM=$(sed -n 's/.*DEVELOPMENT_TEAM: *\([A-Z0-9]*\).*/\1/p' project.yml | head -1)
OUT="$(cd .. && pwd)/app/dist"; mkdir -p "$OUT"
ARC="$OUT/Clavitone-ios-$VERSION-$BUILD.xcarchive"; EXP="$OUT/ios-export-$BUILD"
LOG="$OUT/ios-store-$BUILD.log"
rm -rf "$ARC" "$EXP"
echo "1/3 the project"
xcodegen > "$LOG" 2>&1
echo "2/3 the archive (some minutes; the log: $LOG)"
xcodebuild -project ClavitoneIOS.xcodeproj -scheme Clavitone -configuration Release -sdk iphoneos \
    -destination generic/platform=iOS -derivedDataPath build-store -archivePath "$ARC" \
    -allowProvisioningUpdates CURRENT_PROJECT_VERSION="$BUILD" archive >> "$LOG" 2>&1 \
    || { grep -E " error:|error: |ld: |Undefined" "$LOG" | head -12; echo "the archive FAILED: $LOG"; exit 1; }
APP="$ARC/Products/Applications/Clavitone.app"
# (the app and its Audio Unit carry one version and this build number, or the store refuses the pair)
for q in "$APP/Info.plist" "$APP"/PlugIns/*.appex/Info.plist; do
    v=$(/usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" "$q"); b=$(/usr/libexec/PlistBuddy -c "Print :CFBundleVersion" "$q")
    [ "$v" = "$VERSION" ] && [ "$b" = "$BUILD" ] || { echo "$q says $v ($b), not $VERSION ($BUILD)"; exit 1; }
done
for f in live.nvx file.nvx gpukernel.metal; do
    [ -s "$APP/$f" ] || { echo "the archive's app carries no $f"; exit 1; }
done
cat > "$OUT/ios-export-options.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
	<key>method</key><string>app-store-connect</string>
	<key>destination</key><string>export</string>
	<key>signingStyle</key><string>automatic</string>
	<key>teamID</key><string>$TEAM</string>
	<key>manageAppVersionAndBuildNumber</key><false/>
	<key>uploadSymbols</key><true/>
</dict></plist>
PLIST
echo "3/3 the signed package"
xcodebuild -exportArchive -archivePath "$ARC" -exportPath "$EXP" -exportOptionsPlist "$OUT/ios-export-options.plist" \
    -allowProvisioningUpdates >> "$LOG" 2>&1 \
    || { grep -E "error|Error" "$LOG" | tail -12; echo "the export FAILED: $LOG"; exit 1; }
IPA="$OUT/Clavitone-ios-$VERSION-$BUILD.ipa"
mv "$EXP"/*.ipa "$IPA"
rm -rf "$EXP" build-store
echo "the package for Transporter: $IPA ($(du -h "$IPA" | cut -f1))"
