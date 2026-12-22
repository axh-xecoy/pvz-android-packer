/* CPU-only checks of the actual queue and padding functions in atlas.inc. */
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

typedef unsigned int UINT;
typedef uint32_t DWORD;
typedef unsigned char BYTE;
typedef int BOOL;
#define TRUE 1
#define FALSE 0
enum { WINED3D_TSS_TEXCOORD_INDEX, WINED3D_TSS_TEXTURE_TRANSFORM_FLAGS };
enum { WINED3D_RS_WRAP0 };
enum { WINED3DFMT_B8G8R8A8_UNORM, WINED3DFMT_B8G8R8X8_UNORM, WINED3DFMT_B4G4R4A4_UNORM,
    WINED3DFMT_B4G4R4X4_UNORM, WINED3DFMT_B5G5R5A1_UNORM, WINED3DFMT_B5G6R5_UNORM };
typedef enum { D3DPT_TRIANGLELIST = 4, D3DPT_TRIANGLESTRIP, D3DPT_TRIANGLEFAN } D3DPRIMITIVETYPE;
struct wined3d_texture { UINT refs; };
struct wined3d_stateblock_state {
    struct wined3d_texture *textures[2];
    UINT texture_states[1][2], rs[1];
};
struct d3d_device {
    UINT version;
    struct wined3d_stateblock_state *stateblock_state;
    struct sprite_lab *sprites;
};
struct sprite_tile { struct wined3d_texture *page; UINT x, y, w, h, address, format, reason; };
struct ddraw_surface { struct sprite_tile sprite_tile; UINT sprite_stamp; };
static struct sprite_tile tile;
static struct { UINT batch, offered, accepted, fvf, type, atlas, reclaimed, outside,
        page_change, raw_change, layout_change, rebuilds; } lab;
static BOOL lab_check_state(struct d3d_device *d) { return d->version == 7; }
static void wined3d_texture_incref(struct wined3d_texture *t) { ++t->refs; }
static struct sprite_tile *sprite_lookup(struct d3d_device *d, struct wined3d_texture *t)
{
    assert(t == d->stateblock_state->textures[0]);
    return &tile;
}
static void sprite_flush(void);
static void sprite_destroy(struct d3d_device *d);
#define LAB_ATLAS_TEST
#include "atlas.inc"

static void sprite_destroy(struct d3d_device *d)
{
    assert(!d->sprites->count);
    free(d->sprites);
    d->sprites = NULL;
}

static UINT flushes;
static void sprite_flush(void)
{
    if (!queued) return;
    struct sprite_lab *b = queued->sprites;
    assert(b->count && b->count <= BATCH_LIMIT && b->binding->refs == 1);
    --b->binding->refs;
    b->binding = NULL;
    b->count = 0;
    queued = NULL;
    ++flushes;
}

static void test_reclaim(struct sprite_lab *b, struct wined3d_texture *page)
{
    struct ddraw_surface s = {0};
    UINT x, y;
    active_atlas = b;
    atlas_serial = 3;
    for (UINT i = 0; i < FREE_TILES * 2; ++i)
    {
        s.sprite_tile = (struct sprite_tile){page, 13, 27, 32, 64, 0, 4, 0};
        s.sprite_stamp = atlas_serial;
        sprite_invalidate(&s);
        sprite_invalidate(&s);
        assert(!s.sprite_stamp && !s.sprite_tile.page && b->allocated == 1);
        assert(!sprite_reclaim(b, 32, 64, 5, &x, &y));
        assert(!sprite_reclaim(b, 96, 64, 4, &x, &y)); /* Same bucket. */
        assert(sprite_reclaim(b, 32, 64, 4, &x, &y) == page && x == 12 && y == 26);
        assert(!sprite_reclaim(b, 32, 64, 4, &x, &y));
    }
    s.sprite_tile = (struct sprite_tile){page, 13, 27, 32, 64, 0, 4, 0};
    s.sprite_stamp = atlas_serial - 1;
    sprite_invalidate(&s);
    assert(!sprite_reclaim(b, 32, 64, 4, &x, &y));
    active_atlas = NULL;
}

