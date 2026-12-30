---
read_when: Debugging playback speed jumps, stalled audio, premature EOF, duplicate engines, or inspecting Speak a Loud runtime logs.
---

# Logging & Forensic Debugging Guide

Speak a Loud writes bounded, rotating, metadata-only logs across its daemon, in-process `libmpv2` engine, HUD controller, and `speak.sh` pipeline so playback issues can be diagnosed without guessing.

## Log Files & Rotation

| File | Owner | Rotation & Size Cap | Permissions |
| --- | --- | --- | --- |
| `~/.local/share/speak-aloud/daemon.log` (or `$XDG_DATA_HOME/speak-aloud/daemon.log`) | `tts-daemon.py` (`tts-daemon`, `tts-hud`, `tts-libmpv`, `tts-synth`, `tts-mpris`) | `RotatingFileHandler`, 2 MB × 3 backups (max 8 MB) | `0600` (dir `0700`) |
| `$XDG_RUNTIME_DIR/speak-aloud-$UID/speak-debug.log` | `speak.sh` | Rotated to `speak-debug.log.1` at 1 MB (max 2 MB) | `0600` (dir `0700`) |

### Log Format

- **`daemon.log`**: `YYYY-MM-DD HH:MM:SS.mmm [LEVEL] [component pid=1234] message`
- **`speak-debug.log`**: `[HH:MM:SS.mmm] [pid=1234] message`

## Privacy Policy

- **Never log user content or secrets**: Spoken text, clipboard/selection contents, translation text, and API keys are never written to `daemon.log` or `speak-debug.log`.
- Only operational metadata is logged: PIDs, peer process names (`/proc/<pid>/comm` via `SO_PEERCRED`), session IDs, generation counters (`gen`), chunk counts, language codes, speed values, segment basenames (`seg_003.mp3`), and transport states.

## Key Events Recorded

- **Startup snapshot (`tts-daemon`)**: Logs daemon PID, runtime/config paths, `global_speed`, `speed_lock`, per-language speeds (`speed_en`/`speed_de`/`speed_ar`), `en_engine`, and synthesis rates (`rate_*`).
- **Speed changes (`tts-daemon`, `tts-hud`, `tts-libmpv`)**:
  - `Speed changed: 1.5x -> 1.75x (source=hud_menu|hud_wheel|hud_hotkey|tray_menu|settings_reload, lang=..., locked=...)`
  - `Speed synced from mpv: ...` (WARNING if `libmpv` ever reports a speed different from the controller's cached value)
  - `libmpv set_property speed=... peer=pid=1234(python3)` (identifies the exact external process that touched `mpv.sock`)
  - `Speed resolved: initial=... lock=... global=... lang_en=...` in `speak-debug.log`
- **Session & EOF lifecycle (`tts-hud`, `tts-libmpv`, `speak.sh`)**:
  - `Session start sid=... chunks=... speed=... locked=...`
  - `libmpv load_session gen=... files=... first=... speed=... pause=...`
  - `libmpv stop() -> gen=...` and `Rejected stale loadfile: file=... req_gen=... active_gen=... peer=...`
  - `Watchdog auto-resume: mid-session EOF pause on ...` (WARNING if `mpv` stalled at EOF with queued tracks ahead)
  - `Session reached EOF` / `Reached true EOF: file=... pos=.../... chunks=...`

## Quick Triage Commands

```bash
# 1. Inspect recent daemon + engine + HUD events
tail -n 80 ~/.local/share/speak-aloud/daemon.log

# 2. Trace every speed change and its exact caller / peer PID
grep -E "Speed|set_property speed|load_session" ~/.local/share/speak-aloud/daemon.log

# 3. Inspect recent speak.sh pipeline launches, appends, and EOF exits
tail -n 80 "$XDG_RUNTIME_DIR/speak-aloud-$(id -u)/speak-debug.log"

# 4. Run full health & config consistency check
python3 speak_aloud_cli.py doctor
```

## Pytest Isolation

[tests/conftest.py](tests/conftest.py) isolates `XDG_RUNTIME_DIR`, `XDG_DATA_HOME`, `CONFIG_DIR`, `MPV_SOCKET`, `HISTORY_FILE`, `STATS_FILE`, and `BOOKMARKS_FILE` per test so running `pytest` never pollutes your real `daemon.log`, `~/.config/tts_settings/`, or live audio sockets.
