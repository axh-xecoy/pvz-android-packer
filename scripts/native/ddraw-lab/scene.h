#ifndef PVZ_SCENE_H
#define PVZ_SCENE_H
#include "live.h"
/* Separate the production protocol from manually requested diagnostic frames. */
enum { SCENE_MAGIC = 0x314c4750, CONNECTED = RENDERING + 1, COMMITTING,
       CANCELLED, FAILED_AFTER_DRAW };
#endif
