---
last_agent: Antigravity
timestamp: 2026-12-29T14:00:00+01:00
status: completed
current_phase: "Batch 1: Core Playback, Replay, Skipping, Duration & Save MP3 Reliability (#1, #2, #3, #5, #16)"
current_task: "Completed Batch 1 fixes, added 5 regression tests, verified py_compile/shellcheck/pytest, and preserved OCR (#17)."
stop_reason: completed
---
## What Was Completed

1. **Item #1 (`tts_hud.py`)**: Removed global `--start=+X` in `_relaunch_from_workdir()`. Now launches `mpv` with `--keep-open=yes` and `--pause` when `start_offset > 0.05`, waits for `start_seg` to load via IPC, issues a single `seek <offset> absolute`, then unpauses. Bounded `seg_files` to `0..total_chunks-1`.
2. **Item #2 (`tts_hud.py`)**: Added `_ensure_local_seg0_in_playlist()` to replace one-shot localhost HTTP `playlist/0` URLs with on-disk `seg_000.mp3` before replaying or seeking to chunk 0.
3. **Item #3 (`speak.sh`, `tts_hud.py`, `tts_text_processor.py`)**: Replaced `speak.sh`'s `IDLE_COUNT` `core-idle` killer with `--keep-open=yes` + `eof-reached` final-track detection; added `$RUNTIME_DIR/mpv_owner` ownership tokens preventing socket/status clobbering across `speak.sh` and HUD relaunches; added `_wait_for_playlist_pos()` and `eof-reached` detection in `refresh()`.
4. **Item #5 (`tts_text_processor.py`, `tts_synth_worker.py`, `tts_hud.py`)**: Replaced `filesize / 6000.0` with `measure_audio_duration()` (`wave` / `mutagen` / `ffprobe`), atomic `seg_XXX.dur` sidecars, and `(path, size, mtime_ns)` in-memory caching.
5. **Item #16 (`tts_text_processor.py`, `speak.sh`, `tts_hud.py`)**: Added `assemble_full_mp3()` + `--assemble-mp3` CLI using `ffmpeg` concat & `libmp3lame` normalization (handling mixed MP3 + WAV segments atomically), wired into `speak.sh` and `export_mp3()`, with save confirmation notifications in `_on_save_mp3()`.
6. **Verification**: `py_compile` clean, `shellcheck -S warning speak.sh` clean, 5 new `test_batch1_*` tests + OCR tests passing (`7/7`; `90/91` total, with 1 pre-existing host-config failure in `test_compact_hud_minimization_and_transport_controls`). OCR (`#17`) untouched.

## Work In Progress

None.

## Next Steps

- Ready for **Batch 2** (Items `#4`, `#6`, `#7`, `#8`, `#12`, `#20`: single-file `full.mp3` playback mode, playlist deduplication, `skip_to_end()` fix, shared `build_mpv_cmd()` with EQ, and explicit transport state machine).
- Followed by **Batch 3–4** (Idle Corner Orb like OpenWhisper `#13`, Movie-Style Resizable Subtitle Bar `#15`, Queue Mode + Recent History `#14`, Kokoro-82M engine `#18`).

## Files Modified

- `tts_text_processor.py`
- `tts_synth_worker.py`
- `speak.sh`
- `tts_hud.py`
- `tests/test_tts_suite.py`
- `TODO_BUGS_AND_IMPROVEMENTS.md`
- `CHANGELOG.md`
- `.ai-sync/HANDOFF.md`
