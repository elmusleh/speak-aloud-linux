---
last_agent: Antigravity
timestamp: 2026-11-11T10:15:00+01:00
status: completed
current_phase: "Phase 13: Floating Player HUD Minimization, Clutter Elimination & 5-Button Transport Reorganization"
current_task: "Minimized floating player HUD to 315px x 72px (saving ~60% screen area), eliminated status LED and title clutter, streamlined into 2-row layout with Speed Pill on left, centered 5-button transport cluster (Start, -25, Play/Pause/Replay, +5, End/Next), and dynamic chevron expand drawer."
stop_reason: completed
---
## What Was Completed

1. **Floating Player HUD Minimization (60% Area Saved)**:
   - Fixed window width reduced from 384px to **315px**; base collapsed height reduced from ~145px to **~72px**.
   - Streamlined into 2 minimal rows:
     - **Row 1**: Monospace time elapsed (`lbl_current`), continuous 5px seek slider (`slider`), remaining duration (`lbl_duration`), and direct Minimize-to-Traybar button (`btn_close`, `✕`).
     - **Row 2**: Speed Pill (`btn_speed`, `1.5x`) on the far left, a balanced 5-button transport cluster centered, and an Expand Options button (`btn_more`, `→`) on the right.

2. **Eliminated Unnecessary Visual Clutter**:
   - Completely removed the redundant hardware-style Status LED indicator and truncated title badge / text mode tag from the visible display.
   - Retained hidden widgets on `FloatingPlayerWindow` to guarantee 100% backward compatibility with external scripts, status monitors, and test suites.

3. **Centered 5-Button Transport Cluster**:
   - `btn_start` (`|◀◀` / `skip-back`): Restarts audio playback from 0.0s, or steps to the previous track in the playlist/queue if within the first 2.5 seconds.
   - `btn_back` (`-25`): Text-only 25-second jump backward.
   - `btn_play_pause`: Centered hero button for Play, Pause, and Replay at end of speech.
   - `btn_fwd` (`+5`): Text-only 5-second jump forward.
   - `btn_end` (`▶▶|` / `skip-forward`): Replaces the old square stop cube; skips audio directly to the end and stops, or advances to the next track in the queue/playlist.

4. **Dynamic Chevron Drawer Expander (`→` / `↓`)**:
   - Replaced horizontal dots button with an intuitive expand arrow (`→`) that transforms to a down arrow (`↓`) when the secondary drawer (OCR, Transcript, Queue, MP3, Bookmark, Anki, Sleep, Settings) is open.

5. **Keyboard Hotkeys & Full Automated Verification**:
   - Added <kbd>Home</kbd> key for instant restart/previous track and <kbd>End</kbd> key for move to end/next track.
   - Added unit test `test_compact_hud_minimization_and_transport_controls` asserting 315px width, hidden LED/title clutter, transport button functionality, and keyboard shortcuts.
   - All 67 unit and integration tests passing (`pytest tests/test_tts_suite.py`). ShellCheck clean (0 warnings).
   - Daemon service `speak-aloud-daemon.service` restarted and active.

## Work In Progress

None.

## Next Steps

Review post-implementation suggestions in final response.

## Files Modified/Created

- `speak-aloud-linux/tts_hud.py`
- `speak-aloud-linux/tts_text_processor.py`
- `speak-aloud-linux/tests/test_tts_suite.py`
- `speak-aloud-linux/CHANGELOG.md`
- `speak-aloud-linux/SUGGESTIONS.md`
- `.ai-sync/PROGRESS.md`
- `.ai-sync/PLAN.md`
- `.ai-sync/HANDOFF.md`

## Blockers

None.
## What Was Completed

