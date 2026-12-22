/* Exercise the Wine-side cache guards without a live device. */
#include <assert.h>
#include <string.h>
#include "live.h"
typedef unsigned int DWORD, UINT, D3DRENDERSTATETYPE;
typedef unsigned char BYTE;
typedef uintptr_t UINT_PTR;
typedef int BOOL;
enum { FALSE, TRUE, DDSCL_MULTITHREADED };
enum { D3DRENDERSTATE_SRCBLEND, D3DRENDERSTATE_DESTBLEND,
       D3DRENDERSTATE_ALPHABLENDENABLE, D3DRENDERSTATE_ZENABLE };
struct wined3d_texture { int unused; };
struct ddraw_surface {
    UINT live_stamp, dc, is_lost, palette, draw_texture;
    struct wined3d_texture *wined3d_texture;
};
struct state { struct wined3d_texture *textures[1]; DWORD rs[4]; };
struct draw { UINT cooperative_level; };
struct d3d_device { struct state *stateblock_state; struct ddraw_surface *target; struct draw *ddraw; };
static struct d3d_device *direct_device;
static UINT held, live_mode;
static struct { UINT cached, noop; } lab;
static struct {
    struct tl_header head;
    UINT hint[2048], barrier;
    struct wined3d_texture *ids[MAX_TEXTURES];
    struct ddraw_surface *target;
    struct tl_draw draws[MAX_DRAWS];
    struct tl_vertex vertices[MAX_VERTICES];
} packet;
static struct { struct live_entry entries[2]; } slot, *mailbox = &slot;
static DWORD GetCurrentThreadId(void) { return 11; }
static BOOL lab_check_state(struct d3d_device *d) { return d == direct_device; }
static UINT wined3d_render_state_from_ddraw(UINT s) { return s; }
#include "direct_cache.inc"

int main(void)
{
    struct wined3d_texture tex = {0};
    struct ddraw_surface surface = {.live_stamp = 9, .wined3d_texture = &tex}, target = {0};
    struct state state = {{&tex}, {5,6,1,0}};
    struct draw draw = {0};
    struct d3d_device d = {&state, &target, &draw};
    struct tl_vertex input[4] = {{.x = 13}, {.u = 1}, {.y = 5}, {.diffuse = 0xff442211}};
    const BYTE *src = (const BYTE *)input;
    direct_device = &d;
    direct_owner = 11;
    live_mode = 6;
    assert(!direct_unchanged(&d,0,5));
    live_mode = 7;
    assert(direct_unchanged(&d,0,5));
    assert(!direct_unchanged(&d,0,6) && !direct_unchanged(&d,99,5));
    draw.cooperative_level = DDSCL_MULTITHREADED;
    assert(!direct_unchanged(&d,0,5));
    draw.cooperative_level = 0;
    direct_owner = 12;
    assert(!direct_unchanged(&d,0,5) && lab.noop == 1);

    held = 1;
    packet.ids[0] = &tex;
    packet.target = &target;
    packet.head.draws = 2;
    packet.draws[0] = (struct tl_draw){5,0x1c4,4,1,23,45,0,0};
    packet.draws[1] = (struct tl_draw){5,0x1c4,4,2,46,78,3,1};
    bound_surface[0] = &surface;
    slot.entries[1].stamp = 9;
    assert(!direct_cached(&d,5,src,4)); /* sampler barrier */
    packet.barrier = 1;
    assert(direct_cached(&d,5,src,4));
    assert(packet.draws[2].width == 23 && packet.draws[2].height == 45);
    assert(packet.draws[2].state == 3 && packet.draws[2].barrier == 1);
    assert(!memcmp(packet.vertices,input,sizeof(input)));
    surface.live_stamp = 10;
    assert(!direct_cached(&d,5,src,4));
    surface.live_stamp = 9;
    surface.dc = 1;
    assert(!direct_cached(&d,5,src,4));
    surface.dc = 0;
    assert(!direct_cached(&d,5,src,MAX_VERTICES));
    packet.ids[0] = NULL;
    assert(!direct_cached(&d,5,src,4));
    assert(packet.head.draws == 3 && packet.head.vertices == 4 && lab.cached == 1);
    return 0;
}
