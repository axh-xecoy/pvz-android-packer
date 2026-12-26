#ifndef PVZ_SCENE_H
#define PVZ_SCENE_H
#include "live.h"
/* Separate the production protocol from manually requested diagnostic frames. */
enum { SCENE_MAGIC = 0x314c4750, CONNECTED = RENDERING + 1, COMMITTING,
       CANCELLED, FAILED_AFTER_DRAW };

static inline int scene_canvas(uint32_t width, uint32_t height)
{
    return width >= 320 && height >= 240 && width <= 8192 && height <= 8192;
}

/* A zero hint leaves the usual draw/blit classification in charge. */
static inline uint32_t scene_canvas_id(uint32_t width, uint32_t height)
{
    return scene_canvas(width, height) ? (width << 16) | height : 0;
}
#endif
