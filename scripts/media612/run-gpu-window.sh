#!/bin/sh
# Board-only EGL window trial with isolated framebuffer/console restoration.
set -eu
base=/root/qt-quick-player
state=$(mktemp -d /root/histb612-audio-test/gpu-window.XXXXXX)
gpu_pid=
"$base/fb-mode" save "$state/framebuffer"
cleanup() {
    status=$?
    trap - EXIT HUP INT TERM
    if [ -n "$gpu_pid" ]; then
        kill "$gpu_pid" 2>/dev/null || :
        wait "$gpu_pid" 2>/dev/null || :
    fi
    "$base/fb-mode" restore "$state/framebuffer" || status=1
    if [ -f "$state/consoles" ]; then
        while IFS= read -r console; do
            printf '1\n' > "$console/bind" || status=1
        done < "$state/consoles"
    fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
for console in /sys/class/vtconsole/vtcon*; do
    case "$(cat "$console/name")" in
        *'frame buffer'*)
            if [ "$(cat "$console/bind")" = 1 ]; then
                printf '%s\n' "$console" >> "$state/consoles"
                printf '0\n' > "$console/bind"
            fi ;;
    esac
done
case "${1:-egl}" in
    egl)
        LD_LIBRARY_PATH="$base/lib:$base/media/lib" timeout -s TERM -k 5 20 \
            "$base/egl-probe" "$base/lib/libMali.so" --render-window 5 ;;
    qt-scene)
        HIPLAYER_APP=probe HIPLAYER_DISABLE_INPUT=1 \
        HIPLAYER_RESULT=/root/histb612-audio-test/qt-scene-612.json \
            timeout -s TERM -k 5 30 "$base/run-scene.sh" gpu 10 ;;
    qt-player)
        HIPLAYER_APP=player HIPLAYER_DISABLE_INPUT=1 \
        HIPLAYER_TEST_CONFIG_HOME="$state/config" \
        HIPLAYER_TEST_CACHE_HOME="$state/cache" \
        HIPLAYER_FONT=/usr/share/fonts/truetype/wqy/wqy-microhei.ttc \
            timeout -s TERM -k 5 40 "$base/run-scene.sh" gpu 20 ;;
    qt-overlay)
        test -r /root/histb612-audio-test/qt-overlay.qml
        HIPLAYER_APP=probe HIPLAYER_DISABLE_INPUT=1 \
        HIPLAYER_SCENE=/root/histb612-audio-test/qt-overlay.qml \
        HIPLAYER_RESULT="$state/qt-overlay.json" \
            timeout -s TERM -k 5 35 "$base/run-scene.sh" gpu 25 > "$state/qt.log" 2>&1 &
        gpu_pid=$!
        sleep 2
        set +e
        HISTB_QT_OVERLAY=1 HISTB_PLAYER_PROTOCOL=1 HISTB_CONTROL_STDIN=1 \
        LD_LIBRARY_PATH="$base/media/lib" timeout -s TERM -k 5 35 \
            /root/histb612-audio-test/container-overlay-play \
            /mnt/tf612/Tiger.on.the.Beat.1988.BluRay.1080p.x265.10bit.2Audio.-SSDSSE.mkv 20 \
            </dev/null > "$state/protocol.log" 2> "$state/playback.log"
        media_status=$?
        wait "$gpu_pid"
        gpu_status=$?
        gpu_pid=
        set -e
        printf 'OVERLAY state=%s media_status=%s gpu_status=%s\n' "$state" "$media_status" "$gpu_status"
        [ "$media_status" = 0 ] && [ "$gpu_status" = 0 ] ;;
    *) exit 2 ;;
esac
