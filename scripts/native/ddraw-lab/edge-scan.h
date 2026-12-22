/* CPU experiment for packed 0xAARRGGBB rows. No renderer or guest hooks.
 * Source and destination are the same contiguous w*h array. Transparent
 * output keeps alpha zero, so written pixels never become contributors. */
#ifndef EDGE_SCAN_H
#define EDGE_SCAN_H
#include <stdint.h>
#include <stddef.h>

static inline uint64_t edge_channels(uint32_t v) {
    if (!(v >> 24)) return 0;
    /* Six samples fit in each 16-bit lane without carrying into its neighbor. */
    return (UINT64_C(1) << 48) | ((uint64_t)(v & 0xff0000) << 16)
           | ((uint64_t)(v & 0xff00) << 8) | (v & 255u);
}

static inline uint64_t edge_column(const uint32_t *above, const uint32_t *below, size_t x) {
    return (above ? edge_channels(above[x]) : 0) + (below ? edge_channels(below[x]) : 0);
}

static inline uint32_t edge_mean(uint64_t sum) {
    /* ceil(65536/n) for n=1..6. Max error 1530/65536 < 1/6,
       smaller than the least gap from a noninteger quotient to its ceiling. */
    static const uint32_t scale[] = {0, 65536, 32768, 21846, 16384, 13108, 10923};
    uint32_t factor = scale[sum >> 48];
    uint32_t r = ((uint16_t)(sum >> 32) * factor) >> 16;
    uint32_t g = ((uint16_t)(sum >> 16) * factor) >> 16;
    uint32_t b = ((uint16_t)sum * factor) >> 16;
    return (r << 16) | (g << 8) | b;
}

/* A NULL destination checks a previously processed image without writing it.
 * Only fully transparent pixels have an expected value in this check. */
static inline size_t edge_walk(const uint32_t *data, uint32_t *dest, size_t w, size_t h) {
    size_t mismatches = 0;
    if (!w || !h) return 0;
    for (size_t y = 0; y < h; ++y) {
        const uint32_t *row = data + y*w;
        const uint32_t *above = y ? row - w : NULL;
        const uint32_t *below = y+1 < h ? row + w : NULL;
        size_t x = 0;
        while (x < w) {
            if (row[x] >> 24) { ++x; continue; }
            uint64_t left = x ? edge_column(above, below, x-1) : 0;
            uint64_t middle = edge_column(above, below, x);
            do {
                uint64_t right = x+1 < w ? edge_column(above, below, x+1) : 0;
                uint64_t sum = left + middle + right;
                uint32_t value = sum ? edge_mean(sum) : 0;
                if (dest) dest[y*w+x] = value;
                else mismatches += row[x] != value;
                left = middle;
                middle = right;
                ++x;
            } while (x < w && !(row[x] >> 24));
        }
    }
    return mismatches;
}

static inline void edge_scan(uint32_t *data, size_t w, size_t h) {
    edge_walk(data, data, w, h);
}

static inline size_t edge_check(const uint32_t *data, size_t w, size_t h) {
    return edge_walk(data, NULL, w, h);
}
#endif
