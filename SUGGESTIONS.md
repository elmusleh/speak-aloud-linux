# Suggestions Ledger — Speak a Loud Universal

This document tracks **only unimplemented / deferred Post-Implementation Suggestions**. Completed items are deleted from this file upon implementation; completed history lives in [CHANGELOG.md](CHANGELOG.md) and git commits.

---

### Post-Implementation Suggestions

1. **Automatic Audio Silence Trimming & Padding Normalization** — Priority 83% (High value) [Professionalism]
   - **What**: Automatically trim dead digital silence (>150ms) from the start and end of generated audio segments and enforce uniform inter-segment padding.
   - **Why**: Some Microsoft Edge neural voices and Piper ONNX models output variable leading/trailing digital silence (sometimes up to 400ms), which creates uneven pauses between sentences and interrupts natural reading rhythm.
   - **How**: Configure mpv's `--af=silenceremove=start_periods=1:start_duration=0.05:start_threshold=-50dB:detection=peak` or add frame-level silence detection in `tts_synth_worker.py` before caching.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Awaiting user prioritization; existing mpv gapless crossfading (`--gapless-audio=yes --audio-stream-silence=yes`) sufficiently softens inter-segment jumps for now without incurring additional DSP latency on CPU.

2. **Zero-Privilege Sandboxed Piper Execution (`bwrap --unshare-all`)** — Priority 80% (High value) [Security]
   - **What**: Run the offline neural Piper binary and ONNX runtime inside an unprivileged Linux namespace with no network access, a read-only root, and a private temporary filesystem.
   - **Why**: Untrusted third-party voice models or ONNX files downloaded from public repositories could harbor exploits or attempt network access; sandboxing isolates model execution completely from user files in `$HOME`.
   - **How**: In `synthesize_piper()` (`tts_synth_worker.py`), detect if `bwrap` is installed on the host and prefix the execution command with `bwrap --ro-bind / / --tmpfs /tmp --unshare-all --unshare-net --piper-args...`.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Pending explicit user confirmation and host verification, as Bubblewrap (`bwrap`) must be present on the host distribution, and local Piper models are currently sourced from verified official Hugging Face repositories.

3. **PipeWire Direct Native Node Driver (`pw-cat` / ALSA Zero-Copy)** — Priority 76% (High value) [Best practices]
   - **What**: Add a low-latency fallback direct streaming mode using `pw-cat -p` when `mpv` is not installed or when seeking ultra-low memory overhead (<5MB RAM).
   - **Why**: `mpv` carries video decoding libraries and OpenGL runtime overhead; for minimal desktop environments, remote SSH sessions, or resource-constrained devices, direct PipeWire streaming eliminates process overhead.
   - **How**: Add a `--driver pipewire` flag in `speak.sh` that detects PipeWire via `pw-cat` and streams raw decoded PCM or MP3 directly to `pw-cat -p --media-type=Audio --media-role=Speech`.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: mpv is currently bundled locally in `bin/mpv` and serves as the universal cross-desktop playback driver with comprehensive seeking and timeline socket support.

4. **Dynamic Speech Rate Adaptation for Technical Code Identifiers** — Priority 72% (High value) [Professionalism]
   - **What**: Automatically slow speech rate down by 15% when reading `snake_case`, `camelCase`, or long hexadecimal hash tokens.
   - **Why**: When listening to technical changelogs, stack traces, or code documentation at 1.5x+ speeds, complex multi-part variable names blend together and become illegible to human ears.
   - **How**: In `clean_and_filter_text()` (`tts_text_processor.py`), use regex patterns for `[a-z]+[A-Z][a-zA-Z]*` and `[a-z0-9]+_[a-z0-9_]+` and wrap them in `<prosody rate="-15%">...</prosody>` SSML tags before synthesis.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Needs fine-tuning on diverse languages (e.g. German compound nouns can trigger false camelCase detections if uppercase letters follow mixed casing) and user feedback on preferred pacing.

5. **Local SQLite Semantic Sentence Search for Spoken History** — Priority 67% (Nice to have) [Best practices]
   - **What**: Index spoken history in a lightweight SQLite database (`history.db`) with FTS5 full-text search instead of relying solely on line-delimited `history.jsonl`.
   - **Why**: Searching through tens of thousands of spoken sentences across months of reading in JSONL or Markdown gets slow; SQLite FTS5 provides instantaneous full-text querying directly within the Settings Studio Analytics tab.
   - **How**: Initialize `~/.local/share/speak-aloud/history.db` with an FTS5 virtual table in `tts_text_processor.py`, write records in tandem with `record_spoken_history()`, and add a search filter field in `_build_analytics_tab()`.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Current JSONL logging with Markdown and CSV export works cleanly for standard workloads; SQLite indexing adds minor disk write overhead that should be opted into.

6. **Automatic Clipboard Auto-Speak Mode with Modifier Lockout** — Priority 61% (Nice to have) [Professionalism]
   - **What**: An optional "Listen-as-you-copy" background monitor that automatically speaks newly selected clipboard text only when a specific lock key (e.g. <kbd>Scroll Lock</kbd> or <kbd>CapsLock</kbd>) is enabled.
   - **Why**: Eliminates having to press <kbd>Super+S</kbd> repeatedly when skimming research papers, documentation sites, or dictionaries.
   - **How**: Connect `QClipboard.dataChanged` inside `tts-daemon.py` with an internal state check verifying that the configured toggle is enabled and active X11/Wayland keyboard lock mask is present.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Potential for accidental speech triggers if the user forgets the lock key is active; explicit keyboard shortcut (<kbd>Super+S</kbd>) provides strict, deliberate control.

7. **Automated Synthetic PipeWire Audio Output Verification in CI** — Priority 58% (Nice to have) [Best practices]
   - **What**: Configure a dummy/null PulseAudio and PipeWire audio sink in GitHub Actions CI to assert actual playback completion and zero-drop audio delivery during automated testing.
   - **Why**: Validates that audio ducking, crossfading, and mpv playback execute without driver errors or buffer underruns in headless CI environments.
   - **How**: Add `pactl load-module module-null-sink sink_name=DummySink` in `.github/workflows/ci.yml` before running pytest.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Existing headless pytest suite (64 unit and integration tests) already runs cleanly with mock audio streams and socket assertions without requiring root PulseAudio daemon configuration in the runner.

8. **Predictive Lookahead Chunk Prefetching on Document Scroll** — Priority 75% (High value) [Best practices]
   - **What**: Detect active window scroll down events via X11/Wayland input listeners while TTS is playing the current selection, and proactively prefetch/synthesize the next visible paragraphs into cache before the user even selects them.
   - **Why**: For long-form reading, prefetching means that when you select the next section of an article or chapter, time-to-first-sound is exactly 0ms (instant cache hit).
   - **How**: In `tts-daemon.py`, add an optional scroll-delta watcher that queries the active window's next text buffer via `xdotool` or accessibility APIs and warms `cache_path`.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Awaiting user request and testing; requires careful bounds checking so background CPU/network isn't wasted prefetching text the user might not read.

9. **Dynamic Chunk Size Auto-Tuning Based on Network Latency RTT** — Priority 64% (Nice to have) [Professionalism]
   - **What**: Dynamically shrink `first_chunk_max` from 140 to 80 characters when connection RTT to Edge TTS exceeds 120ms, and expand it when on high-speed gigabit fiber.
   - **Why**: On cellular hotspots or high-latency Wi-Fi, synthesizing 140 chars takes 500ms+, but 80 chars starts in <200ms; adaptive chunk sizing ensures instantaneous audio start on any connection speed.
   - **How**: Measure the socket ping/handshake latency in `tts_synth_worker.py` and set a dynamic `first_chunk_max` variable in `$RUNTIME_DIR/adaptive_chunk_size`.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: The current default of 140 characters already starts in <0.3s on normal broadband; adaptive sizing adds network ping probing overhead that can be added in a future tuning release.

