// nvreloc.h -- AN EXPORT's TABLES WHERE THEY LIE (the compact layout: nv.h's
// NV_OUT, native.py's rule). After its organs an export holds BLOB: the
// tables the classes and the organs keep out of line, each once however many
// hold it -- "BLOB", the places a class and an organ have (this build's must
// be the same: NV_NSLOTS_*), a pad's length and the pad, the tables' length
// (8 bytes) and the tables, 8-aligned in the file, beginning with zeros as
// long as the longest table. In a class or an organ as the file holds it,
// each out-of-line place is its table's offset in BLOB (0: those zeros, a
// table left empty); relocate() makes each the address, in the map, once.
// The structs themselves are kept sparse and made in memory (read_sparse);
// the tables are the file's, read where they lie.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>

#include "nvslots.h"

namespace nvx {

struct Blob {
    const unsigned char *p = nullptr;
    long long n = 0;
};

// BLOB read at f's place, the file mapped at map (maplen bytes): f left after it
inline bool read_blob(FILE *f, const unsigned char *map, long long maplen, Blob &B)
{
    char tag[4];
    int nc = 0, no = 0, pad = 0;
    long long n = 0;
    if (fread(tag, 1, 4, f) != 4 || memcmp(tag, "BLOB", 4) != 0 || fread(&nc, 4, 1, f) != 1 || fread(&no, 4, 1, f) != 1
        || fread(&pad, 4, 1, f) != 1 || nc != NV_NSLOTS_NoteClass || no != NV_NSLOTS_OrganSpec || pad < 0 || pad > 64
        || fseek(f, pad, SEEK_CUR) != 0 || fread(&n, 8, 1, f) != 1)
        return false;
    const long at = ftell(f);
    if (!map || at < 0 || at % 8 != 0 || n < NV_SLOT_MAX_BYTES || (long long)at + n > maplen || fseek(f, (long)n, SEEK_CUR) != 0)
        return false;
    B.p = map + at;
    B.n = n;
    return true;
}

// a struct's out-of-line places made addresses (false: a place past the tables' end).
// zeros: tables that do not begin with the run of zeros (a struct kept by itself, with
// the few tables it has: live's free strings') -- a place of 0 is this, an empty table
inline bool relocate(void *rec, const NvSlot *slots, int n, const Blob &B, const void *zeros = nullptr)
{
    for (int i = 0; i < n; i++) {
        uint64_t v;
        memcpy(&v, (char *)rec + slots[i].off, 8);
        if (v + slots[i].bytes > (uint64_t)B.n && !(zeros && v == 0))
            return false;
        const void *p = zeros && v == 0 ? zeros : (const void *)(B.p + v);
        memcpy((char *)rec + slots[i].off, &p, 8);
    }
    return true;
}

// STRUCTS KEPT SPARSE (a class is 9 KB, an organ 170 KB, most of each zeros
// still -- every family's fields at once): in the file n structs of `size`
// bytes are a length (8 bytes) and that many bytes of run-length streams,
// one a struct -- a varint of zeros, a varint of bytes, the bytes, ... to
// the struct's size. Made here in memory of the reader's own (mem: 8-aligned,
// zeroed): a struct's page was the process's own from the first place made
// an address anyway. No file is written: there is nothing to unpack.
inline bool read_sparse(FILE *f, std::vector<uint64_t> &mem, size_t n, size_t size)
{
    long long enc = 0;
    if (fread(&enc, 8, 1, f) != 1 || enc < 0)
        return false;
    std::vector<unsigned char> src((size_t)enc);
    if (enc && fread(src.data(), 1, (size_t)enc, f) != (size_t)enc)
        return false;
    mem.assign((n * size + 7) / 8, 0);
    unsigned char *dst = (unsigned char *)mem.data();
    size_t k = 0;
    auto vi = [&](size_t &v) {
        v = 0;
        for (int sh = 0; sh <= 56; sh += 7) {
            if (k >= src.size())
                return false;
            const unsigned char b = src[k++];
            v |= (size_t)(b & 0x7F) << sh;
            if (!(b & 0x80))
                return true;
        }
        return false;
    };
    for (size_t i = 0; i < n; i++) {
        size_t pos = 0;
        while (pos < size) {
            size_t z = 0, m = 0;
            if (!vi(z) || !vi(m) || pos + z + m > size || k + m > src.size() || z + m == 0)
                return false;
            pos += z;
            memcpy(dst + i * size + pos, src.data() + k, m);
            k += m;
            pos += m;
        }
    }
    return k == src.size();
}

// ROWS KEPT SPARSE (the kits' strike parameters: 858 of 16384 keys have any):
// a count, then each row that holds anything -- its number, its width
// doubles -- read into out (rows x width, zeroed by its owner)
inline bool read_sparse_rows(FILE *f, double *out, int rows, int width)
{
    int n = 0;
    if (fread(&n, 4, 1, f) != 1 || n < 0 || n > rows)
        return false;
    for (int i = 0; i < n; i++) {
        int r = 0;
        if (fread(&r, 4, 1, f) != 1 || r < 0 || r >= rows || fread(out + (size_t)r * width, 8, width, f) != (size_t)width)
            return false;
    }
    return true;
}

}  // namespace nvx
