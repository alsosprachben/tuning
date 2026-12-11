#!/bin/bash
# the hostless panel driven by a script of taps (STEPS: lines for NUI_SCRIPT), its shots left in ~/nvx/au_out
cd "$1" || exit 1
printf "%b" "$2" > ~/nvx/au_out/panel_script.txt
NUI_SCRIPT=~/nvx/au_out/panel_script.txt ./paneltest ~/nvx_au/live.nvx "$1/ui" --secs="${3:-8}" ${4:+--size=$4} 2>&1 | tail -1 | cut -c1-90
