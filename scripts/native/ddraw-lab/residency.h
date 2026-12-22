/* Retain a GPU tile only when identity, generation, sampler and placement
 * all match. A miss without an upload invalidates this entire observation. */
#ifndef TL_RESIDENCY_H
#define TL_RESIDENCY_H
#include "live.h"
#include "replay.h"
struct residency {
    uint32_t layers;
    struct tile tiles[MAX_TEXTURES+1];
    uint32_t stamp[MAX_TEXTURES+1];
};

static unsigned previous_tile(const struct residency *cache, unsigned i, uint32_t stamp)
{
    if (!stamp) return 0;
    if (cache->stamp[i] == stamp) return i;
    for (unsigned j = 1; j <= MAX_TEXTURES; ++j)
        if (cache->stamp[j] == stamp) return j;
    return 0;
}

/* Keep the current array allocation. Find space above retained rectangles
 * for additions. When no such placement exists, request a full repack.
 * Coordinates are for inner pixels, with one texel of padding on all sides. */
static int keep_layout(const struct residency *cache, struct tl_frame *f,
        const struct live_slot *p)
{
    if (p->reset || !cache->layers) return 1;
    if (cache->layers > MAX_LAYERS || f->h.textures > MAX_TEXTURES) return 0;
    unsigned missing[MAX_TEXTURES], n = 0;
    unsigned char reserved[MAX_TEXTURES+1] = {0};
    f->layers = cache->layers;
    for (unsigned i = 1; i <= f->h.textures; ++i) {
        struct tile *t = &f->tiles[i];
        if (!t->width || !t->height || t->width > SIDE-2 || t->height > SIDE-2) return 0;
        if (p->entries[i].bytes) continue;
        unsigned prev = previous_tile(cache, i, p->entries[i].stamp);
        if (!prev || reserved[prev]) return 0;
        reserved[prev] = 1;
        const struct tile *old = &cache->tiles[prev];
        if (t->width != old->width || t->height != old->height || t->u != old->u || t->v != old->v)
            return 0;
        *t = *old;
    }
    for (unsigned i = 1; i <= f->h.textures; ++i) {
        if (!p->entries[i].bytes) continue;
        struct tile *t = &f->tiles[i];
        unsigned j = i;
        if (reserved[j] || cache->tiles[j].width != t->width || cache->tiles[j].height != t->height)
            for (j = 1; j <= MAX_TEXTURES; ++j)
                if (!reserved[j] && cache->tiles[j].width == t->width && cache->tiles[j].height == t->height) break;
        if (j <= MAX_TEXTURES) {
            reserved[j] = 1;
            const struct tile *old = &cache->tiles[j];
            t->layer = old->layer;
            t->x = old->x;
            t->y = old->y;
        } else {
            unsigned k = n++;
            while (k && f->tiles[missing[k-1]].height < t->height) {
                missing[k] = missing[k-1];
                --k;
            }
            missing[k] = i;
            t->x = 0;
        }
    }
    if (!n) return 1;
    uint16_t heights[MAX_LAYERS][SIDE] = {{0}};
    for (unsigned i = 1; i <= f->h.textures; ++i) {
        const struct tile *t = &f->tiles[i];
        if (!t->x) continue;
        if (t->layer >= f->layers || t->x > SIDE-1-t->width || !t->y || t->y > SIDE-1-t->height) return 0;
        for (unsigned u = t->x-1; u <= t->x+t->width; ++u) {
            uint16_t *h = &heights[t->layer][u];
            if (*h < t->y+t->height+1) *h = t->y+t->height+1;
        }
    }
    for (unsigned k = 0; k < n; ++k) {
        struct tile *t = &f->tiles[missing[k]];
        unsigned best = SIDE, w = t->width+2, h = t->height+2;
        for (unsigned l = 0; l < f->layers && best; ++l) {
            /* Sliding maximum across the padded width. */
            unsigned q[SIDE], first = 0, last = 0;
            for (unsigned x = 0; x < SIDE; ++x) {
                if (first < last && q[first]+w <= x) ++first;
                while (first < last && heights[l][q[last-1]] <= heights[l][x]) --last;
                q[last++] = x;
                unsigned y = heights[l][q[first]];
                if (x+1 >= w && y < best && y+h <= SIDE) {
                    t->x = x+2-w;
                    t->y = y+1;
                    t->layer = l;
                    best = y;
                }
            }
        }
        if (best == SIDE) return 0;
        for (unsigned x = t->x-1; x <= t->x+t->width; ++x) heights[t->layer][x] = best+h;
    }
    return 1;
}

static int can_update(const struct residency *cache, const struct tl_frame *f,
        const struct live_slot *p)
{
    uint32_t bytes = 0;
    if (p->error || p->used > LIVE_TEXTURE_BYTES || !f->layers ||
            f->layers > MAX_LAYERS || f->h.textures > MAX_TEXTURES) return 0;
    for (unsigned i = 1; i <= f->h.textures; ++i) {
        const struct tile *t = &f->tiles[i];
        const struct live_entry *e = &p->entries[i];
        if (!t->width || !t->height || t->width > SIDE-2 || t->height > SIDE-2 ||
                t->layer >= f->layers || !t->x || !t->y || t->x > SIDE-1-t->width ||
                t->y > SIDE-1-t->height || !e->stamp) return 0;
        if (e->bytes) {
            if (e->bytes != (t->width+2)*(t->height+2)*4 || e->bytes > p->used-bytes) return 0;
            bytes += e->bytes;
        } else {
            unsigned prev = previous_tile(cache, i, e->stamp);
            if (p->reset || cache->layers != f->layers || !prev ||
                    memcmp(t, &cache->tiles[prev], sizeof(*t))) return 0;
        }
    }
    return p->used == bytes;
}

static void remember(struct residency *cache, const struct tl_frame *f, const struct live_slot *p)
{
    cache->layers = f->layers;
    memcpy(cache->tiles, f->tiles, sizeof(f->tiles));
    for (unsigned i = 1; i <= MAX_TEXTURES; ++i)
        cache->stamp[i] = i <= f->h.textures ? p->entries[i].stamp : 0;
}
#endif
