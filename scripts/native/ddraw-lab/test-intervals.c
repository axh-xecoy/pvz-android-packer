#include <assert.h>
typedef unsigned int UINT;
typedef long long LONGLONG;
typedef int BOOL;
enum {PROFILE_DRAW, PROFILE_TEXTURE, PROFILE_SCENE, PROFILE_FLIP};
#include "intervals.inc"

int main(void)
{
    struct interval_probe p = {.previous=100,.previous_group=PROFILE_FLIP};
    struct interval_bucket *pre = &p.buckets[0], *span = &p.buckets[1];
    interval_add(&p, PROFILE_TEXTURE, 0, 110, 120);
    interval_add(&p, PROFILE_SCENE, 1, 170, 190);
    assert(p.began == 1 && pre->inside == 10 && pre->outside == 60);
    assert(pre->longest == 50 && pre->before == PROFILE_TEXTURE && pre->after == PROFILE_SCENE);
    LONGLONG now = 190;
    for (UINT i = 1; i <= 257; ++i) {
        now += i == 129 ? 500 : i == 140 ? 200 : 2;
        interval_add(&p, PROFILE_DRAW, 0, now, now+3);
        now += 3;
    }
    assert(span->calls == 128 && span->inside == 128*3);
    assert(span->outside == 127*2+200 && span->longest == 200);
    assert(span->after_draw == 139);
    for (UINT i = 0; i < 128; ++i)
        assert(p.after[i] == (i == 10 ? 200u : 2u));
    assert(span->slowest == 3 && span->slow_draw == 129);
    return 0;
}