10. **LED Pulse / Breathing Animation During Synthesis** — Priority 82% (High value) [Professionalism]
    - **What**: Add a gentle pulsing / breathing CSS animation to the Amber status LED while neural speech chunks are synthesizing.
    - **Why**: Visual heartbeat lets you know immediately that background synthesis is actively progressing and the network connection hasn't stalled.
    - **How**: In `tts_hud.py`, use a `QVariantAnimation` or alternating opacity timer (`0.4` to `1.0`) on `self.status_led` when `data['is_loading']` is true.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Awaiting user prioritization; static Amber LED already clearly indicates synthesizing state without extra timer overhead.

11. **Smooth Fade-In/Fade-Out Window Opacity Transitions (`QPropertyAnimation`)** — Priority 78% (High value) [Professionalism]
    - **What**: Smoothly animate the window opacity transition between active (95%) and idle (15%) over 350ms with an ease-in-out easing curve instead of instantaneous steps.
    - **Why**: Eliminates jarring sudden opacity jumps when your mouse enters or leaves the window bounds.
    - **How**: Use `QPropertyAnimation(self, b"windowOpacity")` with `QEasingCurve.Type.InOutQuad` in `enterEvent` and `leaveEvent` inside `FloatingPlayerWindow`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Instant opacity change provides zero latency response on hover; smooth animation can be added if animated transitions are desired.

12. **Click-to-Toggle Status LED Mute/State Menu** — Priority 74% (High value) [Best practices]
    - **What**: Allow clicking the status LED to immediately open a compact status sheet showing active engine, latency, remaining queue, and cache hit status.
    - **Why**: Gives instant hardware-style diagnostics without opening the full Settings Studio dialog.
    - **How**: Subclass `QLabel` or install an event filter on `self.status_led` to catch `mousePressEvent` and present a mini status popup.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Tooltip currently provides immediate text status on hover; click interaction can be added if deeper telemetry is needed directly in HUD.

13. **Scroll-Wheel Scrubbing on Jump Buttons for Fast Variable Seeking** — Priority 69% (Nice to have) [Professionalism]
    - **What**: Allow scrolling the mouse wheel while hovering over the `-25` or `+5` buttons to jump in multi-second increments without multiple clicks.
    - **Why**: Lets you quickly scrub through long chapters or audiobooks in rapid burst skips without moving the mouse to the slider.
    - **How**: Implement `wheelEvent` on `self.btn_back` and `self.btn_fwd` to trigger `self.controller.jump_backward(delta * count)`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Timeline scrubber slider already provides continuous analog seeking across the entire speech duration.

14. **Configurable LED Position (Left vs Right of Speed Pill)** — Priority 60% (Nice to have) [Professionalism]
    - **What**: Add a toggle in the Popup Buttons tab to place the LED to the left of the speed pill, between speed and mode badge, or docked on the far right.
    - **Why**: Accommodates user aesthetic preferences for left-to-right scanning habits.
    - **How**: Store `hud_led_position` in `TTSSettingsStore` and adjust `header_row.insertWidget()` index accordingly.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: User explicitly designated the standard layout: directly after the Speed Pill and before the Header Text / Mode Badge.

15. **Adaptive Idle Opacity Based on Ambient Screen Luminance** — Priority 81% (High value) [Professionalism]
    - **What**: Automatically compute the background contrast beneath the floating player and dynamically calibrate idle opacity (e.g. 10% on pure dark pages vs 25% on white/bright PDFs).
    - **Why**: Fixed 15% opacity can look nearly invisible on very bright white backgrounds while being overly prominent on pitch-black terminal themes; contrast-adaptive opacity ensures the HUD outline is always subtly discernable without obscuring text.
    - **How**: In `_sync_window_opacity()`, sample a 10×10 pixel average under the window center using `QScreen.grabWindow` to measure background luminance and scale `target_opacity` within ±8%.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Awaiting user prioritization; current user-configured slider in Settings Studio already allows manual calibration to individual desktop wallpaper and reader contrast preferences.

16. **D-Bus Idle Inhibit / Screensaver Lockout During Long Audio Playback** — Priority 77% (High value) [Best practices]
    - **What**: Acquire an idle inhibitor cookie via `org.freedesktop.ScreenSaver` or `org.freedesktop.PowerManagement.Inhibit` while playing audio longer than 5 minutes.
    - **Why**: Prevents the screen from turning off or going to sleep in the middle of listening to an audiobook or lengthy article while taking notes.
    - **How**: In `tts-daemon.py`, call `Inhibit("Speak a Loud", "Playing long audio passage")` when `daemon_state == 'PLAYING'`, and release the cookie on pause/stop.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Users reading along often interact with the mouse/keyboard anyway, and modern desktop power managers (Cinnamon/GNOME) honor PipeWire audio stream activity when configured.

17. **Double-Click Header to Pin / Lock Window Full Opacity** — Priority 73% (High value) [Professionalism]
    - **What**: Allow double-clicking the player header or mode badge to temporarily toggle "Lock Opacity", preventing the HUD from fading to idle transparency until toggled off.
    - **Why**: Useful when actively referencing playback controls or queue count while working alongside another application without mouse hovering.
    - **How**: Add `mouseDoubleClickEvent` in `FloatingPlayerWindow` toggling `self._opacity_locked: bool` and reflecting the state with a tiny lock glyph on the mode badge.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Mouse hover already provides instant 100% opacity without requiring extra state management or visual indicator clutter.

18. **Transient Audio Underrun Auto-Padding Injector** — Priority 68% (Nice to have) [Best practices]
    - **What**: Detect when mpv reports a buffer underrun event (`playback-restart` or starvation) between segments and inject a microscopic 10ms comfort noise slice.
    - **Why**: Prevents subtle hardware DAC pop or click artifacts on older USB audio interfaces when switching between segment files under heavy CPU load.
    - **How**: Listen to mpv IPC property change events on `core-idle` and insert a tiny 10ms high-frequency dither buffer if latency spikes between files.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: mpv `--audio-stream-silence=yes` and `--audio-buffer=0.25` already keep audio pipelines active and eliminate popping on 99% of modern hardware.

19. **Zero-SSML Strict Grammar Validator in Worker Pipeline** — Priority 85% (High value) [Best practices]
    - **What**: Add an assertive pre-synthesis assertion in `synthesize_segment_async` that validates zero unescaped `<` or `>` characters remain in the payload before calling `edge_tts`.
    - **Why**: Guarantees that future feature additions or third-party web scrapers can never accidentally inject markup that could be read aloud by neural voices.
    - **How**: Check `assert not re.search(r'<[^>]+>', clean_text)` and log a warning while stripping if any stray angle brackets are detected.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Current regex cleaning in `tts_synth_worker.py` already cleanses all tags cleanly before calling Communicate; a dedicated AST grammar validator is an added defensive layer.

20. **Mathematical LaTeX Equation-to-Speech Converter** — Priority 79% (High value) [Professionalism]
    - **What**: Convert inline and block LaTeX math equations (`$E=mc^2$`, `\frac{a}{b}`) into natural conversational English (e.g. "E equals m c squared", "fraction a over b").
    - **Why**: Academic papers and technical documentation often include raw LaTeX syntax which neural TTS reads as awkward disjointed slashes and curly braces.
    - **How**: In `clean_and_filter_text()`, identify LaTeX math delimiters (`$...$`, `$$...$$`) and pass them through a lightweight rule-based converter mapping math symbols to English words.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Awaiting user prioritization; simple symbols (`x`, `+`, `-`, `approx`, etc.) are already handled by `replace_symbols`.

