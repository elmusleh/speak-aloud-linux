#!/bin/bash

# Add local bin directory and user local bin to PATH for mpv and edge-tts
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="$SCRIPT_DIR/bin:$HOME/.local/bin:$PATH"

# ── Fast-path CLI modes that must NOT spawn a daemon or acquire playback locks ──
if [ "${1:-}" = "--doctor" ]; then
    shift
    exec python3 "$SCRIPT_DIR/tts_text_processor.py" --doctor "$@"
fi

# ── Ensure tray & floating player daemon is running ───────────────────────────
if [ "${1:-}" != "--help" ] && [ "${1:-}" != "-h" ] && [ "${1:-}" != "--hud" ]; then
    if ! systemctl --user is-active --quiet speak-aloud-daemon.service 2>/dev/null && ! pgrep -f "tts-daemon.py" > /dev/null 2>&1; then
        systemctl --user start speak-aloud-daemon.service 2>/dev/null || setsid python3 "$SCRIPT_DIR/tts-daemon.py" > /dev/null 2>&1 < /dev/null &
    fi
fi

CONFIG_DIR="$HOME/.config/tts_settings"

# Keep routine status updates in the tray/floating HUD, but surface failures.
notify-send() {
    case "${1:-}" in
        *Error*|*Warning*)
            printf '%s: %s\n' "$1" "${2:-}" >&2
            if command -v notify-send >/dev/null 2>&1; then
                command notify-send "$@" || true
            fi
            ;;
    esac
}

# Use per-user 0700 runtime directory ($XDG_RUNTIME_DIR/speak-aloud-$UID) with /tmp symlinks
TEMP_DIR="${TMPDIR:-/tmp}"
USER_UID="$(id -u)"
if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ -d "${XDG_RUNTIME_DIR}" ] && [ -w "${XDG_RUNTIME_DIR}" ]; then
    RUNTIME_DIR="${XDG_RUNTIME_DIR}/speak-aloud-${USER_UID}"
else
    RUNTIME_DIR="${TEMP_DIR}/speak-aloud-${USER_UID}"
fi
mkdir -p "$RUNTIME_DIR" "$RUNTIME_DIR/work" 2>/dev/null || true
chmod 700 "$RUNTIME_DIR" "$RUNTIME_DIR/work" 2>/dev/null || true

WORK_DIR="$RUNTIME_DIR/work"
TTS_STATUS_FILE="$RUNTIME_DIR/status"           # polled by tts-daemon.py
QUEUE_FILE="$RUNTIME_DIR/queue.json"            # shared playback queue
LOCK_FILE="$RUNTIME_DIR/lock"
MPV_SOCKET="$RUNTIME_DIR/mpv.sock"
MPV_OWNER_FILE="$RUNTIME_DIR/mpv_owner"
MPV_PID_FILE="$RUNTIME_DIR/mpv.pid"
INPROCESS_ENGINE_FILE="$RUNTIME_DIR/inprocess_engine"
SYNTH_SOCKET="$RUNTIME_DIR/synth.sock"
INTERRUPT_FLAG="$RUNTIME_DIR/interrupt"

# Maintain backward-compatible user-owned symlinks in /tmp
ln -sfn "$WORK_DIR" "$TEMP_DIR/speak-aloud-work" 2>/dev/null || true
ln -sfn "$TTS_STATUS_FILE" "$TEMP_DIR/tts-status" 2>/dev/null || true
ln -sfn "$TTS_STATUS_FILE" "$TEMP_DIR/speak-aloud-status" 2>/dev/null || true
ln -sfn "$QUEUE_FILE" "$TEMP_DIR/speak-aloud-queue.json" 2>/dev/null || true
ln -sfn "$MPV_SOCKET" "$TEMP_DIR/speak-aloud-mpv.sock" 2>/dev/null || true
ln -sfn "$SYNTH_SOCKET" "$TEMP_DIR/speak-aloud-synth.sock" 2>/dev/null || true

# ── Parse optional CLI args (single clean pass) ───────────────────────────────
OVERRIDE_TEXT=""
OCR_MODE="no"
OCR_IMAGE=""
FILE_INPUT=""
PAGE_INPUT=""
URL_INPUT=""
BUNDLE_OUTPUT=""
OVERRIDE_EN_VOICE=""
OVERRIDE_AR_VOICE=""
OVERRIDE_DE_VOICE=""
OVERRIDE_EN_RATE=""
OVERRIDE_AR_RATE=""
OVERRIDE_DE_RATE=""
OVERRIDE_SPEED=""
OUTPUT_FILE=""
OVERRIDE_SOURCE_LANG=""
OVERRIDE_TRANSLATE_ENABLED=""
OVERRIDE_TRANSLATE_PROVIDER=""
OVERRIDE_TRANSLATE_TARGET=""
OVERRIDE_TRANSLATE_KEY=""
OVERRIDE_PAUSE_PUNCTUATION=""
OVERRIDE_PAUSE_DELAY_MS=""
HUD_ACTION=""
DOCTOR_MODE="no"
DOCTOR_FIX="no"
TTS_MODE="play"   # play | generate | queue

show_help() {
    cat << 'EOF'
Usage: speak.sh [OPTIONS]

Tip: For a unified dashboard and daily CLI controls, use: speak-aloud --help

Options:
  --text TEXT                Speak explicit text
  --file FILE                Read text from PDF, EPUB, or text file
  --page N                   Page number for PDF (1-based)
  --url URL                  Extract article text from webpage URL
  --summarize                Summarize long text before speaking
  --ocr                      Select a screen region via rubber-band & read via OCR
  --ocr-image FILE           Extract text from an image file via OCR & speak it
  --queue, -q                Add selected (or --text / --ocr) content to the playback queue
  --generate-only            Generate segment audio files without playing
  --hud ACTION               Control floating HUD via IPC (toggle-edge-peek, dodge-corner,
                             toggle, cycle-workflow, toggle-queue-mode, edit-subtitles,
                             reload-settings)
  --doctor [--fix]           Run health, socket, and permission audit (optionally auto-repairing safe issues)
  --en-voice VOICE           Override English voice
  --ar-voice VOICE           Override Arabic voice
  --de-voice VOICE           Override German voice
  --en-rate RATE             Override English rate (e.g., +50%)
  --ar-rate RATE             Override Arabic rate (e.g., +30%)
  --de-rate RATE             Override German rate (e.g., +30%)
  --speed MULTIPLIER         Playback speed multiplier (e.g., 1.25)
  --output FILE.mp3          Export concatenated audio to file
  --source-lang LANG         Force source language (auto, en, ar, de, ...)
  --translate-enabled yes/no Enable/disable translation
  --translate-provider PROV  Translation provider (deepl, google)
  --translate-target LANG    Target language for translation
  --translate-api-key KEY    API key for translation service
  --pause-punctuation yes/no Enable/disable punctuation pauses
  --pause-delay-ms MS        Pause delay between segments in ms (default 100)
  -h, --help                 Show this help message

Audio file locations:
  Cache folder (30-day persistent): ~/.cache/speak-aloud/
  Runtime folder (0700 isolated):   $XDG_RUNTIME_DIR/speak-aloud-$UID/
EOF
}

require_arg() {
    if [ "$#" -lt 2 ]; then
        printf "Error: Option '%s' requires an argument. Run 'speak.sh --help' or 'speak-aloud --help'.\n" "$1" >&2
        exit 2
    fi
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --text)               require_arg "$@"; OVERRIDE_TEXT="$2";              shift 2 ;;
        --file)               require_arg "$@"; FILE_INPUT="$2";                 shift 2 ;;
        --page)               require_arg "$@"; PAGE_INPUT="$2";                 shift 2 ;;
        --url)                require_arg "$@"; URL_INPUT="$2";                  shift 2 ;;
        --bundle)             require_arg "$@"; BUNDLE_OUTPUT="$2";              shift 2 ;;
        --summarize)          SUMMARIZE_MODE="yes";                              shift 1 ;;
        --first-chunk-max)    require_arg "$@"; OVERRIDE_FIRST_CHUNK="$2";       shift 2 ;;
        --max-segment-chars)  require_arg "$@"; OVERRIDE_MAX_SEG="$2";           shift 2 ;;
        --voice-clarity-eq)   require_arg "$@"; OVERRIDE_VOICE_CLARITY="$2";     shift 2 ;;
        --ocr)                OCR_MODE="yes";                                    shift 1 ;;
        --ocr-image)          require_arg "$@"; OCR_MODE="yes"; OCR_IMAGE="$2";  shift 2 ;;
        --queue|-q)           TTS_MODE="queue";                                  shift 1 ;;
        --generate-only)      TTS_MODE="generate";                               shift 1 ;;
        --en-voice)           require_arg "$@"; OVERRIDE_EN_VOICE="$2";          shift 2 ;;
        --ar-voice)           require_arg "$@"; OVERRIDE_AR_VOICE="$2";          shift 2 ;;
        --de-voice)           require_arg "$@"; OVERRIDE_DE_VOICE="$2";          shift 2 ;;
        --en-rate)            require_arg "$@"; OVERRIDE_EN_RATE="$2";           shift 2 ;;
        --ar-rate)            require_arg "$@"; OVERRIDE_AR_RATE="$2";           shift 2 ;;
        --de-rate)            require_arg "$@"; OVERRIDE_DE_RATE="$2";           shift 2 ;;
        --speed)              require_arg "$@"; OVERRIDE_SPEED="$2";             shift 2 ;;
        --output)             require_arg "$@"; OUTPUT_FILE="$2";                shift 2 ;;
        --source-lang)        require_arg "$@"; OVERRIDE_SOURCE_LANG="$2";       shift 2 ;;
        --translate-enabled)  require_arg "$@"; OVERRIDE_TRANSLATE_ENABLED="$2"; shift 2 ;;
        --translate-provider) require_arg "$@"; OVERRIDE_TRANSLATE_PROVIDER="$2"; shift 2 ;;
        --translate-target)   require_arg "$@"; OVERRIDE_TRANSLATE_TARGET="$2";  shift 2 ;;
        --translate-api-key)  require_arg "$@"; OVERRIDE_TRANSLATE_KEY="$2";     shift 2 ;;
        --pause-punctuation)  require_arg "$@"; OVERRIDE_PAUSE_PUNCTUATION="$2"; shift 2 ;;
        --pause-delay-ms)     require_arg "$@"; OVERRIDE_PAUSE_DELAY_MS="$2";    shift 2 ;;
        --hud)                require_arg "$@"; HUD_ACTION="$2";                 shift 2 ;;
        --doctor)             DOCTOR_MODE="yes";                                 shift 1 ;;
        --fix)                DOCTOR_FIX="yes";                                  shift 1 ;;
        -h|--help)            show_help; exit 0 ;;
        --*|-*)
            printf "Unknown option: %s. Run 'speak.sh --help' or 'speak-aloud --help'.\n" "$1" >&2
            exit 2
            ;;
        *)                    shift ;;
    esac
