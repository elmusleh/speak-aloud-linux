#!/usr/bin/env python3
"""Unified command-line interface (`speak-aloud`) for Speak a Loud Universal.

Designed for clarity and zero-friction daily use (modeled on Lumina Ambient's CLI):
- Running `speak-aloud` with no arguments opens the visual status dashboard.
- `speak-aloud read [TARGET]` auto-detects URLs, images (OCR), documents, stdin (`-`),
  plain text, or current selection/clipboard.
- `speak-aloud config` lists settings with defaults & descriptions, with `set`/`reset`
  hot-reloading the live HUD immediately.
- Global options (`--json`, `--no-color`, `-V`/`--version`) work anywhere on the line.
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from tts_text_processor import (  # noqa: E402
    CONFIG_DIR,
    SETTINGS_JSON_PATH,
    TTSSettingsStore,
    atomic_write_json,
    atomic_write_text,
    generate_system_diagnostics,
    get_hud_socket_path,
    get_mpv_socket_path,
    get_pid_path,
    get_queue_mode_path,
    get_runtime_dir,
    get_status_path,
    get_synth_socket_path,
    get_work_dir,
    load_queue_state,
    run_doctor_audit,
    save_queue_state,
)

__version__ = "2.0.0"

DAEMON_UNIT = "speak-aloud-daemon.service"
CACHE_DIR = Path.home() / ".cache" / "speak-aloud"
UI_POSITIONS_PATH = Path(CONFIG_DIR) / "ui_positions.json"

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
ENGINE_LABELS = {
    "auto": "Auto",
    "edge": "Edge",
    "supertonic": "Supertonic 3",
    "kokoro": "Kokoro-82M",
    "piper": "Piper",
}
BOOL_TRUE = {"yes", "true", "1", "on"}
BOOL_FALSE = {"no", "false", "0", "off"}


# ── ANSI Palette & Visual Helpers ─────────────────────────────────────────────

class _Palette:
    """Minimal ANSI color helper respecting TTY, --no-color, and NO_COLOR."""

    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled

    def _wrap(self, code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.enabled else text

    def bold(self, text: str) -> str:
        return self._wrap("1", text)

    def dim(self, text: str) -> str:
        return self._wrap("2", text)

    def cyan(self, text: str) -> str:
        return self._wrap("36", text)

    def green(self, text: str) -> str:
        return self._wrap("32", text)

    def yellow(self, text: str) -> str:
        return self._wrap("33", text)

    def red(self, text: str) -> str:
        return self._wrap("31", text)


def _make_palette(no_color: bool) -> _Palette:
    if no_color or os.environ.get("NO_COLOR") is not None or not sys.stdout.isatty():
        return _Palette(False)
    return _Palette(True)


def _section_header(title: str, pal: _Palette, width: int = 74) -> str:
    prefix = f"── {title} "
    fill = "─" * max(4, width - len(prefix))
    return pal.cyan(prefix + fill)


def _bar(fraction: float, width: int = 20) -> str:
    f = max(0.0, min(1.0, fraction))
    filled = int(round(f * width))
    return ("█" * filled) + ("░" * (width - filled))


def _fmt_time(seconds: float) -> str:
    sec = max(0, int(round(seconds)))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def _fmt_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    if num_bytes < 1024 * 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.1f} MB"
    return f"{num_bytes / (1024 * 1024 * 1024):.2f} GB"


# ── Settings Catalog & Validation ─────────────────────────────────────────────

@dataclass(frozen=True)
class SettingMeta:
    key: str
    section: str
    level: str  # "basic" | "advanced"
    kind: str  # "str" | "bool" | "int" | "float" | "enum" | "rate" | "pitch" | "secret"
    description: str
    choices: tuple[str, ...] = ()
    min_val: float | None = None
    max_val: float | None = None
    unit: str = ""


_CURATED_SETTINGS: tuple[SettingMeta, ...] = (
    # Voices & Engine
    SettingMeta("en_engine", "voices", "basic", "enum", "English speech synthesis engine",
                choices=("auto", "edge", "supertonic", "kokoro", "piper")),
    SettingMeta("voice_en", "voices", "basic", "str", "Default English voice ID (Edge TTS)"),
    SettingMeta("voice_de", "voices", "basic", "str", "Default German voice ID"),
    SettingMeta("voice_ar", "voices", "basic", "str", "Default Arabic voice ID"),
    SettingMeta("supertonic_voice", "voices", "basic", "str", "Supertonic 3 offline voice preset (e.g. F1, M1)"),
    SettingMeta("kokoro_voice", "voices", "basic", "str", "Kokoro-82M offline voice preset (e.g. af_heart)"),
    SettingMeta("global_speed", "voices", "basic", "float", "Global playback speed multiplier", min_val=0.5, max_val=3.0, unit="x"),
    SettingMeta("pitch", "voices", "basic", "pitch", "Speech pitch adjustment (e.g. +0Hz, -2Hz)"),
    SettingMeta("rate_en", "voices", "advanced", "rate", "English synthesis rate offset (e.g. +0%, +20%)"),
    SettingMeta("rate_de", "voices", "advanced", "rate", "German synthesis rate offset (e.g. +0%, +20%)"),
    SettingMeta("rate_ar", "voices", "advanced", "rate", "Arabic synthesis rate offset (e.g. +0%, +20%)"),
    SettingMeta("speed_en", "voices", "advanced", "float", "Per-language English playback speed", min_val=0.5, max_val=3.0, unit="x"),
    SettingMeta("speed_de", "voices", "advanced", "float", "Per-language German playback speed", min_val=0.5, max_val=3.0, unit="x"),
    SettingMeta("speed_ar", "voices", "advanced", "float", "Per-language Arabic playback speed", min_val=0.5, max_val=3.0, unit="x"),
    SettingMeta("custom_voice", "voices", "advanced", "str", "Optional custom voice override"),
    SettingMeta("piper_model_en", "voices", "advanced", "str", "Path to local Piper ONNX model (English)"),
    SettingMeta("piper_model_de", "voices", "advanced", "str", "Path to local Piper ONNX model (German)"),
    SettingMeta("piper_model_ar", "voices", "advanced", "str", "Path to local Piper ONNX model (Arabic)"),
    SettingMeta("kokoro_model_path", "voices", "advanced", "str", "Custom directory for Kokoro-82M model files"),

    # Pacing & Filters
    SettingMeta("pause_pacing", "reading", "basic", "enum", "Natural breath rhythm between sentences/paragraphs",
                choices=("tight", "natural", "relaxed")),
    SettingMeta("pause_punctuation", "reading", "basic", "bool", "Insert extra pause gaps on punctuation"),
    SettingMeta("pause_delay", "reading", "basic", "int", "Extra punctuation pause duration", min_val=0, max_val=2000, unit="ms"),
    SettingMeta("filter_markdown", "reading", "basic", "bool", "Strip Markdown formatting, links, and tables"),
    SettingMeta("filter_urls", "reading", "basic", "bool", "Skip raw HTTP/HTTPS URLs when reading"),
    SettingMeta("code_block_mode", "reading", "basic", "enum", "How to handle fenced code blocks",
                choices=("read", "announce", "skip")),
    SettingMeta("skip_citations", "reading", "basic", "bool", "Skip inline academic citations like [1] or (Smith, 2024)"),
    SettingMeta("skip_footnotes_captions", "reading", "basic", "bool", "Skip Figure/Table captions and footnote lines"),
    SettingMeta("adaptive_prosody", "reading", "basic", "bool", "Adjust phrasing & emphasis for natural cadence"),
    SettingMeta("skip_code", "reading", "advanced", "bool", "Legacy toggle to skip fenced code blocks"),
    SettingMeta("pdf_margin_crop_pct", "reading", "advanced", "int", "Crop top/bottom PDF headers & footers", min_val=0, max_val=25, unit="%"),
    SettingMeta("replace_symbols", "reading", "advanced", "bool", "Speak math/comparison symbols as words"),
    SettingMeta("use_lexicon", "reading", "advanced", "bool", "Apply custom pronunciation lexicon"),
    SettingMeta("ocr_restore_punctuation", "reading", "advanced", "bool", "Restore missing punctuation on OCR captures"),
    SettingMeta("first_chunk_max", "reading", "advanced", "int", "Max characters in fast first chunk", min_val=60, max_val=400, unit="chars"),
    SettingMeta("max_segment_chars", "reading", "advanced", "int", "Max characters per subsequent audio segment", min_val=100, max_val=800, unit="chars"),

    # Subtitles (CC)
    SettingMeta("subtitles_enabled", "subtitles", "basic", "bool", "Show cinema-style live captions while speaking"),
    SettingMeta("subtitles_auto_show", "subtitles", "basic", "bool", "Automatically show subtitles whenever playback starts"),
    SettingMeta("subtitles_width_percent", "subtitles", "basic", "int", "Subtitle strip width relative to screen", min_val=40, max_val=95, unit="%"),
    SettingMeta("subtitles_font_size", "subtitles", "basic", "int", "Subtitle text font size", min_val=10, max_val=36, unit="px"),
    SettingMeta("subtitles_position", "subtitles", "basic", "str", "Anchor placement (bottom_center, top_center, custom)"),
    SettingMeta("subtitles_karaoke", "subtitles", "basic", "bool", "Highlight words live in sync with speech"),
    SettingMeta("subtitles_click_through", "subtitles", "basic", "bool", "Pass mouse clicks through captions (locked)"),
    SettingMeta("subtitles_text_color", "subtitles", "advanced", "str", "Subtitle foreground hex color"),
    SettingMeta("subtitles_bg_color", "subtitles", "advanced", "str", "Subtitle background hex color"),
    SettingMeta("subtitles_bg_opacity", "subtitles", "advanced", "float", "Subtitle backdrop opacity", min_val=0.10, max_val=1.00),

    # Floating Player (HUD)
    SettingMeta("show_hud", "hud", "basic", "bool", "Show floating mini-player HUD during playback"),
    SettingMeta("hud_workflow_mode", "hud", "basic", "enum", "Floating player presentation mode",
                choices=("standard", "unobtrusive", "edge_peek", "idle_orb")),
    SettingMeta("hud_view_mode", "hud", "basic", "enum", "Floating player density", choices=("compact", "comfortable")),
    SettingMeta("hud_opacity", "hud", "basic", "float", "Active floating player opacity", min_val=0.20, max_val=1.00),
    SettingMeta("ui_theme", "hud", "basic", "enum", "HUD and Settings Studio color theme", choices=("auto", "dark", "light")),
    SettingMeta("replay_at_end", "hud", "basic", "bool", "Keep player ready for instant replay at end"),
    SettingMeta("hud_unobtrusive_opacity", "hud", "advanced", "float", "Opacity in unobtrusive (ghost) mode", min_val=0.10, max_val=0.85),
    SettingMeta("hud_idle_orb_enabled", "hud", "advanced", "bool", "Show quick-action corner orb while idle"),
    SettingMeta("hud_idle_orb_corner", "hud", "advanced", "enum", "Screen corner for idle orb",
                choices=("bottom_left", "bottom_right", "top_left", "top_right")),
    SettingMeta("hud_idle_fading_enabled", "hud", "advanced", "bool", "Fade HUD when mouse is away"),
    SettingMeta("hud_idle_opacity", "hud", "advanced", "float", "Faded idle HUD opacity", min_val=0.05, max_val=1.00),
    SettingMeta("hud_idle_timeout_sec", "hud", "advanced", "int", "Seconds before HUD fades when idle", min_val=1, max_val=60, unit="s"),
    SettingMeta("jump_backward_sec", "hud", "advanced", "int", "Seconds to skip backward", min_val=1, max_val=120, unit="s"),
    SettingMeta("jump_forward_sec", "hud", "advanced", "int", "Seconds to skip forward", min_val=1, max_val=120, unit="s"),

    # Audio & System
    SettingMeta("duck_background_audio", "system", "basic", "bool", "Lower other apps' volume while speaking"),
    SettingMeta("duck_volume_percent", "system", "basic", "int", "Background audio volume while ducked", min_val=5, max_val=90, unit="%"),
    SettingMeta("auto_pause_bluetooth", "system", "basic", "bool", "Auto-pause speech when Bluetooth headphones disconnect"),
    SettingMeta("voice_clarity_eq", "system", "basic", "bool", "Apply voice presence EQ & compressor filter in mpv"),
    SettingMeta("battery_saver", "system", "basic", "bool", "Reduce background prefetch concurrency on battery"),
    SettingMeta("translate_enabled", "translation", "basic", "bool", "Translate text before synthesizing speech"),
    SettingMeta("translate_provider", "translation", "basic", "enum", "Translation backend", choices=("google", "deepl", "libre")),
    SettingMeta("translate_from", "translation", "advanced", "str", "Source language (auto, en, ar, de, ...)"),
    SettingMeta("translate_to", "translation", "basic", "str", "Target translation language code (e.g. en, de, ar)"),
    SettingMeta("translate_api_key", "translation", "advanced", "secret", "API key for translation provider (stored in keyring)"),
    SettingMeta("crossfade_audio", "system", "advanced", "bool", "Crossfade audio segment transitions"),
    SettingMeta("crossfade_duration", "system", "advanced", "int", "Audio crossfade duration", min_val=10, max_val=200, unit="ms"),
    SettingMeta("speed_pitch_compensation", "system", "advanced", "bool", "Preserve natural voice pitch at high playback speeds"),
    SettingMeta("sleep_timer_minutes", "system", "advanced", "int", "Default sleep timer duration (0 = off)", min_val=0, max_val=240, unit="min"),
    SettingMeta("encrypt_audio_cache", "system", "advanced", "bool", "Encrypt cached audio files on disk"),
    SettingMeta("openai_api_enabled", "system", "advanced", "bool", "Expose local OpenAI-compatible /v1/audio/speech server"),
    SettingMeta("openai_api_port", "system", "advanced", "int", "Local OpenAI-compatible API port", min_val=1024, max_val=65535),
    SettingMeta("auto_scroll_window", "system", "advanced", "bool", "Gently scroll active reader window while speaking"),
    SettingMeta("obsidian_vault", "system", "advanced", "str", "Obsidian vault name for saved reading notes"),
    SettingMeta("obsidian_folder", "system", "advanced", "str", "Folder inside Obsidian vault for notes"),
    SettingMeta("anki_deck", "system", "advanced", "str", "Target Anki deck name"),
    SettingMeta("anki_model", "system", "advanced", "str", "Target Anki note model"),
)


def _build_settings_catalog() -> list[SettingMeta]:
    catalog = list(_CURATED_SETTINGS)
    seen = {m.key for m in catalog}
    for key in TTSSettingsStore.DEFAULTS:
        if key in seen:
            continue
        default_val = str(TTSSettingsStore.DEFAULTS[key])
        if key.startswith("subtitles_"):
            sec = "subtitles"
        elif key.startswith("hud_") or key.startswith("transcript_"):
            sec = "hud"
        elif key.startswith("translate_"):
            sec = "translation"
        elif key.startswith(("voice_", "rate_", "speed_")):
            sec = "voices"
        else:
            sec = "system"
        kind = "bool" if default_val in ("yes", "no") else "str"
        desc = key.replace("_", " ").capitalize()
        catalog.append(SettingMeta(key=key, section=sec, level="advanced", kind=kind, description=desc))
    return catalog


SETTINGS_CATALOG: list[SettingMeta] = _build_settings_catalog()
SETTINGS_BY_KEY: dict[str, SettingMeta] = {m.key: m for m in SETTINGS_CATALOG}

SECTION_DISPLAY_NAMES = {
    "voices": "Voices & Engine",
    "reading": "Pacing & Filters",
    "subtitles": "Subtitles (CC)",
    "hud": "Floating Player (HUD)",
    "system": "Audio & System",
    "translation": "Translation",
}


def _resolve_setting_key(raw_key: str) -> tuple[str | None, list[str]]:
    """Resolve canonical or legacy setting key; return (key, close_matches)."""
    k = raw_key.strip().lower().replace("-", "_")
    if k in TTSSettingsStore.DEFAULTS:
        return (k, [])
    if k in TTSSettingsStore.LEGACY_KEY_MAP:
        return (TTSSettingsStore.LEGACY_KEY_MAP[k], [])
    all_keys = sorted(set(TTSSettingsStore.DEFAULTS.keys()) | set(TTSSettingsStore.LEGACY_KEY_MAP.keys()))
    matches = difflib.get_close_matches(k, all_keys, n=3, cutoff=0.45)
    return (None, matches)


def _validate_setting_value(key: str, raw_val: str) -> tuple[str | None, str | None]:
    """Validate user input for `config set`; returns (normalized_value, error_message)."""
    meta = SETTINGS_BY_KEY.get(key)
    val = raw_val.strip()
    if meta is None:
        return (val, None)

    if meta.kind == "bool":
        low = val.lower()
        if low in BOOL_TRUE:
            return ("yes", None)
        if low in BOOL_FALSE:
            return ("no", None)
        return (None, f"Expected boolean (yes/no, on/off, true/false) for '{key}', got '{raw_val}'.")

    if meta.kind == "enum":
        low = val.lower()
        if low in meta.choices:
            return (low, None)
        return (None, f"Invalid value '{raw_val}' for '{key}'. Choose one of: {', '.join(meta.choices)}.")

    if meta.kind == "int":
        try:
            num = int(val)
        except ValueError:
            return (None, f"Expected integer for '{key}', got '{raw_val}'.")
        if meta.min_val is not None and num < meta.min_val:
            return (None, f"Value for '{key}' must be >= {int(meta.min_val)} (got {num}).")
        if meta.max_val is not None and num > meta.max_val:
            return (None, f"Value for '{key}' must be <= {int(meta.max_val)} (got {num}).")
        return (str(num), None)

    if meta.kind == "float":
        cleaned = val.rstrip("xX")
        try:
            num_f = float(cleaned)
        except ValueError:
            return (None, f"Expected number for '{key}', got '{raw_val}'.")
        if meta.min_val is not None and num_f < meta.min_val:
            return (None, f"Value for '{key}' must be >= {meta.min_val:g} (got {num_f:g}).")
        if meta.max_val is not None and num_f > meta.max_val:
            return (None, f"Value for '{key}' must be <= {meta.max_val:g} (got {num_f:g}).")
        return (str(round(num_f, 2)), None)

    if meta.kind == "rate":
        if not re.match(r"^[+-]?\d+%?$", val):
            return (None, f"Expected percentage rate like '+20%' or '-10%' for '{key}', got '{raw_val}'.")
        num_r = int(val.rstrip("%"))
        if num_r < -50 or num_r > 100:
            return (None, f"Rate for '{key}' must be between -50% and +100% (got {num_r}%).")
        return (f"+{num_r}%" if num_r >= 0 else f"{num_r}%", None)

    if meta.kind == "pitch":
        if not re.match(r"^[+-]?\d+(?:Hz|%)?$", val, re.IGNORECASE):
            return (None, f"Expected pitch like '+0Hz' or '-2Hz' for '{key}', got '{raw_val}'.")
        return (val, None)

    return (val, None)


def _display_setting_val(key: str, val: str) -> str:
    meta = SETTINGS_BY_KEY.get(key)
    if meta and meta.kind == "secret":
        return "***set***" if val else "(empty)"
    if val == "":
        return "(empty)"
    if meta and meta.unit:
        if meta.unit == "x":
            return f"{val}x"
        if meta.unit == "%":
            return f"{val}%"
        return f"{val} {meta.unit}"
    return val


# ── Low-Level Socket & Runtime Helpers ────────────────────────────────────────

def _mpv_ipc(cmd: list[Any], timeout: float = 0.35) -> dict[str, Any] | None:
    """Send a single JSON IPC command to mpv.sock and wait for its matching reply."""
    sock_path = get_mpv_socket_path()
    if not os.path.exists(sock_path):
        return None
    req_id = int(time.monotonic() * 1000) & 0x7FFFFFFF
    payload = (json.dumps({"command": cmd, "request_id": req_id}) + "\n").encode("utf-8")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(sock_path)
            s.sendall(payload)
            buf = b""
            deadline = time.monotonic() + timeout
            while True:
                while b"\n" in buf:
                    line_b, buf = buf.split(b"\n", 1)
                    line = line_b.decode("utf-8", errors="ignore").strip()
                    if not line:
                        continue
                    try:
                        msg = json.loads(line)
                    except Exception:
                        continue
                    if not isinstance(msg, dict) or "event" in msg:
                        continue
                    if "request_id" in msg and msg["request_id"] != req_id:
                        continue
                    if "error" in msg:
                        return msg
                rem = deadline - time.monotonic()
                if rem <= 0:
                    return None
                s.settimeout(max(0.02, rem))
                chunk = s.recv(4096)
                if not chunk:
                    return None
                buf += chunk
    except OSError:
        return None


def _mpv_get(prop: str, default: Any = None) -> Any:
    res = _mpv_ipc(["get_property", prop])
    if res and res.get("error") == "success":
        return res.get("data", default)
    return default


def _mpv_set(prop: str, value: Any) -> bool:
    res = _mpv_ipc(["set_property", prop, value])
    return bool(res and res.get("error") == "success")


def _send_hud_ipc(action: str, timeout: float = 1.2) -> bool:
    """Send an action command to $RUNTIME_DIR/hud.sock."""
    sock_path = get_hud_socket_path()
    if not action or not os.path.exists(sock_path):
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(sock_path)
            s.sendall((json.dumps({"action": action.strip()}) + "\n").encode("utf-8"))
            resp = s.recv(1024).decode("utf-8", errors="ignore").strip()
            if resp:
                return bool(json.loads(resp.splitlines()[0]).get("ok"))
    except Exception:
        return False
    return False


def _probe_unix_socket(sock_path: str, ping_payload: bytes | None = None, timeout: float = 0.4) -> tuple[bool, str]:
    if not os.path.exists(sock_path):
        return (False, "not listening")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(sock_path)
            if ping_payload:
                s.sendall(ping_payload)
                resp = s.recv(512).decode("utf-8", errors="ignore").strip()
                return (True, "listening" if resp else "listening")
            return (True, "listening")
    except OSError:
        return (False, "stale / unresponsive")


def _systemd_unit_states(unit: str = DAEMON_UNIT) -> tuple[str, str]:
    exe = shutil.which("systemctl")
    if not exe:
        return ("unknown", "unknown")
    out: list[str] = []
    for verb in ("is-active", "is-enabled"):
        try:
            res = subprocess.run(
                [exe, "--user", verb, unit],
                check=False,
                timeout=2.0,
                capture_output=True,
                text=True,
            )
            txt = res.stdout.strip()
            out.append(txt or ("active" if res.returncode == 0 else "inactive"))
        except (OSError, subprocess.SubprocessError):
            out.append("unknown")
    return (out[0], out[1])


def _daemon_process_running() -> bool:
    try:
        res = subprocess.run(
            ["pgrep", "-f", "tts-daemon.py"],
            check=False,
            timeout=1.5,
            capture_output=True,
            text=True,
        )
        return res.returncode == 0 and bool(res.stdout.strip())
    except OSError:
        return False


def _read_status_file() -> str:
    try:
        return Path(get_status_path()).read_text(encoding="utf-8").strip().upper() or "IDLE"
    except OSError:
        return "IDLE"


def _write_status_file(state: str) -> None:
    try:
        atomic_write_text(get_status_path(), f"{state.strip().upper()}\n", mode=0o600)
    except OSError:
        pass


def _read_queue_mode() -> bool:
    try:
        val = Path(get_queue_mode_path()).read_text(encoding="utf-8").strip().lower()
        return val in BOOL_TRUE
    except OSError:
        return False


def _write_queue_mode(enabled: bool) -> None:
    atomic_write_text(get_queue_mode_path(), "on\n" if enabled else "off\n", mode=0o600)


def _pid_alive(pid_path: str) -> bool:
    try:
        raw = Path(pid_path).read_text(encoding="utf-8").strip()
        if not raw.isdigit():
            return False
        os.kill(int(raw), 0)
        return True
    except OSError:
        return False


def _cache_stats() -> tuple[int, int]:
    """Return (file_count, total_bytes) for ~/.cache/speak-aloud."""
    if not CACHE_DIR.is_dir():
        return (0, 0)
    count = 0
    total = 0
    try:
        for root, _dirs, files in os.walk(CACHE_DIR):
            for fname in files:
                fp = os.path.join(root, fname)
                try:
                    total += os.path.getsize(fp)
                    count += 1
                except OSError:
                    pass
    except OSError:
        pass
    return (count, total)


def _collect_playback_state(settings: dict[str, str]) -> dict[str, Any]:
    """Gather live playback state from status file, manifest.json, and mpv.sock."""
    raw_status = _read_status_file()
    mpv_alive = os.path.exists(get_mpv_socket_path()) and (_mpv_get("pid") is not None)
    speak_alive = _pid_alive(get_pid_path())

    title = ""
    chunk_durations: list[float] = []
    chunk_pauses: list[float] = []
    work_dir = Path(get_work_dir())
    manifest_path = work_dir / "manifest.json"
    if manifest_path.is_file():
        try:
            m = json.loads(manifest_path.read_text(encoding="utf-8"))
            title = str(m.get("title") or "").strip()
            chunks = m.get("chunks") or []
            for idx, ch in enumerate(chunks):
                dur = float(ch.get("est_duration", 2.0) or 2.0)
                dur_file = work_dir / f"seg_{idx:03d}.dur"
                if dur_file.is_file():
                    try:
                        d_val = float(dur_file.read_text(encoding="utf-8").strip())
                        if d_val > 0:
                            dur = d_val
                    except ValueError:
                        pass
                chunk_durations.append(max(0.1, dur))
                pause_s = 0.0 if idx == len(chunks) - 1 else max(0.0, float(ch.get("pause_after_ms", 0) or 0) / 1000.0)
                chunk_pauses.append(pause_s)
        except Exception:
            pass

    elapsed = 0.0
    total = sum(chunk_durations) + sum(chunk_pauses)
    speed = float(settings.get("global_speed", "1.0") or "1.0")
    paused = False
    eof = False
    state = raw_status

    if mpv_alive:
        paused = bool(_mpv_get("pause", False))
        eof = bool(_mpv_get("eof-reached", False))
        mpv_speed = _mpv_get("speed")
        if isinstance(mpv_speed, (int, float)) and mpv_speed > 0:
            speed = round(float(mpv_speed), 2)
        t_pos = _mpv_get("time-pos")
        m_dur = _mpv_get("duration")
        cur_path = str(_mpv_get("path", "") or "")
        if isinstance(t_pos, (int, float)):
            if "full.mp3" in cur_path or not chunk_durations:
                elapsed = max(0.0, float(t_pos))
                if isinstance(m_dur, (int, float)) and m_dur > 0:
                    total = float(m_dur)
            else:
                seg_idx = 0
                m_seg = re.search(r"seg_(\d+)\.mp3", cur_path)
                if m_seg:
                    seg_idx = int(m_seg.group(1))
                else:
                    m_idx = re.search(r"[?&]idx=(\d+)", cur_path)
                    if m_idx:
                        seg_idx = int(m_idx.group(1))
                prior = sum(chunk_durations[:seg_idx]) + sum(chunk_pauses[:seg_idx])
                elapsed = max(0.0, prior + float(t_pos))
                if total <= 0 and isinstance(m_dur, (int, float)):
                    total = float(m_dur)
        if eof:
            state = "IDLE"
            if total > 0:
                elapsed = total
        elif paused:
            state = "PAUSED"
        else:
            state = "PLAYING"
    elif raw_status in ("PLAYING", "PAUSED", "GENERATING", "RETRYING") and not speak_alive:
        state = "IDLE"

    return {
        "state": state,
        "mpv_active": mpv_alive,
        "eof_ready": mpv_alive and eof,
        "title": title,
        "elapsed": round(elapsed, 2),
        "total": round(total, 2),
        "speed": speed,
        "chunks": len(chunk_durations),
    }


def _collect_dashboard_data() -> dict[str, Any]:
    store = TTSSettingsStore()
    settings = store.load()
    playback = _collect_playback_state(settings)
    q_state = load_queue_state()
    q_mode = _read_queue_mode()

    svc_active, svc_enabled = _systemd_unit_states(DAEMON_UNIT)
    proc_running = _daemon_process_running()
    synth_ok, synth_detail = _probe_unix_socket(get_synth_socket_path(), b'{"action":"ping"}\n')
    hud_ok, hud_detail = _probe_unix_socket(get_hud_socket_path())
    cache_files, cache_bytes = _cache_stats()

    attention: list[dict[str, str]] = []
    if svc_active != "active" and not proc_running:
        attention.append({
            "issue": "Background daemon (speak-aloud-daemon.service) is not running",
            "fix": "speak-aloud services start",
        })
    elif not synth_ok or not hud_ok:
        broken = [n for n, ok in (("synth.sock", synth_ok), ("hud.sock", hud_ok)) if not ok]
        attention.append({
            "issue": f"Daemon socket(s) unreachable: {', '.join(broken)}",
            "fix": "speak-aloud services restart  (or: speak-aloud doctor --fix)",
        })

    for bin_name in ("mpv", "edge-tts"):
        if not shutil.which(bin_name):
            attention.append({
                "issue": f"Required binary missing from PATH: {bin_name}",
                "fix": f"Run {SCRIPT_DIR / 'install.sh'} or install '{bin_name}'",
            })

    if os.path.isfile(SETTINGS_JSON_PATH):
        try:
            with open(SETTINGS_JSON_PATH, "r", encoding="utf-8") as sf:
                raw_s = json.load(sf)
            if not isinstance(raw_s, dict):
                raise ValueError("not a JSON object")
        except Exception as exc:
            attention.append({
                "issue": f"Settings file {SETTINGS_JSON_PATH} is corrupt ({exc})",
                "fix": "speak-aloud doctor",
            })

    return {
        "version": __version__,
        "hostname": socket.gethostname(),
        "timestamp": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M"),
        "playback": playback,
        "voices": {
            "engine": settings.get("en_engine", "auto"),
            "engine_label": ENGINE_LABELS.get(settings.get("en_engine", "auto"), settings.get("en_engine", "auto")),
            "voice_en": settings.get("voice_en", ""),
            "voice_de": settings.get("voice_de", ""),
            "voice_ar": settings.get("voice_ar", ""),
            "supertonic_voice": settings.get("supertonic_voice", "F1"),
            "kokoro_voice": settings.get("kokoro_voice", "af_heart"),
            "pause_pacing": settings.get("pause_pacing", "natural"),
            "pause_punctuation": settings.get("pause_punctuation", "no") == "yes",
            "pause_delay": int(settings.get("pause_delay", "150") or "150"),
        },
        "subtitles": {
            "enabled": settings.get("subtitles_enabled", "no") == "yes",
            "width_percent": int(settings.get("subtitles_width_percent", "80") or "80"),
            "font_size": int(settings.get("subtitles_font_size", "16") or "16"),
            "position": settings.get("subtitles_position", "bottom_center"),
            "karaoke": settings.get("subtitles_karaoke", "yes") == "yes",
            "click_through": settings.get("subtitles_click_through", "yes") == "yes",
            "auto_show": settings.get("subtitles_auto_show", "no") == "yes",
        },
        "queue": {
            "mode": q_mode,
            "count": len(q_state.get("items", [])),
            "current_index": q_state.get("current_index", -1),
            "hud_workflow_mode": settings.get("hud_workflow_mode", "standard"),
        },
        "daemon": {
            "unit": DAEMON_UNIT,
            "systemd_active": svc_active,
            "systemd_enabled": svc_enabled,
            "process_running": proc_running,
            "synth_sock": {"ok": synth_ok, "detail": synth_detail, "path": get_synth_socket_path()},
            "hud_sock": {"ok": hud_ok, "detail": hud_detail, "path": get_hud_socket_path()},
            "cache_files": cache_files,
            "cache_bytes": cache_bytes,
            "cache_human": _fmt_bytes(cache_bytes),
        },
        "attention": attention,
    }


def _format_dashboard(data: dict[str, Any], pal: _Palette) -> str:
    pb = data["playback"]
    vc = data["voices"]
    sub = data["subtitles"]
    qu = data["queue"]
    dm = data["daemon"]
    attention = data["attention"]

    lines: list[str] = [
        f"{pal.bold('speak-aloud')}  ·  {data['hostname']}  ·  {data['timestamp']}",
        "",
    ]

    # Playback
    lines.append(_section_header("Playback", pal))
    st = pb["state"]
    if st == "PLAYING":
        st_lbl = pal.green("● Playing")
    elif st == "PAUSED":
        st_lbl = pal.yellow("● Paused")
    elif st in ("GENERATING", "RETRYING"):
        st_lbl = pal.cyan(f"● {st.capitalize()}")
    else:
        st_lbl = pal.dim("○ Idle") + (pal.dim(" (replay ready)") if pb.get("eof_ready") else "")
    lines.append(f"  {'State':18s}  {st_lbl}")
    if pb.get("title"):
        t_clean = pb["title"][:52] + ("…" if len(pb["title"]) > 52 else "")
        lines.append(f"  {'Title':18s}  {t_clean}")
    if st in ("PLAYING", "PAUSED") or (pb.get("eof_ready") and pb["total"] > 0):
        tot = max(0.01, float(pb["total"]))
        frac = min(1.0, float(pb["elapsed"]) / tot)
        pct = int(round(frac * 100))
        lines.append(
            f"  {'Progress':18s}  {_bar(frac, 20)}  {_fmt_time(pb['elapsed'])} / {_fmt_time(pb['total'])} ({pct}%)"
        )
    else:
        lines.append(f"  {'Progress':18s}  {pal.dim(_bar(0.0, 20) + '  --:-- / --:--')}")
    lines.append(f"  {'Speed':18s}  {pb['speed']:.2g}x")
    lines.append("")

    # Voices & Engine
    lines.append(_section_header("Voices & Engine", pal))
    eng_lbl = vc["engine_label"]
    if vc["engine"] == "supertonic":
        eng_lbl += f" (voice {vc['supertonic_voice']})"
    elif vc["engine"] == "kokoro":
        eng_lbl += f" (voice {vc['kokoro_voice']})"
    lines.append(f"  {'Engine':18s}  {pal.bold(eng_lbl)}")
    lines.append(f"  {'English (EN)':18s}  {vc['voice_en']}")
    lines.append(f"  {'German (DE)':18s}  {vc['voice_de']}")
    lines.append(f"  {'Arabic (AR)':18s}  {vc['voice_ar']}")
    punct_txt = f"punctuation +{vc['pause_delay']}ms" if vc["pause_punctuation"] else "punctuation pauses off"
    lines.append(f"  {'Pause pacing':18s}  {vc['pause_pacing']} · {punct_txt}")
    lines.append("")

    # Subtitles & Queue
    lines.append(_section_header("Subtitles & Queue", pal))
    sub_state = pal.green("On") if sub["enabled"] else pal.dim("Off")
    lock_txt = "locked" if sub["click_through"] else "unlocked"
    lines.append(
        f"  {'Subtitles (CC)':18s}  {sub_state}  (width {sub['width_percent']}% · {sub['font_size']}px · {lock_txt})"
    )
    qm_state = pal.green("On") if qu["mode"] else pal.dim("Off")
    lines.append(f"  {'Queue mode':18s}  {qm_state}  ({qu['count']} item(s) queued)")
    lines.append(f"  {'HUD workflow':18s}  {qu['hud_workflow_mode']}")
    lines.append("")

    # Daemon & Audio
    lines.append(_section_header("Daemon & Audio", pal))
    d_running = dm["systemd_active"] == "active" or dm["process_running"]
    d_dot = pal.green("●") if d_running else pal.red("○")
    if dm["systemd_active"] == "active":
        d_txt = f"active, {dm['systemd_enabled']} ({dm['unit']})"
    elif dm["process_running"]:
        d_txt = f"running (manual process; systemd {dm['systemd_active']})"
    else:
        d_txt = f"{dm['systemd_active']}, {dm['systemd_enabled']} ({dm['unit']})"
    lines.append(f"  {d_dot} {'Daemon':16s}  {d_txt}")

    s_dot = pal.green("●") if dm["synth_sock"]["ok"] else pal.yellow("○")
    h_dot = pal.green("●") if dm["hud_sock"]["ok"] else pal.yellow("○")
    lines.append(
        f"  {s_dot} {'synth.sock':16s}  {dm['synth_sock']['detail']}   "
        f"{h_dot} hud.sock: {dm['hud_sock']['detail']}"
    )
    lines.append(f"  {'Audio cache':18s}  {dm['cache_human']} ({dm['cache_files']} files in ~/.cache/speak-aloud)")
    lines.append("")

    if attention:
        lines.append(_section_header("Needs attention", pal))
        for item in attention:
            lines.append(f"  {pal.yellow('●')} {item['issue']}")
            lines.append(f"      -> Fix: {item['fix']}")
        lines.append("")

    lines.append(pal.dim("More: speak-aloud help · read · cc · config · gui · doctor"))
    return "\n".join(lines)


# ── Command Handlers ──────────────────────────────────────────────────────────

def _cmd_status(args: argparse.Namespace) -> int:
    data = _collect_dashboard_data()
    if args.json:
        print(json.dumps(data, indent=2))
        return 0
    pal = _make_palette(args.no_color)
    print(_format_dashboard(data, pal))
    return 0


def _run_speak_sh(cmd_args: list[str], as_json: bool = False) -> int:
    speak_sh = SCRIPT_DIR / "speak.sh"
    if not speak_sh.is_file():
        print(f"Error: speak.sh not found at {speak_sh}", file=sys.stderr)
        return 1
    try:
        if as_json:
            res = subprocess.run(
                ["bash", str(speak_sh), *cmd_args],
                check=False,
                capture_output=True,
                text=True,
            )
            payload = {
                "ok": res.returncode == 0,
                "returncode": res.returncode,
                "stderr": res.stderr.strip(),
            }
            print(json.dumps(payload, indent=2))
            return int(res.returncode)
        res = subprocess.run(["bash", str(speak_sh), *cmd_args], check=False)
        return int(res.returncode)
    except KeyboardInterrupt:
        print()
        return 0


def _cmd_read(args: argparse.Namespace) -> int:
    speak_args: list[str] = []
    if args.queue:
        speak_args.append("--queue")
    if args.summarize:
        speak_args.append("--summarize")
    if args.generate_only:
        speak_args.append("--generate-only")
    if args.speed is not None:
        raw_spd = str(args.speed).strip().rstrip("xX")
        try:
            spd = float(raw_spd)
        except ValueError:
            print(f"Error: invalid speed '{args.speed}'. Expected a number between 0.25 and 3.0.", file=sys.stderr)
            return 2
        if not (0.25 <= spd <= 3.0):
            print(f"Error: speed {spd:g} out of range (0.25 - 3.0).", file=sys.stderr)
            return 2
        speak_args.extend(["--speed", f"{spd:g}"])
    if args.lang:
        lang = args.lang.strip().lower()
        if lang not in ("auto", "en", "ar", "de"):
            print(f"Error: unsupported language '{args.lang}'. Use: auto, en, de, ar.", file=sys.stderr)
            return 2
        speak_args.extend(["--source-lang", lang])
    if args.page is not None:
        if args.page < 1:
            print("Error: --page must be >= 1.", file=sys.stderr)
            return 2
        speak_args.extend(["--page", str(args.page)])
    if args.output:
        speak_args.extend(["--output", str(Path(args.output).expanduser())])

    tokens: list[str] = list(args.target or [])
    if len(tokens) == 1:
        tok = tokens[0]
        if tok == "-":
            text = sys.stdin.read()
            if not text.strip():
                print("Error: stdin is empty.", file=sys.stderr)
                return 1
            speak_args.extend(["--text", text])
        elif re.match(r"^https?://", tok, re.IGNORECASE):
            speak_args.extend(["--url", tok])
        else:
            cand = Path(tok).expanduser()
            if cand.is_file():
                if cand.suffix.lower() in IMAGE_EXTS:
                    speak_args.extend(["--ocr-image", str(cand.resolve())])
                else:
                    speak_args.extend(["--file", str(cand.resolve())])
            else:
                speak_args.extend(["--text", tok])
    elif len(tokens) > 1:
        speak_args.extend(["--text", " ".join(tokens)])

    return _run_speak_sh(speak_args, as_json=args.json)


def _cmd_pause(args: argparse.Namespace) -> int:
    if _mpv_get("pid") is None:
        if args.json:
            print(json.dumps({"ok": False, "state": "IDLE", "error": "not_playing"}))
        else:
            print("Nothing is currently playing.", file=sys.stderr)
        return 1
    already = bool(_mpv_get("pause", False))
    if not already:
        _mpv_set("pause", True)
    _write_status_file("PAUSED")
    if args.json:
        print(json.dumps({"ok": True, "state": "PAUSED", "already_paused": already}))
    else:
        print("Playback already paused." if already else "Paused playback.")
    return 0


def _cmd_resume(args: argparse.Namespace) -> int:
    if _mpv_get("pid") is None:
        if args.json:
            print(json.dumps({"ok": False, "state": "IDLE", "error": "not_playing"}))
        else:
            print("Nothing is active to resume.", file=sys.stderr)
        return 1
    eof = bool(_mpv_get("eof-reached", False))
    if eof:
        pl_pos = _mpv_get("playlist-pos", 0)
        if isinstance(pl_pos, int) and pl_pos > 0:
            _mpv_set("playlist-pos", 0)
            time.sleep(0.05)
        _mpv_ipc(["seek", 0, "absolute"])
    _mpv_set("pause", False)
    _write_status_file("PLAYING")
    if args.json:
        print(json.dumps({"ok": True, "state": "PLAYING", "replayed": eof}))
    else:
        print("Resumed playback from start." if eof else "Resumed playback.")
    return 0


def _cmd_toggle(args: argparse.Namespace) -> int:
    if _mpv_get("pid") is None:
        if args.json:
            print(json.dumps({"ok": False, "state": "IDLE", "error": "not_playing"}))
        else:
            print("Nothing is currently playing.", file=sys.stderr)
        return 1
    eof = bool(_mpv_get("eof-reached", False))
    if eof:
        pl_pos = _mpv_get("playlist-pos", 0)
        if isinstance(pl_pos, int) and pl_pos > 0:
            _mpv_set("playlist-pos", 0)
            time.sleep(0.05)
        _mpv_ipc(["seek", 0, "absolute"])
        _mpv_set("pause", False)
        _write_status_file("PLAYING")
        new_state = "PLAYING"
        msg = "Replaying from start."
    else:
        was_paused = bool(_mpv_get("pause", False))
        new_paused = not was_paused
        _mpv_set("pause", new_paused)
        new_state = "PAUSED" if new_paused else "PLAYING"
        _write_status_file(new_state)
        msg = "Paused playback." if new_paused else "Resumed playback."
    if args.json:
        print(json.dumps({"ok": True, "state": new_state}))
    else:
        print(msg)
    return 0


def _cmd_stop(args: argparse.Namespace) -> int:
    stop_sh = SCRIPT_DIR / "speak-stop.sh"
    if stop_sh.is_file():
        subprocess.run(["bash", str(stop_sh)], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        _mpv_ipc(["quit"])
        _write_status_file("IDLE")
    if args.json:
        print(json.dumps({"ok": True, "state": "IDLE"}))
    else:
        print("Stopped playback.")
    return 0


def _cmd_replay(args: argparse.Namespace) -> int:
    if _mpv_get("pid") is None:
        if args.json:
            print(json.dumps({"ok": False, "error": "no_session"}))
        else:
            print("No active or finished playback session to replay.", file=sys.stderr)
        return 1
    pl_pos = _mpv_get("playlist-pos", 0)
    if isinstance(pl_pos, int) and pl_pos > 0:
        _mpv_set("playlist-pos", 0)
        time.sleep(0.05)
    _mpv_ipc(["seek", 0, "absolute"])
    _mpv_set("pause", False)
    _write_status_file("PLAYING")
    if args.json:
        print(json.dumps({"ok": True, "state": "PLAYING"}))
    else:
        print("Replaying from the beginning.")
    return 0


def _cmd_seek(args: argparse.Namespace) -> int:
    raw = str(args.offset).strip().rstrip("sS")
    try:
        delta = float(raw)
    except ValueError:
        print(f"Error: invalid seek offset '{args.offset}'. Examples: +15, -10, 5", file=sys.stderr)
        return 2
    if _mpv_get("pid") is None:
        if args.json:
            print(json.dumps({"ok": False, "error": "not_playing"}))
        else:
            print("Nothing is currently playing.", file=sys.stderr)
        return 1
    res = _mpv_ipc(["seek", delta, "relative"])
    if not res or res.get("error") != "success":
        print("Error: mpv rejected seek command.", file=sys.stderr)
        return 1
    time.sleep(0.05)
    pos = _mpv_get("time-pos", 0.0) or 0.0
    dur = _mpv_get("duration", 0.0) or 0.0
    sign = "+" if delta >= 0 else ""
    if args.json:
        print(json.dumps({"ok": True, "delta": delta, "time_pos": round(float(pos), 2), "duration": round(float(dur), 2)}))
    else:
        pos_txt = f"{_fmt_time(float(pos))} / {_fmt_time(float(dur))}" if dur else _fmt_time(float(pos))
        print(f"Seeked {sign}{delta:g}s -> {pos_txt}")
    return 0


def _cmd_speed(args: argparse.Namespace) -> int:
    store = TTSSettingsStore()
    settings = store.load()
    saved_spd = float(settings.get("global_speed", "1.0") or "1.0")
    mpv_active = _mpv_get("pid") is not None
    live_spd = _mpv_get("speed") if mpv_active else None

    if args.value is None:
        cur = round(float(live_spd), 2) if isinstance(live_spd, (int, float)) else saved_spd
        if args.json:
            print(json.dumps({"speed": cur, "saved_speed": saved_spd, "live": mpv_active}))
        else:
            suffix = f" (live; saved {saved_spd:g}x)" if mpv_active and abs(cur - saved_spd) > 1e-3 else ""
            print(f"Playback speed: {cur:g}x{suffix}")
        return 0

    raw = str(args.value).strip().rstrip("xX")
    is_rel = raw.startswith(("+", "-"))
    try:
        num = float(raw)
    except ValueError:
        print(f"Error: invalid speed '{args.value}'. Examples: 1.25, +0.25, -0.1", file=sys.stderr)
        return 2

    base = float(live_spd) if isinstance(live_spd, (int, float)) else saved_spd
    target = round(base + num, 2) if is_rel else round(num, 2)
    if not (0.5 <= target <= 3.0):
        print(f"Error: speed {target:g}x out of range (0.5x - 3.0x).", file=sys.stderr)
        return 2

    store.save({"global_speed": f"{target:g}"})
    live_ok = _mpv_set("speed", target) if mpv_active else False
    hud_ok = _send_hud_ipc("reload-settings")

    if args.json:
        print(json.dumps({"ok": True, "speed": target, "live_applied": live_ok, "hud_reloaded": hud_ok}))
    else:
        where = "live + saved" if live_ok else ("saved + HUD notified" if hud_ok else "saved")
        print(f"Playback speed set to {target:g}x ({where}).")
    return 0


def _cmd_ocr(args: argparse.Namespace) -> int:
    speak_args: list[str] = []
    if args.image:
        img = Path(args.image).expanduser()
        if not img.is_file():
            print(f"Error: image file not found: {img}", file=sys.stderr)
            return 1
        speak_args.extend(["--ocr-image", str(img.resolve())])
    else:
        speak_args.append("--ocr")
    if args.queue:
        speak_args.append("--queue")
    if args.summarize:
        speak_args.append("--summarize")
    return _run_speak_sh(speak_args, as_json=args.json)


def _cmd_cc(args: argparse.Namespace) -> int:
    pal = _make_palette(args.no_color)
    store = TTSSettingsStore()
    settings = store.load()
    action = args.cc_action

    if not action:
        enabled = settings.get("subtitles_enabled", "no") == "yes"
        info = {
            "enabled": enabled,
            "width_percent": int(settings.get("subtitles_width_percent", "80") or "80"),
            "font_size": int(settings.get("subtitles_font_size", "16") or "16"),
            "position": settings.get("subtitles_position", "bottom_center"),
            "karaoke": settings.get("subtitles_karaoke", "yes") == "yes",
            "click_through": settings.get("subtitles_click_through", "yes") == "yes",
            "auto_show": settings.get("subtitles_auto_show", "no") == "yes",
        }
        if args.json:
            print(json.dumps(info, indent=2))
            return 0
        print(_section_header("Subtitles (CC)", pal))
        print(f"  {'Status':18s}  {pal.green('ON') if enabled else pal.dim('OFF')}")
        print(f"  {'Size & width':18s}  {info['font_size']}px · {info['width_percent']}% screen width")
        print(f"  {'Placement':18s}  {info['position']} · {'locked (click-through)' if info['click_through'] else 'unlocked'}")
        print(f"  {'Karaoke':18s}  {'on' if info['karaoke'] else 'off'} · auto-show {'on' if info['auto_show'] else 'off'}")
        print()
        print(pal.dim("Control: speak-aloud cc on|off|toggle|edit|lock|reset"))
        return 0

    hud_ok = False
    msg = ""
    payload: dict[str, Any] = {"ok": True, "action": action}

    if action == "on":
        store.save({"subtitles_enabled": "yes"})
        hud_ok = _send_hud_ipc("cc-on")
        payload["enabled"] = True
        msg = "Subtitles (CC): ON"
    elif action == "off":
        store.save({"subtitles_enabled": "no"})
        hud_ok = _send_hud_ipc("cc-off")
        payload["enabled"] = False
        msg = "Subtitles (CC): OFF"
    elif action == "toggle":
        new_en = settings.get("subtitles_enabled", "no") != "yes"
        hud_ok = _send_hud_ipc("cc-toggle")
        if not hud_ok:
            store.save({"subtitles_enabled": "yes" if new_en else "no"})
        payload["enabled"] = new_en
        msg = f"Subtitles (CC): {'ON' if new_en else 'OFF'}"
    elif action == "edit":
        store.save({"subtitles_enabled": "yes"})
        hud_ok = _send_hud_ipc("edit-subtitles")
        msg = "Subtitles edit mode enabled (drag to move, drag edges to resize, scroll for font size)."
    elif action == "lock":
        store.save({"subtitles_click_through": "yes"})
        hud_ok = _send_hud_ipc("cc-lock")
        msg = "Subtitles locked (click-through enabled)."
    elif action == "reset":
        defaults = TTSSettingsStore.DEFAULTS
        store.save({
            "subtitles_position": defaults["subtitles_position"],
            "subtitles_width_percent": defaults["subtitles_width_percent"],
            "subtitles_font_size": defaults["subtitles_font_size"],
            "subtitles_click_through": defaults["subtitles_click_through"],
        })
        if UI_POSITIONS_PATH.is_file():
            try:
                pos_data = json.loads(UI_POSITIONS_PATH.read_text(encoding="utf-8"))
                if isinstance(pos_data, dict) and "subtitles_window" in pos_data:
                    pos_data.pop("subtitles_window", None)
                    atomic_write_json(str(UI_POSITIONS_PATH), pos_data, mode=0o600)
            except Exception:
                pass
        hud_ok = _send_hud_ipc("cc-reset")
        msg = "Subtitles position, width, and font size reset to defaults."
    else:
        return 2

    payload["hud_notified"] = hud_ok
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        suffix = " (HUD updated)" if hud_ok else " (saved; daemon not running)"
        print(f"{msg}{suffix}")
    return 0


def _cmd_queue(args: argparse.Namespace) -> int:
    pal = _make_palette(args.no_color)
    action = args.q_action or "list"

    if action == "list":
        q_state = load_queue_state()
        items = q_state.get("items", [])
        cur_idx = int(q_state.get("current_index", -1))
        mode = _read_queue_mode()
        if args.json:
            print(json.dumps({"queue_mode": mode, **q_state}, indent=2))
            return 0
        print(_section_header("Playback Queue", pal))
        print(f"  {'Queue mode':14s}  {pal.green('ON') if mode else pal.dim('OFF')}  ({len(items)} item(s))")
        if not items:
            print(f"  {pal.dim('Queue is empty. Add with: speak-aloud read --queue <target>')}")
            return 0
        print()
        for idx, it in enumerate(items):
            title = str(it.get("title") or "Untitled").strip()
            txt = str(it.get("text") or "")
            marker = pal.green("▶") if idx == cur_idx else " "
            print(f"  {marker} {pal.bold(f'{idx + 1:>2d}.')} {title}  {pal.dim(f'({len(txt)} chars)')}")
        print()
        print(pal.dim("Control: speak-aloud queue play [IDX] | clear | mode on|off|toggle"))
        return 0

    if action == "clear":
        q_state = load_queue_state()
        n = len(q_state.get("items", []))
        save_queue_state({"items": [], "current_index": -1, "is_playing": False, "loop": False})
        if args.json:
            print(json.dumps({"ok": True, "cleared": n}))
        else:
            print(f"Cleared {n} item(s) from playback queue.")
        return 0

    if action == "mode":
        target_mode = (args.arg or "").strip().lower()
        cur = _read_queue_mode()
        if not target_mode:
            if args.json:
                print(json.dumps({"queue_mode": cur}))
            else:
                print(f"Queue mode: {'ON' if cur else 'OFF'}")
            return 0
        if target_mode in ("on", "yes", "true", "1"):
            new_mode = True
        elif target_mode in ("off", "no", "false", "0"):
            new_mode = False
        elif target_mode == "toggle":
            new_mode = not cur
        else:
            print(f"Error: invalid queue mode '{args.arg}'. Use: on, off, or toggle.", file=sys.stderr)
            return 2
        _write_queue_mode(new_mode)
        if args.json:
            print(json.dumps({"ok": True, "queue_mode": new_mode}))
        else:
            detail = "new selections will append to queue" if new_mode else "new selections will play immediately"
            print(f"Queue mode: {'ON' if new_mode else 'OFF'} ({detail}).")
        return 0

    if action == "play":
        q_state = load_queue_state()
        items = q_state.get("items", [])
        if not items:
            if args.json:
                print(json.dumps({"ok": False, "error": "queue_empty"}))
            else:
                print("Playback queue is empty.", file=sys.stderr)
            return 1
        if args.arg is not None:
            try:
                idx = int(args.arg) - 1
            except ValueError:
                print(f"Error: queue index must be an integer (1-{len(items)}), got '{args.arg}'.", file=sys.stderr)
                return 2
            if not (0 <= idx < len(items)):
                print(f"Error: queue index {idx + 1} out of range (1-{len(items)}).", file=sys.stderr)
                return 2
        else:
            cur_idx = int(q_state.get("current_index", -1))
            idx = cur_idx + 1 if 0 <= cur_idx + 1 < len(items) else 0

        item = items[idx]
        text = str(item.get("text") or "").strip()
        if not text:
            print(f"Error: queue item #{idx + 1} has no speakable text.", file=sys.stderr)
            return 1
        q_state["current_index"] = idx
        q_state["is_playing"] = True
        save_queue_state(q_state)
        if not args.json:
            title = str(item.get("title") or f"Item #{idx + 1}")
            print(f"Playing queue #{idx + 1}/{len(items)}: {title}")
        return _run_speak_sh(["--text", text], as_json=args.json)

    return 2


def _cmd_hud(args: argparse.Namespace) -> int:
    pal = _make_palette(args.no_color)
    action = args.hud_action
    store = TTSSettingsStore()
    settings = store.load()

    if not action:
        hud_ok, hud_detail = _probe_unix_socket(get_hud_socket_path())
        info = {
            "hud_sock": hud_ok,
            "show_hud": settings.get("show_hud", "yes") == "yes",
            "workflow_mode": settings.get("hud_workflow_mode", "standard"),
            "view_mode": settings.get("hud_view_mode", "compact"),
            "opacity": float(settings.get("hud_opacity", "1.00") or "1.00"),
            "idle_orb": settings.get("hud_idle_orb_enabled", "no") == "yes",
        }
        if args.json:
            print(json.dumps(info, indent=2))
            return 0
        print(_section_header("Floating Player (HUD)", pal))
        dot = pal.green("●") if hud_ok else pal.yellow("○")
        print(f"  {dot} {'IPC socket':16s}  {hud_detail}")
        print(f"  {'Workflow mode':18s}  {info['workflow_mode']}")
        print(f"  {'Density':18s}  {info['view_mode']} · opacity {info['opacity']:.2f}")
        print(f"  {'Idle corner orb':18s}  {'on' if info['idle_orb'] else 'off'}")
        print()
        print(pal.dim("Control: speak-aloud hud show|hide|toggle|peek|dodge|mode <standard|unobtrusive|edge_peek|idle_orb>"))
        return 0

    if action == "mode":
        mode = (args.mode or "").strip().lower()
        valid_modes = ("standard", "unobtrusive", "edge_peek", "idle_orb")
        if mode not in valid_modes:
            print(f"Usage: speak-aloud hud mode <{'|'.join(valid_modes)}>", file=sys.stderr)
            return 2
        store.save({"hud_workflow_mode": mode})
        ok = _send_hud_ipc(f"set-workflow-mode:{mode}")
        if args.json:
            print(json.dumps({"ok": True, "mode": mode, "hud_notified": ok}))
        else:
            suffix = " (HUD updated)" if ok else " (saved; daemon not running)"
            print(f"HUD workflow mode set to '{mode}'{suffix}.")
        return 0

    ipc_map = {
        "show": ("show", "Showed floating player HUD."),
        "hide": ("hide", "Hid floating player HUD."),
        "toggle": ("toggle", "Toggled floating player HUD."),
        "peek": ("toggle-edge-peek", "Toggled HUD edge-peek."),
        "dodge": ("dodge-corner", "Moved HUD to opposite screen corner."),
    }
    ipc_action, label = ipc_map[action]
    ok = _send_hud_ipc(ipc_action)
    if args.json:
        print(json.dumps({"ok": ok, "action": ipc_action}))
        return 0 if ok else 1
    if not ok:
        print("Error: floating HUD daemon is not reachable on hud.sock.", file=sys.stderr)
        print("Fix: run 'speak-aloud services start'", file=sys.stderr)
        return 1
    print(label)
    return 0


def _cmd_config(args: argparse.Namespace) -> int:
    pal = _make_palette(args.no_color)
    store = TTSSettingsStore()
    sub = args.cfg_action or "show"

    if sub == "path":
        if args.json:
            print(json.dumps({"path": SETTINGS_JSON_PATH, "config_dir": CONFIG_DIR}))
        else:
            print(SETTINGS_JSON_PATH)
        return 0

    if sub == "get":
        if not args.key:
            print("Usage: speak-aloud config get <KEY>", file=sys.stderr)
            return 2
        key, suggestions = _resolve_setting_key(args.key)
        if key is None:
            print(f"Error: unknown setting '{args.key}'.", file=sys.stderr)
            if suggestions:
                print(f"Did you mean: {', '.join(suggestions)}?", file=sys.stderr)
            return 2
        val = store.load().get(key, "")
        if args.json:
            print(json.dumps({"key": key, "value": "***redacted***" if key == "translate_api_key" and val else val}))
        else:
            print(_display_setting_val(key, val) if key == "translate_api_key" else val)
        return 0

    if sub == "set":
        if not args.key or args.value is None:
            print("Usage: speak-aloud config set <KEY> <VALUE>", file=sys.stderr)
            print("Example: speak-aloud config set en_engine supertonic", file=sys.stderr)
            return 2
        key, suggestions = _resolve_setting_key(args.key)
        if key is None:
            print(f"Error: unknown setting '{args.key}'.", file=sys.stderr)
            if suggestions:
                print(f"Did you mean: {', '.join(suggestions)}?", file=sys.stderr)
            return 2
        norm_val, err = _validate_setting_value(key, args.value)
        if err is not None or norm_val is None:
            print(f"Error: {err}", file=sys.stderr)
            return 2
        old_val = store.load().get(key, "")
        updated = store.save({key: norm_val})
        new_val = updated.get(key, norm_val)
        reloaded = _send_hud_ipc("reload-settings")
        if args.json:
            print(json.dumps({
                "ok": True,
                "key": key,
                "old": "***redacted***" if key == "translate_api_key" and old_val else old_val,
                "value": "***redacted***" if key == "translate_api_key" and new_val else new_val,
                "hud_reloaded": reloaded,
            }))
        else:
            suffix = " (HUD reloaded)" if reloaded else " (saved; daemon not running)"
            print(f"Updated {key}: {_display_setting_val(key, old_val)} -> {_display_setting_val(key, new_val)}{suffix}")
        return 0

    if sub == "reset":
        if not args.key:
            print("Usage: speak-aloud config reset <KEY>", file=sys.stderr)
            return 2
        key, suggestions = _resolve_setting_key(args.key)
        if key is None:
            print(f"Error: unknown setting '{args.key}'.", file=sys.stderr)
            if suggestions:
                print(f"Did you mean: {', '.join(suggestions)}?", file=sys.stderr)
            return 2
        old_val = store.load().get(key, "")
        def_val = str(TTSSettingsStore.DEFAULTS[key])
        store.save({key: def_val})
        reloaded = _send_hud_ipc("reload-settings")
        if args.json:
            print(json.dumps({"ok": True, "key": key, "old": old_val, "value": def_val, "hud_reloaded": reloaded}))
        else:
            suffix = " (HUD reloaded)" if reloaded else ""
            print(f"Reset {key}: {_display_setting_val(key, old_val)} -> {_display_setting_val(key, def_val)} (default){suffix}")
        return 0

    # Default: "show"
    current = store.load()
    defaults = TTSSettingsStore.DEFAULTS
    section_filter = (args.key or "").strip().lower()
    show_all = bool(getattr(args, "all", False)) or bool(section_filter)

    if args.json:
        rows = []
        for meta in SETTINGS_CATALOG:
            if section_filter and not (
                meta.section.startswith(section_filter) or meta.key.startswith(section_filter)
            ):
                continue
            if not show_all and meta.level != "basic":
                continue
            cur_v = str(current.get(meta.key, ""))
            def_v = str(defaults.get(meta.key, ""))
            rows.append({
                "key": meta.key,
                "section": meta.section,
                "level": meta.level,
                "value": "***redacted***" if meta.kind == "secret" and cur_v else cur_v,
                "default": def_v,
                "changed": cur_v != def_v,
                "description": meta.description,
            })
        print(json.dumps({"config_path": SETTINGS_JSON_PATH, "settings": rows}, indent=2))
        return 0

    exists_lbl = "ok" if os.path.isfile(SETTINGS_JSON_PATH) else "built-in defaults"
    scope_lbl = "all settings" if show_all else "basic settings (pass --all for all)"
    print(f"{pal.bold('Settings')}  ({SETTINGS_JSON_PATH} — {exists_lbl} · {scope_lbl})\n")

    current_sec = ""
    shown = 0
    hidden_adv = 0
    for meta in SETTINGS_CATALOG:
        if section_filter and not (
            meta.section.startswith(section_filter) or meta.key.startswith(section_filter)
        ):
            continue
        if not show_all and meta.level != "basic":
            hidden_adv += 1
            continue
        if meta.section != current_sec:
            if current_sec:
                print()
            print(_section_header(SECTION_DISPLAY_NAMES.get(meta.section, meta.section.capitalize()), pal))
            current_sec = meta.section
        cur_v = str(current.get(meta.key, ""))
        def_v = str(defaults.get(meta.key, ""))
        val_txt = _display_setting_val(meta.key, cur_v)
        diff_badge = (
            pal.yellow(f" (default {_display_setting_val(meta.key, def_v)})")
            if cur_v != def_v
            else ""
        )
        print(f"  {pal.bold(f'{meta.key:28s}')}  {val_txt}{diff_badge}")
        print(f"  {'':28s}  {pal.dim(meta.description)}")
        shown += 1

    if shown == 0:
        print(f"No settings matched filter '{section_filter}'.")
        print(f"Try a section: {', '.join(SECTION_DISPLAY_NAMES.keys())}")
        return 1

    print()
    if hidden_adv > 0:
        print(pal.dim(f"Showing {shown} basic settings ({hidden_adv} advanced hidden). Show all: speak-aloud config show --all"))
    print(pal.dim("Change: speak-aloud config set KEY VALUE  |  speak-aloud config reset KEY  |  speak-aloud gui"))
    return 0


def _cmd_gui(args: argparse.Namespace) -> int:
    gui_launcher = SCRIPT_DIR / "tts-settings"
    if not gui_launcher.is_file():
        print(f"Error: tts-settings launcher not found at {gui_launcher}", file=sys.stderr)
        return 1
    try:
        subprocess.Popen(
            [str(gui_launcher)],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        print(f"Error launching Settings Studio: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({"ok": True, "launched": str(gui_sh)}))
    else:
        print("Launched Speak a Loud Settings Studio.")
    return 0


def _cmd_services(args: argparse.Namespace) -> int:
    pal = _make_palette(args.no_color)
    exe = shutil.which("systemctl")
    if not exe:
        print("Error: systemctl not found on this system.", file=sys.stderr)
        return 1

    action = args.svc_action or "status"
    if action == "status":
        act, ena = _systemd_unit_states(DAEMON_UNIT)
        synth_ok, synth_detail = _probe_unix_socket(get_synth_socket_path(), b'{"action":"ping"}\n')
        hud_ok, hud_detail = _probe_unix_socket(get_hud_socket_path())
        if args.json:
            print(json.dumps({
                "unit": DAEMON_UNIT,
                "active": act,
                "enabled": ena,
                "synth_sock": synth_ok,
                "hud_sock": hud_ok,
            }, indent=2))
            return 0
        print(_section_header("Speak a Loud Systemd User Service", pal))
        dot = pal.green("●") if act == "active" else pal.dim("○")
        print(f"  {dot} {DAEMON_UNIT:30s}  {act}, {ena}")
        s_dot = pal.green("●") if synth_ok else pal.yellow("○")
        h_dot = pal.green("●") if hud_ok else pal.yellow("○")
        print(f"  {s_dot} {'synth.sock':30s}  {synth_detail}")
        print(f"  {h_dot} {'hud.sock':30s}  {hud_detail}")
        print()
        print(pal.dim("Control: speak-aloud services start|stop|restart|status"))
        return 0

    res = subprocess.run([exe, "--user", action, DAEMON_UNIT], check=False)
    if res.returncode != 0:
        return int(res.returncode)
    act, ena = _systemd_unit_states(DAEMON_UNIT)
    if args.json:
        print(json.dumps({"ok": True, "unit": DAEMON_UNIT, "action": action, "active": act, "enabled": ena}))
    else:
        print(f"{DAEMON_UNIT}: {act} ({ena})")
    return 0


def _cmd_logs(args: argparse.Namespace) -> int:
    lines = max(1, int(args.lines))
    source = getattr(args, "source", "all") or "all"
    data_dir = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")) / "speak-aloud"
    daemon_log = data_dir / "daemon.log"
    speak_log = Path(get_runtime_dir()) / "speak-debug.log"

    if source == "journal":
        exe = shutil.which("journalctl")
        if not exe:
            print("Error: journalctl not found on this system.", file=sys.stderr)
            return 1
        cmd = [exe, "--user", "-u", DAEMON_UNIT, "-n", str(lines), "--no-pager"]
        if args.follow:
            cmd.append("-f")
        try:
            res = subprocess.run(cmd, check=False)
            return int(res.returncode)
        except KeyboardInterrupt:
            return 0

    targets: list[tuple[str, Path]] = []
    if source in ("all", "daemon"):
        targets.append(("daemon.log", daemon_log))
    if source in ("all", "speak"):
        targets.append(("speak-debug.log", speak_log))

    if args.follow:
        existing = [str(p) for _, p in targets if p.is_file()]
        if not existing:
            print("No log files exist yet. Start Speak a Loud first.", file=sys.stderr)
            return 1
        try:
            res = subprocess.run(["tail", "-n", str(lines), "-f", *existing], check=False)
            return int(res.returncode)
        except KeyboardInterrupt:
            return 0

    for label, path in targets:
        print(f"=== {label} ({path}) ===")
        if not path.is_file():
            print("  (not found)")
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="replace").splitlines()
            for ln in content[-lines:]:
                print(ln)
        except OSError as exc:
            print(f"  (unreadable: {exc})")
    return 0


def _doctor_fix_hint(chk: dict[str, str]) -> str:
    name = chk.get("name", "")
    status = chk.get("status", "")
    detail = chk.get("detail", "").lower()
    if status == "ok":
        return ""
    if name in ("socket:synth.sock", "socket:hud.sock"):
        if "stale" in detail:
            return "speak-aloud doctor --fix && speak-aloud services restart"
        return "speak-aloud services start"
    if "run with --fix" in detail or "permissive mode" in detail or "insecure mode" in detail:
        return "speak-aloud doctor --fix"
    if name.startswith("bin:"):
        return f"Install '{name.split(':', 1)[1]}' or run {SCRIPT_DIR / 'install.sh'}"
    return ""


def _cmd_doctor(args: argparse.Namespace) -> int:
    audit = run_doctor_audit(fix=bool(args.fix))
    checks_raw = audit.get("checks", [])
    normalized_checks: list[dict[str, str]] = []
    status_map = {"ok": "PASS", "warn": "WARN", "fail": "FAIL"}
    for chk in checks_raw:
        st = status_map.get(chk.get("status", ""), "WARN")
        item = {
            "status": st,
            "name": chk.get("name", ""),
            "detail": chk.get("detail", ""),
        }
        hint = _doctor_fix_hint(chk)
        if hint:
            item["fix"] = hint
        normalized_checks.append(item)

    passed = sum(1 for c in normalized_checks if c["status"] == "PASS")
    warnings = sum(1 for c in normalized_checks if c["status"] == "WARN")
    failed = sum(1 for c in normalized_checks if c["status"] == "FAIL")
    summary = {
        "ok": failed == 0,
        "passed": passed,
        "warnings": warnings,
        "failed": failed,
        "fixed": audit.get("fixed", []),
        "checks": normalized_checks,
    }

    if args.json:
        print(json.dumps(summary, indent=2))
        return 1 if failed > 0 else 0

    pal = _make_palette(args.no_color)
    print(pal.bold(f"Speak a Loud Doctor (v{__version__})"))
    for c in normalized_checks:
        st = c["status"]
        badge = pal.green("PASS") if st == "PASS" else (pal.yellow("WARN") if st == "WARN" else pal.red("FAIL"))
        print(f"  [{badge}] {c['name']:20s}  {c['detail']}")
        if c.get("fix"):
            print(f"         -> Fix: {c['fix']}")
    if summary["fixed"]:
        print()
        print(pal.bold("Auto-Repaired:"))
        for item in summary["fixed"]:
            print(f"  {pal.green('✓')} {item}")
    print(f"\nSummary: {passed} passed, {warnings} warning(s), {failed} failed")
    return 1 if failed > 0 else 0


def _cmd_report(_args: argparse.Namespace) -> int:
    pal = _Palette(False)
    data = _collect_dashboard_data()
    print(f"=== Speak a Loud Diagnostic Report (v{__version__}) ===")
    print(f"Date    : {datetime.now().astimezone().isoformat()}")
    print(f"Desktop : {os.environ.get('XDG_CURRENT_DESKTOP', 'unknown')} ({os.environ.get('XDG_SESSION_TYPE', 'unknown')})")
    print(f"Runtime : {get_runtime_dir()}")
    print()
    print(_format_dashboard(data, pal))
    print("\n--- Doctor Audit ---")
    audit = run_doctor_audit(fix=False)
    status_map = {"ok": "PASS", "warn": "WARN", "fail": "FAIL"}
    for chk in audit.get("checks", []):
        st = status_map.get(chk.get("status", ""), "WARN")
        print(f"  [{st:4s}] {chk['name']:20s}  {chk['detail']}")
    print("\n--- System Diagnostics ---")
    print(generate_system_diagnostics())
    print("\n--- Recent Journal (last 20 lines) ---")
    exe = shutil.which("journalctl")
    if exe:
        res = subprocess.run(
            [exe, "--user", "-u", DAEMON_UNIT, "-n", "20", "--no-pager"],
            check=False,
            capture_output=True,
            text=True,
        )
        print(res.stdout.strip() or "(no journal entries)")
    else:
        print("(journalctl unavailable)")
    return 0


def _cmd_shortcuts(args: argparse.Namespace) -> int:
    script = SCRIPT_DIR / "setup-tts-shortcuts.sh"
    if not script.is_file():
        print(f"Error: setup-tts-shortcuts.sh not found at {script}", file=sys.stderr)
        return 1
    res = subprocess.run(["bash", str(script), *(args.extra or [])], check=False)
    return int(res.returncode)


# ── Grouped Help & Argument Parsing ───────────────────────────────────────────

OVERVIEW_HELP = f"""speak-aloud {__version__} — trilingual read-aloud, live subtitles, and floating HUD controller

