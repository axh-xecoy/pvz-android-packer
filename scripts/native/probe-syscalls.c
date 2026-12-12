/* Read-only /proc syscall residency sampler. Samples are NOT syscall counts.
 * No ptrace stop/attach, no writes to the game. Optional process_vm_readv reads
 * only the pathname for openat/newfstatat or timeout for pselect6.
 */
#define _GNU_SOURCE
#include <sys/uio.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <errno.h>
#include <stdint.h>
#include <unistd.h>

typedef struct { char path[512]; unsigned hits; } Path;
static Path paths[256];
static unsigned npaths;
static long long monotonic_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (long long)ts.tv_sec * 1000000000LL + ts.tv_nsec;
}
static ssize_t remote_read(int pid, uintptr_t address, void *out, size_t len) {
    struct iovec local = {out, len}, remote = {(void *)address, len};
    return process_vm_readv(pid, &local, 1, &remote, 1, 0);
}
int main(int argc, char **argv) {
    if (argc == 4 && strcmp(argv[1], "--read-int") == 0) {
        int value = 0;
        int pid = atoi(argv[2]);
        uintptr_t address = (uintptr_t)strtoull(argv[3], NULL, 0);
        if (pid <= 0 || !address) return 2;
        if (remote_read(pid, address, &value, sizeof(value)) != sizeof(value)) {
            perror("process_vm_readv integer"); return 1;
        }
        printf("pid=%d address=0x%llx int=%d\n", pid, (unsigned long long)address, value);
        return 0;
    }
    if (argc < 3) { fprintf(stderr, "usage: probe-syscalls PID TID [samples=2000]\n"); return 2; }
    int pid = atoi(argv[1]), tid = atoi(argv[2]);
    unsigned samples = argc > 3 ? (unsigned)atoi(argv[3]) : 2000;
    if (pid <= 0 || tid <= 0 || samples < 1 || samples > 20000) return 2;
    char name[128], line[1024];
    snprintf(name, sizeof(name), "/proc/%d/task/%d/syscall", pid, tid);
    unsigned counts[512] = {0}, running = 0, unreadable = 0, memory_fail = 0;
    int memory_errno = 0;
    long long start = monotonic_ns();
    for (unsigned i = 0; i < samples; ++i) {
        FILE *f = fopen(name, "re");
        if (!f) { perror(name); return 1; }
        int ok = fgets(line, sizeof(line), f) != NULL;
        fclose(f);
        long nr = -1;
        unsigned long a[6] = {0};
        if (!ok) ++unreadable;
        else if (strncmp(line, "running", 7) == 0) ++running;
        else if (sscanf(line, "%ld %lx %lx %lx %lx %lx %lx", &nr, &a[0], &a[1], &a[2], &a[3], &a[4], &a[5]) >= 1) {
            if (nr >= 0 && nr < 512) ++counts[nr];
            if (nr == 56 || nr == 79) { /* arm64 openat/newfstatat */
                char path[512] = {0};
                ssize_t n = remote_read(pid, a[1], path, sizeof(path)-1);
                if (n <= 0) { ++memory_fail; memory_errno = errno; }
                else {
                    path[n] = 0;
                    unsigned j;
                    for (j = 0; j < npaths; ++j) if (!strcmp(paths[j].path, path)) break;
                    if (j == npaths && npaths < 256) {
                        snprintf(paths[j].path, sizeof(paths[j].path), "%s", path);
                        ++npaths;
                    }
                    if (j < npaths) ++paths[j].hits;
                }
            }
        } else ++unreadable;
        struct timespec pause = {0, 1000000};
        nanosleep(&pause, NULL);
    }
    printf("RESIDENCY ONLY pid=%d tid=%d requested_samples=%u elapsed_ms=%.3f running=%u unreadable=%u memory_fail=%u memory_errno=%d\n",
        pid, tid, samples, (monotonic_ns()-start)/1e6, running, unreadable, memory_fail, memory_errno);
    for (unsigned i = 0; i < 512; ++i) if (counts[i]) printf("syscall %u samples %u\n", i, counts[i]);
    for (unsigned i = 0; i < npaths; ++i) printf("path_samples %u %s\n", paths[i].hits, paths[i].path);
    return 0;
}