done

if [ "$DOCTOR_MODE" = "yes" ]; then
    if [ "$DOCTOR_FIX" = "yes" ]; then
        exec python3 "$SCRIPT_DIR/tts_text_processor.py" --doctor --fix
    else
        exec python3 "$SCRIPT_DIR/tts_text_processor.py" --doctor
    fi
fi

if [ -n "$HUD_ACTION" ]; then
    python3 - "$RUNTIME_DIR/hud.sock" "$HUD_ACTION" << 'PYEOF'
import json, os, socket, sys
sock_path, action = sys.argv[1], sys.argv[2]
if not os.path.exists(sock_path):
    sys.exit(1)
try:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(1.5)
        s.connect(sock_path)
        s.sendall((json.dumps({'action': action}) + '\n').encode('utf-8'))
        resp = s.recv(1024).decode('utf-8', errors='ignore').strip()
        ok = bool(resp and json.loads(resp.splitlines()[0]).get('ok'))
        sys.exit(0 if ok else 1)
except Exception:
    sys.exit(1)
PYEOF
    exit $?
fi

if [ -n "$BUNDLE_OUTPUT" ]; then
    declare -a bundle_src=()
    if [ -n "$FILE_INPUT" ]; then
        bundle_src=(--file "$FILE_INPUT")
        [ -n "$PAGE_INPUT" ] && bundle_src+=(--page "$PAGE_INPUT")
    elif [ -n "$URL_INPUT" ]; then
        bundle_src=(--url "$URL_INPUT")
    fi
    python3 "$SCRIPT_DIR/tts_reader.py" "${bundle_src[@]}" --bundle "$BUNDLE_OUTPUT"
    exit $?
fi

if [ -n "$URL_INPUT" ] && [ -z "$OVERRIDE_TEXT" ]; then
    if [ "$TTS_MODE" = "queue" ]; then
        python3 "$SCRIPT_DIR/tts_reader.py" --url "$URL_INPUT" --queue
        exit 0
    else
        OVERRIDE_TEXT=$(python3 "$SCRIPT_DIR/tts_reader.py" --url "$URL_INPUT" 2>/dev/null || echo "")
        [ -z "$OVERRIDE_TEXT" ] && exit 0
    fi
fi

if [ -n "$FILE_INPUT" ] && [ -z "$OVERRIDE_TEXT" ]; then
    declare -a page_args=()
    [ -n "$PAGE_INPUT" ] && page_args=(--page "$PAGE_INPUT")
    if [ "$TTS_MODE" = "queue" ]; then
        python3 "$SCRIPT_DIR/tts_reader.py" --file "$FILE_INPUT" "${page_args[@]}" --queue
        exit 0
    else
        OVERRIDE_TEXT=$(python3 "$SCRIPT_DIR/tts_reader.py" --file "$FILE_INPUT" "${page_args[@]}" 2>/dev/null || echo "")
        [ -z "$OVERRIDE_TEXT" ] && exit 0
    fi
fi

if [ "$OCR_MODE" = "yes" ] && [ -z "$OVERRIDE_TEXT" ]; then
    if [ -n "$OCR_IMAGE" ]; then
        OVERRIDE_TEXT=$(python3 "$SCRIPT_DIR/tts_ocr.py" --image "$OCR_IMAGE" 2>/dev/null || echo "")
    else
        OVERRIDE_TEXT=$(python3 "$SCRIPT_DIR/tts_ocr.py" 2>/dev/null || echo "")
    fi
    if [ -z "$OVERRIDE_TEXT" ]; then
        notify-send "OCR Speak" "No readable text detected in selected screen region." 2>/dev/null || true
        exit 0
    fi
fi

DEBUG_LOG="$RUNTIME_DIR/speak-debug.log"
if [ -f "$DEBUG_LOG" ]; then
    _dbg_size=$(stat -c%s "$DEBUG_LOG" 2>/dev/null || echo 0)
    if [ "$_dbg_size" -gt 1048576 ] 2>/dev/null; then
        mv -f "$DEBUG_LOG" "${DEBUG_LOG}.1" 2>/dev/null || : > "$DEBUG_LOG"
    fi
fi
debug() { printf '[%s] [pid=%s] %s\n' "$(date '+%H:%M:%S.%3N')" "$$" "$*" >> "$DEBUG_LOG"; }

# ── Helper to acquire selected text (used by both play and queue modes) ───────
acquire_input_text() {
    local text="$OVERRIDE_TEXT"
    local method=""

    if [ -n "$text" ]; then
        method="override"
    fi

    # Office apps (OnlyOffice, LibreOffice, WPS): use xprop WM_CLASS (fast ~2ms)
    if [ -z "$text" ] && command -v xdotool &>/dev/null && command -v xsel &>/dev/null; then
        local wid win_class=""
        wid=$(xdotool getactivewindow 2>/dev/null || xdotool getwindowfocus 2>/dev/null)
        if [ -n "$wid" ] && [ "$wid" != "0" ] && command -v xprop &>/dev/null; then
            win_class=$(xprop -id "$wid" WM_CLASS 2>/dev/null | tr '[:upper:]' '[:lower:]')
            debug "Active wid=$wid class=$win_class"
        fi

        if echo "$win_class" | grep -qE 'onlyoffice|soffice|libreoffice|wps'; then
            debug "Matched office app, using xdotool ctrl+c"
            local saved_clip
            saved_clip=$(xsel -b -o 2>/dev/null 200>&-)
            xdotool key --clearmodifiers ctrl+c
            sleep 0.25
            text=$(xsel -b 2>/dev/null 200>&-)
            [ -n "$text" ] && method="xdotool"
            if [ -n "$saved_clip" ]; then
                printf '%s' "$saved_clip" | xsel -b -i 2>/dev/null 200>&-
            else
                xsel -b -c 2>/dev/null 200>&- || true
            fi
        fi
    fi

    # Wayland primary selection if on Wayland
    if [ -z "$text" ] && [ -n "${WAYLAND_DISPLAY:-}" ] && command -v wl-paste &>/dev/null; then
        text=$(wl-paste -p --no-newline 2>/dev/null 200>&-)
        [ -n "$text" ] && method="wl-primary"
    fi

    # X11 PRIMARY selection
    if [ -z "$text" ] && command -v xsel &>/dev/null; then
        text=$(xsel -p 2>/dev/null 200>&-)
        [ -n "$text" ] && method="primary"
    fi

    # AT-SPI accessibility API
    if [ -z "$text" ] && [ -f "$SCRIPT_DIR/get-selected-text.py" ]; then
        local at_spi_text at_spi_status
        at_spi_text=$(python3 "$SCRIPT_DIR/get-selected-text.py" 2>/dev/null 200>&-)
        at_spi_status=$?
        debug "AT-SPI exit=$at_spi_status text len=${#at_spi_text}"
        if [ "$at_spi_status" -eq 0 ] && [ -n "$at_spi_text" ]; then
            text="$at_spi_text"
            method="atspi"
        fi
    fi

    # Wayland CLIPBOARD fallback
    if [ -z "$text" ] && [ -n "${WAYLAND_DISPLAY:-}" ] && command -v wl-paste &>/dev/null; then
        text=$(wl-paste --no-newline 2>/dev/null 200>&-)
        [ -n "$text" ] && method="wl-clipboard"
    fi

    # X11 CLIPBOARD fallback
    if [ -z "$text" ] && command -v xsel &>/dev/null; then
        text=$(xsel -b 2>/dev/null 200>&-)
        [ -n "$text" ] && method="clipboard"
    fi

    debug "ACQUIRE=$method text len=${#text}"
    printf '%s' "$text"
}

# ── Item #14: Queue Mode auto-append when enabled and playback is active ──────
QUEUE_MODE_FILE="$RUNTIME_DIR/queue_mode"
if [ "$TTS_MODE" = "play" ] && [ -f "$QUEUE_MODE_FILE" ]; then
    QM_VAL=$(tr -d '[:space:]' < "$QUEUE_MODE_FILE" 2>/dev/null || echo "off")
    CUR_ST=$(tr -d '[:space:]' < "$TTS_STATUS_FILE" 2>/dev/null || echo "IDLE")
    if [ "${QM_VAL,,}" = "on" ] && { [ "$CUR_ST" = "PLAYING" ] || [ "$CUR_ST" = "GENERATING" ] || [ "$CUR_ST" = "PAUSED" ]; }; then
        TTS_MODE="queue"
    fi
fi

# ── Handle --queue mode without interrupting active playback ──────────────────
if [ "$TTS_MODE" = "queue" ]; then
    RAW_QUEUE_TEXT=$(acquire_input_text)
    [ -z "$RAW_QUEUE_TEXT" ] && exit 0
    QUEUE_COUNT=$(python3 - "$QUEUE_FILE" "$RAW_QUEUE_TEXT" << 'PYEOF'
import fcntl, json, os, sys, time
queue_file, raw_text = sys.argv[1], sys.argv[2]
lock_file = queue_file + '.lock'
first_line = ' '.join(raw_text.strip().splitlines()[0].split())[:45] if raw_text.strip() else 'Queued Text'
with open(lock_file, 'a+', encoding='utf-8') as lf:
    fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
    try:
        try:
            with open(queue_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception:
            data = {'items': [], 'current_index': -1, 'is_playing': False, 'loop': False}

        if not isinstance(data, dict) or 'items' not in data or not isinstance(data.get('items'), list):
            data = {'items': [], 'current_index': -1, 'is_playing': False, 'loop': False}

        data['items'].append({
            'id': f"{int(time.time() * 1000)}",
            'title': first_line or 'Selection',
            'text': raw_text.strip(),
            'added_at': time.time(),
        })
        tmp = f"{queue_file}.tmp.{os.getpid()}"
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, queue_file)
        print(len(data['items']))
    finally:
        fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
PYEOF
)
    if command -v notify-send >/dev/null 2>&1; then
        command notify-send -t 2500 -a "Speak a Loud" -i "audio-x-generic" \
            "Playback Queue" "+ Added #${QUEUE_COUNT:-1} to Queue" 2>/dev/null || true
    fi
    exit 0
