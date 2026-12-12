"""Read-only Android /proc snapshots; never restart or modify the application.
Usage: python collect-wait-evidence.py --serial HOST:PORT --output FILE
Raw syscall samples describe wall-time residency, NOT syscall counts or CPU attribution.
"""
import argparse
import datetime
import json
import pathlib
import shlex
import subprocess
import time


def adb(serial, *args):
    result = subprocess.run(["adb", "-s", serial, *args], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=90)
    if result.returncode:
        raise RuntimeError(f"adb failed ({result.returncode}): {result.stderr}")
    return result.stdout


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--serial", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--samples", type=int, default=200)
    p.add_argument("--interval", type=float, default=0.05)
    args = p.parse_args()
    if not 1 <= args.samples <= 600 or not 0.01 <= args.interval <= 0.1:
        p.error("samples must be 1..600 and interval 0.01..0.1 seconds")
    output = pathlib.Path(args.output)
    if output.exists():
        p.error("output exists; choose a fresh filename")
    pid_text = adb(args.serial, "shell", "pidof PlantsVsZombies.exe").strip()
    pids = pid_text.split()
    if len(pids) != 1 or not pids[0].isdigit():
        raise RuntimeError(f"Expected exactly one game PID, got {pid_text!r}")
    pid = int(pids[0])
    script = r'''
pid=__PID__
emit() {
    printf 'FILE %s\n' "$1"
    if [ -r "$1" ]; then
        while IFS= read -r line || [ -n "$line" ]; do printf '%s\n' "$line"; done < "$1"
    else
        printf 'UNREADABLE\n'
    fi
}
snapshot() {
    printf 'SNAPSHOT %s\n' "$1"
    printf 'EPOCH_NS '; date +%s%N
    emit /proc/$pid/stat
    emit /proc/$pid/io
    for task in /proc/$pid/task/*; do
        emit "$task/stat"
        emit "$task/schedstat"
        emit "$task/wchan"
        emit "$task/syscall"
    done
}
emit /proc/$pid/maps
emit /proc/$pid/status
snapshot begin
i=0
while [ "$i" -lt __SAMPLES__ ]; do
    printf 'SAMPLE %s\n' "$i"
    printf 'EPOCH_NS '; date +%s%N
    emit /proc/$pid/task/$pid/syscall
    i=$((i+1))
    sleep __INTERVAL__
done
snapshot end
'''.replace("__PID__", str(pid)).replace("__SAMPLES__", str(args.samples)).replace("__INTERVAL__", str(args.interval))
    started = datetime.datetime.now().astimezone().isoformat()
    begin = time.monotonic()
    raw = adb(args.serial, "exec-out", "run-as com.winlator sh -c " + shlex.quote(script))
    elapsed = time.monotonic() - begin
    metadata = {"timestamp": started, "host_elapsed_seconds": elapsed,
                "serial": args.serial, "pid": pid, "samples": args.samples,
                "interval_seconds": args.interval,
                "warning": "syscall occupancy is not call frequency or CPU attribution"}
    output.write_text(json.dumps(metadata, ensure_ascii=False) + "\n" + raw, encoding="utf-8")
    print(f"Saved read-only evidence: {output} ({len(raw)} characters)")


if __name__ == "__main__":
    main()
