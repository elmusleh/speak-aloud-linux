---
last_agent: Antigravity
timestamp: 2026-11-11T17:40:00+01:00
status: completed
current_phase: "Phase 17: Haptic Feedback, Smooth Drawer Animation, Subtitles Overlay & Button Text Options"
current_task: "Added two clear options in Settings Studio to display the name next to each button icon (inside) or hide the text (icon-only), bound to radio buttons, synchronized with cb_view_mode and HUD context menu; all 74 unit tests passing."
stop_reason: completed
---
## What Was Completed

1. **Haptic / Audio Click Feedback on HUD Buttons**:
   - Added subtle 5ms sensory audio tick on button click, jump, speed adjustment, and hotkey actions.
   - Uses `play_haptic_click()` helper with `paplay`/`pw-play`/`canberra-gtk-play` on `/usr/share/sounds/freedesktop/stereo/onboard-key-feedback.oga`.
   - Configurable in Settings Studio via `hud_haptic_feedback: 'yes'`.

2. **Smooth Animated Drawer Unfurl / Collapse (`QVariantAnimation`)**:
   - Replaced instant height snapping with smooth 180ms `OutCubic` height interpolation between collapsed (72px) and expanded (118px+) drawer states.
   - Smoothly handles layout reflow and prevents child widget overlap or flickering.

3. **Decoupled Action Windows (No HUD Height Expansion)**:
   - Extracted embedded transcript deck into an independent companion window (`LiveTranscriptWindow`, 380px wide).
   - Features draggable header, live search filtering, sentence jump-to-seek, and active line tracking without expanding the primary player HUD deck (~72px).

4. **Closed Captions (`CC`) / Movie Subtitles Overlay**:
   - Built a floating video-style subtitle overlay (`SubtitlesWindow`) displaying spoken text with real-time word-level karaoke highlighting (vivid highlight on current spoken word, dimmed past words).
   - Defaults to middle-bottom positioning (`bottom_center`) with customizable text/background colors, font size, background opacity (default 85%), and click-through mode (`WA_TransparentForMouseEvents`). Toggled via `btn_cc` in drawer and hotkey <kbd>C</kbd>.

5. **Settings Studio & Popup Buttons Complete Mode Enforcement**:
   - Standardized on "Enable All" all the time so all action buttons are enabled by default and permanently accessible.
   - Removed destructive partial presets (`Minimal`, `Reader / Study`, `Productivity`) that hid buttons and caused UI dead-ends.
   - Refactored `_apply_button_preset()` and `cycle_hud_profile()` to always maintain the Complete Layout with all buttons visible.
   - Added deck right-click `contextMenuEvent` for instant access to Settings Studio.

6. **Action Button Text Option (Display Name Inside vs Hide Text)**:
   - In Settings Studio → Popup Buttons tab → "Action Button Text & Appearance Options", added two clear radio buttons:
     - `🔘 Display the name next to each button icon (inside)` (`hud_view_mode=comfortable`)
     - `🔘 Hide the text (icon-only buttons)` (`hud_view_mode=compact`)
   - Synchronized with `cb_view_mode` and `FloatingPlayerWindow`.
   - HUD right-click context menu dynamically indicates the action ("Display Name Next to Button Icon" / "Hide Button Text"), and hotkey <kbd>V</kbd> cycles cleanly.
   - Preserves rich hover tooltips in icon-only mode.

7. **Automated Verification & Service Status**:
   - All 74 unit/integration tests passing (`pytest tests/test_tts_suite.py`).
   - ShellCheck clean across all shell scripts (0 warnings).
   - Daemon service `speak-aloud-daemon.service` active and running.

## Work In Progress

None.

## Next Steps

Review post-implementation suggestions in final response.

## Files Modified/Created

- `speak-aloud-linux/tts-settings.py`
- `speak-aloud-linux/tts_hud.py`
- `speak-aloud-linux/tests/test_tts_suite.py`
- `speak-aloud-linux/CHANGELOG.md`
- `speak-aloud-linux/PREFERENCES.md`
- `speak-aloud-linux/SUGGESTIONS.md`
- `.ai-sync/PROGRESS.md`
- `.ai-sync/HANDOFF.md`
- `.ai-sync/PLAN.md`

## Blockers

None.
