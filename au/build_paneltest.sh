#!/bin/bash
# build the panel's hostless test (au/paneltest.mm) in the worktree given: the unit, the panel, the
# interface hosted (no SDL) and Dear ImGui on Metal, linked as the extension links them
cd "${1:-.}" || exit 1
F=$(grep OTHER_LDFLAGS au/project.yml | sed -E 's/.*libnative-mac.a //; s/"$//')
IM=third_party/imgui-1.93.0
mkdir -p .nvbuild-paneltest
for f in $IM/imgui.cpp $IM/imgui_draw.cpp $IM/imgui_tables.cpp $IM/imgui_widgets.cpp; do
  o=.nvbuild-paneltest/$(basename $f .cpp).o
  [ -f $o ] || clang++ -std=c++17 -O2 -I$IM -c $f -o $o || exit 1
done
clang++ -std=c++17 -O2 -fobjc-arc -I$IM -c $IM/backends/imgui_impl_metal.mm -o .nvbuild-paneltest/imgui_impl_metal.o || exit 1
clang++ -std=c++17 -O2 -DNUI_HOSTED -Inative -Inui -I$IM -c nui/nui.cpp -o .nvbuild-paneltest/nui.o 2>&1 | grep -E "error" | head -5
# (the app's loop, which the unit plays through: nvlive.cpp with its main renamed, as the extension compiles it)
clang++ -std=c++17 -O2 -ffp-contract=off -fno-builtin -Dmain=nvlive_main -DNV_HOSTED_UI -Inative -Inui -I$IM -c native/nvlive.cpp \
  -o .nvbuild-paneltest/nvlive.o 2>&1 | grep -E " error" | head -5
clang++ -std=c++17 -O2 -fobjc-arc -ffp-contract=off -Inative -Inui -Iau -I$IM au/paneltest.mm au/Panel.mm au/ClavitoneAU.mm \
  .nvbuild-paneltest/*.o libnative-mac.a $F -o paneltest 2>&1 | grep -E "error|undefined|Undefined" | head -8 | cut -c1-200
ls -la paneltest | cut -c1-80
