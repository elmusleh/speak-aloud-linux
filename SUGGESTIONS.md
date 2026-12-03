# Suggestions Ledger — Speak a Loud Universal

This document tracks all **Post-Implementation Suggestions** generated across development cycles. It records active/unimplemented items alongside the reason they remain deferred, as well as an archive of completed implementations to ensure ideas are never duplicated or lost.

---

## Active & Pending Suggestions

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

20. **Zero-SSML Strict Grammar Validator in Worker Pipeline** — Priority 85% (High value) [Best practices]
    - **What**: Add an assertive pre-synthesis assertion in `synthesize_segment_async` that validates zero unescaped `<` or `>` characters remain in the payload before calling `edge_tts`.
    - **Why**: Guarantees that future feature additions or third-party web scrapers can never accidentally inject markup that could be read aloud by neural voices.
    - **How**: Check `assert not re.search(r'<[^>]+>', clean_text)` and log a warning while stripping if any stray angle brackets are detected.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Current regex cleaning in `tts_synth_worker.py` already cleanses all tags cleanly before calling Communicate; a dedicated AST grammar validator is an added defensive layer.

21. **Mathematical LaTeX Equation-to-Speech Converter** — Priority 79% (High value) [Professionalism]
    - **What**: Convert inline and block LaTeX math equations (`$E=mc^2$`, `\frac{a}{b}`) into natural conversational English (e.g. "E equals m c squared", "fraction a over b").
    - **Why**: Academic papers and technical documentation often include raw LaTeX syntax which neural TTS reads as awkward disjointed slashes and curly braces.
    - **How**: In `clean_and_filter_text()`, identify LaTeX math delimiters (`$...$`, `$$...$$`) and pass them through a lightweight rule-based converter mapping math symbols to English words.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Awaiting user prioritization; simple symbols (`x`, `+`, `-`, `approx`, etc.) are already handled by `replace_symbols`.

22. **Automated Acronym Pronunciation Expander with Language-Aware Phonetics** — Priority 74% (High value) [Professionalism]
    - **What**: Automatically detect capitalized acronyms (like `BayHIG`, `GVBl`, `BGB`, `NASA`, `API`) and insert intra-letter spaces or phonetic aliases if the engine tends to mispronounce them.
    - **Why**: In legal and technical documents (e.g. Bavarian statutes), acronyms like `GVBl.` or `BayRS` can sound slurred; spaced letters (e.g. `G V Bl`) force crystal-clear acronym pronunciation.
    - **How**: In `tts_text_processor.py`, add an acronym heuristic in `apply_lexicon` checking uppercase letter sequences and mapping known legal/tech acronyms.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: User-configurable Custom Lexicon in Settings Studio already allows custom alias definitions for any specific acronym.

23. **Pre-Synthesis Text Pronunciation Sandbox Previewer in Settings Studio** — Priority 70% (Nice to have) [Best practices]
    - **What**: Add a "Test Speech Output" interactive text box in Settings Studio that highlights exactly how input text will be split, cleaned, and pronounced before playing.
    - **Why**: Lets users inspect how complex technical text, foreign names, or equations will sound and verify zero markup tags leak through before reading a long document.
    - **How**: In `tts-settings.py`, add a preview tab calling `clean_and_filter_text()` and showing a diff of raw text vs spoken words.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Lexicon tab already has a test word speaker; full paragraph preview can be added to the Lexicon & Cleaning tab.

24. **Markdown Footnote & Citation Auto-Silencing Toggle** — Priority 64% (Nice to have) [Professionalism]
    - **What**: Add a toggle in Settings Studio to optionally skip academic bracketed citations (e.g. `[1]`, `[12-14]`, `[Smith et al., 2020]`) completely instead of reading them.
    - **Why**: Listening to dense academic literature with citation numbers every sentence disrupts listening comprehension and flow.
    - **How**: Add `skip_bracketed_citations` in `clean_and_filter_text()` using regex `\[\d+(?:[–,-]\d+)*\]` and `\[[A-Z][a-z]+(?:\s+et\s+al\.)?,\s*\d{4}\]`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Some users studying academic papers prefer hearing citations; making this a configurable toggle is ideal when requested.

26. **Miniature In-Player Waveform Visualizer on Scrubber** — Priority 79% (High value) [Professionalism]
    - **What**: Render a lightweight amplitude micro-waveform directly inside the horizontal seek slider groove using ffmpeg peak levels computed during synthesis.
    - **Why**: Allows users to visually see pauses, sentence breaks, and passage density before seeking, making navigation through long narrations intuitive.
    - **How**: Generate 100 normalized 8-bit peak floats during mp3 concat in `tts_synth_worker.py` and paint vertical bar ticks in `ClickJumpSlider.paintEvent`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Requires audio peak extraction step in worker pipeline; standard smooth gradient progress bar meets timeline needs without CPU decode overhead.

27. **Global Quick-Jump Interval Modifier (<kbd>Shift</kbd> / <kbd>Alt</kbd> Multiplier)** — Priority 74% (High value) [Best practices]
    - **What**: Holding <kbd>Shift</kbd> or <kbd>Alt</kbd> while clicking the `-25` or `+5` buttons multiplies the jump by 2x (-50s / +10s) or 4x (-100s / +20s).
    - **Why**: Gives users rapid long-distance rewinds and fast-forwards directly from the compact UI without opening Settings Studio.
    - **How**: In `btn_back` and `btn_fwd` click handlers, inspect `QApplication.keyboardModifiers()`, applying `2.0` multiplier if `ShiftModifier` is active.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Keyboard shortcuts (<kbd>Shift+Left</kbd> / <kbd>Shift+Right</kbd>) already support 2x scaled jumps; extending modifier detection to mouse clicks is a nice-to-have refinement.

28. **Playlist Chapter Marks on Timeline Scrubber** — Priority 71% (Nice to have) [Professionalism]
    - **What**: When playing multiple items from Queue or a multi-chapter document, render subtle tick marks on the scrubber showing segment/queue item boundaries.
    - **Why**: Visual chapter marks let users jump directly to specific articles or items in a multi-track reading queue with a single click.
    - **How**: In `ClickJumpSlider.paintEvent()`, iterate through `queue_items` duration offsets and paint 1px subtle notch dividers in `#6366F1`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Queue Window already provides individual item click-to-play; tick marks can be added when long multi-chapter EPUB books are actively loaded.

29. **MPRIS2 Position & Track Change Signals for Desktop Applet Synchronization** — Priority 81% (High value) [Best practices]
    - **What**: Emit D-Bus `Seeked` and `PropertiesChanged` signals for `Metadata` (track length, title) and `PlaybackStatus` whenever `_on_start_clicked` or `_on_end_clicked` changes tracks.
    - **Why**: Keeps external desktop widgets (Cinnamon media applet, KDE plasma media controller, GNOME media bar) in sync when skipping tracks via the compact HUD.
    - **How**: In `tts_mpris.py`, trigger `self.Seeked(int(target_time * 1e6))` and update `mpris_metadata` on queue advancement.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: The daemon polls state every 150ms and synchronizes MPRIS metadata; explicit signal emission adds extra D-Bus round-trips that can be tuned next.

