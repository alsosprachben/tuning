#!/bin/bash
# build the first-strike test (au/firsthit.mm) in the worktree given
cd "${1:-.}" || exit 1
F=$(grep OTHER_LDFLAGS au/project.yml | sed -E 's/.*libnative-mac.a //; s/"$//')
clang++ -std=c++17 -O2 -fobjc-arc -ffp-contract=off -Inative -Iau au/firsthit.mm au/ClavitoneAU.mm libnative-mac.a $F -o firsthit 2>&1 | grep -E "error|undefined" | head -8 | cut -c1-200
