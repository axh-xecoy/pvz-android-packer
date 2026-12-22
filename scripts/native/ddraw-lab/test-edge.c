#include "edge-scan.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static uint32_t state = 23;
static uint32_t next_value(void) {
    state ^= state << 13;
    state ^= state >> 17;
    state ^= state << 5;
    return state;
}

static void reference(uint32_t *p, size_t w, size_t h) {
    for (size_t y=0; y<h; y++) for (size_t x=0; x<w; x++) {
        if (p[y*w+x] >> 24) continue;
        unsigned n=0, r=0, g=0, b=0;
        for (int dy=-1; dy<=1; dy+=2) for (int dx=-1; dx<=1; ++dx) {
            size_t yy=y+dy, xx=x+dx;
            if (yy>=h || xx>=w) continue;
            uint32_t q=p[yy*w+xx];
            if (q>>24) {
                ++n;
                r += (q>>16)&255;
                g += (q>>8)&255;
                b += q&255;
            }
        }
        p[y*w+x] = n ? ((r/n)<<16) | ((g/n)<<8) | (b/n) : 0;
    }
}

static unsigned cases;
static void check(uint32_t *src, size_t w, size_t h) {
    uint32_t a[1026], b[1026];
    size_t n=w*h;
    assert(n<=1024);
    a[0]=a[n+1]=0xabcde123;
    memcpy(a+1,src,n*4);
    memcpy(b,a,(n+2)*4);
    reference(a+1,w,h);
    edge_scan(b+1,w,h);
    assert(memcmp(a,b,(n+2)*4)==0);
    assert(edge_check(a+1,w,h)==0);
    size_t changed=0;
    for (size_t i=1;i<=n;i++) if (!(a[i]>>24)) {
        a[i] ^= 1;
        ++changed;
    }
    assert(edge_check(a+1,w,h)==changed);
    for (size_t i=1;i<=n;i++) if (!(a[i]>>24)) a[i] ^= 1;
    assert(memcmp(a,b,(n+2)*4)==0);
    ++cases;
}

static void bench(unsigned pct) {
    enum { W=1024, H=512, N=W*H, LOOPS=24 };
    static uint32_t input[N], a[N], b[N];
    for (int i=0;i<N;i++) {
        uint32_t color=next_value();
        input[i]=next_value()%100 < pct ? (color&0xffffffu) : (color|0x01000000u);
    }
    memcpy(a,input,sizeof a);
    memcpy(b,input,sizeof b);
    clock_t t=clock();
    for (int i=0;i<LOOPS;i++) reference(a,W,H);
    clock_t u=clock();
    for (int i=0;i<LOOPS;i++) edge_scan(b,W,H);
    clock_t v=clock();
    assert(memcmp(a,b,sizeof a)==0);
    printf("%u%% transparent: reference %.1f ms, rolling %.1f ms for %d passes\n",
           pct,1000.0*(u-t)/CLOCKS_PER_SEC,1000.0*(v-u)/CLOCKS_PER_SEC,LOOPS);
}

int main(void) {
    uint32_t p[1024]={0};
    for (unsigned n=1;n<=6;n++) for (unsigned v=0;v<=255*n;v++)
        assert(edge_mean(((uint64_t)n<<48) | (UINT64_C(0x100010001)*v)) == (v/n)*0x10101u);
    for (unsigned mask=0;mask<512;mask++) {
        for (unsigned i=0;i<9;i++) p[i]=(next_value()&0xffffffu) | (((mask>>i)&1)<<24);
        check(p,3,3);
    }
    for (unsigned w=0;w<=32;w++) for (unsigned h=0;h<=32;h++)
        for (unsigned alpha=0;alpha<=4;alpha++) {
            for (unsigned i=0;i<w*h;i++) {
                uint32_t v=next_value();
                p[i] = (next_value()&3)<alpha ? v : (v&0xffffffu);
            }
            check(p,w,h);
        }
    printf("%u grids verified\n",cases);
    bench(10); bench(50); bench(90); bench(100);
}
