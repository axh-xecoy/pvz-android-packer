/* One entry per producer. Caller owns a stable 563-word span throughout
 * the call. Even the four excluded indices are valid, readable words.
 * Compare every bit; the scalar tail does not read past the end. */
#include <stdint.h>
#include "count-cache.h"

#if defined(__SSE2__)
#include <emmintrin.h>
typedef __m128i V4;
#define Z4 _mm_setzero_si128()
#define READ4(p) _mm_loadu_si128((const __m128i *)(p))
#define DIFF(a,b) _mm_xor_si128(a,b)
#define MERGE(a,b) _mm_or_si128(a,b)
#define ALL_ZERO(v) (_mm_movemask_epi8(_mm_cmpeq_epi8((v),Z4)) == 0xffff)
#else
#include <arm_neon.h>
typedef uint32x4_t V4;
#define Z4 vdupq_n_u32(0)
#define READ4(p) vld1q_u32(p)
#define DIFF(a,b) veorq_u32(a,b)
#define MERGE(a,b) vorrq_u32(a,b)
#define ALL_ZERO(v) (vmaxvq_u32(v) == 0)
#endif

static inline __attribute__((always_inline)) int identical(
        const uint32_t *p, const uint32_t *q)
{
    V4 a = Z4, b = Z4, c = Z4, d = Z4;
    for (unsigned i = 0; i < 560; i += 16) {
        a = MERGE(a, DIFF(READ4(p+i), READ4(q+i)));
        b = MERGE(b, DIFF(READ4(p+i+4), READ4(q+i+4)));
        c = MERGE(c, DIFF(READ4(p+i+8), READ4(q+i+8)));
        d = MERGE(d, DIFF(READ4(p+i+12), READ4(q+i+12)));
    }
    return ALL_ZERO(MERGE(MERGE(a,b),MERGE(c,d))) &&
           p[560] == q[560] && p[561] == q[561] && p[562] == q[562];
}

unsigned count_cached(const uint32_t *p, struct count_snapshot *cache)
{
    if (cache->ready && identical(p, cache->words)) {
        ++cache->hits;
        return cache->value;
    }
    ++cache->misses;
    for (unsigned i = 0; i < 563; ++i) cache->words[i] = p[i];
    cache->value = count_entries(cache->words);
    cache->ready = 1;
    return cache->value;
}
