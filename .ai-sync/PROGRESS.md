# Progress

## Phase 1: Core Engine & Bug Fixes
- [x] Fix `speak.sh` duplicate CLI loop, stray `fi` bug, boolean config normalization, and fast X11 window class check
- [x] Add smart Markdown/text cleaning and fast first-chunk trilingual segmentation (`tts_text_processor.py`)
- [x] Add real-time chunk manifest & cross-segment timeline/seek support

## Phase 2: Floating On-Screen Player HUD, Chunk Progress & Queue Manager
- [x] Build `tts_hud.py` / upgraded `tts-daemon.py` with `FloatingPlayerUI`, `ChunkedProgressUI`, and `QueueManagerUI`
- [x] Support cross-segment seeking (`seek-slider`, `-10s`, `+10s`), Replay at end, live Speed control, Save MP3, and Queue management

## Phase 3: Facelifted Settings GUI
- [x] Build modern `tts-settings.py` (with `tts-settings.sh` wrapper) and expand `tts-shared.json` voice catalog

## Phase 4: Verification & Documentation
- [x] Run automated verification & UI tests (`pytest` 6/6 passed + live synthesis + UI snapshot verification)
- [x] Update documentation and `.ai-sync/` handoff files

## Phase 5: Post-Implementation Enhancements (All 9 Suggestions)
- [x] 1. Per-User Runtime Directory (`$XDG_RUNTIME_DIR/speak-aloud-$UID`, `0700` permissions)
- [x] 2. Persistent Async Python Synthesis Worker (`tts_synth_worker.py` + `synth.sock`)
- [x] 3. Local Offline Neural Fallback (`piper-tts` ONNX support before `espeak-ng`)
- [x] 4. Systemd User Service (`speak-aloud-daemon.service` + `install.sh` integration)
- [x] 5. Interactive Sentence Transcript Highlighting in Floating HUD (`FloatingPlayerWindow`)
- [x] 6. Strict Schema Validation & Atomic Writes (`TTSSettingsStore` + `settings.json`)
- [x] 7. Keyboard Navigation & Hotkeys Inside Floating HUD (`Space`, `Left`/`Right`, `[`/`]`, `T`, `Q`, `Esc`)
- [x] 8. OCR Screen-Region Speak Mode (`--ocr` CLI flag, `tts_ocr.py`, HUD & Studio buttons)
- [x] 9. Pronunciation Lexicon / Custom Alias Dictionary (`lexicon.json` + Studio editor)

## Phase 6: Post-Implementation Suggestions Batch 2 (6 Advanced Integrations)
- [x] 1. MPRIS2 D-Bus Media Player Service (`org.mpris.MediaPlayer2.SpeakALoud`, `tts_mpris.py`)
- [x] 2. Word-Level Karaoke Highlighting via `edge_tts` WordBoundary events (`tts_synth_worker.py` & `tts_hud.py`)
- [x] 3. Smart PipeWire / PulseAudio Audio Ducking (`tts_ducking.py` + Settings Studio toggle)
- [x] 4. Desktop Keyring Integration (`secret-tool` for DeepL/OpenAI API keys in `TTSSettingsStore`)
- [x] 5. Direct PDF / EPUB / Webpage URL Reader (`tts_reader.py` + `speak.sh --file` & `--url` modes)
- [x] 6. Bookmark & Timestamped Audio Note Saver (`B` hotkey & HUD button saving to `bookmarks.md`)

## Phase 7: UI Polish, Error Hardening & System Integration
- [x] 1. Adaptive prosody inflection for parentheticals & citations (`tts_text_processor.py`)
- [x] 2. Systemd watchdog heartbeat ping (`sd_notify("WATCHDOG=1")` in `tts-daemon.py`)
- [x] 3. Timeline micro-tooltip hover preview (`ClickJumpSlider` in `tts_hud.py`)
- [x] 4. Auto-scrolling active transcript lock with user manual scroll detection (`tts_hud.py`)
- [x] 5. Whisper pronunciation verification loop (`tts_whisper.py` + Settings Studio)
- [x] 6. Bubblewrap sandbox isolation for web reader (`tts_reader.py`)
- [x] 7. Anki flashcard exporter with audio clips (`AnkiExporter` in `tts_hud.py`)

