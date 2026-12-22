/* Private to a matched pair of lab binaries. No changes to the packet ABI. */
#pragma once
#include <linux/futex.h>
#include <sys/syscall.h>
#include <unistd.h>
#include <errno.h>
#include <time.h>

enum {
    LAB_PAIR = 1u << 8, LAB_EVENT = 1u << 9,
    LAB_BATCH = 1u << 10, LAB_LARGE = 1u << 11,
    LAB_ARMED = 1u << 12, LAB_FULL = 1u << 13, LAB_SEEN = 1u << 14
};

#ifndef GL_SERVER
static inline void lab_notify(RingBuffer *r, bool force) {
    unsigned flags = atomic_load_explicit(r->status, memory_order_seq_cst);
    if (!(flags & LAB_ARMED)) return;
    if (!force && (flags & LAB_BATCH)) {
        uint32_t bytes = atomic_load(r->tail) - atomic_load(r->head);
        if (bytes < ((flags & LAB_LARGE) ? 32768u : 8192u)) return;
    }
    if (atomic_fetch_and(r->status, ~LAB_ARMED) & LAB_ARMED)
        syscall(SYS_futex, r->status, FUTEX_WAKE, 1, NULL, NULL, 0);
}

/* Only claim space that fits now. The original split sender handles wraps,
   large messages and backpressure, including payloads as large as the ring. */
static inline bool lab_pair(RingBuffer *r, short op, const void *p, int n) {
    unsigned flags = atomic_load_explicit(r->status, memory_order_relaxed);
    if (!(flags & LAB_SEEN)) atomic_fetch_or(r->status, LAB_SEEN);
    if (!(flags & LAB_PAIR) || (unsigned)n > 65536u) return false;
    uint32_t tail = atomic_load_explicit(r->tail, memory_order_relaxed);
    uint32_t used = tail - atomic_load_explicit(r->head, memory_order_acquire);
    uint32_t offset = tail & (r->bufferSize - 1);
    uint32_t total = HEADER_SIZE + (uint32_t)n;
    if (total > r->bufferSize - offset || used > r->bufferSize - total) return false;
    char *dst = (char *)r->buffer + offset;
    memcpy(dst, &op, 2);
    memcpy(dst + 2, &n, 4);
    if (n) memcpy(dst + HEADER_SIZE, p, n);
    atomic_store(r->tail, tail + total);
    lab_notify(r, false);
    return true;
}
#else
typedef struct {
    char mode;
    unsigned long long frames, commands, empty, partial, empty_ns, partial_ns;
    unsigned long long wakes, timeouts, errors, full_windows;
} Lab;

static bool lab_read(Lab *s, RingBuffer *r, void *p, uint32_t n, bool payload) {
    if (RingBuffer_size(r) >= n || n > r->bufferSize) return RingBuffer_read(r, p, n);
    unsigned long long start = nowNanos();
    if (s->mode == 'S') {
        usleep(100);
    } else if (s->mode == 'E' || s->mode == 'B' || s->mode == 'L') {
        /* Arm first, then recheck. If a sender already disarmed us,
           FUTEX_WAIT compares against the armed word and returns EAGAIN. */
        unsigned expect = atomic_fetch_or(r->status, LAB_ARMED) | LAB_ARMED;
        if (!(expect & RING_STATUS_EXIT) &&
            atomic_load(r->tail) - atomic_load(r->head) < n) {
            struct timespec limit = {0, 500000};
            long rc = syscall(SYS_futex, r->status, FUTEX_WAIT, expect, &limit, NULL, 0);
            if (!rc) ++s->wakes;
            else if (errno == ETIMEDOUT) ++s->timeouts;
            else if (errno != EAGAIN && errno != EINTR) ++s->errors;
        }
        atomic_fetch_and(r->status, ~LAB_ARMED);
    }
    /* Includes the original read, and any residual polling after timeout. */
    bool ok = RingBuffer_read(r, p, n);
    unsigned long long elapsed = nowNanos() - start;
    if (payload) { ++s->partial; s->partial_ns += elapsed; }
    else { ++s->empty; s->empty_ns += elapsed; }
    return ok;
}

#define LAB_DIR "/data/user/0/com.xecoy.gpulab/files/"
static void lab_swap(Lab *s, RingBuffer *r) {
    if (++s->frames % 8) return;
    unsigned flags = atomic_fetch_and(r->status, ~LAB_FULL);
    if (flags & LAB_FULL) ++s->full_windows;
    char path[128];
    snprintf(path, sizeof(path), LAB_DIR "ring-%d.csv", gettid());
    FILE *out = fopen(path, "a");
    if (out) {
        fprintf(out, "%c,%llu,%llu,%llu,%llu,%llu,%llu,%llu,%llu,%llu,%llu,%u\n",
                s->mode, s->frames, s->commands, s->empty, s->partial, s->empty_ns,
                s->partial_ns, s->wakes, s->timeouts, s->errors, s->full_windows,
                !!(flags & LAB_SEEN));
        fclose(out);
    }
    FILE *in = fopen(LAB_DIR "ring.mode", "r");
    if (!in) return;
    int mode = fgetc(in);
    fclose(in);
    if (mode == s->mode) return;
    unsigned mask = 0;
    switch (mode) {
        case 'A': break;
        case 'S': case 'P': mask = LAB_PAIR; break;
        case 'E': mask = LAB_PAIR | LAB_EVENT; break;
        case 'B': mask = LAB_PAIR | LAB_EVENT | LAB_BATCH; break;
        case 'L': mask = LAB_PAIR | LAB_EVENT | LAB_BATCH | LAB_LARGE; break;
        default: return;
    }
    atomic_fetch_and(r->status, ~(LAB_PAIR | LAB_EVENT | LAB_BATCH | LAB_LARGE));
    atomic_fetch_or(r->status, mask);
    s->mode = (char)mode;
}
#endif