30. **Audio Output Volume Wheel on Deck Surface** — Priority 68% (Nice to have) [Professionalism]
    - **What**: Allow scrolling the mouse wheel anywhere over the empty deck background to raise or lower TTS speech volume by ±5%.
    - **Why**: Quick volume adjustment without needing system volume keys or opening PulseAudio mixer when reading in noisy environments.
    - **How**: In `FloatingPlayerWindow.wheelEvent()`, if cursor is not over `btn_speed`, adjust `controller.mpv_set('volume', new_vol)`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Volume keys on modern keyboards handle output volume globally; dedicated speed wheel over `btn_speed` currently has higher utility for speech narration.

31. **Compact HUD Preset Toggle in Settings Studio Preview** — Priority 65% (Nice to have) [Professionalism]
    - **What**: Add a 1:1 scale live SVG/Qt preview of the compact popup dialog inside Settings Studio under the "Popup Player Buttons" tab.
    - **Why**: Users can see the exact layout effect of enabling/disabling buttons (Start, Jump, End, Speed, Drawer) before applying changes.
    - **How**: Embed a mock `FloatingPlayerWindow` or rendered SVG canvas in `_build_buttons_tab()` in `tts-settings.py`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Settings Studio already applies changes immediately to the live floating window via atomic JSON file watching.

33. **Window Backdrop Blur Effect on Wayland / KDE / Hyprland (`kwin-blur` / `hyprland:blur`)** — Priority 82% (High value) [Professionalism]
    - **What**: Add optional native Gaussian frosted-glass backdrop blur behind the HUD window when opacity is set between 20% and 90%.
    - **Why**: Semi-transparent windows without blur can make text on the HUD clash with dense text behind it; frosted blur keeps controls and timers 100% crisp and readable over any desktop background.
    - **How**: Set `_NET_WM_WINDOW_BLUR_BEHIND_REGION` on X11 or use Wayland layer shell blur protocols / `qt6ct` KWin blur atom on `FloatingPlayerWindow.winId()`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Requires compositor-specific blur extensions; standard alpha opacity operates universally across all Linux window managers.

34. **Temporary "Click-Through" Mode (Pass Mouse Events Directly to Underlying Window)** — Priority 78% (High value) [Best practices]
    - **What**: Add a toggle shortcut (e.g. <kbd>Super+Alt+T</kbd>) to make the floating player ignore mouse clicks (`Qt.WindowType.WindowTransparentForInput`) when deeply transparent.
    - **Why**: Allows users to click, highlight, and interact with text in the document directly beneath the player while listening, without the HUD intercepting clicks.
    - **How**: Toggle `Qt.WindowType.WindowTransparentForInput` flag on `self.setWindowFlags()` and call `self.show()`; restore regular mouse events on global hotkey or tray click.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Clicking the HUD is normally used to pause/seek; pass-through click mode requires a reliable global un-toggle shortcut to prevent losing window focus.

35. **Adaptive Dark/Light Contrast Shadow Ring Around HUD Text & Controls** — Priority 74% (High value) [Professionalism]
    - **What**: Add a subtle 1px dual-tone contour outline (high-contrast drop shadow) to HUD buttons, timer numbers, and scrubber track.
    - **Why**: At 20%–50% opacity over low-contrast or checkered document backgrounds, thin vector icons and fonts can lose definition; contour shading guarantees legible controls at any opacity level.
    - **How**: Apply `QGraphicsDropShadowEffect(blurRadius=3, color=QColor(0,0,0,180))` or CSS `text-shadow: 0 1px 2px rgba(0,0,0,0.85)` in HUD button stylesheets.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: The semi-dark glass acrylic container background already provides high contrast in dark mode; dropshadow filters can be added if users report readability friction on light themes.

36. **Per-Application Opacity Profiles (Auto-Detect Active Target App)** — Priority 70% (Nice to have) [Professionalism]
    - **What**: Automatically switch opacity settings depending on which application is currently focused (e.g. 95% opacity over browser/PDF reader, 50% opacity over terminal/code editor).
    - **Why**: Readers have different visual density requirements when reading dark IDE windows versus white Web pages.
    - **How**: Query the active window title/class via `xdotool getactivewindow getwindowclassname` or `wlr-foreign-toplevel-management` during daemon state polling and apply profile-specific HUD opacity.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Adds active window polling dependencies; universal manual opacity configuration works across all multi-app workflows.

37. **Double-Right-Click Instant Opacity Toggle (Cycle 100% ⇄ Configured Opacity)** — Priority 66% (Nice to have) [Professionalism]
    - **What**: Double-right-clicking on any blank area of the player toggles instantly between 100% full solid opacity and the configured custom active opacity.
    - **Why**: Provides a rapid one-hand mouse shortcut to inspect underlying text or restore full vibrancy without needing keyboard shortcuts or sliders.
    - **How**: Intercept `mouseDoubleClickEvent` in `FloatingPlayerWindow` for `Qt.MouseButton.RightButton`, toggling a temporary override boolean `_override_solid`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Mouse hover (`enterEvent`) already provides instant 100% opacity; explicit double-right-click is a nice-to-have manual latch.

38. **Idle Opacity Visual Ramp Indicator in Settings Studio** — Priority 62% (Nice to have) [Best practices]
    - **What**: Add a live interactive gradient preview bar in Settings Studio showing the transition curve from Active Opacity → Idle Fade Timeout → Idle Opacity.
    - **Why**: Helps users visualize the timing and appearance of transparency before closing settings, ensuring the configured delay and opacity feel natural.
    - **How**: Paint a custom `QWidget` using `QLinearGradient` displaying the active level, a dotted timeout zone, and the idle transparency level.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: The current numeric slider labels and immediate live HUD update already provide accurate feedback.

39. **Haptic / Audio Click Feedback on HUD Buttons** — Priority 81% (High value) [Professionalism]
    - **What**: Add optional subtle tactile micro-click audio feedback when clicking transport buttons or jumping.
    - **Why**: Provides immediate sensory confirmation that an input registered without needing to keep visual focus on the popup.
    - **How**: Play a 5ms soft system tick via libcanberra (`ca_context_play`) or PipeWire event on button click.
    - **Status**: ✅ Implemented (Phase 17)
    - **Reason Deferred**: None; implemented in Phase 17 via `play_haptic_click()` helper.

