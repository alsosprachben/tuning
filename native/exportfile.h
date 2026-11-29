// exportfile.h -- AN EXPORT WHERE IT LIES: a path, or a window of an open
// file -- "fd:N:START:LEN", the bytes START..START+LEN of descriptor N.
// Android's APK keeps the exports as stored (uncompressed) assets, and the
// asset manager hands out the APK's descriptor and the asset's place in it
// (AAsset_openFileDescriptor64): the engine reads and maps them there, no
// copy on the phone. Every reader (host.cpp's, nvrender's, nvroomtail's)
// opens through these, so a window reads as a whole file: its FILE's
// positions from the window's start, its map the window's bytes.
#pragma once

#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

namespace nvx {

struct Window {
    int fd = -1;            // (its own: dup'd for a window, opened for a path)
    int64_t start = 0, len = 0;
};

// the window a path names: true where it opens (and is not empty)
inline bool open_window(const char *path, Window &w)
{
    long long fd = -1, st = 0, ln = 0;
    if (!strncmp(path, "fd:", 3) && sscanf(path + 3, "%lld:%lld:%lld", &fd, &st, &ln) == 3) {
        w.fd = dup((int)fd);
        w.start = st;
        w.len = ln;
    } else {
        w.fd = ::open(path, O_RDONLY);
        struct stat s;
        if (w.fd >= 0 && fstat(w.fd, &s) == 0) {
            w.start = 0;
            w.len = (int64_t)s.st_size;
        }
    }
    if (w.fd >= 0 && w.len > 0)
        return true;
    if (w.fd >= 0)
        ::close(w.fd);
    w.fd = -1;
    return false;
}

// ---- the window as a FILE (a cookie stream over pread, its own position) ----
struct Cookie {
    int fd;
    int64_t start, len, pos;
};
inline long cookie_read(Cookie *c, char *buf, size_t n)
{
    if (c->pos >= c->len)
        return 0;
    if ((int64_t)n > c->len - c->pos)
        n = (size_t)(c->len - c->pos);
    const ssize_t r = pread(c->fd, buf, n, (off_t)(c->start + c->pos));
    if (r > 0)
        c->pos += r;
    return (long)r;
}
inline int64_t cookie_seek(Cookie *c, int64_t off, int whence)
{
    const int64_t at = whence == SEEK_SET ? off : whence == SEEK_CUR ? c->pos + off : c->len + off;
    if (at < 0) {
        errno = EINVAL;
        return -1;
    }
    c->pos = at;
    return at;
}
inline int cookie_close(Cookie *c)
{
    ::close(c->fd);
    delete c;
    return 0;
}

// the window as a FILE, read only; the window's descriptor its own (closed with it)
inline FILE *fopen_window(Window &w)
{
    if (w.start == 0) {                         // (a whole file: an ordinary stream)
        FILE *f = fdopen(dup(w.fd), "rb");
        return f;
    }
    Cookie *c = new Cookie{dup(w.fd), w.start, w.len, 0};
#if defined(__ANDROID__) || defined(__APPLE__)
    FILE *f = funopen(
        c, [](void *k, char *b, int n) -> int { return (int)cookie_read((Cookie *)k, b, (size_t)n); }, nullptr,
        [](void *k, fpos_t o, int wh) -> fpos_t { return (fpos_t)cookie_seek((Cookie *)k, (int64_t)o, wh); },
        [](void *k) -> int { return cookie_close((Cookie *)k); });
#else
    cookie_io_functions_t io;
    io.read = [](void *k, char *b, size_t n) -> ssize_t { return (ssize_t)cookie_read((Cookie *)k, b, n); };
    io.write = nullptr;
    io.seek = [](void *k, off64_t *o, int wh) -> int {
        const int64_t r = cookie_seek((Cookie *)k, (int64_t)*o, wh);
        if (r < 0)
            return -1;
        *o = (off64_t)r;
        return 0;
    };
    io.close = [](void *k) -> int { return cookie_close((Cookie *)k); };
    FILE *f = fopencookie(c, "rb", io);
#endif
    if (!f)
        cookie_close(c);
    return f;
}

// the window mapped (private: PROT_WRITE copies on write, never to the file):
// its first byte, or nullptr. The map starts on the page below the window's
// start; unmap() finds it again from the pointer.
inline void *map(const Window &w, int prot)
{
    const int64_t pg = sysconf(_SC_PAGESIZE);
    const int64_t below = w.start % pg;
    void *m = mmap(nullptr, (size_t)(w.len + below), prot, MAP_PRIVATE, w.fd, (off_t)(w.start - below));
    return m == MAP_FAILED ? nullptr : (unsigned char *)m + below;
}
inline void unmap(const void *p, size_t len)
{
    const uintptr_t pg = (uintptr_t)sysconf(_SC_PAGESIZE), below = (uintptr_t)p % pg;
    munmap((void *)((uintptr_t)p - below), len + below);
}

inline void close_window(Window &w)
{
    if (w.fd >= 0)
        ::close(w.fd);
    w.fd = -1;
}

}  // namespace nvx