1. **Eliminated Spoken SSML / W3C Markup Leak in Synthesis Pipeline**:
   - **Root Cause Identified**: The bug was 100% on the tool side. `apply_adaptive_prosody()` was embedding raw `<prosody pitch="-2Hz" rate="+5%">` and `<break time="150ms"/>` tags around parentheticals and semicolons, and `tts_synth_worker.py` was prepending `<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US">`.
   - Because `edge_tts.Communicate` automatically escapes all XML characters inside its own internal template, Microsoft's neural voices were literally reading aloud the raw XML text (*"speak version 1.0 xmlns http www w3 org 2001 10 synthesis xml lang en US prosody rate plus 5 percent..."*).
   - Removed `<speak>` wrapper injection from `tts_synth_worker.py` and enforced strict pre-synthesis regex sanitization removing any residual XML/HTML/SSML tags, converting `<break>` tags to natural comma pauses, and ensuring Edge TTS receives pure plain text.
   - Refactored `apply_adaptive_prosody` in `tts_text_processor.py` to use natural conversational punctuation (commas and breath spaces around parenthetical asides) instead of raw XML tags, achieving natural voice cadence without any markup speech leakage.
   - Added strict tag-stripping filter before passing text to `edge-tts` CLI in `speak.sh`.
   - Updated test suite asserting clean text generation with zero `<prosody`, `<speak`, or `w3.org` tags (66/66 tests passing).

2. **Strict Active Playback Opacity Lock (Never While Playing)**:
   - Diagnosed root causes: user's `settings.json` had `"hud_opacity": "0.50"` because of an unconstrained slider in Settings Studio, making active playback 50% translucent. Additionally, paused sessions lacked active protection, triggering idle transparency after 5 seconds of pause.
   - Replaced fragmented opacity code with centralized `_sync_window_opacity` in `FloatingPlayerWindow`.
   - Strictly enforces active opacity (default `1.0` solid) whenever `daemon_state` is in `('GENERATING', 'RETRYING', 'PLAYING', 'PAUSED')` or controller reports active loading/playing, ensuring transparency mode NEVER triggers while audio is in progress or paused.
   - Updated Settings Studio Active Opacity slider range to 80%–100% (default 100% solid) so active playback can never be made translucent by mistake.

2. **5-Second Post-Completion Countdown**:
   - Accurately tracks `_last_active_time` through playback events and user interactions (mouse clicks, dragging, keyboard shortcuts).
   - Once playback completes (`data['is_at_end']` is True or stopped), the player remains 100% solid for the first 5 seconds (`hud_idle_timeout_sec`), giving the user ample time to read the "Finished" status and click Replay.
   - After 5 seconds of continuous idle state without mouse interaction, it transitions to configured idle transparency (`hud_idle_opacity`, default 15%).
   - Hovering over the player (`enterEvent`) instantly restores 100% opacity and resets the idle countdown.

3. **Automated Verification & Test Expansion**:
   - Added unit test `test_idle_only_transparency_mode` in `tests/test_tts_suite.py` asserting solid 1.0 opacity during GENERATING, PLAYING, and PAUSED states, opacity retention for <5s after end of passage, transition to 0.15 after >=5s, and instant 1.0 restoration upon re-triggering playback.
   - All 66 tests passing (66/66). ShellCheck clean (0 warnings).
   - Updated `settings.json` with `"hud_opacity": "1.00"`.
   - Restarted `speak-aloud-daemon.service` and verified active status.

## What Was Completed

1. **Status LED Indicator Placement**:
   - Removed the clunky `lbl_state_hint` text label from the main transport controls row, allowing play, jump, and stop buttons to be centered and balanced.
   - Added a compact circular 9×9px glowing status LED (`status_led`) in the header row positioned directly after the Audio Speed button and right before the Header Text / Mode Badge.
   - Color-coded dynamically with live tooltips:
     - 🟢 **Green** (`#10B981`): Audio actively playing.
     - 🔵 **Blue** (`#38BDF8`): Playback paused.
     - 🟠 **Amber** (`#F59E0B`): Synthesizing / loading neural speech.
     - 🟣 **Violet** (`#818CF8`): Playback finished / ready for replay.

