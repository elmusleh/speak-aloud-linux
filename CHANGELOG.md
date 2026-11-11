# Changelog

## 2026-11-11

- **Fix: Settings Studio crash on Save (`tts-settings.py`)**: `_save_all()` referenced an undefined `btn_audio_device`; defined it so saving no longer raises `NameError`.

- **Streamlined Tools Drawer, Audio Output Device in Settings & Subtitles Overlay Polish (`tts_hud.py`, `tts-settings.py`, `tests/test_tts_suite.py`)**:
  - **Haptic Audio Sound Completely Eliminated**: Removed audio tick feedback entirely (`play_haptic_click()` rendered as a safe no-op, preventing distracting click/tick sound playback on button clicks or jumping, and removed `chk_haptic_feedback` setting).
  - **Export to Anki Flashcards Completely Removed**: Deleted `tts_anki.py`, removed `btn_anki`, `_on_anki_clicked()`, hotkey <kbd>A</kbd>, and Anki settings controls.
  - **Streamlined 3-Dots More Tools Drawer**: Removed the confusing `+` Add Selection to Queue button (`btn_enqueue`); queue management is cleanly handled in the dedicated Playback Queue dialog (`btn_queue`). Removed Bookmark (`btn_bookmark`, hotkey <kbd>B</kbd>) and Sleep Timer (`btn_sleep`, timer loops, hotkey <kbd>Z</kbd>) action buttons from the drawer and HUD.
  - **Audio Output Device Management in Settings Studio**: Removed `btn_audio_device` from the popup drawer. Added active output sink detection (PipeWire `wpctl` & PulseAudio `pactl`), a selector dropdown with a Refresh button, and default sink switching directly in Settings Studio (`tts-settings.py`).
  - **Closed Captions (`CC`) Auto-Dismiss & Flicker-Free Word Karaoke**:
    - *Auto-Dismiss*: Subtitles automatically hide and clear immediately when audio completes, stops, or goes idle.
    - *Fixed White Flicker Between Words*: Fixed karaoke gap tracking so natural pauses between words maintain preceding word highlight instead of flashing all words white.
    - *Adjustable Width (% of Screen)*: Added `subtitles_width_percent` slider (40%–95%, default 80%) in Settings Studio; subtitles remain always centered horizontally.
    - *Snug Text-Wrapping Background*: Card size policy set to `Maximum`/`Preferred` with `AlignCenter` so the translucent background pill hugs the rendered text tightly.
  - **Automated Verification**: All 74 unit and integration tests passing in `tests/test_tts_suite.py`.

- **Action Button Text Option: Show Name Inside Button vs Hide Text (`tts-settings.py`, `tts_hud.py`, `tests/test_tts_suite.py`)**:
  - Replaced the "Compact / Comfortable" view-mode dropdown in Settings Studio with two plain-language radio options: **"Display the name next to each button icon (inside)"** and **"Hide the text (icon-only buttons)"**. They map to the existing `hud_view_mode` key (`comfortable` / `compact`), so saved configs keep working.
  - The popup's right-click menu now names the action that will happen ("Display Name Next to Button Icon" / "Hide Button Text"). Hotkey <kbd>V</kbd> still switches between the two.
  - Hidden-text mode keeps the rich hover tooltips on every button.
  - Extended `test_hud_view_mode_compact_vs_comfortable` to cover the new radio options (all 74 tests passing).

- **Preset Enforcement: Enable All Complete Mode & Elimination of Partial Presets (`tts-settings.py`, `tts_hud.py`, `tests/test_tts_suite.py`)**:
  - **Enable All All the Time**: Standardized the popup buttons configuration so all transport controls and drawer tools are enabled by default and all the time in Complete Full Feature Mode.
  - **Removed Destructive Partial Presets**: Removed `Minimal`, `Reader / Study`, and `Productivity` preset buttons from Settings Studio that previously hid action buttons and caused GUI dead-ends or empty layouts.
  - **Safe Preset Handler**: Refactored `_apply_button_preset()` to always enable all action buttons (`chk_btn_* = True`) even if called from legacy triggers or test suites.
  - **Profile Switcher Hardening**: Updated `cycle_hud_profile()` (<kbd>Shift+P</kbd>) in `FloatingPlayerWindow` to consistently maintain and re-assert the Complete Layout with all buttons visible, preventing accidental hotkey-triggered UI loss.
  - **Automated Verification**: Updated test suite asserting full button availability and complete mode enforcement (all 74 unit/integration tests passing).

