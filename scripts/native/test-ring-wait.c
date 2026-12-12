/* Standalone Linux/Android test, not an APK. Link the real client ring_buffer.c.
 * Run in separate processes for legacy / hint and each spin override: pthread_once
 * intentionally snapshots the environment at the first RingBuffer_create().
 * Shared mapping is created once before fork: calling create twice would memset it.
 * Exercises function API, not the known pre-existing macro cursor==0 issue.
 */
#define _GNU_SOURCE
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <unistd.h>
#include <signal.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include "ring_buffer.h"

#define CAPACITY 4096u
#define RECORD_SIZE 97u
#define RECORDS 50000u

static void fail(const char* message) {
    perror(message);
    exit(1);
}

static void watchdog(int sig) {
    (void)sig;
    static const char message[] = "FAIL: ring test timeout\n";
    (void)write(STDERR_FILENO, message, sizeof(message) - 1);
    _exit(124);
}

static RingBuffer* make_ring(void) {
    int fd = memfd_create("ring-wait-test", MFD_CLOEXEC);
    if (fd < 0) fail("memfd_create");
    if (ftruncate(fd, RingBuffer_getSHMemSize(CAPACITY))) fail("ftruncate");
    RingBuffer* ring = RingBuffer_create(fd, CAPACITY);
    close(fd);
    if (!ring) fail("RingBuffer_create");
    if (!atomic_is_lock_free(ring->head) || !atomic_is_lock_free(ring->status)) {
        fprintf(stderr, "FAIL: shared atomics must be lock-free\n");
        exit(1);
    }
    return ring;
}

static void fill(unsigned char* record, uint32_t sequence) {
    for (uint32_t j = 0; j < RECORD_SIZE; ++j)
        record[j] = (unsigned char)((sequence * 131u + j * 17u) ^ (sequence >> 8));
}

static void child_ok(pid_t child, const char* label) {
    int status;
    pid_t result;
    do { result = waitpid(child, &status, 0); } while (result < 0 && errno == EINTR);
    if (result != child) fail("waitpid");
    if (!WIFEXITED(status) || WEXITSTATUS(status) != 0) {
        fprintf(stderr, "FAIL: %s child status=%d\n", label, status);
        exit(1);
    }
    printf("PASS: %s\n", label);
}

static void transfer(void) {
    RingBuffer* ring = make_ring();
    /* The first 97-byte publication lands exactly at uint32_t zero. */
    const uint32_t start = UINT32_MAX - (RECORD_SIZE - 1);
    RingBuffer_setHead(ring, start);
    RingBuffer_setTail(ring, start);
    pid_t child = fork();
    if (child < 0) fail("fork");
    if (!child) {
        alarm(20);
        unsigned char actual[RECORD_SIZE], expected[RECORD_SIZE];
        for (uint32_t i = 0; i < RECORDS; ++i) {
            fill(expected, i);
            if (!RingBuffer_read(ring, actual, RECORD_SIZE) ||
                memcmp(actual, expected, RECORD_SIZE)) _exit(2);
            if (i % 701u == 0) usleep(100); /* Exercise producer backpressure. */
        }
        _exit(0); /* Do not set EXIT/free while parent may still publish. */
    }
    unsigned char record[RECORD_SIZE];
    for (uint32_t i = 0; i < RECORDS; ++i) {
        fill(record, i);
        if (!RingBuffer_write(ring, record, RECORD_SIZE)) {
            fprintf(stderr, "FAIL: write aborted\n"); exit(1);
        }
        if (i % 503u == 0) usleep(100); /* Exercise consumer empty waits. */
    }
    child_ok(child, "cross-process SPSC, payload and uint32/physical wrap");
    const uint32_t end = start + RECORDS * RECORD_SIZE;
    if (RingBuffer_getHead(ring) != end || RingBuffer_getTail(ring) != end ||
        RingBuffer_size(ring) != 0) {
        fprintf(stderr, "FAIL: final cursors\n"); exit(1);
    }
    RingBuffer_free(ring);
}

static void exit_wait(bool writer) {
    RingBuffer* ring = make_ring();
    if (writer) {
        unsigned char full[CAPACITY] = {0};
        if (!RingBuffer_write(ring, full, sizeof(full))) exit(1);
    }
    int ready[2];
    if (pipe(ready)) fail("pipe");
    pid_t child = fork();
    if (child < 0) fail("fork");
    if (!child) {
        alarm(20);
        close(ready[0]);
        char marker = 'R';
        if (write(ready[1], &marker, 1) != 1) _exit(3);
        close(ready[1]);
        bool result = writer ? RingBuffer_waitForWrite(ring, 1)
                             : RingBuffer_waitForRead(ring, 1);
        _exit(result ? 4 : 0);
    }
    close(ready[1]);
    char marker;
    if (read(ready[0], &marker, 1) != 1) fail("ready");
    close(ready[0]);
    usleep(10000);
    RingBuffer_setStatus(ring, RING_STATUS_EXIT);
    child_ok(child, writer ? "EXIT while full/write waiting" : "EXIT while empty/read waiting");
    RingBuffer_free(ring);
}

int main(void) {
    _Static_assert(sizeof(atomic_uint) == 4, "32-bit shared atomic required");
    signal(SIGALRM, watchdog);
    alarm(60);
    printf("mode=%s spin=%s\n", getenv("PVZHE_RING_WAIT") ? getenv("PVZHE_RING_WAIT") : "legacy",
           getenv("PVZHE_RING_SPIN") ? getenv("PVZHE_RING_SPIN") : "default");
    transfer();
    exit_wait(false);
    exit_wait(true);
    puts("PASS: all ring wait tests");
    return 0;
}
