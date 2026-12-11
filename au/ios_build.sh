#!/bin/bash
export PATH=/opt/homebrew/bin:$PATH
# the iOS app with its Audio Unit extension, built unsigned for the simulator (or SDK=iphoneos:
# compiled and linked for the device, unsigned -- a check that it builds, not an install)
W="$1"; SDK="${2:-iphonesimulator}"; cd "$W" || exit 1
[ -e third_party ] || ln -s ~/repos/tuning-port/third_party third_party
if [ ! -f libnative-ios-$SDK.a ] || [ -n "$REBUILD" ]; then
  python3 ~/repos/tuning-port/examples/memcap.py --cap=5500 -- python3 -c "import native; print(native.build_ios('$SDK'))" > ~/nvx/au_ios_lib_$SDK.log 2>&1
  grep -E "error" ~/nvx/au_ios_lib_$SDK.log | head -5 | cut -c1-200
fi
ls -la libnative-ios-$SDK.a libnui-ios-$SDK.a 2>&1 | cut -c1-90
cd ios && xcodegen > ~/nvx/au_ios_xcodegen.log 2>&1
xcodebuild -project ClavitoneIOS.xcodeproj -scheme Clavitone -sdk $SDK -configuration Debug CODE_SIGNING_ALLOWED=NO -derivedDataPath ~/nvx/au_ios_dd build > ~/nvx/au_ios_build_$SDK.log 2>&1
grep -E "BUILD (SUCCEEDED|FAILED)| error:|Undefined|ld: " ~/nvx/au_ios_build_$SDK.log | head -8 | cut -c1-220
ls -d ~/nvx/au_ios_dd/Build/Products/Debug-$SDK/Clavitone.app/PlugIns/*.appex 2>&1 | cut -c1-140
