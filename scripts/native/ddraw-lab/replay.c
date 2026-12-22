/* Android ARM64 offline replay. Build with -DTL_LIVE for the private observer.
 * NDK aarch64-linux-android26-clang -O2 replay.c -lEGL -lGLESv3 -o replay */
#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <stdlib.h>
#include <time.h>
#include <stddef.h>
#include "replay.h"
#ifndef TL_HOST
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>
#endif

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "failed line %d: %s\n", __LINE__, #x); exit(1); } } while (0)
static struct tl_frame frame;
static unsigned char reference[1080*600*4], pixels[1080*600*4];

#ifndef TL_HOST
/* Optional two-process experiment. Fork before starting EGL. The consumer
 * requests a fresh copy per frame, with at most one slot in flight. */
enum { SLOT_BYTES = sizeof(struct tl_frame), BRIDGE = ARRAY+1 };
static int channel = -1, frame_id;
static pid_t producer;
static unsigned char *slot;
static size_t packet_sizes[3];
static struct tl_frame received;

static void start_bridge(int n, char **paths)
{
    int ends[2];
    slot = mmap(NULL, SLOT_BYTES, PROT_READ|PROT_WRITE, MAP_SHARED|MAP_ANONYMOUS, -1, 0);
    CHECK(slot != MAP_FAILED && socketpair(AF_UNIX, SOCK_SEQPACKET, 0, ends) == 0);
    for (int i = 0; i < n; ++i) {
        FILE *file = fopen(paths[i], "rb");
        CHECK(file && load_frame(file, &frame));
        long size = ftell(file);
        CHECK(size > 0 && size <= SLOT_BYTES);
        packet_sizes[i] = size;
        fclose(file);
    }
    producer = fork();
    CHECK(producer >= 0);
    if (!producer) {
        close(ends[0]);
        unsigned char *buffers[3];
        for (int i = 0; i < n; ++i) {
            FILE *file = fopen(paths[i], "rb");
            buffers[i] = malloc(packet_sizes[i]);
            CHECK(file && buffers[i] && fread(buffers[i], packet_sizes[i], 1, file) == 1);
            fclose(file);
        }
        unsigned char id;
        while (read(ends[1], &id, 1) == 1) {
            CHECK(id < n);
            memcpy(slot, buffers[id], packet_sizes[id]);
            CHECK(write(ends[1], &id, 1) == 1);
        }
        _exit(0);
    }
    close(ends[1]);
    channel = ends[0];
}

static void receive_packet(void)
{
    unsigned char id = frame_id, reply;
    CHECK(write(channel, &id, 1) == 1 && read(channel, &reply, 1) == 1 && id == reply);
    FILE *stream = fmemopen(slot, packet_sizes[id], "rb");
    CHECK(stream && load_frame(stream, &received));
    fclose(stream);
    /* Only immutable replay fixtures are supported, never new texture contents. */
    CHECK(!memcmp(&received.h, &frame.h, sizeof(frame.h)));
    CHECK(!memcmp(received.states, frame.states, frame.h.states*sizeof(*frame.states)));
    CHECK(!memcmp(received.tiles, frame.tiles, sizeof(frame.tiles)));
}

static double clock_ms(clockid_t id)
{
    struct timespec t;
    CHECK(!clock_gettime(id, &t));
    return t.tv_sec * 1000.0 + t.tv_nsec * 1e-6;
}

#endif
#include "gles.inc"

#ifndef TL_HOST
static unsigned edge(unsigned x, unsigned n, unsigned address)
{
    if (!x) return address == 1 ? n-1 : 0;
    if (x > n) return address == 1 ? 0 : n-1;
    return x-1;
}

static void fill_pages(void)
{
    glTexStorage3D(GL_TEXTURE_2D_ARRAY, 1, GL_RGBA8, SIDE, SIDE, frame.layers);
    for (unsigned id = 1; id <= frame.h.textures; ++id) {
        struct tile t = frame.tiles[id];
        if (!t.width) continue;
        unsigned w = t.width+2, h = t.height+2;
        unsigned char *data = malloc(w*h*4);
        CHECK(data);
        for (unsigned y = 0; y < h; ++y) for (unsigned x = 0; x < w; ++x) {
            unsigned u = edge(x, t.width, t.u), v = edge(y, t.height, t.v);
            unsigned char *q = data + 4*(y*w+x);
            q[0] = (u+id*73) & 255;
            q[1] = (v+id*31) & 255;
            q[2] = (v^u^id) & 255;
            q[3] = (u+v+id)%5 ? 60+(id&127) : 0;
        }
        glTexSubImage3D(GL_TEXTURE_2D_ARRAY, 0, t.x-1, t.y-1, t.layer, w, h, 1,
                GL_RGBA, GL_UNSIGNED_BYTE, data);
        free(data);
    }
    CHECK(glGetError() == GL_NO_ERROR);
}

#endif
#ifndef TL_HOST
static int compare(const void *a, const void *b)
{
    double x = *(const double *)a, y = *(const double *)b;
    return (x > y) - (x < y);
}