fi

# ── Session lock: only one speak.sh playback at a time (held until exit) ──────
exec 200>"$LOCK_FILE"

has_inprocess_engine() {
    [ -S "$MPV_SOCKET" ] || return 1
    [ -f "$INPROCESS_ENGINE_FILE" ] || return 1
    local eng_pid
    eng_pid=$(cat "$INPROCESS_ENGINE_FILE" 2>/dev/null || true)
    [ -n "$eng_pid" ] && kill -0 "$eng_pid" 2>/dev/null
}

stop_existing_mpv() {
    if has_inprocess_engine; then
        echo '{"command":["stop"]}' | socat -t 0.3 - "$MPV_SOCKET" 2>/dev/null >/dev/null || true
    elif [ -S "$MPV_SOCKET" ]; then
        echo '{"command":["quit"]}' | socat -t 0.2 - "$MPV_SOCKET" 2>/dev/null >/dev/null || true
        sleep 0.08
    fi
    if [ -f "$MPV_PID_FILE" ]; then
        local old_mpv_pid
        old_mpv_pid=$(cat "$MPV_PID_FILE" 2>/dev/null || true)
        if [ -n "$old_mpv_pid" ] && kill -0 "$old_mpv_pid" 2>/dev/null; then
            kill -TERM "$old_mpv_pid" 2>/dev/null || true
            sleep 0.08
            if kill -0 "$old_mpv_pid" 2>/dev/null; then
                kill -KILL "$old_mpv_pid" 2>/dev/null || true
            fi
        fi
    fi
    pkill -TERM -f -- "--input-ipc-server=$MPV_SOCKET" 2>/dev/null || true
    if ! has_inprocess_engine; then
        rm -f "$MPV_SOCKET" 2>/dev/null || true
    fi
    rm -f "$MPV_PID_FILE" 2>/dev/null || true
}

if ! flock -n 200 2>/dev/null; then
    # Another instance is running — ask it to stop and wait for the lock.
    touch "$INTERRUPT_FLAG"
    stop_existing_mpv
    if [ -f "$RUNTIME_DIR/pid" ]; then
        OLD_PID=$(cat "$RUNTIME_DIR/pid" 2>/dev/null)
        if [ -n "$OLD_PID" ] && [ "$OLD_PID" != "$$" ]; then
            kill -TERM "$OLD_PID" 2>/dev/null || true
        fi
    fi
    if ! flock -w 5 200 2>/dev/null; then
        exit 0
    fi
    rm -f "$INTERRUPT_FLAG"
else
    rm -f "$INTERRUPT_FLAG"
    # Quit any lingering mpv from a previous --keep-open=yes session or HUD replay
    stop_existing_mpv
fi
MY_OWNER="speak:$$:$(date +%s%N 2>/dev/null || echo $$)"
echo "$$" > "$RUNTIME_DIR/pid"
printf '%s\n' "$MY_OWNER" > "$MPV_OWNER_FILE"

# Temporary file management
declare -a TEMP_FILES=()
SYNTH_PID=""
APPEND_PID=""
MPV_PID=""
KEEP_MPV_ALIVE=0
cleanup_temp_files() {
    for temp_file in "${TEMP_FILES[@]}"; do
        rm -f "$temp_file" 2>/dev/null
    done
    if [ -n "$SYNTH_PID" ] && kill -0 "$SYNTH_PID" 2>/dev/null; then
        kill -TERM "$SYNTH_PID" 2>/dev/null || true
    fi
    if [ -n "$APPEND_PID" ] && kill -0 "$APPEND_PID" 2>/dev/null; then
        kill -TERM "$APPEND_PID" 2>/dev/null || true
    fi
    # Only touch shared runtime files if WE are still the active mpv owner
    CUR_OWNER=""
    if [ -f "$MPV_OWNER_FILE" ]; then
        CUR_OWNER=$(cat "$MPV_OWNER_FILE" 2>/dev/null || true)
    fi
    if [ "$CUR_OWNER" = "$MY_OWNER" ]; then
        if [ -f "$RUNTIME_DIR/pid" ] && [ "$(cat "$RUNTIME_DIR/pid" 2>/dev/null)" = "$$" ]; then
            rm -f "$RUNTIME_DIR/pid" 2>/dev/null || true
        fi
        # When exiting cleanly at EOF with --keep-open=yes, keep mpv & socket alive for instant Replay
        if [ "$KEEP_MPV_ALIVE" -eq 1 ] && { has_inprocess_engine || { [ -n "$MPV_PID" ] && kill -0 "$MPV_PID" 2>/dev/null; }; }; then
            echo "IDLE" > "$TTS_STATUS_FILE"
        else
            if has_inprocess_engine; then
                echo '{"command":["stop"]}' | socat -t 0.3 - "$MPV_SOCKET" 2>/dev/null >/dev/null || true
            elif [ -n "$MPV_PID" ] && kill -0 "$MPV_PID" 2>/dev/null; then
                echo '{"command":["quit"]}' | socat -t 0.2 - "$MPV_SOCKET" 2>/dev/null >/dev/null || true
                sleep 0.05
                if kill -0 "$MPV_PID" 2>/dev/null; then
                    kill -TERM "$MPV_PID" 2>/dev/null || true
                fi
            fi
            if ! has_inprocess_engine; then
                rm -f "$MPV_SOCKET" 2>/dev/null || true
            fi
            rm -f "$MPV_PID_FILE" 2>/dev/null || true
            echo "IDLE" > "$TTS_STATUS_FILE"
        fi
    elif [ "$KEEP_MPV_ALIVE" -ne 1 ] && [ -n "$MPV_PID" ] && kill -0 "$MPV_PID" 2>/dev/null; then
        # Ownership moved to a new player — ensure OUR own mpv child never stays orphaned
        kill -TERM "$MPV_PID" 2>/dev/null || true
    fi
}
trap 'cleanup_temp_files' EXIT

create_temp_file() {
    local suffix="${1:-}"
    local temp_file
    temp_file=$(mktemp -t "tts-XXXXXX$suffix")
    TEMP_FILES+=("$temp_file")
    echo "$temp_file"
}

# ── Dependency check ──────────────────────────────────────────────────────────
for cmd in edge-tts mpv python3; do
    if ! command -v "$cmd" &>/dev/null; then
        notify-send "TTS Error" "Missing dependency: $cmd"
        exit 1
    fi
done
if [ -z "$OVERRIDE_TEXT" ] && ! command -v xsel &>/dev/null && ! command -v wl-paste &>/dev/null; then
    notify-send "TTS Error" "Missing dependency: xsel or wl-clipboard"
    exit 1
fi

# ── Acquire & validate text before wiping work dir ────────────────────────────
WINDOW_TITLE=""
if command -v xdotool &>/dev/null; then
    WINDOW_TITLE=$(xdotool getactivewindow getwindowname 2>/dev/null || true)
fi

TEXT=$(acquire_input_text)
if [ -z "$TEXT" ]; then
    debug "Empty text, exiting"
    if [ -z "$OVERRIDE_TEXT" ] && [ -z "$FILE_INPUT" ] && [ -z "$URL_INPUT" ] && command -v notify-send >/dev/null 2>&1; then
        command notify-send -t 2500 -a "Speak a Loud" -i "dialog-information" \
            "Speak a Loud" "No text selected or in clipboard to read aloud." >/dev/null 2>&1 &
    fi
    exit 0
fi

# Normalize boolean strings (handles yes/no, TRUE/FALSE from YAD, true/false, 1/0)
normalize_bool() {
    local val="${1:-}"
    local def="${2:-no}"
    case "${val,,}" in
        yes|true|1|on)  echo "yes" ;;
        no|false|0|off) echo "no" ;;
        *)              echo "$def" ;;
    esac
}

# Safely read the first non-empty line from the first existing config file
read_cfg_first() {
    local def="$1"
    shift
    local f val
    for f in "$@"; do
        if [ -f "$f" ]; then
            val=$(head -n 1 "$f" 2>/dev/null | tr -d '\r\n')
            if [ -n "$val" ]; then
                printf '%s' "$val"
                return 0
            fi
        fi
    done
    printf '%s' "$def"
}