40. **Smooth Animated Drawer Unfurl / Collapse (`QTimeLine` Height Interpolator)** — Priority 77% (High value) [Professionalism]
    - **What**: Animate the height expansion and collapse of the secondary tools drawer and chunk progress bar over 180ms instead of an instantaneous jump.
    - **Why**: Smooth motion softens layout shifts and aligns with modern desktop polish (macOS/GNOME).
    - **How**: Use `QTimeLine` or `QVariantAnimation` to animate `self.setFixedHeight` between collapsed height (72px) and expanded drawer height (118px).
    - **Status**: ✅ Implemented (Phase 17)
    - **Reason Deferred**: None; implemented in Phase 17 via `_animate_drawer()` with `QVariantAnimation` (180ms `OutCubic`).

42. **Multi-Track Queue Drag-and-Drop Reordering in HUD Drawer** — Priority 71% (Nice to have) [Professionalism]
    - **What**: Allow reordering upcoming queue items by dragging and dropping them directly inside the compact HUD queue drawer.
    - **Why**: Users can reprioritize their listening list on the fly without opening the full Queue Manager window.
    - **How**: Enable `setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)` on the mini queue list widget.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Queue Manager window already provides reordering buttons (`chevron-up`/`chevron-down`); mini drawer is designed for quick inspection.

43. **Automatic Speech Rate Presets for Document Complexity** — Priority 68% (Nice to have) [Best practices]
    - **What**: Automatically recommend or switch to slower speech rate (e.g. 1.0x) for code/academic text and faster rate (1.5x) for narrative fiction/news.
    - **Why**: Reduces listening strain on dense technical material while speeding through light articles.
    - **How**: Compute Flesch-Kincaid readability score in `tts_text_processor.py` and suggest adaptive rate adjustment.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Needs user testing across diverse content types; manual speed pill control provides immediate user autonomy.

44. **Timeline Scrubber Thumbnail / Sentence Peek Tooltip** — Priority 65% (Nice to have) [Professionalism]
    - **What**: Show a floating sentence snippet tooltip above the scrubber slider thumb as you hover or drag along the timeline.
    - **Why**: Allows users to seek to exact sections or paragraphs visually before releasing the mouse button.
    - **How**: Map hover position ratio to segment text in `ClickJumpSlider.mouseMoveEvent` and display `QToolTip.showText`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Scrubber micro-tooltip currently shows accurate `MM:SS` timestamp preview; sentence peek can be added if users request deeper text preview.

45. **One-Click Speed Lock / Anti-Drift Guardian** — Priority 60% (Nice to have) [Security]
    - **What**: Add a speed lock toggle in Settings Studio that strictly enforces player speed across all languages and rejects any per-language rate overrides.
    - **Why**: Completely guarantees that speech playback will always remain at the exact speed multiplier chosen by the user.
    - **How**: When `speed_lock = yes`, override `active_rate_mult = 1.0` and force Edge TTS synthesis rate to `+0%`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Normalizing `rate_en` to `+0%` in user configuration already resolved the speed compounding issue.

46. **Multi-Desktop Workspace Pinning Auto-Reassert (`_NET_WM_STATE_STICKY` Heartbeat)** — Priority 86% (High value) [Best practices]
    - **What**: Periodically verify and reassert `_NET_WM_STATE_STICKY` during long-running sessions to ensure the floating player remains present when switching virtual workspaces.
    - **Why**: Some Linux window managers (like Cinnamon Muffin or XFCE xfwm4) can occasionally drop sticky window state when workspaces are added, removed, or switched rapidly.
    - **How**: In `tts-daemon.py` or `FloatingPlayerWindow`, check `xprop -id <winId> _NET_WM_STATE` every 10 seconds and re-run `wmctrl -i -r <winId> -b add,sticky` if the state is missing.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: `_ensure_stays_on_top()` is already invoked on every show, hover, and drawer toggle, providing solid stacking without constant background polling.

47. **Per-Language Playback Pitch & Formant Offset Memory** — Priority 82% (High value) [Professionalism]
    - **What**: Remember customized vocal pitch offsets per language (e.g. `pitch_ar = +2Hz`, `pitch_en = -1Hz`, `pitch_de = +0Hz`) alongside per-language speeds.
    - **Why**: Arabic and German neural voices often have differing baseline vocal resonances; allowing per-language pitch matching creates a cohesive listening experience across multilingual documents.
    - **How**: Add `pitch_en`, `pitch_ar`, `pitch_de` keys to `TTSSettingsStore` and read them in `speak.sh` identically to `speed_${LANG_KEY}`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Global pitch setting currently satisfies standard use cases; per-language pitch tuning can be added if users request deeper vocal customization.

48. **EWMH Stacking Layer Self-Healing on Cinnamon Desktop Focus Change** — Priority 79% (High value) [Best practices]
    - **What**: Listen to D-Bus `org.Cinnamon` active window change signals and proactively raise the floating player HUD if a full-screen or utility window gains focus.
    - **Why**: Ensures that even when third-party apps attempt aggressive fullscreen grabs or modal popups, the floating player HUD remains prominently on top.
    - **How**: Connect `org.Cinnamon.LookingGlass` or X11 `_NET_ACTIVE_WINDOW` PropertyNotify event in `tts-daemon.py` and call `player_window._ensure_stays_on_top()`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Current `_ensure_stays_on_top()` on state polling ticks already keeps the window elevated without extra X11 event listeners.

49. **Zero-Delay Visual Drawer Collapse Snapping via Fixed Geometry Bounds** — Priority 75% (High value) [Professionalism]
    - **What**: Enforce fixed layout geometry hints so that closing the tools drawer snaps cleanly to exactly 72px without any sub-pixel intermediate repaint flashes.
    - **Why**: Prevents subtle 1-frame layout jitter when toggling the More Tools drawer on multi-monitor setups with fractional display scaling.
    - **How**: In `_shrink_to_fit()`, explicitly set `self.setFixedHeight(72)` before calling `self.adjustSize()` and resetting fixed height.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: `max(50, target_h)` already clamps height reliably without constraining dynamic theme padding.

50. **Granular Per-Language Speed Override Quick-Menu** — Priority 71% (Nice to have) [Professionalism]
    - **What**: In the right-click speed menu, display sub-menus showing saved speeds for English, Arabic, and German with one-click individual reset buttons.
    - **Why**: Allows users to inspect and adjust speeds for all languages simultaneously without having to switch active reading passages.
    - **How**: In `_show_speed_menu()`, append a "Language Speeds" submenu listing `EN: {speed_en}x`, `AR: {speed_ar}x`, `DE: {speed_de}x`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Speed pill automatically displays and sets the speed for the active language; full manual overview is accessible in Settings Studio.

