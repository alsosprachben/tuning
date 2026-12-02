// outring_check.cpp -- native/outring.h, the output's queue whose depth is moved while
// playing: a paced reader (a device's callback: 96 frames every 2 ms) and a writer (the
// engine's: 256 frames a pull) on two threads, the target moved under them.
//   c++ -O2 -std=c++17 -pthread tests/live/outring_check.cpp -o outring_check && ./outring_check
// Prints a line a case; exit 1 if any is wrong.
#include <atomic>
#include <chrono>
#include <cstdio>
#include <thread>
#include <vector>

#include "../../native/outring.h"

static int bad = 0;
static void say(const char *what, bool ok, const char *detail)
{
    printf("%-58s %s%s%s\n", what, ok ? "ok" : "WRONG", *detail ? "  " : "", detail);
    bad += !ok;
}

int main()
{
    const unsigned SR = 48000;
    const int BURST = 96, PULL = 256;
    char d[160];

    // 1. THE SAMPLES IN ORDER, none lost or twice, while the target moves 10 -> 80 -> 5 -> 40 ms
    {
        nv::OutRing q;
        q.open(SR / 2, SR / 100, SR);
        std::atomic<bool> stop{false};
        std::atomic<long long> got{0}, wrong{0}, most{0};
        std::thread reader([&] {
            std::vector<float> out(2 * BURST);
            long long expect = 0;
            auto t = std::chrono::steady_clock::now();
            while (!stop) {
                t += std::chrono::microseconds(2000);
                std::this_thread::sleep_until(t);
                const size_t r0 = q.rd.load();
                q.take(out.data(), BURST);
                const int came = (int)(q.rd.load() - r0);       // (a dry callback brings fewer: what came is still in order)
                for (int i = 0; i < came; i++) {
                    wrong += out[2 * i] != (float)(expect % 65536) || out[2 * i + 1] != -(float)(expect % 65536);
                    expect++;
                }
                got = expect;
                most = std::max<long long>(most.load(), (long long)q.queued());
            }
        });
        std::vector<float> buf(2 * PULL);
        long long n = 0, epipe = 0;
        auto pull = [&] {
            for (int i = 0; i < PULL; i++) {
                buf[2 * i] = (float)((n + i) % 65536);
                buf[2 * i + 1] = -(float)((n + i) % 65536);
            }
            long w = q.put(buf.data(), PULL);
            if (w < 0) {
                epipe++;
                q.put(buf.data(), PULL);
            }
            n += PULL;
        };
        const size_t targets[4] = {SR / 100, SR * 80 / 1000, SR * 5 / 1000, SR * 40 / 1000};
        long long most_at[4] = {0, 0, 0, 0};
        bool hung = false;
        for (int k = 0; k < 4; k++) {
            q.set_fill(targets[k]);
            most = 0;
            const auto t0 = std::chrono::steady_clock::now();
            while (std::chrono::steady_clock::now() - t0 < std::chrono::milliseconds(700)) {
                const auto a = std::chrono::steady_clock::now();
                pull();
                hung = hung || std::chrono::steady_clock::now() - a > std::chrono::milliseconds(400);
            }
            // (settled: the last 200 ms of each stage)
            most = 0;
            const auto t1 = std::chrono::steady_clock::now();
            while (std::chrono::steady_clock::now() - t1 < std::chrono::milliseconds(200))
                pull();
            most_at[k] = most.load();
        }
        stop = true;
        reader.join();
        snprintf(d, sizeof d, "%lld frames read, %lld out of order, %ld dry", got.load(), wrong.load(), q.dry.load());
        say("the samples in order while the target moves", wrong.load() == 0 && got.load() > SR, d);
        snprintf(d, sizeof d, "most queued %lld / %lld / %lld / %lld frames at 480 / 3840 / 240 / 1920", most_at[0], most_at[1], most_at[2],
                 most_at[3]);
        bool within = true;
        for (int k = 0; k < 4; k++)
            within = within && most_at[k] <= (long long)targets[k] && most_at[k] >= (long long)targets[k] - PULL - 2 * BURST;
        say("the queue held at each target (never over it)", within, d);
        say("the writer never stuck when the target dropped under the queue", !hung, "");
    }

    // 2. A DRY CALLBACK: counted, said once to the writer (-EPIPE, nothing written), silence played
    {
        nv::OutRing q;
        q.open(SR / 2, 480, SR);
        std::vector<float> buf(2 * PULL, 0.5f), out(2 * BURST, 9.0f);
        q.take(out.data(), BURST);                      // (before anything was written: not an underrun)
        const long dry0 = q.dry.load();
        q.put(buf.data(), PULL);
        for (int i = 0; i < 2; i++)
            q.take(out.data(), BURST);                  // 192 of 256 taken
        q.take(out.data(), BURST);                      // 64 left: short
        const bool silent = out[2 * 64] == 0.0f && out[2 * 95 + 1] == 0.0f && out[0] == 0.5f;
        const long a = q.put(buf.data(), PULL), b = q.put(buf.data(), PULL);
        snprintf(d, sizeof d, "dry before a write %ld, after %ld; put %ld then %ld", dry0, q.dry.load(), a, b);
        say("a dry callback counted and said once", dry0 == 0 && q.dry.load() == 1 && a == -EPIPE && b == PULL && silent, d);
    }

    // 3. THE LEAST LEFT, and the most a callback asked
    {
        nv::OutRing q;
        q.open(SR / 2, 4800, SR);
        std::vector<float> buf(2 * 1000, 0.25f), out(2 * 400);
        q.put(buf.data(), 1000);
        q.take(out.data(), 96);                         // 1000 queued, 904 left
        q.take(out.data(), 400);                        // 904 queued, 504 left
        q.put(buf.data(), 1000);
        q.take(out.data(), 96);
        snprintf(d, sizeof d, "least left %lld, most asked %d", q.low(), q.max_n.load());
        say("the least left as a callback came, the most one asked", q.low() == 504 && q.max_n.load() == 400, d);
        nv::OutRing e;
        e.open(SR / 2, 480, SR);
        say("no figure before anything played", e.low() == -1, "");
    }

    // 4. THE TARGET never over the ring, never nothing
    {
        nv::OutRing q;
        q.open(1000, 100, SR);
        const size_t a = q.set_fill(5000), b = q.set_fill(0);
        snprintf(d, sizeof d, "asked 5000 of 1000: %zu; asked 0: %zu", a, b);
        say("the target kept inside the ring", a == 1000 && b == 1, d);
    }
    printf("the output's queue: %d wrong\n", bad);
    return bad ? 1 : 0;
}
