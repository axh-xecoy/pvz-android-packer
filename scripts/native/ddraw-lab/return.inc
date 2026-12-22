/* Independent ARM64 test process. Never export the mapping or its pixels. */
#include "return.h"

static int render_return(struct live_slot *p)
{
#ifndef TL_HOST
    double start = clock_ms(CLOCK_MONOTONIC);
#endif
    for (unsigned i = 0; i < frame.h.states; ++i)
        if (!return_state(&frame.states[i])) return 0;
    if (!keep_layout(&cache, &frame, p) || !can_update(&cache, &frame, p)) return 0;
    unsigned uploads = upload_live(p);
#ifndef TL_HOST
    double prepared = clock_ms(CLOCK_MONOTONIC);
#else
    (void)uploads;
#endif
    draw(ARRAY);
#ifndef TL_HOST
    double rendered = clock_ms(CLOCK_MONOTONIC);
#endif
    glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
    if (glGetError() != GL_NO_ERROR) return 0;
#ifndef TL_HOST
    double read = clock_ms(CLOCK_MONOTONIC);
#endif
    return_bgra(p->bgra, pixels, W, H);
#ifndef TL_HOST
    double end = clock_ms(CLOCK_MONOTONIC);
    printf("%u,%u,%u,%u,%u,%u,%.4f,%.4f,%.4f,%.4f\n",
            p->seq, p->reset, frame.h.draws, batch.draws, uploads, p->used,
            prepared-start, rendered-prepared, read-rendered, end-read);
#endif
    return 1;
}

#ifdef TL_HOST
static void check_return(const char *path)
{
    static struct live_slot slot;
    FILE *in = fopen(path, "rb");
    CHECK(in && load_frame(in, &frame));
    fclose(in);
    slot.reset = 1;
    slot.used = 0;
    for (unsigned j = 1; j <= frame.h.textures; ++j) {
        unsigned n = (frame.tiles[j].width+2)*(frame.tiles[j].height+2)*4;
        CHECK(n <= LIVE_TEXTURE_BYTES-slot.used);
        slot.entries[j] = (struct live_entry){j,n};
        for (unsigned u = 0; u < n; u += 4) {
            uint8_t *pixel = slot.updates + slot.used + u;
            pixel[0] = j;
            pixel[1] = u/4;
            pixel[2] = j*23;
            pixel[3] = 175;
        }
        slot.used += n;
    }
    CHECK(render_return(&slot));
    unsigned runs = batch.draws;
    draw(SINGLE);
    glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, reference);
    unsigned lit = 0;
    for (unsigned y = 0; y < H; ++y) for (unsigned x = 0; x < W; ++x) {
        unsigned a = (y*W+x)*4, b = ((H-y-1)*W+x)*4;
        for (unsigned k = 0; k < 4; ++k) CHECK(slot.bgra[a+k] == reference[b+(k==3 ? 3 : 2-k)]);
        lit += !!reference[b+1];
    }
    CHECK(lit > W*H/3 && glGetError() == GL_NO_ERROR);
    printf("equal commands=%u batches=%u pixels=%u lit=%u\n", frame.h.draws, runs, W*H, lit);
    glDeleteTextures(1, &array_tex);
    array_tex = 0;
}
#else
static int return_scene(struct live_slot *p)
{
    if (p->error || !p->length || p->length > LIVE_FRAME_BYTES) return 0;
    FILE *in = fmemopen(p->commands, p->length, "rb");
    if (!in) return 0;
    int ok = load_frame(in, &frame);
    fclose(in);
    return ok && render_return(p);
}

static void serve(unsigned count)
{
    CHECK(count && count <= 4096);
    int fd = open("tl-direct.bin", O_RDWR|O_CREAT|O_EXCL|O_CLOEXEC, 0600);
    CHECK(fd >= 0 && ftruncate(fd, sizeof(struct live_slot)) == 0);
    struct live_slot *p = mmap(NULL, sizeof(*p), PROT_READ|PROT_WRITE, MAP_SHARED, fd, 0);
    CHECK(p != MAP_FAILED);
    close(fd);
    p->magic = LIVE_MAGIC;
    unsigned good = 0, rejected = 0;
    int reset = 1;
    puts("seq,reset,commands,draws,uploads,bytes,prepare_ms,render_ms,read_ms,convert_ms");
    fflush(stdout);
    double deadline = clock_ms(CLOCK_MONOTONIC)+120000;
    while (good < count && rejected < 5) {
        p->reset = reset;
        __atomic_store_n(&p->status, REQUEST, __ATOMIC_RELEASE);
        while (__atomic_load_n(&p->status, __ATOMIC_ACQUIRE) != PUBLISHED) {
            if (clock_ms(CLOCK_MONOTONIC) > deadline) goto done;
            usleep(250);
        }
        reset = !return_scene(p);
        if (reset) ++rejected;
        else ++good;
        __atomic_store_n(&p->status, reset ? REJECTED : RETURNED, __ATOMIC_RELEASE);
        fflush(stdout);
        double ack = clock_ms(CLOCK_MONOTONIC) + 1000;
        while (__atomic_load_n(&p->status, __ATOMIC_ACQUIRE) != IDLE) {
            if (clock_ms(CLOCK_MONOTONIC) > ack) goto done;
            usleep(250);
        }
    }
done:
    fprintf(stderr, "good=%u rejected=%u status=%d\n", good, rejected,
            __atomic_load_n(&p->status, __ATOMIC_ACQUIRE));
    glDeleteTextures(1, &array_tex);
    munmap(p, sizeof(*p));
    CHECK(unlink("tl-direct.bin") == 0);
}
#endif