51. **Local Configuration Integrity Checksum Validation for Per-Language Speeds** — Priority 66% (Nice to have) [Security]
    - **What**: Verify that numerical speed config values (`speed_en`, `speed_ar`, `speed_de`) loaded from flat files cannot be spoofed with invalid shell commands or negative floats.
    - **Why**: Protects against configuration tampering or corrupted text files causing unexpected mpv crashes.
    - **How**: In `speak.sh`, validate `awk -v s="$LANG_SPEED" 'BEGIN{exit !(s+0 >= 0.25 && s+0 <= 3.0)}'` and sanitize values in `tts_text_processor.py`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Both `speak.sh` (line 851) and `TTSSettingsStore.validate()` already enforce `_parse_float_clamped(..., 0.5, 3.0, 1.0)`, preventing invalid injection.

52. **Live Per-Language Speed Indicator Badge on Speed Pill** — Priority 63% (Nice to have) [Professionalism]
    - **What**: Display a tiny 2-letter language badge (e.g. `EN 1.5x` or `AR 1.25x`) on the Speed Pill when playback is active.
    - **Why**: Gives users immediate visual confirmation of which language profile speed is currently active and being controlled.
    - **How**: In `update_state`, update `self.btn_speed.setText(f"{eff_spd:g}x")` to include `f"{curr_lang.upper()} {eff_spd:g}x"` if text width allows.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Tooltip currently provides detailed language breakdown (`[AR rate +0% × player 1.25x]`); keeping the pill compact preserves the streamlined 315px width.

53. **Subtitles (`CC`) Custom Font Family & Text Shadow Customizer** — Priority 85% (High value) [Professionalism]
    - **What**: Allow selecting a custom font family (e.g. Inter, Roboto, DejaVu Sans, Fira Code) and configuring text drop shadow or outline stroke thickness for the Closed Captions overlay.
    - **Why**: High-contrast shadows or outlines ensure subtitle text remains razor-sharp and legible regardless of bright or busy background wallpaper or video content underneath.
    - **How**: Add `subtitles_font_family` and `subtitles_outline_px` keys to `TTSSettingsStore`, render in `SubtitlesWindow` stylesheet with `text-shadow: 0 1px 4px rgba(0,0,0,0.9), 0 0 2px #000;`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Awaiting user styling preferences; default high-contrast white-on-black overlay with semi-translucent background provides strong baseline readability.

54. **Live Transcript Full-Text Export with Spoken Timestamp Alignments (SRT / VTT)** — Priority 82% (High value) [Best practices]
    - **What**: Add a one-click button in the Live Transcript window to export the active spoken session directly as standard `.srt` or `.vtt` subtitle files.
    - **Why**: Enables users to repurpose synthesized speech and aligned word boundaries for video editing, lecture dubbing, or accessible presentations without manual transcription.
    - **How**: Map `controller.chunks_meta` and word timings into timestamped SRT subtitle blocks (`00:00:01,000 --> 00:00:04,500`) and save via file dialog or copy to clipboard.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Standard Markdown and CSV export is currently supported via Spoken History in Settings Studio; dedicated SRT/VTT time-coded export can be added when requested.

55. **Subtitles Click-Through Mode Hotkey Toggle (<kbd>Ctrl+C</kbd>) with Visual Border Cue** — Priority 79% (High value) [Professionalism]
    - **What**: Allow toggling subtitle click-through mode on the fly via hotkey, displaying a subtle 1px dashed accent border when interactive and borderless when click-through is engaged.
    - **Why**: When click-through is enabled, users can interact with underlying applications; the dashed border provides clear visual confirmation of whether the subtitle window is currently capturing mouse clicks for repositioning.
    - **How**: In `SubtitlesWindow`, toggle `Qt.WidgetAttribute.WA_TransparentForMouseEvents` dynamically and update stylesheet border on <kbd>Ctrl+C</kbd>.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Subtitles click-through is currently configured cleanly in Settings Studio; in-flight hotkey toggling can be introduced in a future iteration.

56. **Configurable Haptic Feedback Audio Volume & Sound Profile Selector** — Priority 76% (High value) [Professionalism]
    - **What**: Provide an audio volume slider and sound profile picker (e.g. Subtle Tick, Soft Pop, Mechanical Click, System Beep) for the HUD haptic button feedback.
    - **Why**: Different headphones, speakers, and room environments require softer or louder clicks so feedback is reassuring without being jarring or bleeding into microphone input.
    - **How**: Pass `--volume=<percentage>` to `paplay` / `pw-play` or select between sound files in `/usr/share/sounds/freedesktop/stereo/` (`audio-volume-change.oga`, `message-new-instant.oga`, etc.) via `TTSSettingsStore`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Soft system tick (`onboard-key-feedback.oga`) provides a gentle, unobtrusive default; fine volume adjustment can be added if users request custom tick profiles.

57. **Live Transcript Auto-Scroll Lock / Follow-Along Pause on Manual User Scroll** — Priority 73% (High value) [Best practices]
    - **What**: Automatically pause transcript auto-scrolling when the user scrolls up to read earlier sentences, and resume follow-along scrolling when scrolled back to the bottom.
    - **Why**: Prevents the reading position from violently snapping back down while the user is trying to inspect, select, or copy a previously spoken sentence.
    - **How**: Connect `QScrollBar.valueChanged` on the transcript scroll area; detect when slider is within 10px of maximum to re-engage auto-scroll lock.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Current auto-scroll ensures the spoken line is always in view; scroll-lock pause can be added for deeper long-form transcript inspection.

58. **Closed Captions Window Draggable Snapping to Screen Edges & Centering Guides** — Priority 70% (Nice to have) [Professionalism]
    - **What**: Add magnetic snapping when dragging the subtitle overlay within 24px of screen edges or screen horizontal center.
    - **Why**: Makes positioning subtitles neat and symmetrical on ultra-wide or multi-monitor setups without tedious pixel-by-pixel alignment.
    - **How**: In `SubtitlesWindow.mouseMoveEvent`, calculate distance to screen horizontal center (`(screen.width() - win.width()) // 2`) and snap geometry when within threshold.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Subtitles overlay defaults automatically to clean bottom-center geometry with preset coordinates; free dragging already functions smoothly.

59. **Deck Context Menu Preset Quick-Switcher** — Priority 67% (Nice to have) [Best practices]
    - **What**: Add a submenu to the deck right-click context menu allowing instant switching between layout presets (Enable All, Minimal, Transport Only, Power User).
    - **Why**: Users can switch between a distraction-free minimal player and a full-featured power tool with two clicks right on the floating deck without launching the full Settings Studio.
    - **How**: In `FloatingPlayerWindow.contextMenuEvent`, populate a `Presets` submenu with actions connected to `_apply_button_preset()`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Context menu already provides direct access to Settings Studio and individual toggle actions; preset switching can be added as a sub-menu.

