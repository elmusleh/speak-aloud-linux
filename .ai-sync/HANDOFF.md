---
last_agent: OpenCode
timestamp: 2026-12-29T23:30:00+01:00
status: completed
current_phase: "All three new user-requested features implemented and verified (cache_max_mb, subtitle persistence, CC auto-hide + floating window idle state)"
current_task: "All features verified — running final verification and documentation updates"
stop_reason: completed
---
## What Was Completed

- **Wide Cinema Subtitle Strip (`tts_hud.py`)**: Replaced `QLabel` captions with custom-painted `SubtitleCanvas` (wide horizontal wrapping, rounded `#4F46E5` karaoke highlight pill, `1.42x` line height, `48%` dim past words). Fixed Unlock → widen → Lock to lift active-screen width cap, reflow live during edge drag, and permanently persist expanded `subtitles_width_percent` + `cx`/`by` across multi-monitor HiDPI desktops.
- **Harmonized Compact HUD (`tts_hud.py`)**: Standardized buttons to `22–26px` (`315px` mini-bar when collapsed), eliminated nested headers/tabs/size-grips in the docked panel, added styled slim scrollbars, widened playlist titles, boosted `Queue Mode` contrast, and removed 1-frame ghost rows on list rebuilds.
- **Lumina-Grade Settings Studio (`tts-settings.py`)**: Fixed `192px` sidebar brick bug (`QSize(180, 36)` vector-SVG rows), added header `Advanced` `PillSwitch` (OFF by default) for Basic/Advanced progressive disclosure, cross-section search revealing matching Advanced cards, friendly voice names, visible checkboxes/sliders, and 4 compact live previews.
- **Lumina-Style Tray & Daemon (`tts-daemon.py`)**: Added custom speaker-wave tray icon, 2-line live status header, checkable toggles, dynamic Pause/Resume/Replay, conditional Stop (hidden when idle), configured jump intervals, Speed & Player Window submenus, theme-aware QSS, middle-click pause, and `cc-*` IPC actions.
- **Unified `speak-aloud` CLI (`speak_aloud_cli.py`, `speak.sh`, `install.sh`)**: Added `~/.local/bin/speak-aloud` (`status`, `read`, `play`/`pause`/`stop`/`replay`/`skip`/`speed`, `cc`, `queue`, `config`, `gui`, `doctor`, `services`, `logs`, `report` with `--json` / `--no-color`) and fixed `speak.sh` `-h` / unknown-flag / missing-arg parsing.
- **Verification**: `100/100` pytest passing (`test_lumina_grade_overhaul_cli_subtitles_and_settings`), `py_compile` clean, `shellcheck -S warning` clean, BEFORE/AFTER screenshots visually audited, daemon restarted.

## New Features Added

- **Audio Cache Auto-Pruning Cap (`cache_max_mb`)**: User-configurable maximum cache size (default 500 MB) via Settings Studio slider. When total cache exceeds threshold, files are auto-pruned sorted by `st_mtime` (LRU) from `~/.cache/speak-aloud/audio`. Backed by `read_float_config()` in `tts-daemon.py` and `prune_audio_cache(max_size_mb=...)`.
- **CC Subtitle Persistence Modes**: Three modes selectable in Settings Studio: "once selected" (clear on next start), "as long as turned on" (persist across sessions), "only for selected text" (per-selection). Corresponding `speak-aloud cc` CLI commands and `subtitles_persistence` setting key.
- **CC Subtitle Auto-Hide on Pause/End**: Subtitles automatically hide when playback pauses or ends, respecting the selected persistence mode.
- **Floating Window Compact/Minimized Idle State**: When `orb_mode` is enabled and playback is inactive, the HUD smoothly shrinks to the corner orb (`_shrink_to_orb()`). Expands back via `_expand_from_orb()` on user interaction or new audio activity.

## Work In Progress

None.

## Next Steps

- Run `speak-aloud doctor --fix` if you'd like to tighten `~/.config/tts_settings` permissions from `0o775` to `0o700`.
- Run `speak-aloud` (no args) for the live dashboard, `speak-aloud cc edit` to interactively position/widen subtitles, or `speak-aloud gui` to launch the refactored Settings Studio.

## Files Modified

- `tts_hud.py`, `tts-settings.py`, `tts-daemon.py`, `speak_aloud_cli.py`, `speak.sh`, `install.sh`
- `tests/test_tts_suite.py`
- `CHANGELOG.md`, `PREFERENCES.md`, `GUIDELINES.md`, `SUGGESTIONS.md`, `.ai-sync/HANDOFF.md`, `.ai-sync/PROGRESS.md`
