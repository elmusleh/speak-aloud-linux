---
last_agent: OpenCode
timestamp: 2026-12-30T02:33:44+01:00
status: completed
current_phase: "Process Identity & Window Titles"
current_task: "Verified distinct process names, clean window titles, and PNG icon fallback installed"
stop_reason: completed
---
## What Was Completed (Identity Overhaul)

- **`desktop_identity.py`** — New zero-dependency helper: `set_process_name()` writes `/proc/self/comm` (15-char kernel limit) so `ps`/`htop`/task managers show **`tts-daemon`** / **`tts-settings`** / **`luminad`** / **`lumina-tray`** instead of generic `python3`, preventing accidental kills and confusion.
- **Speak a Loud brand icon (`assets/speak-aloud.svg`, `assets/speak-aloud.png`)** — Hand-crafted SVG installed to `~/.local/share/icons/hicolor/scalable/apps/speak-aloud.svg` **and 48×48 PNG to `~/.local/share/icons/hicolor/48x48/apps/speak-aloud.png`** by `install.sh` (generated from the SVG via `tools/icon_png.py`). Used as Qt window icon fallback in `tts-daemon.py` and `tts-settings.py` (theme → SVG → PNG).
- **Qt application identity** — `QApplication.setApplicationDisplayName('Speak a Loud')`, `setDesktopFileName('speak-aloud')`, `setWindowIcon()` in both `tts-daemon.py` and `tts-settings.py` so the taskbar/dock/window lists group and label windows correctly.
- **Window titles (`tts_hud.py`, `tts-settings.py`)** — `FloatingPlayerWindow`, `QueueManagerWindow`, `SubtitlesWindow`, `LiveTranscriptWindow`, `IdleCornerOrb`, and `TTSSettingsWindow` now carry concise titles (`"Queue & History"`, `"Subtitles"`, `"Live Transcript"`, `"Settings Studio"`, `"Speak a Loud"`); Qt auto-appends `— Speak a Loud` (from `setApplicationDisplayName`), eliminating duplicate `"Speak a Loud — X — Speak a Loud"` entries.
- **Desktop entry (`install.sh`)** — Generated `speak-aloud.desktop` uses `Icon=speak-aloud` (replacing generic `audio-speakers`) and `StartupWMClass=Speak a Loud`. **`Exec` now points directly at the `tts-settings` launcher** (renamed from `tts-settings.sh`; `tts-settings.sh` kept as a backwards-compat shim) so process monitors match the actual settings process against this entry instead of every `bash` process.
- **Lumina Ambient identity** — Same `set_process_name()` wired into `luminad`, `lumina-tray`, `lumina-settings` (CLI `gui` subcommand); GTK `settings_window.py` sets `GLib.set_prgname("lumina-settings")`, `GLib.set_application_name("Lumina Ambient")`, `win.set_wmclass("lumina-settings","lumina-settings")`; desktop file has `StartupWMClass=lumina-settings`.

## Verification

- **All tests pass**: 100/100 TTS pytest, 50/50 Lumina pytest.
- **Lint clean**: TTS `py_compile` + `shellcheck`; Lumina `ruff` + `mypy` + `shellcheck`.
- **Process list (`ps`)**: Shows `tts-daemon`, `luminad`, `lumina-tray` (not `python3`).
- **Window manager (`xprop`)**: WM_CLASS matches `StartupWMClass` for both Speak a Loud (`Speak a Loud`) and Lumina settings (`lumina-settings`); window titles are concise without duplication.
- **Live test (Xvfb :99)**: Settings window launched via `tts-settings` launcher shows `comm=tts-settings`, `cmdline[0]=tts-settings`, `_NET_WM_NAME="Settings Studio — Speak a Loud"` (exactly one brand suffix).

## Next Steps (Optional)

- Add CI test proving `/proc/self/comm` short names are set (TTS suggestion #6, Lumina #16).
- **DONE** PNG fallback icon for low-res desktops (TTS suggestion #7).
- `lumina doctor` check for WM_CLASS alignment (Lumina #17).
- Run `speak-aloud doctor --fix` to tighten config dir permissions if desired.

## Files Modified (Since Last Checkpoint)

- `desktop_identity.py` (new), `tts-daemon.py`, `tts-settings.py`, `tts-settings` (launcher, new), `tts-settings.sh` (shim, new), `tts_hud.py`, `install.sh`, `speak_aloud_cli.py`, `setup-tts-shortcuts.sh`
- `src/lumina/desktop_identity.py` (new), `src/lumina/daemon.py`, `src/lumina/tray/app.py`, `src/lumina/cli/main.py`, `src/lumina/tray/settings_window.py`, `packaging/desktop/lumina-settings.desktop`
- `CHANGELOG.md` (both repos), `SUGGESTIONS.md` (both repos)
- `assets/speak-aloud.png` (new), `tools/icon_png.py` (new)