Usage: speak-aloud [options] [command] [arguments]

Overview
  status       Dashboard: playback, voices, subtitles, queue & daemon (also: no command)
  logs         Daemon events from systemd user journal (-n N, -f)

Playback
  read         Speak selection/clipboard, text, URL, PDF/EPUB/text file, image (OCR), or stdin (-)
  pause        Pause active speech playback
  resume       Resume paused playback (or replay from start if at end)
  toggle       Toggle pause / resume
  stop         Stop playback and cancel in-flight synthesis
  replay       Restart the current or last spoken passage from the beginning
  seek         Jump forward or backward by ±seconds (e.g. seek -10, seek +15)
  speed        Show or set playback speed (e.g. speed 1.25, speed +0.25)
  ocr          Capture a screen region or image file via OCR and read aloud
  queue        Manage playback queue (list, play [IDX], clear, mode on|off|toggle)

Subtitles & HUD
  cc           Control cinema subtitles (on, off, toggle, edit, lock, reset; alias: subtitles)
  hud          Control floating player (show, hide, toggle, peek, dodge, mode <MODE>)

Settings
  config       Inspect or change settings (show [--all], get, set, reset, path)
  gui          Launch the interactive PyQt6 Settings Studio (alias: settings)

System & Diagnostics
  services     Manage speak-aloud-daemon.service (status, start, stop, restart)
  doctor       Check runtime sockets, permissions, settings & audio (--fix to auto-repair)
  report       Full plain-text diagnostic report to paste when asking for help
  shortcuts    Configure desktop keyboard shortcuts (setup-tts-shortcuts.sh)
  help         Overview, or details for one command

