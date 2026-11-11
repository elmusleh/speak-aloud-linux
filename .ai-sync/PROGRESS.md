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

## Phase 9: Dedicated Popup Buttons Management Tab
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

## Phase 14: Popup Opacity Range Expansion & Idle Transparency Fading Toggle
- [x] 1. Widened active playback opacity slider in Settings Studio from 80%–100% to 20%–100% (`tts-settings.py`)
- [x] 2. Added "Enable Idle Transparency Fading" toggle checkbox in Settings Studio allowing users to disable idle fading completely (`tts-settings.py`)
- [x] 3. Dynamically gray out and disable the idle opacity slider and timeout spinbox when idle fading is turned off (`tts-settings.py`)
- [x] 4. Widened idle fade timeout range from 1–30s to 1–60s (`tts-settings.py`, `tts_text_processor.py`, `tts_hud.py`)
- [x] 5. Updated `TTSSettingsStore` schema and validation for `hud_idle_fading_enabled`, `hud_opacity` clamp (0.20–1.00), and `hud_idle_timeout_sec` clamp (1–60) (`tts_text_processor.py`)
- [x] 6. Updated `FloatingPlayerWindow._sync_window_opacity` to honor `hud_idle_fading_enabled` and keep window solid at configured opacity when fading is disabled (`tts_hud.py`)
- [x] 7. Updated automated tests in `tests/test_tts_suite.py` asserting widened bounds and idle fading bypass (67/67 tests passing)




