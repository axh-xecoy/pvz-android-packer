#include <unistd.h>
#include <stdio.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <stddef.h>
#include <pthread.h>
#include <errno.h>
#include <sys/mman.h>

#include "ring_buffer.h"
#include "time_utils.h"
#include "events.h"

#define STRUCT_OFFSETS() \
    struct Offsets { \
        uint32_t head; \
        uint32_t tail; \
        uint32_t status; \
        void* buffer; \
    }

#ifdef __ANDROID__
#include <android/log.h>
#define debug_printf(...) __android_log_print(ANDROID_LOG_DEBUG, "System.out", __VA_ARGS__)
#else
#define debug_printf(...) fprintf(stderr, __VA_ARGS__)
#endif

/* Client-only, opt-in wait policy; shared layout and public busyWait stay unchanged. */
static pthread_once_t ringWaitOnce = PTHREAD_ONCE_INIT;
static bool ringWaitHint = false;
static uint32_t ringSpinLimit = 2048;

static void RingBuffer_initWaitPolicy(void) {
    const char* mode = getenv("PVZHE_RING_WAIT");
    ringWaitHint = mode && strcmp(mode, "hint") == 0;
    if (!ringWaitHint) return;

    const char* spin = getenv("PVZHE_RING_SPIN");
    if (!spin || !*spin) return;
    for (const char* p = spin; *p; ++p) {
        if (*p < '0' || *p > '9') return;
    }
    char* end;
    errno = 0;
    unsigned long value = strtoul(spin, &end, 10);
    if (!errno && !*end && value >= 1 && value <= 65536)
        ringSpinLimit = (uint32_t)value;
}

static inline void RingBuffer_cpuRelax(void) {
#if defined(__aarch64__) || defined(__arm__)
    __asm__ __volatile__("yield" ::: "memory");
#elif defined(__x86_64__) || defined(__i386__)
    __asm__ __volatile__("pause" ::: "memory");
#else
    atomic_signal_fence(memory_order_seq_cst);
#endif
}

static inline void RingBuffer_busyWait(uint32_t* iter) {
    if (!ringWaitHint) {
        busyWait(iter);
    }
    else if (*iter < ringSpinLimit) {
        ++*iter; /* Saturates at the limit: never wraps back into spinning. */
        RingBuffer_cpuRelax();
    }
    else {
        usleep(BUSY_WAIT_SLEEP_US);
    }
}

void RingBuffer_setHead(RingBuffer* ring, uint32_t head) {
    atomic_store_explicit(ring->head, head, memory_order_release);
}

uint32_t RingBuffer_getHead(RingBuffer* ring) {
    return atomic_load_explicit(ring->head, memory_order_acquire);
}

void RingBuffer_setTail(RingBuffer* ring, uint32_t tail) {
    return atomic_store_explicit(ring->tail, tail, memory_order_release);
}

uint32_t RingBuffer_getTail(RingBuffer* ring) {
    return atomic_load_explicit(ring->tail, memory_order_acquire);
}

void RingBuffer_setStatus(RingBuffer* ring, uint32_t status) {
    atomic_fetch_or_explicit(ring->status, status, memory_order_seq_cst);
}

void RingBuffer_unsetStatus(RingBuffer* ring, uint32_t status) {
    atomic_fetch_and_explicit(ring->status, ~status, memory_order_seq_cst);
}

bool RingBuffer_hasStatus(RingBuffer* ring, uint32_t status) {
    return (atomic_load_explicit(ring->status, memory_order_seq_cst) & status);
}