- **HUD Haptic Feedback, Smooth Animated Drawer, Decoupled Live Transcript Companion, Closed Captions Overlay (`CC`) & Comfortable View (`tts_hud.py`, `tts-settings.py`, `tts_text_processor.py`, `tests/test_tts_suite.py`)**:
  - **Tactile Haptic Click Audio Feedback**: Implemented `play_haptic_click()` helper using `paplay` / `pw-play` / `canberra-gtk-play` on `/usr/share/sounds/freedesktop/stereo/onboard-key-feedback.oga`. Triggers a soft, subtle 5ms sensory tick when clicking transport controls, jumping, cycling speed, or toggling tools. Fully toggleable via `hud_haptic_feedback: 'yes'` in Settings Studio.
  - **Smooth Animated Drawer Unfurl / Collapse (`QVariantAnimation`)**: Replaced instantaneous height shifts with a smooth 180ms cubic height animation (`OutCubic`) between collapsed (72px) and expanded (118px+) states, providing modern desktop polish without child widget clipping.
  - **Decoupled Action Windows (No HUD Height Bloat)**: Decoupled companion tools from the main player window. Live Interactive Transcript now opens as an independent companion floating window (`LiveTranscriptWindow`) with draggable header, search filtering, count badge, and clickable jump-to-segment, keeping the main HUD deck strictly compact (~72px).
  - **Closed Captions (`CC`) / Movie Subtitles Overlay**: Built a floating video-style subtitle overlay (`SubtitlesWindow`) displaying spoken text with real-time word-level karaoke highlighting (vivid highlight on current spoken word, dimmed past words). Defaults to middle-bottom positioning with customizable text/background colors, font size, background opacity (default 85%), and click-through mode (`WA_TransparentForMouseEvents`). Toggled via `btn_cc` in the drawer and hotkey <kbd>C</kbd>.
  - **Settings Studio & Popup Buttons Dead-End Elimination**: In the "Minimal" preset, preserved `chk_btn_more: True` and `chk_btn_settings: True` so users are never stranded without access to settings. Added deck right-click `contextMenuEvent` for instant access to Settings Studio. Set default design preset to "Enable All".
  - **Dual View Modes (Compact vs Comfortable)**: Added Compact mode (icon-only buttons with rich descriptive tooltips) and Comfortable mode (wide pill buttons with icon + text label via `QPushButton.utilBtnComfortable`). Configurable in Settings Studio and toggleable via hotkey <kbd>V</kbd>.
  - **Automated Verification**: Added 5 new unit tests in `tests/test_tts_suite.py` asserting haptics, drawer animation, subtitles overlay, live transcript companion window, view modes, and context menu dead-end prevention (all 74 unit/integration tests passing).

- **Always-on-Top Window Stacking, More Tools Drawer Non-Disappearing Fix & Per-Language Playback Speed Memory (`speak.sh`, `tts_hud.py`, `tts_text_processor.py`, `tests/test_tts_suite.py`)**:
  - **Always-on-Top Stacking Across Desktops (`_ensure_stays_on_top`)**: Resolved issue where other application windows (Chrome, text editors, document viewers) displayed above and obscured the floating player HUD. Enforced explicit window stacking using Qt's `WindowStaysOnTopHint`, `raise_()`, and on Linux X11/Cinnamon (Muffin WM) automatically invoked `wmctrl -i -r <win_id> -b add,above,sticky`. Hooked into `showEvent`, `enterEvent`, `_shrink_to_fit`, `_toggle_tools_drawer`, and periodic daemon state polling.
  - **More Tools Drawer Disappearing Fix (`_toggle_tools_drawer` & `_shrink_to_fit`)**: Resolved issue where clicking `btn_more` to expand or collapse the tools drawer caused the popup to unexpectedly hide or collapse off-screen. Replaced `resize(w, 0)` with safe content height clamping `max(50, target_h)` and screen geometry bounds checking. Latched `manually_opened = True` and pinned window state during drawer interactions so background polling ticks never auto-hide the popup when idle.
  - **Per-Language Playback Speed Memory (`speed_en`, `speed_ar`, `speed_de`)**: Implemented persistent, language-specific speed memory. When speed is adjusted (via scroll wheel, click cycle, or right-click menu), it is automatically remembered per language in both flat config files (`speed_en`, `speed_ar`, `speed_de`) and `TTSSettingsStore`. In `speak.sh`, future TTS invocations read the detected segment language's saved speed before launching mpv. In `MPVTimelineController.refresh()`, dynamic language switches automatically apply the remembered speed for that language to mpv and the HUD.
  - **Automated Verification**: Added unit tests `test_language_specific_playback_speed_persistence` and `test_popup_stays_on_top_and_more_drawer_non_hiding` in `tests/test_tts_suite.py` asserting always-on-top attributes, non-disappearing drawer toggles, and per-language speed auto-switching (all 69 unit/integration tests passing).

