// cpuperf.h -- keeping a phone's processor up to the music (Android; the cores' part on any Linux).
//
// Ben, 2026-12-02: "The android is reported to work much better when plugged in and powered.
// Remember, we did some tricks for iOS to keep the CPU's low-latency? Can we do those on
// android?" On battery a phone's governor lets a core's speed fall within moments of its going
// idle, and puts a light thread on the small cores: the block that then carries a chord is made
// on a slow core at a low speed. Apple's side has its real-time policy, the audio workgroup
// (rtjoin.h) and a warm-up; Android refuses an app the first, and these are its other two:
//
//   Cores   each core's top speed (sysfs), and the cores that are not of the slowest kind
//   Pin     a thread kept on those (or put back where it was)
//   Hint    Android's performance-hint session (API 33; the app builds for 29, so the calls are
//           looked up at run time): the thread and its deadline told to the system, and how
//           long its work really took -- the counterpart of joining the audio workgroup
//
// The third, keeping the thread busy for a share of each block so the governor never sees it
// idle, is the render thread's own loop (host.cpp's rub_loop: hold_pc).
#ifndef NV_CPUPERF_H
#define NV_CPUPERF_H

#include <algorithm>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#ifdef __linux__
#include <sched.h>
#include <unistd.h>
#endif
#ifdef __ANDROID__
#include <dlfcn.h>
#endif

namespace nv {
namespace perf {

struct Cores {
    std::vector<long> khz;      // each core's top speed (0: not told)
    std::vector<int> fast;      // the cores not of the slowest kind (none: all alike, or not told)
    std::string say;            // "4 x 1.80 GHz, 3 x 2.40 GHz, 1 x 3.00 GHz" ("": not told)
};

// read once (a core's top speed does not change)
inline const Cores &cores()
{
    static const Cores C = [] {
        Cores c;
#ifdef __linux__
        const long n = std::min(256L, sysconf(_SC_NPROCESSORS_CONF));
        for (long i = 0; i < n; i++) {
            char p[96];
            snprintf(p, sizeof p, "/sys/devices/system/cpu/cpu%ld/cpufreq/cpuinfo_max_freq", i);
            long v = 0;
            if (FILE *f = fopen(p, "r")) {
                if (fscanf(f, "%ld", &v) != 1)
                    v = 0;
                fclose(f);
            }
            if (v < 100000)                     // (under 0.1 GHz: not a speed -- the emulator's cores said "0.00 GHz")
                v = 0;
            c.khz.push_back(v);
        }
        // (NV_CORES_KHZ="1800000,1800000,2400000,3000000": a TEST's -- each core's top speed told, so a
        //  machine whose cores are all alike can show the card as a phone with its kinds of core)
        if (const char *e = getenv("NV_CORES_KHZ")) {
            c.khz.clear();
            for (const char *p = e; *p;) {
                c.khz.push_back(strtol(p, nullptr, 10));
                p = strchr(p, ',');
                if (!p)
                    break;
                p++;
            }
        }
        std::vector<long> kinds;
        for (long v : c.khz)
            if (v > 0 && std::find(kinds.begin(), kinds.end(), v) == kinds.end())
                kinds.push_back(v);
        std::sort(kinds.begin(), kinds.end());
        for (long k : kinds) {
            char b[48];
            snprintf(b, sizeof b, "%s%d x %.2f GHz", c.say.empty() ? "" : ", ", (int)std::count(c.khz.begin(), c.khz.end(), k), k / 1e6);
            c.say += b;
        }
        if (kinds.size() > 1)
            for (size_t i = 0; i < c.khz.size(); i++)
                if (c.khz[i] > kinds[0])
                    c.fast.push_back((int)i);
#endif
        return c;
    }();
    return C;
}

// A THREAD's OWN PLACE: on the fast cores only, or back where it was. set() is called by the
// thread itself; "" done (or nothing to do), else why not
struct Pin {
    bool on = false;
#ifdef __linux__
    bool have0 = false;
    cpu_set_t was;
#endif
    std::string set(bool want)
    {
        if (want == on)
            return "";
#ifdef __linux__
        const Cores &c = cores();
        if (want && c.fast.empty())
            return c.say.empty() ? "the cores' speeds are not told" : "the cores are all alike";
        if (!have0) {
            if (sched_getaffinity(0, sizeof was, &was) != 0)
                return strerror(errno);
            have0 = true;
        }
        cpu_set_t s;
        if (want) {
            CPU_ZERO(&s);
            for (int i : c.fast)
                CPU_SET(i, &s);
        } else
            s = was;
        if (sched_setaffinity(0, sizeof s, &s) != 0)
            return strerror(errno);
        on = want;
        return "";
#else
        return "not on this system";
#endif
    }
};

// ANDROID's PERFORMANCE HINTS, looked up once: there from Android 13, and only where the phone's
// own power service takes them (a session refused is said, not an error)
struct HintApi {
    void *mgr = nullptr;
    void *(*create)(void *, const int32_t *, size_t, int64_t) = nullptr;
    int (*report)(void *, int64_t) = nullptr;
    void (*close)(void *) = nullptr;
    long long every_ns = 0;     // how often the system wants to be told
    bool ok = false;
};
inline const HintApi &hint_api()
{
    static const HintApi A = [] {
        HintApi a;
#ifdef __ANDROID__
        void *lib = dlopen("libandroid.so", RTLD_NOW);
        if (!lib)
            return a;
        auto gm = (void *(*)())dlsym(lib, "APerformanceHint_getManager");
        auto rate = (int64_t (*)(void *))dlsym(lib, "APerformanceHint_getPreferredUpdateRateNanos");
        a.create = (void *(*)(void *, const int32_t *, size_t, int64_t))dlsym(lib, "APerformanceHint_createSession");
        a.report = (int (*)(void *, int64_t))dlsym(lib, "APerformanceHint_reportActualWorkDuration");
        a.close = (void (*)(void *))dlsym(lib, "APerformanceHint_closeSession");
        if (gm && a.create && a.report && a.close) {
            a.mgr = gm();
            a.ok = a.mgr != nullptr;
            if (a.ok && rate)
                a.every_ns = std::max<long long>(0, rate(a.mgr));
        }
#endif
        return a;
    }();
    return A;
}

// A THREAD's SESSION: the calling thread and the time a block of its work should take; work()
// tells how long each really took -- the worst since the last telling, no more often than asked
struct Hint {
    void *sess = nullptr;
    long long last = 0, worst = 0;
    bool open(long long target_ns)
    {
        const HintApi &a = hint_api();
        if (sess || !a.ok)
            return sess != nullptr;
#ifdef __ANDROID__
        const int32_t tid = (int32_t)gettid();
        sess = a.create(a.mgr, &tid, 1, (int64_t)target_ns);
#else
        (void)target_ns;
#endif
        return sess != nullptr;
    }
    void work(long long ns, long long now)
    {
        if (!sess)
            return;
        worst = std::max(worst, ns);
        const HintApi &a = hint_api();
        if (now - last < std::max(a.every_ns, 20000000LL))
            return;
        a.report(sess, (int64_t)std::max(1LL, worst));
        last = now;
        worst = 0;
    }
    void close()
    {
        if (sess)
            hint_api().close(sess);
        sess = nullptr;
    }
};

}  // namespace perf
}  // namespace nv
#endif