RingBuffer* RingBuffer_create(int shmFd, uint32_t bufferSize) {
    pthread_once(&ringWaitOnce, RingBuffer_initWaitPolicy);
    debug_printf("ring: wait policy=%s spin=%u\n", ringWaitHint ? "hint" : "legacy", ringSpinLimit);
    STRUCT_OFFSETS();

    int shmSize = RingBuffer_getSHMemSize(bufferSize);
    void* sharedData = mmap(NULL, shmSize, PROT_READ | PROT_WRITE, MAP_SHARED, shmFd, 0);
    if (sharedData == MAP_FAILED) return NULL;
    memset(sharedData, 0, shmSize);

    RingBuffer* ring = calloc(1, sizeof(RingBuffer));
    ring->sharedData = sharedData;
    ring->head = sharedData + offsetof(struct Offsets, head);
    ring->tail = sharedData + offsetof(struct Offsets, tail);
    ring->status = sharedData + offsetof(struct Offsets, status);
    ring->buffer = sharedData + offsetof(struct Offsets, buffer);
    ring->bufferSize = bufferSize;

    RingBuffer_setStatus(ring, RING_STATUS_IDLE);
#ifdef PVZ_PACKET_MODE
    RingBuffer_setStatus(ring, RING_STATUS_PACKET_MODE);
#endif
    return ring;
}

uint32_t RingBuffer_size(RingBuffer* ring) {
    return RingBuffer_getTail(ring) - RingBuffer_getHead(ring);
}

uint32_t RingBuffer_freeSpace(RingBuffer* ring) {
    return ring->bufferSize - RingBuffer_size(ring);
}

bool RingBuffer_read(RingBuffer* ring, void* data, uint32_t size) {
    if (size > ring->bufferSize) {
        debug_printf("ring: buffer overflow on read (%d/%d)\n", size, ring->bufferSize);
        return false;
    }

    if (!RingBuffer_waitForRead(ring, size)) return false;
    uint32_t head = RingBuffer_getHead(ring);
    uint32_t offset = head & (ring->bufferSize - 1);

    if ((offset + size) <= ring->bufferSize) {
        memcpy(data, ring->buffer + offset, size);
    }
    else {
        uint32_t start = ring->bufferSize - offset;
        memcpy(data, ring->buffer + offset, start);
        memcpy(data + start, ring->buffer, size - start);
    }

    RingBuffer_setHead(ring, head + size);
    return true;
}

bool RingBuffer_write(RingBuffer* ring, const void* data, uint32_t size) {
    if (size > ring->bufferSize) {
        debug_printf("ring: buffer overflow on write (%d/%d)\n", size, ring->bufferSize);
        return false;
    }

    if (!RingBuffer_waitForWrite(ring, size)) return false;
    uint32_t tail = RingBuffer_getTail(ring);
    uint32_t offset = tail & (ring->bufferSize - 1);

    if ((offset + size) <= ring->bufferSize) {
        memcpy(ring->buffer + offset, data, size);
    }
    else {
        uint32_t start = ring->bufferSize - offset;
        memcpy(ring->buffer + offset, data, start);
        memcpy(ring->buffer, data + start, size - start);
    }

    RingBuffer_setTail(ring, tail + size);
    return true;
}

uint32_t RingBuffer_getSHMemSize(uint32_t bufferSize) {
    STRUCT_OFFSETS();

    return bufferSize + offsetof(struct Offsets, buffer);
}

void RingBuffer_free(RingBuffer* ring) {
    if (!ring) return;

    if (ring->sharedData) {
        RingBuffer_setStatus(ring, RING_STATUS_EXIT);
        munmap(ring->sharedData, RingBuffer_getSHMemSize(ring->bufferSize));
        ring->sharedData = NULL;
    }

    free(ring);
}

bool RingBuffer_waitForRead(RingBuffer* ring, uint32_t size) {
    uint32_t busyWaitIter = 0;
    do {
        if (RingBuffer_size(ring) >= size) break;
        RingBuffer_busyWait(&busyWaitIter);
        if (RingBuffer_hasStatus(ring, RING_STATUS_EXIT)) return false;
    }
    while (1);
    return true;
}

bool RingBuffer_waitForWrite(RingBuffer* ring, uint32_t size) {
    uint32_t busyWaitIter = 0;
    do {
        if (RingBuffer_freeSpace(ring) >= size) break;
        RingBuffer_busyWait(&busyWaitIter);
        if (RingBuffer_hasStatus(ring, RING_STATUS_EXIT)) return false;
    }
    while (1);
    return true;
}