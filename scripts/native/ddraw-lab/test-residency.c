/* Exercise the live observer's acceptance rule against actual or generated TL frames. */
#include <assert.h>
#include "residency.h"

static struct tl_frame f;
static struct live_slot p;
static struct residency cache;
static void test_cache(void)
{
    memset(&p, 0, sizeof(p));
    memset(&cache, 0, sizeof(cache));
    assert(f.h.textures > 1 && !can_update(&cache, &f, &p));
    for (unsigned i = 1; i <= f.h.textures; ++i) {
        const struct tile *t = &f.tiles[i];
        p.entries[i].stamp = i;
        p.used += p.entries[i].bytes = (t->width+2)*(t->height+2)*4;
    }
    assert(can_update(&cache, &f, &p));
    remember(&cache, &f, &p);
    --p.used;
    assert(!can_update(&cache, &f, &p));
    p.used = 0;
    for (unsigned i = 1; i <= f.h.textures; ++i) p.entries[i].bytes = 0;
    assert(can_update(&cache, &f, &p));
    p.reset = 1;
    assert(!can_update(&cache, &f, &p));
    p.reset = 0;
    ++cache.tiles[2].x;
    assert(!can_update(&cache, &f, &p));
    --cache.tiles[2].x;
    p.entries[1].stamp = MAX_TEXTURES + 1;
    assert(!can_update(&cache, &f, &p));
    p.used = p.entries[1].bytes = 4*(f.tiles[1].width+2)*(f.tiles[1].height+2);
    assert(can_update(&cache, &f, &p));
    remember(&cache, &f, &p);
    p.used = p.entries[1].bytes = 0;
    assert(can_update(&cache, &f, &p));
    if (f.h.textures == 2) {
        /* Frame-local texture indices can change without either texture changing. */
        struct tile tmp = f.tiles[1];
        f.tiles[1] = f.tiles[2];
        f.tiles[2] = tmp;
        uint32_t old = p.entries[1].stamp;
        p.entries[1].stamp = p.entries[2].stamp;
        p.entries[2].stamp = old;
        assert(place_tiles(&f));
        assert(keep_layout(&cache, &f, &p) && can_update(&cache, &f, &p));
        assert(!memcmp(&f.tiles[1], &cache.tiles[2], sizeof(tmp)));
        remember(&cache, &f, &p);
        f.h.textures = 3;
        f.tiles[3].width = 256;
        f.tiles[3].height = 192;
        assert(place_tiles(&f));
        assert(!keep_layout(&cache, &f, &p));
        p.entries[3].stamp = 10;
        p.used = p.entries[3].bytes = 258*194*4;
        assert(keep_layout(&cache, &f, &p) && can_update(&cache, &f, &p));
        for (int i = 1; i <= 2; ++i) {
            const struct tile *a = &f.tiles[i], *b = &f.tiles[3];
            assert(!memcmp(a, &cache.tiles[i], sizeof(*a)));
            assert(a->layer != b->layer || a->x+a->width+2 <= b->x || b->x+b->width+2 <= a->x ||
                    a->y+a->height+2 <= b->y || b->y+b->height+2 <= a->y);
        }
        f.tiles[3].width = f.tiles[3].height = SIDE-2;
        assert(!keep_layout(&cache, &f, &p));
        f.h.textures = 2;
        p.used = 0;
    }
    --f.h.textures;
    remember(&cache, &f, &p);
    ++f.h.textures;
    assert(!can_update(&cache, &f, &p));
}

static void test_gap(void)
{
    memset(&p, 0, sizeof(p));
    memset(&cache, 0, sizeof(cache));
    memset(&f, 0, sizeof(f));
    cache.layers = 1;
    f.h.textures = 4;
    /* Two full-width retained strips leave exactly one 2048 x 128 gap. */
    cache.tiles[1] = f.tiles[1] = (struct tile){1,1,SIDE-2,62,0,3,3};
    cache.tiles[2] = f.tiles[2] = (struct tile){1,193,SIDE-2,SIDE-194,0,3,3};
    for (unsigned i=1; i<=4; ++i) p.entries[i].stamp = i;
    cache.stamp[1] = 1;
    cache.stamp[2] = 2;
    for (unsigned i=3; i<=4; ++i) {
        f.tiles[i] = (struct tile){0,0,1022,126,0,3,3};
        p.used += p.entries[i].bytes = 1024*128*4;
    }
    assert(keep_layout(&cache,&f,&p) && can_update(&cache,&f,&p));
    assert(f.tiles[3].x==1 && f.tiles[4].x==1025 && f.tiles[3].y==65 && f.tiles[4].y==65);
    ++f.tiles[4].width;
    assert(!keep_layout(&cache,&f,&p));
}

int main(int argc, char **argv)
{
    f.h.textures = 2;
    f.tiles[1].width = f.tiles[1].height = 64;
    f.tiles[2].width = f.tiles[2].height = 128;
    assert(place_tiles(&f));
    test_cache();
    test_gap();
    for (int i = 1; i < argc; ++i) {
        FILE *in = fopen(argv[i], "rb");
        assert(in && load_frame(in, &f));
        fclose(in);
        test_cache();
        static struct batch b;
        assemble(&f, &b, ARRAY);
        assert(b.draws && b.count);
    }
    return 0;
}
