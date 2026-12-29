# Speak a Loud Linux — Bug Audit & Stabilization Plan (TODO)

> Drafted: 2026-12-29
> Purpose: Track verified playback, replay, seeking, skipping, and HUD GUI bugs in `speak-aloud-linux` so they can be fixed systematically one by one.

---

## P0 — Critical Playback, Replay & Audio-Skipping Bugs

### 1. [x] `--start=+X` in `_relaunch_from_workdir()` skips the start of *every* subsequent chunk
- **Location:** `tts_hud.py:1765-1778` (`_relaunch_from_workdir`)
- **Symptom:** After pausing, seeking, or replaying, playback jumps forward and skips huge portions (or entire segments) of the remaining audio.
- **Root Cause:** `mpv` is launched with `*seg_files`, `--playlist-start={start_seg}`, and global `--start=+{start_offset:.2f}`. In `mpv`, `--start=+X` applies to **every entry in the playlist**, not just `start_seg` — so if `start_offset` is e.g. `8.5s`, `mpv` skips the first `8.5s` of every subsequent 10–15s segment!
- **Planned Fix:** Launch `mpv` without global `--start=+X` (or use `--pause`, wait for `file-loaded`, then issue one `seek <offset> absolute` on `start_seg` only, then unpause). Even better: when `full.mp3` exists, play/seek `full.mp3` as a single continuous track!

### 2. [x] Replaying chunk 0 fails or jumps to the end when `seg_000` was streamed via HTTP
- **Location:** `speak.sh:845, 948` and `tts_hud.py:1809-1823` (`replay`)
- **Symptom:** Clicking Replay / Restart either skips the beginning, fails silently, or immediately snaps to the end.
- **Root Cause:** When live HTTP chunked streaming is active, `playlist/0` in `mpv` is the one-shot `http://127.0.0.1:...` stream URL rather than the local `seg_000.mp3` file. Setting `playlist-pos = 0` tries to re-read an exhausted HTTP stream and hits immediate EOF.
- **Planned Fix:** On replay/seek to `seg_000`, explicitly check if `playlist/0` is an `http://` URL; if so, replace it with the on-disk `seg_000.mp3` (or switch to `full.mp3` once all segments are complete).

### 3. [x] `replay()` async race with `mpv` and `speak.sh`'s `IDLE_COUNT` killer
- **Location:** `tts_hud.py:1813-1816` (`replay`) and `speak.sh:1138-1158` (EOF poll loop)
- **Symptom:** Pressing Replay or Restart causes audio to stop immediately and the HUD to jump straight to the end (`is_at_end = True`).
- **Root Cause:**
  1. `mpv_set('playlist-pos', 0)` is asynchronous; sleeping a hardcoded `0.03s` before `seek 0 absolute` is too short, so `seek` is dropped or hits the previous segment.
  2. During the playlist switch or relaunch, `core-idle` briefly reads `true`, causing `speak.sh`'s 0.25s poll loop (`IDLE_COUNT >= 2`) to send `{"command":["quit"]}` and kill `mpv`.
  3. When `speak.sh` exits, its cleanup (`rm -f "$MPV_SOCKET"; echo "IDLE" > "$TTS_STATUS_FILE"`) collides with a newly relaunched `mpv` from `_relaunch_from_workdir()`, deleting the live socket and forcing `tts_hud.py` to snap `current_time = total_duration` (`is_at_end = True`).
- **Planned Fix:**
  - Use a single playback owner (daemon/player owns `mpv` lifecycle and socket; `speak.sh` only synthesizes or passes a session token).
  - Never delete `MPV_SOCKET` or write `IDLE` unless the exiting process's session ID / PID still matches the active session.
  - Keep `mpv` alive with `--keep-open=yes` at EOF instead of killing it after `IDLE_COUNT >= 2`.

