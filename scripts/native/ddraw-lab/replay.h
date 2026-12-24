/* Both the offline reader and the in-process Android renderer validate the
 * private command snapshot before passing it to GL. */
#ifndef TL_REPLAY_H
#define TL_REPLAY_H
#include "packet.h"
#include <stdio.h>
#include <string.h>
#include <math.h>

enum { SIDE = 2048, MAX_LAYERS = 8 };
enum { SINGLE, PAGE, ARRAY, DUAL_SOURCE };
struct tile { uint32_t x, y, width, height, layer, u, v; };
struct tl_frame {
    struct tl_header h;
    struct tl_state states[MAX_STATES];
    struct tl_draw draws[MAX_DRAWS];
    struct tl_vertex vertices[MAX_VERTICES];
    struct tile tiles[MAX_TEXTURES + 1];
    uint32_t layers, repack;
};
struct gpu_vertex { float x, y, z, rhw, u, v, layer; uint32_t argb; };
struct run { uint32_t start, count, state, texture; };
struct batch {
    struct gpu_vertex vertices[MAX_VERTICES * 3];
    struct run runs[MAX_DRAWS];
    uint32_t draws, count;
};

/* Fixed placement within one replay, including a single texel border.
 * Sort allocations only. Transparent geometry is never reordered. */
static int place_tiles(struct tl_frame *f)
{
    uint32_t order[MAX_TEXTURES + 1], n = 0;
    for (uint32_t i = 1; i <= f->h.textures; i++) {
        if (!f->tiles[i].width) continue;
        uint32_t j = n++;
        while (j && f->tiles[order[j-1]].height < f->tiles[i].height) {
            order[j] = order[j-1];
            --j;
        }
        order[j] = i;
    }
    uint32_t x = 0, y = 0, row = 0, layer = 0;
    for (uint32_t j = 0; j < n; ++j) {
        struct tile *t = &f->tiles[order[j]];
        if (x + t->width + 2 > SIDE) { x = 0; y += row; row = 0; }
        if (y + t->height + 2 > SIDE) { x = y = row = 0; ++layer; }
        if (layer >= MAX_LAYERS) return 0;
        t->layer = layer;
        t->x = x + 1;
        t->y = y + 1;
        x += t->width + 2;
        if (row < t->height + 2) row = t->height + 2;
    }
    f->layers = layer + 1;
    return 1;
}

static int valid_header(const struct tl_header *h)
{
    return h->magic == TL_MAGIC && !h->errors &&
#ifdef PVZ_SCENE
            scene_canvas(h->width, h->height) &&
#else
            h->width == 1080 && h->height == 600 &&
#endif
            h->draws && h->draws <= MAX_DRAWS && h->vertices <= MAX_VERTICES &&
            h->states && h->states <= MAX_STATES && h->textures <= MAX_TEXTURES;
}

static int validate_geometry(struct tl_frame *f)
{
    const struct tl_header *h = &f->h;
    memset(f->tiles, 0, sizeof(f->tiles));
    uint32_t total = 0;
    for (uint32_t i = 0; i < h->draws; ++i) {
        const struct tl_draw *d = &f->draws[i];
        if (d->primitive < 4 || d->primitive > 6 || d->count < 3 ||
                (d->primitive == 4 && d->count % 3) || d->count > h->vertices - total ||
                (d->fvf != 0x1c4 && d->fvf != 0x144 && d->fvf != 0x104) ||
                d->state >= h->states || d->texture > h->textures ||
                !d->width || d->width > SIDE-2 || !d->height || d->height > SIDE-2 ||
                (i && d->barrier < d[-1].barrier)) return 0;
        total += d->count;
        struct tile *t = &f->tiles[d->texture];
        const struct tl_state *s = &f->states[d->state];
        if (!d->texture && (d->width != 1 || d->height != 1)) return 0;
        if (s->addr_u != s->addr_v || (s->addr_u != 1 && s->addr_u != 3)) return 0;
        for (uint32_t j = total-d->count; j < total; ++j) {
            const struct tl_vertex *v = &f->vertices[j];
            if (!(fabsf(v->x) < 1e6f && fabsf(v->y) < 1e6f && fabsf(v->z) < 1e6f &&
                    v->rhw > 1e-8f && v->rhw < 1e8f && fabsf(v->u) < 1024 && fabsf(v->v) < 1024)) return 0;
            if (s->addr_u == 3 && (v->u < 0 || v->u > 1 || v->v < 0 || v->v > 1)) return 0;
        }
        if (t->width && (t->width != d->width || t->height != d->height ||
                t->u != s->addr_u || t->v != s->addr_v)) return 0;
        t->width = d->width;
        t->height = d->height;
        t->u = s->addr_u;
        t->v = s->addr_v;
    }
    return total == h->vertices;
}

