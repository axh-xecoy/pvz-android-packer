#ifndef GLADIO_GL_CONTEXT_H
#define GLADIO_GL_CONTEXT_H

#include "gladio.h"
#include "gl_renderer.h"
#include "gl_texture.h"

typedef struct GLXContext {
    EGLContext eglContext;
    GLRenderer renderer;
} GLXContext;

typedef struct GLContext {
    GLXContext* glxContext;
    int clientFd;
    RingBuffer* clientRing;
    RingBuffer* serverRing;
    JMethods jmethods;

    pthread_t requestHandlerThread;
    bool running;
    bool enableBgraPack;
    bool enableBgraStream;
    bool safeBgraUploads;
    ArrayBuffer inputBuffer;
    ArrayBuffer outputBuffer;

    ThreadPool* threadPool;

    struct {
        GLuint renderbuffer;
        GLuint texture;
    } displayBufAttachment;

    GLuint savedDSATarget;
    GLuint savedDSAId;
} GLContext;

extern GLContext* createGLContext(JNIEnv* env, jobject obj, int clientFd, jstring packFlag, bool enableBgraStream);
extern void destroyGLContext(JNIEnv* env, GLContext* context);
extern GLXContext* createGLXContext(JNIEnv* env, int contextId, GLXContext* sharedContext, jstring hostCachePath);
extern void destroyGLXContext(GLXContext* glxContext);
extern void readCommandBuffer(GLContext* context);
extern void readVertexArrayElement(GLContext* context, int arrayIdx, int elementIdx);
/* Only non-indexed, non-instanced DrawArrays may group inline colors. */
typedef struct BgraDrawState {
    bool restore;
    GLuint slots[2];
    GLfloat saved[2][4];
    GLint enabled[2];
} BgraDrawState;
extern bool readUnboundVertexArrays(GLContext* context, GLenum drawMode, int drawCount, void** outIndices, GLenum indexType, int trimFirst, BgraDrawState* colors);
extern void restoreBgraColors(const BgraDrawState* colors);
extern const char* getGLExtensions(int* numExtensions);

/* 性能采样：把一次 draw 拆成「着色器更新 / 顶点数组搬运 / 真正 glDraw」三段计时 */
#define GLPROF_SHADER 0
#define GLPROF_ATTRS  1
#define GLPROF_GLDRAW 2
/* Separate count array slots, not glPerfSub timing indices. */
#define GLCOUNT_ASYNC_FLUSH 0
#define GLCOUNT_ASYNC_BYTES 1
#define GLCOUNT_REDUNDANT_BINDBUF 4
#define GLCOUNT_REDUNDANT_BINDTEX 5
extern int glPerfEnabled(void);
extern unsigned long long glPerfNow(void);
extern void glPerfSub(int idx, unsigned long long nanos);
extern void glPerfCount(int idx, unsigned long long n);
/* 3D 渲染目标（带深度附件）出现次数：判断 3D 加速是否真的在用 */
extern void glNoteDepthTarget(void);

extern pthread_mutex_t glx_context_mutex;

#define GLX_CONTEXT_LOCK() pthread_mutex_lock(&glx_context_mutex)
#define GLX_CONTEXT_UNLOCK() pthread_mutex_unlock(&glx_context_mutex)

#endif
