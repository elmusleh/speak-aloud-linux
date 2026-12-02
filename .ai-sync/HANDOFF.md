---
last_agent: Antigravity
timestamp: 2026-12-02T02:56:00+01:00
status: completed
current_phase: "Phase 19: Language Accuracy, YouTube-Style Progressive Streaming, Buffered Scrubber & Non-Intrusive HUD Workflow"
current_task: "Fixed single-German-word false-positive language switching; built YouTube-style early-first bounded async streaming coordinator with seek re-prioritization; added custom-painted buffered timeline scrubber and buffering playhead hold; eliminated popup shrink/expand layout jumps; added non-intrusive HUD workflow modes (Unobtrusive Ghost, Auto Edge-Peek, Quick Dodge, Magnetic Snap, Ctrl+Wheel); fixed secret-tool/wmctrl tick spam, speak.sh EXIT trap race, and Bluetooth reconnect seek_relative bug."
stop_reason: completed
---
## What Was Completed

1. **Fixed Single-German-Word False-Positive Language Detection (`tts_text_processor.py`)**:
   - Removed the aggressive `if _has_umlaut(sent): return 'de'` short-circuit and stripped English homographs (`an`, `am`, `die`, `um`, `in`, `war`, `was`, `man`, `so`, `hat`) from `FALLBACK_DE_WORDS`.
   - Implemented balanced multi-signal scoring (`STRICT_EN_WORDS`, `FALLBACK_DE_WORDS`, `WEAK_DE_WORDS`, `ENGLISH_UMLAUT_LOANWORDS`, umlaut density, `langdetect`) plus block-level context smoothing while preserving Arabic-adjacent digit attachment (`2026.`).

2. **YouTube-Style Early-First Priority Streaming Coordinator (`tts_synth_worker.py`, `speak.sh`)**:
   - Added `stream_workdir_async()` and `--stream-workdir` CLI mode replacing `speak.sh`'s unbounded N-process fork-bomb.
   - Guarantees exclusive `seg_000`-first synthesis for instant playback start, bounded in-order sliding-window prefetch (3 on AC, 2 on battery), dynamic seek jump-ahead via `$WORK_DIR/priority_idx`, atomic MP3/status writes, and instant `interrupt_flag` cancellation.
   - Fixed `speak.sh` EXIT trap race (only clears `mpv.sock`/`status` if still PID owner), `$CURRENT_LANG` → `$DETECTED_LANG` + safe env-var history recording, per-app speed rule precedence, and `append` vs `append-play` when paused.

3. **YouTube-Style Buffered Progress Bar & Timeline Stability (`tts_hud.py`)**:
   - Upgraded `ClickJumpSlider` with custom 4-layer `paintEvent` (track groove, downloaded/buffered intervals + pulsing amber active-download frontier + initial extraction shimmer, indigo played fill, crisp thumb handle) and chunk-readiness hover tooltips.
   - Fixed `MPVTimelineController.refresh()` to hold `current_time` during mid-stream `core-idle` buffering instead of snapping back to `0:00`, added `seek_relative()` (fixing `tts-daemon.py` Bluetooth reconnect crash), and added unbuffered seek priority signaling.

4. **Stable Constant-Height HUD & Non-Intrusive Workflow (`tts_hud.py`, `tts-daemon.py`, `tts-settings.py`)**:
   - Eliminated popup shrinking/expanding jumps during extraction/download by showing buffer progress inline on the main scrubber (legacy chunk pills strip is now opt-in via `hud_show_chunk_strip=yes`).
   - Added deterministic `_relayout_window()`, fixed drawer animation 1-frame snap, auto-opened drawer when switching to comfortable mode (`V`), dynamically sized comfortable mode width, and logged `tts-settings.sh` stderr to `$RUNTIME_DIR/settings.log`.
   - Added `hud_workflow_mode` (`standard`, `unobtrusive`, `edge_peek`), Edge-Peek (`H`), Quick Dodge (`Shift+D` / middle-click), 16px magnetic edge snapping, and `Ctrl+Scroll` live opacity.
   - Eliminated 150ms tick subprocess spam: gated `secret-tool` keyring lookup in `TTSSettingsStore.load()` with 30s TTL cache and throttled `wmctrl` on background ticks.

5. **Verification**:
   - Added 5 new test suites in `tests/test_tts_suite.py` (79 total; 75/75 sandbox-runnable tests passing, 4 skipped only due to sandbox no-DBus/no-network).
   - `python3 -m py_compile` clean across all modules; `shellcheck -S warning` zero warnings across all `.sh` scripts.

## Work In Progress

None.

## Next Steps

- Restart `speak-aloud-daemon.service` on the host desktop (`systemctl --user restart speak-aloud-daemon.service`) so the running daemon picks up the upgraded HUD, streaming worker, and Settings Studio.
- Review the 6 new post-implementation suggestions in `SUGGESTIONS.md`.

## Files Modified

- `speak-aloud-linux/tts_text_processor.py`
- `speak-aloud-linux/tts_synth_worker.py`
- `speak-aloud-linux/speak.sh`
- `speak-aloud-linux/tts_hud.py`
- `speak-aloud-linux/tts-daemon.py`
- `speak-aloud-linux/tts-settings.py`
- `speak-aloud-linux/tests/test_tts_suite.py`
- `speak-aloud-linux/CHANGELOG.md`
- `speak-aloud-linux/PREFERENCES.md`
- `speak-aloud-linux/GUIDELINES.md`
- `speak-aloud-linux/SUGGESTIONS.md`
- `speak-aloud-linux/.ai-sync/PROGRESS.md`
- `speak-aloud-linux/.ai-sync/HANDOFF.md`
