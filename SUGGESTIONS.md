1	# Suggestions Ledger — Speak a Loud Universal
2	
3	This document tracks **only unimplemented / deferred Post-Implementation Suggestions**. Completed items are deleted from this file upon implementation; completed history lives in [CHANGELOG.md](CHANGELOG.md) and git commits.
4	
5	---
6	
7	### Post-Implementation Suggestions
8	
9	1. **Automatic Audio Silence Trimming & Padding Normalization** — Priority 83% (High value) [Professionalism]
10	   - **What**: Automatically trim dead digital silence (>150ms) from the start and end of generated audio segments and enforce uniform inter-segment padding.
11	   - **Why**: Some Microsoft Edge neural voices and Piper ONNX models output variable leading/trailing digital silence (sometimes up to 400ms), which creates uneven pauses between sentences and interrupts natural reading rhythm.
12	   - **How**: Configure mpv's `--af=silenceremove=start_periods=1:start_duration=0.05:start_threshold=-50dB:detection=peak` or add frame-level silence detection in `tts_synth_worker.py` before caching.
13	   - **Status**: ⏳ Unimplemented
14	   - **Reason Deferred**: Awaiting user prioritization; existing mpv gapless crossfading (`--gapless-audio=yes --audio-stream-silence=yes`) sufficiently softens inter-segment jumps for now without incurring additional DSP latency on CPU.
15
16	2. **Zero-Privilege Sandboxed Piper Execution (`bwrap --unshare-all`)** — Priority 80% (High value) [Security]
17	   - **What**: Run the offline neural Piper binary and ONNX runtime inside an unprivileged Linux namespace with no network access, a read-only root, and a private temporary filesystem.
18	   - **Why**: Untrusted third-party voice models or ONNX files downloaded from public repositories could harbor exploits or attempt network access; sandboxing isolates model execution completely from user files in `$HOME`.
19	   - **How**: In `synthesize_piper()` (`tts_synth_worker.py`), detect if `bwrap` is installed on the host and prefix the execution command with `bwrap --ro-bind / / --tmpfs /tmp --unshare-all --unshare-net --piper-args...`.
20	   - **Status**: ⏳ Unimplemented
21	   - **Reason Deferred**: Pending explicit user confirmation and host verification, as Bubblewrap (`bwrap`) must be present on the host distribution, and local Piper models are currently sourced from verified official Hugging Face repositories.
22
23	3. **PipeWire Direct Native Node Driver (`pw-cat` / ALSA Zero-Copy)** — Priority 76% (High value) [Best practices]
24	   - **What**: Add a low-latency fallback direct streaming mode using `pw-cat -p` when `mpv` is not installed or when seeking ultra-low memory overhead (<5MB RAM).
25	   - **Why**: `mpv` carries video decoding libraries and OpenGL runtime overhead; for minimal desktop environments, remote SSH sessions, or resource-constrained devices, direct PipeWire streaming eliminates process overhead.
26	   - **How**: Add a `--driver pipewire` flag in `speak.sh` that detects PipeWire via `pw-cat` and streams raw decoded PCM or MP3 directly to `pw-cat -p --media-type=Audio --media-role=Speech`.
27	   - **Status**: ⏳ Unimplemented
28	   - **Reason Deferred**: mpv is currently bundled locally in `bin/mpv` and serves as the universal cross-desktop playback driver with comprehensive seeking and timeline socket support.
29
30	4. **Dynamic Speech Rate Adaptation for Technical Code Identifiers** — Priority 72% (High value) [Professionalism]
31	   - **What**: Automatically slow speech rate down by 15% when reading `snake_case`, `camelCase`, or long hexadecimal hash tokens.
32	   - **Why**: When listening to technical changelogs, stack traces, or code documentation at 1.5x+ speeds, complex multi-part variable names blend together and become illegible to human ears.
33	   - **How**: In `clean_and_filter_text()` (`tts_text_processor.py`), use regex patterns for `[a-z]+[A-Z][a-zA-Z]*` and `[a-z0-9]+_[a-z0-9_]+` and wrap them in `<prosody rate="-15%">...</prosody>` SSML tags before synthesis.
34	   - **Status**: ⏳ Unimplemented
35	   - **Reason Deferred**: Needs fine-tuning on diverse languages (e.g. German compound nouns can trigger false camelCase detections if uppercase letters follow mixed casing) and user feedback on preferred pacing.
36
37	5. **Local SQLite Semantic Sentence Search for Spoken History** — Priority 67% (Nice to have) [Best practices]
38	   - **What**: Index spoken history in a lightweight SQLite database (`history.db`) with FTS5 full-text search instead of relying solely on line-delimited `history.jsonl`.
39	   - **Why**: Searching through tens of thousands of spoken sentences across months of reading in JSONL or Markdown gets slow; SQLite FTS5 provides instantaneous full-text querying directly within the Settings Studio Analytics tab.
40	   - **How**: Initialize `~/.local/share/speak-aloud/history.db` with an FTS5 virtual table in `tts_text_processor.py`, write records in tandem with `record_spoken_history()`, and add a search filter field in `_build_analytics_tab()`.
41	   - **Status**: ⏳ Unimplemented
42	   - **Reason Deferred**: Current JSONL logging with Markdown and CSV export works cleanly for standard workloads; SQLite indexing adds minor disk write overhead that should be opted into.
43
44	6. **Automatic Clipboard Auto-Speak Mode with Modifier Lockout** — Priority 61% (Nice to have) [Professionalism]
45	   - **What**: An optional "Listen-as-you-copy" background monitor that automatically speaks newly selected clipboard text only when a specific lock key (e.g. <kbd>Scroll Lock</kbd> or <kbd>CapsLock</kbd>) is enabled.
46	   - **Why**: Eliminates having to press <kbd>Super+S</kbd> repeatedly when skimming research papers, documentation sites, or dictionaries.
47	   - **How**: Connect `QClipboard.dataChanged` inside `tts-daemon.py` with an internal state check verifying that the configured toggle is enabled and active X11/Wayland keyboard lock mask is present.
48	   - **Status**: ⏳ Unimplemented
49	   - **Reason Deferred**: Potential for accidental speech triggers if the user forgets the lock key is active; explicit keyboard shortcut (<kbd>Super+S</kbd>) provides strict, deliberate control.
50
51	7. **Predictive Lookahead Chunk Prefetching on Document Scroll** — Priority 75% (High value) [Best practices]
52	   - **What**: Detect active window scroll down events via X11/Wayland input listeners while TTS is playing the current selection, and proactively prefetch/synthesize the next visible paragraphs into cache before the user even selects them.
53	   - **Why**: For long-form reading, prefetching means that when you select the next section of an article or chapter, time-to-first-sound is exactly 0ms (instant cache hit).
54	   - **How**: In `tts-daemon.py`, add an optional scroll-delta watcher that queries the active window's next text buffer via `xdotool` or accessibility APIs and warms `cache_path`.
55	   - **Status**: ⏳ Unimplemented
56	   - **Reason Deferred**: Awaiting user request and testing; requires careful bounds checking so background CPU/network isn't wasted prefetching text the user might not read.
57
58	8. **Dynamic Chunk Size Auto-Tuning Based on Network Latency RTT** — Priority 64% (Nice to have) [Professionalism]
59	   - **What**: Dynamically shrink `first_chunk_max` from 140 to 80 characters when connection RTT to Edge TTS exceeds 120ms, and expand it when on high-speed gigabit fiber.
60	   - **Why**: On cellular hotspots or high-latency Wi-Fi, synthesizing 140 chars takes 500ms+, but 80 chars starts in <200ms; adaptive chunk sizing ensures instantaneous audio start on any connection speed.
61	   - **How**: Measure the socket ping/handshake latency in `tts_synth_worker.py` and set a dynamic `first_chunk_max` variable in `$RUNTIME_DIR/adaptive_chunk_size`.
62	   - **Status**: ⏳ Unimplemented
63	   - **Reason Deferred**: The current default of 140 characters already starts in <0.3s on normal broadband; adaptive sizing adds network ping probing overhead that can be added in a future tuning release.
64
65	9. **LED Pulse / Breathing Animation During Synthesis** — Priority 82% (High value) [Professionalism]
66	    - **What**: Add a gentle pulsing / breathing CSS animation to the Amber status LED while neural speech chunks are synthesizing.
67	    - **Why**: Visual heartbeat lets you know immediately that background synthesis is actively progressing and the network connection hasn't stalled.
68	    - **How**: In `tts_hud.py`, use a `QVariantAnimation` or alternating opacity timer (`0.4` to `1.0`) on `self.status_led` when `data['is_loading']` is true.
69	   - **Status**: ⏳ Unimplemented
70	   - **Reason Deferred**: Awaiting user prioritization; static Amber LED already clearly indicates synthesizing state without extra timer overhead.
71
72	10. **Smooth Fade-In/Fade-Out Window Opacity Transitions (`QPropertyAnimation`)** — Priority 78% (High value) [Professionalism]
73	    - **What**: Smoothly animate the window opacity transition between active (95%) and idle (15%) over 350ms with an ease-in-out easing curve instead of instantaneous steps.
74	    - **Why**: Eliminates jarring sudden opacity jumps when your mouse enters or leaves the window bounds.
75	    - **How**: Use `QPropertyAnimation(self, b"windowOpacity")` with `QEasingCurve.Type.InOutQuad` in `enterEvent` and `leaveEvent` inside `FloatingPlayerWindow`.
76	   - **Status**: ⏳ Unimplemented
77	   - **Reason Deferred**: Instant opacity change provides zero latency response on hover; smooth animation can be added if animated transitions are desired.
78
79	11. **Click-to-Toggle Status LED Mute/State Menu** — Priority 74% (High value) [Best practices]
80	    - **What**: Allow clicking the status LED to immediately open a compact status sheet showing active engine, latency, remaining queue, and cache hit status.
81	    - **Why**: Gives instant hardware-style diagnostics without opening the full Settings Studio dialog.
82	    - **How**: Subclass `QLabel` or install an event filter on `self.status_led` to catch `mousePressEvent` and present a mini status popup.
83	   - **Status**: ⏳ Unimplemented
84	   - **Reason Deferred**: Tooltip currently provides immediate text status on hover; click interaction can be added if deeper telemetry is needed directly in HUD.
85
86	12. **Scroll-Wheel Scrubbing on Jump Buttons for Fast Variable Seeking** — Priority 69% (Nice to have) [Professionalism]
87	    - **What**: Allow scrolling the mouse wheel while hovering over the `-25` or `+5` buttons to jump in multi-second increments without multiple clicks.
88	    - **Why**: Lets you quickly scrub through long chapters or audiobooks in rapid burst skips without moving the mouse to the slider.
89	    - **How**: Implement `wheelEvent` on `self.btn_back` and `self.btn_fwd` to trigger `self.controller.jump_backward(delta * count)`.
90	   - **Status**: ⏳ Unimplemented
91	   - **Reason Deferred**: Timeline scrubber slider already provides continuous analog seeking across the entire speech duration.
92
93	13. **Configurable LED Position (Left vs Right of Speed Pill)** — Priority 60% (Nice to have) [Professionalism]
94	    - **What**: Add a toggle in the Popup Buttons tab to place the LED to the left of the speed pill, between speed and mode badge, or docked on the far right.
95	    - **Why**: Accommodates user aesthetic preferences for left-to-right scanning habits.
96	    - **How**: Store `hud_led_position` in `TTSSettingsStore` and adjust `header_row.insertWidget()` index accordingly.
97	   - **Status**: ⏳ Unimplemented
98	   - **Reason Deferred**: User explicitly designated the standard layout: directly after the Speed Pill and before the Header Text / Mode Badge.
99
100	14. **D-Bus Idle Inhibit / Screensaver Lockout During Long Audio Playback** — Priority 77% (High value) [Best practices]
101	    - **What**: Acquire an idle inhibitor cookie via `org.freedesktop.ScreenSaver` or `org.freedesktop.PowerManagement.Inhibit` while playing audio longer than 5 minutes.
102	    - **Why**: Prevents the screen from turning off or going to sleep in the middle of listening to an audiobook or lengthy article while taking notes.
103	    - **How**: In `tts-daemon.py`, call `Inhibit("Speak a Loud", "Playing long audio passage")` when `daemon_state == 'PLAYING'`, and release the cookie on pause/stop.
104	   - **Status**: ⏳ Unimplemented
105	   - **Reason Deferred**: Users reading along often interact with the mouse/keyboard anyway, and modern desktop power managers (Cinnamon/GNOME) honor PipeWire audio stream activity when configured.
106
107	15. **Double-Click Header to Pin / Lock Window Full Opacity** — Priority 73% (High value) [Professionalism]
108	    - **What**: Allow double-clicking the player header or mode badge to temporarily toggle "Lock Opacity", preventing the HUD from fading to idle transparency until toggled off.
109	    - **Why**: Useful when actively referencing playback controls or queue count while working alongside another application without mouse hovering.
110	    - **How**: Add `mouseDoubleClickEvent` in `FloatingPlayerWindow` toggling `self._opacity_locked: bool` and reflecting the state with a tiny lock glyph on the mode badge.
111	   - **Status**: ⏳ Unimplemented
112	   - **Reason Deferred**: Mouse hover already provides instant 100% opacity without requiring extra state management or visual indicator clutter.
113
114	16. **Transient Audio Underrun Auto-Padding Injector** — Priority 68% (Nice to have) [Best practices]
115	    - **What**: Detect when mpv reports a buffer underrun event (`playback-restart` or starvation) between segments and inject a microscopic 10ms comfort noise slice.
116	    - **Why**: Prevents subtle hardware DAC pop or click artifacts on older USB audio interfaces when switching between segment files under heavy CPU load.
117	    - **How**: Listen to mpv IPC property change events on `core-idle` and insert a tiny 10ms high-frequency dither buffer if latency spikes between files.
118	   - **Status**: ⏳ Unimplemented
119	   - **Reason Deferred**: mpv `--audio-stream-silence=yes` and `--audio-buffer=0.25` already keep audio pipelines active and eliminate popping on 99% of modern hardware.
120
121	17. **Mathematical LaTeX Equation-to-Speech Converter** — Priority 85% (High value) [Professionalism]
122	    - **What**: Convert inline and block LaTeX math equations (`$E=mc^2$`, `\frac{a}{b}`) into natural conversational English (e.g. "E equals m c squared", "fraction a over b").
123	    - **Why**: Academic papers and technical documentation often include raw LaTeX syntax which neural TTS reads as awkward disjointed slashes and curly braces.
124	    - **How**: In `clean_and_filter_text()`, identify LaTeX math delimiters (`$...$`, `$$...$$`) and pass them through a lightweight rule-based converter mapping math symbols to English words.
125	   - **Status**: ⏳ Unimplemented
126	   - **Reason Deferred**: Awaiting user prioritization; simple symbols (`x`, `+`, `-`, `approx`, etc.) are already handled by `replace_symbols`.
127
128	18. **Zero-SSML Strict Grammar Validator in Worker Pipeline** — Priority 85% (High value) [Best practices]
129	    - **What**: Add an assertive pre-synthesis assertion in `synthesize_segment_async` that validates zero unescaped `<` or `>` characters remain in the payload before calling `edge_tts`.
129	    - **Why**: Guarantees that future feature additions or third-party web scrapers can never accidentally inject markup that could be read aloud by neural voices.
130	    - **How**: Check `assert not re.search(r'<[^>]+>', clean_text)` and log a warning while stripping if any stray angle brackets are detected.
131	   - **Status**: ⏳ Unimplemented
132	   - **Reason Deferred**: Current regex cleaning in `tts_synth_worker.py` already cleanses all tags cleanly before calling Communicate; a dedicated AST grammar validator is an added defensive layer.
133
134	19. **Acronym Pronunciation Expander with Language-Aware Phonetics** — Priority 74% (High value) [Professionalism]
135	    - **What**: Automatically detect capitalized acronyms (like `BayHIG`, `GVBl`, `BGB`, `NASA`, `API`) and insert intra-letter spaces or phonetic aliases if the engine tends to mispronounce them.
136	    - **Why**: In legal and technical documents (e.g. Bavarian statutes), acronyms like `GVBl.` or `BayRS` can sound slurred; spaced letters (e.g. `G V Bl`) force crystal-clear acronym pronunciation.
137	    - **How**: In `tts_text_processor.py`, add an acronym heuristic in `apply_lexicon` checking uppercase letter sequences and mapping known legal/tech acronyms.
138	   - **Status**: ⏳ Unimplemented
139	   - **Reason Deferred**: User-configurable Custom Lexicon in Settings Studio already allows custom alias definitions for any specific acronym.
140
141	20. **Multi-Size PNG Icons for All Taskbar Contexts** — Priority 75% [Professionalism]
142    - **What**: Generate `speak-aloud.png` at 16×16, 32×32, 48×64, 128×128 and 256×256 px and install each size into its matching hicolor apps directory. **(Completed in this turn — item 9 from user requests)**
143    - **Why**: Taskbars, alt-tab switchers, file managers and menus each request different icon sizes; a single 48×48 PNG can look blurred or fall back to a generic icon on some surfaces.
144    - **How**: Use `tools/icon_png.py` to render from `assets/speak-aloud.svg` and `install.sh` to copy all sizes + refresh icon cache. (Deleted from ledger as implemented)
145    - **Status**: ✅ Completed — deleted from ledger
146
147	21. **Offscreen Test: Exactly One Brand Suffix in Window Titles** — Priority 78% [Best practices]
213    - **What**: Add a pytest that runs under `QT_QPA_PLATFORM=offscreen`, shows the Settings Studio window, and asserts its title contains exactly one `— Speak a Loud` suffix (no duplication like `X — Speak a Loud — Speak a Loud`). **(Completed in this turn — item 10 from user requests)**
214    - **Why**: The user's complaint was exactly about duplicated/wrong names in window lists; locking this behavior in a test prevents accidental reintroduction when titles or the display name change.
215    - **How**: Use `QTest.qWait` in offscreen mode, read `window.windowTitle()`, and assert `title.count('— Speak a Loud') == 1` for the settings and HUD windows. (Deleted from ledger as implemented)
216    - **Status**: ✅ Completed — deleted from ledger
217
218	22. **Refresh Icon Cache After Install** — Priority 62% [Best practices]
219    - **What**: Call `gtk-update-icon-cache -q -t "$HOME/.local/share/icons/hicolor"` at the end of `install.sh` step 5 when the tool is available. **(Completed in this turn — item 11 from user requests)**
220    - **Why**: Cinnamon/GNOME/KDE cache icon lookups, so a freshly installed PNG can appear as a missing icon until the cache is rebuilt or the session restarts.
221    - **How**: Add `command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -t "$HOME/.local/share/icons/hicolor" || true` after the icon copies. (Deleted from ledger as implemented)
222    - **Status**: ✅ Completed — deleted from ledger
223
224	23. **Fail Loudly When the Brand Icon Can't Be Loaded** — Priority 60% [Professionalism]
230    - **What**: Log a one-time warning if `QIcon.fromTheme('speak-aloud')` and both local SVG/PNG fallbacks all resolve to null icons. **(Completed in this turn — item 12 from user requests)**
231    - **Why**: Right now a missing icon silently degrades to Qt's generic application icon, making a misinstall hard to diagnose.
232    - **How**: In the icon-loading blocks of `tts-daemon.py` and `tts-settings.py`, add a `logging.warning('Speak a Loud icon not found (theme/svg/png)')` after the fallbacks are exhausted. (Deleted from ledger as implemented)
233    - **Status**: ✅ Completed — deleted from ledger
234
235	24. **CI Guard: Fail Install if Any `.desktop` Uses `Exec=bash`** — Priority 82% [Professionalism]
235    - **What**: Add a check in `install.sh` (and/or the test suite) that aborts with a clear message if any generated `.desktop` template starts with `Exec=bash` instead of the real launcher. **(Completed in this turn — item 8 from user requests)**
236    - **Why**: The original process-identity regression came from `Exec=bash …/tts-settings.sh` making every bash process wear the Speak a Loud icon/name; an automated guard stops that bug class coming back when new shortcuts or launchers are added.
237    - **How**: Append a block to `install.sh` step 5 that greps the generated `speak-aloud.desktop` for `^Exec=bash` and exits non-zero with an explanatory message; also run `desktop-file-validate "$DESKTOP_FILE"` when available. (Deleted from ledger as implemented)
238    - **Status**: ✅ Completed — deleted from ledger
239
240	1. **Subtitle Position Persistence Across Sessions** — Priority 90% (Critical) [Usability]
241	   - **What**: Save the exact anchor position (, ) and expanded width () of cinema subtitles when the user locks them, restoring them automatically at daemon start.
242	   - **Why**: Users spend significant time manually positioning and sizing subtitles on multi-monitor setups; non-persistent lock defeats part of its purpose.
243	   - **How**: Store these values in  on Lock event and reload them during  in .
244	   - **Status**: ⏳ Unimplemented
245	   - **Reason Deferred**: Requires  signaling between HUD and Settings Studio; scheduled for next Settings refactor.
246
247	2. **Volume Ceiling Setting (MaxIMUM Output Cap)** — Priority 80% (High value) [Safety]
248	   - **What**: Add a  slider (50%–300%) in Audio & System settings to limit accidental extreme volumes from overdriven audio files.
249	   - **Why**: Protects hearing against unexpectedly loud content when switching between low-volume system audio and speak-aloud's elevation adjustments.
250	   - **How**: Wire  to 's  and  parameters, clamping the final value before passing to mpv/SynthWorker.
251	   - **Status**: ⏳ Unimplemented
252	   - **Reason Deferred**: Requires coordinated unit tests for volume linearization across mpv (--softvol), PulseAudio (--volume), and onnx-runtime; lower urgency than packet loss corrections.
253
254	3. **Simplify Transcript/Playlist/History Panel** — Priority 75% (Medium value) [UX]
255	   - **What**: Replace the unified docked panel's "Playlist" section with a dedicated "Next Queue" view, and promote "History" to a searchable archive with skip/replay buttons. Add a user preference to show/hide sections.
256	   - **Why**: "Playlist" and "Queue" connotations confuse users; History is underused due to lack of direct access controls.
257	   - **How**: Add combo-box to toggle between simplified/compact modes, redesign  scripts for dedicated views, and evaluate merging History with the Search sidebar.
258	   - **Status**: ⏳ Unimplemented
259	   - **Reason Deferred**: Awaiting user experience feedback from v0.8.5 Lumina-Docked HUD cohort; depends on v0.9 project cycle.
260
261	4. **Daily Audio Cache Sweep Scheduler** — Priority 75% (Medium value) [Maintenance]
262	   - **What**: Add a lightweight daily background thread in  that runs  at midnight or after each synthesis completion, respecting .
263	   - **Why**: Ensures the cache cap is enforced even if the user never manually triggers pruning, preventing silent overflow in long-running sessions.
264	   - **How**: Use  or  with daemon uptime tracking to trigger sweeps daily or after significant cache growth (>10% over cap).
265	   - **Status**: ⏳ Unimplemented
266	   - **Reason Deferred**: Initial cache cap landed first; automatic sweep adds robustness for power users who never touch the slider.
267
268	5. **Visual Guide for Subtitle Modes** — Priority 75% (Medium value) [Professionalism]
269	   - **What**: Add inline tooltips and a 3-panel live preview mockup in the Settings Studio Subtitles page, showing "once selected", "as long as turned on", and "only for selected text" behaviors.
267	   - **Why**: Users often misunderstand the modes; visual clarity reduces support questions.
268	   - **How**: Render a small static mockup in  and connect it to the combobox selection.
269	   - **Status**: ⏳ Unimplemented
270	   - **Reason Deferred**: Modes functional; visual affordances to be added when the Settings Studio revs for the next NVIDIA/AMD driver config.
271
272	6. **CI Verification that Process Identity Matches /proc/self/comm** — Priority 78% (High value) [Best practices]
273	   - **What**: Add a pytest test that spawns the tts-daemon and verifies `ps` output shows `tts-daemon` rather than `python3`.
274	   - **Why**: Prevents regressions if `/proc/self/comm` writes are accidentally removed or if the daemon runs in a context where comm cannot be modified.
275	   - **How**: Write a test in `tests/` that starts the daemon via `subprocess.Popen`, waits briefly, then asserts `subprocess.run(["ps", "-o", "comm", "-p", str(proc.pid)], capture_output=True).stdout` contains `tts-daemon`.
276	   - **Status**: ⏳ Unimplemented
277	   - **Reason Deferred**: Identity feature just landed; test scaffolding can be added once the CI matrix is stable.
278
279	
280	
280	74. **Comprehensive Test Coverage for New Features** — Priority 90% (Critical) [Best practices]
281	   - **What**: Add dedicated pytest unit tests for the three new user-requested features: (a) `cache_max_mb` auto-pruning LRU behavior with `st_mtime` sorting, (b) all three subtitle persistence modes ("once selected", "as long as turned on", "only for selected text") in `_sync_subtitles_overlay()`, and (c) floating window `_shrink_to_orb()` / `_expand_from_orb()` idle state transitions.
282	   - **Why**: Ensures the 100/100 test suite remains green as UI/CLI config logic evolves; prevents regressions when cache limits or persistence modes are adjusted by power users.
283	   - **How**: Expand `tests/test_tts_suite.py` with parameterized tests exercising `prune_audio_cache(max_size_mb=X)` edge cases (empty cache, exactly-at-threshold, well-over threshold), persistence mode branching in subtitle visibility logic, and idle-orb timing verification under mocked daemon states.
284	   - **Status**: ⏳ Unimplemented
285	   - **Reason Deferred**: Core features shipped first; test scaffolding can be added in the next test-passing cycle.
286
287	75. **Visual Guide & Tooltips for Subtitle Persistence Modes in Settings Studio** — Priority 75% (High value) [Professionalism]
288	   - **What**: Add inline tooltips and a brief visual legend in the Settings Studio "Subtitles (CC)" page explaining the three persistence modes: "once selected" (⏳ clears on next daemon start), "as long as turned on" (📋 persists across sessions), "only for selected text" (📍 per-selection only). Include a tiny mockup showing each mode's behavior on the live preview canvas.
289	   - **Why**: Users often confuse the three modes at a glance; visual clarity reduces support questions and helps users choose the mode matching their workflow.
290	   - **How**: Add `QToolTip` on `self.cmb_subtitles_persistence` and render a 3-panel mockup in `SubtitleLivePreview` showing sample text appearing/disappearing under each mode. Connect the preview to the current settings value.
291	   - **Status**: ⏳ Unimplemented
292	   - **Reason Deferred**: Modes functional via `subtitles_persistence` config key; visual affordances can be added when the Settings Studio revs for the next release.
293
294	76. **Daily LRU Cache Sweep Scheduler in `tts-daemon.py`** — Priority 70% (Medium value) [Best practices]
295	   - **What**: Add a lightweight daily background thread in `tts-daemon.py` that sweeps `~/.cache/speak-aloud/audio`, computes total size, and removes the oldest `.mp3` files (sorted by `st_mtime`) until total size falls below `cache_max_mb`. Run via `QTimer.singleShot` at midnight or after each synthesis completion.
296	   - **Why**: The user-configurable cap is a great start, but an automatic sweep ensures the cap is never silently exceeded if the user never opens Settings Studio to adjust it.
297	   - **How**: Add `self._cache_sweep_timer = QTimer()` single-shot to next midnight, connecting to a `_sweep_audio_cache()` method that uses `os.stat()` on cache files, sorts by `st_mtime`, and `os.remove()` oldest until `sum(st_size) < cache_max_mb * 1024 * 1024`. Reset timer daily.
298	   - **Status**: ⏳ Unimplemented
299	   - **Reason Deferred**: User-adjustable cap landed first; automatic daily sweep adds robustness for users who never touch the slider.
300
301	1. **Volume Ceiling Setting (MaxIMUM Output Cap)** — Priority 80% (High value) [Safety]
302    - **What**: Add a  slider (50%–300%) in Audio & System settings to limit accidental extreme volumes from overdriven audio files.
303    - **Why**: Protects hearing against unexpectedly loud content when switching between low-volume system audio and speak-aloud's elevation adjustments.
304    - **How**: Wire  to 's  and  parameters, clamping the final value before passing to mpv/SynthWorker.
305    - **Status**: ⏳ Unimplemented
306    - **Reason Deferred**: Requires coordinated unit tests for volume linearization across mpv (--softvol), PulseAudio (--volume), and onnx-runtime; lower urgency than packet loss corrections.
307
308	2. **Simplify Transcript/Playlist/History Panel** — Priority 75% (Medium value) [UX]
309    - **What**: Replace the unified docked panel's "Playlist" section with a dedicated "Next Queue" view, and promote "History" to a searchable archive with skip/replay buttons. Add a user preference to show/hide sections.
310    - **Why**: "Playlist" and "Queue" connotations confuse users; History is underused due to lack of direct access controls.
311    - **How**: Add combo-box to toggle between simplified/compact modes, redesign  scripts for dedicated views, and evaluate merging History with the Search sidebar.
312    - **Status**: ⏳ Unimplemented
313    - **Reason Deferred**: Awaiting user experience feedback from v0.8.5 Lumina-Docked HUD cohort; depends on v0.9 project cycle.
314
315	3. **Daily Audio Cache Sweep Scheduler** — Priority 75% (Medium value) [Maintenance]
316    - **What**: Add a lightweight daily background thread in  that runs  at midnight or after each synthesis completion, respecting .
317    - **Why**: Ensures the cache cap is enforced even if the user never manually triggers pruning, preventing silent overflow in long-running sessions.
318    - **How**: Use  or  with daemon uptime tracking to trigger sweeps daily or after significant cache growth (>10% over cap).
319    - **Status**: ⏳ Unimplemented
320    - **Reason Deferred**: Initial cache cap landed first; automatic sweep adds robustness for power users who never touch the slider.
321
322	4. **Visual Guide for Subtitle Modes** — Priority 75% (Medium value) [Professionalism]
323    - **What**: Add inline tooltips and a 3-panel live preview mockup in the Settings Studio Subtitles page, showing "once selected", "as long as turned on", and "only for selected text" behaviors.
324    - **Why**: Users often misunderstand the modes; visual clarity reduces support questions.
325    - **How**: Render a small static mockup in  and connect it to the combobox selection.
326    - **Status**: ⏳ Unimplemented
327    - **Reason Deferred**: Modes functional; visual affordances to be added when the Settings Studio revs for the next NVIDIA/AMD driver config.
328
329	5. **CI Guard: Fail Install if Any `.desktop` Uses `Exec=bash`** — Priority 82% [Professionalism]
330    - **What**: Add a check in `install.sh` (and/or the test suite) that aborts with a clear message if any generated `.desktop` template starts with `Exec=bash` instead of the real launcher.
331    - **Why**: The original process-identity regression came from `Exec=bash …/tts-settings.sh` making every bash process wear the Speak a Loud icon/name; an automated guard stops that bug class coming back when new shortcuts or launchers are added.
332    - **How**: Append a block to `install.sh` step 5 that greps the generated `speak-aloud.desktop` for `^Exec=bash` and exits non-zero with an explanatory message; also run `desktop-file-validate "$DESKTOP_FILE"` when available.
333    - **Status**: ⏳ Unimplemented
334    - **Reason Deferred**: One-off manual verification was done for this fix; a permanent guard belongs in the next CI/install hardening pass.
335
336