Options  (anywhere on the line)
  --json                 Machine-readable JSON output
  --no-color             Plain output without ANSI colors (also honors NO_COLOR)
  -V, --version          Print the version

Details for one command: speak-aloud help COMMAND
"""


def _extract_global_flags(argv: list[str]) -> tuple[list[str], bool, bool, bool]:
    """Extract global options from anywhere on the command line (respecting `--`)."""
    rest: list[str] = []
    as_json = False
    no_color = False
    show_version = False
    stop_parsing = False

    for tok in argv:
        if stop_parsing:
            rest.append(tok)
            continue
        if tok == "--":
            stop_parsing = True
            rest.append(tok)
            continue
        if tok == "--json":
            as_json = True
        elif tok == "--no-color":
            no_color = True
        elif tok in ("-V", "--version"):
            show_version = True
        else:
            rest.append(tok)
    return (rest, as_json, no_color, show_version)


def build_parser() -> tuple[argparse.ArgumentParser, dict[str, argparse.ArgumentParser]]:
    parser = argparse.ArgumentParser(
        prog="speak-aloud",
        add_help=False,
        description="Unified CLI controller for Speak a Loud Universal.",
    )
    sub = parser.add_subparsers(dest="command")
    sub_parsers: dict[str, argparse.ArgumentParser] = {}

    def register(name: str, aliases: list[str] | None = None, **kwargs: Any) -> argparse.ArgumentParser:
        p = sub.add_parser(name, aliases=aliases or [], **kwargs)
        sub_parsers[name] = p
        for al in (aliases or []):
            sub_parsers[al] = p
        return p

    p_status = register("status", help="Show visual status dashboard")
    p_status.set_defaults(func=_cmd_status)

    p_read = register("read", help="Read selection/clipboard, text, URL, document, image (OCR), or stdin (-)")
    p_read.add_argument("target", nargs="*", help="URL, file path, image path, '-' for stdin, or literal text (omit for selection/clipboard)")
    p_read.add_argument("-q", "--queue", action="store_true", help="Append to playback queue instead of interrupting")
    p_read.add_argument("--summarize", action="store_true", help="Summarize long text before speaking")
    p_read.add_argument("--speed", default=None, help="Playback speed multiplier (0.25 - 3.0)")
    p_read.add_argument("--lang", default=None, help="Force source language (auto, en, de, ar)")
    p_read.add_argument("--page", type=int, default=None, help="1-based page number for PDF files")
    p_read.add_argument("-o", "--output", default=None, help="Export concatenated audio to FILE.mp3")
    p_read.add_argument("--generate-only", action="store_true", help="Generate audio files without playing")
    p_read.set_defaults(func=_cmd_read)

    p_pause = register("pause", help="Pause active playback")
    p_pause.set_defaults(func=_cmd_pause)

    p_resume = register("resume", help="Resume paused playback")
    p_resume.set_defaults(func=_cmd_resume)

    p_toggle = register("toggle", help="Toggle pause / resume")
    p_toggle.set_defaults(func=_cmd_toggle)

    p_stop = register("stop", help="Stop playback and cancel synthesis")
    p_stop.set_defaults(func=_cmd_stop)

    p_replay = register("replay", help="Replay current/last session from the start")
    p_replay.set_defaults(func=_cmd_replay)

    p_seek = register("seek", help="Seek relative seconds (e.g. -10, +15)")
    p_seek.add_argument("offset", help="Relative offset in seconds (e.g. -10, +15, 5)")
    p_seek.set_defaults(func=_cmd_seek)

    p_speed = register("speed", help="Show or change playback speed (0.5x - 3.0x)")
    p_speed.add_argument("value", nargs="?", default=None, help="Speed value (e.g. 1.25) or delta (+0.25, -0.1)")
    p_speed.set_defaults(func=_cmd_speed)

    p_ocr = register("ocr", help="Read text from screen region or image via OCR")
    p_ocr.add_argument("image", nargs="?", default=None, help="Optional image file path (omit for screen rubber-band capture)")
    p_ocr.add_argument("-q", "--queue", action="store_true", help="Append OCR text to playback queue")
    p_ocr.add_argument("--summarize", action="store_true", help="Summarize extracted OCR text")
    p_ocr.set_defaults(func=_cmd_ocr)

    p_cc = register("cc", aliases=["subtitles"], help="Control cinema subtitles (on, off, toggle, edit, lock, reset)")
    p_cc.add_argument("cc_action", nargs="?", choices=("on", "off", "toggle", "edit", "lock", "reset"), default=None)
    p_cc.set_defaults(func=_cmd_cc)

    p_queue = register("queue", help="Inspect or manage playback queue")
    p_queue.add_argument("q_action", nargs="?", choices=("list", "play", "clear", "mode"), default="list")
    p_queue.add_argument("arg", nargs="?", default=None, help="1-based index for 'play', or on|off|toggle for 'mode'")
    p_queue.set_defaults(func=_cmd_queue)

    p_hud = register("hud", help="Control floating player HUD via IPC")
    p_hud.add_argument("hud_action", nargs="?", choices=("show", "hide", "toggle", "peek", "dodge", "mode"), default=None)
    p_hud.add_argument("mode", nargs="?", default=None, help="Workflow mode for 'mode': standard, unobtrusive, edge_peek, idle_orb")
    p_hud.set_defaults(func=_cmd_hud)

    p_cfg = register("config", help="View or modify settings (basic by default; --all for every key)")
    p_cfg.add_argument("cfg_action", nargs="?", choices=("show", "get", "set", "reset", "path"), default="show")
    p_cfg.add_argument("key", nargs="?", default=None, help="Setting key (or section filter for 'show')")
    p_cfg.add_argument("value", nargs="?", default=None, help="New value for 'set'")
    p_cfg.add_argument("--all", action="store_true", help="Include all advanced settings when showing config")
    p_cfg.set_defaults(func=_cmd_config)

    p_gui = register("gui", aliases=["settings"], help="Launch the PyQt6 Settings Studio")
    p_gui.set_defaults(func=_cmd_gui)

    p_svc = register("services", help="Manage speak-aloud-daemon.service")
    p_svc.add_argument("svc_action", nargs="?", choices=("status", "start", "stop", "restart"), default="status")
    p_svc.set_defaults(func=_cmd_services)

    p_logs = register("logs", help="View or stream daemon.log and speak-debug.log")
    p_logs.add_argument("-n", "--lines", "--tail", dest="lines", type=int, default=40, help="Number of log lines to display")
    p_logs.add_argument("-f", "--follow", action="store_true", help="Stream live logs")
    p_logs.add_argument("--source", choices=("all", "daemon", "speak", "journal"), default="all", help="Which log source to read")
    p_logs.set_defaults(func=_cmd_logs)

    p_doc = register("doctor", help="Run health, socket, permissions, and audio audit")
    p_doc.add_argument("--fix", action="store_true", help="Automatically repair safe permissions and stale runtime files")
    p_doc.set_defaults(func=_cmd_doctor)

    p_rep = register("report", help="Print a paste-ready plain-text diagnostic report")
    p_rep.set_defaults(func=_cmd_report)

    p_sc = register("shortcuts", help="Configure desktop keyboard shortcuts")
    p_sc.add_argument("extra", nargs=argparse.REMAINDER, help="Optional arguments passed to setup-tts-shortcuts.sh")
    p_sc.set_defaults(func=_cmd_shortcuts)

    p_help = register("help", help="Show overview help or details for one command")
    p_help.add_argument("topic", nargs="?", help="Command name to inspect")

    return (parser, sub_parsers)


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    rest, as_json, no_color, show_version = _extract_global_flags(raw_argv)

    if show_version:
        print(f"speak-aloud {__version__}")
        return 0

    parser, sub_parsers = build_parser()

    if rest in (["-h"], ["--help"], ["help"]):
        print(OVERVIEW_HELP, end="")
        return 0

    if len(rest) == 2 and rest[0] == "help":
        topic = rest[1]
        if topic in sub_parsers:
            sub_parsers[topic].print_help()
            return 0
        print(f"Unknown command '{topic}'. Run 'speak-aloud help' for available commands.", file=sys.stderr)
        return 2

    # Allow negative numeric arguments without needing `--` for `seek -10`, `speed -0.25`, `config set rate_en -10%`
    if len(rest) == 2 and rest[0] in ("seek", "speed") and re.match(r"^-\d", rest[1]):
        rest = [rest[0], "--", rest[1]]
    elif len(rest) == 4 and rest[0] == "config" and rest[1] == "set" and re.match(r"^-\d", rest[3]):
        rest = [rest[0], rest[1], rest[2], "--", rest[3]]

    # Default to `status` when invoked with no command (`speak-aloud`)
    if not rest:
        rest = ["status"]

    args = parser.parse_args(rest)
    args.json = as_json
    args.no_color = no_color

    if args.command == "help":
        print(OVERVIEW_HELP, end="")
        return 0

    return int(args.func(args))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        sys.exit(0)
