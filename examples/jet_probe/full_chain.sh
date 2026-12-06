#!/bin/bash
# AN ORGAN'S WHOLE REBUILD on the carried jet: every rank voiced, winded, levelled, regulated, balanced, the
# organ described and exported:  full_chain.sh audsley|baroque OUT_DIR [FROM_STEP]
# (from the tree, inside one capped scope; every step's log kept whole; the bake's cache makes a rerun resume)
set -o pipefail
O=$1; T=$2; FROM=${3:-1}; mkdir -p $T
export HOME=/home/ben FLUE_JET=carried ORGAN_BUILD=$O
{ [ $FROM -gt 1 ] || python3 examples/organ_bake.py --write > $T/1_bake.log 2>&1; } &&
{ [ $FROM -gt 2 ] || python3 examples/organ_bake.py --wind --write > $T/2_wind.log 2>&1; } &&
{ [ $FROM -gt 3 ] || python3 examples/organ_levels.py --simulate --write > $T/3_levels.log 2>&1; } &&
{ [ $FROM -gt 4 ] || python3 examples/organ_regulate.py --rounds=4 > $T/4_regulate.log 2>&1; } &&
{ [ $FROM -gt 5 ] || python3 examples/organ_bake.py --balance > $T/5_balance.log 2>&1; } &&
python3 examples/organ_construct.py --organ-json $O > $T/$O.json 2> $T/6_describe.log &&
cp $T/$O.json ui/organs/$O.json &&
python3 examples/native_export.py $T/live.nvx --live --fresh > $T/7_export.log 2>&1
echo "chain rc $?" > $T/done.txt
