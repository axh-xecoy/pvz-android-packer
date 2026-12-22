#!/system/bin/sh
# Run under run-as com.xecoy.gpulab with game and wineserver PIDs.
# The adb host only receives grouped residency counts, never syscall arguments.
set -eu
case "$1:$2" in *[!0-9:]*|:*|*:) exit 2;; esac
test "$(id -u)" = "$(stat -c %u /data/user/0/com.xecoy.gpulab/files)"
test "$(stat -c %u "/proc/$1")" = "$(id -u)"
test "$(stat -c %u "/proc/$2")" = "$(id -u)"
case "$(cat "/proc/$1/comm")" in PlantsVsZombies*) ;; *) exit 2;; esac
test "$(cat "/proc/$2/comm")" = wineserver
test -r "/proc/$1/task/$1/syscall"
count=0
while [ "$count" -lt 12000 ]; do
    if read -r nr arg rest < "/proc/$1/task/$1/syscall"; then
        case "$nr" in
            63)
                fd=/proc/$1/fd/$((arg))
                if [ -p "$fd" ]; then echo "$fd"; else echo other_read; fi;;
            *) echo "$nr";;
        esac
    else
        echo error
    fi
    count=$((count+1))
done | sort | uniq -c | while read -r hits token; do
    case "$token" in
        /proc/*)
            status=pipe_unmatched
            for peer in /proc/"$2"/fd/*; do
                if [ "$token" -ef "$peer" ]; then status=pipe_server; break; fi
            done
            echo "$hits $status";;
        *) echo "$hits $token";;
    esac
done
