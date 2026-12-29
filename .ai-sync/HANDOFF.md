---
last_agent: Antigravity
timestamp: 2026-12-29T14:15:00+01:00
status: completed
current_phase: "Natural Speech Prosody, Punctuation Hygiene & Smart Pauses + Batches 1–5 Complete"
current_task: "Fixed punctuation artifacts (', .' / '. Item' / fake wrapped periods) and added natural pauses for sentences (280ms), questions (400ms), exclamations (350ms), and paragraphs (550ms); 96/96 tests passing."
stop_reason: completed
---
## What Was Completed

All 21 items in `TODO_BUGS_AND_IMPROVEMENTS.md` are implemented, verified, and committed across 5 clean commits:
1. **Batch 1 (`949f98c`)**: Fixed `#1` (no global `--start=+X`), `#2` (replace one-shot HTTP `seg_000` on replay), `#3` (`--keep-open=yes`, `eof-reached`, `$RUNTIME_DIR/mpv_owner` ownership tokens), `#5` (accurate `wave`/`mutagen`/`ffprobe` durations + `.dur` cache), `#16` (`ffmpeg` concat + `libmp3lame` normalization for `full.mp3` & Save MP3).
2. **Batch 2 (`fca31a4`)**: Completed `#4` (playlist deduplication), `#6` (`skip_to_end()` filename/end matching), `#7` (per-session workdir hygiene), `#8` (shared `build_mpv_cmd()` preserving Voice Clarity EQ), `#12` (explicit transport state machine + direct IPC `cycle pause`), `#20` (single-file `full.mp3` playback & seeking).
3. **Batch 3 (`a5e5428`)**: Completed `#9` (persisted speed init + manual session speed lock), `#10` (persistent reusable Unix IPC socket), `#11` (anchored `_relayout_window()` + stable label widths), `#13` (`IdleCornerOrb` OpenWhisper-style corner orb + Settings Studio config), `#15` (`group_chunks_into_sentences()`, auto-show Movie Subtitle Bar, `Ctrl+Scroll` font resize, resizable `LiveTranscriptWindow` with `QSizeGrip`).
4. **Batch 4 (`cc01cea`)**: Completed `#14` (`Queue | Recent History` tabs, `Queue Mode: ON/OFF` toggle + `speak.sh` auto-append toast, 1-click History replay & Promote-to-Queue), `#18` (Kokoro-82M offline English engine in `tts_synth_worker.py` + `TTSSettingsStore`).
5. **Batch 5**: Completed `#17` (OCR regression guard smoke test), `#19` (`tts_player_backend.py` & `tts_hud_widgets.py` modular facades), `#21` (full regression suite — **95/95 tests passing**, `py_compile` clean, `shellcheck -S warning` clean).

## Work In Progress

None.

## Next Steps

- Restart the user daemon (`systemctl --user restart speak-aloud-daemon.service`) to experience all upgrades live.
- Optionally install `kokoro-onnx` + download `kokoro-v1.0.onnx` & `voices-v1.0.bin` into `~/.local/share/kokoro/` to try Kokoro-82M offline English synthesis.

## Files Modified (All Batches)

- `tts_text_processor.py`, `tts_synth_worker.py`, `speak.sh`, `tts_hud.py`, `tts-settings.py`
- `tts_player_backend.py`, `tts_hud_widgets.py` (new modular facades)
- `tests/test_tts_suite.py`
- `TODO_BUGS_AND_IMPROVEMENTS.md`, `CHANGELOG.md`, `GUIDELINES.md`, `SUGGESTIONS.md`, `.ai-sync/HANDOFF.md`
