# Speak-a-Loud Linux Guidelines & Standards

This document establishes the technical guidelines and audio architecture for the `speak-aloud-linux` text-to-speech project.

---

## 1. Audio Architecture
- **Audio Output**: Interface cleanly with Linux audio servers (PipeWire / PulseAudio).
- **TTS Engine Abstraction**: Provide modular driver interfaces for local TTS engines (Piper, Speech Dispatcher, Coqui).
- **Latency & Streaming**: Stream synthesized audio buffers in real-time to avoid high startup latency on long text passages.

---

## 2. Reliability & Integration
- Gracefully handle missing audio devices or engine crashes without hanging system input.
- Support standard Linux keybinding triggers and clipboard integration.

---

## 3. Maintenance Rule
AI agents must update this document when adding new speech engines or audio routing configurations.
