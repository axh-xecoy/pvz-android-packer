#include "upload.inc"

#ifndef TL_HOST
struct comparison {
    unsigned different, over2, over8, max, sum, inverted, swapped, center8, cards8;
    unsigned left, top, right, bottom;
};

static struct comparison compare_rgb(const unsigned char *bgra)
{
    struct comparison c = {0};
    for (int y = 0; y < H; ++y) for (int x = 0; x < W; ++x) {
        const unsigned char *src = bgra + (y*W+x)*4;
        const unsigned char *out = pixels + ((H-1-y)*W+x)*4;
        const unsigned char *alt = pixels + (y*W+x)*4;
        unsigned max = 0;
        for (int i = 0; i < 3; ++i) {
            unsigned d = abs(src[2-i] - out[i]);
            if (max < d) max = d;
            c.sum += d;
            c.inverted += abs(src[2-i] - alt[i]);
            c.swapped += abs(src[i] - out[i]);
        }
        if (max > c.max) c.max = max;
        c.different += max != 0;
        c.over2 += max > 2;
        c.over8 += max > 8;
        if (max > 8) {
            if (c.over8 == 1 || (unsigned)x < c.left) c.left = x;
            if (c.over8 == 1 || (unsigned)y < c.top) c.top = y;
            if ((unsigned)x > c.right) c.right = x;
            if ((unsigned)y > c.bottom) c.bottom = y;
        }
        c.center8 += max > 8 && x >= 340 && x < 740 && y >= 140 && y < 450;
        c.cards8 += max > 8 && x >= 16 && x < 584 && y >= 120 && y < 510;
    }
    return c;
}

static int render_live(struct live_slot *p)
{
    double start = clock_ms(CLOCK_MONOTONIC);
    if (p->error || !p->length || p->length > LIVE_FRAME_BYTES) return 0;
    FILE *in = fmemopen(p->commands, p->length, "rb");
    CHECK(in);
    int ok = load_frame(in, &frame);
    fclose(in);
    if (!ok) {
        fprintf(stderr, "unsupported command packet commands=%u textures=%u states=%u\n",
                frame.h.draws, frame.h.textures, frame.h.states);
        return 0;
    }
    if (!keep_layout(&cache, &frame, p) || !can_update(&cache, &frame, p)) {
        fprintf(stderr, "unavailable texture placement textures=%u untextured=%u\n",
                frame.h.textures, !!frame.tiles[0].width);
        return 0;
    }
    unsigned uploads = upload_live(p);
    draw(ARRAY);
    double ms = clock_ms(CLOCK_MONOTONIC)-start;
    CHECK(glGetError() == GL_NO_ERROR);
    unsigned draws = batch.draws;
    struct comparison c = {0};
    if (p->ref) {
        CHECK(p->ref == frame.h.draws);
        glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
        CHECK(glGetError() == GL_NO_ERROR);
        c = compare_rgb(p->bgra);
        if (c.over8)
            fprintf(stderr, "bounds,%u,%u,%u,%u,%u\n", p->seq,c.left,c.top,c.right,c.bottom);
        draw(SINGLE);
        glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, reference);
        CHECK(glGetError() == GL_NO_ERROR && !memcmp(reference, pixels, sizeof(pixels)));
    }
    printf("%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%.4f,%u,%u,%u,%u,%u,%u,%u,%u,%u\n",
            p->seq, p->skipped, p->reset, !!p->ref, frame.h.draws, draws, frame.layers, frame.h.textures,
            uploads, p->used, ms, c.different, c.over2, c.over8, c.max, c.sum, c.inverted, c.swapped,
            c.center8, c.cards8);
    fflush(stdout);
    return 1;
}

static void observe(unsigned count)
{
    CHECK(count && count <= 1024);
    int fd = open("tl-match.bin", O_RDWR|O_CREAT|O_EXCL|O_CLOEXEC, 0600);
    CHECK(fd >= 0 && ftruncate(fd, sizeof(struct live_slot)) == 0);
    struct live_slot *p = mmap(NULL, sizeof(*p), PROT_READ|PROT_WRITE, MAP_SHARED, fd, 0);
    CHECK(p != MAP_FAILED);
    close(fd);
    p->magic = LIVE_MAGIC;
    unsigned good = 0, rejected = 0;
    int reset = 1;
    puts("seq,skipped,reset,reference,commands,draws,layers,textures,uploads,bytes,wall_ms,different,over2,over8,max,sum,inverted,swapped,center8,cards8");
    fflush(stdout);
    double deadline = clock_ms(CLOCK_MONOTONIC)+45000;
    while (good < count && rejected < 5) {
        p->reset = reset || good == count/2;
        __atomic_store_n(&p->status, REQUEST, __ATOMIC_RELEASE);
        while (__atomic_load_n(&p->status, __ATOMIC_ACQUIRE) != PUBLISHED) {
            if (clock_ms(CLOCK_MONOTONIC) > deadline) goto done;
            usleep(1000);
        }
        reset = !render_live(p);
        if (reset) {
            fprintf(stderr, "reject seq=%u error=%u bytes=%u length=%u\n",
                    p->seq, p->error, p->used, p->length);
            ++rejected;
        } else ++good;
    }
done:
    fprintf(stderr, "good=%u rejected=%u status=%d\n", good, rejected,
            __atomic_load_n(&p->status, __ATOMIC_ACQUIRE));
    glDeleteTextures(1, &array_tex);
    munmap(p, sizeof(*p));
    CHECK(unlink("tl-match.bin") == 0);
    CHECK(good == count);
}
#endif
