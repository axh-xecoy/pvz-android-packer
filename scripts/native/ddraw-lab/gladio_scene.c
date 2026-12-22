/* Isolated Gladio experiment. Called on the GL request thread at a degenerate
 * draw, before Gladio consumes its client arrays. Never link into Release. */
#include "scene-render.inc"

#ifndef TL_GL_TEST
#include <time.h>
#include <unistd.h>
#include <sys/mman.h>
#include <pthread.h>
static struct live_slot *slot;
static FILE *stats;
static pthread_once_t once = PTHREAD_ONCE_INIT;

static void attach(void)
{
    int fd = open(TL_DIRECTORY "/tl-gl.bin", O_RDWR|O_CREAT|O_EXCL|O_CLOEXEC, 0600);
    if (fd < 0) return;
    if (!ftruncate(fd, sizeof(*slot))) {
        void *address = mmap(NULL, sizeof(*slot), PROT_READ|PROT_WRITE, MAP_SHARED, fd, 0);
        if (address != MAP_FAILED) {
            slot = address;
            stats = fopen(TL_DIRECTORY "/tl-gl.csv", "wx");
            slot->magic = LIVE_MAGIC;
            slot->reset = 1;
            __atomic_store_n(&slot->status, REQUEST, __ATOMIC_RELEASE);
        }
    }
    close(fd);
}

static double ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec*1e3 + ts.tv_nsec*1e-6;
}

void tl_gl_draw(int mode, int count, const unsigned char *data, int size)
{
    pthread_once(&once, attach);
    if (!slot || mode != GL_TRIANGLES || count != 9 ||
            __atomic_load_n(&slot->status, __ATOMIC_ACQUIRE) != PUBLISHED) return;
    uint32_t signature[] = {0x7da3b517, slot->seq, 0x3ec00000, 0x3f200000};
    int offset = 0;
    for (; size-offset >= (int)sizeof(signature); offset += 4)
        if (!memcmp(data+offset, signature, sizeof(signature))) break;
    if (size-offset < (int)sizeof(signature)) return;
    int expected = PUBLISHED;
    if (!__atomic_compare_exchange_n(&slot->status, &expected, RENDERING, 0,
            __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) return;
    double start = ms();
    int error = -5;
    if (!slot->error && slot->length && slot->length <= LIVE_FRAME_BYTES) {
        FILE *in = fmemopen(slot->commands, slot->length, "rb");
        if (in) {
            error = render_scene(slot, in);
            fclose(in);
        }
    }
    if (stats) {
        fprintf(stats, "%u,%u,%d,%u,%u,%u,%.4f\n", slot->seq,slot->ref,error,
                frame.h.draws,batch.draws,slot->used,ms()-start);
        if (error || !(slot->seq % 16)) fflush(stats);
    }
    slot->reset = !!error;
    __atomic_store_n(&slot->status, error ? REJECTED : RETURNED, __ATOMIC_RELEASE);
}
#endif