- **Floating HUD Refinement: Non-Closing Skip-to-End, 3-Dots Drawer, Spatial Stability & Speed Normalization (`tts_hud.py`, `tests/test_tts_suite.py`)**:
  - **Non-Closing Move to End (`btn_end`, `▶▶|`)**: Refactored `_on_end_clicked` to call `controller.skip_to_end()`. Pauses playback, sets timeline progress to 100%, and flips the Hero button to Replay (`↻`) while keeping the floating window open and visible in its completed state (never dismissing or closing the tool).
  - **Reverted Expand Drawer Button to 3 Dots (`more-horizontal`)**: Restored the classic three horizontal dots (`•••`) icon on `btn_more` across default, light, and dark themes.
  - **Dynamic Height Elasticity & Spatial Anchor Stability (`_shrink_to_fit`)**: Implemented `_shrink_to_fit()` forcing the top-level frameless window to collapse back down to minimum content size (~72px) when the chunk progress bar or secondary tools drawer collapses, preventing empty space and restoring the user's intended resting vertical position (`_anchor_y`).
  - **Cohesive Primary Controls Grouping**: Centered the entire Row 2 control cluster with 3px button spacing and 6px separator gaps, pushing the Speed Pill, 5 transport controls, and 3-dots button together in a compact, unified arrangement.
  - **Speed Normalization to Prevent 1.88x Acceleration**: Normalized voice synthesis rate to `+0%` (eliminating the `+50%` synthesis rate compounding with `1.25x` player speed) and ensured the Speed Pill strictly reflects and sets real playback speed.
  - **Automated Verification**: Updated `test_compact_hud_minimization_and_transport_controls` asserting non-closing skip-to-end behavior and visibility retention (all 67 unit/integration tests passing).

- **Extended Popup Opacity Range (20%–100%) & Idle Transparency Fading Toggle (`tts-settings.py`, `tts_hud.py`, `tts_text_processor.py`, `tests/test_tts_suite.py`)**:
  - **Widened Active Opacity Range (20% to 100%)**: Expanded the active playback opacity slider in Settings Studio to range from 20% to 100% (previously 80% to 100%), allowing users who prefer a deep translucent overlay while listening to adjust opacity down to 20% while retaining full interactivity and mouse-hover 100% boost.
  - **Disable Idle Transparency Fading Toggle**: Added a dedicated `chk_idle_fading` ("Enable Idle Transparency Fading") checkbox in Settings Studio under the Popup Opacity & Transparency section. When unchecked, idle fading is completely disabled, keeping the floating player solid at the user's configured active opacity even after playback finishes or is idle.
  - **Dynamic Settings Field Interactivity**: When idle fading is disabled, the Idle & Finished Transparency slider and the Idle Fade Timeout spinbox are automatically grayed out and disabled in Settings Studio, preventing invalid or confusing state configurations.
  - **Extended Idle Timeout Upper Limit**: Widened the idle fade timeout limit from 30 seconds to **60 seconds**, giving users up to a full minute before idle transparency engages.
  - **Schema & Validation Synchronization**: Updated `TTSSettingsStore` schema with `hud_idle_fading_enabled` (defaulting to `'yes'`), updated validation clamps for `hud_opacity` (`0.20`–`1.00`) and `hud_idle_timeout_sec` (`1`–`60`), and synced configuration persistence to both JSON stores and flat config files.
  - **Automated Verification**: Updated `test_status_led_transparency_and_jump_settings` and `test_idle_only_transparency_mode` in `tests/test_tts_suite.py` asserting widened clamping bounds and solid opacity retention when idle fading is disabled (all 67 unit/integration tests passing).