2. **Strict Idle & Finished Transparency Mode**:
   - Added `hud_idle_opacity` (default `0.15` / 15% opacity) and `hud_idle_timeout_sec` (default `5`s) to `TTSSettingsStore`.
   - Never triggers while audio is actively playing or synthesizing.
   - When playback finishes or the player remains idle for >= `hud_idle_timeout_sec` (default 5s), the player smoothly transitions to pass-through transparency so underlying screen text can be read without obstruction.
   - Instantly restores 100% opacity whenever the mouse cursor hovers over the player (`enterEvent`), and returns to active/idle opacity on leave (`leaveEvent`).
   - Added slider (5% to 100%) and delay spinbox (1s to 30s) in Settings Studio under "Popup Opacity & Transparency".

3. **Text-Only Playback Jump Buttons (-25 and +5)**:
   - Added `jump_backward_sec` (default `25`s) and `jump_forward_sec` (default `5`s) to `TTSSettingsStore`.
   - Removed SVG/rotate icons; jump buttons now display clean text-only `-25` and `+5` in bold 11px font styling (`#transportSecondaryBtn`, width 38–44px).
   - Added "Playback Jump Intervals" configuration spinboxes (1s to 120s) in Settings Studio.
   - Updated keyboard shortcuts (<kbd>Left</kbd>/<kbd>Right</kbd> arrow keys, <kbd>J</kbd>/<kbd>L</kbd>) to scale with the user-configured jump values.

4. **Automated Verification & Service Status**:
   - Added unit test `test_status_led_transparency_and_jump_settings` to `tests/test_tts_suite.py` (65/65 passed).
   - ShellCheck passed cleanly on all shell scripts.
   - Restarted and verified `speak-aloud-daemon.service` is active and running cleanly.
   - Updated `SUGGESTIONS.md`, `CHANGELOG.md`, `.ai-sync/PROGRESS.md`, and `.ai-sync/HANDOFF.md`.
## What Was Completed

1. **Network Connectivity Transition Listener & Offline Pre-Warming**:
   - Implemented `NetworkWatcher(QObject)` in `tts-daemon.py` subscribing to `org.freedesktop.NetworkManager` signal `StateChanged`.
   - Maintains `$RUNTIME_DIR/network_state` ('online'/'offline').
   - Upon network disconnection (state <= 40), proactively calls `prewarm_piper_models()` into Linux OS page-cache.
   - Updated `tts_synth_worker.py` synthesis loop to immediately route speech to Piper when offline, bypassing Edge TTS network connection timeouts completely.

2. **Dynamic Jittered Keep-Alive Ping for Persistent Synthesis Worker**:
   - Implemented `_jittered_keepalive_loop()` in `AsyncSynthServer` (`tts_synth_worker.py`).
   - Runs a background task that sends a randomized, lightweight keep-alive probe every 180s–240s when idle (>150s) to keep TLS sockets warm.

3. **Multi-Tab Browser Audio Route Deduplication (Cross-Ducking)**:
   - Added `BROWSER_BINARIES` recognition to `tts_ducking.py`.
   - Implemented `get_active_browser_playback_stream()` and `cross_duck_browser_stream()` in `AudioDucker` to detect and duck active browser playback (YouTube, web audio) so spoken text remains clear.

4. **Speed-Scaled Pitch Compensation Profile**:
   - Implemented `compute_speed_compensated_pitch(base_pitch, speed_multiplier)` in `tts_text_processor.py`.
   - Automatically applies subtle pitch grounding (-2Hz at 1.6x–1.7x, -3Hz at 1.8x–1.9x, -4Hz at >=2.0x) to avoid shrill playback at high narration rates.
   - Added `speed_pitch_compensation` schema key to `TTSSettingsStore` and toggle checkbox in Settings Studio under Voice Clarity.