21. **Automated Acronym Pronunciation Expander with Language-Aware Phonetics** — Priority 74% (High value) [Professionalism]
    - **What**: Automatically detect capitalized acronyms (like `BayHIG`, `GVBl`, `BGB`, `NASA`, `API`) and insert intra-letter spaces or phonetic aliases if the engine tends to mispronounce them.
    - **Why**: In legal and technical documents (e.g. Bavarian statutes), acronyms like `GVBl.` or `BayRS` can sound slurred; spaced letters (e.g. `G V Bl`) force crystal-clear acronym pronunciation.
    - **How**: In `tts_text_processor.py`, add an acronym heuristic in `apply_lexicon` checking uppercase letter sequences and mapping known legal/tech acronyms.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: User-configurable Custom Lexicon in Settings Studio already allows custom alias definitions for any specific acronym.

24. **Miniature In-Player Waveform Visualizer on Scrubber** — Priority 79% (High value) [Professionalism]
    - **What**: Render a lightweight amplitude micro-waveform directly inside the horizontal seek slider groove using ffmpeg peak levels computed during synthesis.
    - **Why**: Allows users to visually see pauses, sentence breaks, and passage density before seeking, making navigation through long narrations intuitive.
    - **How**: Generate 100 normalized 8-bit peak floats during mp3 concat in `tts_synth_worker.py` and paint vertical bar ticks in `ClickJumpSlider.paintEvent`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Requires audio peak extraction step in worker pipeline; standard smooth gradient progress bar meets timeline needs without CPU decode overhead.

25. **Global Quick-Jump Interval Modifier (<kbd>Shift</kbd> / <kbd>Alt</kbd> Multiplier)** — Priority 74% (High value) [Best practices]
    - **What**: Holding <kbd>Shift</kbd> or <kbd>Alt</kbd> while clicking the `-25` or `+5` buttons multiplies the jump by 2x (-50s / +10s) or 4x (-100s / +20s).
    - **Why**: Gives users rapid long-distance rewinds and fast-forwards directly from the compact UI without opening Settings Studio.
    - **How**: In `btn_back` and `btn_fwd` click handlers, inspect `QApplication.keyboardModifiers()`, applying `2.0` multiplier if `ShiftModifier` is active.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Keyboard shortcuts (<kbd>Shift+Left</kbd> / <kbd>Shift+Right</kbd>) already support 2x scaled jumps; extending modifier detection to mouse clicks is a nice-to-have refinement.

26. **Playlist Chapter Marks on Timeline Scrubber** — Priority 71% (Nice to have) [Professionalism]
    - **What**: When playing multiple items from Queue or a multi-chapter document, render subtle tick marks on the scrubber showing segment/queue item boundaries.
    - **Why**: Visual chapter marks let users jump directly to specific articles or items in a multi-track reading queue with a single click.
    - **How**: In `ClickJumpSlider.paintEvent()`, iterate through `queue_items` duration offsets and paint 1px subtle notch dividers in `#6366F1`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Queue Window already provides individual item click-to-play; tick marks can be added when long multi-chapter EPUB books are actively loaded.

27. **MPRIS2 Position & Track Change Signals for Desktop Applet Synchronization** — Priority 81% (High value) [Best practices]
    - **What**: Emit D-Bus `Seeked` and `PropertiesChanged` signals for `Metadata` (track length, title) and `PlaybackStatus` whenever `_on_start_clicked` or `_on_end_clicked` changes tracks.
    - **Why**: Keeps external desktop widgets (Cinnamon media applet, KDE plasma media controller, GNOME media bar) in sync when skipping tracks via the compact HUD.
    - **How**: In `tts_mpris.py`, trigger `self.Seeked(int(target_time * 1e6))` and update `mpris_metadata` on queue advancement.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: The daemon polls state every 150ms and synchronizes MPRIS metadata; explicit signal emission adds extra D-Bus round-trips that can be tuned next.

28. **Audio Output Volume Wheel on Deck Surface** — Priority 68% (Nice to have) [Professionalism]
    - **What**: Allow scrolling the mouse wheel anywhere over the empty deck background to raise or lower TTS speech volume by ±5%.
    - **Why**: Quick volume adjustment without needing system volume keys or opening PulseAudio mixer when reading in noisy environments.
    - **How**: In `FloatingPlayerWindow.wheelEvent()`, if cursor is not over `btn_speed`, adjust `controller.mpv_set('volume', new_vol)`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Volume keys on modern keyboards handle output volume globally; dedicated speed wheel over `btn_speed` currently has higher utility for speech narration.

29. **Compact HUD Preset Toggle in Settings Studio Preview** — Priority 65% (Nice to have) [Professionalism]
    - **What**: Add a 1:1 scale live SVG/Qt preview of the compact popup dialog inside Settings Studio under the "Popup Player Buttons" tab.
    - **Why**: Users can see the exact layout effect of enabling/disabling buttons (Start, Jump, End, Speed, Drawer) before applying changes.
    - **How**: Embed a mock `FloatingPlayerWindow` or rendered SVG canvas in `_build_buttons_tab()` in `tts-settings.py`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Settings Studio already applies changes immediately to the live floating window via atomic JSON file watching.

30. **Window Backdrop Blur Effect on Wayland / KDE / Hyprland (`kwin-blur` / `hyprland:blur`)** — Priority 82% (High value) [Professionalism]
    - **What**: Add optional native Gaussian frosted-glass backdrop blur behind the HUD window when opacity is set between 20% and 90%.
    - **Why**: Semi-transparent windows without blur can make text on the HUD clash with dense text behind it; frosted blur keeps controls and timers 100% crisp and readable over any desktop background.
    - **How**: Set `_NET_WM_WINDOW_BLUR_BEHIND_REGION` on X11 or use Wayland layer shell blur protocols / `qt6ct` KWin blur atom on `FloatingPlayerWindow.winId()`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Requires compositor-specific blur extensions; standard alpha opacity operates universally across all Linux window managers.

31. **Temporary "Click-Through" Mode (Pass Mouse Events Directly to Underlying Window)** — Priority 78% (High value) [Best practices]
    - **What**: Add a toggle shortcut (e.g. <kbd>Super+Alt+T</kbd>) to make the floating player ignore mouse clicks (`Qt.WindowType.WindowTransparentForInput`) when deeply transparent.
    - **Why**: Allows users to click, highlight, and interact with text in the document directly beneath the player while listening, without the HUD intercepting clicks.
    - **How**: Toggle `Qt.WindowType.WindowTransparentForInput` flag on `self.setWindowFlags()` and call `self.show()`; restore regular mouse events on global hotkey or tray click.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Clicking the HUD is normally used to pause/seek; pass-through click mode requires a reliable global un-toggle shortcut to prevent losing window focus.

32. **Adaptive Dark/Light Contrast Shadow Ring Around HUD Text & Controls** — Priority 74% (High value) [Professionalism]
    - **What**: Add a subtle 1px dual-tone contour outline (high-contrast drop shadow) to HUD buttons, timer numbers, and scrubber track.
    - **Why**: At 20%–50% opacity over low-contrast or checkered document backgrounds, thin vector icons and fonts can lose definition; contour shading guarantees legible controls at any opacity level.
    - **How**: Apply `QGraphicsDropShadowEffect(blurRadius=3, color=QColor(0,0,0,180))` or CSS `text-shadow: 0 1px 2px rgba(0,0,0,0.85)` in HUD button stylesheets.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: The semi-dark glass acrylic container background already provides high contrast in dark mode; dropshadow filters can be added if users report readability friction on light themes.

