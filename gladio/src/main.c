#include <sys/socket.h>
#include <sys/un.h>
#include <errno.h>
#include <sys/mman.h>
#include <stdatomic.h>

#include "gladio.h"
#include "gl_context.h"

int serverFd = -1;
ArrayBuffer outputBuffer = {0};
ArrayBuffer inputBuffer = {0};
SparseArray glxContexts = {0};
thread_local GLContext* currentGLContext = NULL;

static SparseArray cachedStrings = {0};

/* Process-wide invalidation covers attachment objects shared across contexts.
   Saturate instead of wrapping: UINT32_MAX permanently disables cache hits. */
static atomic_int framebufferCacheEnabled = ATOMIC_VAR_INIT(-1);
static atomic_uint framebufferCacheEpoch = ATOMIC_VAR_INIT(1);

bool gladioFramebufferCacheEnabled(void) {
    int enabled = atomic_load_explicit(&framebufferCacheEnabled, memory_order_relaxed);
    if (enabled < 0) {
        const char* value = getenv("PVZHE_CACHE_FBO_STATUS");
        enabled = value && strcmp(value, "1") == 0;
        atomic_store_explicit(&framebufferCacheEnabled, enabled, memory_order_relaxed);
    }
    return enabled != 0;
}

uint32_t gladioFramebufferCacheEpoch(void) {
    return atomic_load_explicit(&framebufferCacheEpoch, memory_order_acquire);
}

void gladioObserveFramebufferRequest(short requestCode) {
    if (!gladioFramebufferCacheEnabled()) return;

    /* Closed whitelist only: unknown/new opcodes invalidate. In particular,
       framebuffer bind/attachment/delete, all texture allocation/parameters,
       renderbuffer storage, draw/read-buffer selection, DSA, set-current and
       swap are deliberately NOT listed. GL_END may contain a command stream. */
    if ((requestCode >= REQUEST_CODE_GL_UNIFORM1F && requestCode <= REQUEST_CODE_GL_UNIFORM_MATRIX4X3FV) ||
        (requestCode >= REQUEST_CODE_GL_VERTEX_ATTRIB1F && requestCode <= REQUEST_CODE_GL_VERTEX_ATTRIB_POINTER)) return;
    switch (requestCode) {
        case REQUEST_CODE_GL_CHECK_FRAMEBUFFER_STATUS:
        case REQUEST_CODE_GL_ACTIVE_TEXTURE:
        case REQUEST_CODE_GL_CLIENT_ACTIVE_TEXTURE:
        case REQUEST_CODE_GL_BIND_BUFFER:
        case REQUEST_CODE_GL_BIND_BUFFER_BASE:
        case REQUEST_CODE_GL_BIND_BUFFER_RANGE:
        case REQUEST_CODE_GL_BIND_TEXTURE:
        case REQUEST_CODE_GL_BIND_SAMPLER:
        case REQUEST_CODE_GL_BIND_VERTEX_ARRAY:
        case REQUEST_CODE_GL_USE_PROGRAM:
        case REQUEST_CODE_GL_FLUSH_MAPPED_BUFFER_RANGE:
        case REQUEST_CODE_GL_FLUSH:
        case REQUEST_CODE_GL_FINISH:
        case REQUEST_CODE_GL_DRAW_ARRAYS:
        case REQUEST_CODE_GL_DRAW_ARRAYS_INSTANCED:
        case REQUEST_CODE_GL_DRAW_ELEMENTS:
        case REQUEST_CODE_GL_DRAW_ELEMENTS_BASE_VERTEX:
        case REQUEST_CODE_GL_DRAW_ELEMENTS_INSTANCED:
        case REQUEST_CODE_GL_DRAW_ELEMENTS_INSTANCED_BASE_VERTEX:
        case REQUEST_CODE_GL_DRAW_RANGE_ELEMENTS:
        case REQUEST_CODE_GL_DRAW_RANGE_ELEMENTS_BASE_VERTEX:
        case REQUEST_CODE_GL_ENABLE:
        case REQUEST_CODE_GL_DISABLE:
        case REQUEST_CODE_GL_ENABLEI:
        case REQUEST_CODE_GL_DISABLEI:
        case REQUEST_CODE_GL_ENABLE_CLIENT_STATE:
        case REQUEST_CODE_GL_DISABLE_CLIENT_STATE:
        case REQUEST_CODE_GL_ENABLE_VERTEX_ATTRIB_ARRAY:
        case REQUEST_CODE_GL_DISABLE_VERTEX_ATTRIB_ARRAY:
        case REQUEST_CODE_GL_BLEND_COLOR:
        case REQUEST_CODE_GL_BLEND_EQUATION:
        case REQUEST_CODE_GL_BLEND_EQUATION_SEPARATE:
        case REQUEST_CODE_GL_BLEND_EQUATION_SEPARATEI:
        case REQUEST_CODE_GL_BLEND_EQUATIONI:
        case REQUEST_CODE_GL_BLEND_FUNC:
        case REQUEST_CODE_GL_BLEND_FUNC_SEPARATE:
        case REQUEST_CODE_GL_BLEND_FUNC_SEPARATEI:
        case REQUEST_CODE_GL_BLEND_FUNCI:
        case REQUEST_CODE_GL_COLOR_MASK:
        case REQUEST_CODE_GL_COLOR_MASKI:
        case REQUEST_CODE_GL_DEPTH_FUNC:
        case REQUEST_CODE_GL_DEPTH_MASK:
        case REQUEST_CODE_GL_DEPTH_RANGEF:
        case REQUEST_CODE_GL_CULL_FACE:
        case REQUEST_CODE_GL_FRONT_FACE:
        case REQUEST_CODE_GL_SCISSOR:
        case REQUEST_CODE_GL_VIEWPORT:
        case REQUEST_CODE_GL_PIXEL_STOREI:
        case REQUEST_CODE_GL_POLYGON_MODE:
        case REQUEST_CODE_GL_POLYGON_OFFSET:
        case REQUEST_CODE_GL_STENCIL_FUNC:
        case REQUEST_CODE_GL_STENCIL_FUNC_SEPARATE:
        case REQUEST_CODE_GL_STENCIL_MASK:
        case REQUEST_CODE_GL_STENCIL_MASK_SEPARATE:
        case REQUEST_CODE_GL_STENCIL_OP:
        case REQUEST_CODE_GL_STENCIL_OP_SEPARATE:
        case REQUEST_CODE_GL_GET_INTEGERV:
        case REQUEST_CODE_GL_GET_INTEGERI_V:
        case REQUEST_CODE_GL_GET_INTEGER64V:
        case REQUEST_CODE_GL_GET_INTEGER64I_V:
            return;
        default:
            break;
    }

    unsigned int epoch = atomic_load_explicit(&framebufferCacheEpoch, memory_order_relaxed);
    while (epoch != UINT32_MAX &&
           !atomic_compare_exchange_weak_explicit(&framebufferCacheEpoch, &epoch, epoch + 1,
                                                  memory_order_release, memory_order_relaxed)) {}
}

