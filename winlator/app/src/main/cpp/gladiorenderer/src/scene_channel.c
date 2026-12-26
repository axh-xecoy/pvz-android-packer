/* Single ordered D3D7 stream. The producer is an optional Wine component.
 * The Android activity owns a fresh channel for each guest launch. */
#include "scene_channel.h"
#include <pthread.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "scene.h"
#ifdef PVZ_SCENE_STATS
#include <android/log.h>
static unsigned accepted, rejected;
#define STAT(...) __android_log_print(ANDROID_LOG_INFO, "GlesScene", __VA_ARGS__)
#else
#define STAT(...) ((void)0)
#endif

static pthread_mutex_t channel_lock = PTHREAD_MUTEX_INITIALIZER;
static struct live_slot *slot;
static char *pending_path;
static int pending_fd = -1;
static uint64_t session;
bool scene_active, scene_pending;

static bool scene_commit(void)
{
    int32_t expected = RENDERING;
    return __atomic_compare_exchange_n(&slot->status, &expected, COMMITTING,
            false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE);
}

#define PVZ_SCENE
#include "scene-render.inc"

static bool unlink_channel(void)
{
    if (!pending_path) return true;
    struct stat file, name;
    bool removed = fstat(pending_fd, &file) == 0 && lstat(pending_path, &name) == 0 &&
            name.st_dev == file.st_dev && name.st_ino == file.st_ino && unlink(pending_path) == 0;
    free(pending_path);
    pending_path = NULL;
    close(pending_fd);
    pending_fd = -1;
    return removed;
}

static void close_channel(void)
{
    __atomic_store_n(&scene_active, false, __ATOMIC_RELEASE);
    unlink_channel();
    if (slot) munmap(slot, sizeof(*slot));
    slot = NULL;
}

static uint64_t open_channel(const char *path)
{
    int fd = open(path, O_CLOEXEC | O_NOFOLLOW | O_RDWR);
    struct stat file;
    if (fd < 0) return 0;
    if (fstat(fd, &file) || !S_ISREG(file.st_mode) || file.st_uid != getuid() ||
            file.st_nlink != 1 || file.st_size || fchmod(fd, 0600) ||
            ftruncate(fd, sizeof(*slot)) || posix_fallocate(fd, 0, 4096)) {
        close(fd);
        return 0;
    }
    struct live_slot *fresh = mmap(NULL, sizeof(*slot), PROT_READ|PROT_WRITE, MAP_SHARED, fd, 0);
    char *copy = strdup(path);
    if (fresh == MAP_FAILED || !copy) {
        if (fresh != MAP_FAILED) munmap(fresh, sizeof(*fresh));
        close(fd);
        free(copy);
        return 0;
    }
    pthread_mutex_lock(&channel_lock);
    close_channel();
    pending_path = copy;
    pending_fd = fd;
    slot = fresh;
    slot->magic = SCENE_MAGIC;
    slot->reset = 1;
    __atomic_store_n(&slot->status, IDLE, __ATOMIC_RELEASE);
    uint64_t next = ++session;
#ifdef PVZ_SCENE_STATS
    accepted = rejected = 0;
    STAT("opened");
#endif
    __atomic_store_n(&scene_pending, true, __ATOMIC_RELEASE);
    __atomic_store_n(&scene_active, true, __ATOMIC_RELEASE);
    pthread_mutex_unlock(&channel_lock);
    return next;
}

static void finish_channel(uint64_t ticket)
{
    pthread_mutex_lock(&channel_lock);
    if (ticket == session) close_channel();
    pthread_mutex_unlock(&channel_lock);
}

void scene_destroy(EGLContext context)
{
    if (context == EGL_NO_CONTEXT) return;
    pthread_mutex_lock(&channel_lock);
    if (owner == context) {
        if (eglGetCurrentContext() == context) {
            if (array_tex) glDeleteTextures(1, &array_tex);
            if (vbo) glDeleteBuffers(1, &vbo);
            if (vao) glDeleteVertexArrays(1, &vao);
            if (program) glDeleteProgram(program);
        }
        owner = EGL_NO_CONTEXT;
        array_tex = vbo = vao = program = 0;
        memset(&cache, 0, sizeof(cache));
        /* A retained-texture request will now fail can_update. The producer
         * receives reset with the rejection and resends all textures. */
    }
    pthread_mutex_unlock(&channel_lock);
}