33. **Per-Application Opacity Profiles (Auto-Detect Active Target App)** — Priority 70% (Nice to have) [Professionalism]
    - **What**: Automatically switch opacity settings depending on which application is currently focused (e.g. 95% opacity over browser/PDF reader, 50% opacity over terminal/code editor).
    - **Why**: Readers have different visual density requirements when reading dark IDE windows versus white Web pages.
    - **How**: Query the active window title/class via `xdotool getactivewindow getwindowclassname` or `wlr-foreign-toplevel-management` during daemon state polling and apply profile-specific HUD opacity.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Adds active window polling dependencies; universal manual opacity configuration works across all multi-app workflows.

34. **Double-Right-Click Instant Opacity Toggle (Cycle 100% ⇄ Configured Opacity)** — Priority 66% (Nice to have) [Professionalism]
    - **What**: Double-right-clicking on any blank area of the player toggles instantly between 100% full solid opacity and the configured custom active opacity.
    - **Why**: Provides a rapid one-hand mouse shortcut to inspect underlying text or restore full vibrancy without needing keyboard shortcuts or sliders.
    - **How**: Intercept `mouseDoubleClickEvent` in `FloatingPlayerWindow` for `Qt.MouseButton.RightButton`, toggling a temporary override boolean `_override_solid`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Mouse hover (`enterEvent`) already provides instant 100% opacity; explicit double-right-click is a nice-to-have manual latch.

35. **Idle Opacity Visual Ramp Indicator in Settings Studio** — Priority 62% (Nice to have) [Best practices]
    - **What**: Add a live interactive gradient preview bar in Settings Studio showing the transition curve from Active Opacity → Idle Fade Timeout → Idle Opacity.
    - **Why**: Helps users visualize the timing and appearance of transparency before closing settings, ensuring the configured delay and opacity feel natural.
    - **How**: Paint a custom `QWidget` using `QLinearGradient` displaying the active level, a dotted timeout zone, and the idle transparency level.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: The current numeric slider labels and immediate live HUD update already provide accurate feedback.

36. **Multi-Track Queue Drag-and-Drop Reordering in HUD Drawer** — Priority 71% (Nice to have) [Professionalism]
    - **What**: Allow reordering upcoming queue items by dragging and dropping them directly inside the compact HUD queue drawer.
    - **Why**: Users can reprioritize their listening list on the fly without opening the full Queue Manager window.
    - **How**: Enable `setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)` on the mini queue list widget.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Queue Manager window already provides reordering buttons (`chevron-up`/`chevron-down`); mini drawer is designed for quick inspection.

37. **Automatic Speech Rate Presets for Document Complexity** — Priority 68% (Nice to have) [Best practices]
    - **What**: Automatically recommend or switch to slower speech rate (e.g. 1.0x) for code/academic text and faster rate (1.5x) for narrative fiction/news.
    - **Why**: Reduces listening strain on dense technical material while speeding through light articles.
    - **How**: Compute Flesch-Kincaid readability score in `tts_text_processor.py` and suggest adaptive rate adjustment.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Needs user testing across diverse content types; manual speed pill control provides immediate user autonomy.

38. **One-Click Speed Lock / Anti-Drift Guardian** — Priority 60% (Nice to have) [Security]
    - **What**: Add a speed lock toggle in Settings Studio that strictly enforces player speed across all languages and rejects any per-language rate overrides.
    - **Why**: Completely guarantees that speech playback will always remain at the exact speed multiplier chosen by the user.
    - **How**: When `speed_lock = yes`, override `active_rate_mult = 1.0` and force Edge TTS synthesis rate to `+0%`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Normalizing `rate_en` to `+0%` in user configuration already resolved the speed compounding issue.

39. **Multi-Desktop Workspace Pinning Auto-Reassert (`_NET_WM_STATE_STICKY` Heartbeat)** — Priority 86% (High value) [Best practices]
    - **What**: Periodically verify and reassert `_NET_WM_STATE_STICKY` during long-running sessions to ensure the floating player remains present when switching virtual workspaces.
    - **Why**: Some Linux window managers (like Cinnamon Muffin or XFCE xfwm4) can occasionally drop sticky window state when workspaces are added, removed, or switched rapidly.
    - **How**: In `tts-daemon.py` or `FloatingPlayerWindow`, check `xprop -id <winId> _NET_WM_STATE` every 10 seconds and re-run `wmctrl -i -r <winId> -b add,sticky` if the state is missing.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: `_ensure_stays_on_top()` is already invoked on every show, hover, and drawer toggle, providing solid stacking without constant background polling.

40. **Per-Language Playback Pitch & Formant Offset Memory** — Priority 82% (High value) [Professionalism]
    - **What**: Remember customized vocal pitch offsets per language (e.g. `pitch_ar = +2Hz`, `pitch_en = -1Hz`, `pitch_de = +0Hz`) alongside per-language speeds.
    - **Why**: Arabic and German neural voices often have differing baseline vocal resonances; allowing per-language pitch matching creates a cohesive listening experience across multilingual documents.
    - **How**: Add `pitch_en`, `pitch_ar`, `pitch_de` keys to `TTSSettingsStore` and read them in `speak.sh` identically to `speed_${LANG_KEY}`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Global pitch setting currently satisfies standard use cases; per-language pitch tuning can be added if users request deeper vocal customization.

41. **EWMH Stacking Layer Self-Healing on Cinnamon Desktop Focus Change** — Priority 79% (High value) [Best practices]
    - **What**: Listen to D-Bus `org.Cinnamon` active window change signals and proactively raise the floating player HUD if a full-screen or utility window gains focus.
    - **Why**: Ensures that even when third-party apps attempt aggressive fullscreen grabs or modal popups, the floating player HUD remains prominently on top.
    - **How**: Connect `org.Cinnamon.LookingGlass` or X11 `_NET_ACTIVE_WINDOW` PropertyNotify event in `tts-daemon.py` and call `player_window._ensure_stays_on_top()`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Current `_ensure_stays_on_top()` on state polling ticks already keeps the window elevated without extra X11 event listeners.

42. **Zero-Delay Visual Drawer Collapse Snapping via Fixed Geometry Bounds** — Priority 75% (High value) [Professionalism]
    - **What**: Enforce fixed layout geometry hints so that closing the tools drawer snaps cleanly to exactly 72px without any sub-pixel intermediate repaint flashes.
    - **Why**: Prevents subtle 1-frame layout jitter when toggling the More Tools drawer on multi-monitor setups with fractional display scaling.
    - **How**: In `_shrink_to_fit()`, explicitly set `self.setFixedHeight(72)` before calling `self.adjustSize()` and resetting fixed height.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: `max(50, target_h)` already clamps height reliably without constraining dynamic theme padding.

43. **Granular Per-Language Speed Override Quick-Menu** — Priority 71% (Nice to have) [Professionalism]
    - **What**: In the right-click speed menu, display sub-menus showing saved speeds for English, Arabic, and German with one-click individual reset buttons.
    - **Why**: Allows users to inspect and adjust speeds for all languages simultaneously without having to switch active reading passages.
    - **How**: In `_show_speed_menu()`, append a "Language Speeds" submenu listing `EN: {speed_en}x`, `AR: {speed_ar}x`, `DE: {speed_de}x`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Speed pill automatically displays and sets the speed for the active language; full manual overview is accessible in Settings Studio.

