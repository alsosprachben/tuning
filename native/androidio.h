// androidio.h -- ANDROID's audio for the host (as macio.h is Apple's): the
// blocking writer the host's Alsa struct calls (set_params, writei, close),
// over AAudio, Android's low-latency stream (NDK, API 26+). The engine writes
// blocks into a ring; AAudio's data callback, on its own high-priority
// thread, takes them -- an underrun plays silence, is counted and is said to
// the host (the display's UNDERRUNS). The ring's depth and the device's own
// buffer are the Setup card's (THIS DEVICE), moved while playing.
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

#include "outring.h"

namespace androidio {

struct Audio {
    AAudioStream *stream = nullptr;
    // THE QUEUE (outring.h): as long as the longest AUDIO BUFFER a player may ask (half a
    // second), its target the buffer in force -- moved while playing (set_fill), where the
    // ring used to be cut to its size at the open
    nv::OutRing q;
    unsigned rate = 48000;
    unsigned asked_us = 0;                              // (the buffer asked: kept through a change of the device's own)
    size_t frames_min = 0;                              // (the host's block)
    // what the device said (the card's readout): its burst, its own buffer (as it opened, and
    // now), that buffer's most, and whether the low-latency path was granted
    int burst = 0, bufsz = 0, bufsz0 = 0, capacity = 0;
    int bursts_asked = 0;                               // (set_bursts': asked again after a restart; 0 as it opens)
    bool low_latency = false;

    static aaudio_data_callback_result_t render(AAudioStream *, void *ref, void *data, int32_t n)
    {
        ((Audio *)ref)->q.take((float *)data, n);
        return AAUDIO_CALLBACK_RESULT_CONTINUE;
    }

    // THE QUEUE's LEAST: what a callback may ask at once and a burst over -- not low-latency
    // (the emulator's, or a phone refusing it), AAudio falls back to a legacy track whose
    // callback asks ~1000 frames: a 10 ms ring gave it a sliver and silence (19136 underruns).
    // (WHAT A CALLBACK MAY ASK: on the low-latency path a burst, and the most one HAS asked
    //  (the queue's max_n) -- not the device's whole buffer, which made 2 bursts' least 16 ms
    //  where 1 burst's was 10.7 on a tablet whose burst is 256 (Ben, 2026-12-09: "the minimum
    //  buffer is 48ms. This is quite laggy"). Off that path, the whole buffer as before.
    //  A callback that asks more later raises it: floor_moved, the writer's to take up)
    size_t floor_frames() const
    {
        const size_t asked = (size_t)std::max(0, q.max_n.load(std::memory_order_relaxed));
        const size_t need = low_latency ? std::max((size_t)burst, asked) : std::max((size_t)bufsz, asked);
        return std::max({2 * frames_min, 2 * (size_t)burst, need + (size_t)burst});
    }
    size_t floor_used = 0;                              // (the least the queue's target was last set by)
    bool floor_moved() const { return stream && floor_frames() > floor_used; }

    // THE DEVICE's OWN BUFFER, UNASKED (the card's AUTO): on the low-latency path TWO BURSTS --
    // Android opens it at its most-cautious (8 bursts, 42.7 ms, on Ben's tablet: 91 ms with the
    // queue it forced), and two is the usual depth of that path. Off it, as the device opened
    static constexpr int AUTO_BURSTS = 2;

