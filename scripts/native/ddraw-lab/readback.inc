/* Test DLL only. The two mappings keep a snapshot private until fully copied.
 * Serialize transitions under WineD3D's mutex, including faults on another thread. */
static struct ddraw_surface *pending;
static BYTE *visible, *writer;
static void *handler;
static DWORD capacity, armed, accesses, forced, cross_thread, owner, failures, checked;
static BOOL exposed, copying, disabled;

static void release_views(void)
{
    if (visible) UnmapViewOfFile(visible);
    if (writer) UnmapViewOfFile(writer);
    visible = writer = NULL;
    capacity = 0;
}

void lab_shutdown(void)
{
    if (handler) RemoveVectoredExceptionHandler(handler);
    handler = NULL;
    release_views();
}

static LONG CALLBACK lab_access(EXCEPTION_POINTERS *ep)
{
    EXCEPTION_RECORD *ex = ep->ExceptionRecord;
    struct wined3d_map_desc map;
    struct wined3d_resource *resource;
    DWORD old;
    LONG result = EXCEPTION_CONTINUE_SEARCH;

    if (ex->ExceptionCode != EXCEPTION_ACCESS_VIOLATION || ex->NumberParameters < 2 ||
            ex->ExceptionInformation[0] || !visible ||
            ex->ExceptionInformation[1] - (ULONG_PTR)visible >= capacity)
        return result;

    wined3d_mutex_lock();
    if (!pending || copying || ex->ExceptionInformation[1] - (ULONG_PTR)visible >= capacity)
        goto done;
    if (exposed)
    {
        result = EXCEPTION_CONTINUE_EXECUTION;
        goto done;
    }

    copying = TRUE;
    resource = wined3d_texture_get_resource(ddraw_surface_get_default_texture(pending, DDRAW_SURFACE_READ));
    if (!ddraw_surface_is_lost(pending) && SUCCEEDED(wined3d_resource_map(resource,
            pending->sub_resource_idx, &map, NULL, wined3dmapflags_from_ddrawmapflags(
            DDLOCK_WAIT | DDLOCK_READONLY))))
    {
        BOOL valid = map.data && map.row_pitch == pending->surface_desc.lPitch;
        if (valid) memcpy(writer, map.data, capacity);
        if (SUCCEEDED(wined3d_resource_unmap(resource, pending->sub_resource_idx)) && valid &&
                VirtualProtect(visible, capacity, PAGE_READONLY, &old))
        {
            exposed = TRUE;
            ++accesses;
            if (GetCurrentThreadId() != owner) ++cross_thread;
            result = EXCEPTION_CONTINUE_EXECUTION;
        }
    }
    copying = FALSE;
    if (result != EXCEPTION_CONTINUE_EXECUTION)
    {
        ++failures;
        disabled = TRUE;
    }
    /* A real reader gets the original eager mapping on subsequent locks. */
    if (lab.mode != LAB_CONTROL) disabled = TRUE;
done:
    wined3d_mutex_unlock();
    return result;
}

