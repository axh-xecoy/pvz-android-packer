#include <assert.h>
#include <stdio.h>
#include "count-cache.h"

static unsigned reference(const uint32_t *p) {
    unsigned n = 0;
    for (unsigned i = 0; i < 563; ++i) {
        if (i != 265 && i != 275 && i != 294 && i != 295)
            n += p[i] != 0;
    }
    return n;
}

static void check(struct count_snapshot *cache, uint32_t *p) {
    unsigned expected = reference(p);
    unsigned misses = cache->misses, hits = cache->hits;
    assert(count_cached(p, cache) == expected);
    assert(cache->misses == misses+1 && cache->hits == hits);
    assert(count_cached(p, cache) == expected);
    assert(cache->misses == misses+1 && cache->hits == hits+1);
}

int main(void) {
    for (unsigned off = 0; off < 4; ++off) {
        uint32_t words[566] = {0}, *p = words + off;
        struct count_snapshot cache = {0};
        check(&cache, p);
        for (unsigned i = 0; i < 563; ++i) {
            p[i] = 1u << (i % 32);
            check(&cache, p);
            p[i] ^= 0xaaaaaaaaU;
            check(&cache, p);
        }
        for (unsigned i = 563; i > 0; --i) {
            p[i-1] = 0;
            check(&cache, p);
        }
    }
    puts("13520 snapshot checks passed");
}