static void test_rebuild(struct d3d_device *d)
{
    struct sprite_lab *b = d->sprites;
    active_atlas = b;
    atlas_serial = 42;
    lab.batch = 15;
    b->full = TRUE;
    b->shelves.bottom = WIDE_SIDE;
    b->allocated = b->buckets[0] = 1;
    for (UINT i = 0; i < 3; ++i)
    {
        assert(atlas_serial == 42);
        b->lookups = 1796;
        b->misses = 327;
        sprite_begin(d);
    }
    assert(atlas_serial == 43 && b->cooling && !b->full && !b->shelves.bottom);
    assert(!b->allocated && !b->buckets[0]);
    for (UINT i = 0; i < 120; ++i)
    {
        b->full = TRUE;
        b->lookups = 512;
        b->misses = 128;
        sprite_begin(d);
    }
    assert(atlas_serial == 43 && b->cooling && lab.rebuilds == 1);
    for (UINT i = 0; i < 60; ++i)
    {
        b->lookups = 512;
        sprite_begin(d);
    }
    assert(!b->cooling && !b->pressure);
    active_atlas = NULL;
}

static void test_shelves(void)
{
    struct sprite_shelves s = {0};
    UINT x, y;
    assert(!sprite_pack(&s, WIDE_SIDE + 1, 1, &x, &y));
    assert(sprite_pack(&s, 3078, 130, &x, &y) && !x && !y);
    assert(sprite_pack(&s, 1026, 130, &x, &y) && !x && y == 130);
    assert(sprite_pack(&s, 130, 130, &x, &y) && x == 3078 && !y);
    assert(sprite_pack(&s, WIDE_SIDE, WIDE_SIDE - 260, &x, &y) && y == 260);
    assert(!sprite_pack(&s, WIDE_SIDE, 1, &x, &y));
    assert(sprite_pack(&s, 888, 130, &x, &y) && x == 3208 && !y);
    memset(&s, 0, sizeof(s));
    for (UINT i = 0; i < 128; ++i)
        assert(sprite_pack(&s, WIDE_SIDE, 1, &x, &y) && !x && y == i);
    assert(!sprite_pack(&s, 1, 1, &x, &y));
}

