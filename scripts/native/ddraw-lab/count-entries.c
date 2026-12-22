/* Isolated CPU benchmark, no game or process dependencies. Four ranges
 * of a 563-element test input. Count nonzero uint32_t values, not bits. */
#include <stdint.h>
#if defined(__SSE2__)
#include <emmintrin.h>
typedef __m128i Vec;
#define ZERO _mm_setzero_si128()
#define LOAD(p) _mm_loadu_si128((const Vec *)(p))
#define STEP(acc,p) _mm_sub_epi32(acc, _mm_cmpeq_epi32(LOAD(p),ZERO))
#define ADD(a,b) _mm_add_epi32(a,b)
static inline unsigned sum4(Vec v) {
    v = ADD(v, _mm_srli_si128(v, 8));
    return (unsigned)_mm_cvtsi128_si32(ADD(v, _mm_srli_si128(v, 4)));
}
#elif defined(__aarch64__)
#include <arm_neon.h>
typedef uint32x4_t Vec;
#define ZERO vdupq_n_u32(0)
#define STEP(acc,p) vsubq_u32(acc, vceqzq_u32(vld1q_u32(p)))
#define ADD(a,b) vaddq_u32(a,b)
#define sum4(v) vaddvq_u32(v)
#else
#error This benchmark expects SSE2 or AArch64.
#endif

/* Four independent accumulators. Never read across a gap or past the array. */
static inline __attribute__((always_inline)) unsigned count_span(const uint32_t *p, unsigned n)
{
    Vec a = ZERO, b = ZERO, c = ZERO, d = ZERO;
    unsigned i = 0, zeros = 0;
    for (; i + 16 <= n; i += 16) {
        a = STEP(a, p+i);
        b = STEP(b, p+i+4);
        c = STEP(c, p+i+8);
        d = STEP(d, p+i+12);
    }
    a = ADD(ADD(a,b), ADD(c,d));
    for (; i + 4 <= n; i += 4) a = STEP(a, p+i);
    zeros = sum4(a);
    for (; i < n; ++i) zeros += p[i] == 0;
    return n - zeros;
}

__attribute__((noinline)) unsigned count_entries(const uint32_t *p)
{
    return count_span(p, 265) + count_span(p+266, 9)
         + count_span(p+276, 18) + count_span(p+296, 267);
}