# Guarantee rate matches edge-tts requirement: ^[+-][0-9]+%$
normalize_rate() {
    local raw="${1:-}"
    local def="${2:-+0%}"
    local num
    num=$(printf '%s' "$raw" | grep -oE '[+-]?[0-9]+' | head -n 1)
    if [ -z "$num" ]; then
        printf '%s' "$def"
        return 0
    fi
    num=$((10#${num#+}))
    [ "$num" -gt 100 ] && num=100
    [ "$num" -lt -50 ] && num=-50
    if [ "$num" -ge 0 ]; then
        printf '+%d%%' "$num"
    else
        printf '%d%%' "$num"
    fi
}

# ── Read config with CLI overrides taking priority ────────────────────────────
EN_VOICE="${OVERRIDE_EN_VOICE:-$(read_cfg_first "en-US-ChristopherNeural" "$CONFIG_DIR/voice" "$CONFIG_DIR/voice_en")}"
AR_VOICE="${OVERRIDE_AR_VOICE:-$(read_cfg_first "ar-SA-HamedNeural" "$CONFIG_DIR/arabic_voice" "$CONFIG_DIR/voice_ar")}"
DE_VOICE="${OVERRIDE_DE_VOICE:-$(read_cfg_first "de-DE-ConradNeural" "$CONFIG_DIR/german_voice" "$CONFIG_DIR/voice_de")}"

RAW_EN_RATE="${OVERRIDE_EN_RATE:-$(read_cfg_first "+0%" "$CONFIG_DIR/rate" "$CONFIG_DIR/rate_en")}"
RAW_AR_RATE="${OVERRIDE_AR_RATE:-$(read_cfg_first "+0%" "$CONFIG_DIR/arabic_rate" "$CONFIG_DIR/rate_ar")}"
RAW_DE_RATE="${OVERRIDE_DE_RATE:-$(read_cfg_first "+0%" "$CONFIG_DIR/german_rate" "$CONFIG_DIR/rate_de")}"
EN_RATE=$(normalize_rate "$RAW_EN_RATE" "+0%")
AR_RATE=$(normalize_rate "$RAW_AR_RATE" "+0%")
DE_RATE=$(normalize_rate "$RAW_DE_RATE" "+0%")
TTS_PITCH="${OVERRIDE_PITCH:-$(read_cfg_first "+0Hz" "$CONFIG_DIR/pitch")}"
if ! [[ "$TTS_PITCH" =~ ^[+-]?[0-9]+(Hz|%)?$ ]]; then
    TTS_PITCH="+0Hz"
fi

SOURCE_LANG="${OVERRIDE_SOURCE_LANG:-$(read_cfg_first "auto" "$CONFIG_DIR/source_language" "$CONFIG_DIR/translate_from")}"
case "${SOURCE_LANG,,}" in
    en|ar|de) SOURCE_LANG="${SOURCE_LANG,,}" ;;
    *)        SOURCE_LANG="auto" ;;
esac
RAW_TRANSLATE_ENABLED="${OVERRIDE_TRANSLATE_ENABLED:-$(read_cfg_first "no" "$CONFIG_DIR/translate_enabled")}"
TRANSLATE_ENABLED=$(normalize_bool "$RAW_TRANSLATE_ENABLED" "no")
TRANSLATE_PROVIDER="${OVERRIDE_TRANSLATE_PROVIDER:-$(read_cfg_first "deepl" "$CONFIG_DIR/translate_provider")}"
TRANSLATE_TARGET="${OVERRIDE_TRANSLATE_TARGET:-$(read_cfg_first "" "$CONFIG_DIR/translate_target" "$CONFIG_DIR/translate_to")}"
TRANSLATE_KEY="${OVERRIDE_TRANSLATE_KEY:-$(read_cfg_first "" "$CONFIG_DIR/translate_api_key")}"

RAW_PAUSE_PUNCT="${OVERRIDE_PAUSE_PUNCTUATION:-$(read_cfg_first "no" "$CONFIG_DIR/pause_punctuation")}"
PAUSE_PUNCTUATION=$(normalize_bool "$RAW_PAUSE_PUNCT" "no")
PAUSE_DELAY_MS="${OVERRIDE_PAUSE_DELAY_MS:-$(read_cfg_first "100" "$CONFIG_DIR/pause_delay_ms" "$CONFIG_DIR/pause_delay")}"
if ! [[ "$PAUSE_DELAY_MS" =~ ^[0-9]+$ ]] || [ "$PAUSE_DELAY_MS" -lt 0 ] || [ "$PAUSE_DELAY_MS" -gt 2000 ]; then
    PAUSE_DELAY_MS=100
fi

FILTER_MARKDOWN=$(normalize_bool "$(read_cfg_first "yes" "$CONFIG_DIR/filter_markdown")" "yes")
FILTER_URLS=$(normalize_bool "$(read_cfg_first "yes" "$CONFIG_DIR/filter_urls")" "yes")
FILTER_CODE=$(normalize_bool "$(read_cfg_first "no" "$CONFIG_DIR/skip_code" "$CONFIG_DIR/filter_code")" "no")
REPLACE_SYMBOLS=$(normalize_bool "$(read_cfg_first "yes" "$CONFIG_DIR/replace_symbols")" "yes")
USE_LEXICON=$(normalize_bool "$(read_cfg_first "yes" "$CONFIG_DIR/use_lexicon")" "yes")
ADAPTIVE_PROSODY=$(normalize_bool "$(read_cfg_first "yes" "$CONFIG_DIR/adaptive_prosody")" "yes")
VOICE_CLARITY_EQ=$(normalize_bool "${OVERRIDE_VOICE_CLARITY:-$(read_cfg_first "no" "$CONFIG_DIR/voice_clarity_eq")}" "no")
FIRST_CHUNK_MAX="${OVERRIDE_FIRST_CHUNK:-$(read_cfg_first "140" "$CONFIG_DIR/first_chunk_max")}"
MAX_SEGMENT_CHARS="${OVERRIDE_MAX_SEG:-$(read_cfg_first "280" "$CONFIG_DIR/max_segment_chars")}"
SUMMARIZE_ARG="no"
[ "${SUMMARIZE_MODE:-no}" = "yes" ] && SUMMARIZE_ARG="yes"

# ── Optional: Per-App Speech Profile Rules ────────────────────────────────────
APP_RULE_SPEED=""
APP_RULES_FILE="$CONFIG_DIR/app_rules.json"
if [ -f "$APP_RULES_FILE" ] && command -v xprop &>/dev/null && command -v xdotool &>/dev/null; then
    ACTIVE_WID=$(xdotool getactivewindow 2>/dev/null || true)
    if [ -n "$ACTIVE_WID" ]; then
        ACTIVE_CLASS=$(xprop -id "$ACTIVE_WID" WM_CLASS 2>/dev/null | tr '[:upper:]' '[:lower:]' | tr -d '"' | tr ',' ' ')
        for c in $ACTIVE_CLASS; do
            RULE_SPD=$(python3 -c "import json, sys; r = json.load(open(sys.argv[1])).get(sys.argv[2], {}); print(r.get('speed', ''))" "$APP_RULES_FILE" "$c" 2>/dev/null || true)
            if [ -n "$RULE_SPD" ] && [ -z "$OVERRIDE_SPEED" ]; then
                APP_RULE_SPEED="$RULE_SPD"
                debug "Applied per-app rule for class '$c': speed $RULE_SPD"
                break
            fi
        done
    fi
fi

# ── Optional: translate text before TTS ───────────────────────────────────────
if [ "$TRANSLATE_ENABLED" = "yes" ] && [ -n "$TRANSLATE_TARGET" ] && [ -n "$TRANSLATE_KEY" ]; then
    TRANSLATED=$(printf '%s' "$TEXT" | python3 "$SCRIPT_DIR/translate_text.py" \
        --provider "$TRANSLATE_PROVIDER" \
        --target "$TRANSLATE_TARGET" \
        --api-key "$TRANSLATE_KEY" 2>&1)
    TRANSLATE_STATUS=$?
    if [ "$TRANSLATE_STATUS" -ne 0 ]; then
        if [ -n "$OVERRIDE_TEXT" ]; then
            echo "STATUS:ERROR"
            notify-send "TTS Translation Error" "${TRANSLATED:-Translation failed.}"
            exit 1
        fi
        exit 0
    fi
    TEXT="$TRANSLATED"
fi

# ── Clean work dir and run unified Python text processor & segmenter ──────────
rm -rf "$WORK_DIR"
mkdir -p "$WORK_DIR"
chmod 700 "$WORK_DIR" 2>/dev/null || true

SEG_COUNT=$(printf '%s' "$TEXT" | python3 "$SCRIPT_DIR/tts_text_processor.py" \
    --workdir "$WORK_DIR" \
    --source-lang "$SOURCE_LANG" \
    --pause-punctuation "$PAUSE_PUNCTUATION" \
    --filter-markdown "$FILTER_MARKDOWN" \
    --filter-urls "$FILTER_URLS" \
    --filter-code "$FILTER_CODE" \
    --replace-symbols "$REPLACE_SYMBOLS" \
    --use-lexicon "$USE_LEXICON" \
    --adaptive-prosody "$ADAPTIVE_PROSODY" \
    --first-chunk-max "$FIRST_CHUNK_MAX" \
    --max-segment-chars "$MAX_SEGMENT_CHARS" \
    --summarize "$SUMMARIZE_ARG" 2>/dev/null)

if [ -z "$SEG_COUNT" ] || ! [ "$SEG_COUNT" -ge 1 ] 2>/dev/null; then
    if [ -n "$OVERRIDE_TEXT" ]; then
        echo "STATUS:ERROR"
        notify-send "TTS Error" "Text contains no speakable content (e.g., only punctuation)."
        exit 1
    fi
    exit 0
fi

# ── Cache helpers ─────────────────────────────────────────────────────────────
CACHE_DIR="$HOME/.cache/speak-aloud"
mkdir -p "$CACHE_DIR"

# Prune cache entries not used in the last 30 days in background
find "$CACHE_DIR" -name '*.mp3' -type f -atime +30 -delete 2>/dev/null 200>&- &

cache_key() {
    local voice="$1" rate="$2" text="$3"
    if [ -z "$voice" ] || [ -z "$text" ]; then
        echo "invalid"
        return 1
    fi
    local extra=""
    if [ "$TRANSLATE_ENABLED" = "yes" ] && [ -n "$TRANSLATE_TARGET" ]; then
        extra="${TRANSLATE_PROVIDER}:${TRANSLATE_TARGET}"
    fi
    printf '%s\x1f%s\x1f%s\x1f%s' "$voice" "$rate" "$text" "$extra" | sha256sum | cut -d' ' -f1
}

cache_path() {
    echo "$CACHE_DIR/$(cache_key "$1" "$2" "$3").mp3"
}

cache_store() {
    local src="$1" dest="$2" tmp
    tmp="${dest}.tmp.$$"
    cp "$src" "$tmp" && mv "$tmp" "$dest"
}

silence_file_for_delay() {
    local ms="$1"
    local dest="$CACHE_DIR/silence_${ms}ms.mp3"
    if [ -f "$dest" ]; then
        echo "$dest"
        return 0
    fi
    local tmp="${dest}.tmp.$$"
    local sec
    sec=$(printf '%s.%02d' "$((ms / 1000))" "$((ms % 1000 / 10))")
    if ffmpeg -y -f lavfi -i "anullsrc=r=24000:cl=mono" -t "$sec" -acodec libmp3lame -b:a 48k "$tmp" 2>/dev/null; then
        mv "$tmp" "$dest"
        echo "$dest"
        return 0
    fi
    rm -f "$tmp"
    echo ""
    return 1
}

