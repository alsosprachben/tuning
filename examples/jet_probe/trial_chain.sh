#!/bin/bash
# A TRIAL REBUILD on the carried jet of two of Audsley's ranks, and their takes (rank_take: one rank on its home
# division, a phrase):  trial_chain.sh OUT_DIR [FROM_STEP]   (from the tree, inside one capped scope; every step's log kept.
# The balance for the two ranks only: on the spread jet a stopped rank (the Bourdon) has no toe-open solution yet)
set -o pipefail
T=$1; mkdir -p $T
export HOME=/home/ben FLUE_JET=carried ORGAN_BUILD=audsley
C="AudsleyOrganProperties AudsleySuperOctaveProperties"
FROM=${2:-1}
{ [ $FROM -gt 1 ] || python3 examples/organ_bake.py --write $C > $T/1_bake.log 2>&1; } &&
{ [ $FROM -gt 2 ] || python3 examples/organ_bake.py --wind --write $C > $T/2_wind.log 2>&1; } &&
{ [ $FROM -gt 3 ] || python3 examples/organ_levels.py --simulate --write $C > $T/3_levels.log 2>&1; } &&
{ [ $FROM -gt 4 ] || python3 examples/organ_regulate.py --rounds=4 $C > $T/4_regulate.log 2>&1; } &&
python3 examples/organ_bake.py --balance $C > $T/5_balance.log 2>&1 &&
python3 examples/organ_construct.py --organ-json audsley > $T/audsley_new.json 2> $T/7_describe.log &&
cp $T/audsley_new.json ui/organs/audsley.json &&
python3 examples/native_export.py $T/live.nvx --live --fresh > $T/6_export.log 2>&1 &&
for spec in "AudsleyOrganProperties div0 low" "AudsleyOrganProperties div0 top" "AudsleySuperOctaveProperties div1 top"; do
    set -- $spec
    python3 examples/rank_take.py $T/live.nvx $T/${1}_${3}_after.wav --rank=audsley:$1 --division=audsley:$2 --phrase=$3 > $T/after_${1}_${3}.log 2>&1 || exit 1
done
echo "chain rc $?" > $T/done.txt