#ifdef PVZ_SCENE
static int decode_scene(const unsigned char *in, size_t length, struct tl_frame *f)
{
    struct tl_header *h = &f->h;
    if (length < sizeof(*h)) return 0;
    memcpy(h, in, sizeof(*h));
    if (!valid_header(h)) return 0;
    const size_t states = sizeof(*f->states) * h->states;
    const size_t draws = sizeof(*f->draws) * h->draws;
    const size_t vertices = sizeof(*f->vertices) * h->vertices;
    if (length != sizeof(*h) + states + draws + vertices) return 0;
    in += sizeof(*h);
    memcpy(f->states, in, states);
    memcpy(f->draws, in + states, draws);
    memcpy(f->vertices, in + states + draws, vertices);
    return validate_geometry(f);
}
#else
static int load_frame(FILE *in, struct tl_frame *f)
{
    struct tl_header *h = &f->h;
    return fread(h, sizeof(*h), 1, in) == 1 && valid_header(h) &&
            fread(f->states, sizeof(*f->states), h->states, in) == h->states &&
            fread(f->draws, sizeof(*f->draws), h->draws, in) == h->draws &&
            fread(f->vertices, sizeof(*f->vertices), h->vertices, in) == h->vertices &&
            fgetc(in) == EOF && !ferror(in) && validate_geometry(f) && place_tiles(f);
}
#endif

static void assemble(const struct tl_frame *f, struct batch *out, int variant)
{
    out->draws = out->count = 0;
    uint32_t base = 0;
    for (uint32_t i = 0; i < f->h.draws; ++i) {
        const struct tl_draw *d = &f->draws[i];
        const struct tile *t = &f->tiles[d->texture];
        int repeat = t->u == 1;
        /* In the validated scene subset the only varying GPU state besides
         * sampling is the destination blend factor. Dual-source blending
         * carries it per triangle, without reordering translucent sprites. */
        const struct tl_state *s = &f->states[d->state];
        const struct tl_state *prev = i ? &f->states[d[-1].state] : s;
        int split = variant == DUAL_SOURCE ?
                s->minify != prev->minify || s->mag != prev->mag || s->addr_u != prev->addr_u :
                i && (d->state != d[-1].state || d->barrier != d[-1].barrier);
        if (!i || variant == SINGLE || split ||
                (repeat && d->texture != d[-1].texture) ||
                (variant == PAGE && t->layer != f->tiles[d[-1].texture].layer)) {
            out->runs[out->draws++] = (struct run){out->count, 0, d->state, d->texture};
        }
        float layer = d->texture ? (float)t->layer : -1.f;
        if (variant == DUAL_SOURCE && s->dst == 2) layer += MAX_LAYERS;
        uint32_t n = d->primitive == 4 ? d->count : (d->count - 2) * 3;
        for (uint32_t j = 0; j < n; ++j) {
            uint32_t tri = j/3, corner = j%3, k = j;
            if (d->primitive == 5) k = tri + ((tri & 1) && corner < 2 ? 1-corner : corner);
            if (d->primitive == 6) k = corner ? tri + corner : 0;
            const struct tl_vertex *v = &f->vertices[base+k];
            out->vertices[out->count++] = (struct gpu_vertex){
                v->x, v->y, v->z, v->rhw, repeat ? v->u : (t->x + v->u*t->width)/SIDE,
                repeat ? v->v : (t->y + v->v*t->height)/SIDE, layer, v->diffuse
            };
        }
        out->runs[out->draws-1].count += n;
        base += d->count;
    }
}
#endif
