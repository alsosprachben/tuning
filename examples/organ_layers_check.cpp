// THE BUILDER's LAYERS round trip (native/organlib.h): each built-in organ's description split into
// pipes, ranks, divisions and the organ, then compiled back -- the same description to the byte.
#include <cmath>
#include <cstdio>
#include <map>
#include "session.h"
#include "organlib.h"
int main(int argc, char **argv)
{
    int bad = 0;
    for (int i = 1; i < argc; i++) {
        sess::J d, o, back;
        if (!sess::load(argv[i], d)) {
            printf("  WRONG %s: not read\n", argv[i]);
            bad++;
            continue;
        }
        olib::Libs L;
        olib::split(d, "src", L, o);
        std::string err;
        const bool ok = olib::compile(o, L, back, err) && sess::dump(d) == sess::dump(back);
        int own_p = 0;
        for (auto &kv : L.ranks.o)
            own_p += kv.second.get("build")->get("pressure") != nullptr;
        printf("  %s %s: %zu pipes, %zu ranks, %zu divisions (%d ranks off their chest's wind) %s\n", ok ? "ok   " : "WRONG", argv[i],
               L.pipes.o.size(), L.ranks.o.size(), L.divisions.o.size(), own_p, ok ? "compiled back to the byte" : err.c_str());
        bad += !ok;
    }
    printf("organ layers: %d wrong\n", bad);
    return bad ? 1 : 0;
}