char* getCachedString(int name) {
    return SparseArray_get(&cachedStrings, name);
}

char* putCachedString(int name, char* string, int length) {
    char* cachedString = malloc(length + 1);
    memcpy(cachedString, string, length);
    cachedString[length] = '\0';
    SparseArray_put(&cachedStrings, name, cachedString);
    return cachedString;
}

void getRangeIndices(const void* indices, GLsizei count, GLenum indexType, GLint basevertex, GLuint* range) {
    range[0] = INT32_MAX;
    range[1] = 0;
    switch (indexType) {
        case GL_UNSIGNED_BYTE: {
            GLubyte* values = indices;
            for (int i = 0; i < count; i++) {
                range[0] = MIN(values[i] + basevertex, range[0]);
                range[1] = MAX(values[i] + basevertex, range[1]);
            }
            break;
        }
        case GL_UNSIGNED_SHORT: {
            GLushort* values = indices;
            for (int i = 0; i < count; i++) {
                range[0] = MIN(values[i] + basevertex, range[0]);
                range[1] = MAX(values[i] + basevertex, range[1]);
            }
            break;
        }
        case GL_UNSIGNED_INT: {
            GLuint* values = indices;
            for (int i = 0; i < count; i++) {
                range[0] = MIN(values[i] + basevertex, range[0]);
                range[1] = MAX(values[i] + basevertex, range[1]);
            }
            break;
        }
    }
}

