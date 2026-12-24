/* Host-side scene atlas checks. No GL context required. */
#include <assert.h>
#include "scene.h"
#define PVZ_SCENE
#include "residency.h"

static struct residency old;
static struct tl_frame frame;
static struct live_slot slot;

int main(void)
{
    /* A full-width upload forces a second layer. Tile 2 is retained from
     * slot 1 with a changed index, including the one-texel padding. */
    frame.h.textures = 2;
    frame.tiles[2] = (struct tile){1,1,62,62,0,3,3};
    frame.tiles[1] = (struct tile){0,0,SIDE-2,SIDE-2,0,3,3};
    old.layers = 1;
    old.tiles[1] = frame.tiles[2];
    old.stamp[1] = slot.entries[2].stamp = 42;
    slot.entries[1].stamp = 43;
    slot.used = slot.entries[1].bytes = SIDE*SIDE*4;
    assert(keep_layout(&old, &frame, &slot));
    assert(frame.repack && frame.layers == 2 && frame.tiles[2].layer == 1);
    assert(can_update(&old, &frame, &slot));
    --slot.used;
    assert(!can_update(&old, &frame, &slot));
    ++slot.used;
    old.tiles[1].u = 1;
    assert(!can_update(&old, &frame, &slot));
    assert(!keep_layout(&old, &frame, &slot));
    old.tiles[1].u = 3;
    ++old.stamp[1];
    assert(!keep_layout(&old, &frame, &slot));
    --old.stamp[1];
    assert(keep_layout(&old, &frame, &slot) && frame.repack);
    /* A failed placement never allocates beyond the two-array budget. */
    old.layers = MAX_LAYERS;
    frame.h.textures = MAX_LAYERS+1;
    for (unsigned i=2;i<=MAX_LAYERS+1;i++) {
        old.tiles[i-1] = frame.tiles[i] = (struct tile){1,1,62,62,i-2,3,3};
        old.stamp[i-1] = slot.entries[i].stamp = i+40;
    }
    assert(!keep_layout(&old,&frame,&slot) && !frame.repack);
    frame.h.textures = 2;
    old.layers = 1;
    assert(keep_layout(&old,&frame,&slot) && frame.repack);
    remember(&old, &frame, &slot);
    slot.used = slot.entries[1].bytes = 0;
    assert(keep_layout(&old, &frame, &slot) && !frame.repack);
    assert(can_update(&old, &frame, &slot));
    slot.reset = 1;
    assert(!can_update(&old, &frame, &slot));
    return 0;
}
