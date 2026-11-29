// androidio.h -- ANDROID's audio for the host (as macio.h is Apple's): the
// blocking writer the host's Alsa struct calls (set_params, writei, close),
// over AAudio, Android's low-latency stream (NDK, API 26+). The engine writes
// blocks into a ring; AAudio's data callback, on its own high-priority
// thread, takes them -- an underrun plays silence and is counted. MIDI is
// not here yet (Android's AMidi needs the Java MidiManager to open a
// device): the on-screen keyboard plays.
#pragma once
#ifdef __ANDROID__

#include <aaudio/AAudio.h>

#include <algorithm>
#include <atomic>
#include <cerrno>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <vector>

namespace androidio {

struct Audio {
    AAudioStream *stream = nullptr;
    std::vector<float> ring;                            // interleaved stereo
    size_t cap = 0;                                     // (frames)
    std::atomic<size_t> rd{0}, wr{0};                   // frames written and read, ever
    std::atomic<long> underruns{0};
    std::atomic<bool> xrun{false};
    std::mutex mu;
    std::condition_variable cv;
    unsigned rate = 48000;

    static aaudio_data_callback_result_t render(AAudioStream *, void *ref, void *data, int32_t n)
    {
        Audio *a = (Audio *)ref;
        float *out = (float *)data;
        const size_t have = a->wr.load(std::memory_order_acquire) - a->rd.load(std::memory_order_relaxed);
        const size_t take = std::min<size_t>(have, (size_t)n);
        size_t r = a->rd.load(std::memory_order_relaxed);
        for (size_t i = 0; i < take; i++, r++) {
            const size_t at = (r % a->cap) * 2;
            out[2 * i] = a->ring[at];
            out[2 * i + 1] = a->ring[at + 1];
        }
        if (take < (size_t)n) {
            memset(out + 2 * take, 0, ((size_t)n - take) * 2 * sizeof(float));
            if (a->wr.load() > 0) {
                a->underruns++;
                a->xrun = true;
            }
        }
        a->rd.store(r, std::memory_order_release);
        a->cv.notify_one();
        return AAUDIO_CALLBACK_RESULT_CONTINUE;
    }

    // snd_pcm_set_params: float, interleaved, stereo, the rate asked (the
    // device's own if it will not); the ring the latency asked (microseconds),
    // at least two blocks of `frames`
    int set_params(unsigned want_rate, unsigned latency_us, unsigned frames)
    {
        AAudioStreamBuilder *b = nullptr;
        if (AAudio_createStreamBuilder(&b) != AAUDIO_OK)
            return -ENODEV;
        AAudioStreamBuilder_setDirection(b, AAUDIO_DIRECTION_OUTPUT);
        AAudioStreamBuilder_setFormat(b, AAUDIO_FORMAT_PCM_FLOAT);
        AAudioStreamBuilder_setChannelCount(b, 2);
        AAudioStreamBuilder_setSampleRate(b, (int32_t)want_rate);
        AAudioStreamBuilder_setPerformanceMode(b, AAUDIO_PERFORMANCE_MODE_LOW_LATENCY);
        AAudioStreamBuilder_setSharingMode(b, AAUDIO_SHARING_MODE_SHARED);
        AAudioStreamBuilder_setDataCallback(b, render, this);
        const aaudio_result_t e = AAudioStreamBuilder_openStream(b, &stream);
        AAudioStreamBuilder_delete(b);
        if (e != AAUDIO_OK)
            return -ENODEV;
        rate = (unsigned)AAudioStream_getSampleRate(stream);
        // THE RING AT LEAST WHAT A CALLBACK ASKS: not low-latency (the emulator's, or a
        // phone refusing it), AAudio falls back to a legacy track whose callback asks
        // ~1000 frames -- a 10 ms ring gave it a sliver and silence (19136 underruns)
        const size_t burst = (size_t)std::max(0, AAudioStream_getFramesPerBurst(stream));
        const size_t bufsz = (size_t)std::max(0, AAudioStream_getBufferSizeInFrames(stream));
        cap = std::max({(size_t)rate * latency_us / 1000000, 2 * (size_t)frames, 2 * burst, bufsz + burst});
        fprintf(stderr, "nvlive: AAudio %u Hz, %s, burst %zu, buffer %zu frames: the ring %zu frames (%.1f ms)\n", rate,
                AAudioStream_getPerformanceMode(stream) == AAUDIO_PERFORMANCE_MODE_LOW_LATENCY ? "low latency" : "not low latency",
                burst, bufsz, cap, 1000.0 * cap / rate);
        ring.assign(cap * 2, 0.0f);
        rd = wr = 0;
        if (AAudioStream_requestStart(stream) != AAUDIO_OK)
            return -EIO;
        return 0;
    }

    // snd_pcm_writei: n frames into the ring, waiting while it is full
    long writei(const float *buf, unsigned long n)
    {
        unsigned long done = 0;
        while (done < n) {
            size_t room = cap - (wr.load(std::memory_order_relaxed) - rd.load(std::memory_order_acquire));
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

    void close()
    {
        if (stream) {
            AAudioStream_requestStop(stream);
            AAudioStream_close(stream);
            stream = nullptr;
        }
    }
};

}  // namespace androidio

#endif
