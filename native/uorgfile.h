// uorgfile.h -- THE PLAYER's ORGANS FOR A RENDER (Ben 2026-12-05: best quality renders a
// file's user bank, 019.100 on): the organs the host built (nv_uorgan_build), each with its
// place in the user bank and its frame, written beside a render for nvrender to read.
//
//   "NVUO", version 1, sizeof(OrganSpec), NV_NSLOTS_OrganSpec, n
//   n x { slot, frame program, frame variation, name's length, name }
//   n x OrganSpec, each out-of-line place its table's offset in BLOB (0: zeros, a table left empty)
//   BLOB's length (8 bytes) and BLOB: NV_SLOT_MAX_BYTES zeros, then each table once, 8-aligned
//
// The layout of an export's organs (nvreloc.h), so nvx::relocate makes them addresses again.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <map>
#include <string>
#include <vector>

#include "nv.h"
#include "nvreloc.h"
#include "nvslots.h"

namespace nvuo {

struct Entry {
    int slot = -1, fp = 19, fv = 0;
    std::string name;
};

inline bool write(const std::string &path, const std::vector<Entry> &es, const std::vector<const OrganSpec *> &os)
{
    if (es.size() != os.size())
        return false;
    std::vector<unsigned char> blob(NV_SLOT_MAX_BYTES, 0);
    std::map<const void *, uint64_t> at;          // (a table shared by organs: once)
    std::vector<std::vector<unsigned char>> recs;
    for (const OrganSpec *o : os) {
        std::vector<unsigned char> r(sizeof(OrganSpec));
        memcpy(r.data(), o, sizeof(OrganSpec));
        for (int i = 0; i < NV_NSLOTS_OrganSpec; i++) {
            const NvSlot &s = NV_SLOTS_OrganSpec[i];
            const unsigned char *p;
            memcpy(&p, (const char *)o + s.off, sizeof p);
            uint64_t off = 0;
            bool empty = !p;
            for (unsigned b = 0; !empty && b < s.bytes && p[b] == 0; b++)
                empty = b + 1 == s.bytes;
            if (!empty) {
                auto it = at.find(p);
                if (it == at.end()) {
                    off = blob.size();
                    blob.insert(blob.end(), p, p + s.bytes);
                    blob.resize((blob.size() + 7) / 8 * 8, 0);
                    at[p] = off;
                } else
                    off = it->second;
            }
            memcpy(r.data() + s.off, &off, 8);
        }
        recs.push_back(std::move(r));
    }
    FILE *f = fopen(path.c_str(), "wb");
    if (!f)
        return false;
    const int hd[4] = {1, (int)sizeof(OrganSpec), NV_NSLOTS_OrganSpec, (int)os.size()};
    bool ok = fwrite("NVUO", 1, 4, f) == 4 && fwrite(hd, 4, 4, f) == 4;
    for (const Entry &e : es) {
        const int v[4] = {e.slot, e.fp, e.fv, (int)e.name.size()};
        ok = ok && fwrite(v, 4, 4, f) == 4 && fwrite(e.name.data(), 1, e.name.size(), f) == e.name.size();
    }
    for (const auto &r : recs)
        ok = ok && fwrite(r.data(), 1, r.size(), f) == r.size();
    const long long n = (long long)blob.size();
    ok = ok && fwrite(&n, 8, 1, f) == 1 && fwrite(blob.data(), 1, blob.size(), f) == blob.size();
    return fclose(f) == 0 && ok;
}

// ...read: the entries, the organs made addresses (mem and blob held by the caller as long as they play)
inline bool read(const std::string &path, std::vector<Entry> &es, std::vector<uint64_t> &mem, std::vector<uint64_t> &blob,
                 std::string &why)
{
    FILE *f = fopen(path.c_str(), "rb");
    if (!f) {
        why = "cannot open " + path;
        return false;
    }
    char m[4];
    int hd[4];
    bool ok = fread(m, 1, 4, f) == 4 && !memcmp(m, "NVUO", 4) && fread(hd, 4, 4, f) == 4 && hd[0] == 1;
    if (ok && (hd[1] != (int)sizeof(OrganSpec) || hd[2] != NV_NSLOTS_OrganSpec)) {
        fclose(f);
        why = "its organs are another build's";
        return false;
    }
    const int n = ok ? hd[3] : 0;
    ok = ok && n >= 0 && n <= 1024;
    es.assign(ok ? n : 0, Entry());
    for (int i = 0; ok && i < n; i++) {
        int v[4];
        ok = fread(v, 4, 4, f) == 4 && v[3] >= 0 && v[3] < 4096;
        if (ok) {
            es[i].slot = v[0], es[i].fp = v[1], es[i].fv = v[2];
            es[i].name.resize(v[3]);
            ok = fread(&es[i].name[0], 1, v[3], f) == (size_t)v[3];
        }
    }
    mem.assign(ok ? ((size_t)n * sizeof(OrganSpec) + 7) / 8 : 0, 0);
    ok = ok && fread(mem.data(), sizeof(OrganSpec), n, f) == (size_t)n;
    long long bl = 0;
    ok = ok && fread(&bl, 8, 1, f) == 1 && bl >= NV_SLOT_MAX_BYTES && bl < (1LL << 34);
    blob.assign(ok ? ((size_t)bl + 7) / 8 : 0, 0);
    ok = ok && fread(blob.data(), 1, (size_t)bl, f) == (size_t)bl;
    fclose(f);
    nvx::Blob B{(const unsigned char *)blob.data(), bl};
    for (int i = 0; ok && i < n; i++)
        ok = nvx::relocate((char *)mem.data() + sizeof(OrganSpec) * (size_t)i, NV_SLOTS_OrganSpec, NV_NSLOTS_OrganSpec, B);
    if (!ok)
        why = "its organs are not whole";
    return ok;
}

} // namespace nvuo