60. **Subtitles Live Word Timing Interpolation for Cloud Voices Without Token Timestamps** — Priority 80% (High value) [Professionalism]
    - **What**: Estimate word-by-word karaoke highlights proportionally based on character length and syllable count when a TTS engine does not provide native word boundary events.
    - **Why**: Ensures smooth, engaging karaoke highlighting works consistently across all engines and local Piper fallback models, not just Edge TTS neural streams.
    - **How**: Calculate syllable/character duration weights for each word in the segment, generating synthetic timeline bounds across the known segment duration.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Edge TTS neural voices already supply exact boundary tokens via WebSocket metadata; interpolation is only required for legacy engines.

61. **Secure Subtitles Text Redaction Filter for Sensitive Strings (Passwords / Tokens)** — Priority 77% (High value) [Security]
    - **What**: Automatically detect and mask API keys, auth tokens, passwords, and credit card patterns (e.g. `sk-[a-zA-Z0-9]{20,}`, `Bearer [a-zA-Z0-9_\-\.]+`) with `••••••••` in the Closed Captions and Live Transcript displays.
    - **Why**: When screen sharing, streaming, or working in public spaces, sensitive credentials accidentally selected and spoken aloud are not exposed visually on screen in subtitles.
    - **How**: Run regex masking on chunk text before passing to `SubtitlesWindow.update_playback()` and `LiveTranscriptWindow.update_playback()`.
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Spoken text is usually user-initiated reading material; privacy regex redaction can be added as an optional security toggle.

---

## Implemented Suggestions Archive

### Post-Implementation Suggestions (Completed)

#### Phase 17 (Haptics, Smooth Animated Drawer, Decoupled Transcript, Closed Captions Overlay & Comfortable View)
- [x] **Action Button Text Option (Show Name Inside vs Hide Text)** — Priority 85% [Professionalism]
  - *Implemented in*: `tts-settings.py`, `tts_hud.py`, `tests/test_tts_suite.py`
  - *Details*: Two plain-language radio options in Settings Studio mapped to `hud_view_mode`; the context menu item is labelled with the action it performs; hotkey <kbd>V</kbd> toggles.
- [x] **Enforce Enable All All the Time & Remove Partial Presets** — Priority 94% [Professionalism]
  - *Implemented in*: `tts-settings.py`, `tts_hud.py`, `tests/test_tts_suite.py`
  - *Details*: Standardized Complete Mode as the permanent layout where all actions are enabled all the time. Removed partial presets (`Minimal`, `Reader / Study`, `Productivity`) that hid buttons and caused UI dead-ends. Ensured `_apply_button_preset()` and `cycle_hud_profile` (<kbd>Shift+P</kbd>) always maintain the Complete full-feature layout.
- [x] **Haptic / Audio Click Feedback on HUD Buttons** — Priority 81% [Professionalism]
  - *Implemented in*: `tts_hud.py`, `tts-settings.py`, `tts_text_processor.py`, `tests/test_tts_suite.py`
  - *Details*: Added tactile audio feedback via `play_haptic_click()` using `paplay`/`pw-play` on `/usr/share/sounds/freedesktop/stereo/onboard-key-feedback.oga`. Configurable via `hud_haptic_feedback: 'yes'` in Settings Studio.
- [x] **Smooth Animated Drawer Unfurl / Collapse (`QVariantAnimation`)** — Priority 77% [Professionalism]
  - *Implemented in*: `tts_hud.py`, `tests/test_tts_suite.py`
  - *Details*: Replaced instant height snapping with smooth 180ms `OutCubic` height animation between collapsed (72px) and expanded (118px+) drawer height.
- [x] **Decoupled Action Windows (Independent Live Transcript Companion)** — Priority 88% [Professionalism]
  - *Implemented in*: `tts_hud.py`, `tests/test_tts_suite.py`
  - *Details*: Extracted embedded transcript deck into `LiveTranscriptWindow` (independent 380px companion window) with draggable header, search filtering, and clickable jump-to-segment, keeping the main HUD strictly compact.
- [x] **Closed Captions (`CC`) / Movie Subtitles Overlay Window** — Priority 90% [Professionalism]
  - *Implemented in*: `tts_hud.py`, `tts-settings.py`, `tts_text_processor.py`, `tests/test_tts_suite.py`
  - *Details*: Floating video-style subtitle overlay (`SubtitlesWindow`) displaying spoken text with real-time word-level karaoke highlighting (vivid current word, dimmed past words). Default middle-bottom position with customizable text/bg colors, font size, opacity, and click-through mode.
- [x] **Settings Studio & Popup Buttons Dead-End Elimination & View Modes** — Priority 92% [Best practices]
  - *Implemented in*: `tts-settings.py`, `tts_hud.py`, `tests/test_tts_suite.py`
  - *Details*: In "Minimal" preset, always preserved `chk_btn_more: True` and `chk_btn_settings: True`; added deck right-click `contextMenuEvent` for instant access to Settings Studio. Added Compact (icon-only + tooltips) vs Comfortable (icon + text labels) view modes with hotkey <kbd>V</kbd>. Default look set to "Enable All".

#### Phase 16 (Always-on-Top Stacking, More Tools Stability & Per-Language Speed Memory)
- [x] **Always-on-Top Stacking Across Application Windows (`_ensure_stays_on_top`)** — Priority 93% [Professionalism]
  - *Implemented in*: `tts_hud.py`, `tests/test_tts_suite.py`
  - *Details*: Enforced explicit window elevation above all applications using Qt's `WindowStaysOnTopHint`, `raise_()`, and EWMH `wmctrl -i -r <win_id> -b add,above,sticky`. Hooked into `showEvent`, `enterEvent`, `_shrink_to_fit`, `_toggle_tools_drawer`, and daemon state polling.
- [x] **More Tools Drawer Disappearing Fix (`_toggle_tools_drawer` & `_shrink_to_fit`)** — Priority 90% [Professionalism]
  - *Implemented in*: `tts_hud.py`, `tests/test_tts_suite.py`
  - *Details*: Replaced invalid height 0 resize with safe content clamping `max(50, target_h)` and screen geometry bounds checking. Latched `manually_opened = True` and pinned window state during drawer interactions so background polling ticks never auto-hide the popup when idle.
- [x] **Per-Language Playback Speed Memory (`speed_en`, `speed_ar`, `speed_de`)** — Priority 88% [Best practices]
  - *Implemented in*: `speak.sh`, `tts_hud.py`, `tts_text_processor.py`, `tests/test_tts_suite.py`
  - *Details*: Stored speed adjustments per language in flat files (`speed_en`, `speed_ar`, `speed_de`) and `TTSSettingsStore`. In `speak.sh`, future TTS invocations read the detected segment language's saved speed before launching mpv. In `MPVTimelineController.refresh()`, dynamic language switches automatically apply the remembered speed for that language to mpv and the HUD.

