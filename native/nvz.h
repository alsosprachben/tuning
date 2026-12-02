// nvz.h -- THE SOUND DATA UNPACKED (examples/nvx_pack.py's sound.nvz: the live
// export and the file export in one indexed file of their real content, 29 MB
// for 2.6 GB -- NoteClass and OrganSpec are fixed-size, most of each zero).
// Each member is written as a file whose all-zero blocks are holes (ftruncate,
// then only the stored blocks written): the engine maps it exactly as it maps
// an export today -- the same bytes, the same memory, a fraction of the disk.
// Unpacked once into DIR/<key>/ (the key: the pack's sha256, its first 16
// hex digits), a stamp written last; the same pack again is found and used.
// The pack opened through exportfile.h's windows: a path, or Android's APK
// asset window ("fd:N:START:LEN"). Raw deflate blocks (zlib, -15 window bits).
// The format: nvx_pack.py's docstring.
#pragma once
#include <cerrno>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <dirent.h>
#include <fcntl.h>
#include <map>
#include <string>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>
#include <zlib.h>

#include "exportfile.h"

namespace nvz {

struct Member {
    std::string name;
    uint64_t size = 0;
    std::vector<uint32_t> tab;          // (per block: 0 a hole, else a record's number + 1)
};
struct Pack {
    uint32_t bs = 0;
    uint64_t data_off = 0;
    std::string key;                    // (the sha256 in hex)
    std::vector<Member> mem;
    std::vector<std::pair<uint64_t, uint32_t>> recs;
};

inline bool rd(const nvx::Window &w, uint64_t at, void *p, size_t n)
{
    if ((int64_t)(at + n) > w.len)
        return false;
    size_t got = 0;
    while (got < n) {
        const ssize_t r = pread(w.fd, (char *)p + got, n - got, (off_t)(w.start + at + got));
        if (r <= 0)
            return false;
        got += (size_t)r;
    }
    return true;
}

// the index, read from the head of the pack
inline bool read_index(const nvx::Window &w, Pack &P, std::string &err)
{
    unsigned char h[60];
    if (!rd(w, 0, h, 60) || memcmp(h, "NVZ1", 4) != 0) {
        err = "not a sound.nvz";
        return false;
    }
    uint32_t ver, nm, nr;
    memcpy(&ver, h + 4, 4);
    memcpy(&P.bs, h + 8, 4);
    memcpy(&nm, h + 12, 4);
    memcpy(&nr, h + 16, 4);
    memcpy(&P.data_off, h + 20, 8);
    if (ver != 1 || P.bs == 0 || P.bs > (1u << 24) || nm > 64) {
        err = "a sound.nvz of another version (" + std::to_string(ver) + ")";
        return false;
    }
    static const char *HX = "0123456789abcdef";
    for (int i = 28; i < 60; i++) {
        P.key += HX[h[i] >> 4];
        P.key += HX[h[i] & 15];
    }
    uint64_t at = 60;
    for (uint32_t m = 0; m < nm; m++) {
        Member M;
        uint32_t ln = 0, nb = 0;
        if (!rd(w, at, &ln, 4) || ln > 4096)
            return err = "its index is cut short", false;
        M.name.resize(ln);
        if (!rd(w, at + 4, &M.name[0], ln) || !rd(w, at + 4 + ln, &M.size, 8) || !rd(w, at + 12 + ln, &nb, 4))
            return err = "its index is cut short", false;
        at += 16 + ln;
        if ((uint64_t)nb != (M.size + P.bs - 1) / P.bs)
            return err = "its index does not add up", false;
        M.tab.resize(nb);
        if (!rd(w, at, M.tab.data(), 4ull * nb))
            return err = "its index is cut short", false;
        at += 4ull * nb;
        if (M.name.find('/') != std::string::npos || M.name.empty())
            return err = "a member's name is not a plain name", false;
        P.mem.push_back(std::move(M));
    }
    P.recs.resize(nr);
    for (uint32_t r = 0; r < nr; r++) {
        unsigned char b[12];
        if (!rd(w, at + 12ull * r, b, 12))
            return err = "its index is cut short", false;
        memcpy(&P.recs[r].first, b, 8);
        memcpy(&P.recs[r].second, b + 8, 4);
    }
    return true;
}

inline bool mkdirs(const std::string &d)
{
    if (d.empty())
        return false;
    struct stat s;
    if (stat(d.c_str(), &s) == 0)
        return S_ISDIR(s.st_mode);
    const size_t sl = d.rfind('/');
    if (sl != std::string::npos && sl > 0 && !mkdirs(d.substr(0, sl)))
        return false;
    return mkdir(d.c_str(), 0755) == 0 || errno == EEXIST;
}

// (an older pack's unpacked members under the same root: removed -- only
//  directories named by a 16-digit key, only the files a pack writes)
inline void tidy(const std::string &root, const std::string &keep)
{
    DIR *dd = opendir(root.c_str());
    if (!dd)
        return;
    std::vector<std::string> old;
    while (dirent *e = readdir(dd)) {
        const std::string n = e->d_name;
        if (n.size() == 16 && n != keep && n.find_first_not_of("0123456789abcdef") == std::string::npos)
            old.push_back(root + "/" + n);
    }
    closedir(dd);
    for (const std::string &d : old) {
        if (DIR *od = opendir(d.c_str())) {
            std::vector<std::string> fs;
            while (dirent *e = readdir(od)) {
                const std::string n = e->d_name;
                const bool ours = n == ".done" || (n.size() > 4 && (n.compare(n.size() - 4, 4, ".nvx") == 0
                                                                     || n.compare(n.size() - 4, 4, ".tmp") == 0));
                if (ours)
                    fs.push_back(d + "/" + n);
            }
            closedir(od);
            for (const std::string &f : fs)
                unlink(f.c_str());
        }
        rmdir(d.c_str());
    }
}

struct Result {
    bool ok = false;
    bool fresh = false;                 // (unpacked now; false: found from before)
    std::string err, dir, key;
    std::map<std::string, std::string> paths;   // (a member's name -> its file)
    double seconds = 0;
    double disk_mb = 0, size_mb = 0;
};

// THE PACK at PATH (a path or "fd:N:START:LEN") unpacked under ROOT: its
// members' files, DIR/<key>/<name>
inline Result unpack(const std::string &path, const std::string &root)
{
    Result R;
    const auto t0 = std::chrono::steady_clock::now();
    nvx::Window w;
    if (!nvx::open_window(path.c_str(), w)) {
        R.err = "cannot open " + path;
        return R;
    }
    Pack P;
    if (!read_index(w, P, R.err)) {
        close(w.fd);
        return R;
    }
    R.key = P.key;
    R.dir = root + "/" + P.key.substr(0, 16);
    for (const Member &M : P.mem)
        R.paths[M.name] = R.dir + "/" + M.name;
    // (found: the stamp holds this key, and every member is there at its size)
    {
        bool have = false;
        if (FILE *f = fopen((R.dir + "/.done").c_str(), "r")) {
            char b[80] = {};
            have = fgets(b, sizeof b, f) && P.key == std::string(b).substr(0, 64);
            fclose(f);
        }
        for (const Member &M : P.mem) {
            struct stat s;
            have = have && stat(R.paths[M.name].c_str(), &s) == 0 && (uint64_t)s.st_size == M.size;
        }
        if (have) {
            close(w.fd);
            R.ok = true;
            return R;
        }
    }
    if (!mkdirs(R.dir)) {
        close(w.fd);
        R.err = "cannot make " + R.dir;
        return R;
    }
    unlink((R.dir + "/.done").c_str());
    std::vector<unsigned char> in, out(P.bs);
    for (const Member &M : P.mem) {
        const std::string tmp = R.paths[M.name] + ".tmp";
        const int o = ::open(tmp.c_str(), O_WRONLY | O_CREAT | O_TRUNC, 0644);
        if (o < 0 || ftruncate(o, (off_t)M.size) != 0) {
            R.err = "cannot write " + tmp + ": " + strerror(errno);
            if (o >= 0)
                close(o);
            close(w.fd);
            return R;
        }
        for (size_t i = 0; i < M.tab.size(); i++) {
            if (!M.tab[i])
                continue;                       // (a hole: never written)
            if (M.tab[i] > P.recs.size()) {
                R.err = "its index names a block it does not hold";
                break;
            }
            const auto &rc = P.recs[M.tab[i] - 1];
            in.resize(rc.second);
            const uint64_t n = std::min<uint64_t>(P.bs, M.size - (uint64_t)i * P.bs);
            z_stream z{};
            bool good = rd(w, P.data_off + rc.first, in.data(), rc.second) && inflateInit2(&z, -15) == Z_OK;
            if (good) {
                z.next_in = in.data();
                z.avail_in = rc.second;
                z.next_out = out.data();
                z.avail_out = (uInt)n;
                good = inflate(&z, Z_FINISH) == Z_STREAM_END && z.total_out == n;
                inflateEnd(&z);
            }
            if (!good || pwrite(o, out.data(), (size_t)n, (off_t)((uint64_t)i * P.bs)) != (ssize_t)n) {
                R.err = "block " + std::to_string(i) + " of " + M.name + " would not unpack";
                break;
            }
        }
        struct stat s;
        if (fstat(o, &s) == 0) {
            R.disk_mb += s.st_blocks * 512.0 / 1e6;
            R.size_mb += s.st_size / 1e6;
        }
        close(o);
        if (!R.err.empty() || rename(tmp.c_str(), R.paths[M.name].c_str()) != 0) {
            if (R.err.empty())
                R.err = "cannot rename " + tmp;
            unlink(tmp.c_str());
            close(w.fd);
            return R;
        }
    }
    close(w.fd);
    if (FILE *f = fopen((R.dir + "/.done").c_str(), "w")) {     // (the stamp, last: a cut-short unpack is redone)
        fprintf(f, "%s\n", P.key.c_str());
        fclose(f);
    }
    tidy(root, P.key.substr(0, 16));
    R.ok = R.fresh = true;
    R.seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    return R;
}

// the log's line for a result
inline std::string say(const Result &R)
{
    if (!R.ok)
        return "the sound data would not unpack: " + R.err;
    if (!R.fresh)
        return "the sound data: " + R.dir + " (unpacked before)";
    char b[256];
    snprintf(b, sizeof b, "the sound data unpacked into %s in %.1f s: %.0f MB on disk for %.0f MB", R.dir.c_str(),
             R.seconds, R.disk_mb, R.size_mb);
    return b;
}

}   // namespace nvz
