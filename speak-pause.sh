#!/bin/bash

# Toggle pause/resume for currently playing TTS audio
TEMP_DIR="${TMPDIR:-/tmp}"
USER_UID="$(id -u)"
if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ -d "${XDG_RUNTIME_DIR}" ] && [ -w "${XDG_RUNTIME_DIR}" ]; then
    RUNTIME_DIR="${XDG_RUNTIME_DIR}/speak-aloud-${USER_UID}"
else
    RUNTIME_DIR="${TEMP_DIR}/speak-aloud-${USER_UID}"
fi

SOCKET="$RUNTIME_DIR/mpv.sock"
[ -S "$SOCKET" ] || SOCKET="$TEMP_DIR/speak-aloud-mpv.sock"
STATUS_FILE="$RUNTIME_DIR/status"
[ -S "$SOCKET" ] || exit 0

# If mpv is paused at EOF (--keep-open=yes), replay cleanly from the start
EOF_REACHED=$(echo '{"command":["get_property","eof-reached"]}' | socat - "$SOCKET" 2>/dev/null | grep -Eo '"data":[[:space:]]*true' || true)
if [ -n "$EOF_REACHED" ]; then
    PL_POS=$(echo '{"command":["get_property","playlist-pos"]}' | socat - "$SOCKET" 2>/dev/null | sed -n 's/.*"data":[[:space:]]*\([0-9-][0-9-]*\).*/\1/p')
    if [ -n "$PL_POS" ] && [ "$PL_POS" -gt 0 ] 2>/dev/null; then
        echo '{"command":["set_property","playlist-pos",0]}' | socat - "$SOCKET" 2>/dev/null >/dev/null || true
        sleep 0.05
    fi
    echo '{"command":["seek",0,"absolute"]}' | socat - "$SOCKET" 2>/dev/null >/dev/null || true
    echo '{"command":["set_property","pause",false]}' | socat - "$SOCKET" 2>/dev/null >/dev/null || true
    echo "PLAYING" > "$STATUS_FILE"
    exit 0
fi

# Toggle pause in mpv
echo '{"command":["cycle","pause"]}' | socat - "$SOCKET" 2>/dev/null >/dev/null || true

# Sync status file with mpv's actual pause state so the tray icon updates
sleep 0.1
PAUSED=$(echo '{"command":["get_property","pause"]}' | socat - "$SOCKET" 2>/dev/null | grep -Eo '"data":[[:space:]]*true' || true)
if [ -n "$PAUSED" ]; then
    echo "PAUSED" > "$STATUS_FILE"
else
    echo "PLAYING" > "$STATUS_FILE"
fi