## Phase 8: Compact Essentials HUD, OCR Fix, Chunk Tuning & Advanced Integrations
- [x] 1. Fix OCR Screen-Region selection lifecycle (`QApplication.quit()` fix), 2.5x Lanczos upscale, contrast boost, and multi-PSM fallback (`tts_ocr.py`)
- [x] 2. Remove confusing status LED and truncated title from HUD header; add prominent Speed Pill on the left (`tts_hud.py`)
- [x] 3. Add collapsible More Tools Drawer (<kbd>M</kbd>) containing secondary tools (Enqueue, Transcript, Queue, OCR, Save MP3, Bookmark, Anki, Sleep, Settings) (`tts_hud.py`)
- [x] 4. Keep compact essentials mode always visible with essential transport controls (`tts_hud.py`)
- [x] 5. Configurable initial chunk (`first_chunk_max`, default 140) and segment size (`max_segment_chars`, default 280) with priority parallel download staggering (`tts_text_processor.py`, `speak.sh`, `tts-settings.py`)
- [x] 6. AI Text Condenser & Summarizer before speaking (`tts_text_processor.py`, `speak.sh --summarize`)
- [x] 7. Voice Clarity & Frequency Compensation EQ preset (`tts-settings.py`, `speak.sh`)
- [x] 8. Per-application speech profile rules (`~/.config/tts_settings/app_rules.json`, `speak.sh`)
- [x] 9. Audio cache checksum and corrupt header verification (`tts_synth_worker.py`)
- [x] 10. Calibre eBook Library direct extractor (`tts_reader.py`, `speak.sh --calibre`)
- [x] 11. Headless GitHub Actions CI test workflow (`.github/workflows/ci.yml`)

## Phase 12: Streamlined Tools Drawer, Audio Device in Settings & Subtitles Polish
- [x] Completely eliminate haptic feedback sound (no sound ticks on button presses or jumps, `play_haptic_click()` no-op)
- [x] Completely remove Anki flashcard exporter (`tts_anki.py` deleted, `btn_anki`, `_on_anki_clicked()`, hotkey `A`, and settings controls removed)
- [x] Streamline 3-dots More Tools drawer: remove confusing `+` quick enqueue (`btn_enqueue`), remove bookmark (`btn_bookmark`), and remove sleep timer (`btn_sleep`)
- [x] Move audio output device selection out of floating popup into Settings Studio (`tts-settings.py` sink detection for PipeWire/PulseAudio with dropdown & refresh button)
- [x] Closed Captions Subtitles (`CC`): auto-dismiss immediately when audio completes or stops
- [x] Fix karaoke word boundary flickering during inter-word pauses (preceding word remains highlighted, no white flash)
- [x] Expand subtitle display width to user-adjustable screen width percentage (slider 40%–95%, default 80%, always centered)
- [x] Snug text-wrapping background for subtitles (card size policy `Maximum`/`Preferred` with `AlignCenter`)
- [x] Pass all 74 unit & integration tests (`pytest tests/test_tts_suite.py`)
- [x] 1. Add schema-validated HUD button visibility keys to `TTSSettingsStore.DEFAULTS` & `validate` (`tts_text_processor.py`)
- [x] 2. Build dedicated "Popup Buttons" tab in `TTSSettingsWindow` with categorized Primary Controls & Drawer Tools (`tts-settings.py`)
- [x] 3. Add one-click presets: Minimal, Reader / Study, Productivity, and Enable All (`tts-settings.py`)
- [x] 4. Add `apply_button_settings` to `FloatingPlayerWindow` to show/hide controls cleanly and auto-hide More Tools when empty (`tts_hud.py`)
- [x] 5. Add dynamic live-sync reloading button visibility on `settings.json` modification without daemon restarts (`tts_hud.py`)
- [x] 6. Guard keyboard hotkeys in `FloatingPlayerWindow` against disabled buttons (`tts_hud.py`)
- [x] 7. Automated tests covering presets, schema validation, and button hide/show rules (50/50 passed)

