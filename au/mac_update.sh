#!/bin/bash
# the Audio Unit worktree brought to its tree's own build: the engine's libraries, the static
# archive the unit links, and the live sound data of THIS tree, in ~/nvx_au (the main checkout's
# ~/nvx is left as it is)
export PATH=/opt/homebrew/bin:$PATH
W="$1"; cd "$W" || exit 1
PY=~/repos/tuning-port/.venv/bin/python
[ -e third_party ] || ln -s ~/repos/tuning-port/third_party third_party
mkdir -p ~/nvx_au
export FLUE_JET=carried
$PY examples/memcap.py --cap=5500 -- $PY -c "import native as N; N.lib(); print(N.build_mac_static())" > ~/nvx_au/lib_build.log 2>&1
echo "libraries: rc $?"; grep -E " error|Error" ~/nvx_au/lib_build.log | head -3 | cut -c1-200; ls -la libnative-mac.a | cut -c1-80
$PY examples/memcap.py --cap=5500 -- $PY examples/native_export.py ~/nvx_au/live.nvx.new --live > ~/nvx_au/live_export.log 2>&1
rc=$?; echo "export: rc $rc"; tail -3 ~/nvx_au/live_export.log | cut -c1-200
[ $rc -eq 0 ] && mv ~/nvx_au/live.nvx.new ~/nvx_au/live.nvx && ls -la ~/nvx_au/live.nvx | cut -c1-80
