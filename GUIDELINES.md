# Speak-a-Loud Linux Guidelines & Standards

This document establishes the technical guidelines and audio architecture for the `speak-aloud-linux` text-to-speech project.

---

## 1. Audio Architecture
- **Audio Output**: Interface cleanly with Linux audio servers (PipeWire / PulseAudio).
- **TTS Engine Abstraction**: Provide modular driver interfaces for local and online TTS engines (Edge TTS, Supertonic 3 fast offline EN/DE/AR, Kokoro-82M offline English via `kokoro_onnx`, Piper neural ONNX warm pool, eSpeak-NG fallback), backed by `tts_player_backend.py` (`build_mpv_cmd`, `measure_audio_duration`, `assemble_full_mp3`, `assemble_m4b_audiobook`, `group_chunks_into_sentences`), `tts_hud_widgets.py`, and an optional loopback-only `POST /v1/audio/speech` endpoint.
- **Latency & Streaming**: Stream synthesized audio buffers in real-time using the authenticated `127.0.0.1` HTTP/1.1 chunked streamer (`AsyncSynthServer` + `$RUNTIME_DIR/stream_info.json` `0600`) for instant `seg_000` first-sound, paired with the single-process bounded `asyncio` streaming coordinator (`tts_synth_worker.py --stream-workdir`) for ascending prefetch, dynamic `priority_idx` seek re-prioritization, atomic MP3/status writes, and `PiperWarmPool` persistent offline neural workers.
- **Language Detection**: Use balanced multi-signal scoring (disjoint English/German function-word sets, umlaut density, `langdetect`, and block-level smoothing) — never short-circuit an entire sentence on a single umlaut or homograph; switch mid-sentence only for explicit multi-word foreign quotes (≥3 words).
- **UI Event-Loop Hygiene, Rendering & IPC**: Never spawn unthrottled synchronous subprocesses (`secret-tool`, `wmctrl`, etc.) inside the 150ms PyQt6 daemon tick loop; route global HUD/Subtitle actions through the `0600`-protected `$RUNTIME_DIR/hud.sock` IPC server; render Closed Captions via custom-painted `SubtitleCanvas` (avoiding Qt word-wrapped `QLabel` narrow-column collapse); use crisp monochrome Lucide SVG icons in Qt navigation/controls rather than system emojis (preventing missing-glyph tofu boxes); and expose unified operational/config diagnostics through `speak_aloud_cli.py` (`~/.local/bin/speak-aloud`) alongside `speak.sh --doctor [--fix]`.

---

## 2. Reliability & Integration
- Gracefully handle missing audio devices or engine crashes without hanging system input.
- Support standard Linux keybinding triggers and clipboard integration.

---

## 3. Maintenance Rule
AI agents must update this document when adding new speech engines or audio routing configurations.
