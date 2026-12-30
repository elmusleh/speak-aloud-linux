# AI Agent Professional Standards: Process Identity & Window Management

## Core Principles

1. **Unambiguous Process Identification**:
   - **Must**: Use distinct, application-specific names for processes (`/proc/self/comm`, `ps` output).
   - **Must Not**: Ever show generic names like `python3`, `bash`, or `sh` in process lists.
   - **Requirement**: Set `/proc/self/comm` during startup (max 15 chars) using our `desktop_identity.py` or manual write.

2. **Accurate Window Metadata**:
   - **Must**: Set `WM_CLASS` (via Qt's `setWmClass`) and `StartupWMClass` in `.desktop` files to match the application name.
   - **Must Not**: Allow operating system heuristics to guess metadata; explicitly set all attributes.

3. **Clear Window Titles**:
   - **Must**: Append the application display name (`— Speak a Loud`) to window titles unless the title exactly matches the display name.
   - **Must Not**: Allow title duplication (e.g., `Settings Studio — Speak a Loud — Speak a Loud`).

## Verified Implementation Methods

- **Process Name (`comm`)**:
  ```python
  # Early in startup (tts-daemon.py/tts-settings.py)
  from desktop_identity import set_process_name
  set_process_name('tts-daemon')  # Truncates to 15 chars automatically
  ```

- **Application Identity (Qt)**: 
  ```python
  app.setApplicationDisplayName('Speak a Loud')
  app.setDesktopFileName('speak-aloud')
  ```

- **Window Titles**: 
  - Explicitly set titles without including the application name prefix.
  - Rely on Qt's `appendTitle()` logic when `title != displayName`.

- **Launchers (`.desktop`)**: 
  - Use `Exec=/path/to/tts-settings` (not `Exec=bash ...`).
  - Include `StartupWMClass=speak-aloud`.

## Prohibitions

- **Never** use `Exec=bash` in `.desktop` files or scripts that start GUI processes.
- **Never** manually set a window title to include `— Speak a Loud` (let Qt handle it via `displayName`).

## Testing & Verification

- **Process List**: Verify `ps` and `htop` show only `tts-daemon`, `luminad`, etc., never `python3`.
- **Window Properties**: Use `xprop WM_CLASS` to confirm consistency with `StartupWMClass`.
- **Window Titles**: Manual inspection with Xvfb for full cycle (offscreen tests check for prefix duplication).

## Reference Documentation

- [desktop_identity.py Source](path/to/desktop_identity.py)
- [Qt Application Attributes](https://doc.qt.io/qt-6/qapplication.html)
- [Desktop Entry Spec](https://freedesktop.org/wiki/Specifications/desktop-entry-spec/)
