---
last_agent: Antigravity
timestamp: 2026-12-29T16:00:00+01:00
status: completed
current_phase: "Movie Subtitles (CC) Fixed + Visual Searchable Settings Studio Refactor Complete"
current_task: "Fixed all 5 CC/Subtitles bugs (multi-monitor, wmctrl stays-on-top, persisted toggle, idle preview, edit-mode preservation) and refactored tts-settings.py into a clean 5-section searchable visual studio with 4 live previews; 99/99 tests passing."
stop_reason: completed
---
## What Was Completed

- **All P0/P1/P2 Deep Audit Fixes**:
  - Locked `request_id` persistent `mpv` IPC (`tts_hud.py`), `full.mp3` `.pause` offset sync, `\n\n` paragraph break preservation in `segment_by_language()`, unified `flock`-protected dict `queue.json`, `LIVE_STREAM_URL` `seg_000` wait & appender stall guard (`speak.sh`), `tts_mpris.py` `ctrl.seek_global()`, `speak-pause.sh` EOF replay, Kokoro/Supertonic cache keys & HTTP stream routing, 100% atomic cache & silence writes, `PiperWarmPool` stability fix, `tts_reader.py` Bubblewrap & chapter progress fixes, `tts-daemon.py` main-thread media-key signals & FD/pgrep cleanup, `tts-settings.py` negative rates & `custom_voice`, and code-generic-safe `apply_adaptive_prosody()`.
- **All Top 10 Feature Upgrades**:
  - Supertonic 3 offline multilingual (`EN/DE/AR`) engine, offline word-level karaoke timing estimation, local `127.0.0.1` OpenAI-compatible `POST /v1/audio/speech` endpoint, smart academic skip filters (`skip_citations`, `skip_footnotes_captions`, `pdf_margin_crop_pct`, `code_block_mode`), speed-scaled pause pacing (`tight | natural | relaxed`), chaptered `.m4b` audiobook export, Settings Studio engine/filter/pacing/ducking controls, GUI **Open File / URL…** & **Summarize** + Drag-and-Drop on HUD/Idle Orb, Recent Documents resume list, Live Transcript right-click **Fix Pronunciation…** / `.srt` export + auto-scroll pause, Save MP3 **Open Folder** toast, and `Super+P` / `Super+Q` (`toggle-queue-mode`) / `Super+T` / OCR shortcuts in `setup-tts-shortcuts.sh`.
- **Verification**: `97/97` pytest passing, `py_compile` clean across all 11 Python files, `shellcheck -S warning` clean across all 3 shell scripts, daemon restarted.

## Work In Progress

None.

## Next Steps

- Run `./setup-tts-shortcuts.sh` if you want to register the newly added `Super+P`, `Super+Q`, `Super+T`, and `Alt+Super+O` shortcuts on Cinnamon.
- Optionally `pip install supertonic` (for fast offline EN/DE/AR) or `pip install kokoro-onnx` (for offline English) and select them in Settings Studio.

## Files Modified

- `tts_text_processor.py`, `tts_reader.py`, `tts_synth_worker.py`
- `speak.sh`, `speak-pause.sh`, `tts_mpris.py`, `setup-tts-shortcuts.sh`, `tts-shared.json`
- `tts_hud.py`, `tts-daemon.py`, `tts-settings.py`
- `tests/test_tts_suite.py`
- `CHANGELOG.md`, `GUIDELINES.md`, `SUGGESTIONS.md`, `.ai-sync/HANDOFF.md`
