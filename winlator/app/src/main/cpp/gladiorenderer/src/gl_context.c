#include "gl_context.h"
#include "scene_channel.h"
#include "bgra_stream.h"
#include "gl_renderer.h"
#include "gl_dsa.h"
#include "sysvshared_memory.h"
#include "request_handler.h"
#include "host_cache.h"

#include <ctype.h>
#include <time.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "gl_stat_names.h"

static inline const char* statName(int code) {
    int idx = code - REQUEST_CODE_GL_CALL_START;
    if (idx >= 0 && idx < GL_STAT_REQUEST_NAME_COUNT) return glStatRequestNames[idx];
    if (code == REQUEST_CODE_SET_CURRENT_RENDER_WINDOW) return "SetCurrentRenderWindow";
    if (code == REQUEST_CODE_SWAP_DISPLAY_BUFFERS) return "SwapDisplayBuffers";
    return "?";
}

extern EGLContext globalEGLContext;

/* ---- 性能采样：GL 请求分发表 ----------------------------------------- */
#define GL_STAT_SLOTS 600
static volatile int g_perfEnabled = 0;
static unsigned long long g_statCalls[GL_STAT_SLOTS];
static unsigned long long g_statNanos[GL_STAT_SLOTS];
static unsigned long long g_swapCount = 0;
static volatile unsigned long long g_swapTotal = 0;   /* 累计上屏次数，给角标算 fps */
static unsigned long long g_swapNanos = 0;
static unsigned long long g_allCalls = 0;
static unsigned long long g_allNanos = 0;
static unsigned long long g_flushCount = 0;   /* drawImmediate 冲刷次数 */
static unsigned long long g_flushNanos = 0;
/* 完整 gl_recv 墙钟（含等包/调度空闲，不是 CPU 时间）。只统计已返回的调用，
   跨 dump 的长等待全部归入返回所在周期；独立 relaxed 原子避免读清零丢增量。
   n/ms 分别交换，不保证同一请求严格落在同一周期。 */
static unsigned long long g_recvCount = 0, g_recvNanos = 0;

/* dump 才读存活请求线程的 CPU 时钟，避免每个 GL 请求一次 CPU clock syscall。
   pthread_getcpuclockid 得到目标线程的 CLOCK_THREAD_CPUTIME_ID 等价时钟，
   不能在 JNI dump 线程直接读 CLOCK_THREAD_CPUTIME_ID（那会测到 JNI 自己）。
   栈上注册项的加入/移除、CPU 基线和 dump 均由该锁保护；退出前移除，因此
   dump 不会对已退出/复用的 pthread_t 查询时钟。锁不进入逐请求热路径。
   req_cpu_ms 是所有请求线程 CPU 增量之和，不含工作池/GPU/客户端；
   req_cpu_n 是有效线程区间样本数，0 时 ms=-1 表示未采到，不冒充零 CPU。 */
typedef struct PerfRequestThread {
    pthread_t thread;
    unsigned long long cpuLast;
    int cpuValid;
    struct PerfRequestThread* next;
} PerfRequestThread;
static pthread_mutex_t g_perfThreadMutex = PTHREAD_MUTEX_INITIALIZER;
static PerfRequestThread* g_perfThreads = NULL;
static unsigned long long g_exitedCpuNanos = 0;
static unsigned int g_exitedCpuSamples = 0;

static int readRequestCpu(PerfRequestThread* thread, unsigned long long* nanos) {
    clockid_t clockId;
    struct timespec ts;
    if (pthread_getcpuclockid(thread->thread, &clockId) != 0 ||
        clock_gettime(clockId, &ts) != 0) return 0;
    *nanos = (unsigned long long)ts.tv_sec * 1000000000ULL + (unsigned long long)ts.tv_nsec;
    return 1;
}

/* 调用方持有 g_perfThreadMutex。失败后下次只建基线，不制造虚假的 CPU 增量。 */
static int sampleRequestCpu(PerfRequestThread* thread, unsigned long long* delta) {
    unsigned long long cpuNow;
    int valid = readRequestCpu(thread, &cpuNow);
    int sampled = valid && thread->cpuValid;
    if (sampled && cpuNow >= thread->cpuLast) *delta += cpuNow - thread->cpuLast;
    thread->cpuValid = valid;
    if (valid) thread->cpuLast = cpuNow;
    return sampled;
}

static inline unsigned long long nowNanos(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (unsigned long long)ts.tv_sec * 1000000000ULL + (unsigned long long)ts.tv_nsec;
}

/* draw 内部三段计时 + 顶点搬运细分 */
#define GL_SUB_SLOTS 8
static unsigned long long g_subNanos[GL_SUB_SLOTS];
static unsigned long long g_subCount[GL_SUB_SLOTS];

/* 每个顶点属性槽的搬运量统计（判断顶点数据到底从哪来、有多大） */
static unsigned long long g_attrDraws[24];
static unsigned long long g_attrBytes[24];
static unsigned long long g_attrMax[24];
static unsigned long long g_attrVbo[24];
static unsigned long long g_attrInline[24];
/* BGRA 槽的 offset/stride/type 细节：判断「整块上传」到底浪费了多少 */
static unsigned long long g_bgraOffSum[24];
static unsigned long long g_bgraOffMax[24];
static unsigned long long g_bgraLastStride[24];
static unsigned long long g_bgraLastType[24];
static unsigned long long g_bgraLastSize[24];
static unsigned long long g_bgraLastCount;
/* 顶点上传缓冲的真实分配量 bufSize = off + first*stride + sliceLen。
   即使只搬 100 多字节，只要 first 很大，驱动就得为此分配几百 KB 存储，
   这是「省了带宽却更卡」最可能的解释，所以把分配量和 first 都量出来。 */
static unsigned long long g_vaAllocSum = 0, g_vaAllocMax = 0, g_vaFirstMax = 0, g_vaAllocN = 0;
/* BGRA 上传的“内容重复率”：如果连续 draw 的颜色小片内容和落点完全一样，
   就有机会只上传一次、后续 draw 复用同一块 VBO，直接省掉每次 524 KB 的 orphan。 */
static unsigned char g_bgraRepPayload[4096];
static size_t g_bgraRepBytes = 0, g_bgraRepDest = 0;
static int g_bgraRepStride = 0, g_bgraRepValid = 0;
static unsigned long long g_bgraRepHit = 0, g_bgraRepTotal = 0;
/* Time only the grouped BGRA glBufferData(NULL) call; not CPU packing,
   glBufferSubData, or the broader legacy "bgra swap" timer. */
static unsigned long long g_bgraOrphanN, g_bgraOrphanBytes, g_bgraOrphanNanos, g_bgraPackedN;
static unsigned int g_bgraPackChecks;
static thread_local bool bgraPackEnabled;
enum {
    BGRA_PACK_CHECKED = 1u << 0,
    BGRA_PACK_NO_GLSL = 1u << 1,
    BGRA_PACK_DIVISOR = 1u << 3,
    BGRA_PACK_LEGACY_BUFFER = 1u << 4,
    BGRA_PACK_INLINE_MIXED = 1u << 5,
    BGRA_PACK_LEGACY_OR_UNNORMALIZED = 1u << 6,
    BGRA_PACK_NO_SIZE_GAIN = 1u << 7,
};
/* 服务端相邻 swap 请求的处理起点间隔；仅观测节奏，不能单独判定锁帧/算力瓶颈。 */
/* Use 1-ms buckets; the final bucket includes all gaps >=255 ms.
 * Swap samples and JNI drain are protected by g_perfThreadMutex. */
#define SWAP_GAP_BUCKETS 256
typedef struct SwapGapStats {
    unsigned long long sum, min, max, count, over50ms;
    unsigned int hist[SWAP_GAP_BUCKETS];
} SwapGapStats;
static SwapGapStats g_swapGaps;

int glPerfEnabled(void) { return __atomic_load_n(&g_perfEnabled, __ATOMIC_RELAXED); }unsigned long long glPerfNow(void) { return nowNanos(); }
void glPerfSub(int idx, unsigned long long nanos) {
    if (idx >= 0 && idx < GL_SUB_SLOTS) g_subNanos[idx] += nanos;
}
void glPerfCount(int idx, unsigned long long n) {
    if (idx >= 0 && idx < GL_SUB_SLOTS) g_subCount[idx] += n;
}

/* 「3D 渲染是否真的在用」的地面真相：
   PvZ 的 3D 加速走 ddraw 里的 D3D7 设备（不是 d3d8.dll，那个只在启动自检里用），
   一旦建立 3D 设备，wined3d 必然为它创建带深度附件的渲染目标；
   纯 2D 的 ddraw blit 路径从不创建深度附件。所以「深度渲染目标出现过」就是
   3D 渲染路径真的在跑的硬证据，可以拿来做界面上可见的差异标记。 */
static volatile unsigned long long g_depthTargets = 0;


void glNoteDepthTarget(void) { g_depthTargets++; }

pthread_mutex_t glx_context_mutex = PTHREAD_MUTEX_INITIALIZER;

