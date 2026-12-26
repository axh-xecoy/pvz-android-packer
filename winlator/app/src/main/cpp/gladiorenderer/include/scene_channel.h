#ifndef PVZ_SCENE_CHANNEL_H
#define PVZ_SCENE_CHANNEL_H
#include <EGL/egl.h>
#include <stdbool.h>

extern bool scene_active, scene_pending;
bool scene_take_software_present(unsigned width, unsigned height);
void scene_draw(const unsigned char *data, int size);
void scene_destroy(EGLContext context);
#endif