- **Floating Player HUD Minimization, Clutter Elimination & 5-Button Transport Reorganization (`tts_hud.py`, `tts_text_processor.py`, `tests/test_tts_suite.py`)**:
  - **Screen Footprint Reduction (60% Area Saved)**: Reduced fixed window width from 384px to **315px** and base collapsed height from ~145px to **~72px**, cutting vertical space consumption by ~50% and screen area by ~60%.
  - **Eliminated Unnecessary Visual Clutter**: Completely removed the redundant hardware-style Status LED indicator and truncated title badge / text mode tag from the primary view. Retained hidden widgets on `FloatingPlayerWindow` to guarantee 100% backward compatibility with external scripts, status monitors, and test suites.
  - **Streamlined Two-Row Minimal Layout**:
    - **Row 1 (Timeline & Traybar Minimize)**: Slim time elapsed (`lbl_current`), continuous 5px seek slider (`slider`), remaining/total duration (`lbl_duration`), and direct Minimize-to-Traybar button (`btn_close`, `✕`).
    - **Row 2 (Speed, Centered Transport & Options Expander)**: Speed Pill (`btn_speed`, `1.5x`) anchored on the far left, a balanced 5-button transport cluster centered in the middle, and an Expand Drawer button (`btn_more`, `→`) anchored on the right.
  - **Centered 5-Button Transport Cluster**:
    - `btn_start` (`|◀◀` / `skip-back`): Restarts playback from 0.0s, or steps to the previous track in the playlist/queue if within the first 2.5 seconds.
    - `btn_back` (`-25`): Text-only 25-second jump backward.
    - `btn_play_pause`: Centered hero button for Play, Pause, and Replay at end of speech.
    - `btn_fwd` (`+5`): Text-only 5-second jump forward.
    - `btn_end` (`▶▶|` / `skip-forward`): Replaces the old square stop cube; skips audio directly to the end and stops, or advances to the next track in the queue/playlist.
  - **Dynamic Drawer Expander (`chevron-right` / `chevron-down`)**: Replaced the horizontal dots button with an intuitive expand arrow (`→`) that transforms to a down arrow (`↓`) when the secondary drawer (OCR, Transcript, Queue, MP3, Bookmark, Anki, Sleep, Settings) is open.
  - **Keyboard Navigation Expansion**: Added <kbd>Home</kbd> key for instant restart/previous track and <kbd>End</kbd> key for move to end/next track.
  - **Automated Verification**: Added unit test `test_compact_hud_minimization_and_transport_controls` asserting 315px width, hidden LED/title clutter, transport button functionality, and keyboard shortcuts (all 67 unit/integration tests passing).

## 2026-11-10

- **Eliminate Spoken SSML / W3C Markup Leak in Synthesis Pipeline (`tts_synth_worker.py`, `tts_text_processor.py`, `speak.sh`, `tests/test_tts_suite.py`)**:
  - **Identified & Resolved Tool-Side Spoken Markup Defect**: Discovered that `apply_adaptive_prosody()` was embedding raw `<prosody pitch="-2Hz" rate="+5%">` and `<break time="150ms"/>` tags around parentheticals and citations, and `tts_synth_worker.py` was prepending `<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US">`. Because `edge_tts.Communicate` automatically escapes all XML characters inside its own internal template, Microsoft's neural voices were literally reading aloud the raw XML text (*"speak version 1.0 xmlns http www w3 org 2001 10 synthesis xml lang en US prosody rate plus 5 percent..."*).
  - **Complete Markup Stripping Before Synthesis**: Removed `<speak>` wrapper injection from `tts_synth_worker.py` and enforced strict pre-synthesis regex sanitization removing any residual XML/HTML/SSML tags, converting `<break>` tags to natural comma pauses, and ensuring Edge TTS receives pure plain text.
  - **Prosody via Natural Punctuation**: Refactored `apply_adaptive_prosody` in `tts_text_processor.py` to use natural conversational punctuation (commas and breath spaces around parenthetical asides) instead of raw XML tags, achieving natural voice cadence without any markup speech leakage.
  - **CLI Fallback Sanitization**: Added strict tag-stripping filter before passing text to `edge-tts` CLI in `speak.sh`.
  - **Automated Verification**: Updated test suite asserting clean text generation with zero `<prosody`, `<speak`, or `w3.org` tags (66/66 tests passing).

