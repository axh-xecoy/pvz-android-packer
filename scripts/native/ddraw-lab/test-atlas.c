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
struct sprite_tile { struct wined3d_texture *page; UINT x, y, w, h, address; };
static struct sprite_tile tile;
static struct { UINT batch, offered, accepted, fvf, type, atlas; } lab;
static BOOL lab_check_state(struct d3d_device *d) { return d->version == 7; }
static void wined3d_texture_incref(struct wined3d_texture *t) { ++t->refs; }
static struct sprite_tile *sprite_lookup(struct d3d_device *d, struct wined3d_texture *t)
{
    assert(t == d->stateblock_state->textures[0]);
    return &tile;
}
static void sprite_flush(void);
#define LAB_ATLAS_TEST
#include "atlas.inc"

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

    pad_image(pixels, src, 3, 2, 2, 1, FALSE, FALSE);
    assert(!memcmp(pixels, clamp, 16));
    pad_image(pixels, src, 3, 2, 2, 1, TRUE, TRUE);
    assert(!memcmp(pixels, wrap, 16));

    lab.batch = 2;
    tile = (struct sprite_tile){textures + 2, 128, 256, 32, 64, 0};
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
    free(d.sprites);
    return 0;
}
