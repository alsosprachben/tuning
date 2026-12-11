#!/bin/bash
# the unit's largest allocations and who made them (malloc stack logging on the hostless test)
cd "$1" || exit 1
MallocStackLogging=1 ./autest ~/nvx/live.nvx ~/nvx/au_out/mem_0.wav --secs=14 --program=0 >/dev/null 2>&1 &
P=$!
perl -e 'select(undef,undef,undef,5)'
malloc_history $P -allBySize > ~/nvx/au_heap.txt 2>&1
wait $P
grep -c . ~/nvx/au_heap.txt
# each line: N calls for B bytes: stack; keep the 14 biggest, the engine's own frames only
grep -E "^[0-9]+ calls? for [0-9]+ bytes" ~/nvx/au_heap.txt | head -14 | python3 -c '
import sys,re
for l in sys.stdin:
    m=re.match(r"(\d+) calls? for (\d+) bytes: (.*)",l)
    fr=[f.strip() for f in m.group(3).split("|")]
    own=[f for f in fr if "nv" in f or "Clavitone" in f or "host" in f][-3:]
    print("%7.1f MB %6s calls  %s" % (int(m.group(2))/1048576, m.group(1), " < ".join(x[:60] for x in reversed(own))))
'