44. **Local Configuration Integrity Checksum Validation for Per-Language Speeds** — Priority 66% (Nice to have) [Security]
    - **What**: Verify that numerical speed config values (`speed_en`, `speed_ar`, `speed_de`) loaded from flat files cannot be spoofed with invalid shell commands or negative floats.
    - **Why**: Protects against configuration tampering or corrupted text files causing unexpected mpv crashes.
    - **How**: In `speak.sh`, validate `awk -v s="$LANG_SPEED" 'BEGIN{exit !(s+0 >= 0.25 && s+0 <= 3.0)}'` and sanitize values in `tts_text_processor.py`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Both `speak.sh` (line 851) and `TTSSettingsStore.validate()` already enforce `_parse_float_clamped(..., 0.5, 3.0, 1.0)`, preventing invalid injection.

45. **Live Per-Language Speed Indicator Badge on Speed Pill** — Priority 63% (Nice to have) [Professionalism]
    - **What**: Display a tiny 2-letter language badge (e.g. `EN 1.5x` or `AR 1.25x`) on the Speed Pill when playback is active.
    - **Why**: Gives users immediate visual confirmation of which language profile speed is currently active and being controlled.
    - **How**: In `update_state`, update `self.btn_speed.setText(f"{eff_spd:g}x")` to include `f"{curr_lang.upper()} {eff_spd:g}x"` if text width allows.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Tooltip currently provides detailed language breakdown (`[AR rate +0% × player 1.25x]`); keeping the pill compact preserves the streamlined 315px width.

46. **Subtitles (`CC`) Custom Font Family & Text Shadow Customizer** — Priority 85% (High value) [Professionalism]
    - **What**: Allow selecting a custom font family (e.g. Inter, Roboto, DejaVu Sans, Fira Code) and configuring text drop shadow or outline stroke thickness for the Closed Captions overlay.
    - **Why**: High-contrast shadows or outlines ensure subtitle text remains razor-sharp and legible regardless of bright or busy background wallpaper or video content underneath.
    - **How**: Add `subtitles_font_family` and `subtitles_outline_px` keys to `TTSSettingsStore`, render in `SubtitlesWindow` stylesheet with `text-shadow: 0 1px 4px rgba(0,0,0,0.9), 0 0 2px #000;`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Awaiting user styling preferences; default high-contrast white-on-black overlay with semi-translucent background provides strong baseline readability.

48. **Subtitles Click-Through Mode Hotkey Toggle (<kbd>Ctrl+C</kbd>) with Visual Border Cue** — Priority 79% (High value) [Professionalism]
    - **What**: Allow toggling subtitle click-through mode on the fly via hotkey, displaying a subtle 1px dashed accent border when interactive and borderless when click-through is engaged.
    - **Why**: When click-through is enabled, users can interact with underlying applications; the dashed border provides clear visual confirmation of whether the subtitle window is currently capturing mouse clicks for repositioning.
    - **How**: In `SubtitlesWindow`, toggle `Qt.WidgetAttribute.WA_TransparentForMouseEvents` dynamically and update stylesheet border on <kbd>Ctrl+C</kbd>.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Subtitles click-through is currently configured cleanly in Settings Studio; in-flight hotkey toggling can be introduced in a future iteration.

50. **Closed Captions Window Draggable Snapping to Screen Edges & Centering Guides** — Priority 70% (Nice to have) [Professionalism]
    - **What**: Add magnetic snapping when dragging the subtitle overlay within 24px of screen edges or screen horizontal center.
    - **Why**: Makes positioning subtitles neat and symmetrical on ultra-wide or multi-monitor setups without tedious pixel-by-pixel alignment.
    - **How**: In `SubtitlesWindow.mouseMoveEvent`, calculate distance to screen horizontal center (`(screen.width() - win.width()) // 2`) and snap geometry when within threshold.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Subtitles overlay defaults automatically to clean bottom-center geometry with preset coordinates; free dragging already functions smoothly.

51. **Deck Context Menu Preset Quick-Switcher** — Priority 67% (Nice to have) [Best practices]
    - **What**: Add a submenu to the deck right-click context menu allowing instant switching between layout presets (Enable All, Minimal, Transport Only, Power User).
    - **Why**: Users can switch between a distraction-free minimal player and a full-featured power tool with two clicks right on the floating deck without launching the full Settings Studio.
    - **How**: In `FloatingPlayerWindow.contextMenuEvent`, populate a `Presets` submenu with actions connected to `_apply_button_preset()`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Context menu already provides direct access to Settings Studio and individual toggle actions; preset switching can be added as a sub-menu.

53. **Secure Subtitles Text Redaction Filter for Sensitive Strings (Passwords / Tokens)** — Priority 77% (High value) [Security]
    - **What**: Automatically detect and mask API keys, auth tokens, passwords, and credit card patterns (e.g. `sk-[a-zA-Z0-9]{20,}`, `Bearer [a-zA-Z0-9_\-\.]+`) with `••••••••` in the Closed Captions and Live Transcript displays.
    - **Why**: When screen sharing, streaming, or working in public spaces, sensitive credentials accidentally selected and spoken aloud are not exposed visually on screen in subtitles.
    - **How**: Run regex masking on chunk text before passing to `SubtitlesWindow.update_playback()` and `LiveTranscriptWindow.update_playback()`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Spoken text is usually user-initiated reading material; privacy regex redaction can be added as an optional security toggle.

54. **HTTP Range-Request Seeking on Local Streamer (`Accept-Ranges: bytes`)** — Priority 83% (High value) [Best practices]
   - **What**: Support HTTP `Range: bytes=...` headers (`206 Partial Content`) on the localhost audio streamer when serving completed or cached segments to `mpv`.
   - **Why**: Lets `mpv` perform sub-millisecond byte-accurate seeks inside cached HTTP-streamed tracks without needing to reload the local MP3 file first.
   - **How**: Parse the `Range` header in `AsyncSynthServer._handle_http_stream()` (`tts_synth_worker.py`) for completed/cached files and reply with `206 Partial Content` + `Content-Range`.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: `mpv` already seeks smoothly once segments commit to local disk (`seg_XXX.mp3`), and chunk 0 is short (~3–5s); full HTTP range support is a clean next optimization.

55. **GNOME, KDE Plasma & Hyprland Native Shortcut Installer Support** — Priority 79% (High value) [Professionalism]
   - **What**: Extend `setup-tts-shortcuts.sh` beyond Cinnamon to auto-register `Super+S`, `Shift+Super+S`, `Super+H`, and `Shift+Super+D` on GNOME (`gsettings org.gnome.settings-daemon.plugins.media-keys`), KDE (`kwriteconfig6`), and print ready-to-paste `bind` lines for Hyprland/Sway.
   - **Why**: Makes the new global Edge-Peek (`Super+H`) and Quick Dodge (`Shift+Super+D`) workflow work out of the box across every major Linux desktop environment.
   - **How**: Detect `$XDG_CURRENT_DESKTOP` in `setup-tts-shortcuts.sh` and dispatch to Cinnamon, GNOME, KDE, or Wayland compositor snippet output.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Current host uses Cinnamon (`org.cinnamon.desktop.keybindings`); cross-DE installer branches should be tested on each target desktop before enabling automatically.