generate_audio() {
    local voice="$1" rate="$2" text="$3" audio="$4" lang="${5:-en}"
    local tmp_stderr tmp_audio attempt delay
    local rate_args=()
    [ -n "$rate" ] && [ "$rate" != "+0%" ] && [ "$rate" != "0%" ] && rate_args+=(--rate="$rate")
    [ -n "$TTS_PITCH" ] && [ "$TTS_PITCH" != "+0Hz" ] && rate_args+=(--pitch="$TTS_PITCH")
    tmp_stderr=$(create_temp_file)
    tmp_audio=$(create_temp_file ".mp3")

    # 1. Fast path: Persistent Async Python Worker over UNIX socket ($SYNTH_SOCKET)
    #    (uses in-memory edge_tts.Communicate, SHA256 cache, and falls back to local Piper ONNX if available)
    if [ -f "$SCRIPT_DIR/tts_synth_worker.py" ]; then
        if python3 "$SCRIPT_DIR/tts_synth_worker.py" \
            --text "$text" \
            --voice "$voice" \
            --rate "${rate:-+0%}" \
            --pitch "${TTS_PITCH:-+0Hz}" \
            --lang "$lang" \
            --output "$tmp_audio" \
            --socket "$SYNTH_SOCKET" 2>"$tmp_stderr"; then
            if [ -s "$tmp_audio" ]; then
                mv "$tmp_audio" "$audio"
                local tmp_words="${tmp_audio%.mp3}.words.json"
                if [ -f "$tmp_words" ]; then
                    mv "$tmp_words" "${audio%.mp3}.words.json" 2>/dev/null || true
                fi
                rm -f "$tmp_stderr" "$tmp_audio"
                return 0
            fi
        fi
    fi

    # 2. Secondary path: edge-tts CLI with exponential backoff
    local clean_cli_text
    clean_cli_text=$(printf '%s' "$text" | sed -E 's/<[^>]*>/ /g; s/[[:space:]]+/ /g')
    for attempt in 1 2 3 4 5; do
        : > "$tmp_stderr"
        if edge-tts --voice "$voice" "${rate_args[@]}" --text "$clean_cli_text" --write-media "$tmp_audio" 2>"$tmp_stderr"; then
            if [ -s "$tmp_audio" ] && file "$tmp_audio" 2>/dev/null | grep -qi "audio\|mpeg"; then
                mv "$tmp_audio" "$audio"
                rm -f "$tmp_stderr" "$tmp_audio"
                return 0
            fi
        fi

        if grep -qiE 'WSServerHandshakeError: 403|Invalid response status.*403|403.*Invalid response status' "$tmp_stderr"; then
            if [ "$attempt" -lt 3 ]; then
                delay=$(( attempt + 1 ))
                [ -n "$OVERRIDE_TEXT" ] && echo "STATUS:RETRYING"
                echo "RETRYING" > "$TTS_STATUS_FILE"
                sleep "$delay"
                continue
            fi
        elif grep -q -i "timeout\|connection\|websocket" "$tmp_stderr"; then
            if [ "$attempt" -lt 5 ]; then
                delay=$(( 2 ** attempt ))
                [ -n "$OVERRIDE_TEXT" ] && echo "STATUS:RETRYING"
                echo "RETRYING" > "$TTS_STATUS_FILE"
                sleep "$delay"
                continue
            fi
        elif grep -q -i "rate.*limit\|429\|too many" "$tmp_stderr"; then
            if [ "$attempt" -lt 5 ]; then
                delay=$(( 3 * attempt ))
                [ -n "$OVERRIDE_TEXT" ] && echo "STATUS:RETRYING"
                echo "RETRYING" > "$TTS_STATUS_FILE"
                sleep "$delay"
                continue
            fi
        else
            if [ "$attempt" -lt 3 ]; then
                sleep 0.25
                continue
            fi
        fi
        break
    done

    # 3. Offline fallback: espeak-ng -> WAV/MP3 if both edge-tts and piper failed
    if command -v espeak-ng &>/dev/null; then
        local tmp_wav
        tmp_wav=$(create_temp_file ".wav")
        if espeak-ng -v "${lang:-en}" -w "$tmp_wav" -- "$text" 2>/dev/null && [ -s "$tmp_wav" ]; then
            if command -v ffmpeg &>/dev/null && ffmpeg -y -loglevel error -i "$tmp_wav" -codec:a libmp3lame -b:a 48k "$tmp_audio" 2>/dev/null && [ -s "$tmp_audio" ]; then
                mv "$tmp_audio" "$audio"
            else
                mv "$tmp_wav" "$audio"
            fi
            rm -f "$tmp_stderr" "$tmp_audio" "$tmp_wav"
            return 0
        fi
        rm -f "$tmp_wav"
    fi

    local actual_err
    actual_err=$(tail -n 1 "$tmp_stderr" 2>/dev/null | tr -d '\r')
    echo "Speech synthesis error: ${actual_err:-Failed to generate speech.}" >&2
    rm -f "$tmp_stderr" "$tmp_audio"
    return 1
}

# ═════════════════════════════════════════════════════════════════════════════
# UNIFIED PROGRESSIVE GENERATION & PLAYBACK PIPELINE
# ═════════════════════════════════════════════════════════════════════════════

[ -n "$OVERRIDE_TEXT" ] && echo "STATUS:GENERATING"
echo "GENERATING" > "$TTS_STATUS_FILE"

BATTERY_SAVER=$(normalize_bool "$(read_cfg_first "yes" "$CONFIG_DIR/battery_saver")" "yes")
IS_ON_BATTERY=0
if [ "$BATTERY_SAVER" = "yes" ]; then
    for b in /sys/class/power_supply/BAT*/status; do
        if [ -f "$b" ] && grep -qi "Discharging" "$b" 2>/dev/null; then
            IS_ON_BATTERY=1
            break
        fi
    done
fi

PIDS=""
for i in $(seq 0 $((SEG_COUNT - 1))); do
    PAD=$(printf "%03d" "$i")
    LANG=$(cat "$WORK_DIR/seg_${PAD}.lang")

    if [ "$LANG" = "ar" ]; then VOICE="$AR_VOICE"; RATE="$AR_RATE"
    elif [ "$LANG" = "de" ]; then VOICE="$DE_VOICE"; RATE="$DE_RATE"
    else VOICE="$EN_VOICE"; RATE="$EN_RATE"; fi

    if [ -n "$OVERRIDE_SPEED" ] && [ -z "$OVERRIDE_EN_RATE" ] && [ -z "$OVERRIDE_AR_RATE" ] && [ -z "$OVERRIDE_DE_RATE" ]; then
        RATE="+0%"
    fi

    printf '%s\n' "$RATE" > "$WORK_DIR/seg_${PAD}.rate"
    printf '%s\n' "$VOICE" > "$WORK_DIR/seg_${PAD}.voice"
done

# Launch single YouTube-style bounded async streaming coordinator:
# - When the daemon's localhost HTTP chunked streamer ($RUNTIME_DIR/stream_info.json) is live,
#   mpv streams seg_000 byte-by-byte as Edge TTS frames arrive (~120ms first sound!) while the
#   background coordinator skips seg_000 and prefetches seg_001, seg_002, ... in ascending order.
# - Otherwise, synthesizes seg_000 FIRST with exclusive priority before prefetching seg_001+.
STREAM_CONCURRENCY=3
[ "$IS_ON_BATTERY" -eq 1 ] && STREAM_CONCURRENCY=2

