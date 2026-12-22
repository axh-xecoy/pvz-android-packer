/* An outermost-call wall clock, sampled on the presenting thread only.
 * One frame in eight times the API, another times just the clock pair. */
#ifndef LAB_FRAME_H
#define LAB_FRAME_H
enum profile_group {
    PROFILE_DRAW, PROFILE_TEXTURE, PROFILE_STATE, PROFILE_SCENE,
    PROFILE_LOCK, PROFILE_BLIT, PROFILE_FLIP, PROFILE_COUNT
};
#ifdef FRAME_GAPS
#include "intervals.inc"
#endif
extern struct frame_clock {
    volatile LONG owner;
    UINT kind, busy;
    DWORD calls[PROFILE_COUNT];
    LONGLONG ticks[PROFILE_COUNT];
#ifdef FRAME_GAPS
    UINT sparse, draws, begins, ends;
    LONGLONG begin, end, marks[32];
    struct interval_probe probe;
    BOOL begin_call;
    LONGLONG wall[6], cpu[6], clock_cost;
    UINT stamps;
#endif
} frame_clock;

void profile_present(void);

static inline LONGLONG profile_now(void)
{
    LARGE_INTEGER t;
    QueryPerformanceCounter(&t);
    return t.QuadPart;
}

#ifdef FRAME_GAPS
/* GetThreadTimes reports 100 ns units independently of QPC frequency.
 * Reject missing marks. Keep the clock-call cost for cross-checks. */
static inline void profile_cpu(UINT index)
{
    FILETIME created, exited, kernel, user;
    LONGLONG start = profile_now();
    if (!GetThreadTimes(GetCurrentThread(), &created, &exited, &kernel, &user)) return;
    frame_clock.wall[index] = profile_now();
    frame_clock.clock_cost += frame_clock.wall[index] - start;
    frame_clock.cpu[index] = ((LONGLONG)kernel.dwHighDateTime << 32) + kernel.dwLowDateTime
            + ((LONGLONG)user.dwHighDateTime << 32) + user.dwLowDateTime;
    frame_clock.stamps |= 1u << index;
}

/* On a separate frame, mark API entry just once per 128 draws. */
static inline void profile_mark(UINT event)
{
    UINT i;
    if (frame_clock.owner != (LONG)GetCurrentThreadId()) return;
    if (frame_clock.sparse == 2)
    {
        if (event == 1) { ++frame_clock.begins; profile_cpu(1); }
        else if (event == 2) { ++frame_clock.ends; profile_cpu(4); }
        else
        {
            i = frame_clock.draws++;
            if (i == 128 || i == 256) profile_cpu(i == 128 ? 2 : 3);
        }
        return;
    }
    if (event == 1) { ++frame_clock.begins; frame_clock.begin = profile_now(); }
    else if (event == 2) { ++frame_clock.ends; frame_clock.end = profile_now(); }
    else
    {
        i = frame_clock.draws++;
        if (!(i % 128) && i < 4096) frame_clock.marks[i / 128] = profile_now();
    }
}
#endif

static inline LONGLONG profile_enter(void)
{
    if (frame_clock.owner != (LONG)GetCurrentThreadId() || !frame_clock.kind || frame_clock.busy)
        return 0;
    frame_clock.busy = TRUE;
    return frame_clock.kind == 1 ? profile_now() : -1;
}

static inline void profile_leave(enum profile_group group, LONGLONG start)
{
    LONGLONG end;
    if (start == -1) start = profile_now();
    end = profile_now();
#ifdef FRAME_GAPS
    if (frame_clock.kind == 1)
        interval_add(&frame_clock.probe, group, frame_clock.begin_call, start, end);
    frame_clock.begin_call = FALSE;
#endif
    frame_clock.ticks[group] += end - start;
    ++frame_clock.calls[group];
    frame_clock.busy = FALSE;
}
#endif

#ifdef FRAME_IMPLEMENTATION
struct frame_clock frame_clock;

#ifdef FRAME_GAPS
static void profile_append(const char *name, char *line, UINT len)
{
    DWORD n;
    HANDLE out = CreateFileA(name, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE,
            NULL, OPEN_ALWAYS, 0, NULL);
    line[len++] = '\n';
    if (out != INVALID_HANDLE_VALUE) { WriteFile(out, line, len, &n, NULL); CloseHandle(out); }
}

