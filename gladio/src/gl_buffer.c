#define _GNU_SOURCE
#include <sys/mman.h>

#include "gladio.h"
#include "gl_context.h"

extern void getRangeIndices(const void* indices, GLsizei count, GLenum indexType, GLint basevertex, GLuint* range);
extern void gladioFlushMappedBufferRangeAbsolute(GLenum target, GLintptr offset, GLsizeiptr length);

GLBuffer* GLBuffer_getBound(GLenum target) {
    GLClientState* clientState = currentGLContext->clientState;
    return clientState->vao->buffer[indexOfGLTarget(target)];
}

void GLBuffer_setBound(GLenum target, GLuint id) {
    GLClientState* clientState = currentGLContext->clientState;
    
    GLBuffer* buffer = NULL;
    if (id > 0) {
        buffer = SparseArray_get(clientState->buffers, id);
        if (!buffer) {
            buffer = calloc(1, sizeof(GLBuffer));
            buffer->id = id;
            buffer->type = target;
            SparseArray_put(clientState->buffers, id, buffer);
        }
    }
    
    clientState->vao->buffer[indexOfGLTarget(target)] = buffer;
}

GLenum GLBuffer_getType(GLuint id) {
    GLBuffer* buffer = SparseArray_get(currentGLContext->clientState->buffers, id);
    return buffer ? buffer->type : GL_NONE;
}

static void unmapBuffer(GLBuffer* buffer) {
    if (buffer->mappedData) {
        munmap(buffer->mappedData, buffer->size);
        buffer->mappedData = NULL;
        buffer->size = 0;
    }
}

bool GLBuffer_mapMemory(GLBuffer* buffer, int fd, int size) {
    unmapBuffer(buffer);
    
    void* mappedData = mmap(NULL, size, PROT_WRITE | PROT_READ, MAP_SHARED, fd, 0);
    if (mappedData == MAP_FAILED) return false;
    memset(mappedData, 0, size);

    CLOSEFD(fd);
    buffer->mappedData = mappedData;
    buffer->size = size;
    return true;
}

void GLBuffer_delete(GLuint id) {
    GLBuffer* buffer = SparseArray_get(currentGLContext->clientState->buffers, id);
    if (buffer) {
        GLClientState* clientState = currentGLContext->clientState;
        for (int i = 0; i < clientState->vertexArrays.size; i++) {
            GLVertexArrayObject* vbo = clientState->vertexArrays.entries[i].value;
            for (int j = 0; j < MAX_BUFFER_TARGETS; j++) if (vbo->buffer[j] == buffer) vbo->buffer[j] = NULL;
        }
        for (int i = 0; i < MAX_BUFFER_TARGETS; i++) {
            if (clientState->defaultVAO.buffer[i] == buffer) clientState->defaultVAO.buffer[i] = NULL;
        }        
        
        ArrayList_remove(&clientState->persistentBuffers, buffer);
        unmapBuffer(buffer);
        MEMFREE(buffer);
        SparseArray_remove(currentGLContext->clientState->buffers, id);
    }
}

void GLBuffer_onDestroy(GLClientState* clientState) {
    for (int i = clientState->buffers->size-1; i >= 0; i--) {
        GLBuffer* buffer = clientState->buffers->entries[i].value;
        unmapBuffer(buffer);
        MEMFREE(buffer);
        SparseArray_removeAt(clientState->buffers, i);
    }
}

void GLBuffer_getParamsv(GLenum target, GLenum pname, GLint* params) {
    GLBuffer* buffer = GLBuffer_getBound(target);
    if (!buffer) {
        *params = 0;
        return;
    }
    
    switch (pname) {
        case GL_BUFFER_ACCESS:
        case GL_BUFFER_ACCESS_FLAGS:
            *params = buffer->access;
            break;
        case GL_BUFFER_IMMUTABLE_STORAGE:
        case GL_BUFFER_STORAGE_FLAGS:
            *params = 0;
            break;
        case GL_BUFFER_MAPPED:
            *params = buffer->mapped ? GL_TRUE : GL_FALSE;
            break;
        case GL_BUFFER_MAP_LENGTH:
            *params = buffer->mapLength;
            break; 
        case GL_BUFFER_MAP_OFFSET:
            *params = buffer->mapOffset;
            break;
        case GL_BUFFER_SIZE:
            *params = buffer->size;
            break;
        case GL_BUFFER_USAGE:
            *params = buffer->usage;
            break;            
    }
}

void flushMappedPersistentBuffers(GLint first, GLsizei count, const void* indices, GLenum indexType, GLint basevertex) {
    if (currentGLContext->clientState->persistentBuffers.size == 0 || count <= 0) return;

    /* This is emulation of visibility for non-explicit persistent maps, not an
       application glFlushMappedBufferRange call. Explicit maps must publish
       only their explicitly flushed ranges, even at draw/unmap. */
    if (indexType != GL_NONE) {
        GLBuffer* elementBuffer = GLBuffer_getBound(GL_ELEMENT_ARRAY_BUFFER);
        if (elementBuffer) {
            uint64_t offset = (uint64_t)indices;
            uint64_t bytes = (uint64_t)count * sizeofGLType(indexType);
            if (!elementBuffer->mappedData || offset > (uint64_t)elementBuffer->size ||
                bytes > (uint64_t)elementBuffer->size - offset) return;
            indices = elementBuffer->mappedData + offset;
        }
        if (!indices) return;
        GLuint range[2];
        getRangeIndices(indices, count, indexType, basevertex, range);
        /* Out-of-range indices cannot safely drive slice arithmetic. */
        if (range[1] > INT32_MAX || range[0] > range[1] ||
            range[1] - range[0] >= INT32_MAX) return;
        first = range[0];
        count = (range[1] - range[0]) + 1;
    }

    GLClientState* clientState = currentGLContext->clientState;
    for (int i = 0; i < clientState->persistentBuffers.size; i++) {
        GLBuffer* buffer = clientState->persistentBuffers.elements[i];
        if (!buffer->mapped || (buffer->access & GL_MAP_FLUSH_EXPLICIT_BIT) ||
            !(buffer->access & GL_MAP_WRITE_BIT) || buffer->mapOffset < 0 ||
            buffer->mapLength <= 0 || buffer->mapOffset > buffer->size ||
            buffer->mapLength > buffer->size - buffer->mapOffset) continue;

        GLintptr offset = buffer->mapOffset;
        GLsizeiptr length = buffer->mapLength;
        /* Retain the existing vertex-slice optimization for zero-based maps.
           Nonzero maps lack enough attribute-base information here: publish
           the mapping conservatively rather than adding mapOffset to first
           (a GL vertex index is already relative to the buffer attributes). */
        if (buffer->mapOffset == 0 && first >= 0 && buffer->drawStride > 0) {
            uint64_t start = (uint64_t)first * (uint64_t)buffer->drawStride;
            uint64_t bytes = (uint64_t)count * (uint64_t)buffer->drawStride;
            if (start <= (uint64_t)buffer->mapLength &&
                bytes <= (uint64_t)buffer->mapLength - start) {
                offset = start;
                length = bytes;
            }
        }

        /* A persistent buffer need not still be bound to its original target.
           Bind it for this ordered upload, then restore the application's state. */
        GLBuffer* oldBuffer = GLBuffer_getBound(buffer->type);
        GLuint oldId = oldBuffer ? oldBuffer->id : 0;
        if (oldBuffer != buffer) glBindBuffer(buffer->type, buffer->id);
        gladioFlushMappedBufferRangeAbsolute(buffer->type, offset, length);
        if (oldBuffer != buffer) glBindBuffer(buffer->type, oldId);
    }
}