## Phase 10: Advanced Reordering, Opacity, Hotkey Remapper & System Integrations
- [x] 1. Reorderable Button Layout in Settings & Drawer (`list_drawer_order`, `hud_drawer_order`, `tts-settings.py`, `tts_hud.py`)
- [x] 2. Popup Opacity & Transparency Slider (`hud_opacity`, hover boost to 100%, `tts-settings.py`, `tts_hud.py`)
- [x] 3. Custom Button Hotkey Remapper (`hk_inputs`, `custom_hotkeys`, `tts-settings.py`, `tts_hud.py`)
- [x] 4. Profile Switcher Shortcut (<kbd>Shift+P</kbd>, `cycle_hud_profile`, minimal/reader/productivity/default, `tts_hud.py`)
- [x] 5. Audio Output Device Selector in Popup (`btn_audio_device`, PipeWire `wpctl` & PulseAudio `pactl`, `tts_hud.py`, `tts-settings.py`)
- [x] 6. Gapless Segment Audio Crossfading (`--gapless-audio=yes --audio-stream-silence=yes`, `speak.sh`)
- [x] 7. Battery / AC Power Awareness (`battery_saver`, `/sys/class/power_supply/BAT*/status`, `speak.sh`)
- [x] 8. Desktop Notification Transport Action Buttons (`notify-send --action="pause=Pause" --action="stop=Stop"`, `speak.sh`)
- [x] 9. Automatic Text Punctuation Restorer for Raw OCR Transcripts (`restore_punctuation_for_ocr`, `tts_text_processor.py`, `tts_ocr.py`)
- [x] 10. Spoken History & Reading Session Exporter (`record_spoken_history`, `export_history_as_markdown`, `export_history_as_csv`, `tts_text_processor.py`, `tts-settings.py`)
- [x] 11. D-Bus / Socket Daemon IPC Rate Limiting & Input Sanitization (`MAX_MESSAGE_BYTES=1MB`, sliding-window rate limit, `tts_synth_worker.py`)
- [x] 12. Wayland Native Screen Selection Fallback (`slurp` + `grim` fallback in `tts_ocr.py`)
- [x] 13. Full automated verification test suite expanded to 56 tests (56/56 passed)
- [x] 14. Edge TTS Auth Token Refresh Failure Backoff & Automatic Mirror Switching (`tts_synth_worker.py`, `speak.sh`) with 57 unit/integration tests passing (57/57 passed)

## Phase 11: Offline Pre-Warming, Heartbeat Ping, Deduplication, Speed-Pitch & System Diagnostics
- [x] 1. Network Connectivity Transition Listener & Offline Pre-Warming (`NetworkWatcher` in `tts-daemon.py`, `get_network_connectivity_state`, `prewarm_piper_models`, direct Piper synthesis when offline in `tts_synth_worker.py`)
- [x] 2. Dynamic Jittered Keep-Alive Ping for Persistent Synthesis Worker (`_jittered_keepalive_loop` in `AsyncSynthServer`, `tts_synth_worker.py`)
- [x] 3. Multi-Tab Browser Audio Route Deduplication (`BROWSER_BINARIES`, `get_active_browser_playback_stream`, `cross_duck_browser_stream` in `tts_ducking.py`)
- [x] 4. Speed-Scaled Pitch Compensation Profile (`compute_speed_compensated_pitch`, subtle pitch grounding for speed >1.5x in `tts_text_processor.py`, `tts_synth_worker.py`, Settings Studio toggle `chk_speed_pitch`)
- [x] 5. Audio Synthesis Diagnostics & Health Report Generator (`generate_system_diagnostics` in `tts_text_processor.py`, Settings Studio UI with "Run Diagnostics" and "Export Diagnostics (.txt)")
- [x] 6. Automated Lexicon Spelling Distance Correction (`levenshtein_distance`, plural/possessive handling, hyphen variations, and distance-1 matching in `apply_lexicon`, `tts_text_processor.py`)
- [x] 7. Automated verification test suite expanded to 63 tests (63/63 passed)
- [x] 8. Post-Implementation Suggestions Ledger & Agent Instruction Sync (`SUGGESTIONS.md` tracking active/deferred items with justifications and AGENTS.md rule updates)
- [x] 9. Guaranteed In-Order Early Text Playback & Progressive Parallel Synthesis (`speak.sh`, `tts_text_processor.py`, strict `seg_000` start, prioritized parallel generation, and unit test `test_early_chunk_priority_and_in_order_streaming` passing 64/64)