LIVE_STREAM_URL=""
if [ "$TTS_MODE" = "play" ] && [ -f "$RUNTIME_DIR/stream_info.json" ]; then
    LIVE_STREAM_URL=$(python3 -c "
import json, os, socket, sys, urllib.parse
info_path, workdir, pitch = sys.argv[1], sys.argv[2], sys.argv[3]
try:
    info = json.load(open(info_path, 'r', encoding='utf-8'))
    host = info.get('host', '127.0.0.1')
    port = int(info.get('port', 0))
    tok = info.get('token', '')
    if host == '127.0.0.1' and port > 0 and tok:
        with socket.create_connection((host, port), timeout=0.15):
            pass
        qs = urllib.parse.urlencode({'token': tok, 'workdir': workdir, 'idx': '0', 'pitch': pitch})
        print(f'http://{host}:{port}/stream?{qs}')
except Exception:
    pass
" "$RUNTIME_DIR/stream_info.json" "$WORK_DIR" "${TTS_PITCH:-+0Hz}" 2>/dev/null || true)
fi

SKIP_FIRST_ARGS=()
if [ -n "$LIVE_STREAM_URL" ]; then
    SKIP_FIRST_ARGS=(--skip-first)
fi

if [ -f "$SCRIPT_DIR/tts_synth_worker.py" ]; then
    python3 "$SCRIPT_DIR/tts_synth_worker.py" \
        --stream-workdir "$WORK_DIR" \
        --seg-count "$SEG_COUNT" \
        --pitch "${TTS_PITCH:-+0Hz}" \
        --concurrency "$STREAM_CONCURRENCY" \
        --socket "$SYNTH_SOCKET" \
        --interrupt-flag "$INTERRUPT_FLAG" \
        "${SKIP_FIRST_ARGS[@]}" 200>&- &
    SYNTH_PID=$!
    PIDS="$SYNTH_PID"
else
    # Fallback sequential synthesis if worker module is missing
    (
        for i in $(seq 0 $((SEG_COUNT - 1))); do
            [ -f "$INTERRUPT_FLAG" ] && exit 0
            PAD=$(printf "%03d" "$i")
            LANG=$(cat "$WORK_DIR/seg_${PAD}.lang")
            SEG_TEXT=$(cat "$WORK_DIR/seg_${PAD}.txt")
            VOICE=$(cat "$WORK_DIR/seg_${PAD}.voice")
            RATE=$(cat "$WORK_DIR/seg_${PAD}.rate")
            AUDIO="$WORK_DIR/seg_${PAD}.mp3"
            STATUS_PATH="$WORK_DIR/seg_${PAD}.status"
            echo "processing" > "$STATUS_PATH"
            if generate_audio "$VOICE" "$RATE" "$SEG_TEXT" "$AUDIO" "$LANG" 2>"$WORK_DIR/err_${PAD}.txt" && [ -s "$AUDIO" ]; then
                echo "completed" > "$STATUS_PATH"
            else
                echo "failed" > "$STATUS_PATH"
            fi
        done
    ) 200>&- &
    SYNTH_PID=$!
    PIDS="$SYNTH_PID"
fi

# ── Wait for first MP3 (or start mpv immediately on live HTTP chunked stream!) ──
FIRST_FILE=""
CURRENT_IDX=-1

if [ -n "$LIVE_STREAM_URL" ]; then
    FIRST_FILE="$LIVE_STREAM_URL"
    CURRENT_IDX=0
    debug "Progressive: starting mpv directly on localhost HTTP chunked stream for seg_000"
else
# Wait specifically for seg_000 so the user always hears the beginning of their selection
for _ in $(seq 1 300); do
    if [ -f "$INTERRUPT_FLAG" ]; then
        exit 0
    fi
    if [ -f "$WORK_DIR/seg_000.mp3" ] && [ -s "$WORK_DIR/seg_000.mp3" ]; then
        FIRST_FILE="$WORK_DIR/seg_000.mp3"
        CURRENT_IDX=0
        debug "Progressive: starting strictly on seg_000 (early text)"
        break
    fi
    # If seg_000 explicitly failed in background, immediately regenerate it with local fallback
    if [ "$(cat "$WORK_DIR/seg_000.status" 2>/dev/null)" = "failed" ]; then
        debug "Progressive: seg_000 failed in background, forcing immediate synchronous recovery"
        LANG=$(cat "$WORK_DIR/seg_000.lang" 2>/dev/null || echo "en")
        SEG_TEXT=$(cat "$WORK_DIR/seg_000.txt" 2>/dev/null || echo "")
        if [ "$LANG" = "ar" ]; then
            VOICE="$AR_VOICE"
        elif [ "$LANG" = "de" ]; then
            VOICE="$DE_VOICE"
        else
            VOICE="$EN_VOICE"
        fi
        RATE=$(cat "$WORK_DIR/seg_000.rate" 2>/dev/null || echo "+0%")
        if generate_audio "$VOICE" "$RATE" "$SEG_TEXT" "$WORK_DIR/seg_000.mp3" "$LANG" 2>/dev/null; then
            echo "completed" > "$WORK_DIR/seg_000.status"
            FIRST_FILE="$WORK_DIR/seg_000.mp3"
            CURRENT_IDX=0
            break
        fi
    fi
    sleep 0.04
done
fi

if [ -f "$INTERRUPT_FLAG" ]; then
    exit 0
fi

# In the ultra-rare event seg_000 cannot be synthesized, find the earliest available segment
if [ -z "$FIRST_FILE" ]; then
    for i in $(seq 0 $((SEG_COUNT - 1))); do
        PAD=$(printf "%03d" "$i")
        CAND="$WORK_DIR/seg_${PAD}.mp3"
        if [ -f "$CAND" ] && [ -s "$CAND" ]; then
            FIRST_FILE="$CAND"
            CURRENT_IDX=$i
            debug "Progressive fallback: starting on lowest available segment seg_$CURRENT_IDX"
            break
        fi
    done
fi

if [ -f "$INTERRUPT_FLAG" ]; then
    exit 0
fi

if [ -z "$FIRST_FILE" ]; then
    FAILED=0
    for pid in $PIDS; do
        wait "$pid" || FAILED=1
    done
    if [ -f "$INTERRUPT_FLAG" ]; then
        exit 0
    fi
    ERR_MSG=$(cat "$WORK_DIR"/err_*.txt 2>/dev/null | grep -v '^+' | grep . | head -1)
    [ -n "$OVERRIDE_TEXT" ] && echo "STATUS:ERROR"
    echo "ERROR" > "$TTS_STATUS_FILE"
    notify-send "TTS Error" "${ERR_MSG:-Failed to generate speech. Check your audio/network settings.}"
    exit 1
fi

SILENCE_FILE=""
if [ "$PAUSE_PUNCTUATION" = "yes" ] && [ "$PAUSE_DELAY_MS" -gt 0 ]; then
    SILENCE_FILE=$(silence_file_for_delay "$PAUSE_DELAY_MS")
fi

# ── Start mpv playback (unless --generate-only) ─────────────────────────────
if [ "$TTS_MODE" = "play" ]; then
    [ -n "$OVERRIDE_TEXT" ] && echo "STATUS:PLAYING"
    echo "PLAYING" > "$TTS_STATUS_FILE"
    if ! has_inprocess_engine; then
        rm -f "$MPV_SOCKET"
    fi

    DETECTED_LANG=$(cat "$WORK_DIR/seg_000.lang" 2>/dev/null || echo "en")
    case "${DETECTED_LANG,,}" in
        ar|de|en) LANG_KEY="${DETECTED_LANG,,}" ;;
        *)        LANG_KEY="en" ;;
    esac
    SPEED_LOCK=$(read_cfg_first "yes" "$CONFIG_DIR/speed_lock")
    GLOBAL_SPEED=$(read_cfg_first "1.0" "$CONFIG_DIR/global_speed")
    if [ "$SPEED_LOCK" = "yes" ]; then
        LANG_SPEED=""
        APP_RULE_SPEED=""
    else
        LANG_SPEED=$(read_cfg_first "" "$CONFIG_DIR/speed_${LANG_KEY}")
    fi
    INITIAL_SPEED="${OVERRIDE_SPEED:-${APP_RULE_SPEED:-${LANG_SPEED:-${GLOBAL_SPEED:-1.0}}}}"
    # Validate speed float (0.25 to 3.0)
    if ! awk -v s="$INITIAL_SPEED" 'BEGIN{exit !(s+0 >= 0.25 && s+0 <= 3.0)}' 2>/dev/null; then
        INITIAL_SPEED="1.0"
    fi
    debug "Speed resolved: initial=$INITIAL_SPEED lock=$SPEED_LOCK global=$GLOBAL_SPEED lang_${LANG_KEY}=${LANG_SPEED:-unset} app=${APP_RULE_SPEED:-unset} cli=${OVERRIDE_SPEED:-unset} chunks=$SEG_COUNT"

    USING_INPROCESS_ENGINE=0
    SESSION_GEN=""
    MPV_AF_STR=""
    if [ "$VOICE_CLARITY_EQ" = "yes" ]; then
        MPV_AF_STR="highpass=f=100,equalizer=f=3000:width_type=h:width=1000:g=3.5,acompressor"
    fi
    if has_inprocess_engine; then
        debug "Using in-process libmpv2 engine on $MPV_SOCKET for $FIRST_FILE (speed=$INITIAL_SPEED)"
        SESSION_GEN=$(TTS_LOAD_FILE="$FIRST_FILE" TTS_LOAD_SPEED="$INITIAL_SPEED" TTS_LOAD_AF="$MPV_AF_STR" TTS_LOAD_SOCK="$MPV_SOCKET" \
        python3 - <<'PY'
import json, os, socket
sock_path = os.environ['TTS_LOAD_SOCK']
payload = json.dumps({
    'command': [
        'load_session',
        {
            'files': [os.environ['TTS_LOAD_FILE']],
            'speed': float(os.environ['TTS_LOAD_SPEED']),
            'pause': False,
            'af': os.environ['TTS_LOAD_AF'],
        },
    ]
}) + '\n'
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
    s.settimeout(1.5)
    s.connect(sock_path)
    s.sendall(payload.encode('utf-8'))
    raw = s.recv(4096).decode('utf-8', errors='ignore').strip()
    try:
        gen = json.loads(raw).get('data', {}).get('gen', '')
        if gen != '':
            print(gen)
    except Exception:
        pass
PY
        )
        USING_INPROCESS_ENGINE=1
        MPV_PID=""
    else
        debug "Starting tts-mpv on $FIRST_FILE (seg_$CURRENT_IDX, speed=$INITIAL_SPEED)"
        MPV_AUDIO_FILTERS=()
        if [ -n "$MPV_AF_STR" ]; then
            MPV_AUDIO_FILTERS=(--af="$MPV_AF_STR")
        fi
        # Ensure bin/tts-mpv symlink exists so Linux sets cmdline[0] to tts-mpv
        TTS_MPV_BIN="$SCRIPT_DIR/bin/tts-mpv"
        REAL_MPV=$(command -v mpv 2>/dev/null || true)
        if [ -n "$REAL_MPV" ] && [ ! -L "$TTS_MPV_BIN" ]; then
            mkdir -p "$SCRIPT_DIR/bin"
            ln -sfn "$REAL_MPV" "$TTS_MPV_BIN" 2>/dev/null || true
        fi
        [ -x "$TTS_MPV_BIN" ] || TTS_MPV_BIN="mpv"
        PULSE_PROP='application.name="Speak a Loud" application.icon_name="speak-aloud" media.role="speech"' \
            "$TTS_MPV_BIN" "$FIRST_FILE" --no-video --title="Speak a Loud" --audio-client-name="speak-aloud" --no-terminal --idle=yes --keep-open=yes --gapless-audio=yes --audio-stream-silence=yes --audio-buffer=0.25 --speed="$INITIAL_SPEED" "${MPV_AUDIO_FILTERS[@]}" --input-ipc-server="$MPV_SOCKET" 200>&- &
        MPV_PID=$!
        printf '%s\n' "$MPV_PID" > "$MPV_PID_FILE" 2>/dev/null || true
    fi

    # Record history entry in background (safe env-var passing, no shell injection)
    (
        TTS_HIST_SCRIPT_DIR="$SCRIPT_DIR" \
        TTS_HIST_WORK_DIR="$WORK_DIR" \
        TTS_HIST_TITLE="${WINDOW_TITLE:-}" \
        TTS_HIST_LANG="${DETECTED_LANG:-en}" \
        python3 -c "
import sys, os
sys.path.insert(0, os.environ['TTS_HIST_SCRIPT_DIR'])
from tts_text_processor import record_spoken_history
txt_path = os.path.join(os.environ['TTS_HIST_WORK_DIR'], 'seg_000.txt')
txt = open(txt_path, 'r', encoding='utf-8').read() if os.path.exists(txt_path) else ''
record_spoken_history(os.environ.get('TTS_HIST_TITLE', ''), txt, os.environ.get('TTS_HIST_LANG', 'en'), 0.0)
" 2>/dev/null || true
    ) 200>&- &

    # Interactive desktop notification with transport actions
    if command -v notify-send >/dev/null 2>&1; then
        (
            if notify-send --help 2>&1 | grep -q -- '--action'; then
                ACT=$(notify-send -t 6000 -a "Speak a Loud" -i "speak-aloud" \
                    --action="pause=Pause" --action="stop=Stop" \
                    "Speak a Loud" "${WINDOW_TITLE:-Reading selection aloud}" 2>/dev/null || true)
                if [ "$ACT" = "pause" ]; then
                    bash "$SCRIPT_DIR/speak-pause.sh" 2>/dev/null || true
                elif [ "$ACT" = "stop" ]; then
                    bash "$SCRIPT_DIR/speak-stop.sh" 2>/dev/null || true
                fi
            fi
        ) 200>&- &
    fi

    # ── Background: append remaining segments in strict chronological order ──
    (
        exec 200>&-
        STALL_TICKS=0
        while true; do
            if [ "$USING_INPROCESS_ENGINE" -eq 1 ]; then
                if ! has_inprocess_engine || [ -f "$INTERRUPT_FLAG" ]; then
                    break
                fi
                if [ -f "$MPV_OWNER_FILE" ] && [ "$(cat "$MPV_OWNER_FILE" 2>/dev/null || true)" != "$MY_OWNER" ]; then
                    break
                fi
            elif ! kill -0 "$MPV_PID" 2>/dev/null; then
                break
            fi

            NEXT_IDX=$((CURRENT_IDX + 1))
            if [ "$NEXT_IDX" -ge "$SEG_COUNT" ]; then
                break
            fi
            NEXT_PAD=$(printf "%03d" "$NEXT_IDX")
            NEXT_FILE="$WORK_DIR/seg_${NEXT_PAD}.mp3"
            NEXT_STATUS=$(cat "$WORK_DIR/seg_${NEXT_PAD}.status" 2>/dev/null || echo "pending")

            if [ -f "$NEXT_FILE" ] && [ -s "$NEXT_FILE" ] && [ "$NEXT_STATUS" = "completed" ]; then
                STALL_TICKS=0
                # Re-check interrupt & ownership right before appending so stop() can never be raced
                if [ -f "$INTERRUPT_FLAG" ]; then
                    break
                fi
                if [ -f "$MPV_OWNER_FILE" ] && [ "$(cat "$MPV_OWNER_FILE" 2>/dev/null || true)" != "$MY_OWNER" ]; then
                    break
                fi
                if [ -S "$MPV_SOCKET" ]; then
                    # Item #4: Deduplicate playlist — skip if seek_global() already loaded seg_${NEXT_PAD}.mp3
                    if echo '{"command":["get_property","playlist"]}' | socat - "$MPV_SOCKET" 2>/dev/null | grep -Fq "seg_${NEXT_PAD}.mp3"; then
                        CURRENT_IDX=$NEXT_IDX
                        debug "Skipping already-queued seg_${NEXT_PAD}.mp3 (dedup)"
                    else
                        # Interleave natural sentence / question / paragraph pause from previous chunk's .pause file
                        PREV_PAD=$(printf "%03d" "$CURRENT_IDX")
                        SEG_PAUSE_MS=$(tr -dc '0-9' < "$WORK_DIR/seg_${PREV_PAD}.pause" 2>/dev/null || true)
                        CHUNK_SILENCE=""
                        if [ -n "$SEG_PAUSE_MS" ] && [ "$SEG_PAUSE_MS" -ge 50 ] 2>/dev/null; then
                            CHUNK_SILENCE=$(silence_file_for_delay "$SEG_PAUSE_MS")
                        elif [ -n "$SILENCE_FILE" ]; then
                            CHUNK_SILENCE="$SILENCE_FILE"
                        fi
                        # Check EOF & genuine user pause BEFORE appending silence!
                        # Appending silence first clears eof-reached while leaving pause=true (from --keep-open=yes),
                        # which falsely made speak.sh think the user paused and froze playback until Play was clicked!
                        IS_EOF=0
                        if echo '{"command":["get_property","eof-reached"]}' | socat - "$MPV_SOCKET" 2>/dev/null | grep -Eq '"data":[[:space:]]*true'; then
                            IS_EOF=1
                        fi
                        APPEND_MODE="append-play"
                        if [ "$IS_EOF" -eq 0 ] && echo '{"command":["get_property","pause"]}' | socat - "$MPV_SOCKET" 2>/dev/null | grep -Eq '"data":[[:space:]]*true'; then
                            APPEND_MODE="append"
                        fi
                        GEN_FIELD=""
                        [ -n "$SESSION_GEN" ] && GEN_FIELD=",\"gen\":$SESSION_GEN"
                        if [ -n "$CHUNK_SILENCE" ]; then
                            printf '{"command":["loadfile","%s","append"]%s}\n' "$CHUNK_SILENCE" "$GEN_FIELD" \
                                | socat - "$MPV_SOCKET" 2>/dev/null >/dev/null
                        fi
                        if printf '{"command":["loadfile","%s","%s"]%s}\n' "$NEXT_FILE" "$APPEND_MODE" "$GEN_FIELD" \
                                | socat - "$MPV_SOCKET" 2>/dev/null >/dev/null; then
                            if [ "$IS_EOF" -eq 1 ]; then
                                echo '{"command":["playlist-next"]}' | socat - "$MPV_SOCKET" 2>/dev/null >/dev/null || true
                                echo '{"command":["set_property","pause",false]}' | socat - "$MPV_SOCKET" 2>/dev/null >/dev/null || true
                            fi
                            CURRENT_IDX=$NEXT_IDX
                            debug "Appended seg_${NEXT_PAD}.mp3 (in-order, mode=$APPEND_MODE, eof_resume=$IS_EOF)"
                        fi
                    fi
                fi
            elif [ "$NEXT_STATUS" = "failed" ]; then
                STALL_TICKS=0
                # Attempt immediate recovery for this segment
                LANG=$(cat "$WORK_DIR/seg_${NEXT_PAD}.lang" 2>/dev/null || echo "en")
                SEG_TEXT=$(cat "$WORK_DIR/seg_${NEXT_PAD}.txt" 2>/dev/null || echo "")
                if [ "$LANG" = "ar" ]; then
                    VOICE="$AR_VOICE"
                elif [ "$LANG" = "de" ]; then
                    VOICE="$DE_VOICE"
                else
                    VOICE="$EN_VOICE"
                fi
                RATE=$(cat "$WORK_DIR/seg_${NEXT_PAD}.rate" 2>/dev/null || echo "+0%")
                if generate_audio "$VOICE" "$RATE" "$SEG_TEXT" "$NEXT_FILE" "$LANG" 2>/dev/null && [ -s "$NEXT_FILE" ]; then
                    echo "completed" > "$WORK_DIR/seg_${NEXT_PAD}.status"
                    if [ -S "$MPV_SOCKET" ]; then
                        PREV_PAD=$(printf "%03d" "$CURRENT_IDX")
                        SEG_PAUSE_MS=$(tr -dc '0-9' < "$WORK_DIR/seg_${PREV_PAD}.pause" 2>/dev/null || true)
                        CHUNK_SILENCE=""
                        if [ -n "$SEG_PAUSE_MS" ] && [ "$SEG_PAUSE_MS" -ge 50 ] 2>/dev/null; then
                            CHUNK_SILENCE=$(silence_file_for_delay "$SEG_PAUSE_MS")
                        elif [ -n "$SILENCE_FILE" ]; then
                            CHUNK_SILENCE="$SILENCE_FILE"
                        fi
                        # Check EOF & genuine user pause BEFORE appending silence!
                        IS_EOF=0
                        if echo '{"command":["get_property","eof-reached"]}' | socat - "$MPV_SOCKET" 2>/dev/null | grep -Eq '"data":[[:space:]]*true'; then
                            IS_EOF=1
                        fi
                        APPEND_MODE="append-play"
                        if [ "$IS_EOF" -eq 0 ] && echo '{"command":["get_property","pause"]}' | socat - "$MPV_SOCKET" 2>/dev/null | grep -Eq '"data":[[:space:]]*true'; then
                            APPEND_MODE="append"
                        fi
                        GEN_FIELD=""
                        [ -n "$SESSION_GEN" ] && GEN_FIELD=",\"gen\":$SESSION_GEN"
                        if [ -n "$CHUNK_SILENCE" ]; then
                            printf '{"command":["loadfile","%s","append"]%s}\n' "$CHUNK_SILENCE" "$GEN_FIELD" \
                                | socat - "$MPV_SOCKET" 2>/dev/null >/dev/null
                        fi
                        if printf '{"command":["loadfile","%s","%s"]%s}\n' "$NEXT_FILE" "$APPEND_MODE" "$GEN_FIELD" \
                                | socat - "$MPV_SOCKET" 2>/dev/null >/dev/null; then
                            if [ "$IS_EOF" -eq 1 ]; then
                                echo '{"command":["playlist-next"]}' | socat - "$MPV_SOCKET" 2>/dev/null >/dev/null || true
                                echo '{"command":["set_property","pause",false]}' | socat - "$MPV_SOCKET" 2>/dev/null >/dev/null || true
                            fi
                            CURRENT_IDX=$NEXT_IDX
                            debug "Recovered and appended seg_${NEXT_PAD}.mp3 (mode=$APPEND_MODE, eof_resume=$IS_EOF)"
                        fi
                    fi
                else
                    CURRENT_IDX=$NEXT_IDX
                    debug "Skipping unrecoverable seg_${NEXT_PAD}"
                fi
            fi

            ALL_DONE=1
            for pid in $PIDS; do
                if [ -f "/proc/$pid/status" ] && ! grep -q "^State:.*Z (zombie)" "/proc/$pid/status" && kill -0 "$pid" 2>/dev/null; then
                    ALL_DONE=0
                    break
                fi
            done

            if [ "$ALL_DONE" -eq 1 ]; then
                if [ "$NEXT_IDX" -ge "$SEG_COUNT" ]; then
                    break
                fi
                if { [ "$NEXT_STATUS" = "pending" ] || [ "$NEXT_STATUS" = "processing" ]; } && [ ! -s "$NEXT_FILE" ]; then
                    STALL_TICKS=$((STALL_TICKS + 1))
                    if [ "$STALL_TICKS" -ge 10 ]; then
                        debug "Background appender exiting: worker finished with seg_${NEXT_PAD} still ${NEXT_STATUS} and missing"
                        break
                    fi
                else
                    STALL_TICKS=0
                fi
            else
                STALL_TICKS=0
            fi
            sleep 0.05
        done
    ) &
    APPEND_PID=$!
