/* Called only for outer API calls on the presenting thread.  A bucket holds
 * wall time inside the measured calls and in the gaps before those calls.
 * Region 1 starts at entry to draw 129 and stops at entry to draw 257. */
struct interval_bucket {
    LONGLONG inside, outside, longest, slowest;
    UINT after_draw, before, after, slow_group, slow_draw, calls;
};
struct interval_probe {
    LONGLONG previous;
    UINT previous_group, region, draws, began;
    struct interval_bucket buckets[2];
    UINT after[128];
};

static inline void interval_add(struct interval_probe *p, UINT group, BOOL begin_scene,
        LONGLONG start, LONGLONG end)
{
    LONGLONG gap = start - p->previous;
    if (p->region < 2 && gap >= 0)
    {
        struct interval_bucket *b = &p->buckets[p->region];
        b->outside += gap;
        if (p->region == 1 && p->draws >= 129 && p->draws <= 256)
            p->after[p->draws - 129] += (UINT)gap;
        if (gap > b->longest)
        {
            b->longest = gap;
            b->after_draw = p->draws;
            b->before = p->previous_group;
            b->after = group;
        }
    }
    if (begin_scene) { ++p->began; p->region = 2; }
    if (group == PROFILE_DRAW)
    {
        ++p->draws;
        if (p->draws == 129) p->region = 1;
        if (p->draws == 257) p->region = 2;
    }
    if (p->region < 2 && end >= start)
    {
        struct interval_bucket *b = &p->buckets[p->region];
        b->inside += end - start;
        ++b->calls;
        if (end - start > b->slowest)
        {
            b->slowest = end - start;
            b->slow_group = group;
            b->slow_draw = p->draws;
        }
    }
    p->previous = end;
    p->previous_group = group;
}
