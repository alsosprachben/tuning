// nvown.h -- A COPY THAT CHANGES A TABLE TAKES ITS OWN FIRST (the compact
// layout, nv.h's NV_OUT): a class's or an organ's out-of-line tables are
// shared -- with the export's map, with the class it was copied from -- and
// read-only. A copy made to be changed (a cabinet's, a pickup's, a VOICE
// knob's variant) copies the struct, so its tables are still its source's;
// before it writes one:
//     double *db = NV_OWN(*d, NoteClass, bn_db);      // (d->bn_db is d's own now)
//     db[i] = ...;
// and to empty one:  NV_EMPTY(*d, lay_hz);            // (the shared zeros)
// A COPY KEPT PAST ITS SOURCE -- a variant in a cache that outlives the export
// its class came from (the tables it shares are that export's map, gone with
// it) -- takes every table at once: own_all. And a cache that asks "is the
// class still what I built from?" keeps it as it WAS (keep, same): the struct
// and its tables' bytes, what a memcmp of the whole struct compared while the
// tables lay in it.
// The tables taken live in an ARENA: the process's by default, kept for good
// -- as the copies themselves are (made once and kept; a variant replaced is
// kept too, a cache built from it may still hold it). A caller that makes
// copies to look at and drop (a check) uses its own: nv_own_new,
// nv_own_use (this thread's, until nv_own_use(nullptr)), nv_own_free.
#pragma once
#include <algorithm>
#include <cstddef>
#include <cstring>
#include <memory>
#include <mutex>
#include <unordered_map>
#include <utility>
#include <vector>

#include "nv.h"
#include "nvslots.h"

namespace nv {
namespace own {

struct Arena {
    std::mutex mu;
    std::vector<std::unique_ptr<double[]>> mem;    // (doubles: every table's alignment)
    // (where a table was taken -- the field's own address -- and the table given there: a field
    //  still holding it is its struct's own; a copy of the struct lies elsewhere, and takes again)
    std::unordered_map<const void *, const void *> mine;
    size_t bytes = 0;
};
inline Arena g_arena;
inline thread_local Arena *t_arena = nullptr;
inline Arena &arena() { return t_arena ? *t_arena : g_arena; }

// (the zeros every empty table is: as long as the longest)
inline const void *zeros()
{
    static const double z[(NV_SLOT_MAX_BYTES + 7) / 8 + 1] = {};
    return z;
}

// the table at a place (at: where a field of the struct being changed keeps its table's
// address) made that struct's own -- its bytes copied, the field pointing at the copy --
// and handed back to be written
inline void *take_at(void *at, size_t bytes)
{
    Arena &a = arena();
    std::lock_guard<std::mutex> lk(a.mu);
    const void *cur;
    memcpy(&cur, at, sizeof cur);
    auto it = a.mine.find(at);
    if (it != a.mine.end() && it->second == cur)
        return const_cast<void *>(cur);
    std::unique_ptr<double[]> p(new double[(bytes + 7) / 8]());
    if (cur)
        memcpy(p.get(), cur, bytes);
    void *q = p.get();
    a.mine[at] = q;
    a.mem.push_back(std::move(p));
    a.bytes += bytes;
    memcpy(at, &q, sizeof q);
    return q;
}
template <class T> T *take(const T *&slot, size_t bytes) { return static_cast<T *>(take_at(&slot, bytes)); }

// (the table a struct's place i holds: an empty place the zeros)
inline const void *table(const void *rec, const NvSlot *slots, int i)
{
    const void *p;
    memcpy(&p, (const char *)rec + slots[i].off, sizeof p);
    return p ? p : zeros();
}
inline bool empty(const void *p, size_t bytes) { return p == zeros() || memcmp(p, zeros(), bytes) == 0; }

// every table of a struct made its own (an empty one the zeros, which are the process's)
inline void own_all(void *rec, const NvSlot *slots, int n)
{
    for (int i = 0; i < n; i++) {
        void *at = (char *)rec + slots[i].off;
        if (empty(table(rec, slots, i), slots[i].bytes)) {
            const void *z = zeros();
            memcpy(at, &z, sizeof z);
        } else {
            take_at(at, slots[i].bytes);
        }
    }
}
inline void own_all(NoteClass *k) { own_all(k, NV_SLOTS_NoteClass, NV_NSLOTS_NoteClass); }
inline void own_all(OrganSpec *o) { own_all(o, NV_SLOTS_OrganSpec, NV_NSLOTS_OrganSpec); }

// A CLASS AS IT WAS: the struct, and each table's bytes (none kept: an empty one)
struct Was {
    std::unique_ptr<NoteClass> k;
    std::vector<std::vector<unsigned char>> tab;
};
// (the struct's bytes that are not places: [from, to) pairs, in order)
inline const std::vector<std::pair<unsigned, unsigned>> &between()
{
    static const std::vector<std::pair<unsigned, unsigned>> g = [] {
        std::vector<unsigned> at;
        for (int i = 0; i < NV_NSLOTS_NoteClass; i++)
            at.push_back(NV_SLOTS_NoteClass[i].off);
        std::sort(at.begin(), at.end());
        std::vector<std::pair<unsigned, unsigned>> out;
        unsigned from = 0;
        for (unsigned a : at) {
            if (a > from)
                out.emplace_back(from, a);
            from = a + (unsigned)sizeof(void *);
        }
        if (from < sizeof(NoteClass))
            out.emplace_back(from, (unsigned)sizeof(NoteClass));
        return out;
    }();
    return g;
}
inline void keep(Was &w, const NoteClass &k)
{
    w.k.reset(new NoteClass(k));
    w.tab.assign(NV_NSLOTS_NoteClass, {});
    for (int i = 0; i < NV_NSLOTS_NoteClass; i++) {
        const unsigned char *p = (const unsigned char *)table(&k, NV_SLOTS_NoteClass, i);
        if (!empty(p, NV_SLOTS_NoteClass[i].bytes))
            w.tab[(size_t)i].assign(p, p + NV_SLOTS_NoteClass[i].bytes);
    }
}
inline bool same(const Was &w, const NoteClass &k)
{
    if (!w.k)
        return false;
    for (const auto &g : between())
        if (memcmp((const char *)w.k.get() + g.first, (const char *)&k + g.first, g.second - g.first) != 0)
            return false;
    for (int i = 0; i < NV_NSLOTS_NoteClass; i++) {
        const void *p = table(&k, NV_SLOTS_NoteClass, i);
        const std::vector<unsigned char> &t = w.tab[(size_t)i];
        if (t.empty() ? !empty(p, NV_SLOTS_NoteClass[i].bytes) : memcmp(p, t.data(), t.size()) != 0)
            return false;
    }
    return true;
}

// a class made here from nothing (zeroed): every table the shared zeros, as a class's unused ones are
inline void blank(NoteClass *k)
{
    for (int i = 0; i < NV_NSLOTS_NoteClass; i++)
        *(const void **)((char *)k + NV_SLOTS_NoteClass[i].off) = zeros();
}

}  // namespace own
}  // namespace nv

#define NV_OWN(obj, Struct, field) nv::own::take((obj).field, NV_BYTES_##Struct##_##field)
#define NV_EMPTY(obj, field) ((obj).field = static_cast<decltype((obj).field)>(nv::own::zeros()))

extern "C" {
void *nv_own_new(void);
void nv_own_use(void *arena);
void nv_own_free(void *arena);
const void *nv_own_zeros(void);
int nv_slots(int which, int cap, unsigned *off, unsigned *bytes);
}