57. **Subtle Engine Fallback Indicator When Switching Online Edge TTS → Offline Piper/eSpeak** — Priority 72% (High value) [Professionalism]
   - **What**: Show a compact non-intrusive tooltip/badge indicator (e.g. `Offline: Piper` or `Fallback: eSpeak`) on the HUD when a segment falls back from Microsoft Edge neural voices to a local offline engine.
   - **Why**: Gives instant clarity about why the voice timbre changed during an internet hiccup, instead of leaving the user wondering if settings changed.
   - **How**: Write the winning engine name (`edge-tts` / `piper` / `espeak`) into `seg_XXX.engine` in `tts_synth_worker.py` and surface it in `FloatingPlayerWindow`'s speed pill & scrubber tooltips.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Awaiting user preference on whether fallback status should appear only in tooltips or also as a tiny HUD icon.

58. **Periodic Stream Token Rotation in `AsyncSynthServer`** — Priority 68% (Nice to have) [Security]
   - **What**: Automatically rotate the 128-bit `stream_info.json` bearer token every 24 hours (or on daemon wake from suspend) with a short dual-token grace window for in-flight playback.
   - **Why**: Limits the lifetime of the local loopback bearer token on long-running multi-week desktop sessions.
   - **How**: Track `_prev_stream_token` + rotation timestamp inside `AsyncSynthServer._jittered_keepalive_loop()` and atomically rewrite `$RUNTIME_DIR/stream_info.json` (`0600`).
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: The token is already confined to `127.0.0.1` inside a `0700` user-only runtime directory with `0600` file permissions; daily rotation is defense-in-depth polish.

59. **Ambient Elevation Shadow, Circular Hero Play Button & Animated Loading Spinner** — Priority 83% (High value) [Professionalism]
   - **What**: Add a soft drop shadow + subtle top specular border to `#playerDeck`, style `btn_play_pause` as a crisp circular pill with `:pressed` tactile feedback, and animate the `loader-2` icon smoothly during loading/buffering.
   - **Why**: Gives the floating player clear visual separation over dark IDEs/terminals and makes loading vs playing unmistakably clear at a glance.
   - **How**: Attach `QGraphicsDropShadowEffect` to `self.deck`, round `transportHeroBtn` to `32×32 (radius 16px)`, and drive `self._spin_angle` in a lightweight 60ms timer only while `is_loading` or `is_buffering` is True.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Awaiting user prioritization after the duration/countdown enhancements.

60. **Auto-Avoid Cursor on `Super+S` Trigger (Smart Corner Nudge)** — Priority 81% (High value) [Best practices]
   - **What**: When new speech starts, check `QCursor.pos()` and automatically flip the floating HUD to the opposite corner if it would appear within 40px of where you just highlighted text.
   - **Why**: Ensures the popup never spawns directly on top of the paragraph you are actively reading or selecting.
   - **How**: In `FloatingPlayerWindow._update_from_state_internal()`, on new `session_id`, inspect `self.frameGeometry().adjusted(-40, -40, 40, 40).contains(QCursor.pos())` and call `dodge_to_opposite_corner()` when enabled.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Manual Quick Dodge (`Shift+D` / middle-click) and Edge-Peek (`Super+H`) already handle repositioning on demand; auto-nudge should be opt-in so fixed-corner users aren't surprised.

61. **Persist Remaining-Time vs Total-Time Display Preference** — Priority 79% (High value) [Professionalism]
   - **What**: Remember whether the user clicked `lbl_duration` into remaining-countdown mode (`-0:45`) or total-duration mode (`2:00 (1:00)`) across daemon restarts.
   - **Why**: Users who prefer seeing a live remaining countdown won't have to click `lbl_duration` again after rebooting or restarting the daemon.
   - **How**: Add `hud_show_remaining_time` (`yes`/`no`, default `no`) to `TTSSettingsStore` and persist it in `_on_duration_clicked()`.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Keeping the toggle session-local first avoids extra settings schema keys until the user confirms they want it sticky.

62. **Per-Item Estimated Duration Pill Inside Each Queue Row** — Priority 74% (High value) [Professionalism]
   - **What**: Display a compact right-aligned estimated duration label (e.g. `~1:40 (0:50)`) inside each individual item row in `QueueManagerWindow`, matching the header total.
   - **Why**: Helps you decide which queued article to listen to next when you only have a few minutes available.
   - **How**: In `QueueManagerWindow._rebuild_list()`, compute `max(1.2, len(text) / 14.5)` per item and render a muted duration badge beside the item title.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Header queue runtime summary covers overall listening time first while keeping each 368px queue row uncluttered.

63. **Optional Speed-Adjusted Elapsed Time Mode (`0:15 / 1:00 @ 2x`)** — Priority 70% (High value) [Professionalism]
    - **What**: Optionally scale `lbl_current` (elapsed time) by playback speed as well when in remaining/speed-focused view, so both left and right timestamps reflect real wall-clock minutes spent and remaining.
    - **Why**: Some podcast and audiobook listeners prefer seeing how much real clock time they have spent listening rather than raw audio-track position.
    - **How**: Add a right-click option on `lbl_current` toggling wall-clock elapsed (`cur / spd`) vs track position (`cur`).
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Keeping `lbl_current` as exact track position ensures scrubber timestamps always match transcript/subtitle audio offsets by default.

64. **One-Click Local Model Downloader (Supertonic 3 / Kokoro-82M) in Settings Studio** — Priority 86% (High value) [UX / Offline Quality]
    - **What**: Add a 1-click "Download Model" button with progress bar inside Settings Studio (next to the new Engine & Kokoro Voice dropdowns) that installs `supertonic` or fetches `kokoro-v1.0.onnx` + `voices-v1.0.bin` into `~/.local/share/kokoro/`.
    - **Why**: Lets users activate offline Supertonic 3 and Kokoro-82M neural voices without running `pip` or `curl` in a terminal.
    - **How**: Add a background download `QThread` with SHA-256 verification and disk-size readout in `tts-settings.py`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Both engines and Settings Studio engine/voice selectors are now live; interactive large-model downloads (~82–99 MB) should be explicitly triggered by user click.

65. **Drag-and-Drop Reordering Inside Playback Queue List** — Priority 82% (High value) [UX]
    - **What**: Allow dragging queue item rows up/down with the mouse to reorder upcoming passages in `QueueManagerWindow`.
    - **Why**: Faster and more intuitive than clicking up/down arrows when curating a multi-article listening queue.
    - **How**: Replace the `QVBoxLayout` rows in `QueueManagerWindow` with a styled `QListWidget` (`InternalMove` drag-drop mode) syncing `self.queue_items` on `rowsMoved`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Queue Mode (`Super+Q`), Recent History replay, Recent Documents, and Open File/URL were prioritized first.

66. **Event-Driven `mpv` IPC `observe_property` Background Thread** — Priority 78% (High value) [Performance]
    - **What**: Upgrade the locked `request_id` persistent Unix socket in `MPVTimelineController` to subscribe to `mpv` `observe_property` events (`pause`, `time-pos`, `eof-reached`, `filename`, `speed`) on a lightweight reader thread instead of polling every 150ms.
    - **Why**: Reduces idle IPC traffic to near-zero and delivers instant sub-10ms play/pause/EOF UI updates.
    - **How**: Spawn a daemon reader thread feeding a thread-safe property snapshot read by `refresh()`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Locked `request_id` persistent IPC already eliminated desync and connect churn; full event-driven observer can follow as a dedicated refactor.

67. **Speech Dispatcher Output Module Bridge (`speech-dispatcher`)** — Priority 76% (High value) [Linux Integration]
    - **What**: Provide an optional `speech-dispatcher` generic module config pointing at `speak-aloud-linux`'s warm `127.0.0.1` `/v1/audio/speech` endpoint.
    - **Why**: Lets Firefox Reader View, Orca, Foliate, and Calibre automatically speak with your configured Supertonic 3 / Kokoro-82M / Edge voices and pronunciation lexicon.
    - **How**: Ship a ready-to-enable `speechd/modules/speak-aloud.conf` template and installer flag in `install.sh`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Local OpenAI `/v1/audio/speech` endpoint is now live; modifying system `speech-dispatcher` configs should be opt-in.

