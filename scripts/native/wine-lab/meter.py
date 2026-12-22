"""Decode the fixed AArch64 io-meter layout. Snapshots hold only counters."""
import struct


OPS = ("stat lstat fstat fstatat access opendir readdir read pread write writev "
       "poll ppoll select pselect nanosleep sched_yield clock_gettime gettimeofday "
       "getrusage open openat").split()
HEADER = struct.Struct("<5Q")
ROW = struct.Struct("<Q" + "QQQ" * len(OPS))
SIZE = HEADER.size + 128 * ROW.size


def decode(data, pid):
    if len(data) != SIZE:
        raise ValueError("short or incompatible snapshot")
    enabled, hz, process, width, dropped = HEADER.unpack_from(data)
    if process != pid or not hz or width != len(OPS) or dropped or enabled not in (0, 1):
        raise ValueError("invalid header or lost records")
    rows = {}
    for tid, *counters in ROW.iter_unpack(data[HEADER.size:]):
        if not tid:
            continue
        if tid in rows:
            raise ValueError("reused thread id")
        rows[tid] = counters
    if pid not in rows:
        raise ValueError("no main thread")
    return enabled, hz, rows


def measure(end, pid, start=None):
    enabled, hz, rows = decode(end, pid)
    before = {}
    if start is not None:
        state, base_hz, before = decode(start, pid)
        if state != enabled or hz != base_hz or not before.keys() <= rows.keys():
            raise ValueError("mismatched window")
    totals = {kind: [0] * (3 * len(OPS)) for kind in ("main", "other")}
    for tid, row in rows.items():
        base = before.get(tid, [0] * len(row))
        total = totals["main" if tid == pid else "other"]
        for i, (a, b) in enumerate(zip(base, row)):
            if b < a:
                raise ValueError("counter reset")
            total[i] += b - a
    for kind, values in totals.items():
        for i, name in enumerate(OPS):
            calls, ticks, failed = values[3*i:3*i+3]
            yield kind, name, calls, round(ticks * 1e9 / hz), failed
