#!/bin/bash
# build the Audio Unit's hostless test (autest) in the worktree given, or the current directory
cd "${1:-.}" || exit 1
F=$(grep OTHER_LDFLAGS au/project.yml | sed -E 's/.*libnative-mac.a //; s/"$//')
clang++ -std=c++17 -O2 -fobjc-arc -ffp-contract=off -Inative -Iau au/autest.mm au/ClavitoneAU.mm libnative-mac.a $F -o autest 2>&1 | grep -E "error|undefined" | head -8 | cut -c1-200
ls -la autest | cut -c1-80