#### Phase 15 (HUD Refinement, Non-Closing Skip-to-End, 3-Dots Drawer & Speed Normalization)
- [x] **Non-Closing Skip to End & Replay Transition (`btn_end`)** — Priority 91% [Professionalism]
  - *Implemented in*: `tts_hud.py`, `tests/test_tts_suite.py`
  - *Details*: Replaced tool closure in `_on_end_clicked` with `controller.skip_to_end()`, pausing audio, moving timeline scrubber to 100%, and flipping the hero button to Replay (`↻`) while keeping the floating player HUD open and visible.
- [x] **Revert Expand Drawer Button to 3 Dots (`more-horizontal`)** — Priority 86% [Professionalism]
  - *Implemented in*: `tts_hud.py`
  - *Details*: Replaced arrow icon with clean 3 horizontal dots icon (`more-horizontal`) for `btn_more` across default, light, and dark themes.
- [x] **Dynamic Height Elasticity & Spatial Anchor Stability (`_shrink_to_fit`)** — Priority 88% [Best practices]
  - *Implemented in*: `tts_hud.py`
  - *Details*: Added `_shrink_to_fit()` forcing the top-level frameless window to collapse back down to minimum content size (~72px) when chunk progress or secondary tools drawer collapses, while locking and restoring resting `_anchor_y` coordinates.
- [x] **Compact Primary Controls Grouping** — Priority 84% [Professionalism]
  - *Implemented in*: `tts_hud.py`
  - *Details*: Streamlined `controls_row` spacing to 3px and grouped speed pill, 5 transport buttons, and 3-dots drawer cohesively in the center of the HUD.
- [x] **Speed Normalization to Halt 1.88x Acceleration** — Priority 89% [Professionalism]
  - *Implemented in*: `tts_hud.py`, `~/.config/tts_settings/settings.json`, `~/.config/tts_settings/rate_en`
  - *Details*: Set voice rate baseline to `+0%` to stop synthesis rate from compounding with mpv playback speed, ensuring playback strictly matches user-selected speeds.

#### Phase 14 (Popup Opacity & Transparency Control Expansion)
- [x] **Extended Active Opacity Range & Idle Transparency Fading Toggle** — Priority 88% [Professionalism]
  - *Implemented in*: `tts-settings.py`, `tts_hud.py`, `tts_text_processor.py`, `tests/test_tts_suite.py`
  - *Details*: Widened the active playback opacity slider in Settings Studio from 80%–100% down to 20%–100% (allowing deep translucent HUD overlay if desired). Added a dedicated "Enable Idle Transparency Fading" toggle checkbox that completely turns off idle fading (keeping the window solid at active opacity even after playback finishes), dynamically graying out the idle opacity slider and timeout spinbox when disabled. Widened idle timeout up to 60 seconds.

#### Phase 13 (Popup HUD Minimization & 5-Button Transport Reorganization)
- [x] **Floating Player HUD Minimization & Two-Row Streamlined Layout** — Priority 90% [Professionalism]
  - *Implemented in*: `tts_hud.py`, `tts_text_processor.py`, `tests/test_tts_suite.py`
  - *Details*: Reduced window width from 384px to 315px and base collapsed height to ~72px (saving ~60% screen area). Completely eliminated the redundant status LED and title text clutter from the visible display. Streamlined into 2 rows: Row 1 holds timeline scrubber with timestamps and direct tray minimize button (`✕`); Row 2 features the Speed Pill (`1.5x`) on the far left, a balanced 5-button transport cluster centered (`|◀◀` Start, `-25` Jump, `▶/⏸` Play/Pause/Replay, `+5` Jump, `▶▶|` End/Next Track), and a dynamic chevron expand drawer button (`→`/`↓`) on the right. Added <kbd>Home</kbd> and <kbd>End</kbd> keyboard shortcuts.

#### Phase 12 (Commit b72d896)
- [x] **Floating Player Status LED Indicator** — Priority 85% [Professionalism]
  - *Implemented in*: `tts_hud.py`
  - *Details*: Replaced clunky text state label in controls row with a hardware-style glowing 9×9px circular status LED in header row placed right after the audio speed button and just before the header text / mode badge (Green for playing, Blue for paused, Amber for synthesizing/loading, Violet for finished/replay).
- [x] **Configurable Idle & Finished Transparency Mode** — Priority 82% [Professionalism]
  - *Implemented in*: `tts_hud.py`, `tts-settings.py`, `tts_text_processor.py`
  - *Details*: Automatically transitions floating player to high transparency pass-through mode (default 15% opacity, customizable 5%–100%) strictly after configured idle timeout (default 5s, range 1–30s) when idle or finished. Never triggers during active audio playback. Instantly restores 100% opacity on mouse hover (`enterEvent`).
- [x] **Configurable Playback Jump Intervals (-25s / +5s)** — Priority 79% [Best practices]
  - *Implemented in*: `tts_hud.py`, `tts-settings.py`, `tts_text_processor.py`
  - *Details*: Replaced rotate icons with clean text-only `-25` and `+5` buttons, fully customizable in Settings Studio from 1 to 120 seconds, and updated keyboard arrow hotkeys to scale with configured jump deltas.

#### Phase 11 (Commit 85118d3)
- [x] **Network Connectivity Transition Listener & Offline Pre-Warming** — Priority 84% [Best practices]
  - *Implemented in*: `tts-daemon.py`, `tts_synth_worker.py`
  - *Details*: D-Bus listener on `org.freedesktop.NetworkManager.StateChanged` tracks `online`/`offline` state and pre-warms local Piper ONNX neural models into page-cache upon disconnection, routing speech directly to Piper to avoid Edge TTS network timeouts.
- [x] **Dynamic Jittered Keep-Alive Ping for Persistent Synthesis Worker** — Priority 79% [Security]
  - *Implemented in*: `tts_synth_worker.py` (`AsyncSynthServer._jittered_keepalive_loop`)
  - *Details*: Background task sends lightweight zero-payload keepalive pings every 180s–240s when idle (>150s) to keep TLS sockets warm and eliminate renegotiation latency.
- [x] **Multi-Tab Browser Audio Route Deduplication (Cross-Ducking)** — Priority 74% [Professionalism]
  - *Implemented in*: `tts_ducking.py` (`AudioDucker.cross_duck_browser_stream`)
  - *Details*: Recognizes active browser media streams (Firefox, Chrome, Brave, etc.) and cross-ducks them during speech playback so narration is never drowned out by YouTube or podcasts.
- [x] **Speed-Scaled Pitch Compensation Profile** — Priority 68% [Professionalism]
  - *Implemented in*: `tts_text_processor.py`, `tts_synth_worker.py`, `tts-settings.py`
  - *Details*: Automatically grounds voice pitch (-2Hz to -4Hz) when playback speed >1.5x to preserve natural vocal resonance and prevent shrill playback. Configurable via `speed_pitch_compensation`.