68. **Voice Blending & Structural Multi-Voice Narration (Headings vs Body)** — Priority 74% (Medium value) [Audio Quality]
    - **What**: Support Kokoro voice blending (e.g. `60% af_heart + 40% af_bella`) and optional distinct pitch/voice cues for Markdown/EPUB headings and blockquotes vs body text.
    - **Why**: Gives long technical docs and ebooks unmistakable auditory hierarchy without visual glancing.
    - **How**: Tag heading/blockquote chunks with `role` in `tts_text_processor.py` and apply slight pitch/voice profile offsets in `tts_synth_worker.py`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Core prosody, paragraph pauses, and academic skip filters landed first.

69. **Automated Visual Regression Snapshot Suite in CI (`QT_QPA_PLATFORM=offscreen`)** — Priority 86% (High value) [Best practices]
    - **What**: Add a pytest check that renders Settings Studio, Compact HUD, Docked Panel, and Cinema Subtitles offscreen and asserts key layout invariants (sidebar row heights <= 44px, zero horizontal scrollbar overflow, subtitle width preservation after Lock).
    - **Why**: Prevents regressions like giant sidebar bricks, clipped controls, or narrow-collapsing subtitles from ever sneaking back in during future refactors.
    - **How**: Expand `test_lumina_grade_overhaul_cli_subtitles_and_settings` with `scrollArea.horizontalScrollBar().maximum() == 0` assertions across all 5 Settings pages (Basic & Advanced) and dark/light themes.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Core functional assertions and manual offscreen PNG inspection are already complete; full matrix layout assertions can be added in the next test pass.

70. **Shell Tab-Completion for `speak-aloud` (`bash` & `zsh`)** — Priority 81% (High value) [Professionalism]
    - **What**: Generate and install bash/zsh completion scripts for `speak-aloud` subcommands (`status`, `cc`, `queue`, `config`, `doctor`, etc.) and valid config keys.
    - **Why**: Makes `speak-aloud config set <Tab>` and `speak-aloud cc <Tab>` effortless to discover and type without memorizing exact key names.
    - **How**: Add `speak-aloud completion bash|zsh` in `speak_aloud_cli.py` (mirroring `lumina`) and have `install.sh` drop completions into `~/.local/share/bash-completion/completions/speak-aloud`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Core `speak-aloud` CLI subcommands and rich `--help` shipped first; shell completions are a quick follow-up.

71. **Auto-Tighten `~/.config/tts_settings` Permissions (`0700`) Inside `TTSSettingsStore.save()`** — Priority 80% (High value) [Security]
    - **What**: Automatically enforce `0o700` directory mode on `~/.config/tts_settings` and `0o600` on `settings.json` whenever Settings Studio or `speak-aloud config set` saves settings.
    - **Why**: `speak-aloud doctor` currently flags permissive `0o775` mode on the config directory; enforcing `0o700` on save protects stored translation API keys and custom lexicon history from other local users automatically.
    - **How**: Call `os.chmod(self.config_dir, 0o700)` and `os.chmod(tmp_path, 0o600)` inside `TTSSettingsStore.save()` in `tts_text_processor.py`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: `speak-aloud doctor --fix` already repairs this on demand; automatic enforcement on save can be enabled next.

72. **Per-Monitor Saved Subtitle Anchors for Dual/Docked Laptop Setups** — Priority 78% (High value) [Professionalism]
    - **What**: Store `SubtitlesWindow` `(cx, by, width_percent)` keyed by monitor name/resolution (`eDP-1`, `DP-1`, etc.) in `ui_positions.json` instead of a single global entry.
    - **Why**: When moving between an external 4K monitor and the built-in laptop display, your preferred subtitle width and vertical clearance stay tuned to each screen automatically.
    - **How**: Key `subtitles_window` entries by `f"{screen.name()}_{geo.width()}x{geo.height()}"` in `save_ui_position()` with fallback to the default key.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Relative `cx`/`by` ratios and percentage widths already adapt smoothly across monitors; per-monitor overrides are a nice multi-display refinement.

73. **Live `speak-aloud watch` Terminal Mini-Player & Karaoke Stream** — Priority 73% (High value) [Professionalism]
    - **What**: Add a `speak-aloud watch` subcommand that renders a live refreshing terminal status line + currently spoken sentence and highlighted word in ANSI color.
    - **Why**: Gives terminal-centric workflows (and SSH/tiling-WM users) the same glanceable progress and captions as the desktop HUD without leaving the terminal.
    - **How**: Poll `status` + `WORK_DIR/manifest.json` + active `seg_XXX.words.json` at 5Hz in `speak_aloud_cli.py` using ANSI cursor rewind until `Ctrl+C`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: `speak-aloud status` provides instant snapshot diagnostics first; live watch mode is a clean CLI enhancement.


74. **Comprehensive Test Coverage for New Features** — Priority 90% (Critical) [Best practices]
   - **What**: Add dedicated pytest unit tests for the three new user-requested features: (a) `cache_max_mb` auto-pruning LRU behavior with `st_mtime` sorting, (b) all three subtitle persistence modes ("once selected", "as long as turned on", "only for selected text") in `_sync_subtitles_overlay()`, and (c) floating window `_shrink_to_orb()` / `_expand_from_orb()` idle state transitions.
   - **Why**: Ensures the 100/100 test suite remains green as UI/CLI config logic evolves; prevents regressions when cache limits or persistence modes are adjusted by power users.
   - **How**: Expand `tests/test_tts_suite.py` with parameterized tests exercising `prune_audio_cache(max_size_mb=X)` edge cases (empty cache, exactly-at-threshold, well-over threshold), persistence mode branching in subtitle visibility logic, and idle-orb timing verification under mocked daemon states.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Core features shipped first; test scaffolding can be added in the next test-passing cycle.

75. **Visual Guide & Tooltips for Subtitle Persistence Modes in Settings Studio** — Priority 75% (High value) [Professionalism]
   - **What**: Add inline tooltips and a brief visual legend in the Settings Studio "Subtitles (CC)" page explaining the three persistence modes: "once selected" (⏳ clears on next daemon start), "as long as turned on" (📋 persists across sessions), "only for selected text" (📍 per-selection only). Include a tiny mockup showing each mode's behavior on the live preview canvas.
   - **Why**: Users often confuse the three modes at a glance; visual clarity reduces support questions and helps users choose the mode matching their workflow.
   - **How**: Add `QToolTip` on `self.cmb_subtitles_persistence` and render a 3-panel mockup in `SubtitleLivePreview` showing sample text appearing/disappearing under each mode. Connect the preview to the current settings value.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Modes functional via `subtitles_persistence` config key; visual affordances can be added when the Settings Studio revs for the next release.

76. **Daily LRU Cache Sweep Scheduler in `tts-daemon.py`** — Priority 70% (Medium value) [Best practices]
   - **What**: Add a lightweight daily background thread in `tts-daemon.py` that sweeps `~/.cache/speak-aloud/audio`, computes total size, and removes the oldest `.mp3` files (sorted by `st_mtime`) until total size falls below `cache_max_mb`. Run via `QTimer.singleShot` at midnight or after each synthesis completion.
   - **Why**: The user-configurable cap is a great start, but an automatic sweep ensures the cap is never silently exceeded if the user never opens Settings Studio to adjust it.
   - **How**: Add `self._cache_sweep_timer = QTimer()` single-shot to next midnight, connecting to a `_sweep_audio_cache()` method that uses `os.stat()` on cache files, sorts by `st_mtime`, and `os.remove()` oldest until `sum(st_size) < cache_max_mb * 1024 * 1024`. Reset timer daily.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: User-adjustable cap landed first; automatic daily sweep adds robustness for users who never touch the slider.

