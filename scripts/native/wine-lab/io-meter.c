/* AArch64 glibc, diagnostic Box64 processes only. Never link into the APK runtime.
 * Build with clang --target=aarch64-linux-gnu -fuse-ld=lld -fPIC -shared
 * -nostdlib -fno-stack-protector -O2 io-meter.c -o io-meter.so
 * One cumulative row per thread, no names, file contents or arguments recorded.
 * Durations include blocking. Direct kernel calls and libc-internal calls can bypass us.
 */
#include <stdarg.h>
#include <stdint.h>

typedef uint64_t u64;
typedef unsigned long size_t;
extern void *dlsym(void *, const char *);
extern int getpid(void), gettid(void), close(int), ftruncate(int, long);
extern void *mmap(void *, size_t, int, int, int, long);
extern int snprintf(char *, size_t, const char *, ...);
extern int *__errno_location(void);
extern void _exit(int);

#define OPS(X) \
    X(stat, int, (const char *a, void *b), (a,b)) \
    X(lstat, int, (const char *a, void *b), (a,b)) \
    X(fstat, int, (int a, void *b), (a,b)) \
    X(fstatat, int, (int a, const char *b, void *c, int d), (a,b,c,d)) \
    X(access, int, (const char *a, int b), (a,b)) \
    X(opendir, void *, (const char *a), (a)) \
    X(readdir, void *, (void *a), (a)) \
    X(read, long, (int a, void *b, size_t c), (a,b,c)) \
    X(pread, long, (int a, void *b, size_t c, long d), (a,b,c,d)) \
    X(write, long, (int a, const void *b, size_t c), (a,b,c)) \
    X(writev, long, (int a, const void *b, int c), (a,b,c)) \
    X(poll, int, (void *a, size_t b, int c), (a,b,c)) \
    X(ppoll, int, (void *a, size_t b, const void *c, const void *d), (a,b,c,d)) \
    X(select, int, (int a, void *b, void *c, void *d, void *e), (a,b,c,d,e)) \
    X(pselect, int, (int a, void *b, void *c, void *d, const void *e, const void *f), (a,b,c,d,e,f)) \
    X(nanosleep, int, (const void *a, void *b), (a,b)) \
    X(sched_yield, int, (void), ()) \
    X(clock_gettime, int, (int a, void *b), (a,b)) \
    X(gettimeofday, int, (void *a, void *b), (a,b)) \
    X(getrusage, int, (int a, void *b), (a,b))

#define INDEX(name, ret, args, call) ID_##name,
enum { OPS(INDEX) ID_open, ID_openat, TOTAL };
struct counter { u64 calls, ticks, failed; };
struct row { u64 tid; struct counter op[TOTAL]; };
struct meter {
    u64 enabled, hz, pid, width, dropped;
    struct row rows[128];
};
static struct meter *meter;
static __thread struct row *local;
static __thread int busy;

static inline u64 now(void) {
    u64 t;
    __asm__ volatile("isb; mrs %0, cntvct_el0" : "=r"(t) :: "memory");
    return t;
}

static struct row *claim(void) {
    u64 tid = gettid();
    for (unsigned i = 0; i < 128; ++i) {
        u64 zero = 0;
        if (__atomic_compare_exchange_n(&meter->rows[i].tid, &zero, tid, 0,
                                        __ATOMIC_RELAXED, __ATOMIC_RELAXED))
            return &meter->rows[i];
    }
    __atomic_fetch_add(&meter->dropped, 1, __ATOMIC_RELAXED);
    return 0;
}

#define RESOLVE(name) do { \
    real_##name = dlsym((void *)-1L, #name); \
    if (!real_##name) _exit(125); \
} while (0)
#define BODY(name, ret, call, fail) \
    if (!real_##name) RESOLVE(name); \
    if (!meter || !__atomic_load_n(&meter->enabled, __ATOMIC_RELAXED) || busy) \
        return real_##name call; \
    busy = 1; \
    if (!local) { \
        int saved = *__errno_location(); \
        local = claim(); \
        *__errno_location() = saved; \
    } \
    u64 start = now(); \
    ret result = real_##name call; \
    u64 elapsed = now() - start; \
    if (local) { \
        struct counter *ctr = &local->op[ID_##name]; \
        ctr->ticks += elapsed; \
        ctr->failed += (fail); \
        ctr->calls++; \
    } \
    busy = 0; \
    return result
#define WRAP(name, ret, args, call) \
    static ret (*real_##name) args; \
    ret name args { BODY(name, ret, call, (long)result < 0 || \
        ((ID_##name == ID_opendir) && !(long)result)); }
OPS(WRAP)

/* glibc AArch64 O_CREAT / __O_TMPFILE. Don't consume a missing mode argument. */
#define MODE_ARG \
    unsigned mode = 0; \
    if (flags & (0100 | 020000000)) { \
        va_list ap; va_start(ap, flags); mode = va_arg(ap, unsigned); va_end(ap); \
    }
static int (*real_open)(const char *, int, ...);
static int (*real_openat)(int, const char *, int, ...);
int open(const char *path, int flags, ...) {
    MODE_ARG
    BODY(open, int, (path, flags, mode), result < 0);
}
int openat(int fd, const char *path, int flags, ...) {
    MODE_ARG
    BODY(openat, int, (fd, path, flags, mode), result < 0);
}

__attribute__((constructor)) static void init(void) {
#define INIT(name, ret, args, call) RESOLVE(name);
    OPS(INIT)
    RESOLVE(open);
    RESOLVE(openat);
    char path[128];
    int pid = getpid();
    snprintf(path, sizeof(path), "/data/user/0/com.xecoy.gpulab/files/io-%d.bin", pid);
    /* Private per-exec file. No path supplied by guests. */
    int fd = real_open(path, 02 | 0100 | 0200 | 02000000, 0600);
    if (fd < 0) return;
    void *p = (void *)-1L;
    if (!ftruncate(fd, sizeof(struct meter)))
        p = mmap(0, sizeof(struct meter), 3, 1, fd, 0);
    close(fd);
    if (p == (void *)-1L) return;
    struct meter *m = p;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(m->hz));
    m->pid = pid;
    m->width = TOTAL;
    m->enabled = 1;
    meter = m;
}
