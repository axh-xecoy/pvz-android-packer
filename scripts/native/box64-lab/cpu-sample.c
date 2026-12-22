/* Diagnostic AArch64 glibc build only. Sample our initial thread's CPU time.
 * No perf_event_open, memory reads from other processes, or signal handlers
 * for faults. Each process owns a new file in the private test directory. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <ucontext.h>
#include <unistd.h>

#ifdef CPU_STANDALONE
#define SAMPLE_DIR "./"
#else
#define SAMPLE_DIR "/data/user/0/com.xecoy.gpulab/files/"
#endif
enum { CAPACITY = 131072 };
struct record { uint64_t ticks, pc; };
struct log {
    uint64_t version, pid, hz, period, count, missed, error, capacity;
    struct record samples[CAPACITY];
};
static struct log *data;
static timer_t timer;
_Static_assert(__atomic_always_lock_free(8, 0), "signal-safe counters required");

static void sample(int sig, siginfo_t *info, void *raw)
{
    if (info->si_code != SI_TIMER || info->si_value.sival_ptr != data) return;
    uint64_t n = __atomic_load_n(&data->count, __ATOMIC_RELAXED);
    if (n >= CAPACITY) return;
    ucontext_t *ctx = raw;
    uint64_t now;
#ifdef SAMPLE_MONOTONIC
    /* SurfaceFlinger present fences and this trace share CLOCK_MONOTONIC.
     * Keep the thread CPU timer as the source of sampling interrupts. */
    int saved_errno = errno;
    struct timespec ts;
    int rc = clock_gettime(CLOCK_MONOTONIC, &ts);
    errno = saved_errno;
    if (rc) return;
    now = (uint64_t)ts.tv_sec * 1000000000ULL + ts.tv_nsec;
#else
    __asm__ volatile("mrs %0, cntvct_el0" : "=r"(now));
#endif
    data->samples[n] = (struct record){now, ctx->uc_mcontext.pc};
    data->missed += info->si_overrun;
    __atomic_store_n(&data->count, n+1, __ATOMIC_RELEASE);
}

__attribute__((constructor))
static void start(void)
{
    int pid = getpid();
    if (gettid() != pid) return;
    char path[180];
    snprintf(path, sizeof(path), SAMPLE_DIR "cpu-%d.bin", pid);
    int fd = open(path, O_RDWR | O_CREAT | O_CLOEXEC | O_EXCL, 0600);
    if (fd < 0) return;
    if (ftruncate(fd, sizeof(*data))) { close(fd); return; }
    data = mmap(NULL, sizeof(*data), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    if (data == MAP_FAILED) return;
    data->pid = pid;
    data->period = 3037001;
    data->capacity = CAPACITY;
#ifdef SAMPLE_MONOTONIC
    data->version = 2;
    data->hz = 1000000000;
#else
    data->version = 1;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(data->hz));
#endif
    struct sigaction old, action = {0};
    sigset_t mask;
    if (sigaction(SIGPROF, NULL, &old) || old.sa_handler != SIG_DFL ||
            sigprocmask(SIG_BLOCK, NULL, &mask) || sigismember(&mask, SIGPROF)) {
        data->error = EBUSY;
        return;
    }
    struct sigevent event = {0};
    event.sigev_notify = SIGEV_THREAD_ID;
    event.sigev_signo = SIGPROF;
    event.sigev_value.sival_ptr = data;
    event._sigev_un._tid = pid;
    if (timer_create(CLOCK_THREAD_CPUTIME_ID, &event, &timer)) {
        data->error = errno;
        return;
    }
    sigemptyset(&action.sa_mask);
    action.sa_flags = SA_SIGINFO | SA_RESTART | SA_ONSTACK;
    action.sa_sigaction = sample;
    if (sigaction(SIGPROF, &action, NULL)) {
        data->error = errno;
        timer_delete(timer);
        return;
    }
    struct itimerspec interval = {{0,data->period},{0,data->period}};
    if (timer_settime(timer, 0, &interval, NULL)) {
        data->error = errno;
        timer_delete(timer);
        sigaction(SIGPROF, &old, NULL);
    }
}