static void loadJMethods(JMethods* jmethods) {
    JNIEnv* env;
    (*jmethods->jvm)->AttachCurrentThread(jmethods->jvm, &env, NULL);
    jmethods->env = env;

    jclass cls = (*env)->GetObjectClass(env, jmethods->obj);
    jmethods->getWindowSize = (*env)->GetMethodID(env, cls, "getWindowSize", "(I)[S");
    jmethods->clearWindowContent = (*env)->GetMethodID(env, cls, "clearWindowContent", "(I)V");
    jmethods->updateWindowContent = (*env)->GetMethodID(env, cls, "updateWindowContent", "(ISSZ)Z");
    jmethods->getGLXContextPtr = (*env)->GetMethodID(env, cls, "getGLXContextPtr", "(II)J");
}

static void getWindowSize(JMethods* jmethods, int windowId, short* outWidth, short* outHeight) {
    jshortArray windowSize = (*jmethods->env)->CallObjectMethod(jmethods->env, jmethods->obj, jmethods->getWindowSize, windowId);
    jshort* windowSizePtr = (*jmethods->env)->GetShortArrayElements(jmethods->env, windowSize, 0);
    *outWidth = windowSizePtr[0];
    *outHeight = windowSizePtr[1];
    (*jmethods->env)->ReleaseShortArrayElements(jmethods->env, windowSize, windowSizePtr, JNI_ABORT);
}

static void createDisplayBuffer(GLContext* context) {
    currentRenderer->displayBuffer = GLFramebuffer_create();
    GLFramebuffer_bind(GL_FRAMEBUFFER, currentRenderer->displayBuffer);
    /* 这两个附件是「我们自己」给上屏缓冲挂的，不算游戏 3D 渲染路径的证据 */
    glSetInternalAttach(1);
    GLFramebuffer_setAttachment(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, context->displayBufAttachment.texture, 0);
    GLFramebuffer_setAttachment(GL_FRAMEBUFFER, GL_DEPTH_STENCIL_ATTACHMENT, GL_RENDERBUFFER, context->displayBufAttachment.renderbuffer, 0);
    glSetInternalAttach(0);
}

static void destroyDisplayBuffer() {
    if (currentRenderer && currentRenderer->displayBuffer > 0) {
        GLFramebuffer_delete(currentRenderer->displayBuffer);
        currentRenderer->displayBuffer = 0;
    }
}

static void createDisplayBufAttachment(GLContext* context) {
    short width = currentRenderer->displaySize[0];
    short height = currentRenderer->displaySize[1];

    if (context->displayBufAttachment.texture == 0) {
        glGenTextures(1, &context->displayBufAttachment.texture);
        glBindTexture(GL_TEXTURE_2D, context->displayBufAttachment.texture);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glTexImage2D(GL_TEXTURE_2D, 0, PREFERRED_FRAMEBUFFER_FORMAT, width, height, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);
        glBindTexture(GL_TEXTURE_2D, 0);
    }

    if (context->displayBufAttachment.renderbuffer == 0) {
        glGenRenderbuffers(1, &context->displayBufAttachment.renderbuffer);
        glBindRenderbuffer(GL_RENDERBUFFER, context->displayBufAttachment.renderbuffer);
        glRenderbufferStorage(GL_RENDERBUFFER, PREFERRED_RENDERBUFFER_FORMAT, width, height);
        glBindRenderbuffer(GL_RENDERBUFFER, 0);
    }
}

static void destroyDisplayBufAttachment(GLContext* context) {
    if (context->displayBufAttachment.texture > 0) {
        glDeleteTextures(1, &context->displayBufAttachment.texture);
        context->displayBufAttachment.texture = 0;
    }

    if (context->displayBufAttachment.renderbuffer > 0) {
        glDeleteRenderbuffers(1, &context->displayBufAttachment.renderbuffer);
        context->displayBufAttachment.renderbuffer = 0;
    }
}

static void setCurrentRenderWindow(GLContext* context, int windowId) {
    if (windowId == 0) return;
    JMethods* jmethods = &context->jmethods;
    (*jmethods->env)->CallVoidMethod(jmethods->env, jmethods->obj, jmethods->clearWindowContent, windowId);
    if (currentRenderer->displayBuffer > 0) return;

    short width;
    short height;
    getWindowSize(&context->jmethods, windowId, &width, &height);
    if (width == 0 || height == 0) return;

    bool resized = currentRenderer->displaySize[0] != width || currentRenderer->displaySize[1] != height;
    currentRenderer->displaySize[0] = width;
    currentRenderer->displaySize[1] = height;

    if (resized) destroyDisplayBufAttachment(context);
    createDisplayBufAttachment(context);
    createDisplayBuffer(context);

    ARRAYS_FILL(currentRenderer->clientState.framebuffer, MAX_FRAMEBUFFER_TARGETS, 0);
    GLRenderer_setDrawBuffer(currentRenderer, GL_BACK);

    GLTexture* texture = GLTexture_getBound(GL_TEXTURE_2D);
    glBindTexture(GL_TEXTURE_2D, texture ? texture->id : 0);

    glViewport(0, 0, width, height);
    glScissor(0, 0, width, height);
}

static void swapDisplayBuffers(GLContext* context, int drawableId) {
    GLuint framebuffer = currentRenderer->clientState.framebuffer[indexOfGLTarget(GL_FRAMEBUFFER)];
    GLuint drawFramebuffer = currentRenderer->clientState.framebuffer[indexOfGLTarget(GL_DRAW_FRAMEBUFFER)];
    if (framebuffer != drawFramebuffer) GLFramebuffer_bind(GL_FRAMEBUFFER, drawFramebuffer);

    JMethods* jmethods = &context->jmethods;
    // glCopyTexImage2D in updateWindowContent reads the READ binding after
    // the rebind above. It can be either side of Wine's final color blit.
    GLuint readFramebuffer = currentRenderer->clientState.framebuffer[indexOfGLTarget(GL_READ_FRAMEBUFFER)];
    bool flipY = presentFlipY(&currentRenderer->presentation, readFramebuffer,
            scene_take_software_present(currentRenderer->displaySize[0], currentRenderer->displaySize[1]));
    bool result = (*jmethods->env)->CallBooleanMethod(jmethods->env, jmethods->obj,
            jmethods->updateWindowContent, drawableId, currentRenderer->displaySize[0],
            currentRenderer->displaySize[1], flipY ? JNI_TRUE : JNI_FALSE);
    if (result) {
        GLTexture* texture = GLTexture_getBound(GL_TEXTURE_2D);
        glBindTexture(GL_TEXTURE_2D, texture ? texture->id : 0);
    }
    else {
        destroyDisplayBuffer();
        destroyDisplayBufAttachment(context);
        setCurrentRenderWindow(context, drawableId);
    }
}

static bool isCanDrawImmediate(short requestCode) {
    return requestCode == REQUEST_CODE_GL_BEGIN ||
           requestCode == REQUEST_CODE_GL_END ||
           requestCode == REQUEST_CODE_GL_DRAW_ARRAYS ||
           requestCode == REQUEST_CODE_GL_DRAW_ELEMENTS ||
           requestCode == REQUEST_CODE_GL_ENABLE_CLIENT_STATE ||
           requestCode == REQUEST_CODE_GL_DISABLE_CLIENT_STATE ||
           requestCode == REQUEST_CODE_GL_VERTEX_POINTER ||
           requestCode == REQUEST_CODE_GL_COLOR_POINTER ||
           requestCode == REQUEST_CODE_GL_NORMAL_POINTER ||
           requestCode == REQUEST_CODE_GL_TEX_COORD_POINTER ||
           requestCode == REQUEST_CODE_GL_VERTEX4F ||
           requestCode == REQUEST_CODE_GL_COLOR4F ||
           requestCode == REQUEST_CODE_GL_NORMAL3F ||
           requestCode == REQUEST_CODE_GL_TEX_COORD4F ||
           requestCode == REQUEST_CODE_GL_MULTI_TEX_COORD4F ||
           requestCode == REQUEST_CODE_GL_ARRAY_ELEMENT ? false : true;
}

static bool loadBgraPackFlag(JNIEnv* env, jstring flag) {
    if (!flag) return false;
    const char* path = (*env)->GetStringUTFChars(env, flag, NULL);
    if (!path) return false;
    FILE* file = fopen(path, "r");
    (*env)->ReleaseStringUTFChars(env, flag, path);
    if (!file) return false;
    unsigned char value[16];
    size_t bytes = fread(value, 1, sizeof(value), file);
    bool complete = bytes < sizeof(value) && !ferror(file);
    fclose(file);
    size_t i = 0;
    while (i < bytes && isspace(value[i])) i++;
    if (!complete || i == bytes || value[i++] != '1') return false;
    while (i < bytes && isspace(value[i])) i++;
    return i == bytes;
}