    // snd_pcm_set_params: float, interleaved, stereo, the rate asked (the
    // device's own if it will not); the queue the latency asked (microseconds),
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
        burst = std::max(0, AAudioStream_getFramesPerBurst(stream));
        bufsz = bufsz0 = std::max(0, AAudioStream_getBufferSizeInFrames(stream));
        capacity = std::max(0, AAudioStream_getBufferCapacityInFrames(stream));
        low_latency = AAudioStream_getPerformanceMode(stream) == AAUDIO_PERFORMANCE_MODE_LOW_LATENCY;
        const int opened = bufsz;
        if (low_latency && burst > 0 && bufsz > AUTO_BURSTS * burst) {
            const aaudio_result_t rb = AAudioStream_setBufferSizeInFrames(stream, AUTO_BURSTS * burst);
            if (rb > 0)
                bufsz = bufsz0 = rb;
        }
        frames_min = frames;
        asked_us = latency_us;
        q.max_n = 0;                                    // (a stream opened again: what its callbacks ask is not yet known)
        floor_used = floor_frames();
        const size_t tgt = std::max((size_t)rate * latency_us / 1000000, floor_used);
        q.open(std::max(tgt, (size_t)rate / 2), tgt, rate);
        fprintf(stderr, "nvlive: AAudio %u Hz, %s, burst %d, buffer %d frames (opened at %d): the ring %zu frames (%.1f ms)\n", rate,
                low_latency ? "low latency" : "not low latency", burst, bufsz, opened, tgt, 1000.0 * tgt / rate);
        if (AAudioStream_requestStart(stream) != AAUDIO_OK)
            return -EIO;
        return 0;
    }

    // THE AUDIO BUFFER moved while playing (the writer's thread): the queue's target for this
    // many microseconds, its least kept; what it is now, microseconds
    unsigned set_fill(unsigned latency_us)
    {
        asked_us = latency_us;
        floor_used = floor_frames();
        const size_t f = q.set_fill(std::max((size_t)rate * latency_us / 1000000, floor_used));
        return (unsigned)(1000000.0 * f / rate);
    }

    // THE DEVICE's OWN BUFFER, in bursts (AAudio's, between its callback and the mixer: the
    // card's DEVICE BUFFER); 0: as it opened. The queue's least follows it. What it is now, frames
    int set_bursts(int n)
    {
        bursts_asked = n;
        if (!stream || burst <= 0)
            return bufsz;
        const aaudio_result_t r = AAudioStream_setBufferSizeInFrames(stream, n > 0 ? n * burst : bufsz0);
        if (r > 0)
            bufsz = r;
        set_fill(asked_us);
        fprintf(stderr, "nvlive: AAudio's own buffer %d frames (%.1f burst(s), of %d at most): the ring %zu frames\n", bufsz,
                (double)bufsz / burst, capacity, q.fill.load());
        return bufsz;
    }

    // PANIC's (the writer's thread): THE STREAM CLOSED AND OPENED AGAIN, the queue empty -- what a
    // stream that was disconnected, or left in a muddle by a stall, needs; the buffers as they
    // were asked, the dry callbacks' count kept (the card's readout is a difference of it).
    // 0, or the open's error (the writer then keeps time without a device: writei)
    int restart()
    {
        const unsigned r0 = rate;
        const long dry0 = q.dry.load(std::memory_order_relaxed);
        close();
        const int e = set_params(r0, asked_us, (unsigned)frames_min);
        q.dry.store(dry0, std::memory_order_relaxed);
        if (e == 0 && bursts_asked > 0)
            set_bursts(bursts_asked);
        if (e != 0)
            fprintf(stderr, "nvlive: AAudio would not open again (%d)\n", e);
        else if (rate != r0)
            fprintf(stderr, "nvlive: AAudio opened again at %u Hz (it was %u)\n", rate, r0);
        return e;
    }

    // the device's own count of its underruns (its callback late, not ours); under 0: not told
    long xruns() const { return stream ? (long)AAudioStream_getXRunCount(stream) : -1; }

    // snd_pcm_writei: n frames into the queue, waiting while its target is queued; -EPIPE
    // once after a callback found it short (the host's underrun count, as macio's)
    // (no stream -- it would not open again: the writer kept to the clock, so the host plays on
    //  and the next PANIC may try again, where a queue no one takes from would wait for ever)
    long writei(const float *buf, unsigned long n)
    {
        if (!stream) {
            std::this_thread::sleep_for(std::chrono::microseconds(1000000LL * (long long)n / (rate ? rate : 48000)));
            return (long)n;
        }
        return q.put(buf, n);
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
