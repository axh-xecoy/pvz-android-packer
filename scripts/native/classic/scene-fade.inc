/* During loading, several complete black + tiled image passes may share
 * one BeginScene/EndScene. Show the finished fade before the next clear
 * overwrites it. Never flip the game's surfaces or end its scene early. */
static void fade_begin(struct d3d_device *d)
{
    struct ddraw_surface *s = d->target, *primary = d->ddraw->primary;
    DWORD now;

    if (d->fade.expired) return;
    now = GetTickCount();
    if (!d->fade.started)
    {
        d->fade.started = TRUE;
        d->fade.start = now;
    }
    /* Limit recognition to startup. After that even the clock check goes away. */
    if (now - d->fade.start > 12000)
    {
        d->fade.expired = TRUE;
        return;
    }
    d->fade.active = d->version == 7 && d->hardware_device && !d->recording &&
            !(d->ddraw->cooperative_level & DDSCL_MULTITHREADED) &&
            primary && s && !s->draw_texture && !s->sub_resource_idx && !s->dc &&
            primary->surface_desc.dwWidth == s->surface_desc.dwWidth &&
            primary->surface_desc.dwHeight == s->surface_desc.dwHeight &&
            (s->surface_desc.ddsCaps.dwCaps & DDSCAPS_OFFSCREENPLAIN) &&
            scene_canvas(s->surface_desc.dwWidth, s->surface_desc.dwHeight);
    d->fade.target = s;
    d->fade.cleared = FALSE;
}

static void fade_draw(struct d3d_device *d, UINT type, DWORD fvf, const D3DTLVERTEX *v, UINT count)
{
    struct ddraw_surface *s = d->target;
    DWORD color, now;
    float right, bottom;
    if (type != D3DPT_TRIANGLESTRIP || fvf != D3DFVF_TLVERTEX || count != 4 ||
            !s || s != d->fade.target || d->recording || d->state != d->update_state) goto stop;
    color = v[0].color;
    if (color != v[1].color || color != v[2].color || color != v[3].color) goto stop;
    if (d->stateblock_state->textures[0])
    {
        if (!d->fade.cleared || (color & 0xffffff) != 0xffffff ||
                (d->fade.tiles && color != d->fade.color)) goto stop;
        d->fade.color = color;
        ++d->fade.tiles;
        return;
    }

    right = s->surface_desc.dwWidth - 0.5f;
    bottom = s->surface_desc.dwHeight - 0.5f;
    if (color != 0xff000000 || v[0].sx != -0.5f || v[0].sy != -0.5f ||
            v[1].sx != -0.5f || v[1].sy != bottom || v[2].sx != right ||
            v[2].sy != -0.5f || v[3].sx != right || v[3].sy != bottom) goto stop;

    /* The first black quad opens a pass. Opaque holds need no extra work. */
    if (d->fade.cleared && d->fade.tiles >= 2 && d->fade.color != 0xffffffff &&
            d->fade.color != d->fade.presented && !direct_device)
    {
        now = GetTickCount();
        if (now - d->fade.last > 8)
        {
            if (!d->ddraw->wined3d_swapchain || !d->ddraw->swapchain_window ||
                    d->ddraw->swapchain_window != GetForegroundWindow()) goto stop;
            sprite_flush();
            if (FAILED(ddraw_surface_update_frontbuffer(s, NULL, FALSE, 1)))
            {
                d->fade.expired = TRUE;
                goto stop;
            }
            d->fade.last = now;
            d->fade.presented = d->fade.color;
        }
    }
    d->fade.cleared = TRUE;
    d->fade.tiles = 0;
    return;
stop:
    d->fade.active = FALSE;
}
