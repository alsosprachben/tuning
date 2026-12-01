// androidio.h -- ANDROID's audio for the host (as macio.h is Apple's): the
// blocking writer the host's Alsa struct calls (set_params, writei, close),
// over AAudio, Android's low-latency stream (NDK, API 26+). The engine writes
// blocks into a ring; AAudio's data callback, on its own high-priority
// thread, takes them -- an underrun plays silence and is counted.
//
// AND ITS MIDI (as macio.h's CoreMIDI): Android's MidiManager opens each
// device on the Java side -- a USB one as it is plugged in, a Bluetooth one
// the Setup card's BLUETOOTH MIDI found and paired (ClavitoneActivity.java)
// -- and hands it here (midi_added, through AMidiDevice_fromJava); each of
// its output ports is a raw device "amidi:ID:PORT", opened as one end of a
// socket pair: a reader thread takes AMidi's bytes into it, a writer sends
// what the host writes to the device's input port of the same number.
#pragma once
#ifdef __ANDROID__

#include <aaudio/AAudio.h>
#include <amidi/AMidi.h>
#include <fcntl.h>
#include <sys/socket.h>
#include <unistd.h>

#include <algorithm>
#include <atomic>
#include <cerrno>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstring>
#include <map>
#include <mutex>
#include <string>
#include <thread>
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

// THE MIDI DEVICES the Java side opened: id -> its AMidi handle, name, ports
struct MidiDev {
    AMidiDevice *dev = nullptr;
    std::string name;
    int nout = 0, nin = 0;          // (the device's output ports -- what it sends us -- and input ports)
};
struct MidiConn {
    int id = -1;                    // (its device's)
    AMidiDevice *orphan = nullptr;  // (its device's handle, where the device went away while this was open: let go at close)
    int ours = -1, theirs = -1;
    AMidiOutputPort *out = nullptr; // (the device's output port: read)
    AMidiInputPort *in = nullptr;   // (its input port: written)
    std::atomic<bool> run{true};
    std::thread reader, writer;
};
struct Midi {
    std::mutex mu;
    std::map<int, MidiDev> devs;
    std::map<int, MidiConn *> by_fd;
};
inline Midi &M()
{
    static Midi m;
    return m;
}

// (the Java side: a device opened -- its handle taken -- or gone)
inline void midi_added(int id, AMidiDevice *dev, const std::string &name, int nout, int nin)
{
    std::lock_guard<std::mutex> lk(M().mu);
    auto it = M().devs.find(id);
    if (it != M().devs.end() && it->second.dev)
        AMidiDevice_release(it->second.dev);
    M().devs[id] = MidiDev{dev, name, nout, nin};
}
inline void midi_removed(int id)
{
    std::lock_guard<std::mutex> lk(M().mu);
    auto it = M().devs.find(id);
    if (it == M().devs.end())
        return;
    // (a connection still open reads nothing more until the host closes it --
    //  the device's handle let go then, by the last of them)
    MidiConn *last = nullptr;
    for (auto &kv : M().by_fd)
        if (kv.second->id == id)
            last = kv.second;
    if (last)
        last->orphan = it->second.dev;
    else if (it->second.dev)
        AMidiDevice_release(it->second.dev);
    M().devs.erase(it);
}

// (path, name) of every output port now: hostlive's midi_devices
inline std::vector<std::pair<std::string, std::string>> midi_devices()
{
    std::vector<std::pair<std::string, std::string>> ds;
    std::lock_guard<std::mutex> lk(M().mu);
    for (auto &kv : M().devs)
        for (int p = 0; p < kv.second.nout; p++)
            ds.push_back({"amidi:" + std::to_string(kv.first) + ":" + std::to_string(p),
                          kv.second.nout > 1 ? kv.second.name + " " + std::to_string(p + 1) : kv.second.name});
    return ds;
}