- [x] **Audio Synthesis Diagnostics & Health Report Generator** — Priority 62% [Best practices]
  - *Implemented in*: `tts_text_processor.py` (`generate_system_diagnostics`), `tts-settings.py`
  - *Details*: Added one-click "Run Diagnostics" and "Export Diagnostics (.txt)" in Settings Studio auditing daemon status, synthesis socket ping, audio server/sinks, Edge TTS/Piper/eSpeak availability, and cache metrics.
- [x] **Automated Lexicon Spelling Distance Correction (Fuzzy Phonetic Matching)** — Priority 71% [Professionalism]
  - *Implemented in*: `tts_text_processor.py` (`apply_lexicon`, `levenshtein_distance`)
  - *Details*: Added Levenshtein distance 1 matching, plural/possessive handling (`'s`, `s`), and hyphen variant matching for custom pronunciation rules.

#### Phase 10 (Commits d6daccb, c6146b5)
- [x] **Edge TTS Auth Token Refresh Failure Backoff & Mirror Switching** — Priority 71% [Security]
  - *Implemented in*: `tts_synth_worker.py`, `speak.sh`
  - *Details*: Detects HTTP 403/429 errors, calculates jittered exponential backoff, resets clock skew, and rotates User-Agents and regional mirror endpoints.
- [x] **Reorderable Button Layout & Custom Drawer Display Order** — Priority 82% [Professionalism]
  - *Implemented in*: `tts-settings.py`, `tts_hud.py`
  - *Details*: Reorderable list in Settings Studio to drag/move tools drawer buttons, with live rearrangement in Floating HUD.
- [x] **Popup Opacity & Transparency Slider with Smart Hover Boost** — Priority 78% [Professionalism]
  - *Implemented in*: `tts-settings.py`, `tts_hud.py`
  - *Details*: Adjustable HUD opacity (50%–100%) with automatic boost to 100% on mouse hover.
- [x] **Custom Button Hotkey Remapper** — Priority 74% [Best practices]
  - *Implemented in*: `tts-settings.py`, `tts_hud.py`
  - *Details*: Configurable single-letter hotkeys for HUD action triggers.
- [x] **Profile Switcher Shortcut (<kbd>Shift+P</kbd>)** — Priority 68% [Professionalism]
  - *Implemented in*: `tts_hud.py`
  - *Details*: Hotkey cycle through Minimal, Reader, Productivity, and Default player layouts.
- [x] **Audio Output Device Selector in Popup Drawer** — Priority 63% [Best practices]
  - *Implemented in*: `tts_hud.py`, `tts-settings.py`
  - *Details*: On-the-fly switching between headphones, speakers, and Bluetooth sinks via PipeWire/PulseAudio.
- [x] **Gapless Segment Audio Crossfading** — Priority 86% [Best practices]
  - *Implemented in*: `speak.sh`
  - *Details*: Configured mpv `--gapless-audio=yes --audio-stream-silence=yes` for seamless transitions.
- [x] **Battery / AC Power Awareness** — Priority 75% [Best practices]
  - *Implemented in*: `speak.sh`
  - *Details*: Throttles parallel background chunk synthesis when running on battery power.
- [x] **Desktop Notification Transport Action Buttons** — Priority 70% [Professionalism]
  - *Implemented in*: `speak.sh`
  - *Details*: Interactive Pause/Stop buttons directly inside desktop notifications.
- [x] **Automatic Text Punctuation Restorer for Raw OCR** — Priority 77% [Professionalism]
  - *Implemented in*: `tts_text_processor.py`, `tts_ocr.py`
  - *Details*: Automatically restores periods, commas, and sentence capitalization for OCR text.
- [x] **Spoken History & Reading Session Exporter** — Priority 65% [Best practices]
  - *Implemented in*: `tts_text_processor.py`, `tts-settings.py`
  - *Details*: JSONL logging of spoken passages with one-click CSV and Markdown export.
- [x] **D-Bus & Socket IPC Rate Limiting & Input Sanitization** — Priority 85% [Security]
  - *Implemented in*: `tts_synth_worker.py`
  - *Details*: 1MB message size limit and sliding-window rate limiting on UNIX sockets.
- [x] **Wayland Native Screen Selection Fallback** — Priority 80% [Best practices]
  - *Implemented in*: `tts_ocr.py`
  - *Details*: Added `slurp` + `grim` fallback for OCR on Wayland sessions.

#### Phase 9 (Current Phase)
- [x] **Streamlined More Tools Drawer & Full Mode Polish** — Priority 85% [UX Polish]
  - *Implemented in*: `tts_hud.py`, `tts-settings.py`
  - *Details*: Eliminated confusing `+` quick enqueue button, removed obsolete bookmark and sleep timer buttons, keeping only primary tools (Transcript, Subtitles, Queue, OCR, Save, Settings).
- [x] **Audio Output Device Selection in Settings Studio** — Priority 82% [Architecture]
  - *Implemented in*: `tts-settings.py`
  - *Details*: Native PipeWire `wpctl` and PulseAudio `pactl` output sink detection, dropdown selector with Refresh button, and default sink switching in Settings Studio.
- [x] **Closed Captions Overlay Auto-Dismiss & Flicker-Free Word Karaoke** — Priority 88% [UX Polish]
  - *Implemented in*: `tts_hud.py`, `tts-settings.py`
  - *Details*: Subtitle auto-dismiss on playback completion, inter-word gap pause fix preventing white flashing, user-adjustable width percentage (40%–95%, centered), and snug text-wrapping background.
- [x] **Complete Elimination of Haptic Audio Sound & Deprecation of Anki Exporter** — Priority 90% [Professionalism]
  - *Implemented in*: `tts_hud.py`, `tts-settings.py`, deleted `tts_anki.py`
  - *Details*: Stripped all audio click/tick playback, removed `tts_anki.py` and all related action buttons/hotkeys.

### Post-Implementation Suggestions

1. **HTTP Range-Request Seeking on Local Streamer (`Accept-Ranges: bytes`)** — Priority 83% (High value) [Best practices]
   - **What**: Support HTTP `Range: bytes=...` headers (`206 Partial Content`) on the localhost audio streamer when serving completed or cached segments to `mpv`.
   - **Why**: Lets `mpv` perform sub-millisecond byte-accurate seeks inside cached HTTP-streamed tracks without needing to reload the local MP3 file first.
   - **How**: Parse the `Range` header in `AsyncSynthServer._handle_http_stream()` (`tts_synth_worker.py`) for completed/cached files and reply with `206 Partial Content` + `Content-Range`.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: `mpv` already seeks smoothly once segments commit to local disk (`seg_XXX.mp3`), and chunk 0 is short (~3–5s); full HTTP range support is a clean next optimization.

