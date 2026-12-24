/* Synthetic CPU workloads. Compile this same source for i386 and AArch64.
 * No image, save data, game binaries or guest addresses are needed. */
typedef unsigned int u32;
typedef unsigned char u8;

static __attribute__((noinline)) u32 pixels(const u32 *p)
{
    u32 sum = 0;
    for (int y=1; y<127; ++y) {
        for (int x=1; x<127; ++x) {
            const u32 *q = p + 128*y + x;
            if (*q >> 24) continue;
            u32 count=0, b=0, g=0, r=0;
            for (int j=-1; j<=1; ++j)
                for (int i=-1; i<=1; ++i) {
                    u32 v = q[j*128+i];
                    if (v >> 24) {
                        ++count;
                        b += v & 255;
                        g += (v >> 8) & 255;
                        r += (v >> 16) & 255;
                    }
                }
            if (count) sum += (b/count) | (g/count << 8) | (r/count << 16);
        }
    }
    return sum;
}

static __attribute__((noinline)) const u32 *next_object(const u32 *p, const u32 *end)
{
    while (p != end) {
        if ((p[84] >> 16) && !(((const u8 *)p)[321] & 1)) return p;
        p += 85;
    }
    return (const u32 *)0;
}

static __attribute__((noinline)) u32 objects(const u32 *p)
{
    u32 sum = 0;
    const u32 *end = p + 85*1024;
    while ((p = next_object(p, end))) {
        sum += p[0];
        p += 85;
    }
    return sum;
}

#ifndef __i386__
static inline u32 fold(u32 c)
{
    return c >= 'A' && c <= 'Z' ? c+32 : c;
}
#endif

static __attribute__((noinline)) int equal(const u8 *a, const u8 *b, u32 mode)
{
#ifdef __i386__
    /* Exercise legacy high and low byte aliases and both zero checks. */
    u32 result;
#define COMPARE(op, lo, hi, add) asm volatile( \
    "1: movb (%%esi), %%ah; movb (%%edi), %%al;" \
    op " %%ah, %%ah; jz 3f;" op " %%al, %%al; jz 3f;" \
    "incl %%esi; incl %%edi;" \
    "cmpb " lo ", %%ah; jb 2f; cmpb " hi ", %%ah; ja 2f; addb " add ", %%ah;" \
    "2: cmpb " lo ", %%al; jb 5f; cmpb " hi ", %%al; ja 5f; addb " add ", %%al;" \
    "5: cmpb %%ah, %%al; je 1b; jmp 4f;" \
    "3: cmpb %%ah, %%al;" \
    "4: sete %%al; movzbl %%al, %%eax" \
    : "=&a"(result), "+S"(a), "+D"(b) : "b"(0x415a), "d"(0x2000) : "cc", "memory")
    if (mode==2) COMPARE("testb", "$65", "$90", "$32");
    else if (mode==3) COMPARE("orb", "$65", "$90", "$32");
    else COMPARE("orb", "%%bh", "%%bl", "%%dh");
    return result;
#else
    (void)mode;
    while (*a && *b && fold(*a)==fold(*b)) { ++a; ++b; }
    return *a == *b;
#endif
}

static __attribute__((noinline)) u32 strings(const u32 *data, u32 mode)
{
    u32 hits=0;
    const u8 *pairs=(const u8 *)data+1024*85*4;
    for (u32 i=0; i<256; ++i) {
        const u8 *a=pairs+130*i;
        hits += equal(a,a+65,mode);
    }
    return hits;
}

__attribute__((section(".entry")))
u32 bench(u32 *data, u32 repeats, u32 mode)
{
    u32 sum=0;
    do {
        asm volatile("" ::: "memory");
        if (!mode) sum += pixels(data);
        else if (mode==1) sum += objects(data);
        else sum += strings(data,mode);
    } while (--repeats);
    return sum;
}
