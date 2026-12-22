#ifndef COUNT_CACHE_H
#define COUNT_CACHE_H
#include <stdint.h>

struct count_snapshot {
    uint32_t ready, value, misses, hits;
    uint32_t words[563];
};

unsigned count_entries(const uint32_t *p);
unsigned count_cached(const uint32_t *p, struct count_snapshot *cache);
#endif
