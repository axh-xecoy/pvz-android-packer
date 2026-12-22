/* COMMITTING is irreversible, but the GL thread still owns the shared
 * storage. A busy slot costs one frame of acceleration, never a second
 * writer. Only RETURNED transfers ownership back to the producer. */
static BOOL pending_commit;
static DWORD pending_since;

static BOOL scene_reclaim(void)
{
    LONG status;
    if (!pending_commit) return TRUE;
    status = InterlockedCompareExchange((LONG *)&mailbox->status, REQUEST, RETURNED);
    if (status == COMMITTING && GetTickCount() - pending_since < 250) return FALSE;
    pending_commit = FALSE;
    if (status == RETURNED) return TRUE;
    live_close();
    return FALSE;
}
