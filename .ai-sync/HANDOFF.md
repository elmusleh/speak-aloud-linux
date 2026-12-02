---
last_agent: Antigravity
timestamp: 2026-12-02T08:02:00+01:00
status: completed
current_phase: "Phase 20: Inline Bilingual Quotes, HTTP Chunked Streaming, Piper Warm Pool, Global HUD IPC, Language Override & Health Doctor"
current_task: "Implemented all 6 follow-up upgrades: inline multi-word foreign quote switching, authenticated localhost HTTP/1.1 chunked audio streaming into mpv, persistent PiperWarmPool with 300s idle teardown, 0600 HUD IPC socket + Super+H / Shift+Super+D global hotkeys, per-session Language Override submenu on HUD, and speak.sh --doctor [--fix] health & permission audit CLI."
stop_reason: completed
---
## What Was Completed

1. **Inline Bilingual Phrase Switching (`tts_text_processor.py`)**:
   - Added `_INLINE_QUOTE_RE`, `_detect_contrasting_quote_lang()`, and `_split_inline_bilingual_quotes()` in `classify_non_arabic_block()` so quoted foreign clauses (≥3 words with strong opposite-language lexical dominance) speak in their native voice while 1–2 word quotes and single foreign words stay in the host voice.

2. **Authenticated Localhost HTTP/1.1 Chunked Audio Streamer (`tts_synth_worker.py`, `speak.sh`, `tts_hud.py`)**:
   - Added `127.0.0.1` ephemeral-port HTTP/1.1 chunked streaming endpoint in `AsyncSynthServer` secured by a `0600` 128-bit token (`$RUNTIME_DIR/stream_info.json`) and restricted workdir roots.
   - `speak.sh` launches `mpv` directly on the live HTTP chunked stream for `seg_000` when active while passing `--skip-first` to `--stream-workdir` so `seg_001+` prefetch in parallel; `MPVTimelineController` maps `idx=<N>` URLs cleanly.

3. **Persistent Local Piper Neural Warm Pool (`tts_synth_worker.py`)**:
   - Implemented `PiperWarmPool` keeping a warm `piper --model <onnx> --json-input` worker process per model with 300s idle eviction, `atexit` shutdown, and seamless fallback to one-shot CLI synthesis.

4. **Global Desktop Hotkeys & HUD IPC (`tts-daemon.py`, `speak.sh`, `setup-tts-shortcuts.sh`)**:
   - Added `HUDCommandServer` (`$RUNTIME_DIR/hud.sock`, `0600`) and `send_hud_command()` supporting `toggle-edge-peek`, `dodge-corner`, `toggle`, `cycle-workflow`, and `set-workflow-mode:<mode>`.
   - Wired `speak.sh --hud <action>` and registered `Super+H` and `Shift+Super+D` in `setup-tts-shortcuts.sh`.

5. **Per-Session Language Override on Floating HUD (`tts_hud.py`)**:
   - Added `re_speak_with_lang()` and `🌐 Re-speak Language` submenu (`Auto-Detect`, `EN`, `DE`, `AR`) in `FloatingPlayerWindow.contextMenuEvent`.

6. **Health & Security Doctor CLI (`speak.sh --doctor [--fix]`, `tts_text_processor.py`)**:
   - Implemented `run_doctor_audit()` and `format_doctor_report()` auditing runtime/config `0700` perms, socket/`.cache_key` `0600` perms, settings JSON schema, stale sockets/PIDs/interrupt flags, and binaries/audio server, with safe `--fix` auto-repair.

7. **Automated Verification**:
   - Added 6 new test suites in `tests/test_tts_suite.py` (85 total; 81/81 sandbox-runnable tests passing, `py_compile` clean, `shellcheck -S warning` zero warnings).

## Work In Progress

None.

## Next Steps

- Restart `speak-aloud-daemon.service` (`systemctl --user restart speak-aloud-daemon.service`) to activate the new HTTP chunked streamer, `hud.sock` IPC server, and HUD Language Override menu.
- Optionally run `./setup-tts-shortcuts.sh` to register the new `Super+H` and `Shift+Super+D` Cinnamon desktop shortcuts, and `./speak.sh --doctor` to verify live host health.

## Files Modified

- `speak-aloud-linux/tts_text_processor.py`
- `speak-aloud-linux/tts_synth_worker.py`
- `speak-aloud-linux/tts-daemon.py`
- `speak-aloud-linux/tts_hud.py`
- `speak-aloud-linux/speak.sh`
- `speak-aloud-linux/setup-tts-shortcuts.sh`
- `speak-aloud-linux/tests/test_tts_suite.py`
- `speak-aloud-linux/CHANGELOG.md`
- `speak-aloud-linux/GUIDELINES.md`
- `speak-aloud-linux/SUGGESTIONS.md`
- `speak-aloud-linux/.ai-sync/PROGRESS.md`
- `speak-aloud-linux/.ai-sync/HANDOFF.md`
