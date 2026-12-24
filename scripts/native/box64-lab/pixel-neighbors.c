/* Standalone ARM64 ceiling test. Synthetic inputs, no game hooks. */
#include <arm_neon.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

enum { W=128, H=128, N=W*H, ROUNDS=11, REPEATS=40 };
static uint32_t image[N], reference[N], output[N];
static uint32_t seed=71;
static unsigned random32(void)
{
    seed ^= seed << 13;
    seed ^= seed >> 17;
    seed ^= seed << 5;
    return seed;
}

static uint32_t pixel(const uint32_t *p)
{
    if (*p >> 24) return *p;
    unsigned n=0, b=0, g=0, r=0;
    for (int y=-1; y<=1; y++)
        for (int x=-1; x<=1; x++) {
            uint32_t v=p[y*W+x];
            if (v>>24) {
                n++;
                b+=v&255;
                g+=(v>>8)&255;
                r+=(v>>16)&255;
            }
        }
    return n ? (b/n) | (g/n<<8) | (r/n<<16) : 0;
}

static void scalar(const uint32_t *src, uint32_t *out)
{
    for (int y=1; y<H-1; ++y)
        for (int x=1; x<W-1; ++x)
            out[y*W+x]=pixel(src+y*W+x);
}

/* Use the same three-row sum for three consecutive neighborhoods. */
typedef struct { unsigned b,g,r,n; } column;
static column sum3(const uint32_t *p)
{
    column c={0};
    for (int y=-1; y<=1; ++y) {
        uint32_t v=p[y*W];
        unsigned live=!!(v>>24);
        v &= 0u-live;
        c.b+=v&255;
        c.g+=(v>>8)&255;
        c.r+=(v>>16)&255;
        c.n+=live;
    }
    return c;
}
static void rolling(const uint32_t *src, uint32_t *out)
{
    for (int y=1; y<H-1; ++y) {
        const uint32_t *p=src+y*W;
        column a=sum3(p), b=sum3(p+1);
        for (int x=1; x<W-1; ++x) {
            column c=sum3(p+x+1);
            unsigned n=a.n+b.n+c.n;
            uint32_t v=p[x];
            if (!(v>>24)) v=n ? (a.b+b.b+c.b)/n | ((a.g+b.g+c.g)/n<<8) |
                                ((a.r+b.r+c.r)/n<<16) : 0;
            out[y*W+x]=v;
            a=b;
            b=c;
        }
    }
}

/* alpha is a 0/1 contribution. A nonzero alpha preserves the center. */
static inline uint16x8x4_t vertical(const uint8_t *p)
{
    uint16x8x4_t acc;
    for (int k=0; k<4; ++k) acc.val[k]=vdupq_n_u16(0);
    for (int y=-1; y<=1; ++y) {
        uint8x8x4_t v=vld4_u8(p+4*y*W);
        uint8x8_t live=vcgt_u8(v.val[3],vdup_n_u8(0));
        for (int k=0; k<3; ++k)
            acc.val[k]=vaddw_u8(acc.val[k],vand_u8(live,v.val[k]));
        acc.val[3]=vaddw_u8(acc.val[3],vshr_n_u8(live,7));
    }
    return acc;
}
static inline uint8x8_t mean8(uint16x8_t sum, uint16x8_t factor)
{
    uint32x4_t lo=vmull_u16(vget_low_u16(sum),vget_low_u16(factor));
    uint32x4_t hi=vmull_high_u16(sum,factor);
    return vmovn_u16(vcombine_u16(vshrn_n_u32(lo,15),vshrn_n_u32(hi,15)));
}
static void vectors(const uint32_t *src, uint32_t *out)
{
    /* ceil(32768/n) is exact after truncation for sums <= 255*n, n <= 9.
     * The maximum positive error is < 2295/32768 < 1/9. */
    static const uint16_t recip[16]={0,32768,16384,10923,8192,6554,5462,4682,4096,3641};
    const uint8x16x2_t table=vld1q_u8_x2((const uint8_t *)recip);
    for (int y=1; y<H-1; ++y) {
        const uint8_t *p=(const uint8_t *)(src+y*W);
        uint16x8x4_t a=vertical(p);
        int x=1;
        for (; x+14<W; x+=8) {
            uint16x8x4_t b=vertical(p+4*(x+7)), total;
            for (int k=0; k<4; ++k) {
                uint16x8_t left=a.val[k], right=b.val[k];
                total.val[k]=vaddq_u16(left,vaddq_u16(vextq_u16(left,right,1),
                                                       vextq_u16(left,right,2)));
            }
            uint16x8_t ix=vaddq_u16(vmulq_n_u16(total.val[3],0x0202),vdupq_n_u16(0x0100));
            uint16x8_t factor=vreinterpretq_u16_u8(vqtbl2q_u8(table,vreinterpretq_u8_u16(ix)));
            uint8x8x4_t center=vld4_u8(p+4*x);
            uint8x8_t keep=vcgt_u8(center.val[3],vdup_n_u8(0));
            for (int k=0; k<3; ++k)
                center.val[k]=vbsl_u8(keep,center.val[k],mean8(total.val[k],factor));
            vst4_u8((uint8_t *)(out+y*W+x),center);
            a=b;
        }
        for (; x<W-1; ++x) out[y*W+x]=pixel(src+y*W+x);
    }
}

static uint64_t now(void)
{
    struct timespec t;
    if (clock_gettime(CLOCK_THREAD_CPUTIME_ID,&t)) abort();
    return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;
}
static int compare(const void *a, const void *b)
{
    uint64_t x=*(const uint64_t *)a, y=*(const uint64_t *)b;
    return (x>y)-(x<y);
}
int main(void)
{
    void (*const kernels[])(const uint32_t *,uint32_t *)={scalar,rolling,vectors};
    const unsigned rates[]={0,5,50,95,100};
    puts("nonzero_pct,scalar_us,rolling_us,neon_us");
    for (unsigned r=0; r<5; ++r) {
        uint64_t elapsed[3][ROUNDS];
        for (int round=-1; round<ROUNDS; ++round) {
            for (int i=0; i<N; ++i) {
                uint32_t v=random32();
                image[i]=random32()%100<rates[r] ? v|0x01000000 : v&0xffffff;
            }
            scalar(image,reference);
            for (int j=0; j<3; ++j) {
                int k=(j+round+1)%3;
                memset(output,0,sizeof(output));
                uint64_t start=now();
                for (int i=0;i<REPEATS;i++) {
                    __asm__ volatile("" ::: "memory");
                    kernels[k](image,output);
                }
                uint64_t end=now();
                if (memcmp(reference,output,sizeof(output))) {
                    fprintf(stderr,"Mismatch at density %u, kernel %d, round %d\n",rates[r],k,round);
                    return 1;
                }
                if (round>=0) elapsed[k][round]=end-start;
            }
        }
        printf("%u",rates[r]);
        for(int i=0;i<3;i++) {
            qsort(elapsed[i],ROUNDS,sizeof(uint64_t),compare);
            printf(",%.2f",elapsed[i][ROUNDS/2]/(REPEATS*1000.0));
        }
        puts("");
    }
    return 0;
}