- **Strict Idle-Only Transparency Enforcement & Active Playback Opacity Lock (`tts_hud.py`, `tts-settings.py`, `tts_text_processor.py`, `tests/test_tts_suite.py`)**:
  - **Deterministic Active Session Opacity Lock**: Implemented centralized `_sync_window_opacity` in `FloatingPlayerWindow` strictly locking HUD opacity to solid 1.0 (or configured active opacity >= 0.80) whenever speech synthesis or playback is active (`GENERATING`, `RETRYING`, `PLAYING`, or `PAUSED`). Ensured playback and paused states can NEVER trigger idle transparency.
  - **Accurate Inactivity & Replay Countdown**: Tracked `_last_active_time` across all playback events and user interactions (clicks, drags, keyboard hotkeys). The 5-second countdown to transparency strictly starts only AFTER audio reaches the end of the passage or playback is completely stopped. During the initial 5 seconds following playback completion, the player remains 100% visible so users can read the "Finished" indicator and click Replay.
  - **Instant 100% Hover Boost & Idle Restore**: Hovering over the floating player (`enterEvent`) instantly boosts opacity to 100% and resets the active interaction timestamp. Leaving the player (`leaveEvent`) restores solid opacity if playing/paused, or configured idle transparency (15%) if finished/idle.
  - **Settings Studio Active vs Idle Separation**: Updated Settings Studio slider ranges: Active Opacity now ranges 80%–100% (default 100% solid), preventing users from accidentally making active playback translucent, while Idle Transparency ranges 5%–100% (default 15% pass-through).
  - **Automated Test Suite Expansion**: Added unit test `test_idle_only_transparency_mode` bringing the automated test suite to 66/66 passing tests.

- **Documentation & Agent Instruction Enforcement (`AGENTS.md`, `SUGGESTIONS.md`)**:
  - Enforced strict agent rule requiring every Post-Implementation Suggestion presented in replies to be recorded in `SUGGESTIONS.md` under `### Post-Implementation Suggestions` on every turn without exception.
  - Mandated that `CHANGELOG.md` must always be updated before every commit.
  - Added Suggestions 10 through 14 into `SUGGESTIONS.md` with priorities, categories, and deferred justifications.

- **Floating Player Status LED Indicator, Idle Transparency Pass-Through & Configurable Jump Intervals (`tts_hud.py`, `tts-settings.py`, `tts_text_processor.py`)**:
  - **Status LED Indicator Placement**: Positioned the glowing 9×9px circular status LED directly after the Audio Speed button and immediately before the Header Text / Mode Badge in the header bar. Dynamically displays Emerald Green for playing, Cyan Blue for paused, Amber for synthesizing/loading, and Violet for finished/replay.
  - **Strict Idle Transparency Pass-Through Mode**: Enforced that pass-through transparency only engages after the configured idle timeout (default 5s, customizable 1–30s) when idle or finished. Active audio playback strictly keeps the HUD at normal active opacity. Hovering with the mouse instantly restores 100% opacity.
  - **Text-Only Jump Buttons (-25 / +5)**: Cleaned jump buttons to display text-only `-25` and `+5` without SVG icons, centered in secondary transport button boxes. Configurable from 1s to 120s in Settings Studio.
  - **Automated Test Suite Expansion**: Expanded `tests/test_tts_suite.py` to 65 passing unit and integration tests.

- **Guaranteed In-Order Early Text Playback & Progressive Parallel Synthesis (`speak.sh`, `tts_text_processor.py`)**:
  - **Early Text Playback Guarantee**: Ensured selected text chunks strictly begin playback on `seg_000` (early text, capped at <=140 chars for <0.3s startup) and never skip the opening sentence.
  - **Prioritized Chunk 0 Generation**: Chunk 0 initiates immediately with 0ms delay and highest priority, while subsequent chunks (`seg_001` to `seg_NNN`) synthesize concurrently in parallel in the background.
  - **Strict Chronological Appending**: Background playback loop monitors and appends chunks in strict ascending order (0 -> 1 -> 2 -> ... -> N-1) with gapless transitions and immediate recovery generation on transient network errors.
  - **Test Suite Expansion**: Added unit test `test_early_chunk_priority_and_in_order_streaming` bringing total test coverage to 64/64 passing tests.

- **Suggestions Ledger & Agent Instruction Sync (`SUGGESTIONS.md`, `AGENTS.md`)**:
  - Created `SUGGESTIONS.md` tracking all active and archived post-implementation suggestions under `### Post-Implementation Suggestions`.
  - Documented all 7 active unimplemented items with priorities, categories, what/why/how, status (`⏳ Unimplemented`), and explicit reasons/justifications for deferral.
  - Updated agent guidelines across project, `dev/`, and root `AGENTS.md` requiring atomic ledger maintenance on every implementation turn.