void writeUnboundVertexArrays(GLint first, GLsizei count, const void* indices, GLenum indexType, GLint basevertex) {
    GLClientState* clientState = currentGLContext->clientState;
    if (indexType != GL_NONE) {
        GLBuffer* elementArrayBuffer = GLBuffer_getBound(GL_ELEMENT_ARRAY_BUFFER);
        if (elementArrayBuffer) {
            ArrayBuffer_putInt(&outputBuffer, (uint64_t)indices);
            indices = elementArrayBuffer->mappedData + (uint64_t)indices;
        }
        else ArrayBuffer_putBytes(&outputBuffer, indices, count * sizeofGLType(indexType));

        int indexCount = 0;
        for (int i = 0, j, index; i < clientState->vao->maxEnabledAttribs; i++) {
            if (clientState->vao->attribs[i].state && clientState->vao->attribs[i].pointer) {
                short stride = clientState->vao->attribs[i].stride;
                if (clientState->vao->attribs[i].state == VERTEX_ATTRIB_ENABLED || GLClientState_isLegacyEnabledWithProgram(clientState, i)) {
                    if (indexCount == 0) {
                        GLuint range[2];
                        getRangeIndices(indices, count, indexType, basevertex, range);
                        indexCount = range[1] + 1;
                    }
                    ArrayBuffer_putInt(&outputBuffer, indexCount * stride);
                    ArrayBuffer_putBytes(&outputBuffer, clientState->vao->attribs[i].pointer, indexCount * stride);
                }
                else if (clientState->vao->attribs[i].state == VERTEX_ATTRIB_LEGACY_ENABLED) {
                    for (j = 0; j < count; j++) {
                        switch (indexType) {
                            case GL_UNSIGNED_BYTE:
                                index = ((GLubyte*)indices)[j] + basevertex;
                                break;
                            case GL_UNSIGNED_SHORT:
                                index = ((GLushort*)indices)[j] + basevertex;
                                break;
                            case  GL_UNSIGNED_INT:
                                index = ((GLuint*)indices)[j] + basevertex;
                                break;
                            default:
                                index = 0;
                                break;
                        }

                        ArrayBuffer_putBytes(&outputBuffer, clientState->vao->attribs[i].pointer + (index * stride), stride);
                    }
                }
            }
        }
    }
    else {
        for (int i = 0; i < clientState->vao->maxEnabledAttribs; i++) {
            if (clientState->vao->attribs[i].state && clientState->vao->attribs[i].pointer) {
                bool legacyEnabledWithProgram = clientState->vao->attribs[i].state == VERTEX_ATTRIB_ENABLED && clientState->program > 0;
                short stride = clientState->vao->attribs[i].stride;
                if (clientState->vao->attribs[i].state == VERTEX_ATTRIB_ENABLED || legacyEnabledWithProgram) {
                    /* 只发这次 draw 真正用到的顶点区间 [first, first+count)。
                       原实现从数组首地址发 (first+count)*stride 字节：PvZ 每次只画 4 个顶点、
                       但 first 很大（数据是一大块静态数组），于是每次 draw 把整个前缀重发一遍
                       （实测 ~258 KB/次、对局内约 1 GB/s），这是对局帧率只有个位数的直接原因。
                       服务端按 byteCount == count*stride 识别新格式并把 draw 基址归零。 */
                    if (stride > 0 && count > 0) {
                        ArrayBuffer_putInt(&outputBuffer, count * stride);
                        ArrayBuffer_putBytes(&outputBuffer, clientState->vao->attribs[i].pointer + (first * stride), count * stride);
                    }
                    else ArrayBuffer_putInt(&outputBuffer, 0);
                }
                else if (clientState->vao->attribs[i].state == VERTEX_ATTRIB_LEGACY_ENABLED) {
                    ArrayBuffer_putBytes(&outputBuffer, clientState->vao->attribs[i].pointer + (first * stride), count * stride);
                }
            }
        }
    }
}

bool setupRingBuffers(GLContext* context) {
    if (context->serverRing && context->clientRing) return true;

    int shmFds[2] = {-1, -1};
    int numFds;
    recv_fds(serverFd, shmFds, &numFds, NULL, 0);
    if (numFds != 2) goto error;
    
    context->serverRing = RingBuffer_create(shmFds[0], SERVER_RING_BUFFER_SIZE);
    if (!context->serverRing) goto error;
    
    context->clientRing = RingBuffer_create(shmFds[1], CLIENT_RING_BUFFER_SIZE);
    if (!context->clientRing) goto error;
    
    CLOSEFD(shmFds[0]);
    CLOSEFD(shmFds[1]);
    return true;
    
error:
    if (context->serverRing) {
        RingBuffer_free(context->serverRing);
        context->serverRing = NULL;
    }
    if (context->clientRing) {
        RingBuffer_free(context->clientRing);
        context->clientRing = NULL;
    }
    CLOSEFD(shmFds[0]);
    CLOSEFD(shmFds[1]);    
    return false;
}

static int gladioServerConnect() {
    struct sockaddr_un server_addr;
    const char* path = getenv("WINLATOR_X11_SOCKET");
#ifndef WINLATOR_REQUIRE_SOCKET_ENV
    if (!path) path = X11_SERVER_PATH;
#endif
    if (!path || path[0] != '/') {
        errno = EINVAL;
        return -1;
    }
    size_t pathLength = strlen(path);
    if (pathLength >= sizeof(server_addr.sun_path)) {
        errno = ENAMETOOLONG;
        return -1;
    }

    memset(&server_addr, 0, sizeof(server_addr));
    server_addr.sun_family = AF_LOCAL;
    memcpy(server_addr.sun_path, path, pathLength + 1);

    int fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0) return -1;

    int res;
    do {
        res = 0;
        if (connect(fd, (struct sockaddr*)&server_addr, sizeof(struct sockaddr_un)) < 0) res = -errno;
    } 
    while (res == -EINTR);    

    if (res < 0) {
        close(fd);
        return -1;
    }

    return fd;
}

static bool sendX11AuthRequest() {
    char requestData[12] = {0};
    *(short*)(requestData + 2) = 11;
    
    int result;
    result = sock_write(serverFd, requestData, 12);
    if (result != 12) return false;
    
    char replyData[8] = {0};
    result = sock_read(serverFd, replyData, 8);
    if (result != 8) return false;
    
    int additionalDataLength = *(short*)(replyData + 6) * 4;
    char additionalData[additionalDataLength];
    result = sock_read(serverFd, additionalData, additionalDataLength);
    if (result != additionalDataLength) return false;
    
    return true;
}

bool gladioInitOnce() {
    if (serverFd == -1) {
        serverFd = gladioServerConnect();
        
        if (!sendX11AuthRequest()) {
            CLOSEFD(serverFd);
            return false;
        }
    }
    return serverFd > 0;    
}