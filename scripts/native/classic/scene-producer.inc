/* Per-launch private channel. Never read a previous session or a development
 * mode file. Wine retains the first draw and can replay an uncommitted prefix. */
static BOOL stopped;
#include "scene-reclaim.inc"

static BOOL live_attach(void)
{
    char name[96];
    DWORD n;
    HANDLE file, section;
    if (mailbox) return scene_reclaim();
    if (stopped) return FALSE;
    stopped = TRUE;
    n = GetEnvironmentVariableA("PVZ_GL_CHANNEL", name, sizeof(name));
    if (!n || n >= sizeof(name)) return FALSE;
    file = CreateFileA(name, GENERIC_WRITE | GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE |
            FILE_SHARE_DELETE, NULL, OPEN_EXISTING, 0, NULL);
    if (file == INVALID_HANDLE_VALUE) return FALSE;
    section = GetFileSize(file, NULL) == sizeof(*mailbox)
            ? CreateFileMappingA(file, NULL, PAGE_READWRITE, 0, sizeof(*mailbox), NULL) : NULL;
    CloseHandle(file);
    if (!section) return FALSE;
    mailbox = MapViewOfFile(section, FILE_MAP_WRITE, 0, 0, sizeof(*mailbox));
    CloseHandle(section);
    if (!mailbox || mailbox->magic != SCENE_MAGIC ||
            InterlockedCompareExchange((LONG *)&mailbox->status, CONNECTED, IDLE) != IDLE)
    {
        live_close();
        return FALSE;
    }
    /* The next regular GL draw will unlink the mapping and enable writes.
     * No pixels are ever written to a named file. */
    return TRUE;
}

/* A software DirectDraw primary may still involve GPU draws inside Wine.
 * Publish only the dimensions of a known software presentation. */
void scene_present(struct ddraw_surface *surface)
{
    uint32_t canvas = list_empty(&surface->ddraw->d3ddevice_list)
            ? scene_canvas_id(surface->surface_desc.dwWidth, surface->surface_desc.dwHeight) : 0;
    if (!mailbox && (!canvas || !live_attach())) return;
    __atomic_store_n(&mailbox->software_canvas, canvas, __ATOMIC_RELEASE);
}