## Phase 12: Floating Player Status LED, Idle Transparency & Configurable Jump Intervals
- [x] 1. Replaced text state hint with hardware-style glowing 9×9px status LED indicator placed directly after the audio speed button and just before the header text / mode badge (`tts_hud.py`)
- [x] 2. Configurable Idle & Finished Transparency mode (default 15% opacity, customizable 5%–100%) with 5s idle timeout before fading, strictly blocked during active audio playback, instant 100% hover boost, and Settings Studio controls (`tts_hud.py`, `tts-settings.py`, `tts_text_processor.py`)
- [x] 3. Configurable playback jump intervals displaying clean text-only `-25` and `+5` (no SVG icons), with user spinboxes in Settings Studio and scaled keyboard arrow shortcuts (`tts_hud.py`, `tts-settings.py`, `tts_text_processor.py`)
- [x] 4. Automated unit tests expanded with `test_status_led_transparency_and_jump_settings` (65/65 tests passing)
- [x] 5. Strictly enforce active playback opacity lock (never transparent during PLAYING, PAUSED, GENERATING) with 5s post-completion idle countdown and automated unit test `test_idle_only_transparency_mode` (66/66 tests passing)
- [x] 6. Eliminate spoken SSML / W3C markup leakage in synthesis pipeline (`tts_synth_worker.py`, `tts_text_processor.py`, `speak.sh`, clean plain text enforcement, and 66/66 tests passing)

## Phase 13: Floating Player HUD Minimization, Clutter Elimination & 5-Button Transport Reorganization
- [x] 1. Minimized floating HUD footprint from 384px to 315px width and ~145px to ~72px height, saving ~60% screen area (`tts_hud.py`)
- [x] 2. Eliminated unnecessary visual clutter by completely removing the status LED and title text mode badge from the visible interface while maintaining backward compatibility (`tts_hud.py`, `tts_text_processor.py`)
- [x] 3. Streamlined into a 2-row layout: Row 1 holds timeline scrubber and direct Minimize-to-Traybar button (`✕`); Row 2 anchors Speed Pill (`1.5x`) on left, centered 5-button transport cluster, and dynamic expand chevron drawer button (`→`/`↓`) on right (`tts_hud.py`)
- [x] 4. Reorganized transport controls to 5 centered buttons: `btn_start` (`|◀◀` restart/previous), `btn_back` (`-25`), `btn_play_pause` (hero play/pause/replay), `btn_fwd` (`+5`), and `btn_end` (`▶▶|` move to end/next track replacing stop cube) (`tts_hud.py`)
- [x] 5. Added <kbd>Home</kbd> and <kbd>End</kbd> keyboard shortcuts for instant restart and skip to end/next track (`tts_hud.py`)
- [x] 6. Added automated unit test `test_compact_hud_minimization_and_transport_controls` bringing the test suite to 67/67 passing tests (`tests/test_tts_suite.py`)

## Phase 15: HUD Refinement, Non-Closing Skip-to-End, 3-Dots Drawer & Speed Normalization
- [x] 1. Made `btn_end` (`▶▶|`) complete playback and enter Replay state without closing the window (`tts_hud.py`, `tests/test_tts_suite.py`)
- [x] 2. Reverted `btn_more` to the 3-dots icon (`more-horizontal`) (`tts_hud.py`)
- [x] 3. Implemented `_shrink_to_fit()` and anchor locking to prevent empty space and spatial drift when drawers or chunk progress collapse (`tts_hud.py`)
- [x] 4. Reorganized Row 2 controls into a cohesive, centered compact cluster (`tts_hud.py`)
- [x] 5. Stopped playback speed escalation to 1.88x by normalizing voice synthesis rate to +0% baseline and locking speed display (`tts_hud.py`, `settings.json`, `rate_en`)
- [x] 6. Created comprehensive UI/UX design architecture plan artifact (`popup_hud_ui_ux_plan.md`)
- [x] 7. Verified all 67 automated tests passing (`pytest tests/test_tts_suite.py`) and restarted user daemon service

