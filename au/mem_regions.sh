#!/bin/bash
# what the unit's memory is made of: the hostless test held running, its regions read
cd "$1" || exit 1
./autest ~/nvx/live.nvx ~/nvx/au_out/mem_0.wav --secs=10 --program=0 >/dev/null 2>&1 &
P=$!
perl -e 'select(undef,undef,undef,5)'
vmmap -summary $P > ~/nvx/au_vmmap.txt 2>&1
wait $P
grep -E "^Physical footprint" ~/nvx/au_vmmap.txt
awk '/^REGION TYPE/,/^TOTAL/' ~/nvx/au_vmmap.txt | cut -c1-100 | awk 'NR<3 || $0 ~ /MALLOC|mapped file|VM_ALLOCATE|TOTAL|Stack|__DATA|IOKit|IOSurface|IOAccel/'
grep -A12 "^MALLOC ZONE" ~/nvx/au_vmmap.txt | cut -c1-110
