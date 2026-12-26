#ifndef GLADIO_PRESENT_ORIENTATION_H
#define GLADIO_PRESENT_ORIENTATION_H

#include <stdbool.h>

typedef struct {
    bool drewGeometry, blittedColor, lastFlipY;
    unsigned invertedTarget;
} PresentOrientation;

/* Wine can finish a software frame by copying its image upside down into
 * the display FBO. Only that destination acquired the extra inversion. */
static inline void recordColorBlit(PresentOrientation *frame, unsigned src, unsigned dst,
        unsigned display, int width, int height, int srcY0, int srcY1,
        int dstX0, int dstY0, int dstX1, int dstY1) {
    frame->blittedColor = true;
    frame->invertedTarget = 0;
    if (dst != display || src == dst || dstX0 != 0 || dstX1 != width) return;
    if ((srcY0 < srcY1 && dstY0 == height && dstY1 == 0) ||
            (srcY0 > srcY1 && dstY0 == 0 && dstY1 == height))
        frame->invertedTarget = dst;
}

static inline bool presentFlipY(PresentOrientation *frame, unsigned readFramebuffer, bool software) {
    if (frame->drewGeometry && !software)
        frame->lastFlipY = true;
    else if (software || frame->blittedColor)
        frame->lastFlipY = frame->invertedTarget != 0 && readFramebuffer == frame->invertedTarget;
    /* A repeated swap without new content keeps the last orientation. */
    frame->drewGeometry = frame->blittedColor = false;
    frame->invertedTarget = 0;
    return frame->lastFlipY;
}

#endif