static BOOL lab_lock(struct ddraw_surface *s, const RECT *r, DWORD flags)
{
    const DDSURFACEDESC2 *d = &s->surface_desc;
    const DWORD required = DDSCAPS_3DDEVICE | DDSCAPS_VIDEOMEMORY | DDSCAPS_OFFSCREENPLAIN;
    DWORD bytes, old;
    HANDLE section;

    if (!(lab.mode & LAB_GPU) || pending || disabled || s->dc || s->draw_texture ||
            flags != (DDLOCK_WAIT | DDLOCK_READONLY) || r || ddraw_surface_is_lost(s) ||
            (d->ddsCaps.dwCaps & required) != required ||
            (d->ddsCaps.dwCaps & (DDSCAPS_SYSTEMMEMORY | DDSCAPS_TEXTURE | DDSCAPS_FLIP)) ||
            !(d->dwFlags & DDSD_PITCH) || (d->dwFlags & DDSD_LPSURFACE) ||
            d->dwWidth < 640 || d->dwHeight < 400 || d->dwWidth > 4096 || d->dwHeight > 4096 ||
            d->ddpfPixelFormat.dwRGBBitCount != 32 || d->lPitch != d->dwWidth * 4)
        return FALSE;

    bytes = d->lPitch * d->dwHeight;
    if (bytes != capacity)
    {
        release_views();
        section = CreateFileMappingA(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE, 0, bytes, NULL);
        if (!section) goto fail;
        writer = MapViewOfFile(section, FILE_MAP_WRITE, 0, 0, bytes);
        visible = MapViewOfFile(section, FILE_MAP_READ, 0, 0, bytes);
        CloseHandle(section);
        if (!visible || !writer || !VirtualProtect(visible, bytes, PAGE_NOACCESS, &old)) goto fail;
        if (!handler) handler = AddVectoredExceptionHandler(1, lab_access);
        if (!handler) goto fail;
        capacity = bytes;
    }
    owner = GetCurrentThreadId();
    pending = s;
    ++armed;
    return TRUE;
fail:
    release_views();
    ++failures;
    disabled = TRUE;
    return FALSE;
}

static void lab_unlock(void)
{
    DWORD old;
    pending = NULL;
    if (exposed && !VirtualProtect(visible, capacity, PAGE_NOACCESS, &old))
    {
        ++failures;
        disabled = TRUE;
        release_views();
    }
    exposed = FALSE;
}

/* Positive control. Compare every byte to the unmodified CPU mapping. */
static DWORD WINAPI lab_touch(void *p)
{
    return *(volatile BYTE *)p;
}

static void lab_control(void)
{
    struct wined3d_map_desc m;
    struct wined3d_resource *resource;
    HANDLE thread;
    if (!forced && (thread = CreateThread(NULL, 0, lab_touch, visible, 0, NULL)))
    {
        WaitForSingleObject(thread, INFINITE);
        CloseHandle(thread);
    }
    else lab_touch(visible);
    wined3d_mutex_lock();
    ++forced;
    resource = wined3d_texture_get_resource(ddraw_surface_get_default_texture(pending, DDRAW_SURFACE_READ));
    if (SUCCEEDED(wined3d_resource_map(resource, pending->sub_resource_idx, &m, NULL,
            wined3dmapflags_from_ddrawmapflags(DDLOCK_WAIT | DDLOCK_READONLY))))
    {
        if (m.row_pitch == pending->surface_desc.lPitch && !memcmp(visible, m.data, capacity)) ++checked;
        wined3d_resource_unmap(resource, pending->sub_resource_idx);
    }
    if (checked != forced) disabled = TRUE;
    wined3d_mutex_unlock();
}

static void lab_frame(void)
{
    static DWORD last;
    char mode = 0, buf[512];
    DWORD n, t = GetTickCount();
    HANDLE file;
    int len;
    if (t - last < 500) return;
    last = t;
    file = CreateFileA("C:\\trial.mode", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE,
            NULL, OPEN_EXISTING, 0, NULL);
    if (file != INVALID_HANDLE_VALUE)
    {
        ReadFile(file, &mode, 1, &n, NULL);
        CloseHandle(file);
    }
    lab.mode = (mode >= '0' && mode <= '7') || mode == '9' ? mode - '0' : 0;
    len = wsprintfA(buf, "%lu m=%u armed=%lu hits=%lu forced=%lu cross=%lu checked=%lu fail=%lu off=%u "
            "draw=%u reuse=%u wrap=%u stream=%u decl=%u prim=%u rt=%u rs=%u tex=%u sampler=%u\n",
            t, lab.mode, armed, accesses, forced, cross_thread, checked, failures, disabled, lab.draws,
            lab.reuse, lab.wraps, lab.stream, lab.decl, lab.primitive, lab.rt, lab.rs, lab.tex, lab.sampler);
    file = CreateFileA("C:\\trial.log", FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE,
            NULL, OPEN_ALWAYS, 0, NULL);
    if (file != INVALID_HANDLE_VALUE)
    {
        WriteFile(file, buf, len, &n, NULL);
        CloseHandle(file);
    }
}
