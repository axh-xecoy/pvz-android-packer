/* ARM64 diagnostic side renderer. Only aggregate error counts leave this process. */
#include "residency.h"
#include <fcntl.h>
#include <sys/stat.h>
static struct residency cache;
static GLuint array_tex;

static unsigned upload_live(const struct live_slot *p)
{
    if (!array_tex || cache.layers != frame.layers || p->reset) {
        glDeleteTextures(1, &array_tex);
        glGenTextures(1, &array_tex);
        glBindTexture(GL_TEXTURE_2D_ARRAY, array_tex);
        glTexStorage3D(GL_TEXTURE_2D_ARRAY, 1, GL_RGBA8, SIDE, SIDE, frame.layers);
        glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_SWIZZLE_R, GL_BLUE);
        glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_SWIZZLE_B, GL_RED);
    }
    unsigned offset = 0, uploads = 0;
    for (unsigned i = 1; i <= frame.h.textures; ++i) {
        struct tile t = frame.tiles[i];
        if (!p->entries[i].bytes) continue;
        glTexSubImage3D(GL_TEXTURE_2D_ARRAY, 0, t.x-1, t.y-1, t.layer, t.width+2, t.height+2,
                1, GL_RGBA, GL_UNSIGNED_BYTE, p->updates + offset);
        offset += p->entries[i].bytes;
        ++uploads;
    }
    CHECK(glGetError() == GL_NO_ERROR);
    remember(&cache, &frame, p);
    return uploads;
}