2. **GNOME, KDE Plasma & Hyprland Native Shortcut Installer Support** — Priority 79% (High value) [Professionalism]
   - **What**: Extend `setup-tts-shortcuts.sh` beyond Cinnamon to auto-register `Super+S`, `Shift+Super+S`, `Super+H`, and `Shift+Super+D` on GNOME (`gsettings org.gnome.settings-daemon.plugins.media-keys`), KDE (`kwriteconfig6`), and print ready-to-paste `bind` lines for Hyprland/Sway.
   - **Why**: Makes the new global Edge-Peek (`Super+H`) and Quick Dodge (`Shift+Super+D`) workflow work out of the box across every major Linux desktop environment.
   - **How**: Detect `$XDG_CURRENT_DESKTOP` in `setup-tts-shortcuts.sh` and dispatch to Cinnamon, GNOME, KDE, or Wayland compositor snippet output.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Current host uses Cinnamon (`org.cinnamon.desktop.keybindings`); cross-DE installer branches should be tested on each target desktop before enabling automatically.

3. **Machine-Readable Health Output (`speak.sh --doctor --json`) for Panel Applets** — Priority 74% (High value) [Best practices]
   - **What**: Add a `--json` flag to `speak.sh --doctor` so Cinnamon desklets, Waybar, Polybar, or monitoring scripts can read structured health status without parsing text.
   - **Why**: Enables status bars and applets to show a subtle warning dot immediately if the daemon stops, a socket breaks, or audio output goes missing.
   - **How**: Pass `--json` in `tts_text_processor.py` main() to emit `json.dumps(run_doctor_audit(...), indent=2)`.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Human-readable report already covers interactive CLI troubleshooting; JSON output can be added when integrating with panel widgets.

4. **Subtle Engine Fallback Indicator When Switching Online Edge TTS → Offline Piper/eSpeak** — Priority 72% (High value) [Professionalism]
   - **What**: Show a compact non-intrusive tooltip/badge indicator (e.g. `Offline: Piper` or `Fallback: eSpeak`) on the HUD when a segment falls back from Microsoft Edge neural voices to a local offline engine.
   - **Why**: Gives instant clarity about why the voice timbre changed during an internet hiccup, instead of leaving the user wondering if settings changed.
   - **How**: Write the winning engine name (`edge-tts` / `piper` / `espeak`) into `seg_XXX.engine` in `tts_synth_worker.py` and surface it in `FloatingPlayerWindow`'s speed pill & scrubber tooltips.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Awaiting user preference on whether fallback status should appear only in tooltips or also as a tiny HUD icon.

5. **Periodic Stream Token Rotation in `AsyncSynthServer`** — Priority 68% (Nice to have) [Security]
   - **What**: Automatically rotate the 128-bit `stream_info.json` bearer token every 24 hours (or on daemon wake from suspend) with a short dual-token grace window for in-flight playback.
   - **Why**: Limits the lifetime of the local loopback bearer token on long-running multi-week desktop sessions.
   - **How**: Track `_prev_stream_token` + rotation timestamp inside `AsyncSynthServer._jittered_keepalive_loop()` and atomically rewrite `$RUNTIME_DIR/stream_info.json` (`0600`).
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: The token is already confined to `127.0.0.1` inside a `0700` user-only runtime directory with `0600` file permissions; daily rotation is defense-in-depth polish.

6. **Ambient Elevation Shadow, Circular Hero Play Button & Animated Loading Spinner** — Priority 83% (High value) [Professionalism]
   - **What**: Add a soft drop shadow + subtle top specular border to `#playerDeck`, style `btn_play_pause` as a crisp circular pill with `:pressed` tactile feedback, and animate the `loader-2` icon smoothly during loading/buffering.
   - **Why**: Gives the floating player clear visual separation over dark IDEs/terminals and makes loading vs playing unmistakably clear at a glance.
   - **How**: Attach `QGraphicsDropShadowEffect` to `self.deck`, round `transportHeroBtn` to `32×32 (radius 16px)`, and drive `self._spin_angle` in a lightweight 60ms timer only while `is_loading` or `is_buffering` is True.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Awaiting user prioritization after the duration/countdown enhancements.

7. **Auto-Avoid Cursor on `Super+S` Trigger (Smart Corner Nudge)** — Priority 81% (High value) [Best practices]
   - **What**: When new speech starts, check `QCursor.pos()` and automatically flip the floating HUD to the opposite corner if it would appear within 40px of where you just highlighted text.
   - **Why**: Ensures the popup never spawns directly on top of the paragraph you are actively reading or selecting.
   - **How**: In `FloatingPlayerWindow._update_from_state_internal()`, on new `session_id`, inspect `self.frameGeometry().adjusted(-40, -40, 40, 40).contains(QCursor.pos())` and call `dodge_to_opposite_corner()` when enabled.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Manual Quick Dodge (`Shift+D` / middle-click) and Edge-Peek (`Super+H`) already handle repositioning on demand; auto-nudge should be opt-in so fixed-corner users aren't surprised.

8. **Persist Remaining-Time vs Total-Time Display Preference** — Priority 79% (High value) [Professionalism]
   - **What**: Remember whether the user clicked `lbl_duration` into remaining-countdown mode (`-0:45`) or total-duration mode (`2:00 (1:00)`) across daemon restarts.
   - **Why**: Users who prefer seeing a live remaining countdown won't have to click `lbl_duration` again after rebooting or restarting the daemon.
   - **How**: Add `hud_show_remaining_time` (`yes`/`no`, default `no`) to `TTSSettingsStore` and persist it in `_on_duration_clicked()`.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Keeping the toggle session-local first avoids extra settings schema keys until the user confirms they want it sticky.

9. **Per-Item Estimated Duration Pill Inside Each Queue Row** — Priority 74% (High value) [Professionalism]
   - **What**: Display a compact right-aligned estimated duration label (e.g. `~1:40 (0:50)`) inside each individual item row in `QueueManagerWindow`, matching the header total.
   - **Why**: Helps you decide which queued article to listen to next when you only have a few minutes available.
   - **How**: In `QueueManagerWindow._rebuild_list()`, compute `max(1.2, len(text) / 14.5)` per item and render a muted duration badge beside the item title.
   - **Status**: ⏳ Unimplemented
   - **Reason Deferred**: Header queue runtime summary covers overall listening time first while keeping each 368px queue row uncluttered.

10. **Optional Speed-Adjusted Elapsed Time Mode (`0:15 / 1:00 @ 2x`)** — Priority 70% (High value) [Professionalism]
    - **What**: Optionally scale `lbl_current` (elapsed time) by playback speed as well when in remaining/speed-focused view, so both left and right timestamps reflect real wall-clock minutes spent and remaining.
    - **Why**: Some podcast and audiobook listeners prefer seeing how much real clock time they have spent listening rather than raw audio-track position.
    - **How**: Add a right-click option on `lbl_current` toggling wall-clock elapsed (`cur / spd`) vs track position (`cur`).
    - **Status**: ⏳ Unimplemented
    - **Reason Deferred**: Keeping `lbl_current` as exact track position ensures scrubber timestamps always match transcript/subtitle audio offsets by default.