1. **Subtitle Position Persistence Across Sessions** — Priority 90% (Critical) [Usability]
   - **What**: Save the exact anchor position (, ) and expanded width () of cinema subtitles when the user locks them, restoring them automatically at daemon start.
   - **Why**: Users spend significant time manually positioning and sizing subtitles on multi-monitor setups; non-persistent lock defeats part of its purpose.
   - **How**: Store these values in  on Lock event and reload them during  in .
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Requires  signaling between HUD and Settings Studio; scheduled for next Settings refactor.

2. **Volume Ceiling Setting (MaxIMUM Output Cap)** — Priority 80% (High value) [Safety]
   - **What**: Add a  slider (50%–300%) in Audio & System settings to limit accidental extreme volumes from overdriven audio files.
   - **Why**: Protects hearing against unexpectedly loud content when switching between low-volume system audio and speak-aloud's elevation adjustments.
   - **How**: Wire  to 's  and  parameters, clamping the final value before passing to mpv/SynthWorker.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Requires coordinated unit tests for volume linearization across mpv (--softvol), PulseAudio (--volume), and onnx-runtime; lower urgency than packet loss corrections.

3. **Simplify Transcript/Playlist/History Panel** — Priority 75% (Medium value) [UX]
   - **What**: Replace the unified docked panel's "Playlist" section with a dedicated "Next Queue" view, and promote "History" to a searchable archive with skip/replay buttons. Add a user preference to show/hide sections.
   - **Why**: "Playlist" and "Queue" connotations confuse users; History is underused due to lack of direct access controls.
   - **How**: Add combo-box to toggle between simplified/compact modes, redesign  scripts for dedicated views, and evaluate merging History with the Search sidebar.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Awaiting user experience feedback from v0.8.5 Lumina-Docked HUD cohort; depends on v0.9 project cycle.

4. **Daily Audio Cache Sweep Scheduler** — Priority 75% (Medium value) [Maintenance]
   - **What**: Add a lightweight daily background thread in  that runs  at midnight or after each synthesis completion, respecting .
   - **Why**: Ensures the cache cap is enforced even if the user never manually triggers pruning, preventing silent overflow in long-running sessions.
   - **How**: Use  or  with daemon uptime tracking to trigger sweeps daily or after significant cache growth (>10% over cap).
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Initial cache cap landed first; automatic sweep adds robustness for power users who never touch the slider.

5. **Visual Guide for Subtitle Modes** — Priority 75% (Medium value) [Professionalism]
   - **What**: Add inline tooltips and a 3-panel live preview mockup in the Settings Studio Subtitles page, showing "once selected", "as long as turned on", and "only for selected text" behaviors.
   - **Why**: Users often misunderstand the modes; visual clarity reduces support questions.
   - **How**: Render a small static mockup in  and connect it to the combobox selection.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Modes functional; visual affordances to be added when the Settings Studio revs for the next NVIDIA/AMD driver config.

6. **CI Verification that Process Identity Matches /proc/self/comm** — Priority 78% (High value) [Best practices]
   - **What**: Add a pytest test that spawns the tts-daemon and verifies `ps` output shows `tts-daemon` rather than `python3`.
   - **Why**: Prevents regressions if `/proc/self/comm` writes are accidentally removed or if the daemon runs in a context where comm cannot be modified.
   - **How**: Write a test in `tests/` that starts the daemon via `subprocess.Popen`, waits briefly, then asserts `subprocess.run(["ps", "-o", "comm", "-p", str(proc.pid)], capture_output=True).stdout` contains `tts-daemon`.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Identity feature just landed; test scaffolding can be added once the CI matrix is stable.



8. **CI Guard: Fail Install if Any `.desktop` Uses `Exec=bash`** — Priority 82% (High value) [Professionalism]
   - **What**: Add a check in `install.sh` (and/or the test suite) that aborts with a clear message if any generated `.desktop` template starts with `Exec=bash` instead of the real launcher.
   - **Why**: The original process-identity regression came from `Exec=bash …/tts-settings.sh` making every bash process wear the Speak a Loud name/icon; an automated guard stops that bug class coming back when new shortcuts or launchers are added.
   - **How**: Append a small block to `install.sh` step 5 that greps the generated `speak-aloud.desktop` for `^Exec=bash` and exits non-zero with an explanatory message; also run `desktop-file-validate "$DESKTOP_FILE"` when available.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: One-off manual verification was done for this fix; a permanent guard belongs in the next CI/install hardening pass.

9. **Multi-Size PNG Icons for All Taskbar Contexts** — Priority 75% (High value) [Professionalism]
   - **What**: Generate `speak-aloud.png` at 16×16, 32×32, 48×48, 64×64, 128×128 and 256×256 via `tools/icon_png.py` and install each size into its matching hicolor apps directory.
   - **Why**: Taskbars, alt-tab switchers, file managers and menus each request different icon sizes; a single 48×48 PNG can look blurred or fall back to a generic icon on some surfaces.
   - **How**: Extend `tools/icon_png.py` with a size list and add the corresponding `cp` + directory lines in `install.sh` step 5.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: The 48×48 PNG fallback landed first; extra sizes are polish for HiDPI and large icon views.

10. **Offscreen Test: Exactly One Brand Suffix in Window Titles** — Priority 78% (High value) [Best practices]
   - **What**: Add a pytest that runs under `QT_QPA_PLATFORM=offscreen`, shows the Settings Studio window, and asserts its title contains exactly one `— Speak a Loud` suffix (no duplication like `X — Speak a Loud — Speak a Loud`).
   - **Why**: The user's complaint was exactly about duplicated/wrong names in window lists; locking this behavior in a test prevents accidental reintroduction when titles or the display name change.
   - **How**: Use `QTest.qWait` in offscreen mode, read `window.windowTitle()`, and assert `title.count('— Speak a Loud') == 1` for the settings and HUD windows.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Verified manually with `xprop`/`xdotool` under Xvfb; automated coverage to follow.

11. **Refresh Icon Cache After Install** — Priority 62% (Nice to have) [Best practices]
   - **What**: Call `gtk-update-icon-cache -q -t "$HOME/.local/share/icons/hicolor"` at the end of `install.sh` step 5 when the tool is available.
   - **Why**: Cinnamon/GNOME/KDE cache icon lookups, so a freshly installed PNG can appear as a missing icon until the cache is rebuilt or the session restarts.
   - **How**: Add `command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -t "$HOME/.local/share/icons/hicolor" || true` after the icon copies.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: The theme lookup plus local SVG/PNG fallback works without the cache; this is a convenience polish.

12. **Fail Loudly When the Brand Icon Can't Be Loaded** — Priority 60% (Nice to have) [Professionalism]
   - **What**: Log a one-time warning if `QIcon.fromTheme('speak-aloud')` and both local SVG/PNG fallbacks all resolve to null icons.
   - **Why**: Right now a missing icon silently degrades to Qt's generic application icon, making a misinstall hard to diagnose.
   - **How**: In the icon-loading blocks of `tts-daemon.py` and `tts-settings.py`, add a `logging.warning('Speak a Loud icon not found (theme/svg/png)')` after the fallbacks are exhausted.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Nice-to-have diagnostic; current fallbacks cover the shipped install layout.
