# Speak-a-Loud Linux User Preferences

This document records user preferences for `speak-aloud-linux`.

---

## 1. Preferences & Audio Setup
- **Default Voice**: Fast, natural local models (Piper neural voices).
- **System Integration**: Keyboard shortcuts for read-selection and pause/resume.

---

## 2. Popup HUD Opacity & Transparency Preferences
- **Active Opacity Range**: Configurable down to 20% (allowing deep translucency while reading/listening) up to 100% solid.
- **Idle Fading Toggle**: Allows disabling idle transparency fading completely so the floating player HUD stays solid at the configured active opacity.
- **Hover Boost**: Mouse hover always instantly boosts window opacity to 100% for effortless interaction.

---

## 3. Window Behavior & Stacking Preferences
- **Always on Top**: Floating player HUD must strictly remain above all application windows across virtual workspaces (using Qt `WindowStaysOnTopHint` and EWMH `_NET_WM_STATE_ABOVE` / `_NET_WM_STATE_STICKY` via `wmctrl`).
- **More Tools Drawer Stability**: Expanding or collapsing the More Tools drawer (`btn_more`, 3 dots) must never cause the popup to hide or disappear, and collapses neatly to resting position with safe height clamping.

---

## 4. Per-Language Playback Speed Memory
- **Language-Specific Speed Memory**: Playback speed adjustments (via scroll wheel, click cycle, or menu) are automatically remembered per language (`speed_en`, `speed_ar`, `speed_de`).
- **Automatic Application**: Future TTS invocations and dynamic language shifts automatically apply the saved speed for that specific language.

---

## 5. Popup Buttons & Presets Preferences
- **Full & Complete Layout (Enable All)**: All player transport controls and drawer tools must always remain enabled by default and all the time. Partial presets (Minimal, Reader, Productivity) that hide action buttons and risk GUI dead-ends are eliminated in favor of Complete Mode across the application.

---

## 6. Action Button Text Preference
- **Two options only**: "Display the name next to each button icon (inside)" or "Hide the text (icon-only)". Phrase the choices in plain words rather than jargon such as "Compact/Comfortable". Icon-only mode must always keep hover tooltips.

---

## 7. Streamlined Controls & Feedback Preferences
- **No Haptic Audio Feedback**: Audio tick / click feedback is completely disabled (no sounds played on button presses or jumps).
- **No Anki Flashcard Exporter**: The Anki flashcard export feature is completely removed.
- **Streamlined Tools Drawer**: The drawer contains only primary tools (`Live Transcript`, `Subtitles/CC`, `Playback Queue`, `OCR Region`, `Save MP3`, `Settings Studio`). Obsolete quick-access buttons (`+` enqueue, bookmark, sleep timer) are excluded.
- **Audio Output Device in Settings Studio**: Output playback sink (speakers, headphones) is chosen and managed from Settings Studio rather than the popup floating dialog.
- **Closed Captions Overlay (`CC`)**:
  - Automatically disappears as soon as audio playback finishes or stops.
  - Word-level karaoke must be smooth and flicker-free during inter-word pauses (no white flash).
  - Width is adjustable as a percentage of screen width (40%–95%, default 80%), always horizontally centered.
  - Background color tightly wraps the text only (no giant empty bounding box).
- **Stable Non-Intrusive HUD & YouTube-Style Buffered Timeline**:
  - Floating HUD keeps a rock-solid constant height during extraction, downloading, and playback (no auto-expanding chunk pills strip; buffered/downloaded chunks render inline inside the timeline scrubber).
  - Supports three predictable workflow modes (`standard`, `unobtrusive` ghost dimming while playing, `edge_peek` 14px screen-edge tab), plus instant Quick Dodge (`Shift+D` / middle-click), manual Edge-Peek (`H`), 16px magnetic edge snapping, and `Ctrl+Scroll` live opacity.
  - Single German words, names, or umlauts embedded inside an English sentence must never switch the entire sentence to German audio.

---

- **Unified Collapsible Resizable Player + Cinema Subtitle Strip**:
  - Transcript, Playlist (Queue), and Recent History live inside one unified collapsible tabbed panel attached below the Floating Player bar (`[ Transcript | Playlist | History ]`) instead of separate floating windows, collapsing back to the compact `315px` mini-bar when closed, with compact `22–26px` buttons and zero duplicate nested headers or size grips.
  - Expanded player supports full 8-edge native resizing with remembered width & height in `ui_positions.json`.
  - Movie Subtitles (`CC`) uses a wide custom-painted `SubtitleCanvas` with rounded karaoke pills and an interactive **Move / Resize (Unlock)** mode (drag anywhere to move, drag edges to widen past saved width %, scroll for font size, click **Lock** to permanently preserve the expanded width and centered `cx`/`by` anchor).
- **Lumina-Grade Settings Studio, Tray & Unified CLI**:
  - Settings Studio (`tts-settings.py`) uses crisp `36px` monochrome vector-SVG sidebar items (no emoji tofu), a header **`Advanced`** toggle (OFF by default) for progressive disclosure, instant cross-section search, friendly voice names, and compact live visual previews.
  - System Tray (`tts-daemon.py`) mirrors `lumina-ambient`: 2-line live status header, checkable toggles, conditional `Stop Speaking` (hidden when idle), dynamic jump intervals, and middle-click pause.
  - Unified `speak-aloud` CLI (`~/.local/bin/speak-aloud`) provides a single human-first entry point (`status`, `read`, `cc`, `queue`, `config`, `gui`, `doctor`, `services`, `logs`, `report`) with `--json` and `--no-color`.

## 8. Maintenance Rule
Update this document when new voice profiles, UI options, or hotkey preferences are defined.
