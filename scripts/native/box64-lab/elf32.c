/* Minimal i386 Unix-side ABI checks. No system headers or C runtime startup. */
typedef unsigned int word;
extern void *mmap(void *, word, int, int, int, int);
extern int munmap(void *, word);
extern int socketpair(int, int, int, int *);
extern int read(int, void *, word);
extern int write(int, const void *, word);
extern int close(int);
extern int pthread_create(word *, const void *, void *(*)(void *), void *);
extern int pthread_join(word, void **);
extern int pthread_key_create(word *, void (*)(void *));
extern int pthread_setspecific(word, const void *);
extern void *pthread_getspecific(word);
extern int __clock_gettime64(int, long long *);
extern void _exit(int) __attribute__((noreturn));
static word key, marker;

#define STEP(s) do { if (write(1, s "\n", sizeof(s)) != (int)sizeof(s)) _exit(99); } while (0)

static void *worker(void *value) {
    if (pthread_getspecific(key) || pthread_setspecific(key, value)) return 0;
    return pthread_getspecific(key);
}

__attribute__((force_align_arg_pointer)) void _start(void) {
    STEP("elf32");
    volatile word *p = mmap(0, 4096, 3, 0x22, -1, 0);
    if (!p || p == (void *)-1) _exit(11);
    p[1023] = 0xa55a5aa5;
    if (p[1023] != 0xa55a5aa5 || munmap((void *)p, 4096)) _exit(12);
    STEP("mmap");
    long long stamp[2] = {0};
    if (__clock_gettime64(1, stamp) || stamp[0] <= 0 || (unsigned)stamp[1] >= 1000000000) _exit(13);
    STEP("time64");
    int fd[2];
    word msg = 0x1234, data = 0;
    if (socketpair(1, 1, 0, fd) || write(fd[1], &msg, 4) != 4 ||
        read(fd[0], &data, 4) != 4 || data != msg || close(fd[0]) || close(fd[1])) _exit(14);
    STEP("socketpair");
    word thread;
    void *result = 0;
    if (pthread_key_create(&key, 0) || pthread_setspecific(key, &marker)) _exit(15);
    if (pthread_create(&thread, 0, worker, &data)) _exit(16);
    if (pthread_join(thread, &result) || result != &data || pthread_getspecific(key) != &marker) _exit(17);
    STEP("pthread-tls-ok");
    _exit(0);
}
