// nvown.h -- A COPY THAT CHANGES A TABLE TAKES ITS OWN FIRST (the compact
// layout, nv.h's NV_OUT): a class's or an organ's out-of-line tables are
// shared -- with the export's map, with the class it was copied from -- and
// read-only. A copy made to be changed (a cabinet's, a pickup's, a VOICE
// knob's variant) copies the struct, so its tables are still its source's;
// before it writes one:
//     double *db = NV_OWN(*d, NoteClass, bn_db);      // (d->bn_db is d's own now)
//     db[i] = ...;
// and to empty one:  NV_EMPTY(*d, lay_hz);            // (the shared zeros)
// The tables taken live in an ARENA: the process's by default, kept for good
// -- as the copies themselves are (made once and kept; a variant replaced is
// kept too, a cache built from it may still hold it). A caller that makes
// copies to look at and drop (a check) uses its own: nv_own_new,
// nv_own_use (this thread's, until nv_own_use(nullptr)), nv_own_free.
#pragma once
#include <cstddef>
#include <cstring>
#include <memory>
#include <mutex>
#include <unordered_map>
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

// the table at slot (a field of the struct being changed) made that struct's own -- its
// bytes copied, the field pointing at the copy -- and handed back to be written
template <class T> T *take(const T *&slot, size_t bytes)
{
    Arena &a = arena();
    std::lock_guard<std::mutex> lk(a.mu);
    auto it = a.mine.find(&slot);
    if (it != a.mine.end() && it->second == slot)
        return const_cast<T *>(slot);
    std::unique_ptr<double[]> p(new double[(bytes + 7) / 8]());
    if (slot)
        memcpy(p.get(), slot, bytes);
    T *q = reinterpret_cast<T *>(p.get());
    a.mine[&slot] = q;
    a.mem.push_back(std::move(p));
    a.bytes += bytes;
    slot = q;
    return q;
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
