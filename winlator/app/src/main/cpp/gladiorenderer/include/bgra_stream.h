#pragma once

#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#define BGRA_STREAM_SIZE (512u * 1024u)

/* Only this VAO's BGRA stream owns the bound buffer. A wrap or backward
 * write gets fresh storage before a range can overlap in-flight vertices.
 * first and the attribute offsets stay unchanged, including gl_VertexID. */
static inline size_t reserveBgra(uint32_t *end, bool stream, size_t offset, size_t bytes) {
    size_t allocation = stream ? BGRA_STREAM_SIZE : offset + bytes;
    if (stream && *end && offset >= *end) return 0;
    *end = 0;
    glBufferData(GL_ARRAY_BUFFER, allocation, NULL, GL_STREAM_DRAW);
    return allocation;
}

/* Caller has checked count, stride and the bounds of each four-byte field. */
static inline bool isSolidBgraField(const uint8_t *field, size_t stride, int count) {
    for (int v = 1; v < count; ++v)
        if (memcmp(field, field + v * stride, 4)) return false;
    return true;
}

static inline void writeBgra(uint32_t *end, bool stream, size_t offset, size_t bytes,
                             const void *src, bool safeUpload) {
    // Unsynchronized mapping gave intermittent missing sprites on Adreno 619.
    if (stream && safeUpload) {
        glBufferSubData(GL_ARRAY_BUFFER, offset, bytes, src);
        *end = (uint32_t)(offset + bytes);
        return;
    }
    if (stream) {
        void *dst = glMapBufferRange(GL_ARRAY_BUFFER, offset, bytes,
                                     GL_MAP_WRITE_BIT | GL_MAP_UNSYNCHRONIZED_BIT);
        if (dst) {
            memcpy(dst, src, bytes);
            if (glUnmapBuffer(GL_ARRAY_BUFFER)) {
                *end = (uint32_t)(offset + bytes);
                return;
            }
        }
        /* A failed unmap invalidates the store. Fall back to the original
         * exact-size upload and force a fresh allocation next time. */
        reserveBgra(end, false, offset, bytes);
    }
    glBufferSubData(GL_ARRAY_BUFFER, offset, bytes, src);
}
