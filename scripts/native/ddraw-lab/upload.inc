/* Texture upload shared by the Android scene renderer and offline tests. */
#include "residency.h"
#include <fcntl.h>
#include <sys/stat.h>
static struct residency cache;
static GLuint array_tex;

#ifdef PVZ_SCENE
#include <GLES3/gl32.h>
static int can_copy_images(void)
{
    GLint major = 0, minor = 0;
    glGetIntegerv(GL_MAJOR_VERSION, &major);
    glGetIntegerv(GL_MINOR_VERSION, &minor);
    return major > 3 || (major == 3 && minor >= 2);
}

/* Finish all CPU uploads before copying retained GPU rectangles. */
static int copy_retained(const struct live_slot *p, GLuint target)
{
    for (unsigned i = 1; i <= frame.h.textures; ++i) {
        if (p->entries[i].bytes) continue;
        unsigned prev = previous_tile(&cache, i, p->entries[i].stamp);
        if (!prev) return 0;
        const struct tile *src = &cache.tiles[prev], *dst = &frame.tiles[i];
        glCopyImageSubData(array_tex, GL_TEXTURE_2D_ARRAY, 0, src->x-1, src->y-1, src->layer,
                target, GL_TEXTURE_2D_ARRAY, 0, dst->x-1, dst->y-1, dst->layer,
                src->width+2, src->height+2, 1);
    }
    return glGetError() == GL_NO_ERROR;
}
#endif

static unsigned upload_live(const struct live_slot *p)
{
    GLuint target = array_tex;
#ifdef PVZ_SCENE
    if (frame.repack) CHECK(array_tex && can_copy_images());
#endif
    if (!array_tex || cache.layers != frame.layers || p->reset || frame.repack) {
        if (!frame.repack) {
            glDeleteTextures(1, &array_tex);
            array_tex = 0;
        }
        target = 0;
        glGenTextures(1, &target);
        CHECK(target);
        glBindTexture(GL_TEXTURE_2D_ARRAY, target);
        glTexStorage3D(GL_TEXTURE_2D_ARRAY, 1, GL_RGBA8, SIDE, SIDE, frame.layers);
        glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_SWIZZLE_R, GL_BLUE);
        glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_SWIZZLE_B, GL_RED);
        if (glGetError() != GL_NO_ERROR) {
            glDeleteTextures(1, &target);
            CHECK(0);
        }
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
    int ok = glGetError() == GL_NO_ERROR;
#ifdef PVZ_SCENE
    if (ok && frame.repack) ok = copy_retained(p, target);
#endif
    if (!ok) {
        if (target != array_tex) glDeleteTextures(1, &target);
        CHECK(0);
    }
    if (target != array_tex) {
        glDeleteTextures(1, &array_tex);
        array_tex = target;
    }
    remember(&cache, &frame, p);
    return uploads;
}