inline bool midi_parse(const std::string &path, int &id, int &port)
{
    if (path.compare(0, 6, "amidi:"))
        return false;
    return sscanf(path.c_str() + 6, "%d:%d", &id, &port) == 2;
}
inline bool midi_exists(const std::string &path)
{
    int id, port;
    if (!midi_parse(path, id, port))
        return false;
    std::lock_guard<std::mutex> lk(M().mu);
    auto it = M().devs.find(id);
    return it != M().devs.end() && port < it->second.nout;
}

// open(2) for an "amidi:ID:PORT": the host's end of a socket pair; -1
// (errno ENOENT) where it is not there
inline int midi_open(const std::string &path, int flags)
{
    int id, port;
    if (!midi_parse(path, id, port)) {
        errno = ENOENT;
        return -1;
    }
    std::lock_guard<std::mutex> lk(M().mu);
    auto it = M().devs.find(id);
    if (it == M().devs.end() || port >= it->second.nout || !it->second.dev) {
        errno = ENOENT;
        return -1;
    }
    int sv[2];
    if (socketpair(AF_UNIX, SOCK_STREAM, 0, sv) != 0)
        return -1;
    MidiConn *c = new MidiConn;
    c->id = id;
    c->ours = sv[0];
    c->theirs = sv[1];
    if (flags & O_NONBLOCK)
        fcntl(sv[1], F_SETFL, fcntl(sv[1], F_GETFL) | O_NONBLOCK);
    const int acc = flags & O_ACCMODE;
    if ((acc == O_RDONLY || acc == O_RDWR) && AMidiOutputPort_open(it->second.dev, port, &c->out) == AMEDIA_OK) {
        c->reader = std::thread([c] {
            uint8_t buf[512];
            while (c->run.load()) {
                int32_t op = 0;
                size_t n = 0;
                int64_t ts = 0;
                const ssize_t got = AMidiOutputPort_receive(c->out, &op, buf, sizeof buf, &n, &ts);
                if (got > 0 && op == AMIDI_OPCODE_DATA && n > 0)
                    (void)::send(c->ours, buf, n, MSG_DONTWAIT);
                else if (got <= 0)
                    std::this_thread::sleep_for(std::chrono::milliseconds(1));   // (AMidi has no blocking read)
            }
        });
    }
    if ((acc == O_WRONLY || acc == O_RDWR) && port < it->second.nin
        && AMidiInputPort_open(it->second.dev, port, &c->in) == AMEDIA_OK) {
        c->writer = std::thread([c] {
            uint8_t buf[512];
            for (;;) {
                const ssize_t r = ::recv(c->ours, buf, sizeof buf, 0);
                if (r <= 0)
                    break;
                AMidiInputPort_send(c->in, buf, (size_t)r);
            }
        });
    }
    M().by_fd[sv[1]] = c;
    return sv[1];
}

// close(2) for what midi_open gave: the ports let go, the threads ended
inline int midi_close(int fd)
{
    MidiConn *c = nullptr;
    {
        std::lock_guard<std::mutex> lk(M().mu);
        auto it = M().by_fd.find(fd);
        if (it == M().by_fd.end())
            return ::close(fd);
        c = it->second;
        M().by_fd.erase(it);
    }
    c->run = false;
    ::shutdown(c->ours, SHUT_RDWR);
    ::close(c->theirs);
    if (c->reader.joinable())
        c->reader.join();
    if (c->writer.joinable())
        c->writer.join();
    if (c->out)
        AMidiOutputPort_close(c->out);
    if (c->in)
        AMidiInputPort_close(c->in);
    if (c->orphan) {                // (its device gone: the handle passed to another of its connections, else let go)
        std::lock_guard<std::mutex> lk(M().mu);
        MidiConn *next = nullptr;
        for (auto &kv : M().by_fd)
            if (kv.second->id == c->id)
                next = kv.second;
        if (next)
            next->orphan = c->orphan;
        else
            AMidiDevice_release(c->orphan);
    }
    ::close(c->ours);
    delete c;
    return 0;
}

}  // namespace androidio

#endif