static void* requestHandlerThread(void* param) {
    GLContext* context = param;
    bgraPackEnabled = context->enableBgraPack;
    loadJMethods(&context->jmethods);
    short requestCode = 0;
    unsigned long long lastSwapNanos = 0;
    int lastSwapDrawable = 0;
    PerfRequestThread perfThread = {.thread = pthread_self()};
    pthread_mutex_lock(&g_perfThreadMutex);
    perfThread.next = g_perfThreads;
    g_perfThreads = &perfThread;
    if (glPerfEnabled()) {
        perfThread.cpuValid = readRequestCpu(&perfThread, &perfThread.cpuLast);
    }
    pthread_mutex_unlock(&g_perfThreadMutex);

    while (context->running) {
        int recvPerfOn = glPerfEnabled();
        unsigned long long recvStart = recvPerfOn ? nowNanos() : 0;
        bool received = gl_recv(context->serverRing, &requestCode, &context->inputBuffer, requestCode);
        unsigned long long recvEnd = recvPerfOn ? nowNanos() : 0;
        if (recvPerfOn) {
            __atomic_fetch_add(&g_recvCount, 1, __ATOMIC_RELAXED);
            __atomic_fetch_add(&g_recvNanos, recvEnd - recvStart, __ATOMIC_RELAXED);
        }
        if (!received) break;  /* recv_n 也包含退出/失败的完整收包调用。 */

        int perfOn = glPerfEnabled();
        /* gl ms 仍只含收包之后的请求处理墙钟；recv_ms 单列，不冒充 CPU。 */
        unsigned long long tReq0 = perfOn ? nowNanos() : 0;

        if (isCanDrawImmediate(requestCode)) {
            if (perfOn) {
                unsigned long long f0 = nowNanos();
                GLRenderer_drawImmediate(currentRenderer);
                g_flushNanos += nowNanos() - f0;
                g_flushCount++;
            }
            else GLRenderer_drawImmediate(currentRenderer);
        }

        switch (requestCode) {
            case REQUEST_CODE_SET_CURRENT_RENDER_WINDOW: {
                int windowId = ArrayBuffer_getInt(&context->inputBuffer);
                int contextId = ArrayBuffer_getInt(&context->inputBuffer);
                JMethods* jmethods = &context->jmethods;
                GLXContext* glxContext = (GLXContext*)(*jmethods->env)->CallLongMethod(jmethods->env, jmethods->obj, jmethods->getGLXContextPtr, context->clientFd, contextId);

                if (glxContext && context->glxContext != glxContext) {
                    destroyDisplayBuffer();
                    eglMakeCurrent(eglGetDisplay(EGL_DEFAULT_DISPLAY), EGL_NO_SURFACE, EGL_NO_SURFACE, glxContext->eglContext);
                    context->glxContext = glxContext;
                    currentRenderer = &glxContext->renderer;
                    // Ask the current host GLES context, not the guest renderer string.
                    const char* renderer = (const char*)glGetString(GL_RENDERER);
                    context->safeBgraUploads = renderer && strstr(renderer, "Adreno");
                    GLRenderer_resetFrameCount(currentRenderer);
                }

                setCurrentRenderWindow(context, windowId);
                gl_send(context->clientRing, REQUEST_CODE_SET_CURRENT_RENDER_WINDOW, NULL, 0);
                break;
            }
            case REQUEST_CODE_SWAP_DISPLAY_BUFFERS: {
                int drawableId = ArrayBuffer_getInt(&context->inputBuffer);
                unsigned long long s0 = perfOn ? nowNanos() : 0;
                /* 这是服务端相邻 swap 请求处理起点的间隔，不是实际显示时间戳。
                   定时器节拍、收包、线程调度、GL/显示等待均可能影响它；
                   抖动大也不能排除锁帧，需结合等待/CPU 等证据判断。 */
                if (perfOn && lastSwapNanos && lastSwapDrawable == drawableId) {
                    unsigned long long gap = s0 - lastSwapNanos;
                    unsigned long long ms = gap / 1000000;
                    unsigned int bucket = ms < SWAP_GAP_BUCKETS ? ms : SWAP_GAP_BUCKETS - 1;
                    pthread_mutex_lock(&g_perfThreadMutex);
                    SwapGapStats* stats = &g_swapGaps;
                    stats->sum += gap;
                    if (!stats->count || gap < stats->min) stats->min = gap;
                    if (gap > stats->max) stats->max = gap;
                    stats->count++;
                    stats->over50ms += gap > 50000000;
                    stats->hist[bucket]++;
                    pthread_mutex_unlock(&g_perfThreadMutex);
                }
                lastSwapDrawable = drawableId;
                lastSwapNanos = s0;
                currentRenderer->frameCount++;
                swapDisplayBuffers(context, drawableId);
                gl_send(context->clientRing, REQUEST_CODE_SWAP_DISPLAY_BUFFERS, NULL, 0);
                g_swapTotal++;
                if (perfOn) {
                    g_swapNanos += nowNanos() - s0;
                    g_swapCount++;
                }
                break;
            }
            default: {
                if (requestCode == REQUEST_CODE_GL_DRAW_ARRAYS ||
                    requestCode == REQUEST_CODE_GL_DRAW_ARRAYS_INSTANCED ||
                    (requestCode >= REQUEST_CODE_GL_DRAW_ELEMENTS &&
                     requestCode <= REQUEST_CODE_GL_DRAW_ELEMENTS_INSTANCED_BASE_VERTEX) ||
                    requestCode == REQUEST_CODE_GL_DRAW_RANGE_ELEMENTS ||
                    requestCode == REQUEST_CODE_GL_DRAW_RANGE_ELEMENTS_BASE_VERTEX ||
                    requestCode == REQUEST_CODE_GL_MULTI_DRAW_ELEMENTS_BASE_VERTEX) {
                    currentRenderer->presentation.drewGeometry = true;
                }
                if (requestCode >= REQUEST_CODE_GL_DSA_START && requestCode < REQUEST_CODE_GL_CALL_START) {
                    handleDSARequest(context, requestCode);
                    break;
                }

#if IS_DEBUG_ENABLED(DEBUG_MODE_HANDLE_REQUEST)
                println("handleRequest name=%s size=%d", requestCodeToString(requestCode), context->inputBuffer.size);
#endif

                HandleRequestFunc handleRequestFunc = getHandleRequestFunc(requestCode);
                if (handleRequestFunc) handleRequestFunc(context);
                break;
            }
        }

#if IS_DEBUG_ENABLED(DEBUG_MODE_GL_ERROR)
        GLenum error = glGetError();
        if (error != GL_NO_ERROR) println("gladio: glError %s %x", requestCodeToString(requestCode), error);
#endif
        if (perfOn) {
            unsigned long long dt = nowNanos() - tReq0;
            int slot = requestCode >= 0 && requestCode < GL_STAT_SLOTS ? requestCode : 0;
            g_statCalls[slot]++;
            g_statNanos[slot] += dt;
            g_allCalls++;
            g_allNanos += dt;
        }
    }

    destroyDisplayBuffer();
    destroyDisplayBufAttachment(context);
    if (context->glxContext) {
        eglMakeCurrent(eglGetDisplay(EGL_DEFAULT_DISPLAY), EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        context->glxContext = NULL;
    }
    pthread_mutex_lock(&g_perfThreadMutex);
    if (glPerfEnabled()) {
        g_exitedCpuSamples += sampleRequestCpu(&perfThread, &g_exitedCpuNanos);
    }
    PerfRequestThread** link = &g_perfThreads;
    while (*link && *link != &perfThread) link = &(*link)->next;
    if (*link) *link = perfThread.next;
    pthread_mutex_unlock(&g_perfThreadMutex);
    (*context->jmethods.jvm)->DetachCurrentThread(context->jmethods.jvm);
    return NULL;
}

GLContext* createGLContext(JNIEnv* env, jobject obj, int clientFd, jstring packFlag, bool enableBgraStream) {
    GLContext* context = calloc(1, sizeof(GLContext));
    if (!context) return NULL;
    context->clientFd = clientFd;
    context->enableBgraStream = enableBgraStream;
    context->enableBgraPack = loadBgraPackFlag(env, packFlag);  /* Once per connection. */

    int shmFds[2];
    shmFds[0] = ashmemCreateRegion("gl-server-ring", RingBuffer_getSHMemSize(SERVER_RING_BUFFER_SIZE));
    shmFds[1] = ashmemCreateRegion("gl-client-ring", RingBuffer_getSHMemSize(CLIENT_RING_BUFFER_SIZE));

    context->serverRing = RingBuffer_create(shmFds[0], SERVER_RING_BUFFER_SIZE);
    if (!context->serverRing) goto error;

    context->clientRing = RingBuffer_create(shmFds[1], CLIENT_RING_BUFFER_SIZE);
    if (!context->clientRing) goto error;

    int result = send_fds(clientFd, shmFds, 2, NULL, 0);
    if (result < 0) goto error;

    (*env)->GetJavaVM(env, &context->jmethods.jvm);
    context->jmethods.obj = (*env)->NewGlobalRef(env, obj);

    context->threadPool = ThreadPool_init(THREAD_POOL_NUM_THREADS);
    context->running = true;
    pthread_create(&context->requestHandlerThread, NULL, requestHandlerThread, context);

    CLOSEFD(shmFds[0]);
    CLOSEFD(shmFds[1]);
    return context;

error:
    CLOSEFD(shmFds[0]);
    CLOSEFD(shmFds[1]);
    MEMFREE(context);
    return NULL;
}

void destroyGLContext(JNIEnv* env, GLContext* context) {
    context->running = false;

    if (context->requestHandlerThread) {
        RingBuffer_setStatus(context->serverRing, RING_STATUS_EXIT);
        RingBuffer_setStatus(context->clientRing, RING_STATUS_EXIT);
        pthread_join(context->requestHandlerThread, NULL);

        ThreadPool_destroy(context->threadPool);
        context->threadPool = NULL;

        context->requestHandlerThread = 0;
        RingBuffer_free(context->serverRing);
        RingBuffer_free(context->clientRing);
    }

    if (context->jmethods.obj) {
        (*env)->DeleteGlobalRef(env, context->jmethods.obj);
        context->jmethods.obj = NULL;
    }

    ArrayBuffer_free(&context->inputBuffer);
    ArrayBuffer_free(&context->outputBuffer);

    free(context);
}

GLXContext* createGLXContext(JNIEnv* env, int contextId, GLXContext* sharedContext, jstring hostCachePath) {
    static const EGLint confAttribList[] = {
        EGL_RENDERABLE_TYPE, EGL_OPENGL_ES3_BIT,
        EGL_RED_SIZE, 8,
        EGL_GREEN_SIZE, 8,
        EGL_BLUE_SIZE, 8,
        EGL_ALPHA_SIZE, 8,
        EGL_NONE,
    };
    static const EGLint ctxAttribList[] = {
        EGL_CONTEXT_CLIENT_VERSION, 3,
        EGL_NONE
    };
    EGLBoolean success;

    EGLDisplay eglDisplay = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    if (!eglDisplay) return NULL;

    EGLint major, minor;
    success = eglInitialize(eglDisplay, &major, &minor);
    if (!success) return NULL;

    int numConfigs;
    EGLConfig eglConfig;
    success = eglChooseConfig(eglDisplay, confAttribList, &eglConfig, 1, &numConfigs);
    if (!success || numConfigs != 1) return NULL;

    char* cacheDirectory = hostCacheCopyDirectory(env, hostCachePath);
    if ((*env)->ExceptionCheck(env)) return NULL;
    EGLContext eglContext = eglCreateContext(eglDisplay, eglConfig, sharedContext ? sharedContext->eglContext : globalEGLContext, ctxAttribList);

    GLXContext* context = calloc(1, sizeof(GLXContext));
    if (!context) {
        free(cacheDirectory);
        eglDestroyContext(eglDisplay, eglContext);
        return NULL;
    }
    context->renderer.hostCachePath = cacheDirectory;
    context->eglContext = eglContext;
    context->renderer.contextId = contextId;
    GLVertexArrayObject_setBound(&context->renderer.clientState, 0);
    GLClientState_init(&context->renderer.clientState, sharedContext ? &sharedContext->renderer.clientState : NULL);

    GLX_CONTEXT_LOCK();
    eglMakeCurrent(eglDisplay, EGL_NO_SURFACE, EGL_NO_SURFACE, context->eglContext);
    GLRenderer_initOnEGLContext(&context->renderer);
    eglMakeCurrent(eglDisplay, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    GLX_CONTEXT_UNLOCK();
    return context;
}

void destroyGLXContext(GLXContext* context) {
    GLX_CONTEXT_LOCK();
    GLClientState_destroy(&context->renderer.clientState);
    EGLDisplay eglDisplay = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    eglMakeCurrent(eglDisplay, EGL_NO_SURFACE, EGL_NO_SURFACE, context->eglContext);
    scene_destroy(context->eglContext);
    GLRenderer_destroy(&context->renderer);
    MEMFREE(context->renderer.hostCachePath);
    eglMakeCurrent(eglDisplay, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    GLX_CONTEXT_UNLOCK();
    eglDestroyContext(eglDisplay, context->eglContext);
}

static void internalReadVertexArrayElement(GLContext* context, int arrayIdx, int elementIdx, ArrayBuffer* dstBuffer, float* constValue) {
#define PARSE_VALUESF(glType, divVal) \
    const glType* values = srcValues; \
    for (int i = 0; i < vertexAttrib->size; i++) dstValues[i] = arrayIdx == COLOR_ARRAY_INDEX ? (float)values[i] / divVal : (float)values[i]

    GLClientState* clientState = &currentRenderer->clientState;
    if (!clientState->vao->attribs[arrayIdx].state) {
        if (constValue && dstBuffer->position > 0) {
            if (arrayIdx == NORMAL_ARRAY_INDEX) {
                ArrayBuffer_putBytes(dstBuffer, constValue, 3 * sizeof(float));
            }
            else ArrayBuffer_putBytes(dstBuffer, constValue, 4 * sizeof(float));
        }
        return;
    }

    GLVertexAttrib* vertexAttrib = &clientState->vao->attribs[arrayIdx];

    float* dstValues = NULL;
    if (arrayIdx == NORMAL_ARRAY_INDEX) {
        dstValues = ArrayBuffer_putFloat3(dstBuffer, 0.0f, 0.0f, 1.0f);
    }
    else dstValues = ArrayBuffer_putFloat4(dstBuffer, 0.0f, 0.0f, 0.0f, 1.0f);
    dstBuffer->position++;

    void* srcValues;
    if (vertexAttrib->pointer) {
        srcValues = vertexAttrib->pointer + (elementIdx - clientState->indexStart) * vertexAttrib->stride;
    }
    else srcValues = ArrayBuffer_getBytes(&context->inputBuffer, vertexAttrib->stride);

    switch (vertexAttrib->type) {
        case GL_FLOAT: {
            memcpy(dstValues, srcValues, vertexAttrib->size * sizeof(float));
            break;
        }
        case GL_HALF_FLOAT: {
            const GLhalf* values = srcValues;
            _Float16 value;
            for (int i = 0; i < vertexAttrib->size; i++) {
                memcpy(&value, &values[i], sizeof(value));
                dstValues[i] = (float)value;
            }
            break;
        }
        case GL_BYTE: {
            PARSE_VALUESF(GLbyte, INT8_MAX);
            break;
        }
        case GL_UNSIGNED_BYTE: {
            PARSE_VALUESF(GLubyte, UINT8_MAX);
            break;
        }
        case GL_SHORT: {
            PARSE_VALUESF(GLshort, INT16_MAX);
            break;
        }
        case GL_UNSIGNED_SHORT: {
            PARSE_VALUESF(GLushort, UINT16_MAX);
            break;
        }
        case GL_INT: {
            PARSE_VALUESF(GLint, (double)INT32_MAX);
            break;
        }
        case GL_UNSIGNED_INT: {
            PARSE_VALUESF(GLuint, (double)UINT32_MAX);
            break;
        }
        case GL_DOUBLE: {
            PARSE_VALUESF(GLdouble, 1);
            break;
        }
    }

#undef PARSE_VALUESF
}

void readCommandBuffer(GLContext* context) {
    if (ArrayBuffer_available(&context->inputBuffer) == 0) {
        GLRenderer_endImmediate(currentRenderer);
        return;
    }

    GLenum mode = ArrayBuffer_getInt(&context->inputBuffer);
    int indexStart = ArrayBuffer_getInt(&context->inputBuffer);
    int indexCount = ArrayBuffer_getInt(&context->inputBuffer);
    int bufferSize = ArrayBuffer_getInt(&context->inputBuffer);

    if (bufferSize == 0) return;

    GLClientState* clientState = &currentRenderer->clientState;
    clientState->indexStart = indexStart;
    if (indexCount > 0) {
        for (int i = 0; i < clientState->vao->maxEnabledAttribs; i++) {
            if (clientState->vao->attribs[i].state) {
                clientState->vao->attribs[i].pointer = context->inputBuffer.buffer + context->inputBuffer.position;
                context->inputBuffer.position += indexCount * clientState->vao->attribs[i].stride;
            }
        }
    }
    else ArrayBuffer_rewind(&context->inputBuffer);

    ENSURE_ARRAY_CAPACITY(context->inputBuffer.size + bufferSize, context->inputBuffer.capacity, context->inputBuffer.buffer, 1);
    RingBuffer_read(context->serverRing, context->inputBuffer.buffer + context->inputBuffer.position, bufferSize);
    context->inputBuffer.size += bufferSize;

    GLRenderer_beginImmediate(currentRenderer, mode);
    while (ArrayBuffer_available(&context->inputBuffer) > 0) {
        short requestCode = ArrayBuffer_getShort(&context->inputBuffer);
        HandleRequestFunc handleRequestFunc = getHandleRequestFunc(requestCode);
        if (!handleRequestFunc) break;
        handleRequestFunc(context);
    }
    GLRenderer_endImmediate(currentRenderer);

    for (int i = 0; i < clientState->vao->maxEnabledAttribs; i++) {
        if (clientState->vao->attribs[i].state) clientState->vao->attribs[i].pointer = NULL;
    }
    clientState->indexStart = 0;
}

void readVertexArrayElement(GLContext* context, int arrayIdx, int elementIdx) {
    switch (arrayIdx) {
        case POSITION_ARRAY_INDEX:
            internalReadVertexArrayElement(context, arrayIdx, elementIdx, &currentRenderer->geometry.vertices, NULL);
            break;
        case COLOR_ARRAY_INDEX:
            internalReadVertexArrayElement(context, arrayIdx, elementIdx, &currentRenderer->geometry.colors, currentRenderer->state.color);
            break;
        case NORMAL_ARRAY_INDEX:
            internalReadVertexArrayElement(context, arrayIdx, elementIdx, &currentRenderer->geometry.normals, currentRenderer->state.normal);
            break;
        default:
            if (arrayIdx >= TEXCOORD_ARRAY_INDEX) {
                int index = arrayIdx - TEXCOORD_ARRAY_INDEX;
                internalReadVertexArrayElement(context, arrayIdx, elementIdx, &currentRenderer->geometry.texCoords[index], currentRenderer->state.texCoords[index]);
            }
            break;
    }
}

/* 同一 draw 的 BGRA attributes 引用同一个 buffer object，不能逐属性 orphan。
   仅合并已验证为完全相同的小片 interleaved payload；不改变 first/VertexID。
   不满足条件时，既不消费输入，也不修改原始 payload，完整退回原路径。 */
typedef struct BgraUploadGroup {
    unsigned char scratch[4096];
    int bytes;
    int count;
    int stride;
    size_t destination;
    bool packed;
    bool stream;
    bool solid;
    uint8_t packedOffsets[VERTEX_ATTRIB_COUNT];
} BgraUploadGroup;

/* Scan the validated interleaved BGRA packet in place. For constant fields
 * only the two generic attribute values need channel conversion. */
static bool bindSolidColors(const BgraUploadGroup* group, const unsigned char* raw,
                             GLsizei count, BgraDrawState* draw) {
    GLClientState* state = &currentRenderer->clientState;
    if (!group->stream || state->arbProgram[0] || group->count != 2) return false;
    GLVertexArrayObject* vao = state->vao;
    GLuint* slots = draw->slots;
    const unsigned char* colors[2];
    int n = 0;
    for (int i = 0; i < vao->maxEnabledAttribs; ++i) {
        const GLVertexAttrib* attr = &vao->attribs[i];
        if (attr->state != VERTEX_ATTRIB_ENABLED) continue;
        if (n >= 2 || attr->size != GL_BGRA || i >= MAX_GENERIC_VERTEX_ATTRIBS) return false;
        const unsigned char* color = raw + (uintptr_t)attr->pointer;
        if (!isSolidBgraField(color, group->stride, count)) return false;
        slots[n] = i;
        colors[n++] = color;
    }
    if (n != 2) return false;
    for (int j = 0; j < n; ++j) {
        glGetVertexAttribiv(slots[j], GL_VERTEX_ATTRIB_ARRAY_ENABLED, &draw->enabled[j]);
        glGetVertexAttribfv(slots[j], GL_CURRENT_VERTEX_ATTRIB, draw->saved[j]);
    }
    for (int j = 0; j < n; ++j) {
        const unsigned char* c = colors[j];
        glDisableVertexAttribArray(slots[j]);
        glVertexAttrib4f(slots[j], c[2] / 255.f, c[1] / 255.f, c[0] / 255.f, c[3] / 255.f);
    }
    draw->restore = true;
    return true;
}

static bool prepareBgraUploadGroup(GLContext* context, int drawCount, int first,
                                   BgraUploadGroup* group, BgraDrawState* colors) {
    GLClientState* clientState = &currentRenderer->clientState;
    ArrayBuffer cursor = context->inputBuffer;
    const void* firstPayload = NULL;
    size_t offsets[24];
    int uniqueCount = 0, bgraCount = 0, commonStride = 0, commonBytes = 0;
    unsigned int packChecks = BGRA_PACK_CHECKED;
    /* A bound GLSL program takes precedence over cached ARB objects, as in
       ShaderConverter_updateBoundProgram and the attribute remap below. */
    if (!clientState->program) packChecks |= BGRA_PACK_NO_GLSL;
    if (clientState->vao->sawNonzeroDivisor) packChecks |= BGRA_PACK_DIVISOR;
    if (first < 0 || drawCount <= 0 || !cursor.buffer || cursor.position < 0 ||
        cursor.size < cursor.position || cursor.capacity < cursor.size ||
        clientState->vao->maxEnabledAttribs > VERTEX_ATTRIB_COUNT) return false;

    for (int i = 0; i < clientState->vao->maxEnabledAttribs; i++) {
        GLVertexAttrib* attrib = &clientState->vao->attribs[i];
        bool legacyWithProgram = GLClientState_isLegacyEnabledWithProgram(clientState, i);
        if (attrib->boundArrayBuffer) packChecks |= BGRA_PACK_LEGACY_BUFFER;
        if (attrib->state != VERTEX_ATTRIB_ENABLED && !legacyWithProgram) {
            if (attrib->state == VERTEX_ATTRIB_LEGACY_ENABLED) return false;
            continue;
        }
        if (ArrayBuffer_available(&cursor) < (int)sizeof(int)) return false;
        int bytes;
        memcpy(&bytes, cursor.buffer + cursor.position, sizeof(bytes));
        cursor.position += sizeof(bytes);
        if (bytes < 0 || bytes > ArrayBuffer_available(&cursor)) return false;
        const void* payload = cursor.buffer + cursor.position;
        cursor.position += bytes;
        /* A native VBO attribute is not in this payload and is left alone.
           For inline mixed or legacy streams keep the old grouped layout. */
        if (attrib->size != GL_BGRA) {
            packChecks |= BGRA_PACK_INLINE_MIXED;
            continue;
        }
        if (legacyWithProgram || !attrib->normalized) packChecks |= BGRA_PACK_LEGACY_OR_UNNORMALIZED;

        int stride = attrib->stride > 0 ? attrib->stride : 4;
        size_t offset = (size_t)attrib->pointer;
        if (attrib->type != GL_UNSIGNED_BYTE || attrib->stride < 0 || stride < 4 || stride > 4096 ||
            drawCount > 4096 / stride || bytes != drawCount * stride ||
            offset > (size_t)stride - 4) return false;
        if (!firstPayload) {
            firstPayload = payload;
            commonStride = stride;
            commonBytes = bytes;
        }
        else if (stride != commonStride || bytes != commonBytes ||
                 memcmp(firstPayload, payload, bytes) != 0) return false;
        bgraCount++;
        int field = uniqueCount;
        for (int j = 0; j < uniqueCount; j++) {
            if (offset == offsets[j]) field = j;
            /* 不同字段不得部分重叠，否则一次交换会改变另一个字段的输入。 */
            else if (offset < offsets[j] + 4 && offsets[j] < offset + 4) return false;
        }
        if (field == uniqueCount) {
            if (uniqueCount == 24) return false;
            offsets[uniqueCount++] = offset;
        }
        if (bgraPackEnabled) group->packedOffsets[i] = (uint8_t)(field * 4);
    }
    if (bgraCount < 2 || cursor.position != cursor.size) return false;
    /* GLsizeiptr 是有符号指针宽度；先用 64 位算，避免 32 位 size_t 溢出。 */
    uint64_t destination = (uint64_t)first * (uint64_t)commonStride;
    uint64_t maxBufferSize = ((uint64_t)(size_t)-1) >> 1;
    if (destination > maxBufferSize - (uint64_t)commonBytes) return false;
    int packedStride = uniqueCount * 4;
    if (packedStride >= commonStride) packChecks |= BGRA_PACK_NO_SIZE_GAIN;
    if (bgraPackEnabled && glPerfEnabled()) {
        __atomic_fetch_or(&g_bgraPackChecks, packChecks, __ATOMIC_RELAXED);
    }
    group->packed = bgraPackEnabled && packChecks == BGRA_PACK_CHECKED;
    /* WineD3D appends to a 512 KiB interleaved VBO. Only use the private
       stream when every inline attribute is a normalized, per-vertex BGRA
       field. In particular, never unsynchronize indexed or instanced draws. */
    group->stream = context->enableBgraStream && !group->packed && packChecks == BGRA_PACK_CHECKED &&
                    commonStride == 32 && destination + commonBytes <= BGRA_STREAM_SIZE;
    group->count = bgraCount;
    group->stride = commonStride;
    group->solid = context->safeBgraUploads && bindSolidColors(group, firstPayload, drawCount, colors);
    if (group->solid) return true;
    if (group->packed) {
        const unsigned char* source = firstPayload;
        for (int vertex = 0; vertex < drawCount; vertex++) {
            for (int field = 0; field < uniqueCount; field++) {
                const unsigned char* src = source + (size_t)vertex * commonStride + offsets[field];
                unsigned char* dst = group->scratch + (size_t)vertex * packedStride + field * 4;
                dst[0] = src[2];
                dst[1] = src[1];
                dst[2] = src[0];
                dst[3] = src[3];
            }
        }
        /* Smaller than the original range already validated above. Keep GL's
           original first: only the private color buffer's record size changes. */
        group->bytes = drawCount * packedStride;
        group->stride = packedStride;
        group->destination = (size_t)((uint64_t)first * (uint64_t)packedStride);
    }
    else {
        memcpy(group->scratch, firstPayload, commonBytes);
        for (int field = 0; field < uniqueCount; field++) {
            for (int vertex = 0; vertex < drawCount; vertex++) {
                size_t p = (size_t)vertex * commonStride + offsets[field];
                unsigned char red = group->scratch[p];
                group->scratch[p] = group->scratch[p + 2];
                group->scratch[p + 2] = red;
            }
        }
        group->bytes = commonBytes;
        group->stride = commonStride;
        group->destination = (size_t)destination;
    }
    return true;
}

void restoreBgraColors(const BgraDrawState* draw) {
    for (int j = 0; j < 2; ++j) {
        glVertexAttrib4fv(draw->slots[j], draw->saved[j]);
        if (draw->enabled[j]) glEnableVertexAttribArray(draw->slots[j]);
    }
}

bool readUnboundVertexArrays(GLContext* context, GLenum drawMode, int drawCount, void** outIndices, GLenum indexType, int trimFirst, BgraDrawState* colors) {
    if (indexType != GL_NONE) {
        if (GLBuffer_getBound(GL_ELEMENT_ARRAY_BUFFER)) {
            *outIndices = (void*)(uint64_t)ArrayBuffer_getInt(&context->inputBuffer);
        }
        else *outIndices = ArrayBuffer_getBytes(&context->inputBuffer, drawCount * sizeofGLType(indexType));
    }

    if (ArrayBuffer_available(&context->inputBuffer) == 0) return false;
    bool meshCreated = false;
    BgraUploadGroup group;
    int groupPerfOn = colors && indexType == GL_NONE && glPerfEnabled();
    unsigned long long groupStart = groupPerfOn ? glPerfNow() : 0;
    bool grouped = colors && indexType == GL_NONE &&
                   prepareBgraUploadGroup(context, drawCount, trimFirst, &group, colors);
    if (grouped && groupPerfOn) glPerfSub(3, glPerfNow() - groupStart);
    if (grouped && group.solid) {
        // The group parser verified all inline attributes and the exact packet end.
        context->inputBuffer.position = context->inputBuffer.size;
        return false;
    }
    bool groupUploaded = false;
    int remaining = grouped ? group.count : 0;

    GLClientState* clientState = &currentRenderer->clientState;
    for (int i = 0, j; i < clientState->vao->maxEnabledAttribs; i++) {
        bool legacyEnabledWithProgram = GLClientState_isLegacyEnabledWithProgram(clientState, i);
        if (clientState->vao->attribs[i].state == VERTEX_ATTRIB_ENABLED || legacyEnabledWithProgram) {
            GLVertexAttrib* vertexAttrib = &clientState->vao->attribs[i];
            int size = MIN(4, vertexAttrib->size);
            GLsizei nativeStride = vertexAttrib->stride;

            int byteCount = ArrayBuffer_getInt(&context->inputBuffer);
            void* pointer = ArrayBuffer_getBytes(&context->inputBuffer, byteCount);

            GLBuffer* oldArrayBuffer = NULL;
            bool groupedBgra = grouped && vertexAttrib->size == GL_BGRA;
            if (groupedBgra) {
                oldArrayBuffer = clientState->vao->buffer[indexOfGLTarget(GL_ARRAY_BUFFER)];
                if (clientState->vao->bgraBuffer == 0) glGenBuffers(1, &clientState->vao->bgraBuffer);
                if (!groupUploaded || !group.stream) glBindBuffer(GL_ARRAY_BUFFER, clientState->vao->bgraBuffer);
                if (!groupUploaded) {
                    int pe = glPerfEnabled();
                    unsigned long long ts0 = pe ? glPerfNow() : 0;
                    /* 只统计：与上一次上传的内容/落点完全相同吗？ */
                    if (pe) {
                        g_bgraRepTotal++;
                        if (g_bgraRepValid && g_bgraRepBytes == (size_t)group.bytes &&
                            g_bgraRepDest == group.destination && g_bgraRepStride == group.stride &&
                            memcmp(g_bgraRepPayload, group.scratch, (size_t)group.bytes) == 0) {
                            g_bgraRepHit++;
                        }
                        if ((size_t)group.bytes <= sizeof(g_bgraRepPayload)) {
                            memcpy(g_bgraRepPayload, group.scratch, (size_t)group.bytes);
                            g_bgraRepBytes = (size_t)group.bytes;
                            g_bgraRepDest = group.destination;
                            g_bgraRepStride = group.stride;
                            g_bgraRepValid = 1;
                        }
                        else g_bgraRepValid = 0;
                    }
                    unsigned long long orphanStart = pe ? glPerfNow() : 0;
                    size_t bufSize = reserveBgra(&clientState->vao->bgraEnd, group.stream,
                            group.destination, group.bytes);
                    unsigned long long ts1 = pe ? glPerfNow() : 0;
                    writeBgra(&clientState->vao->bgraEnd, group.stream, group.destination,
                              group.bytes, group.scratch, context->safeBgraUploads);
                    if (pe && bufSize) {
                        g_vaAllocSum += bufSize;
                        g_vaAllocN++;
                        if (bufSize > g_vaAllocMax) g_vaAllocMax = bufSize;
                        __atomic_fetch_add(&g_bgraOrphanN, 1, __ATOMIC_RELAXED);
                        __atomic_fetch_add(&g_bgraOrphanBytes, bufSize, __ATOMIC_RELAXED);
                        __atomic_fetch_add(&g_bgraOrphanNanos, ts1 - orphanStart, __ATOMIC_RELAXED);
                        if (group.packed) __atomic_fetch_add(&g_bgraPackedN, 1, __ATOMIC_RELAXED);
                    }
                    if (pe) {
                        glPerfSub(3, ts1 - ts0);
                        glPerfSub(4, glPerfNow() - ts1);
                        glPerfCount(2, 1);                /* BGRA group_n */
                        glPerfCount(3, group.count - 1);  /* save_orphan */
                        glPerfCount(7, group.bytes);
                        if ((unsigned long long)trimFirst > g_vaFirstMax) g_vaFirstMax = trimFirst;
                    }
                    groupUploaded = true;
                }
                pointer = vertexAttrib->pointer;
                if (group.packed) {
                    pointer = (void*)(uintptr_t)group.packedOffsets[i];
                    nativeStride = group.stride;
                }
            }
            else if (vertexAttrib->size == GL_BGRA) {
                clientState->vao->bgraEnd = 0;
                int pe = glPerfEnabled();
                unsigned long long ts0 = pe ? glPerfNow() : 0;
                uint64_t off = (uint64_t)vertexAttrib->pointer;
                int stride = vertexAttrib->stride > 0 ? vertexAttrib->stride : 4;

                /* 只搬这次 draw 真正用到的顶点区间。
                   实测（docs/07）：PvZ 每次 draw 只画 4 个顶点，客户端却把整块
                   顶点数组（最大 512 KB，平均 ~271 KB）一起送过来，97% 以上是白搬。
                   trimFirst >= 0 时我们知道起止顶点，可以只交换/上传 [off + first*stride,
                   off + (first+count)*stride)。地址语义不变：缓冲区仍是 byteCount 大小，
                   指针仍是 off，因此不影响 first 与其它属性的寻址。 */
                size_t sliceOff = 0, sliceLen = 0, destOff = 0;
                size_t want = (size_t)drawCount * (size_t)stride;
                /* 新格式（客户端已改）：只发 [first, first+count)，byteCount 恰好等于 count*stride。
                   注意：位置等属性可能来自客户端自己的 VBO，顶点索引 first 不能改，
                   所以把小片数据放回它在原数组里的位置（first*stride + off），
                   属性指针也同步加上 first*stride。 */
                bool sliceFormat = (trimFirst > 0) && ((size_t)byteCount == want);
                if (sliceFormat) {
                    if ((size_t)off < (size_t)byteCount) {
                        sliceOff = (size_t)off;
                        sliceLen = (size_t)byteCount - (size_t)off;
                        if (sliceLen > want) sliceLen = want;
                        destOff = (size_t)off + (size_t)trimFirst * (size_t)stride;
                    }
                }
                else if (trimFirst >= 0 && drawCount > 0 && off <= (uint64_t)byteCount) {
                    size_t start = (size_t)off + (size_t)trimFirst * (size_t)stride;
                    size_t end = start + want;
                    if (end > (size_t)byteCount) end = (size_t)byteCount;
                    if (start < end) { sliceOff = start; sliceLen = end - start; }
                }

                oldArrayBuffer = clientState->vao->buffer[indexOfGLTarget(GL_ARRAY_BUFFER)];
                if (clientState->vao->bgraBuffer == 0) glGenBuffers(1, &clientState->vao->bgraBuffer);
                glBindBuffer(GL_ARRAY_BUFFER, clientState->vao->bgraBuffer);

                if (sliceFormat && sliceLen > 0) {
                    /* 小片放回原数组位置：每次 orphan（glBufferData 新存储 + 只写这一小段）。
                       试过「大环形缓冲 + 轮转 SubData」想省掉 per-draw 分配，
                       实测更慢：SubData 写进 GPU 正在读的存储会逐次同步，
                       attr 从 ~10 ms/s 涨到 ~250 ms/s，帧率 120→27，所以退回 orphan。
                       orphan 每次只分配 destOff+sliceLen，虽然带一段空前缀，但 Mali
                       可以直接给新存储，不需要等待。 */
                    size_t bufSize = destOff + sliceLen;
                    glBufferData(GL_ARRAY_BUFFER, bufSize, NULL, GL_STREAM_DRAW);
                    if (pe) {
                        g_vaAllocSum += bufSize;
                        g_vaAllocN++;
                        if (bufSize > g_vaAllocMax) g_vaAllocMax = bufSize;
                        if ((unsigned long long)trimFirst > g_vaFirstMax) g_vaFirstMax = trimFirst;
                    }
                    swapPixelsRedBlue(pointer + sliceOff, stride, sliceLen);
                    unsigned long long ts1 = pe ? glPerfNow() : 0;
                    glBufferSubData(GL_ARRAY_BUFFER, destOff, sliceLen, pointer + sliceOff);
                    if (pe) {
                        glPerfSub(3, ts1 - ts0);
                        glPerfSub(4, glPerfNow() - ts1);
                        glPerfCount(7, sliceLen);
                    }
                }
                else if (sliceLen > 0 && sliceLen < (size_t)byteCount) {
                    /* 注意：这里必须每次 orphan（glBufferData 新存储 + 只写用到的小片），
                       不能复用同一块缓冲做 SubData —— 实测复用会让 Mali 在每次
                       SubData 上等上一批 draw 读完，单次 0.86 ms，比全量上传慢两个数量级。 */
                    glBufferData(GL_ARRAY_BUFFER, byteCount, NULL, GL_STREAM_DRAW);
                    swapPixelsRedBlue(pointer + sliceOff, stride, sliceLen);
                    unsigned long long ts1 = pe ? glPerfNow() : 0;
                    glBufferSubData(GL_ARRAY_BUFFER, sliceOff, sliceLen, pointer + sliceOff);
                    if (pe) {
                        glPerfSub(3, ts1 - ts0);
                        glPerfSub(4, glPerfNow() - ts1);
                        glPerfCount(7, sliceLen);
                    }
                }
                else {
                    uint64_t swapStart = off <= (uint64_t)byteCount ? off : 0;
                    swapPixelsRedBlue(pointer + swapStart, stride, byteCount - swapStart);
                    unsigned long long ts1 = pe ? glPerfNow() : 0;
                    glBufferData(GL_ARRAY_BUFFER, byteCount, pointer, GL_DYNAMIC_DRAW);
                    if (pe) {
                        glPerfSub(3, ts1 - ts0);
                        glPerfSub(4, glPerfNow() - ts1);
                        glPerfCount(7, byteCount);
                    }
                }

                pointer = vertexAttrib->pointer;
            }

            if (glPerfEnabled()) {
                int slot = i < 24 ? i : 23;
                g_attrDraws[slot]++;
                g_attrBytes[slot] += (unsigned long long)byteCount;
                if ((unsigned long long)byteCount > g_attrMax[slot]) g_attrMax[slot] = byteCount;
                if (vertexAttrib->pointer != NULL) g_attrVbo[slot]++;
                else g_attrInline[slot]++;
                if (vertexAttrib->size == GL_BGRA) {
                    unsigned long long off = (unsigned long long)vertexAttrib->pointer;
                    g_bgraOffSum[slot] += off;
                    if (off > g_bgraOffMax[slot]) g_bgraOffMax[slot] = off;
                    g_bgraLastStride[slot] = (unsigned long long)vertexAttrib->stride;
                    g_bgraLastType[slot] = (unsigned long long)vertexAttrib->type;
                    g_bgraLastSize[slot] = (unsigned long long)vertexAttrib->size;
                    g_bgraLastCount = drawCount;
                }
            }

            int location = i;
            if (legacyEnabledWithProgram || clientState->arbProgram[0]) {
                if (clientState->program) {
                    location = clientState->program->location.attributes[i];
                }
                else location = clientState->arbProgram[0]->material->location.attributes[i];
                GLRenderer_enableVertexAttribute(currentRenderer, location);
            }

            glVertexAttribPointer(location, size, vertexAttrib->type, vertexAttrib->normalized, nativeStride, pointer);
            if (groupedBgra && group.stream && --remaining > 0) continue;
            if (oldArrayBuffer || groupedBgra) {
                glBindBuffer(GL_ARRAY_BUFFER, oldArrayBuffer ? oldArrayBuffer->id : 0);
            }
        }
        else if (clientState->vao->attribs[i].state == VERTEX_ATTRIB_LEGACY_ENABLED) {
            if (!meshCreated) {
                GLRenderer_beginImmediate(currentRenderer, drawMode);
                meshCreated = true;
                if (glPerfEnabled()) glPerfCount(6, 1);
            }

            for (j = 0; j < drawCount; j++) {
                readVertexArrayElement(context, i, -1);
                if (i == POSITION_ARRAY_INDEX) {
                    GLRenderer_addArrayElement(currentRenderer, currentRenderer->geometry.vertices.position-1);
                }
            }
        }
    }
    if (meshCreated) GLRenderer_endImmediate(currentRenderer);
    return meshCreated;
}

const char* getGLExtensions(int* outNumExtensions) {
    static int numExtensions = 0;
    static const char* extensionNames = "GL_PVZHE_async_flush GL_EXT_abgr GL_ARB_shadow GL_ARB_window_pos GL_EXT_packed_pixels GL_ARB_vertex_buffer_object GL_ARB_vertex_array_object GL_ARB_texture_border_clamp GL_ARB_texture_env_add GL_EXT_texture_env_add GL_EXT_draw_range_elements GL_EXT_bgra GL_ARB_texture_compression GL_EXT_texture_compression_s3tc GL_EXT_texture_compression_dxt1 GL_EXT_texture_compression_dxt3 GL_EXT_texture_compression_dxt5 GL_ARB_point_parameters GL_EXT_point_parameters GL_EXT_texture_edge_clamp GL_EXT_multi_draw_arrays GL_ARB_multisample GL_EXT_polygon_offset GL_ARB_draw_elements_base_vertex GL_ARB_texture_rectangle GL_EXT_vertex_array GL_ARB_vertex_array_bgra GL_ARB_texture_non_power_of_two GL_EXT_blend_color GL_EXT_blend_minmax GL_EXT_blend_equation_separate GL_EXT_blend_func_separate GL_EXT_blend_subtract GL_EXT_texture_filter_anisotropic GL_ARB_texture_mirrored_repeat GL_ARB_point_sprite GL_ARB_texture_cube_map GL_EXT_texture_cube_map GL_EXT_texture_rg GL_ARB_texture_rg GL_EXT_texture_float GL_ARB_texture_float GL_EXT_texture_half_float GL_EXT_color_buffer_float GL_EXT_color_buffer_half_float GL_EXT_depth_texture GL_ARB_depth_texture GL_ARB_depth_clamp GL_ARB_ES2_compatibility GL_ARB_fragment_shader GL_ARB_vertex_shader GL_ARB_shading_language_100 GL_ARB_draw_instanced GL_EXT_draw_instanced GL_ARB_instanced_arrays GL_EXT_instanced_arrays GL_ARB_framebuffer_object GL_EXT_framebuffer_object GL_EXT_packed_depth_stencil GL_EXT_framebuffer_blit GL_ARB_draw_buffers GL_ARB_internalformat_query GL_ARB_internalformat_query2 GL_ARB_map_buffer_range GL_ARB_draw_buffers_blend GL_ARB_multitexture GL_ARB_texture_env_combine GL_EXT_texture_env_combine GL_ARB_texture_env_dot3 GL_EXT_texture_env_dot3 GL_ARB_shader_objects GL_ARB_vertex_program GL_ARB_fragment_program GL_ARB_buffer_storage GL_EXT_buffer_storage GL_ARB_sync GL_ARB_sampler_objects GL_ARB_texture_multisample GL_ARB_color_buffer_float GL_ARB_occlusion_query GL_ARB_occlusion_query2 GL_EXT_direct_state_access GL_ARB_uniform_buffer_object GL_ARB_timer_query GL_EXT_timer_query GL_ARB_texture_swizzle GL_ARB_copy_buffer GL_ARB_depth_buffer_float GL_ARB_sample_shading GL_ARB_tessellation_shader GL_ARB_derivative_control GL_ARB_compute_shader GL_EXT_gpu_program_parameters";

    if (numExtensions == 0) {
        char* ptr = (char*)extensionNames;
        while ((ptr = strchr(ptr, ' '))) {
            while (*ptr == ' ') ptr++;
            numExtensions++;
        }
    }

    if (outNumExtensions) *outNumExtensions = numExtensions;
    return extensionNames;
}

/* ---- 性能采样 JNI ----------------------------------------------------- */

JNIEXPORT void JNICALL
Java_com_winlator_xserver_extensions_GLXExtension_glPerfEnable(JNIEnv* env, jobject obj, jboolean enable) {
    pthread_mutex_lock(&g_perfThreadMutex);
    int enabled = enable ? 1 : 0;
    if (enabled != glPerfEnabled()) {
        /* 启用时建基线，关闭后不读 CPU clock；不把关闭期间 CPU 算进下次周期。 */
        for (PerfRequestThread* thread = g_perfThreads; thread; thread = thread->next) {
            thread->cpuValid = enabled ? readRequestCpu(thread, &thread->cpuLast) : 0;
        }
        g_exitedCpuNanos = 0;
        g_exitedCpuSamples = 0;
        __atomic_store_n(&g_perfEnabled, enabled, __ATOMIC_RELAXED);
    }
    pthread_mutex_unlock(&g_perfThreadMutex);
}

JNIEXPORT jlong JNICALL
Java_com_winlator_xserver_extensions_GLXExtension_glSwapCount(JNIEnv* env, jobject obj) {
    return (jlong)g_swapTotal;
}

JNIEXPORT jint JNICALL
Java_com_winlator_xserver_extensions_GLXExtension_glDepthTargetCount(JNIEnv* env, jobject obj) {
    return (jint)glLiveDepthAttachments();
}

JNIEXPORT jstring JNICALL
Java_com_winlator_xserver_extensions_GLXExtension_glPerfDump(JNIEnv* env, jobject obj) {
    char buf[8192];
    int n = 0;

    unsigned long long recvCount = __atomic_exchange_n(&g_recvCount, 0, __ATOMIC_RELAXED);
    unsigned long long recvNanos = __atomic_exchange_n(&g_recvNanos, 0, __ATOMIC_RELAXED);
    unsigned long long cpuNanos = 0;
    unsigned int cpuSamples = 0;
    pthread_mutex_lock(&g_perfThreadMutex);
    SwapGapStats gaps = g_swapGaps;
    memset(&g_swapGaps, 0, sizeof(g_swapGaps));
    if (glPerfEnabled()) {
        cpuNanos = g_exitedCpuNanos;
        cpuSamples = g_exitedCpuSamples;
        g_exitedCpuNanos = 0;
        g_exitedCpuSamples = 0;
        for (PerfRequestThread* thread = g_perfThreads; thread; thread = thread->next) {
            cpuSamples += sampleRequestCpu(thread, &cpuNanos);
        }
    }
    pthread_mutex_unlock(&g_perfThreadMutex);

    /* 以下原有 GL/draw/gap 计数仍由请求线程写、JNI dump 直接读清零，非同步快照，
       存在数据竞争/丢计（32 位还可能撕裂）。本次仅保证新增 recv/CPU 统计的同步，
       不为改造旧指标而把锁/原子扩展到所有 draw 热路径。 */
    double allMs = (double)g_allNanos / 1e6;
    double swapMs = (double)g_swapNanos / 1e6;
    double flushMs = (double)g_flushNanos / 1e6;
    n += snprintf(buf + n, sizeof(buf) - n,
                  "gl calls=%llu ms=%.1f | recv_n=%llu recv_ms=%.1f(wall incl idle) | req_cpu_ms=%.1f req_cpu_n=%u | swap n=%llu ms=%.1f | flush n=%llu ms=%.1f | top:",
                  g_allCalls, allMs, recvCount, (double)recvNanos / 1e6,
                  cpuSamples ? (double)cpuNanos / 1e6 : -1.0, cpuSamples,
                  g_swapCount, swapMs, g_flushCount, flushMs);

    unsigned long long work[GL_STAT_SLOTS];
    memcpy(work, g_statNanos, sizeof(work));
    for (int k = 0; k < 12 && n < (int)sizeof(buf) - 64; k++) {
        int best = -1;
        for (int i = 1; i < GL_STAT_SLOTS; i++) {
            if (g_statCalls[i] == 0) continue;
            if (best < 0 || work[i] > work[best]) best = i;
        }
        if (best < 0 || work[best] == 0) break;
        n += snprintf(buf + n, sizeof(buf) - n, " %s n=%llu ms=%.2f",
                      statName(best), g_statCalls[best], (double)work[best] / 1e6);
        work[best] = 0;
    }

    memset(g_statCalls, 0, sizeof(g_statCalls));
    memset(g_statNanos, 0, sizeof(g_statNanos));
    g_swapCount = 0; g_swapNanos = 0;
    g_allCalls = 0; g_allNanos = 0;
    g_flushCount = 0; g_flushNanos = 0;

    n += snprintf(buf + n, sizeof(buf) - n, " | bgra_group_n=%llu save_orphan=%llu",
                  g_subCount[2], g_subCount[3]);
    unsigned long long orphanN = __atomic_exchange_n(&g_bgraOrphanN, 0, __ATOMIC_RELAXED);
    unsigned long long orphanBytes = __atomic_exchange_n(&g_bgraOrphanBytes, 0, __ATOMIC_RELAXED);
    unsigned long long orphanNanos = __atomic_exchange_n(&g_bgraOrphanNanos, 0, __ATOMIC_RELAXED);
    unsigned long long packedN = __atomic_exchange_n(&g_bgraPackedN, 0, __ATOMIC_RELAXED);
    n += snprintf(buf + n, sizeof(buf) - n,
                  " | bgra_pack_n=%llu bgra_orphan_n=%llu bgra_orphan_ms=%.2f bgra_orphan_req_kb=%.1f bgra_pack_mask=%02x",
                  packedN, orphanN, orphanNanos / 1e6, orphanBytes / 1024.0,
                  __atomic_exchange_n(&g_bgraPackChecks, 0, __ATOMIC_RELAXED));
    n += snprintf(buf + n, sizeof(buf) - n, " | async_flush_n=%llu async_flush_kb=%.1f",
                  g_subCount[GLCOUNT_ASYNC_FLUSH], g_subCount[GLCOUNT_ASYNC_BYTES] / 1024.0);
    /* 不改变状态的重复绑定：与 glBindBuffer / glBindTexture 的 n 对比即可得出跳过率 */
    n += snprintf(buf + n, sizeof(buf) - n, " | noopbind buf=%llu tex=%llu",
                  g_subCount[GLCOUNT_REDUNDANT_BINDBUF], g_subCount[GLCOUNT_REDUNDANT_BINDTEX]);
    n += snprintf(buf + n, sizeof(buf) - n, " | bgra_rep %llu/%llu",
                  g_bgraRepHit, g_bgraRepTotal);
    g_bgraRepHit = 0; g_bgraRepTotal = 0;
    n += snprintf(buf + n, sizeof(buf) - n,
                  " || draw: shader=%.1f attr=%.1f gl=%.1f verts=%llu imm=%llu | bgra swap=%.1f(n=%llu) upload=%.1f up_kb=%.0f |",
                  (double)g_subNanos[GLPROF_SHADER] / 1e6,
                  (double)g_subNanos[GLPROF_ATTRS] / 1e6,
                  (double)g_subNanos[GLPROF_GLDRAW] / 1e6,
                  g_subCount[5], g_subCount[6],
                  (double)g_subNanos[3] / 1e6, g_subCount[3],
                  (double)g_subNanos[4] / 1e6, g_subCount[7] / 1024.0);
    for (int i = 0; i < 24 && n < (int)sizeof(buf) - 128; i++) {
        if (g_attrDraws[i] == 0) continue;
        n += snprintf(buf + n, sizeof(buf) - n,
                      " a%d[d=%llu kb=%.0f max=%lluk vbo=%llu in=%llu]",
                      i, g_attrDraws[i], g_attrBytes[i] / 1024.0, g_attrMax[i] / 1024,
                      g_attrVbo[i], g_attrInline[i]);
        if (g_bgraOffMax[i] > 0) {
            n += snprintf(buf + n, sizeof(buf) - n,
                          "(bgra off=%.0f max=%llu str=%llu ty=%llu sz=%llu dc=%llu)",
                          (double)g_bgraOffSum[i] / g_attrDraws[i], g_bgraOffMax[i],
                          g_bgraLastStride[i], g_bgraLastType[i], g_bgraLastSize[i], g_bgraLastCount);
        }
    }
    if (g_vaAllocN > 0) {
        n += snprintf(buf + n, sizeof(buf) - n,
                      " | vabuf n=%llu avg=%.0fk max=%lluk first=%llu",
                      g_vaAllocN, (double)g_vaAllocSum / g_vaAllocN / 1024.0,
                      g_vaAllocMax / 1024, g_vaFirstMax);
    }
    g_vaAllocSum = 0; g_vaAllocMax = 0; g_vaFirstMax = 0; g_vaAllocN = 0;
    if (gaps.count && n >= 0 && (size_t)n < sizeof(buf)) {
        n += snprintf(buf + n, sizeof(buf) - n,
                      " | gap n=%llu avg=%.1fms min=%.1fms max=%.1fms gt50=%llu hist_ms=",
                      gaps.count, (double)gaps.sum / gaps.count / 1e6,
                      (double)gaps.min / 1e6, (double)gaps.max / 1e6, gaps.over50ms);
        const char* sep = "";
        for (unsigned int ms = 0; ms < SWAP_GAP_BUCKETS && n >= 0 && (size_t)n < sizeof(buf); ms++) {
            if (!gaps.hist[ms]) continue;
            n += snprintf(buf + n, sizeof(buf) - n, "%s%u:%u", sep, ms, gaps.hist[ms]);
            sep = ",";
        }
    }
    memset(g_subNanos, 0, sizeof(g_subNanos));
    memset(g_subCount, 0, sizeof(g_subCount));
    memset(g_attrDraws, 0, sizeof(g_attrDraws));
    memset(g_attrBytes, 0, sizeof(g_attrBytes));
    memset(g_attrMax, 0, sizeof(g_attrMax));
    memset(g_attrVbo, 0, sizeof(g_attrVbo));
    memset(g_attrInline, 0, sizeof(g_attrInline));
    memset(g_bgraOffSum, 0, sizeof(g_bgraOffSum));
    memset(g_bgraOffMax, 0, sizeof(g_bgraOffMax));

    return (*env)->NewStringUTF(env, buf);
}