fi

# ── Wait for all generation jobs to complete ─────────────────────────────────
FAILED=0
for pid in $PIDS; do
    wait "$pid" || FAILED=1
done

# Retry any failed segments once (handles transient rate limiting)
if [ "$FAILED" -ne 0 ]; then
    debug "Some segments failed; retrying missing ones..."
    for i in $(seq 0 $((SEG_COUNT - 1))); do
        PAD=$(printf "%03d" "$i")
        AUDIO="$WORK_DIR/seg_${PAD}.mp3"
        STATUS_PATH="$WORK_DIR/seg_${PAD}.status"
        if [ ! -f "$AUDIO" ] || [ ! -s "$AUDIO" ]; then
            LANG=$(cat "$WORK_DIR/seg_${PAD}.lang")
            SEG_TEXT=$(cat "$WORK_DIR/seg_${PAD}.txt")
            if [ "$LANG" = "ar" ]; then VOICE="$AR_VOICE"; RATE="$AR_RATE"
            elif [ "$LANG" = "de" ]; then VOICE="$DE_VOICE"; RATE="$DE_RATE"
            else VOICE="$EN_VOICE"; RATE="$EN_RATE"; fi
            CACHE_RATE_TAG="$RATE"
            if [ -n "$OVERRIDE_SPEED" ] && [ -z "$OVERRIDE_EN_RATE" ] && [ -z "$OVERRIDE_AR_RATE" ] && [ -z "$OVERRIDE_DE_RATE" ]; then
                RATE=""
                CACHE_RATE_TAG="_GUI_"
            fi
            echo "processing" > "$STATUS_PATH"
            CACHED=$(cache_path "$VOICE" "$CACHE_RATE_TAG" "$SEG_TEXT")
            if [ -f "$CACHED" ] && [ -s "$CACHED" ]; then
                cp "$CACHED" "$AUDIO"
                echo "completed" > "$STATUS_PATH"
                FAILED=0
            elif generate_audio "$VOICE" "$RATE" "$SEG_TEXT" "$AUDIO" "$LANG" 2>"$WORK_DIR/err_${PAD}.txt"; then
                cache_store "$AUDIO" "$CACHED"
                echo "completed" > "$STATUS_PATH"
                FAILED=0
            else
                echo "failed" > "$STATUS_PATH"
            fi
        fi
    done
