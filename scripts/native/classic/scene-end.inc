extern LONG WINAPI NtDelayExecution(BOOLEAN alertable, LARGE_INTEGER *timeout);

/* A timeout may cancel pending work, never replay over a target that the
 * consumer has already started modifying. Keep rendering on Wine if the
 * channel fails or the EGL context is lost. */
static void direct_end(struct d3d_device *d)
{
    LONG status;
    DWORD start;
    UINT waits = 0;
    LARGE_INTEGER delay;
    if (!direct_device) return;
    if (d != direct_device || packet.head.draws < 2 || packet.target != d->target ||
            direct_owner != GetCurrentThreadId())
    {
        direct_abort();
        return;
    }
    live_publish();
    direct_marker(d);
    start = GetTickCount();
    for (;;)
    {
        status = InterlockedCompareExchange((LONG *)&mailbox->status, IDLE, IDLE);
        if (status == COMMITTING)
        {
            /* The scene passed validation and owns the destination. All
             * subsequent GL commands are ordered after this marker. */
            pending_commit = TRUE;
            pending_since = start;
            break;
        }
        if (status != PUBLISHED && status != RENDERING) break;
        if (GetTickCount() - start >= 250)
        {
            if (InterlockedCompareExchange((LONG *)&mailbox->status, CANCELLED, status) == status)
            {
                status = CANCELLED;
                break;
            }
            continue;
        }
        /* Relative time in 100 ns units. Back off for large uploads. */
        delay.QuadPart = waits++ < 12 ? -900 : -10000;
        if (NtDelayExecution(FALSE, &delay) < 0) Sleep(1);
    }
    BOOL committed = status == RETURNED || status == COMMITTING || status == FAILED_AFTER_DRAW;
    if (status == RETURNED || status == COMMITTING) retry_delay = retry_skip = 0;
    else direct_miss();
    direct_release(!committed);
    if (status == COMMITTING) return;
    if (status == RETURNED || status == REJECTED)
        InterlockedExchange((LONG *)&mailbox->status, REQUEST);
    else
        live_close();
}
