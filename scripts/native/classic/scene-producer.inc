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
