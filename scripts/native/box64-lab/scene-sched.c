/* Android NDK diagnostic executable. Run under run-as in the private test
 * package only. Sample the game process leader, using CLOCK_MONOTONIC to
 * correlate CPU accounting with scene boundaries and display fences. */
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static long long now(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (long long)ts.tv_sec * 1000000000 + ts.tv_nsec;
}

static int read_line(int fd, char *out, size_t size)
{
    ssize_t n = pread(fd, out, size - 1, 0);
    if (n <= 0) return 0;
    out[n] = 0;
    return 1;
}

int main(int argc, char **argv)
{
    if (argc != 3) return 2;
    int pid = atoi(argv[1]), seconds = atoi(argv[2]);
    if (pid <= 0 || seconds < 1 || seconds > 120) return 2;
    char path[128], buf[1024], state[1024];
    snprintf(path, sizeof(path), "/proc/%d", pid);
    int dir = open(path, O_DIRECTORY | O_RDONLY | O_CLOEXEC);
    struct stat st;
    if (dir < 0 || fstat(dir, &st) || st.st_uid != getuid()) return 3;
    int sched = openat(dir, "schedstat", O_RDONLY | O_CLOEXEC);
    /* /proc/PID/stat faults cover all threads. schedstat is leader-only. */
    int statfd = openat(dir, "stat", O_RDONLY | O_CLOEXEC);
    if (sched < 0 || statfd < 0) return 4;
    snprintf(path, sizeof(path), "files/packaged/default/D/PvZ/perf-%d.map", pid);
    int map = open(path, O_RDONLY | O_CLOEXEC);
    long long start = now(), end = start + seconds * 1000000000LL;
    puts("start_ns,end_ns,cpu_ns,queue_ns,slices,state,minflt,majflt,map_bytes");
    while (now() < end) {
        long long a = now();
        if (!read_line(sched, buf, sizeof(buf)) ||
            !read_line(statfd, state, sizeof(state))) return 5;
        long long b = now();
        char *tail = strrchr(state, ')');
        unsigned long long cpu, queue, slices, minor, major;
        char status;
        if (!tail || sscanf(tail + 1, " %c %*s %*s %*s %*s %*s %*s %llu %*s %llu",
                            &status, &minor, &major) != 3 ||
            sscanf(buf, "%llu %llu %llu", &cpu, &queue, &slices) != 3) return 6;
        long long bytes = map >= 0 && !fstat(map, &st) ? (long long)st.st_size : -1;
        printf("%lld,%lld,%llu,%llu,%llu,%c,%llu,%llu,%lld\n",
               a,b,cpu,queue,slices,status,minor,major,bytes);
        struct timespec delay = {0, 1000000};
        nanosleep(&delay, NULL);
    }
    return fflush(stdout) ? 7 : 0;
}