static void profile_details(UINT seq, UINT mode, DWORD hz, DWORD elapsed)
{
    char line[1536];
    UINT i, len;
    struct interval_probe *p = &frame_clock.probe;
    if (frame_clock.kind == 1 && p->began == 1 && p->draws >= 257)
    {
        len = wsprintfA(line, "%u,%u,%lu,%lu,%u", seq, mode, hz, elapsed, p->draws);
        for (i = 0; i < 2; ++i)
        {
            struct interval_bucket *b = &p->buckets[i];
            len += wsprintfA(line+len, ",%u,%lu,%lu,%lu,%u,%u,%u,%lu,%u,%u",
                    b->calls, (DWORD)b->inside, (DWORD)b->outside, (DWORD)b->longest,
                    b->after_draw, b->before, b->after, (DWORD)b->slowest, b->slow_group, b->slow_draw);
        }
        profile_append("C:\\intervals.csv", line, len);
        len = wsprintfA(line, "%u,%u,%lu", seq, mode, hz);
        for (i = 0; i < 128; ++i)
            len += wsprintfA(line+len, ",%u", p->after[i]);
        profile_append("C:\\positions.csv", line, len);
    }
    if (frame_clock.sparse == 2 && frame_clock.begins == 1 && frame_clock.ends == 1 &&
            frame_clock.stamps == 63)
    {
        len = wsprintfA(line, "%u,%u,%lu,%lu,%u,%lu", seq, mode, hz, elapsed,
                frame_clock.draws, (DWORD)frame_clock.clock_cost);
        for (i = 1; i < 6; ++i)
            len += wsprintfA(line+len, ",%lu,%lu", (DWORD)(frame_clock.wall[i]-frame_clock.wall[i-1]),
                    (DWORD)(frame_clock.cpu[i]-frame_clock.cpu[i-1]));
        profile_append("C:\\thread.csv", line, len);
    }
}
#endif

void profile_present(void)
{
    static LONGLONG last;
    static UINT seq, mode;
    static LARGE_INTEGER freq;
    static char buffer[4096];
    static DWORD used;
    UINT i, next;
    LONG tid = GetCurrentThreadId();
    LONGLONG t;
    DWORD n;
    HANDLE out;
    if (!frame_clock.owner)
        InterlockedCompareExchange(&frame_clock.owner, tid, 0);
    if (frame_clock.owner != tid || frame_clock.busy) return;
    t = profile_now();
#ifdef FRAME_GAPS
    if (frame_clock.sparse == 2) profile_cpu(5);
#endif
    if (!freq.QuadPart && !QueryPerformanceFrequency(&freq)) return;
    next = lab.mode;
#ifdef FRAME_BATCH
    if (lab.batch) next = 10 + lab.batch;
#endif
#ifdef FRAME_DIRECT
    if (live_mode >= 3) next = 30 + live_mode;
#endif
    if (last && t > last && t - last < 0xffffffffLL && mode == next)
    {
#ifdef FRAME_GAPS
        profile_details(seq, mode, freq.LowPart, (DWORD)(t-last));
        if (frame_clock.sparse == 1 && frame_clock.begins == 1 && frame_clock.ends == 1 &&
                frame_clock.draws && frame_clock.draws <= 4096)
        {
            char line[768];
            UINT len = wsprintfA(line, "%u,%u,%lu,%u,%lu,%lu,%lu", seq, mode, freq.LowPart,
                    frame_clock.draws, (DWORD)(t-last), (DWORD)(frame_clock.begin-last),
                    (DWORD)(frame_clock.end-last));
            for (i = 0; i < frame_clock.draws; i += 128)
                len += wsprintfA(line + len, ",%lu", (DWORD)(frame_clock.marks[i/128]-last));
            line[len++] = '\n';
            out = CreateFileA("C:\\gaps.csv", FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE,
                    NULL, OPEN_ALWAYS, 0, NULL);
            if (out != INVALID_HANDLE_VALUE) { WriteFile(out, line, len, &n, NULL); CloseHandle(out); }
        }
#endif
        used += wsprintfA(buffer + used, "%u,%u,%u,%lu,%lu", seq, mode,
                frame_clock.kind, freq.LowPart, (DWORD)(t - last));
        for (i = 0; i < PROFILE_COUNT; ++i)
            used += wsprintfA(buffer + used, ",%lu,%lu", frame_clock.calls[i], (DWORD)frame_clock.ticks[i]);
        buffer[used++] = '\n';
        if (!(seq % 8) || used > sizeof(buffer) - 512)
        {
            out = CreateFileA("C:\\phase.csv", FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE,
                    NULL, OPEN_ALWAYS, 0, NULL);
            if (out != INVALID_HANDLE_VALUE)
            {
                WriteFile(out, buffer, used, &n, NULL);
                CloseHandle(out);
            }
            used = 0;
        }
    }
    mode = next;
    ++seq;
#ifdef FRAME_GAPS
    frame_clock.sparse = seq % 8 == 4 ? 1 : seq % 8 == 5 ? 2 : 0;
    frame_clock.stamps = 0;
    frame_clock.clock_cost = 0;
    if (frame_clock.sparse == 2) profile_cpu(0);
    frame_clock.begins = frame_clock.ends = frame_clock.draws = 0;
#endif
    frame_clock.kind = seq % 8 == 2 ? 1 : seq % 8 == 6 ? 2 : 0;
    memset(frame_clock.calls, 0, sizeof(frame_clock.calls));
    memset(frame_clock.ticks, 0, sizeof(frame_clock.ticks));
    last = profile_now();
#ifdef FRAME_GAPS
    if (frame_clock.kind == 1)
        frame_clock.probe = (struct interval_probe){.previous=last, .previous_group=PROFILE_FLIP};
#endif
}
#endif
