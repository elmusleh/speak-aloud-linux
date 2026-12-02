# Speak-a-Loud Linux Guidelines & Standards

This document establishes the technical guidelines and audio architecture for the `speak-aloud-linux` text-to-speech project.

---

## 1. Audio Architecture
- **Audio Output**: Interface cleanly with Linux audio servers (PipeWire / PulseAudio).
- **TTS Engine Abstraction**: Provide modular driver interfaces for local TTS engines (Piper, Speech Dispatcher, Coqui).
- **Latency & Streaming**: Stream synthesized audio buffers in real-time using the single-process bounded `asyncio` streaming coordinator (`tts_synth_worker.py --stream-workdir`) with exclusive `seg_000`-first priority, strict ascending prefetch, dynamic `priority_idx` seek re-prioritization, and atomic MP3/status writes.
- **Language Detection**: Use balanced multi-signal scoring (disjoint English/German function-word sets, umlaut density, `langdetect`, and block-level smoothing) — never short-circuit an entire sentence on a single umlaut or homograph.
- **UI Event-Loop Hygiene**: Never spawn unthrottled synchronous subprocesses (`secret-tool`, `wmctrl`, etc.) inside the 150ms PyQt6 daemon tick loop.

---

## 2. Reliability & Integration
- Gracefully handle missing audio devices or engine crashes without hanging system input.
- Support standard Linux keybinding triggers and clipboard integration.

---

## 3. Maintenance Rule
AI agents must update this document when adding new speech engines or audio routing configurations.