fi

if [ "$FAILED" -ne 0 ] && [ ! -f "$INTERRUPT_FLAG" ]; then
    ERR_MSG=$(cat "$WORK_DIR"/err_*.txt 2>/dev/null | grep -v '^+' | grep . | head -1)
    notify-send "TTS Warning" "${ERR_MSG:-Some segments failed to generate.}"
fi

# Wait for live-streamed seg_000 to finish writing to disk before assembling full.mp3 / --output
if [ -n "$LIVE_STREAM_URL" ]; then
    for _ in $(seq 1 150); do
        if [ -f "$INTERRUPT_FLAG" ]; then
            break
        fi
        SEG0_ST=$(cat "$WORK_DIR/seg_000.status" 2>/dev/null || echo "")
        if [ "$SEG0_ST" = "failed" ]; then
            break
        fi
        if [ "$SEG0_ST" = "completed" ] && [ -s "$WORK_DIR/seg_000.mp3" ]; then
            break
        fi
        if [ -n "$MPV_PID" ] && ! kill -0 "$MPV_PID" 2>/dev/null; then
            break
        fi
        sleep 0.1
    done
fi

# Build combined full.mp3 in WORK_DIR via clean ffmpeg concat/normalization (Item #16)
mapfile -t SEG_MP3S < <(find "$WORK_DIR" -maxdepth 1 -name 'seg_*.mp3' | sort)
if [ "${#SEG_MP3S[@]}" -gt 0 ]; then
    if ! python3 "$SCRIPT_DIR/tts_text_processor.py" --assemble-mp3 "$WORK_DIR" "$WORK_DIR/full.mp3" --seg-count "$SEG_COUNT" 2>/dev/null; then
        cat "${SEG_MP3S[@]}" > "$WORK_DIR/full.mp3.tmp" 2>/dev/null && mv "$WORK_DIR/full.mp3.tmp" "$WORK_DIR/full.mp3"
    fi
fi

# Export to file if --output was requested
if [ -n "$OUTPUT_FILE" ] && [ "${#SEG_MP3S[@]}" -gt 0 ]; then
    if [ -s "$WORK_DIR/full.mp3" ]; then
        cp "$WORK_DIR/full.mp3" "$OUTPUT_FILE" 2>/dev/null || true
    elif ! python3 "$SCRIPT_DIR/tts_text_processor.py" --assemble-mp3 "$WORK_DIR" "$OUTPUT_FILE" --seg-count "$SEG_COUNT" 2>/dev/null; then
        cat "${SEG_MP3S[@]}" > "$OUTPUT_FILE" 2>/dev/null || true
    fi
fi

if [ "$TTS_MODE" = "generate" ]; then
    echo "IDLE" > "$TTS_STATUS_FILE"
    exit 0
fi

if [ -f "$INTERRUPT_FLAG" ]; then
    exit 0
fi

wait "$APPEND_PID" 2>/dev/null || true

# Poll mpv until genuine end-of-playlist (eof-reached on final track) or ownership handoff.
# Keeping mpv alive via --keep-open=yes avoids socket/status races during Replay and Seeking.
EOF_TICKS=0
while { [ "$USING_INPROCESS_ENGINE" -eq 1 ] && has_inprocess_engine; } || { [ -n "$MPV_PID" ] && kill -0 "$MPV_PID" 2>/dev/null; }; do
    if [ -f "$INTERRUPT_FLAG" ]; then
        break
    fi
    # Stop polling without touching socket/status if HUD or a newer speak.sh took ownership
    if [ -f "$MPV_OWNER_FILE" ] && [ "$(cat "$MPV_OWNER_FILE" 2>/dev/null || true)" != "$MY_OWNER" ]; then
        exit 0
    fi
    if [ -S "$MPV_SOCKET" ]; then
        PL_CNT=$(echo '{"command":["get_property","playlist-count"]}' | socat -t 0.3 - "$MPV_SOCKET" 2>/dev/null | sed -n 's/.*"data":[[:space:]]*\([0-9][0-9]*\).*/\1/p')
        if [ "$USING_INPROCESS_ENGINE" -eq 1 ] && [ -n "$PL_CNT" ] && [ "$PL_CNT" -eq 0 ]; then
            EMPTY_TICKS=$(( ${EMPTY_TICKS:-0} + 1 ))
            if [ "$EMPTY_TICKS" -ge 2 ]; then
                # Playback was genuinely stopped on the in-process engine
                break
            fi
        else
            EMPTY_TICKS=0
        fi
        if echo '{"command":["get_property","eof-reached"]}' | socat -t 0.3 - "$MPV_SOCKET" 2>/dev/null | grep -Eq '"data":[[:space:]]*true'; then
            PL_POS=$(echo '{"command":["get_property","playlist-pos"]}' | socat -t 0.3 - "$MPV_SOCKET" 2>/dev/null | sed -n 's/.*"data":[[:space:]]*\([0-9-][0-9-]*\).*/\1/p')
            CUR_FNAME=$(echo '{"command":["get_property","filename"]}' | socat -t 0.3 - "$MPV_SOCKET" 2>/dev/null | sed -n 's/.*"data":[[:space:]]*"\([^"]*\)".*/\1/p')
            LAST_SEG_NAME=$(printf 'seg_%03d.mp3' "$((SEG_COUNT - 1))")
            AT_TRUE_FINAL=0
            if [ "$CUR_FNAME" = "full.mp3" ] || [ "$CUR_FNAME" = "$LAST_SEG_NAME" ]; then
                AT_TRUE_FINAL=1
            elif [ "$SEG_COUNT" -le 1 ] && [ -n "$PL_CNT" ] && [ "$PL_CNT" -gt 0 ] && [ -n "$PL_POS" ] && [ "$PL_POS" -ge $((PL_CNT - 1)) ]; then
                AT_TRUE_FINAL=1
            fi
            if [ "$AT_TRUE_FINAL" -eq 1 ] && [ -n "$PL_CNT" ] && [ "$PL_CNT" -gt 0 ] && [ -n "$PL_POS" ] && [ "$PL_POS" -ge $((PL_CNT - 1)) ]; then
                EOF_TICKS=$((EOF_TICKS + 1))
                if [ "$EOF_TICKS" -ge 2 ]; then
                    # Genuine end-of-playlist: keep engine alive paused at EOF for instant Replay/Seek
                    debug "Reached true EOF: file=$CUR_FNAME pos=$PL_POS/$PL_CNT chunks=$SEG_COUNT (KEEP_MPV_ALIVE=1)"
                    KEEP_MPV_ALIVE=1
                    exit 0
                fi
            else
                EOF_TICKS=0
            fi
        else
            EOF_TICKS=0
        fi
    fi
    sleep 0.25
done

if [ -n "$MPV_PID" ]; then
    wait "$MPV_PID" 2>/dev/null || true
fi
