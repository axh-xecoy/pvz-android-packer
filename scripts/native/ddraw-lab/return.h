#ifndef TL_RETURN_H
#define TL_RETURN_H
#include "packet.h"

/* Validated sprite blends: SRCALPHA with INVSRCALPHA or ONE.
 * A rejected scene is replayed on Wine before any following operation. */
static int return_state(const struct tl_state *s)
{
    return s->blend == 1 && s->src == 5 && (s->dst == 6 || s->dst == 2) && s->op == 1 &&
            !s->depth && !s->write_z && s->cull == 1 && !s->alpha_test &&
            !s->specular && !s->fog && !s->key && !s->clip && !s->extra &&
            (s->addr_u == 1 || s->addr_u == 3) && s->addr_v == s->addr_u &&
            s->mag >= 1 && s->mag <= 2 && s->minify >= 1 && s->minify <= 2 &&
            s->mip <= 1 && !s->transform && s->color_op == 4 && s->color1 == 2 &&
            s->color2 == 1 && s->alpha_op == 4 && s->alpha1 == 2 && s->alpha2 == 1;
}

static void return_bgra(uint8_t *restrict dst, const uint8_t *restrict src,
        unsigned width, unsigned height)
{
    for (unsigned y = 0; y < height; ++y) {
        const uint8_t *p = src + (height-1-y)*width*4;
        for (unsigned x = 0; x < width; ++x, dst += 4, p += 4) {
            dst[0] = p[2]; dst[1] = p[1]; dst[2] = p[0]; dst[3] = p[3];
        }
    }
}
#endif
