/* Host-side replay packet and topology checks. Optional arguments are private .tl traces. */
#include <assert.h>
#include "replay.h"
#include "return.h"

static struct tl_frame f, src;
static struct batch out, reference;

static int load_test(int extra)
{
    FILE *file = tmpfile();
    assert(file);
    fwrite(&src.h, sizeof(src.h), 1, file);
    fwrite(src.states, sizeof(*src.states), 2, file);
    fwrite(src.draws, sizeof(*src.draws), 3, file);
    fwrite(src.vertices, sizeof(*src.vertices), 11, file);
    if (extra) fputc(0, file);
    rewind(file);
    int ok = load_frame(file, &f);
    fclose(file);
    return ok;
}

static void check_order(void)
{
    assemble(&f, &reference, SINGLE);
    assert(reference.draws == f.h.draws);
    for (int m = PAGE; m <= ARRAY; ++m) {
        assemble(&f, &out, m);
        assert(out.count == reference.count);
        assert(!memcmp(out.vertices, reference.vertices, out.count * sizeof(*out.vertices)));
        unsigned offset = 0;
        for (unsigned i = 0; i < out.draws; ++i) {
            assert(out.runs[i].start == offset && out.runs[i].count % 3 == 0);
            offset += out.runs[i].count;
        }
        assert(offset == out.count);
    }
}

int main(int argc, char **argv)
{
    uint8_t pixels[] = {1,2,3,4, 5,6,7,8, 9,10,11,12, 13,14,15,16};
    uint8_t bgra[sizeof(pixels)];
    return_bgra(bgra, pixels, 2, 2);
    assert(!memcmp(bgra, (uint8_t[]){11,10,9,12, 15,14,13,16, 3,2,1,4, 7,6,5,8}, sizeof(pixels)));
    struct tl_state valid = {1,5,6,1,0,0,4,1,0,8,0,0,0,0,0,0,3,3,1,1,0,0,4,2,1,4,2,1};
    assert(return_state(&valid));
    valid.dst = 2;
    assert(return_state(&valid));
    valid.dst = 3;
    assert(!return_state(&valid));
    valid.dst = 6;
    valid.depth = 1;
    assert(!return_state(&valid));
    valid.depth = 0;
    valid.addr_v = 1;
    assert(!return_state(&valid));
    valid.addr_u = 1;
    assert(return_state(&valid));
    valid.src = 2;
    assert(!return_state(&valid));
    src.h = (struct tl_header){TL_MAGIC, 1080, 600, 3, 11, 2, 2, 0};
    src.states[0].addr_u = src.states[0].addr_v = 3;
    src.states[1].addr_u = src.states[1].addr_v = 1;
    src.draws[0] = (struct tl_draw){5, 0x1c4, 4, 1, 1300, 1300, 0, 0};
    src.draws[1] = (struct tl_draw){6, 0x144, 4, 2, 1300, 1300, 0, 0};
    src.draws[2] = (struct tl_draw){4, 0x104, 3, 1, 1300, 1300, 0, 1};
    for (int i = 0; i < 11; ++i) {
        src.vertices[i].x = (float)i;
        src.vertices[i].rhw = 1;
        src.vertices[i].diffuse = 0xff1265a4u;
    }
    assert(load_test(0) && f.layers == 2);
    check_order();
    assert(out.draws == 2 && out.runs[0].count == 12 && out.runs[1].count == 3);
    const int order[] = {0,1,2,2,1,3,4,5,6,4,6,7,8,9,10};
    assert(out.count == sizeof(order)/sizeof(*order));
    for (unsigned i = 0; i < out.count; ++i) {
        assert(out.vertices[i].x == order[i]);
        assert(out.vertices[i].argb == 0xff1265a4u);
    }
    assemble(&f, &out, PAGE);
    assert(out.draws == 3);
    /* Keep texture layers and primitive order, encode additive draws only.
     * A different sampler must still split a dual-source batch. */
    f.states[0].dst = 6;
    f.states[1] = f.states[0];
    f.states[1].dst = 2;
    f.draws[1].state = 1;
    assemble(&f, &out, DUAL_SOURCE);
    assert(out.draws == 1 && out.count == 15);
    assert(out.vertices[0].layer == f.tiles[1].layer);
    assert(out.vertices[6].layer == f.tiles[2].layer + MAX_LAYERS);
    assert(out.vertices[12].layer == f.tiles[1].layer);
    f.states[1].minify = 2;
    assemble(&f, &out, DUAL_SOURCE);
    assert(out.draws == 3);
    assert(!load_test(1));
    src.draws[1].count = UINT32_MAX;
    assert(!load_test(0));
    src.draws[1].count = 4;
    src.draws[1].texture = 3;
    assert(!load_test(0));
    src.draws[1].texture = 2;
    src.vertices[4].u = 1.5f;
    assert(!load_test(0));
    src.draws[1].state = 1;
    assert(load_test(0));
    check_order();
    assert(out.draws == 3 && out.vertices[6].u == 1.5f);
    src.vertices[4].u = NAN;
    assert(!load_test(0));
    src.vertices[4].u = 1;
    src.h.errors = 1;
    assert(!load_test(0));
    for (int i = 1; i < argc; ++i) {
        FILE *in = fopen(argv[i], "rb");
        assert(in && load_frame(in, &f));
        fclose(in);
        check_order();
        printf("%s: %u commands, %u runs, %u vertices\n", argv[i], f.h.draws, out.draws, out.count);
    }
    return 0;
}
