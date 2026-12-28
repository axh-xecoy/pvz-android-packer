/* Freestanding Linux harness for AArch64 and the x86-64 -> i386 bridge. */
typedef unsigned int u32;
typedef unsigned long u64;
struct stamp { long sec, ns; };
#ifdef SCENE_BENCH
static u32 values[1024*85 + 256*130/4] __attribute__((aligned(64)));
#elif defined(INDEXED_SCAN)
/* Reserve space before the array for the base-relative counter. */
#ifdef ROTATING_SCAN
/* Each next counter is in the unused end of the preceding 4 KiB slot. */
static struct { u32 space[2064]; u32 input[32*1024]; } memory __attribute__((aligned(64)));
#else
static struct { u32 space[2064]; u32 input[564]; } memory __attribute__((aligned(64)));
#endif
#define values memory.input
#else
static u32 values[564] __attribute__((aligned(64)));
#endif
extern u32 bench(u32 *data, u32 repeats, u32 mode);

#ifdef __aarch64__
#define CLOCK 113
#define WRITE 64
#define EXIT 93
static long invoke(long n, long a, long b, long c) {
    register long x8 asm("x8") = n, x0 asm("x0") = a, x1 asm("x1") = b, x2 asm("x2") = c;
    asm volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2) : "memory");
    return x0;
}
#else
#define CLOCK 228
#define WRITE 1
#define EXIT 60
static long invoke(long n, long a, long b, long c) {
    asm volatile("syscall" : "+a"(n) : "D"(a), "S"(b), "d"(c) : "rcx", "r11", "memory");
    return n;
}
#endif

static void die(int code) {
    invoke(EXIT, code, 0, 0);
    __builtin_unreachable();
}

static u64 now(int clock) {
    struct stamp ts;
    if (invoke(CLOCK, clock, (long)&ts, 0)) die(11);
    return ts.sec * 1000000000ul + ts.ns;
}

static char *append(char *p, u64 n) {
    if (n >= 10) p = append(p, n / 10);
    *p++ = '0' + n % 10;
    return p;
}

static void measure(u32 mode, u32 round, u32 count, u32 expected) {
    static char buf[160] = "sample,";
    u64 t = now(1), c = now(3);
    u32 got = bench(values, count, mode);
    u64 cpu = now(3) - c, wall = now(1) - t;
    if (got != expected * count) die(20 + mode);
    char *p = append(buf+7, mode);
    *p++ = ','; p = append(p, round);
    *p++ = ','; p = append(p, count);
    *p++ = ','; p = append(p, got);
    *p++ = ','; p = append(p, cpu);
    *p++ = ','; p = append(p, wall);
    *p++ = '\n';
    if (invoke(WRITE, 1, (long)buf, p-buf) != p-buf) die(12);
}