bool scene_take_software_present(unsigned width, unsigned height)
{
    uint32_t expected = scene_canvas_id(width, height);
    if (!expected || !__atomic_load_n(&scene_active, __ATOMIC_ACQUIRE)) return false;
    /* Consume once, never carry a software hint into a later D3D swap.
     * The lock protects the mapping lifetime while Wine owns the writer. */
    pthread_mutex_lock(&channel_lock);
    bool software = slot && __atomic_load_n(&slot->software_canvas, __ATOMIC_ACQUIRE) == expected
            && __atomic_compare_exchange_n(&slot->software_canvas, &expected, 0, false,
                                            __ATOMIC_ACQ_REL, __ATOMIC_RELAXED);
#ifdef PVZ_SCENE_STATS
    static bool previous;
    if (previous != software) STAT("software=%d canvas=%ux%u", software, width, height);
    previous = software;
#endif
    pthread_mutex_unlock(&channel_lock);
    return software;
}

static void process_marker(const unsigned char *data, int size)
{
    int32_t expected = PUBLISHED;
    uint32_t signature[] = {0x7da3b517, slot->seq, 0x3ec00000, 0x3f200000};
    int offset = 0;
    for (; size-offset >= (int)sizeof(signature); offset += 4)
        if (!memcmp(data+offset, signature, sizeof(signature))) break;
    if (size-offset < (int)sizeof(signature)) return;
    if (!__atomic_compare_exchange_n(&slot->status, &expected, RENDERING,
            false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) return;
    int error = -5;
    uint32_t length = slot->length;
    if (!slot->error && length && length <= LIVE_FRAME_BYTES)
        error = render_scene(slot, length);
    int32_t state = __atomic_load_n(&slot->status, __ATOMIC_ACQUIRE);
    if (state == CANCELLED) return;
    slot->reset = !!error;
#ifdef PVZ_SCENE_STATS
    if (error) ++rejected; else ++accepted;
    if (((accepted + rejected) % 64) == 1 || (error && rejected <= 4))
        STAT("accepted=%u rejected=%u error=%d draws=%u batches=%u canvas=%ux%u", accepted, rejected,
                error, frame.h.draws, batch.draws, frame.h.width, frame.h.height);
#endif
    int result = state == COMMITTING ? (error ? FAILED_AFTER_DRAW : RETURNED) : REJECTED;
    __atomic_compare_exchange_n(&slot->status, &state, result, false, __ATOMIC_RELEASE, __ATOMIC_RELAXED);
}

void scene_draw(const unsigned char *data, int size)
{
    pthread_mutex_lock(&channel_lock);
    if (slot) {
        int status = __atomic_load_n(&slot->status, __ATOMIC_ACQUIRE);
        if (status == CONNECTED) {
            __atomic_store_n(&scene_pending, false, __ATOMIC_RELEASE);
            STAT("connected");
            /* No texture or vertex is written before both sides map the file
             * and its name has been removed from the private Wine prefix. */
            if (pending_fd >= 0 && posix_fallocate(pending_fd, 0, sizeof(*slot)) == 0 &&
                    unlink_channel()) __atomic_store_n(&slot->status, REQUEST, __ATOMIC_RELEASE);
            else close_channel();
        } else if (status == PUBLISHED && data && size > 0) process_marker(data, size);
    }
    pthread_mutex_unlock(&channel_lock);
}

#ifdef __ANDROID__
#include <jni.h>
JNIEXPORT jlong JNICALL
Java_com_winlator_xserver_extensions_GLXExtension_openScene(JNIEnv *env, jclass cls, jstring path)
{
    const char *name = (*env)->GetStringUTFChars(env, path, NULL);
    if (!name) return 0;
    uint64_t ticket = open_channel(name);
    (*env)->ReleaseStringUTFChars(env, path, name);
    return ticket;
}

JNIEXPORT void JNICALL
Java_com_winlator_xserver_extensions_GLXExtension_closeScene(JNIEnv *env, jclass cls, jlong ticket)
{
    finish_channel(ticket);
}
#endif