## Phase 16: Always-on-Top Window Stacking, More Tools Stability & Per-Language Speed Memory
- [x] 1. Enforce floating HUD always-on-top stacking above all application windows using Qt `WindowStaysOnTopHint`, `raise_()`, and EWMH `wmctrl -i -r <win_id> -b add,above,sticky` (`tts_hud.py`)
- [x] 2. Fix `btn_more` drawer collapse auto-hiding with safe height clamping `max(50, target_h)` and state pinning (`is_pinned`) so background idle ticks never dismiss the popup (`tts_hud.py`)
- [x] 3. Implement per-language playback speed memory (`speed_en`, `speed_ar`, `speed_de`) in `TTSSettingsStore`, `speak.sh`, and `tts_hud.py` with automatic switching during playback and future TTS
- [x] 4. Expand test suite with `test_language_specific_playback_speed_persistence` and `test_popup_stays_on_top_and_more_drawer_non_hiding` (all 69 tests passing)
- [x] 5. Update `CHANGELOG.md`, `PREFERENCES.md`, `SUGGESTIONS.md` ledger (7 new items #46–#52), and `.ai-sync` tracking files

## Phase 17: Haptics, Smooth Animated Drawer, Decoupled Transcript, Closed Captions Overlay & Comfortable View
- [x] 1. Add tactile haptic click audio feedback on transport controls, hotkeys, and drawer actions via `play_haptic_click()` with `paplay`/`pw-play` (`tts_hud.py`, `tts-settings.py`)
- [x] 2. Add smooth animated drawer unfurl/collapse via 180ms `OutCubic` `QVariantAnimation` (`tts_hud.py`)
- [x] 3. Decouple companion actions: extract Live Interactive Transcript to independent companion window (`LiveTranscriptWindow`) avoiding HUD deck height bloat (`tts_hud.py`)
- [x] 4. Build floating Closed Captions (`CC`) / Movie Subtitles overlay (`SubtitlesWindow`) with real-time word-level karaoke highlighting, bottom-center positioning, customizable styling, and click-through mode (`tts_hud.py`, `tts-settings.py`)
- [x] 5. Eliminate GUI dead-ends and enforce Enable All: removed partial presets (Minimal, Reader, Productivity); standardized on Enable All Complete Mode all the time; added right-click deck `contextMenuEvent` for instant Settings Studio access (`tts-settings.py`, `tts_hud.py`)
- [x] 6. Add Dual View Modes: Compact (icon-only + tooltips) vs Comfortable (icon + text labels) toggleable via hotkey <kbd>V</kbd> (`tts_hud.py`, `tts-settings.py`)
- [x] 7. Automated verification: added 5 new unit tests bringing suite to 74 passing tests (`tests/test_tts_suite.py`)
- [x] 8. Enforce Enable All permanently and remove partial presets (`tts-settings.py`, `tts_hud.py`)
- [x] 9. Add action button text option: "Display the name next to each button icon (inside)" vs "Hide the text" radio buttons (`tts-settings.py`, `tts_hud.py`)






- [x] Settings window opens again (crash fixes)
- [x] Button text mode radio options (comfortable/compact)
- [x] V/right-click auto-open drawer
- [x] Log settings launch stderr
- [x] Verify comfortable label widths

## Phase 19: Language Accuracy, YouTube-Style Progressive Streaming, Buffered Scrubber & Non-Intrusive HUD Workflow
- [x] 1. Fixed false-positive German language detection (`tts_text_processor.py`): removed single-umlaut short-circuit and English homographs, added multi-signal scoring + block-level context smoothing
- [x] 2. Built single-process bounded `asyncio` streaming coordinator (`tts_synth_worker.py --stream-workdir` + `speak.sh`): exclusive `seg_000`-first start, ascending bounded prefetch, dynamic seek `priority_idx`, atomic writes, instant interrupt cancellation
- [x] 3. Added custom-painted 4-layer YouTube-style buffered progress bar (`ClickJumpSlider`), buffering playhead hold (no snap-back to 0:00), unbuffered seek prioritization, and `seek_relative()` (`tts_hud.py`)
- [x] 4. Stabilized floating HUD layout (`_relayout_window()`), removed auto-expanding `chunk_box` height jumps, throttled `wmctrl`, and eliminated 150ms `secret-tool` keyring subprocess spam (`tts_hud.py`, `tts_text_processor.py`)
- [x] 5. Added non-intrusive HUD workflow modes (`standard`, `unobtrusive`, `edge_peek`), Quick Dodge (`Shift+D` / middle-click), Edge-Peek (`H`), 16px magnetic edge snapping, and `Ctrl+Scroll` live opacity (`tts_hud.py`, `tts-daemon.py`, `tts-settings.py`)
- [x] 6. Fixed `speak.sh` EXIT trap race condition, undefined `$CURRENT_LANG` / shell interpolation bugs, per-app speed precedence, and paused-state `append` vs `append-play`
- [x] 7. Added 5 comprehensive automated tests in `tests/test_tts_suite.py` (79 total; 75/75 sandbox-runnable passing, `py_compile` & `shellcheck` clean)

## Phase 20: Inline Bilingual Quotes, HTTP Chunked Streaming, Piper Warm Pool, Global HUD IPC, Language Override & Health Doctor
- [x] 1. Inline bilingual quote switching (`tts_text_processor.py`): multi-word foreign quotes (≥3 words) switch voices naturally while 1–2 word quotes stay in host voice
- [x] 2. Authenticated localhost HTTP/1.1 chunked audio streamer (`tts_synth_worker.py`, `speak.sh`, `tts_hud.py`) for ~120ms time-to-first-sound on `seg_000` with tee-to-disk/cache
- [x] 3. Persistent `PiperWarmPool` (`tts_synth_worker.py`) for ~40ms offline neural synthesis with 300s idle eviction and one-shot CLI fallback
- [x] 4. `0600` HUD command IPC socket (`$RUNTIME_DIR/hud.sock` in `tts-daemon.py`), `speak.sh --hud <action>`, and global `Super+H` / `Shift+Super+D` bindings (`setup-tts-shortcuts.sh`)
- [x] 5. Per-session `🌐 Re-speak Language` override submenu and `re_speak_with_lang()` in `tts_hud.py`
- [x] 6. Self-check health & permission audit CLI (`speak.sh --doctor [--fix]`, `run_doctor_audit()` in `tts_text_processor.py`)
- [x] 7. Added 6 automated test suites in `tests/test_tts_suite.py` (85 total; 81/81 sandbox-runnable passing, `py_compile` & `shellcheck` clean)

## Phase 21: Speed-Adjusted Total Duration Display
- [x] 1. Added `format_duration_with_speed()` and `FloatingPlayerWindow._refresh_duration_label()` displaying `2:00 (1:00)` when `btn_speed != 1.0x` (`tts_hud.py`)
- [x] 2. Wired instant duration label updates across click-cycle, scroll-wheel, context menu, keyboard stepping, and hover preview tooltips (`tts_hud.py`)
- [x] 3. Added `test_speed_adjusted_total_duration_display` in `tests/test_tts_suite.py` (86 total; 82/82 sandbox-runnable passing)

## Phase 22: Duration Polish — H:MM:SS, Color Cue, Clickable Countdown, ETA & Queue Runtime
- [x] 1. Upgraded `format_time()` to auto-format >=60m passages as `H:MM:SS` (`tts_hud.py`)
- [x] 2. Added theme-aware color tinting (`format_duration_with_speed_html`) for faster/slower speed-adjusted durations (`tts_hud.py`)
- [x] 3. Made `lbl_duration` clickable to toggle between total duration `2:00 (1:00)` and live speed-adjusted remaining countdown `-0:45` (`tts_hud.py`)
- [x] 4. Added wall-clock finish ETA (`Finishes at HH:MM`) inside `lbl_duration` hover tooltip (`tts_hud.py`)
- [x] 5. Added live speed-synced queue total runtime summary `~total (speed_adjusted)` in `QueueManagerWindow` header (`tts_hud.py`)
- [x] 6. Verified all 82 sandbox-runnable tests passing (86 total) in `tests/test_tts_suite.py`