- **Offline Pre-Warming, Heartbeat Ping, Audio Deduplication, Speed Pitch Compensation & Diagnostics (`tts-daemon.py`, `tts_synth_worker.py`, `tts_ducking.py`, `tts_text_processor.py`, `tts-settings.py`)**:
  - **NetworkManager Transition Listener & Offline Pre-Warming**: Added `NetworkWatcher` subscribing to `org.freedesktop.NetworkManager` D-Bus `StateChanged` signals. Automatically writes network state (`online`/`offline`) to runtime tmpfs and proactively pre-warms local Piper neural ONNX models into Linux OS page-cache when disconnecting, bypassing Edge TTS network timeouts completely for instant local voice fallback.
  - **Dynamic Jittered Keep-Alive Heartbeat**: Added background keep-alive loop (`_jittered_keepalive_loop`) in `AsyncSynthServer` running every 180s–240s when idle to keep TLS sockets warm and eliminate connection latency.
  - **Multi-Tab Browser Audio Deduplication (Cross-Ducking)**: Added browser playback stream detection (`BROWSER_BINARIES`, `get_active_browser_playback_stream`) and dedicated cross-ducking (`cross_duck_browser_stream`) in `AudioDucker` to lower active browser media (e.g. YouTube, web podcasts) while TTS is speaking.
  - **Speed-Scaled Pitch Compensation**: Added subtle voice pitch grounding (`compute_speed_compensated_pitch`, -2Hz to -4Hz when speed >1.5x) to retain natural warmth and avoid shrillness at high playback speeds. Configurable in Settings Studio via `speed_pitch_compensation`.
  - **System Diagnostics & Health Report Generator**: Added `generate_system_diagnostics` auditing daemon service status, synthesis socket ping, PipeWire/PulseAudio sink info, Edge TTS / Piper / eSpeak-NG engine availability, network state, and audio cache size. Integrated into Settings Studio with "Run Diagnostics" and "Export Diagnostics (.txt)".
  - **Automated Lexicon Spelling Distance Correction (Fuzzy Phonetic Matching)**: Added `levenshtein_distance`, pluralization/possessive handling (`'s`, `s`), hyphen variants, and Levenshtein edit distance 1 matching in `apply_lexicon` for tokens >= 5 characters.
  - **Automated Test Suite Expansion**: Expanded `tests/test_tts_suite.py` to 63 unit and integration tests (all passing).

## 2026-11-09

- **Edge TTS Auth Token Refresh Failure Backoff & Mirror Switching (`tts_synth_worker.py`, `speak.sh`)**: Added intelligent detection of HTTP 403 / 429 Microsoft token authentication failures, WSServerHandshakeError, and clock skew adjustments (`is_edge_tts_auth_or_ratelimit`). Implemented exponential backoff with randomized jitter (`compute_jittered_backoff`), automatic DRM clock skew correction reset, and dynamic rotation across multiple modern Edge User-Agents and regional mirror endpoints (`rotate_edge_tts_identity`) across 3 retry attempts before falling back to local Piper neural synthesis. Added matching 403 retry backoff protection to CLI fallback in `speak.sh`.

- **Reorderable Buttons, HUD Transparency, Audio Sink Selector & System Integrations (`tts_hud.py`, `tts-settings.py`, `tts_text_processor.py`, `speak.sh`, `tts_synth_worker.py`, `tts_ocr.py`)**:
  - **Reorderable Tools Drawer**: Added dynamic drawer tool reordering inside Settings Studio (`QListWidget` with Move Up/Down controls) and live layout reordering via `hud_drawer_order` in `FloatingPlayerWindow`.
  - **HUD Opacity & Transparency Slider**: Added slider in Settings Studio (50% to 100%, default 95%) with automatic 100% opacity boost on hover (`enterEvent`/`leaveEvent`).
  - **Custom Keyboard Hotkey Remapper**: Added single-key shortcut remapper in Settings Studio mapping custom hotkeys (`transcript`, `bookmark`, `anki`, `queue`, `ocr`, `sleep`, `more`, `stop`) saved to `custom_hotkeys`.
  - **Profile Switcher Shortcut (<kbd>Shift+P</kbd>)**: Quick keyboard shortcut to rotate between Minimal, Reader, Productivity, and Default HUD button profiles.
  - **Audio Output Device Selector**: Added audio device switcher button and menu in More Tools Drawer querying PipeWire (`wpctl status`) and PulseAudio (`pactl list short sinks`), switching default output sink on demand.
  - **Gapless Segment Audio Crossfading**: Added `--gapless-audio=yes --audio-stream-silence=yes --audio-buffer=0.25` in `speak.sh` for seamless inter-segment playback.
  - **Battery & AC Power Awareness**: Added battery detection (`/sys/class/power_supply/BAT*/status`), throttling background synthesis workers when running on battery to conserve power.
  - **Desktop Notification Transport Actions**: Added interactive action buttons (`--action="pause=Pause" --action="stop=Stop"`) to desktop speech notifications.
  - **Automatic Text Punctuation Restorer for OCR**: Added `restore_punctuation_for_ocr` pass healing missing trailing periods, detached commas/question marks, and capitalizing lines for natural voice cadence.
  - **Spoken Reading History Log & Exporter**: Added JSONL session logger (`record_spoken_history`) and one-click Markdown and CSV export in Settings Studio.
  - **Async Synthesis Server Hardening**: Added `MAX_MESSAGE_BYTES = 1MB` payload cap and sliding-window rate-limiting in `AsyncSynthServer`.
  - **Wayland Native Screen Selection Fallback**: Added `slurp` + `grim` fallback in `tts_ocr.py` for Wayland desktop sessions.