int main(void)
{
    BYTE src[] = {1,2,0, 3,4,0}, pixels[16];
    const BYTE clamp[] = {1,1,2,2, 1,1,2,2, 3,3,4,4, 3,3,4,4};
    const BYTE wrap[] = {4,3,4,3, 2,1,2,1, 4,3,4,3, 2,1,2,1};
    struct wined3d_texture textures[3] = {0};
    struct wined3d_stateblock_state state = {.textures = {textures}};
    struct d3d_device d = {7, &state, NULL};
    float v[4][8] = {{0}, {1}, {2}, {3}};
    UINT expected[] = {0,1,2,2,1,3, 0,1,2,0,2,3};
    BYTE colors[8] = {0x21, 0x43, 0xfe, 0xdc};
    sprite_bgra(colors, 2, WINED3DFMT_B4G4R4A4_UNORM);
    assert(!memcmp(colors, (BYTE[]){17,34,51,68,238,255,204,221}, 8));
    sprite_bgra(colors, 2, WINED3DFMT_B8G8R8X8_UNORM);
    assert(colors[3] == 255 && colors[7] == 255);
    memcpy(colors, (BYTE[]){0xe0, 7, 31, 0xf8}, 4);
    sprite_bgra(colors, 2, WINED3DFMT_B5G6R5_UNORM);
    assert(!memcmp(colors, (BYTE[]){0,255,0,255,255,0,255,255}, 8));

    pad_image(pixels, src, 3, 2, 2, 1, FALSE, FALSE);
    assert(!memcmp(pixels, clamp, 16));
    pad_image(pixels, src, 3, 2, 2, 1, TRUE, TRUE);
    assert(!memcmp(pixels, wrap, 16));

    lab.batch = 2;
    tile = (struct sprite_tile){textures + 2, 128, 256, 32, 64, 0, 4, 0};
    v[1][6] = v[2][7] = 1;
    assert(sprite_queue(&d, D3DPT_TRIANGLESTRIP, 0x1c4, (BYTE *)v, 4, 32));
    state.textures[0] = textures + 1;
    assert(sprite_queue(&d, D3DPT_TRIANGLEFAN, 0x1c4, (BYTE *)v, 4, 32));
    assert(!flushes && d.sprites->count == 12);
    for (UINT i = 0; i < 12; i++)
    {
        float copy[8];
        memcpy(copy, d.sprites->vertices + i * 32, 32);
        assert(!memcmp(copy, v[expected[i]], 24));
        assert(copy[6] == (128 + v[expected[i]][6] * 32) / PAGE_SIDE);
        assert(copy[7] == (256 + v[expected[i]][7] * 64) / PAGE_SIDE);
    }
    v[0][6] = -0.1f;
    assert(sprite_queue(&d, D3DPT_TRIANGLELIST, 0x1c4, (BYTE *)v, 3, 32));
    assert(flushes == 1 && d.sprites->binding == textures + 1);
    assert(!memcmp(d.sprites->vertices, v, 96));
    sprite_flush();
    state.textures[1] = textures;
    assert(!sprite_queue(&d, D3DPT_TRIANGLELIST, 0x1c4, (BYTE *)v, 3, 32));
    state.textures[1] = NULL;
    ((BYTE *)v)[16] = 0x7f; /* Unequal red/blue in diffuse, then specular. */
    assert(!sprite_queue(&d, D3DPT_TRIANGLELIST, 0x1c4, (BYTE *)v, 3, 32));
    ((BYTE *)v)[16] = 0;
    ((BYTE *)v)[22] = 0x80;
    assert(!sprite_queue(&d, D3DPT_TRIANGLELIST, 0x1c4, (BYTE *)v, 3, 32));
    ((BYTE *)v)[22] = 0;
    assert(!sprite_queue(&d, D3DPT_TRIANGLELIST, 0x1c4, (BYTE *)v, 4, 32));
    for (UINT i = 0; i < BATCH_LIMIT / 3 + 1; i++)
        assert(sprite_queue(&d, D3DPT_TRIANGLELIST, 0x1c4, (BYTE *)v, 3, 32));
    assert(flushes == 3 && d.sprites->count == 3);
    sprite_flush();
    assert(!textures[0].refs && !textures[1].refs && !textures[2].refs);
    test_reclaim(d.sprites, textures);
    lab.batch = 6;
    v[0][6] = 0;
    assert(sprite_queue(&d, D3DPT_TRIANGLEFAN, 0x1c4, (BYTE *)v, 4, 32));
    memcpy(v[0], d.sprites->vertices, 32);
    assert(v[0][6] == 128.0f / WIDE_SIDE && v[0][7] == 256.0f / PAGE_SIDE);
    lab.batch = 9;
    v[0][6] = v[0][7] = 0;
    assert(sprite_queue(&d, D3DPT_TRIANGLEFAN, 0x1c4, (BYTE *)v, 4, 32));
    memcpy(v[0], d.sprites->vertices, 32);
    assert(v[0][6] == 128.0f / WIDE_SIDE && v[0][7] == 256.0f / WIDE_SIDE);
    sprite_flush();
    test_shelves();
    lab.batch = 14;
    for (UINT i = 0; i < 21; ++i)
        assert(sprite_queue(&d, D3DPT_TRIANGLESTRIP, 0x1c4, (BYTE *)v, 4, 32));
    assert(d.sprites->count == 126 && d.sprites->count * 32 <= 4096);
    assert(sprite_queue(&d, D3DPT_TRIANGLESTRIP, 0x1c4, (BYTE *)v, 4, 32));
    assert(d.sprites->count == 6);
    for (UINT i = 0; i < 4; ++i) ((BYTE *)v[i])[19] = 127;
    assert(sprite_queue(&d, D3DPT_TRIANGLESTRIP, 0x1c4, (BYTE *)v, 4, 32));
    assert(d.sprites->count == 6 && d.sprites->vertices[19] == 127);
    sprite_flush();
    test_rebuild(&d);
    free(d.sprites);
    return 0;
}
