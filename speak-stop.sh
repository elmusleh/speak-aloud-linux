#!/bin/bash

# Stop currently playing or generating TTS audio cleanly
TEMP_DIR="${TMPDIR:-/tmp}"
USER_UID="$(id -u)"
if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ -d "${XDG_RUNTIME_DIR}" ] && [ -w "${XDG_RUNTIME_DIR}" ]; then
    RUNTIME_DIR="${XDG_RUNTIME_DIR}/speak-aloud-${USER_UID}"
else
    RUNTIME_DIR="${TEMP_DIR}/speak-aloud-${USER_UID}"
fi
mkdir -p "$RUNTIME_DIR" 2>/dev/null || true
chmod 700 "$RUNTIME_DIR" 2>/dev/null || true

SOCKET="$RUNTIME_DIR/mpv.sock"
[ -S "$SOCKET" ] || SOCKET="$TEMP_DIR/speak-aloud-mpv.sock"
MPV_PID_FILE="$RUNTIME_DIR/mpv.pid"
INPROCESS_ENGINE_FILE="$RUNTIME_DIR/inprocess_engine"
LOCK_FILE="$RUNTIME_DIR/lock"
INTERRUPT_FLAG="$RUNTIME_DIR/interrupt"
STATUS_FILE="$RUNTIME_DIR/status"

INPROCESS_ACTIVE=0
if [ -S "$SOCKET" ] && [ -f "$INPROCESS_ENGINE_FILE" ]; then
    ENG_PID=$(cat "$INPROCESS_ENGINE_FILE" 2>/dev/null || true)
    if [ -n "$ENG_PID" ] && kill -0 "$ENG_PID" 2>/dev/null; then
        INPROCESS_ACTIVE=1
    fi
fi

touch "$INTERRUPT_FLAG"

if [ "$INPROCESS_ACTIVE" -eq 1 ]; then
    echo '{"command":["stop"]}' | socat -t 0.3 - "$SOCKET" 2>/dev/null >/dev/null || true
elif [ -S "$SOCKET" ]; then
    echo '{"command":["quit"]}' | socat -t 0.2 - "$SOCKET" 2>/dev/null >/dev/null || true
    sleep 0.08
fi

# Guarantee any orphaned external mpv/tts-mpv bound to this socket or PID file is terminated
if [ -f "$MPV_PID_FILE" ]; then
    MPV_PID=$(cat "$MPV_PID_FILE" 2>/dev/null || true)
    if [ -n "$MPV_PID" ] && kill -0 "$MPV_PID" 2>/dev/null; then
        kill -TERM "$MPV_PID" 2>/dev/null || true
        sleep 0.08
        if kill -0 "$MPV_PID" 2>/dev/null; then
            kill -KILL "$MPV_PID" 2>/dev/null || true
        fi
    fi
    rm -f "$MPV_PID_FILE" 2>/dev/null || true
fi
pkill -TERM -f -- "--input-ipc-server=$RUNTIME_DIR/mpv.sock" 2>/dev/null || true
if [ "$INPROCESS_ACTIVE" -eq 0 ]; then
    rm -f "$RUNTIME_DIR/mpv.sock" 2>/dev/null || true
fi

# Also terminate any in-flight speak.sh generation if lock is held or PID recorded
if [ -f "$RUNTIME_DIR/pid" ]; then
    RECORDED_PID=$(cat "$RUNTIME_DIR/pid" 2>/dev/null)
    if [ -n "$RECORDED_PID" ] && [ "$RECORDED_PID" != "$$" ]; then
        kill -TERM "$RECORDED_PID" 2>/dev/null || true
    fi
fi
if command -v lsof &>/dev/null && [ -f "$LOCK_FILE" ]; then
    for pid in $(lsof -t "$LOCK_FILE" 2>/dev/null); do
        if [ "$pid" != "$$" ]; then
            kill -TERM "$pid" 2>/dev/null || true
        fi
    done
fi

echo "IDLE" > "$STATUS_FILE"