### 4. [x] Duplicate / out-of-order `mpv` playlist entries when seeking during streaming
- **Location:** `tts_hud.py:1703-1738` (`seek_global`) and `speak.sh:985-1045` (background append loop)
- **Symptom:** Audio repeats chunks, plays out of order, or skips chunks after clicking the timeline while chunks are still generating.
- **Root Cause:** `seek_global()` directly executes `loadfile seg_XXX.mp3 append` when a segment isn't in `mpv`'s playlist yet, while `speak.sh`'s append loop independently appends segments sequentially. Both writers mutate `mpv`'s playlist without coordination, producing duplicates and mismatched indices (compounded when `SILENCE_FILE` is interleaved).
- **Planned Fix:** Centralize playlist management in one place (or reconcile by exact filename deduplication before any `loadfile`), and once `full.mp3` is assembled, hot-swap or use it for clean single-file seeking.

---

## P1 — Seeking, Duration & State Synchronization Bugs

### 5. [x] Hardcoded `filesize / 6000.0` duration calculation causes inaccurate seeks and jumps
- **Location:** `tts_hud.py:1414` (`refresh`)
- **Symptom:** Clicking the scrubber or pressing `-10s` / `+10s` lands in the wrong sentence or jumps unexpectedly, especially with Piper fallback or variable-bitrate MP3s.
- **Root Cause:** `chunk_durations[i] = max(0.25, sz / 6000.0)` assumes every segment is strictly 48 kbps CBR MP3. Piper outputs WAV/different bitrates, and even Edge TTS has header/frame overhead.
- **Planned Fix:** Measure exact audio duration once per completed segment (e.g. via `mutagen` / `ffprobe` / `wave` header or `mpv`'s `duration` property) and cache it in `seg_XXX.dur` or `manifest.json`.

### 6. [x] `skip_to_end()` indexes `playlist-pos` by `total_chunks - 1` instead of matching filename
- **Location:** `tts_hud.py:1832-1845` (`skip_to_end`)
- **Symptom:** Skipping to end lands on the wrong segment when silence files are interleaved or chunks haven't all been appended yet.
- **Planned Fix:** Resolve the last segment by filename or `playlist-count - 1`.

### 7. [x] Stale `seg_*.mp3` files from previous sessions can leak into `_relaunch_from_workdir()`
- **Location:** `tts_hud.py:1744-1750` (`_relaunch_from_workdir`)
- **Symptom:** Replaying after a short selection can unexpectedly play leftover chunks from an earlier, longer passage.
- **Root Cause:** `_relaunch_from_workdir()` globs all `seg_*.mp3` in `WORK_DIR` without filtering by `self.total_chunks` / `manifest.json` `session_id`.
- **Planned Fix:** Only load `seg_000.mp3` .. `seg_{total_chunks-1:03d}.mp3` belonging to the active `session_id`, and clean `WORK_DIR` atomically per session (or use per-session subdirectories).

### 8. [x] Relaunched `mpv` drops Voice Clarity EQ and audio filters
- **Location:** `tts_hud.py:1765-1778` (`_relaunch_from_workdir`) vs `speak.sh:944-948`
- **Symptom:** Voice sounds noticeably different (loses EQ / `--audio-stream-silence=yes`) after pressing Replay or resuming from end.
- **Planned Fix:** Share a single `build_mpv_cmd()` helper so initial launch and relaunch use identical flags and audio filters.

### 9. [x] Speed flicker & silent speed overwrites on language/session changes
- **Location:** `tts_hud.py:1388` and `tts_hud.py:1600-1616`
- **Symptom:** Speed briefly resets to `1.0x` on new sessions, or manual speed adjustments get overwritten when a bilingual passage switches language.
- **Planned Fix:** Initialize `self.speed` from persisted config (not hardcoded `1.0`), and lock manual user speed overrides for the current session unless the user explicitly toggles per-language auto-speed.

---

## P2 — GUI Consistency, Stability & Responsiveness Bugs

### 10. [x] Blocking `mpv` IPC calls and `time.sleep()` on the Qt Main UI Thread
- **Location:** `tts_hud.py:1357-1378` (`mpv_command`), `1448-1495` (`refresh`), `1710-1735` (`seek_global`), `1814` (`replay`)
- **Symptom:** Sluggish button clicks, dropped clicks during scrubbing, and momentary HUD freezes when `mpv` is busy or buffering.
- **Root Cause:** `refresh()` performs 6–10 synchronous blocking Unix socket round-trips (each up to 80ms timeout) directly on the Qt GUI thread, and `seek_global`/`replay` call `time.sleep(0.03)` on the GUI thread.
- **Planned Fix:** Move `mpv` IPC polling to a persistent non-blocking socket / background `QThread` using `mpv` `observe_property` events instead of polling every tick.

### 11. [x] Unexpected HUD resizing, jumping, and layout shifts
- **Location:** `tts_hud.py:3569-3608` (`_relayout_window`)
- **Symptom:** The HUD window shifts position, resizes unexpectedly, or changes shape when switching states (loading, playing, drawer open/close, settings reload, countdown toggle).
- **Root Cause:** `_relayout_window()` repeatedly mutates `minimumWidth`/`maximumWidth`, calls `resize()` from dynamic `sizeHint()`, and re-clamps `move()`, while dynamic text labels (duration, countdown, speed pill) trigger layout recalculations.
- **Planned Fix:**
  - Use fixed-width monospace metrics for time/speed labels so text updates never shift sibling buttons.
  - Anchor the HUD's top-left (or user-pinned corner) during drawer expand/collapse so the main transport bar never moves under the mouse cursor.
  - Decouple drawer animation height from main bar geometry.

### 12. [x] Inconsistent Play/Pause/Replay button state transitions
- **Location:** `tts_hud.py:1797-1830` and HUD button update handlers
- **Symptom:** Clicking Play/Pause or Replay sometimes requires two clicks or shows the wrong icon (e.g., showing Pause while stopped, or Play while buffering).
- **Root Cause:** Optimistic local flags (`is_playing`, `is_paused`, `is_at_end`) race with asynchronous `speak-pause.sh` subprocesses and `STATUS_FILE` polling.
- **Planned Fix:** Drive transport state from a single explicit state machine (`IDLE`, `LOADING`, `PLAYING`, `PAUSED`, `BUFFERING`, `ENDED`) backed directly by `mpv` IPC (replace `speak-pause.sh` subprocess spawn from HUD with direct `mpv` IPC `cycle pause`).

---

## P3 — Major UX Upgrades & Feature Overhaul (User Feedback)

### 13. [x] Idle Floating Corner Orb (OpenWhisper-style)
- **User Pain:** When idle, the full grayed-out player bar is sometimes annoying and sometimes hard to find.
- **Planned Upgrade:**
  - Add an **Idle Floating Orb** mode: when playback is idle/finished (after a configurable delay), the HUD smoothly shrinks into a compact circular orb/ball (`~36–44px`) pinned to a user-chosen corner (**Bottom-Left, Bottom-Right, Top-Left, Top-Right** — configurable in Settings, default Bottom-Left like OpenWhisper).
  - Subtle translucent/grayed-out styling while idle, crisp hover highlight, and **1-click expand** (or auto-expand when speech starts).
  - Right-click orb for quick actions (Speak Clipboard, OCR, Recent History, Settings, Quit).

### 14. [x] Queue / Playlist Overhaul + Clickable Recent History
- **User Pain:** Selecting multiple sections in sequence as a playlist feels tricky and unusable; no easy way to retrieve and replay previously played audio.
- **Planned Upgrade:**
  - **Recent History Tab inside the Queue Panel:** Display the last N spoken sessions (title, snippet, timestamp, duration, language) with **1-click replay** (reusing cached audio when available so it replays instantly without re-synthesizing).
  - **Effortless Multi-Selection Queueing (2-part UX):**
    1. Dedicated **Queue Mode toggle** on the HUD (or global hotkey `Super+Q` / `Alt+Super+S` → `speak.sh --queue`): when **Queue Mode** is ON, every normal `Super+S` selection appends to the playlist instead of interrupting current speech, with a crisp non-blocking toast (`+ Added #3 to Queue`).
    2. Clear visual playlist list with drag-to-reorder, active track highlight, auto-advance, loop, and "Promote from History to Queue".

### 15. [x] Movie-Style Resizable Subtitle Bar & Smart Sentence Transcript
- **User Pain:** Transcript has to be manually triggered every time, has a narrow fixed width that clips text, and splits mechanically by raw synthesis chunk size rather than natural sentences.
- **Planned Upgrade:**
  - **Movie-Style Floating Subtitle Bar:** A sleek, translucent, always-on-top caption strip (bottom-center or top-center, user-resizable width & font size, auto-shows during playback and auto-hides when idle) displaying **1–2 complete natural sentences** with live word highlighting — decoupled from synthesis chunk size!
  - **Smart Sentence-Grouped Transcript Drawer:** Make the full transcript drawer **resizable** (width & height) and group text by real sentence/paragraph boundaries instead of raw TTS chunk sizes, with an option to remember open/closed state across sessions.

### 16. [x] Reliable 1-Click Save MP3 / Audio Export
- **User Pain:** Saving audio is tricky and inconsistent because of underlying chunk/audio assembly issues.
- **Planned Upgrade:**
  - Fix `full.mp3` assembly using clean `ffmpeg -f concat` (re-encoding or normalizing headers when mixing Edge + Piper segments) instead of raw binary `cat`, verify all segments completed before export, and show a clear confirmation toast with "Open Folder" action.

### 17. [ ] Preserve & Protect OCR Workflow (No Regressions)
- **User Note:** OCR (`tts_ocr.py` / `--ocr`) works great and user is happy with it — add a smoke test and keep OCR untouched/protected during refactors.

### 18. [x] Adopt Best Features from Top Open-Source TTS Tools
- **Planned Upgrades (inspired by Speech Note, Readest, OpenReader, Piper/Kokoro):**
  - **Add Kokoro-82M as a first-class offline English engine** (ultra-natural 82M neural voice on CPU, fast on i9-13900H) alongside Piper (offline DE/AR) and Edge TTS (online EN/AR/DE).
  - Borrow Readest / OpenReader's clean **sentence-synced caption typography** and **smooth single-track scrubbing**.

---

## P4 — Maintainability & Verification

### 19. [ ] Modularize monolithic `tts_hud.py` (4,957 lines / 208 KB)
- **Why:** Having IPC, playback state, scrubber widget, transcript drawer, queue window, and styling in one 5,000-line file makes every bug fix risky and hard to test.
- **Planned Split:**
  - `tts_player_backend.py` — `mpv` IPC client, event observer, single-owner playback state machine
  - `tts_hud_widgets.py` — scrubber, speed pill, chunk pills, floating idle orb, subtitle bar
  - `tts_hud_window.py` — floating HUD layout & anchor management
  - `tts_queue_window.py` — queue + recent history manager UI

### 20. [x] Single-file `full.mp3` playback mode once synthesis completes
- **Why:** Multi-segment playlist seeking in `mpv` is inherently fragile (index drift, gapless glitches, `--start` bugs). Once `full.mp3` is cleanly assembled, switching playback/replay/seeking to `full.mp3` with a segment-offset table makes scrubbing, ±10s, and Replay 100% deterministic.

### 21. [ ] Add regression tests for replay, cross-segment seek, relaunch & new UX
- **Planned Tests:** Add unit + mock-`mpv` IPC tests in `tests/test_tts_suite.py` covering:
  - Replay from middle and from `is_at_end` (both HTTP-streamed and file-backed `seg_000`)
  - Relaunch with non-zero `start_offset` (verifying `--start` is NOT passed globally to all segments)
  - Accurate duration measurement (not `sz / 6000.0`)
  - Concurrent `speak.sh` exit not clobbering a newly started replay session
  - Idle orb geometry/corner pinning, queue + history replay, and subtitle sentence grouping

---

## Suggested Fix Order (When Ready to Implement)
1. **Batch 1 (Stop the audio jumping/skipping — Core Reliability):** Items `#1`, `#2`, `#3`, `#5`, `#16`
2. **Batch 2 (Clean seeking, single-file playback & state sync):** Items `#4`, `#6`, `#7`, `#8`, `#12`, `#20`
3. **Batch 3 (Smooth GUI, Idle Corner Orb & Movie Subtitles):** Items `#10`, `#11`, `#9`, `#13`, `#15`
4. **Batch 4 (Queue/Playlist Overhaul + History & Kokoro Engine):** Items `#14`, `#18`
5. **Batch 5 (Modularization & Regression Test Suite):** Items `#19`, `#21` (preserving `#17` OCR)
