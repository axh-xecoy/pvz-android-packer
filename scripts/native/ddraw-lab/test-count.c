#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

unsigned count_entries(const uint32_t *);

static void verify(const uint32_t *p) {
    unsigned expected = 0;
    for (unsigned i = 0; i < 563; ++i)
        if (i != 265 && i != 275 && i != 294 && i != 295 && p[i]) ++expected;
    unsigned actual = count_entries(p);
    if (actual != expected) {
        fprintf(stderr, "got %u, expected %u\n", actual, expected);
        exit(1);
    }
}

int main(void) {
    uint32_t state = 54321;
    for (unsigned offset = 0; offset < 4; ++offset) {
        uint32_t data[566], *p = data + offset;
        memset(data, 0, sizeof(data));
        verify(p);
        for (unsigned i = 0; i < 563; ++i) {
            p[i] = 0x80000000u;
            verify(p);
            p[i] = 0;
        }
        memset(data, 255, sizeof(data));
        verify(p);
        for (unsigned k = 0; k < 10000; ++k) {
            for (unsigned i = 0; i < 563; ++i) {
                state = state * 1664525u + 1013904223u;
                p[i] = (state >> 24) < (k & 255) ? state : 0;
            }
            verify(p);
        }
    }
    puts("42260 comparisons passed");
    return 0;
}
