/* Deterministic producer tests. No Android device, Wine or game assets. */
#include <assert.h>
#include "../ddraw-lab/scene.h"

#define WINAPI
enum { FALSE, TRUE };
typedef int BOOL, BOOLEAN;
typedef uint32_t DWORD, UINT;
typedef int32_t LONG;
typedef struct { int64_t QuadPart; } LARGE_INTEGER;
static struct { LONG status; } slot, *mailbox;
static struct d3d_device { int target; } device, *direct_device;
static struct { struct tl_header head; int target; } packet;
static DWORD now, direct_owner, retry_delay, retry_skip;
static int result, race, replayed, released, misses, waits, finish_at;

static DWORD GetTickCount(void) { return now; }
static DWORD GetCurrentThreadId(void) { return 1; }
static void live_close(void) { mailbox = NULL; }
static void live_publish(void) { slot.status = PUBLISHED; }
static void direct_marker(struct d3d_device *d) { assert(d == &device); slot.status = result; }
static void direct_abort(void) { assert(0); }
static void direct_miss(void) { ++misses; }
static void direct_release(BOOL replay) { ++released; replayed += replay; direct_device = NULL; }
static void Sleep(UINT ms) { now += ms; }
static void InterlockedExchange(LONG *p, LONG value) { *p = value; }
static LONG InterlockedCompareExchange(LONG *p, LONG value, LONG expected)
{
    if (value == CANCELLED && race) *p = COMMITTING;
    LONG old = *p;
    if (expected == old) *p = value;
    return old;
}

#include "scene-reclaim.inc"
#include "scene-end.inc"

LONG NtDelayExecution(BOOLEAN alertable, LARGE_INTEGER *delay)
{
    assert(!alertable && delay->QuadPart == (waits < 12 ? -900 : -10000));
    ++now;
    if (++waits == finish_at) slot.status = RETURNED;
    return 0;
}

static void submit(int state, int cancel_race, int complete_after)
{
    assert(!pending_commit);
    mailbox = &slot;
    direct_device = &device;
    direct_owner = 1;
    packet.head.draws = 2;
    now = UINT32_MAX - 50;
    result = state;
    race = cancel_race;
    finish_at = complete_after;
    replayed = released = misses = waits = 0;
    direct_end(&device);
    assert(released == 1);
}

int main(void)
{
    submit(RETURNED, 0, 0);
    assert(!waits && !misses && !replayed && slot.status == REQUEST && scene_reclaim());
    submit(RENDERING, 0, 13);
    assert(waits == 13 && !replayed && slot.status == REQUEST);
    submit(REJECTED, 0, 0);
    assert(replayed && misses && slot.status == REQUEST);
    submit(FAILED_AFTER_DRAW, 0, 0);
    assert(!replayed && misses && !mailbox);
    submit(PUBLISHED, 0, 0);
    assert(waits == 250 && replayed && slot.status == CANCELLED && !mailbox);
    submit(RENDERING, 1, 0);
    assert(waits == 250 && !replayed && pending_commit);
    slot.status = RETURNED;
    assert(scene_reclaim() && slot.status == REQUEST && !pending_commit);
    submit(COMMITTING, 0, 0);
    assert(!waits && !replayed && !misses && pending_commit);
    now += 249;
    assert(!scene_reclaim() && mailbox && slot.status == COMMITTING);
    slot.status = RETURNED;
    assert(scene_reclaim() && slot.status == REQUEST && !pending_commit);
    submit(COMMITTING, 0, 0);
    slot.status = FAILED_AFTER_DRAW;
    assert(!scene_reclaim() && !mailbox && !pending_commit && !replayed);
    submit(COMMITTING, 0, 0);
    now += 250;
    assert(!scene_reclaim() && !mailbox && !pending_commit && !replayed && slot.status == COMMITTING);
    return 0;
}