5. **Audio Synthesis Diagnostics & Health Report Generator**:
   - Implemented `generate_system_diagnostics()` in `tts_text_processor.py` inspecting daemon service status, synthesis worker socket ping, audio server/default sink (PipeWire/PulseAudio), Edge TTS version, Piper neural availability, eSpeak-NG, mpv, Tesseract OCR, network state, and audio cache size/file count.
   - Added "System Diagnostics & Health Report" section in Settings Studio (`tts-settings.py`) with "Run Diagnostics" and "Export Diagnostics (.txt)" actions.

6. **Automated Lexicon Spelling Distance Correction (Fuzzy Phonetic Matching)**:
   - Implemented `levenshtein_distance(s1, s2)` in `tts_text_processor.py`.
   - Upgraded `apply_lexicon` to automatically match pluralization and possessives (`'s`, `s`), hyphen variants, and Levenshtein edit distance 1 misspellings for tokens >= 5 characters.

7. **Full Automated Verification**:
   - Expanded test suite in `tests/test_tts_suite.py` to 63 tests (all 63 passed).
   - ShellCheck passed on all shell scripts.
   - Verified `speak-aloud-daemon.service` is active and running cleanly.

8. **Suggestions Ledger & Agent Instructions Update**:
   - Created `SUGGESTIONS.md` tracking all post-implementation suggestions under `### Post-Implementation Suggestions`.
   - Documented all 7 active unimplemented suggestions with priorities, categories, what/why/how, status (`⏳ Unimplemented`), and explicit reasons/justifications for deferral.
   - Documented all implemented suggestions in an archive section.
   - Updated `AGENTS.md` (in project, `dev/`, and root) mandating that agents update `SUGGESTIONS.md` whenever suggestions are mentioned after any implementation.

9. **Guaranteed In-Order Early Text Playback & Progressive Parallel Synthesis**:
   - Ensured initial chunk `seg_000` starts with 0ms delay and highest priority, capped at `<=140` characters for instant time-to-first-sound (<0.3s).
   - Removed segment skip fallback so playback strictly begins on `seg_000` (early text) and never drops the opening sentence.
   - Background parallel generator runs subsequent chunks (`seg_001` through `seg_NNN`) concurrently while `seg_000` is playing.
   - Background playback append loop queues chunks to mpv in strict chronological sequence (0 -> 1 -> 2 -> ... -> N-1) with automatic local recovery on network glitches.
   - Added automated unit test `test_early_chunk_priority_and_in_order_streaming` (64/64 tests passing).

## Work In Progress

None.

## Next Steps

Review post-implementation suggestions in final response.

## Files Modified/Created

- `speak-aloud-linux/SUGGESTIONS.md`
- `speak-aloud-linux/AGENTS.md`
- `speak-aloud-linux/tts_text_processor.py`
- `speak-aloud-linux/tts_synth_worker.py`
- `speak-aloud-linux/tts_ducking.py`
- `speak-aloud-linux/tts-daemon.py`
- `speak-aloud-linux/tts-settings.py`
- `speak-aloud-linux/tests/test_tts_suite.py`
- `speak-aloud-linux/README.md`
- `speak-aloud-linux/CHANGELOG.md`
- `.ai-sync/PROGRESS.md`
- `.ai-sync/HANDOFF.md`

## Blockers

None.

## Work In Progress

None.

## Next Steps

Review post-implementation suggestions in final response.

## Files Modified/Created

- `speak-aloud-linux/tts_text_processor.py`
- `speak-aloud-linux/tts_hud.py`
- `speak-aloud-linux/tts-settings.py`
- `speak-aloud-linux/tts_synth_worker.py`
- `speak-aloud-linux/tts_ocr.py`
- `speak-aloud-linux/speak.sh`
- `speak-aloud-linux/tests/test_tts_suite.py`
- `speak-aloud-linux/README.md`
- `speak-aloud-linux/CHANGELOG.md`
- `.ai-sync/PROGRESS.md`
- `.ai-sync/HANDOFF.md`

## Blockers

None.