- **Popup Buttons Management Tab in Settings Studio (`tts-settings.py`, `tts_hud.py`, `tts_text_processor.py`)**: Added a dedicated "Popup Buttons" tab in the Settings Studio allowing users to toggle and customize exactly which transport controls and action buttons appear in the Floating Player popup. Includes 4 one-click presets (**Minimal**, **Reader / Study**, **Productivity**, **Enable All**), individual control over all primary and drawer buttons, automatic drawer toggle hiding when all tools are disabled, and instant dynamic reload of button visibility on save without restarting the daemon.
- **OCR Lifecycle & Screen Font Preprocessing Fix (`tts_ocr.py`)**: Fixed `RegionOverlay` Qt window lifecycle to unblock `app.exec()` on region selection, right-click, and Escape (preventing `speak.sh` hangs). Added image preprocessing (2.5x Lanczos upscale, grayscale conversion, contrast boosting) and multi-PSM fallback (`--psm 6`, `--psm 3`, `--psm 11`) to accurately read fine screen text.
- **Compact Essentials HUD & Collapsible More Tools Drawer (`tts_hud.py`)**: Redesigned Floating HUD header by removing confusing status LED dot and truncated title snippet. Replaced with a prominent Speed Pill (`#speedPill`) on the left, clear mode badge, and essential controls (Play/Pause, Jump ±10s, Stop, Scrubber, Volume, Close). Moved secondary actions (`Enqueue`, `Transcript`, `Queue`, `OCR`, `Save MP3`, `Bookmark`, `Anki`, `Sleep`, `Settings`) into a collapsible **More Tools Drawer** toggled via the `...` button or <kbd>M</kbd> hotkey.
- **Configurable Chunk Sizing & Parallel Synthesis Tuning (`tts_text_processor.py`, `speak.sh`, `tts-settings.py`)**: Added `first_chunk_max` (default 140 chars) and `max_segment_chars` (default 280 chars) settings and CLI options (`--first-chunk-max`, `--max-segment-chars`). Priority-staggered synthesis starts chunk 0 with 0ms delay while subsequent chunks micro-stagger, ensuring near-instant time-to-first-sound.
- **AI Text Condenser / Summarizer Before Speech (`tts_text_processor.py`, `speak.sh --summarize`)**: Added `--summarize` flag leveraging local Ollama LLMs with automatic word-frequency extractive summarizer fallback when offline or unavailable.
- **Voice Clarity & Frequency Compensation EQ (`TTSSettingsStore`, `tts-settings.py`, `speak.sh`)**: Added vocal clarity equalizer preset (`--af="highpass=f=100,equalizer=f=3000:width_type=h:width=1000:g=3.5,acompressor"`) toggleable in Settings Studio to enhance speech intelligibility on laptop speakers.
- **Per-Application Speech Profiles (`speak.sh`, `app_rules.json`)**: Added support for application-specific voice, speed, and language rules mapped by X11 window class in `~/.config/tts_settings/app_rules.json`.
- **Audio Cache Checksum & Corrupt Header Verification (`tts_synth_worker.py`)**: Verifies audio stream magic headers (`ID3`, `RIFF`, sync bytes) and minimum byte thresholds before committing to cache, automatically pruning corrupt files.
- **Calibre eBook Library Direct Extractor (`tts_reader.py`, `speak.sh --calibre`)**: Added `--calibre` command to inspect, extract, and queue books directly from Calibre library directories.
- **Headless GitHub Actions CI Workflow (`.github/workflows/ci.yml`)**: Added headless CI pipeline with ShellCheck linting and Xvfb virtual framebuffer testing across Python 3.10-3.12.
- **Per-User `0700` Runtime Directory (`$XDG_RUNTIME_DIR/speak-aloud-$UID`)**: Isolated all IPC sockets (`mpv.sock`, `synth.sock`), lock files, queues, and segment work directories in `$XDG_RUNTIME_DIR/speak-aloud-$UID` (`0700`) with backward-compatible user-owned `/tmp` symlinks.
- **Persistent Async Synthesis Worker & Local Piper Neural Fallback (`tts_synth_worker.py`)**: Added a persistent UNIX-socket `asyncio` synthesis server inside `tts-daemon.py` (`synth.sock`) using `edge_tts.Communicate` in memory, with automatic fallback to local `piper-tts` ONNX neural models and `espeak-ng`.
- **Systemd User Service (`speak-aloud-daemon.service`)**: Added and enabled `~/.config/systemd/user/speak-aloud-daemon.service` with `Restart=on-failure`.
- **Interactive Sentence Transcript Drawer & HUD Hotkeys (`tts_hud.py`)**: Added a collapsible live Transcript drawer in `FloatingPlayerWindow` that highlights/auto-scrolls the active sentence and jumps on click, plus full keyboard hotkeys (`Space`, `←`/`→`, `[`/`]`, `T`, `Q`, `O`, `S`, `Esc`).
- **OCR Screen-Region & Image Speak Mode (`tts_ocr.py`, `speak.sh --ocr`)**: Added PyQt6 rubber-band screen-region capture and `--ocr-image` extraction via `tesseract`, accessible from CLI, Floating HUD, Tray menu, and Settings Studio.
- **Schema-Validated Atomic Settings & Pronunciation Lexicon (`TTSSettingsStore`, `lexicon.json`)**: Added strict schema validation, atomic `tempfile` + `os.replace` writes to `~/.config/tts_settings/settings.json`, and a customizable pronunciation dictionary (`kubectl`, `PyQt6`, `nginx`, etc.) with a GUI editor in `tts-settings.py`.
- **Floating On-Screen Player HUD (`tts_hud.py`, `tts-daemon.py`)**: Added an always-on-top, draggable dark-slate player popup inspired by `obsidian-edge-tts` (`FloatingPlayerUI`), featuring a unified cross-segment timeline seek bar, elapsed/total timecodes, Play/Pause/Replay, Jump `-10s`/`+10s`, Stop, live Speed selector pill (`0.75x`–`2.0x`), and one-click Save MP3.
- **Chunked Generation Progress (`ChunkedProgressUI`)**: Added real-time chunk synthesis progress bar and per-chunk status pills (`1 ✓`, `2 ⟳`, `3 ○`) backed by `/tmp/speak-aloud-work/manifest.json` and `seg_XXX.status`.
- **Playback Queue Manager (`QueueManagerUI`)**: Added a draggable companion Queue window and `speak.sh --queue` flag to enqueue selections, reorder items, loop, and auto-advance through queued passages.
- **Smart Markdown & Technical Text Processor (`tts_text_processor.py`)**: Added Markdown/frontmatter/URL/code filtering, math & comparison symbol speech conversion (`320 x 240` → `320 by 240`, `>=`, `<=`, `≈`), bullet list normalization, deterministic German detection (preventing false positives on English technical text), and fast-first-chunk splitting (~220 chars for `seg_000`).
- **Facelifted Settings & Studio GUI (`tts-settings.py`, `tts-settings.sh`)**: Replaced the YAD form with a 3-tab PyQt6 Studio Settings dialog featuring expanded voices, live Test Voice buttons, filter toggles, a Quick Speak & MP3 Export bench, and cache management.
- **Core Bug Fixes (`speak.sh`, `speak-stop.sh`)**: Fixed duplicate CLI parsing loop, fixed stray `fi` causing double playback in `--text` mode, normalized boolean config files (`TRUE`/`FALSE` vs `yes`/`no`), replaced slow `xdotool search` scans with 2ms `xprop WM_CLASS` lookup, and isolated daemon process group via `setsid`.

## 2026-10-15

- Require edge-tts 7.3.1 or newer on installation for the updated Microsoft speech authentication protocol.
- Report HTTP 403 as a rejected speech connection without repeated timeout retries.
- Show error and warning notifications and retain underlying synthesis errors for diagnosis.
- Verified live MP3 synthesis, playback with an active unmuted desktop audio stream, shortcut-mode playback with a controlled selection, and immediate HTTP 403 error handling.