void run(void) {
#if defined(IMPORT_CHAIN)
    for (u32 i = 0; i < 10; ++i) {
        for (u32 j = 0; j < 6; ++j) {
            u32 mode = (i/2 + ((i&1) ? 5-j : j)) % 6;
            measure(mode, i, 524288, 17);
        }
    }
#elif defined(PVZ_STRINGS)
    const u32 lens[] = {0,7,32,127};
    for (u32 i=0; i<6; ++i) {
        for (u32 j=0; j<12; ++j) {
            u32 m=(i&1)?11-j:j;
            u32 n=m<4 ? 131072 : (m>=8 ? 65536 : 32768);
            measure(m,i,n,m<4 ? lens[m]+1 : (m<8?2:1));
        }
    }
    die(0);
#elif defined(SCENE_BENCH)
    const u32 counts[] = {32, 2048, 128, 128, 128};
    u32 seed = 137;
    for (u32 i=0; i<1024*85; ++i) {
        seed = 1664525 * seed + 1013904223;
        values[i] = (seed & 0xffffffu) | ((seed >> 31) * 0xff000000u);
    }
    unsigned char *strings = (unsigned char *)values + 1024*85*4;
    for (u32 i=0; i<256; ++i) {
        unsigned char *a=strings+130*i, *b=a+65;
        for (u32 j=0; j<64; ++j) {
            u32 v=values[i*64+j];
            a[j]='A'+((v >> 8) & 15);
            b[j]=a[j]+((v >> 12) & 32);
        }
        a[64]=b[64]=0;
        if (i & 1) b[i%64]='_';
    }
    u32 expected[5];
    for (u32 i=0; i<5; ++i) expected[i] = bench(values, 1, i);
    for (u32 r=0; r<7; ++r) {
        for (u32 j=0; j<5; ++j) {
            u32 m = (r&1) ? 4-j : j;
            measure(m, r, counts[m], expected[m]);
        }
    }
    die(0);
#elif defined(CALL_BENCH)
    for (u32 r=0; r<10; ++r)
        for (u32 m=0; m<5; ++m)
            measure(r&1 ? 4-m : m, r, 16384, 64);
    die(0);
#elif defined(SPARSE_BENCH)
#ifdef ROTATING_SCAN
    const u32 targets[] = {0, 3, 13, 66, 280, 557, 559};
    u32 seed = 137;
    for (u32 i=0; i<7; ++i) {
        for (u32 row=0; row<32; ++row) {
            u32 left = targets[i], remaining = 559;
            for (u32 j=0; j<563; ++j) {
                u32 hit = 1;  /* excluded positions must never contribute */
                if (j!=265 && j!=275 && j!=294 && j!=295) {
                    seed = 1664525 * seed + 1013904223;
                    hit = (seed >> 8) % remaining < left;
                    left -= hit;
                    --remaining;
                }
                values[row*1024+j] = hit;
            }
            if (left || remaining) die(19);
        }
        for (u32 r=0; r<8; ++r) measure(0, 10*i+r, 8192, targets[i]);
    }
#else
    const u32 threshold[] = {0, 1, 8, 32, 128, 255, 256};
    for (u32 i=0; i<7; ++i) {
        u32 seed = 137, n = 0;
        for (u32 j=0; j<563; ++j) {
            seed = 1664525 * seed + 1013904223;
            values[j] = (seed>>24) < threshold[i] ? seed : 0;
            if (j!=265 && j!=275 && j!=294 && j!=295 && values[j]) ++n;
        }
        for (u32 r=0; r<8; ++r) measure(0, 10*i+r, 8192, n);
    }
#endif
    die(0);
#elif defined(DISPATCH_BENCH)
    /* Odd keys 1..255 hit once, all other queries score one. */
    const u32 checksum = 128 * (2048 + 128) + 517 - 128;
    for (u32 r=0; r<10; ++r)
        for (u32 m=0; m<3; ++m)
            measure(r&1 ? 2-m : m, r, 80, checksum);
    die(0);
#else
    u32 seed = 137, total = 0;
    for (u32 i=0; i<563; ++i) {
        seed = 1664525 * seed + 1013904223;
        if (i!=265 && i!=275 && i!=294 && i!=295 && seed>>31) {
            values[i] = seed;
            ++total;
        }
    }
#ifdef WIDTH
    /* Compare neighboring modes back-to-back in both orders. */
    static const u32 counts[8] = {8192,65536,8192,8192,8192,4096,4096,4096};
    u32 digest = 0;
    for (u32 i=0; i<128; ++i) {
        u32 d = values[i];
        for (unsigned j=0; j<16; ++j)
            d = ((d << 3) | (d >> 29)) ^ values[i];
        digest += d;
    }
    for (u32 r=0; r<7; ++r) {
        for (u32 j=0; j<16; ++j) {
            u32 m = (r&1) ? 15-j : j;
            measure(m, r, counts[m/2], m<2 ? total : m>=14 ? digest : 128);
        }
    }
#else
    /* Warm bridge and clocks before the first visit to 128 distinct callees. */
    measure(5, 0, 32, 128);
    measure(7, 0, 1, 128);
    measure(7, 1, 1, 128);
#ifdef __aarch64__
    const u32 modes = 11;
#else
    const u32 modes = 8;
#endif
    for (u32 r=0; r<6; ++r) {
        for (u32 j=0; j<modes; ++j) {
            u32 m = (r&1) ? modes-1-j : j;
            u32 count = (m==4 || m==5) ? 65536 : (m==6 ? 16384 : 8192);
            measure(m, r+2, count, m>=5 && m<=7 ? 128 : total);
        }
    }
#endif
#endif
#if defined(MEASURE_RSS) && defined(__x86_64__)
    /* Linux x86-64 getrusage(RUSAGE_SELF). ru_maxrss follows two timevals. */
    long usage[18] = {0};
    if (invoke(98, 0, (long)usage, 0) || usage[4] <= 0) die(40);
    char rss[64] = "rss,";
    char *end = append(rss + 4, usage[4]);
    *end++ = '\n';
    if (invoke(WRITE, 1, (long)rss, end-rss) != end-rss) die(41);
#endif
    die(0);
}