static void benchmark(int index)
{
    static const char *names[] = {"single", "page", "array", "bridge"};
    frame_id = index;
    int cases = channel < 0 ? 3 : 2;
    GLuint tex;
    glGenTextures(1, &tex);
    glBindTexture(GL_TEXTURE_2D_ARRAY, tex);
    fill_pages();
    draw(SINGLE);
    glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, reference);
    unsigned lit = 0;
    for (int i = 0; i < W*H*4; i += 4)
        lit += !!(reference[i] | reference[i+1] | reference[i+2]);
    fprintf(stderr, "frame=%d lit=%u size=%ux%u textures=%u states=%u layers=%u\n", index,
            lit, frame.h.width, frame.h.height, frame.h.textures, frame.h.states, frame.layers);
    CHECK(lit > W*H/3 && glGetError() == GL_NO_ERROR);
    for (int round = 0; round < 3; ++round) for (int k = 0; k < cases; ++k) {
        int variant = (channel < 0 ? SINGLE : ARRAY) + (k+round+index)%cases;
        for (int w = 0; w < 4; ++w) draw(variant);
        double spans[1024], start = clock_ms(CLOCK_MONOTONIC), prev = start;
        double cpu = clock_ms(CLOCK_THREAD_CPUTIME_ID);
        int n = 0;
        do {
            draw(variant);
            double end = clock_ms(CLOCK_MONOTONIC);
            spans[n++] = end-prev;
            prev = end;
        } while (prev-start < 370 && n < 1024);
        cpu = clock_ms(CLOCK_THREAD_CPUTIME_ID)-cpu;
        glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
        CHECK(glGetError() == GL_NO_ERROR);
        CHECK(!memcmp(pixels, reference, sizeof(pixels)));
        qsort(spans, n, sizeof(*spans), compare);
        printf("%d,%d,%s,%u,%u,%u,%u,%d,%.4f,%.4f,%.4f,equal\n", index, round,
               names[variant-SINGLE], frame.h.draws, batch.draws, frame.layers, batch.count,
               n, spans[(n-1)/2], spans[(95*n-1)/100], cpu/n);
        fflush(stdout);
    }
    glDeleteTextures(1, &tex);
}

#endif
#if defined(TL_LIVE) || defined(TL_HOST)
#include "observer.inc"
#include "return.inc"
#endif

int main(int argc, char **argv)
{
#ifndef TL_HOST
    if (argc >= 2 && !strcmp(argv[1], "--bridge")) {
        ++argv;
        --argc;
        CHECK(argc >= 2 && argc <= 4);
        start_bridge(argc-1, argv+1);
    }
#endif
    CHECK(argc >= 2 && argc <= 4);
    EGLDisplay d = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    CHECK(eglInitialize(d, NULL, NULL));
    EGLint attr[] = {EGL_SURFACE_TYPE,EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE,EGL_OPENGL_ES3_BIT,
        EGL_RED_SIZE,8,EGL_GREEN_SIZE,8,EGL_BLUE_SIZE,8,EGL_ALPHA_SIZE,8,EGL_DEPTH_SIZE,24,EGL_NONE};
    EGLConfig cfg;
    EGLint count;
    CHECK(eglChooseConfig(d, attr, &cfg, 1, &count) && count == 1);
    EGLint dim[] = {EGL_WIDTH,W,EGL_HEIGHT,H,EGL_NONE}, ver[] = {EGL_CONTEXT_CLIENT_VERSION,3,EGL_NONE};
    EGLSurface p = eglCreatePbufferSurface(d, cfg, dim);
    EGLContext ctx = eglCreateContext(d, cfg, EGL_NO_CONTEXT, ver);
    CHECK(eglMakeCurrent(d, p, p, ctx));
    fprintf(stderr, "%s | %s\n", glGetString(GL_RENDERER), glGetString(GL_VERSION));
    pipeline();
#ifdef TL_HOST
    for (int i = 1; i < argc; ++i) check_return(argv[i]);
#else
#ifdef TL_LIVE
    if (argc == 3 && !strcmp(argv[1], "--serve") && channel < 0) {
        serve(strtoul(argv[2], NULL, 10));
        argc = 1;
    }
    if (argc == 3 && !strcmp(argv[1], "--observe") && channel < 0) {
        observe(strtoul(argv[2], NULL, 10));
        argc = 1;
    }
#endif
    if (argc > 1) puts("frame,round,variant,commands,draws,layers,vertices,samples,p50_ms,p95_ms,cpu_ms,pixels");
    for (int i = 1; i < argc; ++i) {
        FILE *file = fopen(argv[i], "rb");
        CHECK(file && load_frame(file, &frame));
        fclose(file);
        benchmark(i-1);
    }
#endif
    eglMakeCurrent(d, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    eglDestroyContext(d, ctx);
    eglDestroySurface(d, p);
    eglTerminate(d);
#ifndef TL_HOST
    if (channel >= 0) {
        int status;
        close(channel);
        CHECK(waitpid(producer, &status, 0) == producer && WIFEXITED(status) && !WEXITSTATUS(status));
        munmap(slot, SLOT_BYTES);
    }
#endif
    return 0;
}
