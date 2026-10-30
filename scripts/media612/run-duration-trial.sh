#!/bin/sh
# Run on the board under nohup; retain results independently of SSH.
set -eu
if [ "$#" != 4 ]; then
    echo "Usage: $0 player input seconds new-result-directory" >&2
    exit 2
fi
player=$1
input=$2
duration=$3
result_dir=$4
case "$duration" in ''|*[!0-9]*) exit 2 ;; esac
test "$duration" -ge 20 && test "$duration" -le 300
test -x "$player" && test -r "$input"
mkdir "$result_dir"
export LD_LIBRARY_PATH=/root/qt-quick-player/media/lib
export HISTB_PLAYER_PROTOCOL=1 HISTB_CONTROL_STDIN=1
dmesg > "$result_dir/kernel-before.log"
grep -E 'Cma|MemAvailable' /proc/meminfo > "$result_dir/memory-before.log"
set +e
timeout -s TERM -k 5 "$((duration+20))" "$player" "$input" "$duration" \
    </dev/null > "$result_dir/protocol.log" 2> "$result_dir/playback.log"
trial_status=$?
set -e
dmesg > "$result_dir/kernel-after.log"
grep -E 'Cma|MemAvailable' /proc/meminfo > "$result_dir/memory-after.log"
cat /proc/asound/card0/pcm0p/sub0/status > "$result_dir/pcm-after.log"
printf '%s\n' "$trial_status" > "$result_dir/exit-status.tmp"
mv "$result_dir/exit-status.tmp" "$result_dir/exit-status"
exit "$trial_status"
