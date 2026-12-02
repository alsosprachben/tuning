// outring.h -- THE OUTPUT's QUEUE, ITS DEPTH MOVED WHILE PLAYING: the ring a
// device's callback takes its frames from and the engine's writer fills
// (androidio.h's, AAudio's). The ring itself is as long as the longest queue a
// player may ask; a TARGET (fill) says when the writer waits -- so the Setup
// card's AUDIO BUFFER takes effect at once, in either direction: lowered, the
// writer waits until the device has drawn the queue down to it; raised, it
// writes on until there is that much (the pulls back to back, rubato holding
// if the engine cannot make them that fast).
//
// One writer, one reader. The reader is the device's own thread: it never
// waits, never allocates; where the queue is short it plays silence and
// counts a DRY callback (once anything has been written), and the writer's
// next put() says so once (-EPIPE: the host's underrun count, as macio's).
// FOR THE READOUT: the most a callback asked (max_n), and the LEAST LEFT as
// one came -- over this second and the last (low()): near nothing is close to
// a dropout, well before one is heard.
#pragma once
#include <algorithm>
#include <atomic>
#include <cerrno>
#include <chrono>
#include <climits>
#include <condition_variable>
#include <cstddef>
#include <cstring>
#include <mutex>
#include <vector>

namespace nv {

struct OutRing {
    std::vector<float> ring;                            // interleaved stereo, cap frames
    size_t cap = 0;
    std::atomic<size_t> rd{0}, wr{0};                   // frames read and written, ever
    std::atomic<size_t> fill{0};                        // the queue's target, frames (cap at most)
    std::atomic<long> dry{0};                           // callbacks the queue could not fill
    std::atomic<bool> xrun{false};                      // (one since the writer last looked)
    std::atomic<int> max_n{0};
    std::atomic<long long> low_cur{LLONG_MAX}, low_prev{LLONG_MAX};
    long long low_frames = 0;                           // (the reader's)
    unsigned rate = 48000;
    std::mutex mu;
    std::condition_variable cv;

    void open(size_t cap_frames, size_t target, unsigned rate_)
    {
        cap = std::max<size_t>(cap_frames, 1);
        rate = rate_ ? rate_ : 48000;
        ring.assign(cap * 2, 0.0f);
        rd = wr = 0;
        dry = 0;
        xrun = false;
        max_n = 0;
        low_cur = low_prev = LLONG_MAX;
        low_frames = 0;
        fill.store(std::min(cap, std::max<size_t>(target, 1)));
    }

    // the target, frames (the ring's length at most): what it is now
    size_t set_fill(size_t target)
    {
        const size_t f = std::min(cap, std::max<size_t>(target, 1));
        fill.store(f, std::memory_order_release);
        cv.notify_one();
        return f;
    }

    // THE DEVICE's CALLBACK: n frames out
    void take(float *out, int n)
    {
        const size_t have = wr.load(std::memory_order_acquire) - rd.load(std::memory_order_relaxed);
        const size_t tk = std::min<size_t>(have, (size_t)std::max(n, 0));
        size_t r = rd.load(std::memory_order_relaxed);
        for (size_t i = 0; i < tk; i++, r++) {
            const size_t at = (r % cap) * 2;
            out[2 * i] = ring[at];
            out[2 * i + 1] = ring[at + 1];
        }
        const bool begun = wr.load(std::memory_order_relaxed) > 0;
        if (tk < (size_t)n) {
            memset(out + 2 * tk, 0, ((size_t)n - tk) * 2 * sizeof(float));
            if (begun) {
                dry.fetch_add(1, std::memory_order_relaxed);
                xrun.store(true, std::memory_order_release);
            }
        }
        if (n > max_n.load(std::memory_order_relaxed))
            max_n.store(n, std::memory_order_relaxed);
        if (begun) {                                    // (the least left as the device asked)
            const long long left = (long long)have - (long long)n;
            if (left < low_cur.load(std::memory_order_relaxed))
                low_cur.store(left, std::memory_order_relaxed);
            low_frames += n;
            if (low_frames >= (long long)rate) {        // (a second: this one's becomes the last's)
                low_frames = 0;
                low_prev.store(low_cur.load(std::memory_order_relaxed), std::memory_order_relaxed);
                low_cur.store(LLONG_MAX, std::memory_order_relaxed);
            }
        }
        rd.store(r, std::memory_order_release);
        cv.notify_one();
    }

    // THE WRITER's: n frames in, waiting while the target is queued (a little at a time: the
    // callback's notify is not under the lock). -EPIPE, nothing written, once after a dry callback
    long put(const float *buf, unsigned long n)
    {
        if (xrun.exchange(false, std::memory_order_acq_rel))
            return -EPIPE;
        unsigned long done = 0;
        while (done < n) {
            const size_t q = wr.load(std::memory_order_relaxed) - rd.load(std::memory_order_acquire);
            const size_t f = fill.load(std::memory_order_acquire);
            const size_t room = q < f ? f - q : 0;      // (the target lowered under what is queued: none, not a wrap)
            if (!room) {
                std::unique_lock<std::mutex> lk(mu);
                cv.wait_for(lk, std::chrono::milliseconds(2));
                continue;
            }
            size_t w = wr.load(std::memory_order_relaxed);
            const size_t k = std::min<size_t>(room, n - done);
            for (size_t i = 0; i < k; i++, w++) {
                const size_t at = (w % cap) * 2;
                ring[at] = buf[2 * (done + i)];
                ring[at + 1] = buf[2 * (done + i) + 1];
            }
            wr.store(w, std::memory_order_release);
            done += k;
        }
        return (long)n;
    }

    // the least left as a callback came, this second and the last (frames; under 0: it ran dry); -1: none yet
    long long low() const
    {
        const long long a = low_cur.load(std::memory_order_relaxed), b = low_prev.load(std::memory_order_relaxed);
        const long long m = std::min(a, b);
        return m == LLONG_MAX ? -1 : std::max<long long>(m, 0);
    }
    size_t queued() const { return wr.load(std::memory_order_relaxed) - rd.load(std::memory_order_relaxed); }
};

}  // namespace nv
