/* Exercise the scene recognizer without Wine, Android or game resources. */
#include <assert.h>
#include <stddef.h>
#include "../ddraw-lab/scene.h"

typedef uint32_t UINT, DWORD;
typedef struct { float sx, sy; DWORD color; } D3DTLVERTEX;
enum { FALSE, TRUE, DDSCL_MULTITHREADED, DDSCAPS_OFFSCREENPLAIN,
       D3DPT_TRIANGLESTRIP = 5, D3DFVF_TLVERTEX = 0x1c4 };
#define FAILED(x) ((x) < 0)
static struct ddraw_surface {
    int draw_texture, sub_resource_idx, dc;
    struct { UINT dwWidth, dwHeight; struct { DWORD dwCaps; } ddsCaps; } surface_desc;
} target = {.surface_desc = {800, 600, {DDSCAPS_OFFSCREENPLAIN}}}, primary;
static struct { struct ddraw_surface *primary; int cooperative_level, wined3d_swapchain,
        swapchain_window; } dd = {&primary, 0, 1, 1};
static struct { int textures[1]; } state;
static struct d3d_device {
    struct ddraw_surface *target;
    struct {
        struct ddraw_surface *target;
        DWORD start, last, color, presented, tiles;
        int started, expired, active, cleared;
    } fade;
    int version, hardware_device, recording, state, update_state;
    __typeof__(dd) *ddraw;
    __typeof__(state) *stateblock_state;
} device = {.target = &target, .version = 7, .hardware_device = 1,
            .ddraw = &dd, .stateblock_state = &state}, *direct_device;
static DWORD now = 100;
static int presents, flushed, result;
static DWORD GetTickCount(void) { return now; }
static int GetForegroundWindow(void) { return 1; }
static void sprite_flush(void) { flushed++; }
static int ddraw_surface_update_frontbuffer(struct ddraw_surface *s, void *rect, int read, int interval)
{
    assert(s == &target && !rect && !read && interval == 1);
    assert(flushed == presents + 1);
    ++presents;
    return result;
}
#include "scene-fade.inc"

static void draw(DWORD rgba, int textured, int partial)
{
    D3DTLVERTEX v[] = {{-.5f, -.5f, rgba}, {-.5f, 599.5f, rgba},
            {799.5f, -.5f, rgba}, {799.5f, 599.5f, rgba}};
    if (partial) v[3].sx -= 1;
    state.textures[0] = textured;
    if (device.fade.active) fade_draw(&device, 5, 0x1c4, v, 4);
}
static void black(void) { draw(0xff000000, 0, 0); }
static void tiles(DWORD alpha)
{
    draw(alpha << 24 | 0xffffff, 1, 0);
    draw(alpha << 24 | 0xffffff, 1, 0);
}
int main(void)
{
    primary = target;
    fade_begin(&device);
    black(); tiles(128); black();
    assert(presents == 1);
    now += 16;
    tiles(128); black(); tiles(255); black();
    assert(presents == 1);
    tiles(64); black();
    assert(presents == 2);
    now += 16;
    tiles(32); draw(0xff000000, 0, 1);
    assert(presents == 2 && !device.fade.active);
    fade_begin(&device);
    black(); tiles(64); tiles(32); black();
    assert(presents == 2 && !device.fade.active);
    fade_begin(&device);
    black(); tiles(32); direct_device = &device; black(); direct_device = NULL;
    assert(presents == 2);
    result = -1;
    tiles(16); black();
    assert(presents == 3 && device.fade.expired && !device.fade.active);
    device.fade.expired = 0;
    now += 12001;
    fade_begin(&device);
    assert(device.fade.expired && !device.fade.active);
}
