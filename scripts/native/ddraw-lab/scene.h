#ifndef PVZ_SCENE_H
#define PVZ_SCENE_H
#include "live.h"
/* Separate the production protocol from manually requested diagnostic frames. */
enum { SCENE_MAGIC = 0x314c4750, CONNECTED = RENDERING + 1, COMMITTING,
       CANCELLED, FAILED_AFTER_DRAW };

/* Production shares commands, not a screenshot. The fixed bgra field in
 * live_slot is reserved for the old diagnostic transport and is never indexed. */
static inline int scene_canvas(uint32_t width, uint32_t height)
{
    return width >= 320 && height >= 240 && width <= 8192 && height <= 8192;
}
#endif
