#!/usr/bin/env python3
"""
Speak a Loud Universal — Modern Settings & Test Bench GUI (PyQt6).

Provides a crafted dark-slate interface for configuring trilingual neural voices,
per-language rates, floating player HUD behavior, smart Markdown/symbol filtering,
translation, audio cache management, and a live Quick-Speak test bench.
"""

import glob
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QCursor
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

def get_audio_output_devices() -> List[Dict[str, Any]]:
    """Detect active PipeWire / PulseAudio output sinks."""
    devices: List[Dict[str, Any]] = []
    if shutil.which('wpctl'):
        try:
            proc = subprocess.run(['wpctl', 'status'], capture_output=True, text=True, timeout=2, check=False)
            if proc.returncode == 0:
                has_sinks_header = 'Sinks:' in proc.stdout
                in_sinks = not has_sinks_header
                for line in proc.stdout.splitlines():
                    if 'Sinks:' in line:
                        in_sinks = True
                        continue
                    elif has_sinks_header and in_sinks and (line.startswith(' ├─') or line.startswith(' └─') or line.startswith(' │')):
                        if 'Sources:' in line or 'Filters:' in line or 'Streams:' in line:
                            break
                        m = re.search(r'([*]?)\s*(\d+)\.\s+(.*?)(?:\[.*\])?\s*$', line)
                        if m:
                            is_def = bool(m.group(1) == '*')
                            dev_id = m.group(2)
                            dev_name = m.group(3).strip()
                            devices.append({'backend': 'wpctl', 'id': dev_id, 'name': dev_name, 'is_default': is_def})
                    elif not has_sinks_header:
                        m = re.search(r'([*]?)\s*(\d+)\.\s+(.*?)(?:\[.*\])?\s*$', line)
                        if m:
                            is_def = bool(m.group(1) == '*')
                            dev_id = m.group(2)
                            dev_name = m.group(3).strip()
                            devices.append({'backend': 'wpctl', 'id': dev_id, 'name': dev_name, 'is_default': is_def})
                    elif in_sinks and not line.strip():
                        break
        except Exception:
            pass

    if not devices and shutil.which('pactl'):
        try:
            proc = subprocess.run(['pactl', 'list', 'short', 'sinks'], capture_output=True, text=True, timeout=2, check=False)
            if proc.returncode == 0:
                def_proc = subprocess.run(['pactl', 'get-default-sink'], capture_output=True, text=True, timeout=1, check=False)
                def_sink = def_proc.stdout.strip()
                for line in proc.stdout.splitlines():
                    parts = line.split('	')
                    if len(parts) >= 2:
                        s_name = parts[1]
                        devices.append({
                            'backend': 'pactl',
                            'id': s_name,
                            'name': s_name.replace('alsa_output.', '').replace('.stereo', '').replace('_', ' '),
                            'is_default': (s_name == def_sink)
                        })
        except Exception:
            pass
    return devices


def set_default_audio_device(backend: str, dev_id: str) -> bool:
    try:
        if backend == 'wpctl':
            res = subprocess.run(['wpctl', 'set-default', dev_id], check=False)
            return res.returncode == 0
        elif backend == 'pactl':
            res = subprocess.run(['pactl', 'set-default-sink', dev_id], check=False)
            return res.returncode == 0
    except Exception:
        pass
    return False


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from tts_text_processor import (
    CONFIG_DIR,
    TTSSettingsStore,
    atomic_write_text,
    get_analytics_summary,
    get_sanitized_env,
    import_community_lexicon,
    load_lexicon,
    save_lexicon,
)

CACHE_DIR = os.path.expanduser('~/.cache/speak-aloud')
SHARED_JSON = os.path.join(SCRIPT_DIR, 'tts-shared.json')
POSITIONS_FILE = os.path.join(CONFIG_DIR, 'ui_positions.json')


def load_shared() -> dict:
    try:
        with open(SHARED_JSON, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def read_cfg(name: str, default: str = '') -> str:
    try:
        with open(os.path.join(CONFIG_DIR, name), 'r', encoding='utf-8') as f:
            val = f.read().strip()
        return val if val != '' else default
    except Exception:
        return default


def read_bool_cfg(name: str, default: bool = False) -> bool:
    raw = read_cfg(name, 'yes' if default else 'no').lower()
    return raw in ('yes', 'true', '1', 'on')


def read_int_cfg(name: str, default: int = 0, strip_chars: str = '+%') -> int:
    raw = read_cfg(name, str(default)).strip(strip_chars)
    try:
        return int(float(raw))
    except Exception:
        return default


def write_cfg(name: str, value: str) -> None:
    atomic_write_text(os.path.join(CONFIG_DIR, name), str(value).strip() + '\n')


class TTSSettingsWindow(QDialog):
    def __init__(self):
        super().__init__(None)
        self.setWindowTitle('Speak a Loud — TTS Settings & Studio')
        self.setMinimumSize(620, 560)
        self.shared = load_shared()
        self.defaults = self.shared.get('defaults', {})

        self._build_ui()
        self._load_values()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        # Header banner
        hdr = QFrame()
        hdr.setObjectName('settingsHeader')
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(14, 12, 14, 12)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        t_lbl = QLabel('Speak a Loud Universal')
        t_lbl.setObjectName('headerTitle')
        s_lbl = QLabel('Trilingual Neural TTS · Floating HUD · Smart Markdown Filter · Queue')
        s_lbl.setObjectName('headerSub')
        title_col.addWidget(t_lbl)
        title_col.addWidget(s_lbl)
        hl.addLayout(title_col, 1)
        root.addWidget(hdr)

        # Tabs
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_voices_tab(), 'Voices && Speed')
        self.tabs.addTab(self._build_popup_buttons_tab(), 'Popup Buttons')
        self.tabs.addTab(self._build_player_filter_tab(), 'Floating HUD && Text Filter')
        self.tabs.addTab(self._build_translate_bench_tab(), 'Translation && Test Bench')
        self.tabs.addTab(self._build_analytics_tab(), 'Analytics && Productivity')
        root.addWidget(self.tabs, 1)

        # Bottom Action Row
        footer = QHBoxLayout()
        self.lbl_status = QLabel('')
        self.lbl_status.setObjectName('statusMsg')
        footer.addWidget(self.lbl_status, 1)

        btn_cancel = QPushButton('Close')
        btn_cancel.setObjectName('secondaryBtn')
        btn_cancel.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_cancel.clicked.connect(self.reject)
        footer.addWidget(btn_cancel)

        btn_save = QPushButton('Save Settings')
        btn_save.setObjectName('primaryBtn')
        btn_save.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_save.clicked.connect(self._on_save)
        footer.addWidget(btn_save)

        root.addLayout(footer)

        self.setStyleSheet("""
            QDialog {
                background-color: #12141A;
                color: #F3F4F6;
                font-size: 13px;
            }
            #settingsHeader {
                background-color: #1A1D26;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
            }
            #headerTitle {
                color: #F9FAFB;
                font-size: 16px;
                font-weight: 700;
            }
            #headerSub {
                color: #9CA3AF;
                font-size: 12px;
            }
            QTabWidget::pane {
                background-color: #16181E;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
                padding: 10px;
            }
            QTabBar::tab {
                background-color: #16181E;
                color: #9CA3AF;
                border: 1px solid rgba(255, 255, 255, 0.06);
                border-bottom: none;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
                padding: 8px 16px;
                margin-right: 4px;
                font-weight: 600;
                font-size: 12px;
            }
            QTabBar::tab:selected {
                background-color: #6366F1;
                color: #FFFFFF;
            }
            QLabel {
                color: #E5E7EB;
                font-size: 12px;
            }
            QLabel.sectionHeader {
                color: #A5B4FC;
                font-size: 12px;
                font-weight: 700;
                padding-top: 4px;
            }
            QComboBox, QLineEdit, QSpinBox, QPlainTextEdit {
                background-color: #0E1015;
                color: #F3F4F6;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 6px;
                padding: 5px 8px;
                font-size: 12px;
            }
            QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QPlainTextEdit:focus {
                border-color: #6366F1;
            }
            QCheckBox {
                color: #E5E7EB;
                spacing: 8px;
                font-size: 12px;
            }
            QSlider::groove:horizontal {
                height: 6px;
                background: #0E1015;
                border-radius: 3px;
            }
            QSlider::sub-page:horizontal {
                background: #6366F1;
                border-radius: 3px;
            }
            QSlider::handle:horizontal {
                background: #F9FAFB;
                border: 2px solid #6366F1;
                width: 14px;
                height: 14px;
                margin: -5px 0;
                border-radius: 7px;
            }
            #primaryBtn {
                background-color: #6366F1;
                color: #FFFFFF;
                border: 1px solid #818CF8;
                border-radius: 7px;
                padding: 7px 18px;
                font-weight: 600;
                font-size: 12px;
            }
            #primaryBtn:hover {
                background-color: #818CF8;
            }
            #secondaryBtn {
                background-color: #1E212B;
                color: #E5E7EB;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 7px;
                padding: 6px 14px;
                font-weight: 500;
                font-size: 12px;
            }
            #secondaryBtn:hover {
                background-color: #282C3A;
            }
            #statusMsg {
                color: #34D399;
                font-weight: 600;
                font-size: 12px;
            }
        """)

    def _set_status(self, msg: str, is_error: bool = False):
        if hasattr(self, 'lbl_status') and self.lbl_status is not None:
            self.lbl_status.setText(msg)
            if is_error:
                self.lbl_status.setStyleSheet("color: #F87171; font-weight: 600; font-size: 12px;")
            else:
                self.lbl_status.setStyleSheet("color: #34D399; font-weight: 600; font-size: 12px;")

    def _build_voices_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(11)
        form.setContentsMargins(8, 8, 8, 8)

        voices = self.shared.get('voices', {})

        # English
        self.cb_en_voice = QComboBox()
        for v in voices.get('english', []):
            self.cb_en_voice.addItem(f"{v['name']}  ({v['id']})", v['id'])
        en_row = QHBoxLayout()
        en_row.addWidget(self.cb_en_voice, 1)
        btn_test_en = QPushButton('Test EN')
        btn_test_en.setObjectName('secondaryBtn')
        btn_test_en.clicked.connect(lambda: self._test_voice('en'))
        en_row.addWidget(btn_test_en)
        form.addRow('English Voice:', en_row)

        self.sl_en_rate, self.lbl_en_rate = self._make_rate_slider()
        form.addRow('English Rate (+%):', self._wrap_slider(self.sl_en_rate, self.lbl_en_rate))

        # Arabic
        self.cb_ar_voice = QComboBox()
        for v in voices.get('arabic', []):
            self.cb_ar_voice.addItem(f"{v['name']}  ({v['id']})", v['id'])
        ar_row = QHBoxLayout()
        ar_row.addWidget(self.cb_ar_voice, 1)
        btn_test_ar = QPushButton('Test AR')
        btn_test_ar.setObjectName('secondaryBtn')
        btn_test_ar.clicked.connect(lambda: self._test_voice('ar'))
        ar_row.addWidget(btn_test_ar)
        form.addRow('Arabic Voice:', ar_row)

        self.sl_ar_rate, self.lbl_ar_rate = self._make_rate_slider()
        form.addRow('Arabic Rate (+%):', self._wrap_slider(self.sl_ar_rate, self.lbl_ar_rate))

        # German
        self.cb_de_voice = QComboBox()
        for v in voices.get('german', []):
            self.cb_de_voice.addItem(f"{v['name']}  ({v['id']})", v['id'])
        de_row = QHBoxLayout()
        de_row.addWidget(self.cb_de_voice, 1)
        btn_test_de = QPushButton('Test DE')
        btn_test_de.setObjectName('secondaryBtn')
        btn_test_de.clicked.connect(lambda: self._test_voice('de'))
        de_row.addWidget(btn_test_de)
        form.addRow('German Voice:', de_row)

        self.sl_de_rate, self.lbl_de_rate = self._make_rate_slider()
        form.addRow('German Rate (+%):', self._wrap_slider(self.sl_de_rate, self.lbl_de_rate))

        # Custom voice & source language
        self.ed_custom_voice = QLineEdit()
        self.ed_custom_voice.setPlaceholderText('Optional override (e.g., en-US-BrianMultilingualNeural)')
        form.addRow('Custom Voice ID:', self.ed_custom_voice)

        self.cb_source_lang = QComboBox()
        for lang in self.shared.get('source_languages', []):
            self.cb_source_lang.addItem(lang['name'], lang['code'])
        form.addRow('Language Detection:', self.cb_source_lang)

        # Speech Engine & Offline Voice Selection
        self.cb_en_engine = QComboBox()
        self.cb_en_engine.addItem('Auto (Edge + Offline Fallback)', 'auto')
        self.cb_en_engine.addItem('Edge TTS (Online)', 'edge')
        self.cb_en_engine.addItem('Supertonic 3 (Fast Offline EN/DE/AR)', 'supertonic')
        self.cb_en_engine.addItem('Kokoro-82M (Offline English)', 'kokoro')
        self.cb_en_engine.addItem('Piper (Battery Saver)', 'piper')
        form.addRow('Speech Engine:', self.cb_en_engine)

        self.cb_kokoro_voice = QComboBox()
        for kv in ('af_heart', 'af_bella', 'af_sarah', 'am_adam', 'am_michael', 'bf_emma', 'bm_george'):
            self.cb_kokoro_voice.addItem(kv, kv)
        form.addRow('Kokoro Voice:', self.cb_kokoro_voice)

        # Global speed multiplier
        self.sl_speed = QSlider(Qt.Orientation.Horizontal)
        self.sl_speed.setRange(50, 200)
        self.sl_speed.setSingleStep(5)
        self.lbl_speed = QLabel('1.00x')
        self.lbl_speed.setMinimumWidth(48)
        self.sl_speed.valueChanged.connect(lambda v: self.lbl_speed.setText(f'{v / 100.0:.2f}x'))
        form.addRow('Player Speed Multiplier:', self._wrap_slider(self.sl_speed, self.lbl_speed))

        # Speech pitch modulation
        self.sl_pitch = QSlider(Qt.Orientation.Horizontal)
        self.sl_pitch.setRange(-25, 25)
        self.sl_pitch.setSingleStep(1)
        self.lbl_pitch = QLabel('+0Hz')
        self.lbl_pitch.setMinimumWidth(48)
        self.sl_pitch.valueChanged.connect(lambda v: self.lbl_pitch.setText(f'{v:+d}Hz'))
        form.addRow('Speech Pitch Offset:', self._wrap_slider(self.sl_pitch, self.lbl_pitch))

        # Audio Output Device Management
        audio_group = QGroupBox("Audio Output Device")
        audio_group.setStyleSheet("QGroupBox { font-weight: 600; color: #A5B4FC; margin-top: 10px; border: 1px solid rgba(255,255,255,0.08); border-radius: 8px; padding-top: 15px; }")
        ag_layout = QVBoxLayout(audio_group)
        ag_layout.setSpacing(6)
        ag_layout.setContentsMargins(10, 8, 10, 8)

        lbl_a_desc = QLabel("Select system playback sink for speech audio (Speakers, Headphones, HDMI, or USB DAC):")
        lbl_a_desc.setStyleSheet("color: #94A3B8; font-size: 11px;")
        ag_layout.addWidget(lbl_a_desc)

        a_row = QHBoxLayout()
        self.cb_audio_device = QComboBox()
        self.cb_audio_device.setToolTip("Active system audio playback sink across PipeWire / PulseAudio")
        a_row.addWidget(self.cb_audio_device, 1)

        btn_refresh_devs = QPushButton("🔄 Refresh")
        btn_refresh_devs.setObjectName("secondaryBtn")
        btn_refresh_devs.setToolTip("Refresh detected audio output devices")
        btn_refresh_devs.clicked.connect(self._refresh_audio_devices)
        a_row.addWidget(btn_refresh_devs)
        ag_layout.addLayout(a_row)

        self.lbl_audio_device_status = QLabel("")
        self.lbl_audio_device_status.setStyleSheet("color: #10B981; font-size: 11px;")
        ag_layout.addWidget(self.lbl_audio_device_status)

        self.cb_audio_device.currentIndexChanged.connect(self._on_audio_device_selected)

        form.addRow(audio_group)

        return w

    def _refresh_audio_devices(self):
        devices = get_audio_output_devices()
        self.cb_audio_device.blockSignals(True)
        self.cb_audio_device.clear()
        if not devices:
            self.cb_audio_device.addItem("System Default Output", {"backend": "default", "id": "default"})
            self.lbl_audio_device_status.setText("Using system default output sink.")
        else:
            def_idx = 0
            for idx, dev in enumerate(devices):
                prefix = "🔊 " if "speaker" in dev["name"].lower() else ("🎧 " if "head" in dev["name"].lower() else "🖥️ ")
                label = f"{prefix}{dev['name']}{' (Default)' if dev['is_default'] else ''}"
                self.cb_audio_device.addItem(label, dev)
                if dev["is_default"]:
                    def_idx = idx
            self.cb_audio_device.setCurrentIndex(def_idx)
            self.lbl_audio_device_status.setText(f"Active: {devices[def_idx]['name']}")
        self.cb_audio_device.blockSignals(False)

    def _on_audio_device_selected(self, index: int):
        dev = self.cb_audio_device.currentData()
        if dev and isinstance(dev, dict):
            backend = dev.get("backend")
            dev_id = dev.get("id")
            if backend in ("wpctl", "pactl") and dev_id:
                ok = set_default_audio_device(backend, dev_id)
                if ok:
                    self.lbl_audio_device_status.setText(f"Switched default audio sink to: {dev['name']}")
                    self._set_status(f"✓ Audio output set to {dev['name']}")

    def _apply_button_preset(self, preset: str = "all"):
        """Enable all available player buttons and drawer actions (Complete Mode)."""
        self.chk_btn_speed.setChecked(True)
        self.chk_btn_mode_tag.setChecked(True)
        self.chk_btn_back.setChecked(True)
        self.chk_btn_fwd.setChecked(True)
        self.chk_btn_stop.setChecked(True)
        self.chk_show_progress.setChecked(True)
        self.chk_show_chunks.setChecked(True)
        self.chk_btn_close.setChecked(True)
        self.chk_btn_more.setChecked(True)
        self.chk_btn_transcript.setChecked(True)
        self.chk_btn_cc.setChecked(True)
        self.chk_btn_queue.setChecked(True)
        self.chk_btn_ocr.setChecked(True)
        self.chk_btn_save.setChecked(True)
        self.chk_btn_settings.setChecked(True)
        self.chk_expand_drawer.setChecked(False)
        self._set_status("Applied 'Enable All' preset (all action buttons enabled all the time).")

    def _build_popup_buttons_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(12)
        layout.setContentsMargins(10, 10, 10, 10)

        # Header description
        desc_lbl = QLabel(
            "Manage which controls and action buttons appear in the Floating Player popup.\n"
            "Enable only what you need to keep the popup uncluttered and focused on your workflow."
        )
        desc_lbl.setStyleSheet("color: #94A3B8; font-size: 11px; line-height: 1.4;")
        desc_lbl.setWordWrap(True)
        layout.addWidget(desc_lbl)

        # Quick Presets Toolbar — Enable All (Complete Mode)
        preset_box = QFrame()
        preset_box.setStyleSheet(
            "background-color: #141721; border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 8px; padding: 4px;"
        )
        preset_layout = QHBoxLayout(preset_box)
        preset_layout.setContentsMargins(8, 6, 8, 6)
        preset_layout.setSpacing(8)

        pr_title = QLabel("Preset:")
        pr_title.setStyleSheet("font-weight: 600; font-size: 11px; color: #818CF8;")
        preset_layout.addWidget(pr_title)

        btn_pre_all = QPushButton("🌟 Enable All (Active)")
        btn_pre_all.setToolTip("All action buttons and drawer tools enabled (Complete Full Feature Mode)")
        btn_pre_all.setObjectName("secondaryBtn")
        btn_pre_all.clicked.connect(lambda: self._apply_button_preset("all"))
        preset_layout.addWidget(btn_pre_all)

        status_badge = QLabel("✓ Complete Layout — All action buttons enabled all the time")
        status_badge.setStyleSheet("color: #10B981; font-size: 11px; font-weight: 500; margin-left: 6px;")
        preset_layout.addWidget(status_badge)

        preset_layout.addStretch(1)
        layout.addWidget(preset_box)

        # Section 1: Main Transport & Player Bar Controls
        sec1 = QLabel("Main Player Controls (Always-Visible Row)")
        sec1.setProperty("class", "sectionHeader")
        layout.addWidget(sec1)

        grid1 = QGridLayout()
        grid1.setSpacing(8)

        self.chk_btn_play_pause = QCheckBox("Play / Pause / Replay Button (Core playback button)")
        self.chk_btn_play_pause.setChecked(True)
        self.chk_btn_play_pause.setEnabled(False)
        self.chk_btn_play_pause.setToolTip("Essential core playback control (always enabled)")
        grid1.addWidget(self.chk_btn_play_pause, 0, 0)

        self.chk_btn_speed = QCheckBox("Speed Pill (e.g. 1.2x on the left, click/scroll to change rate)")
        grid1.addWidget(self.chk_btn_speed, 0, 1)

        self.chk_btn_back = QCheckBox("Jump Backward Button (e.g. -25s)")
        grid1.addWidget(self.chk_btn_back, 1, 0)

        self.chk_btn_fwd = QCheckBox("Jump Forward Button (e.g. +5s)")
        grid1.addWidget(self.chk_btn_fwd, 1, 1)

        self.chk_btn_stop = QCheckBox("Stop Button (halt playback immediately)")
        grid1.addWidget(self.chk_btn_stop, 2, 0)

        self.chk_show_progress = QCheckBox("Timeline Scrubber (seek slider, current & total timecodes)")
        grid1.addWidget(self.chk_show_progress, 2, 1)

        self.chk_btn_mode_tag = QCheckBox("Speech Mode Badge (shows 'Speech' or 'Queued')")
        grid1.addWidget(self.chk_btn_mode_tag, 3, 0)

        self.chk_show_chunks = QCheckBox("Inline Buffered Progress on Timeline Bar (YouTube-style)")
        grid1.addWidget(self.chk_show_chunks, 3, 1)

        self.chk_btn_close = QCheckBox("Close / Hide Button (✕ dismiss popup)")
        grid1.addWidget(self.chk_btn_close, 4, 0)

        self.chk_btn_more = QCheckBox("More Tools Drawer Toggle Button (••• / Hotkey: M)")
        grid1.addWidget(self.chk_btn_more, 4, 1)

        self.chk_show_chunk_strip = QCheckBox("Show Legacy Chunk Pills Strip below Player (expands popup height)")
        self.chk_show_chunk_strip.setToolTip("Off by default to prevent popup height jumps; buffer status is shown directly inside the timeline progress bar.")
        grid1.addWidget(self.chk_show_chunk_strip, 5, 0, 1, 2)

        layout.addLayout(grid1)

        # Section 2: Expandable More Tools Drawer
        sec2 = QLabel("More Tools Drawer Actions (Press M to expand)")
        sec2.setProperty("class", "sectionHeader")
        layout.addWidget(sec2)

        grid2 = QGridLayout()
        grid2.setSpacing(8)

        self.chk_btn_transcript = QCheckBox("📜 Live Transcript Window [T] (companion window with word karaoke)")
        grid2.addWidget(self.chk_btn_transcript, 0, 0)

        self.chk_btn_cc = QCheckBox("💬 Closed Captions Subtitles [C] (on-screen movie subtitle overlay)")
        grid2.addWidget(self.chk_btn_cc, 0, 1)

        self.chk_btn_queue = QCheckBox("📋 Playback Queue Window [Q] (reorder, loop & track items)")
        grid2.addWidget(self.chk_btn_queue, 1, 0)

        self.chk_btn_ocr = QCheckBox("📷 OCR Screen Region [O] (drag selection over screen to read)")
        grid2.addWidget(self.chk_btn_ocr, 1, 1)

        self.chk_btn_save = QCheckBox("💾 Save Audio as MP3 (export current speech to file)")
        grid2.addWidget(self.chk_btn_save, 2, 0)

        self.chk_btn_settings = QCheckBox("⚙️ Settings Studio Shortcut (opens this settings window)")
        grid2.addWidget(self.chk_btn_settings, 2, 1)

        layout.addLayout(grid2)

        # Section 2.2: Action Buttons Text & Appearance Options
        sec_view = QLabel("Action Button Text & Appearance Options")
        sec_view.setProperty("class", "sectionHeader")
        layout.addWidget(sec_view)

        view_box = QFrame()
        view_box.setStyleSheet(
            "background-color: #141721; border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 8px; padding: 10px;"
        )
        view_vbox = QVBoxLayout(view_box)
        view_vbox.setSpacing(8)
        view_vbox.setContentsMargins(10, 8, 10, 8)

        lbl_app = QLabel("Choose how action buttons are displayed in the floating popup:")
        lbl_app.setStyleSheet("color: #94A3B8; font-size: 11px;")
        view_vbox.addWidget(lbl_app)

        self.rb_show_text = QRadioButton("Display the name next to each button icon (inside)")
        self.rb_show_text.setStyleSheet("font-weight: 500; font-size: 12px; color: #F1F5F9;")
        self.rb_show_text.setToolTip("Displays labeled buttons showing the feature name inside next to the icon (Comfortable mode)")

        self.rb_hide_text = QRadioButton("Hide the text (icon-only buttons)")
        self.rb_hide_text.setStyleSheet("font-weight: 500; font-size: 12px; color: #F1F5F9;")
        self.rb_hide_text.setToolTip("Displays sleek compact icon-only buttons with descriptive hover tooltips (Compact mode)")

        self.btn_group_view = QButtonGroup(self)
        self.btn_group_view.addButton(self.rb_show_text, 1)
        self.btn_group_view.addButton(self.rb_hide_text, 2)

        view_vbox.addWidget(self.rb_show_text)
        view_vbox.addWidget(self.rb_hide_text)
        layout.addWidget(view_box)

        self.cb_view_mode = QComboBox()
        self.cb_view_mode.addItem("Display the name next to each button icon (inside)", "comfortable")
        self.cb_view_mode.addItem("Hide the text (icon-only buttons)", "compact")
        self.cb_view_mode.setVisible(False)
        layout.addWidget(self.cb_view_mode)

        self.rb_show_text.toggled.connect(lambda checked: self.cb_view_mode.setCurrentIndex(0 if checked else 1))
        self.rb_hide_text.toggled.connect(lambda checked: self.cb_view_mode.setCurrentIndex(1 if checked else 0))


        # Section 2.3: Closed Captions & Subtitles Overlay (CC)
        sec_cc = QLabel("Closed Captions & Subtitles Overlay (CC)")
        sec_cc.setProperty("class", "sectionHeader")
        layout.addWidget(sec_cc)

        self.chk_subtitles_enabled = QCheckBox("Show Closed Captions Subtitle Overlay automatically when listening")
        self.chk_subtitles_enabled.setToolTip("Display movie-style subtitles overlay with word-level karaoke tracking")
        layout.addWidget(self.chk_subtitles_enabled)

        cc_grid = QGridLayout()
        cc_grid.setSpacing(8)

        cc_grid.addWidget(QLabel("Overlay Position:"), 0, 0)
        self.cb_subtitles_pos = QComboBox()
        self.cb_subtitles_pos.addItem("Bottom Center (Default)", "bottom_center")
        self.cb_subtitles_pos.addItem("Top Center", "top_center")
        self.cb_subtitles_pos.addItem("Bottom Left", "bottom_left")
        self.cb_subtitles_pos.addItem("Bottom Right", "bottom_right")
        self.cb_subtitles_pos.addItem("Top Left", "top_left")
        self.cb_subtitles_pos.addItem("Top Right", "top_right")
        cc_grid.addWidget(self.cb_subtitles_pos, 0, 1)

        cc_grid.addWidget(QLabel("Font Size:"), 1, 0)
        self.sp_subtitles_font_size = QSpinBox()
        self.sp_subtitles_font_size.setRange(12, 32)
        self.sp_subtitles_font_size.setValue(16)
        self.sp_subtitles_font_size.setSuffix(" pt")
        cc_grid.addWidget(self.sp_subtitles_font_size, 1, 1)

        cc_grid.addWidget(QLabel("Text Color:"), 2, 0)
        self.ed_subtitles_text_color = QLineEdit("#FFFFFF")
        self.ed_subtitles_text_color.setPlaceholderText("#FFFFFF")
        cc_grid.addWidget(self.ed_subtitles_text_color, 2, 1)

        cc_grid.addWidget(QLabel("Background Color:"), 3, 0)
        self.ed_subtitles_bg_color = QLineEdit("#0A0C10")
        self.ed_subtitles_bg_color.setPlaceholderText("#0A0C10")
        cc_grid.addWidget(self.ed_subtitles_bg_color, 3, 1)

        cc_grid.addWidget(QLabel("Display Width (% of Screen):"), 4, 0)
        width_row = QHBoxLayout()
        self.sl_subtitles_width = QSlider(Qt.Orientation.Horizontal)
        self.sl_subtitles_width.setRange(40, 95)
        self.sl_subtitles_width.setValue(80)
        self.lbl_subtitles_width = QLabel("80%")
        self.lbl_subtitles_width.setMinimumWidth(40)
        self.sl_subtitles_width.valueChanged.connect(lambda v: self.lbl_subtitles_width.setText(f"{v}%"))
        width_row.addWidget(self.sl_subtitles_width, 1)
        width_row.addWidget(self.lbl_subtitles_width)
        cc_grid.addLayout(width_row, 4, 1)

        layout.addLayout(cc_grid)

        cc_op_row = QHBoxLayout()
        cc_op_row.addWidget(QLabel("Background Opacity:"))
        self.sl_subtitles_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sl_subtitles_opacity.setRange(10, 100)
        self.sl_subtitles_opacity.setValue(85)
        self.lbl_subtitles_opacity = QLabel("85%")
        self.lbl_subtitles_opacity.setMinimumWidth(40)
        self.sl_subtitles_opacity.valueChanged.connect(lambda v: self.lbl_subtitles_opacity.setText(f"{v}%"))
        cc_op_row.addWidget(self.sl_subtitles_opacity, 1)
        cc_op_row.addWidget(self.lbl_subtitles_opacity)
        layout.addLayout(cc_op_row)

        self.chk_subtitles_karaoke = QCheckBox("Word-by-Word Karaoke Highlighting (vivid marker on currently spoken word)")
        layout.addWidget(self.chk_subtitles_karaoke)

        self.chk_subtitles_click_through = QCheckBox("Click-Through Mode (mouse clicks pass through subtitles to underlying windows)")
        layout.addWidget(self.chk_subtitles_click_through)

        self.chk_subtitles_auto_show = QCheckBox("Auto-show Movie Subtitle Bar during playback and auto-hide when idle")
        layout.addWidget(self.chk_subtitles_auto_show)

        # Section 2.5: Playback Jump Intervals
        sec_jump = QLabel("Playback Jump Intervals")
        sec_jump.setProperty("class", "sectionHeader")
        layout.addWidget(sec_jump)

        jump_row = QHBoxLayout()
        jump_row.addWidget(QLabel("Backward Jump:"))
        self.sp_jump_back = QSpinBox()
        self.sp_jump_back.setRange(1, 120)
        self.sp_jump_back.setValue(25)
        self.sp_jump_back.setSuffix(" s")
        self.sp_jump_back.setToolTip("Seconds to jump backward (displayed as e.g. -25 on the button)")
        jump_row.addWidget(self.sp_jump_back)

        jump_row.addSpacing(20)

        jump_row.addWidget(QLabel("Forward Jump:"))
        self.sp_jump_fwd = QSpinBox()
        self.sp_jump_fwd.setRange(1, 120)
        self.sp_jump_fwd.setValue(5)
        self.sp_jump_fwd.setSuffix(" s")
        self.sp_jump_fwd.setToolTip("Seconds to jump forward (displayed as e.g. +5 on the button)")
        jump_row.addWidget(self.sp_jump_fwd)

        jump_row.addStretch(1)
        layout.addLayout(jump_row)

        # Section 3: Popup Opacity, Transparency & Non-Intrusive Workflow
        sec_op = QLabel("Popup Opacity, Transparency & Non-Intrusive Workflow")
        sec_op.setProperty("class", "sectionHeader")
        layout.addWidget(sec_op)

        wf_row = QHBoxLayout()
        lbl_wf = QLabel("Popup Behavior Mode:")
        lbl_wf.setToolTip("Choose how the floating player stays out of your way while you read or work")
        wf_row.addWidget(lbl_wf)
        self.cb_workflow_mode = QComboBox()
        self.cb_workflow_mode.addItem("Standard — Solid while playing, fade when finished", "standard")
        self.cb_workflow_mode.addItem("Unobtrusive Ghost — Dim while playing so you can read through it", "unobtrusive")
        self.cb_workflow_mode.addItem("Auto Edge-Peek — Tuck into a 14px screen-edge tab until hovered", "edge_peek")
        self.cb_workflow_mode.addItem("Idle Corner Orb — Shrink into a compact corner orb when idle", "idle_orb")
        wf_row.addWidget(self.cb_workflow_mode, 1)

        orb_row = QHBoxLayout()
        orb_lbl = QLabel("Idle Corner Orb Position:")
        orb_lbl.setStyleSheet("font-size: 11px; color: #94A3B8;")
        orb_row.addWidget(orb_lbl)
        self.cb_idle_orb_corner = QComboBox()
        self.cb_idle_orb_corner.addItem("Bottom-Left (Default)", "bottom_left")
        self.cb_idle_orb_corner.addItem("Bottom-Right", "bottom_right")
        self.cb_idle_orb_corner.addItem("Top-Left", "top_left")
        self.cb_idle_orb_corner.addItem("Top-Right", "top_right")
        orb_row.addWidget(self.cb_idle_orb_corner, 1)
        layout.addLayout(orb_row)
        layout.addLayout(wf_row)

        unob_row = QHBoxLayout()
        lbl_unob = QLabel("Unobtrusive Ghost Opacity:")
        lbl_unob.setToolTip("Transparency while playing in Unobtrusive Ghost mode when mouse is away (10% - 85%)")
        unob_row.addWidget(lbl_unob)
        self.sl_unobtrusive_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sl_unobtrusive_opacity.setRange(10, 85)
        self.sl_unobtrusive_opacity.setValue(30)
        self.sl_unobtrusive_opacity.setSingleStep(5)
        self.lbl_unobtrusive_opacity = QLabel("30%")
        self.lbl_unobtrusive_opacity.setMinimumWidth(40)
        self.sl_unobtrusive_opacity.valueChanged.connect(lambda v: self.lbl_unobtrusive_opacity.setText(f"{v}%"))
        unob_row.addWidget(self.sl_unobtrusive_opacity, 1)
        unob_row.addWidget(self.lbl_unobtrusive_opacity)
        layout.addLayout(unob_row)

        op_row = QHBoxLayout()
        lbl_active_op = QLabel("Active Opacity (Playing/Paused):")
        lbl_active_op.setToolTip("Opacity while actively playing, synthesizing, or paused (20% - 100%)")
        op_row.addWidget(lbl_active_op)
        self.sl_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sl_opacity.setRange(20, 100)
        self.sl_opacity.setValue(100)
        self.sl_opacity.setSingleStep(5)
        self.sl_opacity.setToolTip("Opacity while speech is active (20% - 100%)")
        self.lbl_opacity = QLabel("100%")
        self.lbl_opacity.setMinimumWidth(40)
        self.sl_opacity.valueChanged.connect(lambda v: self.lbl_opacity.setText(f"{v}%"))
        op_row.addWidget(self.sl_opacity, 1)
        op_row.addWidget(self.lbl_opacity)
        layout.addLayout(op_row)

        self.chk_idle_fading = QCheckBox("Enable Idle Transparency Fading (Fade when inactive)")
        self.chk_idle_fading.setToolTip("Uncheck to keep popup solid at active opacity and disable idle fading completely")
        self.chk_idle_fading.toggled.connect(self._on_idle_fading_toggled)
        layout.addWidget(self.chk_idle_fading)

        idle_op_row = QHBoxLayout()
        lbl_idle_op = QLabel("Idle & Finished Transparency:")
        lbl_idle_op.setToolTip("Pass-through transparency when idle or audio finishes (5% - 100%)")
        idle_op_row.addWidget(lbl_idle_op)
        self.sl_idle_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sl_idle_opacity.setRange(5, 100)
        self.sl_idle_opacity.setValue(15)
        self.sl_idle_opacity.setSingleStep(5)
        self.sl_idle_opacity.setToolTip("Lower values = more transparent (5% - 100%)")
        self.lbl_idle_opacity = QLabel("15%")
        self.lbl_idle_opacity.setMinimumWidth(40)
        self.sl_idle_opacity.valueChanged.connect(lambda v: self.lbl_idle_opacity.setText(f"{v}%"))
        idle_op_row.addWidget(self.sl_idle_opacity, 1)
        idle_op_row.addWidget(self.lbl_idle_opacity)
        layout.addLayout(idle_op_row)

        idle_delay_row = QHBoxLayout()
        lbl_idle_delay = QLabel("Idle Fade Timeout:")
        lbl_idle_delay.setToolTip("Seconds of inactivity after playback finishes before fading to idle transparency (1s - 60s)")
        idle_delay_row.addWidget(lbl_idle_delay)
        self.sp_idle_timeout = QSpinBox()
        self.sp_idle_timeout.setRange(1, 60)
        self.sp_idle_timeout.setValue(5)
        self.sp_idle_timeout.setSuffix(" s")
        self.sp_idle_timeout.setToolTip("Seconds before the floating player fades to idle transparency (1s - 60s)")
        idle_delay_row.addWidget(self.sp_idle_timeout)
        idle_delay_row.addStretch(1)
        layout.addLayout(idle_delay_row)

        op_hint = QLabel("Tip: Hover restores 100% opacity • Ctrl+Scroll tunes opacity live • Middle-Click / Shift+D flips corner • H tucks to screen edge.")
        op_hint.setStyleSheet("color: #94A3B8; font-size: 10px; font-style: italic;")
        op_hint.setWordWrap(True)
        layout.addWidget(op_hint)

        # Section 4: Drawer Tools Display Order
        sec_ord = QLabel("Drawer Tools Left-to-Right Display Order")
        sec_ord.setProperty("class", "sectionHeader")
        layout.addWidget(sec_ord)

        ord_row = QHBoxLayout()
        self.list_drawer_order = QListWidget()
        self.list_drawer_order.setMaximumHeight(140)
        self.list_drawer_order.setStyleSheet(
            "background-color: #161822; border: 1px solid rgba(255,255,255,0.1); border-radius: 6px; padding: 4px;"
        )
        ord_row.addWidget(self.list_drawer_order, 1)

        btn_ord_col = QVBoxLayout()
        btn_ord_up = QPushButton("▲ Move Up")
        btn_ord_up.setObjectName("secondaryBtn")
        btn_ord_up.clicked.connect(lambda: self._move_drawer_item(-1))
        btn_ord_down = QPushButton("▼ Move Down")
        btn_ord_down.setObjectName("secondaryBtn")
        btn_ord_down.clicked.connect(lambda: self._move_drawer_item(1))
        btn_ord_col.addWidget(btn_ord_up)
        btn_ord_col.addWidget(btn_ord_down)
        btn_ord_col.addStretch(1)
        ord_row.addLayout(btn_ord_col)
        layout.addLayout(ord_row)

        # Section 5: Keyboard Shortcuts Remapper
        sec_hk = QLabel("Single-Key Hotkey Remapper")
        sec_hk.setProperty("class", "sectionHeader")
        layout.addWidget(sec_hk)

        hk_grid = QGridLayout()
        hk_grid.setSpacing(6)
        self.hk_inputs = {}
        hotkey_defs = [
            ('transcript', 'Live Transcript', 'T'),
            ('subtitles', 'Closed Captions / CC', 'C'),
            ('queue', 'Queue Window', 'Q'),
            ('ocr', 'OCR Region', 'O'),
            ('more', 'More Tools Toggle', 'M'),
            ('stop', 'Stop Playback', 'S'),
        ]
        for idx, (hk_key, label, def_val) in enumerate(hotkey_defs):
            r, c = divmod(idx, 2)
            lbl = QLabel(f"{label}:")
            lbl.setStyleSheet("font-size: 11px;")
            ed = QLineEdit()
            ed.setMaxLength(1)
            ed.setFixedWidth(40)
            ed.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ed.setText(def_val)
            self.hk_inputs[hk_key] = ed
            row_box = QHBoxLayout()
            row_box.addWidget(lbl)
            row_box.addWidget(ed)
            row_box.addStretch(1)
            hk_grid.addLayout(row_box, r, c)
        layout.addLayout(hk_grid)

        # Section 6: Drawer Behavior & Display Preferences
        sec3 = QLabel("Drawer Behavior & Automation")
        sec3.setProperty("class", "sectionHeader")
        layout.addWidget(sec3)

        self.chk_expand_drawer = QCheckBox("Always keep More Tools Drawer expanded by default on popup launch")
        layout.addWidget(self.chk_expand_drawer)

        layout.addStretch(1)
        scroll.setWidget(w)
        return scroll

    def _move_drawer_item(self, direction: int):
        row = self.list_drawer_order.currentRow()
        if row < 0:
            return
        new_row = row + direction
        if 0 <= new_row < self.list_drawer_order.count():
            item = self.list_drawer_order.takeItem(row)
            self.list_drawer_order.insertItem(new_row, item)
            self.list_drawer_order.setCurrentRow(new_row)

    def _build_player_filter_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(10)
        layout.setContentsMargins(8, 8, 8, 8)

        sec1 = QLabel('Floating On-Screen Player HUD')
        sec1.setProperty('class', 'sectionHeader')
        layout.addWidget(sec1)

        self.chk_show_player = QCheckBox('Show Floating Player popup automatically when speaking')
        layout.addWidget(self.chk_show_player)

        self.chk_enable_replay = QCheckBox('Keep Floating Player open at end of speech for instant Replay / Seeking')
        layout.addWidget(self.chk_enable_replay)

        self.chk_duck_audio = QCheckBox('Automatically duck background audio (Spotify, Firefox) while speaking')
        layout.addWidget(self.chk_duck_audio)

        duck_row = QHBoxLayout()
        duck_lbl = QLabel('Background Ducking Depth:')
        duck_lbl.setStyleSheet('font-size: 11px; font-weight: 500;')
        duck_row.addWidget(duck_lbl)
        self.sl_duck_volume = QSlider(Qt.Orientation.Horizontal)
        self.sl_duck_volume.setRange(5, 90)
        self.sl_duck_volume.setSingleStep(5)
        self.lbl_duck_volume = QLabel('25%')
        self.lbl_duck_volume.setMinimumWidth(42)
        self.sl_duck_volume.valueChanged.connect(lambda v: self.lbl_duck_volume.setText(f'{v}%'))
        duck_row.addWidget(self.sl_duck_volume, 1)
        duck_row.addWidget(self.lbl_duck_volume)
        layout.addLayout(duck_row)

        self.chk_crossfade = QCheckBox('Smooth inter-segment crossfade & gapless playback transitions')
        layout.addWidget(self.chk_crossfade)

        self.chk_auto_pause_bt = QCheckBox('Auto-pause playback when Bluetooth headphones disconnect (rewind 3s on reconnect)')
        layout.addWidget(self.chk_auto_pause_bt)

        self.chk_encrypt_cache = QCheckBox('Encrypt audio cache at rest (AES-256 via Keyring / Fernet)')
        layout.addWidget(self.chk_encrypt_cache)

        theme_row = QHBoxLayout()
        theme_lbl = QLabel('HUD Theme:')
        theme_lbl.setStyleSheet('font-size: 11px; font-weight: 500;')
        theme_row.addWidget(theme_lbl)
        self.cb_theme = QComboBox()
        self.cb_theme.addItem('System Default (Auto-detect)', 'auto')
        self.cb_theme.addItem('Studio Dark', 'dark')
        self.cb_theme.addItem('Clean Light', 'light')
        theme_row.addWidget(self.cb_theme)
        theme_row.addStretch(1)
        layout.addLayout(theme_row)

        pos_row = QHBoxLayout()
        btn_reset_pos = QPushButton('Reset Floating Player && Queue Positions')
        btn_reset_pos.setObjectName('secondaryBtn')
        btn_reset_pos.clicked.connect(self._reset_positions)
        pos_row.addWidget(btn_reset_pos)
        pos_row.addStretch(1)
        layout.addLayout(pos_row)

        sec2 = QLabel('Smart Text & Markdown Filtering (Obsidian-style)')
        sec2.setProperty('class', 'sectionHeader')
        layout.addWidget(sec2)

        self.chk_filter_md = QCheckBox('Clean Markdown formatting (headings, bold, links, tables, frontmatter)')
        layout.addWidget(self.chk_filter_md)

        self.chk_filter_urls = QCheckBox('Strip raw web URLs (https://…) so links are not spelled out')
        layout.addWidget(self.chk_filter_urls)

        self.chk_filter_code = QCheckBox('Skip fenced code blocks (```…```) when reading technical notes')
        layout.addWidget(self.chk_filter_code)

        code_mode_row = QHBoxLayout()
        code_mode_lbl = QLabel('Code Block Handling:')
        code_mode_lbl.setStyleSheet('font-size: 11px; font-weight: 500;')
        code_mode_row.addWidget(code_mode_lbl)
        self.cb_code_block_mode = QComboBox()
        self.cb_code_block_mode.addItem('Read code', 'read')
        self.cb_code_block_mode.addItem('Announce "Code block"', 'announce')
        self.cb_code_block_mode.addItem('Skip code blocks', 'skip')
        code_mode_row.addWidget(self.cb_code_block_mode)
        code_mode_row.addStretch(1)
        layout.addLayout(code_mode_row)

        self.chk_skip_citations = QCheckBox('Skip inline academic citations [1, 2], (Smith, 2024)')
        layout.addWidget(self.chk_skip_citations)

        self.chk_skip_footnotes = QCheckBox('Skip Figure/Table captions & footnote lines')
        layout.addWidget(self.chk_skip_footnotes)

        self.chk_replace_symbols = QCheckBox('Speak comparison & math symbols naturally (>=, <=, 320x240, ≈)')
        layout.addWidget(self.chk_replace_symbols)

        self.chk_use_lexicon = QCheckBox('Apply Custom Pronunciation Lexicon (kubectl → kube control, PyQt6 → Pie Cute 6)')
        layout.addWidget(self.chk_use_lexicon)

        self.txt_lexicon = QPlainTextEdit()
        self.txt_lexicon.setPlaceholderText('term = spoken alias (one per line, e.g. kubectl = kube control)')
        self.txt_lexicon.setMaximumHeight(68)
        layout.addWidget(self.txt_lexicon)

        # Pronunciation verification & testing loop
        lex_test_box = QHBoxLayout()
        self.ed_lex_word = QLineEdit()
        self.ed_lex_word.setPlaceholderText('Word (e.g. CUDA)')
        self.ed_lex_alias = QLineEdit()
        self.ed_lex_alias.setPlaceholderText('Phonetic alias (e.g. koo-duh)')
        btn_speak_preview = QPushButton('🔊 Listen Preview')
        btn_speak_preview.setObjectName('secondaryBtn')
        btn_speak_preview.clicked.connect(self._speak_lexicon_preview)
        btn_test_pronounce = QPushButton('Verify with Whisper AI')
        btn_test_pronounce.setObjectName('secondaryBtn')
        btn_test_pronounce.clicked.connect(self._verify_with_whisper)
        btn_add_to_lexicon = QPushButton('Add to Lexicon')
        btn_add_to_lexicon.setObjectName('secondaryBtn')
        btn_add_to_lexicon.clicked.connect(self._add_to_lexicon)
        btn_import_lex = QPushButton('Import Dev Lexicon')
        btn_import_lex.setObjectName('secondaryBtn')
        btn_import_lex.clicked.connect(self._import_dev_lexicon)
        lex_test_box.addWidget(self.ed_lex_word)
        lex_test_box.addWidget(self.ed_lex_alias)
        lex_test_box.addWidget(btn_speak_preview)
        lex_test_box.addWidget(btn_test_pronounce)
        lex_test_box.addWidget(btn_add_to_lexicon)
        lex_test_box.addWidget(btn_import_lex)
        layout.addLayout(lex_test_box)

        sec3 = QLabel('Cadence & Punctuation Pauses')
        sec3.setProperty('class', 'sectionHeader')
        layout.addWidget(sec3)

        self.chk_adaptive_prosody = QCheckBox('Adaptive Pitch & Speed Prosody (inflect parentheticals and bracketed notes)')
        layout.addWidget(self.chk_adaptive_prosody)

        self.chk_auto_scroll = QCheckBox('Auto-Scroll Active Window with Speech (xdotool Down key on paragraph boundaries)')
        layout.addWidget(self.chk_auto_scroll)

        self.chk_pause_punct = QCheckBox('Insert extra silence between major punctuation clauses')
        layout.addWidget(self.chk_pause_punct)

        pacing_row = QHBoxLayout()
        pacing_lbl = QLabel('Pause Pacing:')
        pacing_lbl.setStyleSheet('font-size: 11px; font-weight: 500;')
        pacing_row.addWidget(pacing_lbl)
        self.cb_pause_pacing = QComboBox()
        self.cb_pause_pacing.addItem('Tight (Fast)', 'tight')
        self.cb_pause_pacing.addItem('Natural (Default)', 'natural')
        self.cb_pause_pacing.addItem('Relaxed (Audiobook)', 'relaxed')
        pacing_row.addWidget(self.cb_pause_pacing)
        pacing_row.addStretch(1)
        layout.addLayout(pacing_row)

        delay_row = QHBoxLayout()
        delay_row.addWidget(QLabel('Inter-clause Pause Delay (ms):'))
        self.sp_pause_delay = QSpinBox()
        self.sp_pause_delay.setRange(0, 2000)
        self.sp_pause_delay.setSingleStep(25)
        delay_row.addWidget(self.sp_pause_delay)
        delay_row.addStretch(1)
        layout.addLayout(delay_row)

        sec_chunk = QLabel('Audio Chunking & Latency Tuning')
        sec_chunk.setProperty('class', 'sectionHeader')
        layout.addWidget(sec_chunk)

        chunk_row = QHBoxLayout()
        chunk_row.addWidget(QLabel('Initial Chunk Size (chars):'))
        self.sp_first_chunk = QSpinBox()
        self.sp_first_chunk.setRange(60, 400)
        self.sp_first_chunk.setValue(140)
        self.sp_first_chunk.setSingleStep(10)
        self.sp_first_chunk.setToolTip('Smaller size (<150 chars) starts playback in <0.4s while subsequent chunks synthesize in parallel')
        chunk_row.addWidget(self.sp_first_chunk)

        chunk_row.addWidget(QLabel('Segment Size (chars):'))
        self.sp_max_segment = QSpinBox()
        self.sp_max_segment.setRange(100, 800)
        self.sp_max_segment.setValue(280)
        self.sp_max_segment.setSingleStep(20)
        self.sp_max_segment.setToolTip('Size of subsequent speech segments processed in parallel')
        chunk_row.addWidget(self.sp_max_segment)
        chunk_row.addStretch(1)
        layout.addLayout(chunk_row)

        sec_audio_eq = QLabel('Voice Clarity & Audio Enhancement')
        sec_audio_eq.setProperty('class', 'sectionHeader')
        layout.addWidget(sec_audio_eq)

        self.chk_voice_clarity = QCheckBox('Enable Voice Clarity EQ Profile (vocal presence boost & 100Hz rumble highpass filter)')
        layout.addWidget(self.chk_voice_clarity)

        self.chk_speed_pitch = QCheckBox('Speed-Scaled Pitch Compensation (subtle pitch grounding at high speeds >1.5x)')
        layout.addWidget(self.chk_speed_pitch)

        layout.addStretch(1)
        return w

    def _build_translate_bench_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(10)
        layout.setContentsMargins(8, 8, 8, 8)

        sec1 = QLabel('Optional Pre-Speech Translation')
        sec1.setProperty('class', 'sectionHeader')
        layout.addWidget(sec1)

        self.chk_trans_enabled = QCheckBox('Translate text before speaking')
        layout.addWidget(self.chk_trans_enabled)

        form = QFormLayout()
        form.setSpacing(8)
        self.cb_trans_provider = QComboBox()
        for p in self.shared.get('translation_providers', []):
            self.cb_trans_provider.addItem(p['name'], p['code'])
        form.addRow('Provider:', self.cb_trans_provider)

        self.cb_trans_target = QComboBox()
        for t in self.shared.get('translation_languages', []):
            self.cb_trans_target.addItem(t['name'], t['code'])
        form.addRow('Target Language:', self.cb_trans_target)

        self.ed_trans_key = QLineEdit()
        self.ed_trans_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_trans_key.setPlaceholderText('DeepL or Google Cloud API Key')
        form.addRow('API Key:', self.ed_trans_key)
        layout.addLayout(form)

        # Quick Speak & Export Test Bench
        sec2 = QLabel('Quick Speak & MP3 Export Bench')
        sec2.setProperty('class', 'sectionHeader')
        layout.addWidget(sec2)

        self.txt_bench = QPlainTextEdit()
        self.txt_bench.setPlaceholderText(
            'Paste or type any English, Arabic, or German text here to test speaking or export directly to MP3…'
        )
        self.txt_bench.setMaximumHeight(95)
        layout.addWidget(self.txt_bench)

        bench_btns = QHBoxLayout()
        btn_speak_now = QPushButton('▶  Speak Text')
        btn_speak_now.setObjectName('primaryBtn')
        btn_speak_now.clicked.connect(self._on_bench_speak)
        bench_btns.addWidget(btn_speak_now)

        btn_queue_now = QPushButton('+  Add to Queue')
        btn_queue_now.setObjectName('secondaryBtn')
        btn_queue_now.clicked.connect(self._on_bench_queue)
        bench_btns.addWidget(btn_queue_now)

        btn_export_mp3 = QPushButton('⬇  Export MP3…')
        btn_export_mp3.setObjectName('secondaryBtn')
        btn_export_mp3.clicked.connect(self._on_bench_export)
        bench_btns.addWidget(btn_export_mp3)

        btn_ocr_region = QPushButton('📷  OCR Screen Region')
        btn_ocr_region.setObjectName('secondaryBtn')
        btn_ocr_region.clicked.connect(self._on_bench_ocr)
        bench_btns.addWidget(btn_ocr_region)
        bench_btns.addStretch(1)
        layout.addLayout(bench_btns)

        # Cache Management
        sec3 = QLabel('Audio Cache (~/.cache/speak-aloud)')
        sec3.setProperty('class', 'sectionHeader')
        layout.addWidget(sec3)

        cache_row = QHBoxLayout()
        self.lbl_cache_info = QLabel('')
        cache_row.addWidget(self.lbl_cache_info, 1)
        btn_clear_cache = QPushButton('Clear Audio Cache')
        btn_clear_cache.setObjectName('secondaryBtn')
        btn_clear_cache.clicked.connect(self._clear_cache)
        cache_row.addWidget(btn_clear_cache)
        layout.addLayout(cache_row)

        self._refresh_cache_stats()
        layout.addStretch(1)
        return w

    def _make_rate_slider(self):
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(-50, 100)
        sl.setSingleStep(5)
        lbl = QLabel('+50%')
        lbl.setMinimumWidth(48)
        sl.valueChanged.connect(lambda v: lbl.setText(f'{v:+d}%'))
        return sl, lbl

    def _wrap_slider(self, slider: QSlider, label: QLabel) -> QWidget:
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(8)
        hl.addWidget(slider, 1)
        hl.addWidget(label)
        return w

    def _set_combo_by_data(self, cb: QComboBox, value: str):
        for i in range(cb.count()):
            if cb.itemData(i) == value:
                cb.setCurrentIndex(i)
                return
        # If custom voice not in list, add it
        if value:
            cb.insertItem(0, f'{value} (Custom)', value)
            cb.setCurrentIndex(0)

    def _load_values(self):
        try:
            st = TTSSettingsStore().load()
        except Exception:
            st = {}

        en_v = read_cfg('voice', st.get('voice_en', self.defaults.get('voice', 'en-US-ChristopherNeural')))
        ar_v = read_cfg('arabic_voice', st.get('voice_ar', self.defaults.get('arabic_voice', 'ar-SA-HamedNeural')))
        de_v = read_cfg('german_voice', st.get('voice_de', self.defaults.get('german_voice', 'de-DE-ConradNeural')))
        self._set_combo_by_data(self.cb_en_voice, en_v)
        self._set_combo_by_data(self.cb_ar_voice, ar_v)
        self._set_combo_by_data(self.cb_de_voice, de_v)
        self.ed_custom_voice.setText(st.get('custom_voice', read_cfg('custom_voice', '')))

        en_r = max(-50, min(100, read_int_cfg('rate', self.defaults.get('rate', 50))))
        ar_r = max(-50, min(100, read_int_cfg('arabic_rate', self.defaults.get('arabic_rate', 30))))
        de_r = max(-50, min(100, read_int_cfg('german_rate', self.defaults.get('german_rate', 30))))
        self.sl_en_rate.setValue(en_r)
        self.lbl_en_rate.setText(f'{en_r:+d}%')
        self.sl_ar_rate.setValue(ar_r)
        self.lbl_ar_rate.setText(f'{ar_r:+d}%')
        self.sl_de_rate.setValue(de_r)
        self.lbl_de_rate.setText(f'{de_r:+d}%')

        src_lang = read_cfg('source_language', self.defaults.get('source_language', 'auto'))
        self._set_combo_by_data(self.cb_source_lang, src_lang)

        en_engine = str(st.get('en_engine', read_cfg('en_engine', 'auto'))).strip().lower()
        if en_engine not in ('auto', 'edge', 'supertonic', 'kokoro', 'piper'):
            en_engine = 'auto'
        self._set_combo_by_data(self.cb_en_engine, en_engine)

        kokoro_v = str(st.get('kokoro_voice', read_cfg('kokoro_voice', 'af_heart'))).strip() or 'af_heart'
        self._set_combo_by_data(self.cb_kokoro_voice, kokoro_v)

        try:
            spd = float(read_cfg('global_speed', str(self.defaults.get('global_speed', 1.0))))
        except ValueError:
            spd = 1.0
        self.sl_speed.setValue(max(50, min(200, int(round(spd * 100)))))

        pitch_str = read_cfg('pitch', '+0Hz')
        try:
            m = re.match(r'^([+-]?[0-9]+)', pitch_str)
            p_val = int(m.group(1)) if m else 0
        except Exception:
            p_val = 0
        self.sl_pitch.setValue(max(-25, min(25, p_val)))
        self.lbl_pitch.setText(f'{p_val:+d}Hz')

        self.chk_show_player.setChecked(read_bool_cfg('show_hud', read_bool_cfg('show_floating_player', True)))
        self.chk_enable_replay.setChecked(read_bool_cfg('replay_at_end', read_bool_cfg('enable_replay', True)))
        self.chk_duck_audio.setChecked(read_bool_cfg('duck_background_audio', False))
        try:
            duck_pct = int(float(str(st.get('duck_volume_percent', read_cfg('duck_volume_percent', '25'))).strip('%')))
        except Exception:
            duck_pct = 25
        duck_pct = max(5, min(90, duck_pct))
        self.sl_duck_volume.setValue(duck_pct)
        self.lbl_duck_volume.setText(f'{duck_pct}%')
        self.chk_crossfade.setChecked(read_bool_cfg('crossfade_audio', True))
        self.chk_auto_pause_bt.setChecked(read_bool_cfg('auto_pause_bluetooth', True))
        self.chk_encrypt_cache.setChecked(read_bool_cfg('encrypt_audio_cache', False))
        theme_val = read_cfg('ui_theme', 'auto').strip().lower()
        if theme_val not in ('auto', 'dark', 'light'):
            theme_val = 'auto'
        self._set_combo_by_data(self.cb_theme, theme_val)
        if hasattr(self, 'ed_obs_vault'):
            self.ed_obs_vault.setText(read_cfg('obsidian_vault', ''))
        if hasattr(self, 'ed_anki_deck'):
            self.ed_anki_deck.setText(read_cfg('anki_deck', 'Default'))
        if hasattr(self, 'ed_anki_model'):
            self.ed_anki_model.setText(read_cfg('anki_model', 'Basic'))
        self.chk_adaptive_prosody.setChecked(read_bool_cfg('adaptive_prosody', True))
        self.chk_auto_scroll.setChecked(read_bool_cfg('auto_scroll_window', False))
        self.sp_first_chunk.setValue(max(60, min(400, read_int_cfg('first_chunk_max', 140, strip_chars=''))))
        self.sp_max_segment.setValue(max(100, min(800, read_int_cfg('max_segment_chars', 280, strip_chars=''))))
        self.chk_voice_clarity.setChecked(read_bool_cfg('voice_clarity_eq', False))
        self.chk_speed_pitch.setChecked(read_bool_cfg('speed_pitch_compensation', True))
        # Popup Player Buttons
        self.chk_btn_speed.setChecked(read_bool_cfg('hud_btn_speed', True))
        self.chk_btn_mode_tag.setChecked(read_bool_cfg('hud_btn_mode_tag', True))
        self.chk_btn_back.setChecked(read_bool_cfg('hud_btn_back', True))
        self.chk_btn_fwd.setChecked(read_bool_cfg('hud_btn_fwd', True))
        self.chk_btn_stop.setChecked(read_bool_cfg('hud_btn_stop', True))
        self.chk_show_progress.setChecked(read_bool_cfg('hud_show_progress', True))
        self.chk_show_chunks.setChecked(read_bool_cfg('hud_show_chunks', True))
        self.chk_show_chunk_strip.setChecked(read_bool_cfg('hud_show_chunk_strip', False))
        self.chk_btn_close.setChecked(read_bool_cfg('hud_btn_close', True))
        self.chk_btn_more.setChecked(read_bool_cfg('hud_btn_more', True))
        self.chk_btn_transcript.setChecked(read_bool_cfg('hud_btn_transcript', True))
        self.chk_btn_cc.setChecked(read_bool_cfg('hud_btn_cc', True))
        self.chk_btn_queue.setChecked(read_bool_cfg('hud_btn_queue', True))
        self.chk_btn_ocr.setChecked(read_bool_cfg('hud_btn_ocr', True))
        self.chk_btn_save.setChecked(read_bool_cfg('hud_btn_save', True))
        self.chk_btn_settings.setChecked(read_bool_cfg('hud_btn_settings', True))
        self.chk_expand_drawer.setChecked(read_bool_cfg('hud_expand_tools_drawer', False))

        # Action Button Text & Appearance: Display Name next to icon vs Hide text
        vm = read_cfg('hud_view_mode', 'compact').lower()
        if vm == 'comfortable':
            self.rb_show_text.setChecked(True)
            self.cb_view_mode.setCurrentIndex(0)
        else:
            self.rb_hide_text.setChecked(True)
            self.cb_view_mode.setCurrentIndex(1)

        # Closed Captions & Subtitles Overlay
        self.chk_subtitles_enabled.setChecked(read_bool_cfg('subtitles_enabled', False))
        sub_pos = read_cfg('subtitles_position', 'bottom_center').lower()
        idx_pos = self.cb_subtitles_pos.findData(sub_pos)
        if idx_pos >= 0:
            self.cb_subtitles_pos.setCurrentIndex(idx_pos)
        self.sp_subtitles_font_size.setValue(read_int_cfg('subtitles_font_size', 16, strip_chars=''))
        try:
            sub_op_val = float(read_cfg('subtitles_bg_opacity', '0.85'))
            self.sl_subtitles_opacity.setValue(max(10, min(100, int(round(sub_op_val * 100)))))
        except Exception:
            self.sl_subtitles_opacity.setValue(85)
        self.lbl_subtitles_opacity.setText(f"{self.sl_subtitles_opacity.value()}%")
        self.ed_subtitles_text_color.setText(read_cfg('subtitles_text_color', '#FFFFFF'))
        self.ed_subtitles_bg_color.setText(read_cfg('subtitles_bg_color', '#0A0C10'))
        self.chk_subtitles_karaoke.setChecked(read_bool_cfg('subtitles_karaoke', True))
        self.chk_subtitles_click_through.setChecked(read_bool_cfg('subtitles_click_through', True))
        self.chk_subtitles_auto_show.setChecked(read_bool_cfg('subtitles_auto_show', False))
        try:
            self.sl_subtitles_width.setValue(max(40, min(95, read_int_cfg('subtitles_width_percent', 80, strip_chars=''))))
        except Exception:
            self.sl_subtitles_width.setValue(80)
        self.lbl_subtitles_width.setText(f"{self.sl_subtitles_width.value()}%")

        # Refresh Audio Output Devices list
        self._refresh_audio_devices()

        # Popup Opacity, Transparency & Workflow Mode
        wf_mode = read_cfg('hud_workflow_mode', 'standard').lower()
        idx_wf = self.cb_workflow_mode.findData(wf_mode)
        self.cb_workflow_mode.setCurrentIndex(idx_wf if idx_wf >= 0 else 0)
        orb_corner = read_cfg('hud_idle_orb_corner', 'bottom_left').lower()
        idx_orb = self.cb_idle_orb_corner.findData(orb_corner)
        self.cb_idle_orb_corner.setCurrentIndex(idx_orb if idx_orb >= 0 else 0)
        try:
            unob_val = float(read_cfg('hud_unobtrusive_opacity', '0.30'))
            self.sl_unobtrusive_opacity.setValue(max(10, min(85, int(round(unob_val * 100)))))
        except Exception:
            self.sl_unobtrusive_opacity.setValue(30)
        self.lbl_unobtrusive_opacity.setText(f"{self.sl_unobtrusive_opacity.value()}%")

        try:
            op_val = float(read_cfg('hud_opacity', '1.00'))
            self.sl_opacity.setValue(max(20, min(100, int(round(op_val * 100)))))
        except Exception:
            self.sl_opacity.setValue(100)
        self.lbl_opacity.setText(f"{self.sl_opacity.value()}%")

        fading_enabled = read_bool_cfg('hud_idle_fading_enabled', True)
        self.chk_idle_fading.setChecked(fading_enabled)

        try:
            idle_op_val = float(read_cfg('hud_idle_opacity', '0.15'))
            self.sl_idle_opacity.setValue(max(5, min(100, int(round(idle_op_val * 100)))))
        except Exception:
            self.sl_idle_opacity.setValue(15)
        self.lbl_idle_opacity.setText(f"{self.sl_idle_opacity.value()}%")

        self.sp_idle_timeout.setValue(max(1, min(60, read_int_cfg('hud_idle_timeout_sec', 5, strip_chars=''))))
        self._on_idle_fading_toggled(fading_enabled)

        # Playback Jump Intervals
        self.sp_jump_back.setValue(max(1, min(120, read_int_cfg('jump_backward_sec', 25, strip_chars=''))))
        self.sp_jump_fwd.setValue(max(1, min(120, read_int_cfg('jump_forward_sec', 5, strip_chars=''))))

        # Drawer Display Order
        drawer_labels = {
            'transcript': 'Live Transcript',
            'cc': '💬 Subtitles / CC',
            'queue': 'Queue Manager',
            'ocr': 'OCR Region',
            'save': 'Save Passage',
            'settings': 'Settings Studio',
        }
        order_str = read_cfg('hud_drawer_order', '').strip()
        custom_keys = [k.strip() for k in order_str.split(',') if k.strip() in drawer_labels] if order_str else []
        default_keys = ['transcript', 'cc', 'queue', 'ocr', 'save', 'settings']
        final_keys = custom_keys + [k for k in default_keys if k not in custom_keys]

        self.list_drawer_order.clear()
        for k in final_keys:
            item = QListWidgetItem(drawer_labels.get(k, k))
            item.setData(Qt.ItemDataRole.UserRole, k)
            self.list_drawer_order.addItem(item)

        # Single-Key Hotkeys
        raw_hk = read_cfg('custom_hotkeys', '')
        parsed_hk = {}
        if raw_hk:
            try:
                parsed_hk = json.loads(raw_hk)
            except Exception:
                pass
        for k, ed in self.hk_inputs.items():
            if k in parsed_hk and parsed_hk[k]:
                ed.setText(str(parsed_hk[k]).upper()[:1])

        self.chk_filter_md.setChecked(read_bool_cfg('filter_markdown', True))
        self.chk_filter_urls.setChecked(read_bool_cfg('filter_urls', True))
        self.chk_filter_code.setChecked(read_bool_cfg('skip_code', read_bool_cfg('filter_code', False)))
        cb_mode = str(st.get('code_block_mode', read_cfg('code_block_mode', 'skip' if self.chk_filter_code.isChecked() else 'read'))).strip().lower()
        if cb_mode not in ('read', 'announce', 'skip'):
            cb_mode = 'read'
        self._set_combo_by_data(self.cb_code_block_mode, cb_mode)
        self.chk_skip_citations.setChecked(str(st.get('skip_citations', read_cfg('skip_citations', 'no'))).lower() in ('yes', 'true', '1', 'on'))
        self.chk_skip_footnotes.setChecked(str(st.get('skip_footnotes_captions', read_cfg('skip_footnotes_captions', 'no'))).lower() in ('yes', 'true', '1', 'on'))
        self.chk_replace_symbols.setChecked(read_bool_cfg('replace_symbols', True))
        self.chk_use_lexicon.setChecked(read_bool_cfg('use_lexicon', True))
        lex = load_lexicon()
        self.txt_lexicon.setPlainText('\n'.join(f'{k} = {v}' for k, v in lex.items()))
        self.chk_pause_punct.setChecked(read_bool_cfg('pause_punctuation', False))
        pacing = str(st.get('pause_pacing', read_cfg('pause_pacing', 'natural'))).strip().lower()
        if pacing not in ('tight', 'natural', 'relaxed'):
            pacing = 'natural'
        self._set_combo_by_data(self.cb_pause_pacing, pacing)
        self.sp_pause_delay.setValue(max(0, min(2000, read_int_cfg('pause_delay', read_int_cfg('pause_delay_ms', 100, strip_chars=''), strip_chars=''))))

        self.chk_trans_enabled.setChecked(read_bool_cfg('translate_enabled', False))
        self._set_combo_by_data(self.cb_trans_provider, read_cfg('translate_provider', 'deepl'))
        self._set_combo_by_data(self.cb_trans_target, read_cfg('translate_to', read_cfg('translate_target', '')))
        self.ed_trans_key.setText(read_cfg('translate_api_key', ''))

    def _save_all(self):
        en_v = self.ed_custom_voice.text().strip() or self.cb_en_voice.currentData()
        ar_v = self.cb_ar_voice.currentData()
        de_v = self.cb_de_voice.currentData()
        en_rate = f'{self.sl_en_rate.value():+d}%'
        ar_rate = f'{self.sl_ar_rate.value():+d}%'
        de_rate = f'{self.sl_de_rate.value():+d}%'
        src_lang = self.cb_source_lang.currentData() or 'auto'
        en_engine = self.cb_en_engine.currentData() or 'auto'
        kokoro_voice = self.cb_kokoro_voice.currentData() or 'af_heart'
        duck_vol_pct = str(self.sl_duck_volume.value())
        code_block_mode = self.cb_code_block_mode.currentData() or 'read'
        skip_citations = 'yes' if self.chk_skip_citations.isChecked() else 'no'
        skip_footnotes = 'yes' if self.chk_skip_footnotes.isChecked() else 'no'
        pause_pacing = self.cb_pause_pacing.currentData() or 'natural'
        spd_str = f'{self.sl_speed.value() / 100.0:.2f}'
        show_hud = 'yes' if self.chk_show_player.isChecked() else 'no'
        replay = 'yes' if self.chk_enable_replay.isChecked() else 'no'
        duck_bg = 'yes' if self.chk_duck_audio.isChecked() else 'no'
        crossfade = 'yes' if self.chk_crossfade.isChecked() else 'no'
        pause_bt = 'yes' if self.chk_auto_pause_bt.isChecked() else 'no'
        encrypt_c = 'yes' if self.chk_encrypt_cache.isChecked() else 'no'
        ui_theme = self.cb_theme.currentData() or 'auto'
        pitch_val = f'{self.sl_pitch.value():+d}Hz'
        obs_vault = self.ed_obs_vault.text().strip() if hasattr(self, 'ed_obs_vault') else ''
        anki_deck = self.ed_anki_deck.text().strip() if hasattr(self, 'ed_anki_deck') else 'Default'
        anki_model = self.ed_anki_model.text().strip() if hasattr(self, 'ed_anki_model') else 'Basic'
        adaptive_prosody = 'yes' if self.chk_adaptive_prosody.isChecked() else 'no'
        auto_scroll = 'yes' if self.chk_auto_scroll.isChecked() else 'no'
        first_chunk = str(self.sp_first_chunk.value())
        max_seg = str(self.sp_max_segment.value())
        clarity_eq = 'yes' if self.chk_voice_clarity.isChecked() else 'no'
        speed_pitch = 'yes' if self.chk_speed_pitch.isChecked() else 'no'

        # Popup Button Visibility
        btn_speed = 'yes' if self.chk_btn_speed.isChecked() else 'no'
        btn_mode_tag = 'yes' if self.chk_btn_mode_tag.isChecked() else 'no'
        btn_back = 'yes' if self.chk_btn_back.isChecked() else 'no'
        btn_fwd = 'yes' if self.chk_btn_fwd.isChecked() else 'no'
        btn_stop = 'yes' if self.chk_btn_stop.isChecked() else 'no'
        show_prog = 'yes' if self.chk_show_progress.isChecked() else 'no'
        show_chunks = 'yes' if self.chk_show_chunks.isChecked() else 'no'
        show_chunk_strip = 'yes' if self.chk_show_chunk_strip.isChecked() else 'no'
        hud_workflow_mode = self.cb_workflow_mode.currentData() or 'standard'
        hud_idle_orb_corner = self.cb_idle_orb_corner.currentData() or 'bottom_left'
        hud_idle_orb_enabled = 'yes' if hud_workflow_mode == 'idle_orb' else 'no'
        hud_unobtrusive_opacity = f"{self.sl_unobtrusive_opacity.value() / 100.0:.2f}"
        btn_close = 'yes' if self.chk_btn_close.isChecked() else 'no'
        btn_more = 'yes' if self.chk_btn_more.isChecked() else 'no'
        btn_transcript = 'yes' if self.chk_btn_transcript.isChecked() else 'no'
        btn_cc = 'yes' if self.chk_btn_cc.isChecked() else 'no'
        btn_queue = 'yes' if self.chk_btn_queue.isChecked() else 'no'
        btn_ocr = 'yes' if self.chk_btn_ocr.isChecked() else 'no'
        btn_save = 'yes' if self.chk_btn_save.isChecked() else 'no'
        btn_settings = 'yes' if self.chk_btn_settings.isChecked() else 'no'
        btn_audio_device = 'yes' if (hasattr(self, 'chk_btn_audio_device') and self.chk_btn_audio_device.isChecked()) else 'yes'
        expand_drawer = 'yes' if self.chk_expand_drawer.isChecked() else 'no'

        hud_view_mode = 'comfortable' if self.rb_show_text.isChecked() else 'compact'

        sub_en = 'yes' if self.chk_subtitles_enabled.isChecked() else 'no'
        sub_pos = self.cb_subtitles_pos.currentData() or 'bottom_center'
        sub_fsize = str(self.sp_subtitles_font_size.value())
        sub_color = self.ed_subtitles_text_color.text().strip() or '#FFFFFF'
        sub_bg = self.ed_subtitles_bg_color.text().strip() or '#0A0C10'
        sub_op = f"{self.sl_subtitles_opacity.value() / 100.0:.2f}"
        sub_kar = 'yes' if self.chk_subtitles_karaoke.isChecked() else 'no'
        sub_ct = 'yes' if self.chk_subtitles_click_through.isChecked() else 'no'
        sub_auto = 'yes' if self.chk_subtitles_auto_show.isChecked() else 'no'
        sub_width = str(self.sl_subtitles_width.value())
        hud_opacity = f"{self.sl_opacity.value() / 100.0:.2f}"
        hud_idle_fading = 'yes' if self.chk_idle_fading.isChecked() else 'no'
        hud_idle_opacity = f"{self.sl_idle_opacity.value() / 100.0:.2f}"
        hud_idle_timeout = str(self.sp_idle_timeout.value())
        jump_back_sec = str(self.sp_jump_back.value())
        jump_fwd_sec = str(self.sp_jump_fwd.value())

        drawer_order_keys = []
        for i in range(self.list_drawer_order.count()):
            item = self.list_drawer_order.item(i)
            k = item.data(Qt.ItemDataRole.UserRole)
            if k:
                drawer_order_keys.append(str(k))
        drawer_order_str = ','.join(drawer_order_keys)

        saved_hk = {}
        for k, ed in self.hk_inputs.items():
            val = ed.text().strip().upper()
            if val:
                saved_hk[k] = val
        custom_hotkeys_str = json.dumps(saved_hk)

        f_md = 'yes' if self.chk_filter_md.isChecked() else 'no'
        f_urls = 'yes' if self.chk_filter_urls.isChecked() else 'no'
        f_code = 'yes' if self.chk_filter_code.isChecked() else 'no'
        r_sym = 'yes' if self.chk_replace_symbols.isChecked() else 'no'
        u_lex = 'yes' if self.chk_use_lexicon.isChecked() else 'no'
        p_punct = 'yes' if self.chk_pause_punct.isChecked() else 'no'
        p_delay = str(self.sp_pause_delay.value())
        t_en = 'yes' if self.chk_trans_enabled.isChecked() else 'no'
        t_prov = self.cb_trans_provider.currentData() or 'deepl'
        t_targ = self.cb_trans_target.currentData() or 'en'
        t_key = self.ed_trans_key.text().strip()

        # Validate and atomically write settings.json + schema keys
        store = TTSSettingsStore()
        store.save({
            'voice_en': en_v,
            'voice_ar': ar_v,
            'voice_de': de_v,
            'custom_voice': self.ed_custom_voice.text().strip(),
            'en_engine': en_engine,
            'kokoro_voice': kokoro_voice,
            'rate_en': en_rate,
            'rate_ar': ar_rate,
            'rate_de': de_rate,
            'global_speed': spd_str,
            'pitch': pitch_val,
            'show_hud': show_hud,
            'replay_at_end': replay,
            'filter_markdown': f_md,
            'filter_urls': f_urls,
            'skip_code': f_code,
            'code_block_mode': code_block_mode,
            'skip_citations': skip_citations,
            'skip_footnotes_captions': skip_footnotes,
            'replace_symbols': r_sym,
            'use_lexicon': u_lex,
            'pause_punctuation': p_punct,
            'pause_pacing': pause_pacing,
            'pause_delay': p_delay,
            'translate_enabled': t_en,
            'translate_provider': t_prov,
            'translate_to': t_targ,
            'translate_from': src_lang,
            'translate_api_key': t_key,
            'duck_background_audio': duck_bg,
            'duck_volume_percent': duck_vol_pct,
            'crossfade_audio': crossfade,
            'auto_pause_bluetooth': pause_bt,
            'encrypt_audio_cache': encrypt_c,
            'ui_theme': ui_theme,
            'obsidian_vault': obs_vault,
            'anki_deck': anki_deck,
            'anki_model': anki_model,
            'adaptive_prosody': adaptive_prosody,
            'auto_scroll_window': auto_scroll,
            'first_chunk_max': first_chunk,
            'max_segment_chars': max_seg,
            'voice_clarity_eq': clarity_eq,
            'speed_pitch_compensation': speed_pitch,
            'hud_btn_speed': btn_speed,
            'hud_btn_mode_tag': btn_mode_tag,
            'hud_btn_back': btn_back,
            'hud_btn_play_pause': 'yes',
            'hud_btn_fwd': btn_fwd,
            'hud_btn_stop': btn_stop,
            'hud_show_progress': show_prog,
            'hud_show_chunks': show_chunks,
            'hud_show_chunk_strip': show_chunk_strip,
            'hud_workflow_mode': hud_workflow_mode,
            'hud_idle_orb_enabled': hud_idle_orb_enabled,
            'hud_idle_orb_corner': hud_idle_orb_corner,
            'hud_unobtrusive_opacity': hud_unobtrusive_opacity,
            'hud_btn_close': btn_close,
            'hud_btn_more': btn_more,
            'hud_btn_transcript': btn_transcript,
            'hud_btn_cc': btn_cc,
            'hud_btn_queue': btn_queue,
            'hud_btn_ocr': btn_ocr,
            'hud_btn_save': btn_save,
            'hud_btn_settings': btn_settings,
            'hud_expand_tools_drawer': expand_drawer,
            'hud_view_mode': hud_view_mode,
            'subtitles_enabled': sub_en,
            'subtitles_position': sub_pos,
            'subtitles_font_size': sub_fsize,
            'subtitles_width_percent': sub_width,
            'subtitles_text_color': sub_color,
            'subtitles_bg_color': sub_bg,
            'subtitles_bg_opacity': sub_op,
            'subtitles_karaoke': sub_kar,
            'subtitles_click_through': sub_ct,
            'subtitles_auto_show': sub_auto,
            'hud_opacity': hud_opacity,
            'hud_idle_fading_enabled': hud_idle_fading,
            'hud_idle_opacity': hud_idle_opacity,
            'hud_idle_timeout_sec': hud_idle_timeout,
            'jump_backward_sec': jump_back_sec,
            'jump_forward_sec': jump_fwd_sec,
            'hud_drawer_order': drawer_order_str,            'custom_hotkeys': custom_hotkeys_str,
        })

        # Also maintain legacy flat filenames for backward compatibility
        write_cfg('voice', en_v)
        write_cfg('arabic_voice', ar_v)
        write_cfg('german_voice', de_v)
        write_cfg('rate', en_rate)
        write_cfg('arabic_rate', ar_rate)
        write_cfg('german_rate', de_rate)
        write_cfg('source_language', src_lang)
        write_cfg('show_floating_player', show_hud)
        write_cfg('enable_replay', replay)
        write_cfg('filter_code', f_code)
        write_cfg('pause_delay_ms', p_delay)
        write_cfg('translate_target', self.cb_trans_target.currentData() or '')
        write_cfg('ui_theme', ui_theme)
        write_cfg('pitch', pitch_val)
        write_cfg('obsidian_vault', obs_vault)
        write_cfg('anki_deck', anki_deck)
        write_cfg('anki_model', anki_model)
        write_cfg('adaptive_prosody', adaptive_prosody)
        write_cfg('auto_scroll_window', auto_scroll)
        write_cfg('first_chunk_max', first_chunk)
        write_cfg('max_segment_chars', max_seg)
        write_cfg('voice_clarity_eq', clarity_eq)
        write_cfg('speed_pitch_compensation', speed_pitch)
        write_cfg('crossfade_audio', crossfade)
        write_cfg('auto_pause_bluetooth', pause_bt)
        write_cfg('encrypt_audio_cache', encrypt_c)
        write_cfg('hud_btn_speed', btn_speed)
        write_cfg('hud_btn_stop', btn_stop)
        write_cfg('hud_show_progress', show_prog)
        write_cfg('hud_btn_more', btn_more)
        write_cfg('hud_btn_transcript', btn_transcript)
        write_cfg('hud_btn_ocr', btn_ocr)
        write_cfg('hud_btn_audio_device', btn_audio_device)
        write_cfg('hud_opacity', hud_opacity)
        write_cfg('hud_workflow_mode', hud_workflow_mode)
        write_cfg('hud_unobtrusive_opacity', hud_unobtrusive_opacity)
        write_cfg('hud_show_chunk_strip', show_chunk_strip)
        write_cfg('hud_idle_fading_enabled', hud_idle_fading)
        write_cfg('hud_idle_opacity', hud_idle_opacity)
        write_cfg('hud_idle_timeout_sec', hud_idle_timeout)
        write_cfg('jump_backward_sec', jump_back_sec)
        write_cfg('jump_forward_sec', jump_fwd_sec)
        write_cfg('hud_drawer_order', drawer_order_str)
        write_cfg('custom_hotkeys', custom_hotkeys_str)

    def _speak_lexicon_preview(self):
        word = self.ed_lex_word.text().strip()
        alias = self.ed_lex_alias.text().strip()
        if not word and not alias:
            self._set_status('Please enter a word or phonetic alias to listen.', is_error=True)
            return
        test_txt = alias if alias else word
        self._set_status(f"🔊 Playing pronunciation: '{test_txt}'...")
        speak_sh = os.path.join(SCRIPT_DIR, 'speak.sh')
        subprocess.Popen(
            ['bash', speak_sh, '--text', test_txt],
            env=get_sanitized_env(),
        )

    def _verify_with_whisper(self):
        word = self.ed_lex_word.text().strip()
        alias = self.ed_lex_alias.text().strip()
        if not word and not alias:
            self._set_status('Please enter a word or phonetic alias to verify with Whisper AI.', is_error=True)
            return

        spoken_text = alias if alias else word
        self._set_status(f"Whisper AI verifying '{spoken_text}'...")

        def _worker():
            try:
                from tts_whisper import verify_pronunciation_with_whisper
                active_lang = self.cb_source_lang.currentData() or 'en'
                active_voice = self.cb_en_voice.currentData() or 'en-US-ChristopherNeural'
                res = verify_pronunciation_with_whisper(
                    text=spoken_text,
                    voice=active_voice,
                    lang=active_lang if active_lang != 'auto' else 'en',
                )
                score = res.get('match_score', 0.0)
                trans = res.get('transcribed', '')
                is_match = res.get('is_match', False)
                if res.get('success'):
                    status_msg = f"Whisper STT: '{trans}' | Accuracy: {score}% {'(✓ Match)' if is_match else '(Needs adjustment)'}"
                    QTimer.singleShot(0, lambda: self._set_status(status_msg, is_error=not is_match))
                else:
                    err = res.get('error', 'Failed')
                    QTimer.singleShot(0, lambda: self._set_status(f"Whisper error: {err}", is_error=True))
            except Exception as e:
                QTimer.singleShot(0, lambda: self._set_status(f"Whisper error: {e}", is_error=True))

        threading.Thread(target=_worker, daemon=True).start()

    def _verify_pronunciation(self):
        word = self.ed_lex_word.text().strip()
        alias = self.ed_lex_alias.text().strip()
        if not word and not alias:
            self._set_status('Please enter a word or phonetic alias to test.', is_error=True)
            return
        test_txt = alias if alias else word
        self._set_status(f"Testing pronunciation: '{test_txt}'...")
        speak_sh = os.path.join(SCRIPT_DIR, 'speak.sh')
        subprocess.Popen(
            ['bash', speak_sh, '--text', f"Testing pronunciation: {test_txt}"],
            env=get_sanitized_env(),
        )

    def _add_to_lexicon(self):
        word = self.ed_lex_word.text().strip()
        alias = self.ed_lex_alias.text().strip()
        if not word or not alias:
            self._set_status('Enter both Word and Phonetic Alias to add to lexicon.', is_error=True)
            return
        cur_text = self.txt_lexicon.toPlainText().strip()
        line = f'{word} = {alias}'
        new_text = f"{cur_text}\n{line}" if cur_text else line
        self.txt_lexicon.setPlainText(new_text)
        self.ed_lex_word.clear()
        self.ed_lex_alias.clear()
        self._set_status(f"Added '{word} = {alias}' to lexicon (remember to click Save).")

        # Save lexicon.json atomically
        lex_map = {}
        for line in self.txt_lexicon.toPlainText().splitlines():
            if '=' in line:
                k, v = line.split('=', 1)
                if k.strip() and v.strip():
                    lex_map[k.strip()] = v.strip()
        if lex_map:
            save_lexicon(lex_map)

    def _import_dev_lexicon(self):
        added = import_community_lexicon()
        lex = load_lexicon()
        self.txt_lexicon.setPlainText('\n'.join(f'{k} = {v}' for k, v in sorted(lex.items())))
        self._set_status(f"Imported {added} tech terms into custom lexicon.")

    def _build_analytics_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        hdr = QLabel('Reading Analytics & Productivity Tracker')
        hdr.setProperty('class', 'sectionHeader')
        layout.addWidget(hdr)

        self.stats_card = QFrame()
        self.stats_card.setStyleSheet("""
            QFrame {
                background-color: #12141A;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 8px;
                padding: 14px;
            }
        """)
        stats_layout = QVBoxLayout(self.stats_card)
        stats_layout.setSpacing(8)

        self.lbl_analytics_today = QLabel('Today: 0.0 minutes listened (0 words)')
        self.lbl_analytics_today.setStyleSheet('font-size: 13px; font-weight: 600; color: #F3F4F6;')
        stats_layout.addWidget(self.lbl_analytics_today)

        self.lbl_analytics_week = QLabel('Past 7 Days: 0.0 minutes (0 words)')
        self.lbl_analytics_week.setStyleSheet('font-size: 12px; color: #9CA3AF;')
        stats_layout.addWidget(self.lbl_analytics_week)

        self.lbl_analytics_saved = QLabel('Estimated Reading Time Saved: ~0.0 minutes')
        self.lbl_analytics_saved.setStyleSheet('font-size: 12px; color: #34D399; font-weight: 500;')
        stats_layout.addWidget(self.lbl_analytics_saved)

        layout.addWidget(self.stats_card)

        btn_refresh = QPushButton('Refresh Analytics')
        btn_refresh.setObjectName('secondaryBtn')
        btn_refresh.clicked.connect(self._refresh_analytics)
        btn_row = QHBoxLayout()
        btn_row.addWidget(btn_refresh)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        sec_hist = QLabel('Spoken Reading History Log')
        sec_hist.setProperty('class', 'sectionHeader')
        layout.addWidget(sec_hist)

        hist_box = QHBoxLayout()
        btn_export_hist_csv = QPushButton('Export History (.csv)')
        btn_export_hist_csv.setObjectName('secondaryBtn')
        btn_export_hist_csv.clicked.connect(self._export_history_csv)
        hist_box.addWidget(btn_export_hist_csv)

        btn_export_hist_md = QPushButton('Export History (.md)')
        btn_export_hist_md.setObjectName('secondaryBtn')
        btn_export_hist_md.clicked.connect(self._export_history_md)
        hist_box.addWidget(btn_export_hist_md)
        hist_box.addStretch(1)
        layout.addLayout(hist_box)

        sec_diag = QLabel('System Diagnostics & Health Report')
        sec_diag.setProperty('class', 'sectionHeader')
        layout.addWidget(sec_diag)

        diag_box = QHBoxLayout()
        btn_run_diag = QPushButton('Run Diagnostics')
        btn_run_diag.setObjectName('secondaryBtn')
        btn_run_diag.clicked.connect(self._show_diagnostics_report)
        diag_box.addWidget(btn_run_diag)

        btn_export_diag = QPushButton('Export Diagnostics (.txt)')
        btn_export_diag.setObjectName('secondaryBtn')
        btn_export_diag.clicked.connect(self._export_diagnostics)
        diag_box.addWidget(btn_export_diag)
        diag_box.addStretch(1)
        layout.addLayout(diag_box)

        self.txt_diagnostics = QPlainTextEdit()
        self.txt_diagnostics.setReadOnly(True)
        self.txt_diagnostics.setPlaceholderText('Click "Run Diagnostics" to inspect daemon status, audio drivers, and synthesis connectivity...')
        self.txt_diagnostics.setMaximumHeight(140)
        layout.addWidget(self.txt_diagnostics)

        layout.addStretch(1)
        self._refresh_analytics()
        return w

    def _show_diagnostics_report(self):
        from tts_text_processor import generate_system_diagnostics
        rep = generate_system_diagnostics()
        self.txt_diagnostics.setPlainText(rep)
        self._set_status("Generated system diagnostics report.")

    def _export_diagnostics(self):
        from tts_text_processor import generate_system_diagnostics
        rep = self.txt_diagnostics.toPlainText().strip() or generate_system_diagnostics()
        default_path = os.path.expanduser('~/Downloads/speak_aloud_diagnostics.txt')
        dest, _ = QFileDialog.getSaveFileName(self, 'Export System Diagnostics', default_path, 'Text Files (*.txt)')
        if dest:
            try:
                with open(dest, 'w', encoding='utf-8') as f:
                    f.write(rep + '\n')
                self._set_status(f"Exported diagnostics to {os.path.basename(dest)}")
            except Exception as e:
                self._set_status(f"Failed to export diagnostics: {e}", is_error=True)

    def _export_history_csv(self):
        default_path = os.path.expanduser('~/Downloads/spoken_history.csv')
        dest, _ = QFileDialog.getSaveFileName(self, 'Export Spoken History as CSV', default_path, 'CSV Files (*.csv)')
        if dest:
            from tts_text_processor import export_history_as_csv
            if export_history_as_csv(dest):
                self._set_status(f"Exported history to {os.path.basename(dest)}")
            else:
                self._set_status("No spoken history entries found to export.", is_error=True)

    def _export_history_md(self):
        default_path = os.path.expanduser('~/Downloads/spoken_history.md')
        dest, _ = QFileDialog.getSaveFileName(self, 'Export Spoken History as Markdown', default_path, 'Markdown Files (*.md)')
        if dest:
            from tts_text_processor import export_history_as_markdown
            if export_history_as_markdown(dest):
                self._set_status(f"Exported history to {os.path.basename(dest)}")
            else:
                self._set_status("No spoken history entries found to export.", is_error=True)

    def _refresh_analytics(self):
        try:
            data = get_analytics_summary()
            self.lbl_analytics_today.setText(f"Today: {data['today_minutes']} minutes listened ({data['today_words']:,} words)")
            self.lbl_analytics_week.setText(f"Past 7 Days: {data['week_minutes']} minutes ({data['week_words']:,} words)")
            self.lbl_analytics_saved.setText(f"Estimated Reading Time Saved: ~{data['saved_minutes']} minutes (listening vs visual reading)")
        except Exception:
            pass

    def _on_idle_fading_toggled(self, checked: bool):
        self.sl_idle_opacity.setEnabled(checked)
        self.lbl_idle_opacity.setEnabled(checked)
        self.sp_idle_timeout.setEnabled(checked)

    def _on_save(self):
        self._save_all()
        self.lbl_status.setText('✓ Settings saved to ~/.config/tts_settings')
        self.accept()

    def _test_voice(self, lang: str):
        self._save_all()
        samples = {
            'en': 'Speak a Loud Universal is ready with neural speech and live timeline controls.',
            'ar': 'مرحبا بكم، نظام القراءة الصوتية الذكي يعمل الآن بجودة عالية.',
            'de': 'Willkommen! Die Sprachausgabe funktioniert jetzt schnell und zuverlässig.',
        }
        subprocess.Popen(
            ['bash', os.path.join(SCRIPT_DIR, 'speak.sh'), '--text', samples[lang], '--source-lang', lang],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.lbl_status.setText(f'▶ Playing {lang.upper()} sample…')

    def _on_bench_speak(self):
        self._save_all()
        text = self.txt_bench.toPlainText().strip()
        if not text:
            self.lbl_status.setText('Enter some text in the box first.')
            return
        subprocess.Popen(
            ['bash', os.path.join(SCRIPT_DIR, 'speak.sh'), '--text', text],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.lbl_status.setText('▶ Speaking bench text…')

    def _on_bench_queue(self):
        self._save_all()
        text = self.txt_bench.toPlainText().strip()
        if not text:
            self.lbl_status.setText('Enter some text in the box first.')
            return
        subprocess.Popen(
            ['bash', os.path.join(SCRIPT_DIR, 'speak.sh'), '--queue', '--text', text],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.lbl_status.setText('✓ Added bench text to Playback Queue.')

    def _on_bench_export(self):
        self._save_all()
        text = self.txt_bench.toPlainText().strip()
        if not text:
            self.lbl_status.setText('Enter some text in the box first.')
            return
        dest, _ = QFileDialog.getSaveFileName(
            self,
            'Export Speech to MP3',
            os.path.expanduser('~/Downloads/speech.mp3'),
            'MP3 Audio (*.mp3)',
        )
        if dest:
            if not dest.lower().endswith('.mp3'):
                dest += '.mp3'
            subprocess.Popen(
                ['bash', os.path.join(SCRIPT_DIR, 'speak.sh'), '--text', text, '--generate-only', '--output', dest],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            self.lbl_status.setText(f'⟳ Generating MP3 to {os.path.basename(dest)}…')

    def _on_bench_ocr(self):
        self._save_all()
        self.lbl_status.setText('📷 Drag a rectangle on screen to read via OCR…')
        subprocess.Popen(
            ['bash', os.path.join(SCRIPT_DIR, 'speak.sh'), '--ocr'],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

    def _reset_positions(self):
        try:
            if os.path.exists(POSITIONS_FILE):
                os.remove(POSITIONS_FILE)
            self.lbl_status.setText('✓ Floating Player & Queue positions reset.')
        except OSError:
            pass

    def _refresh_cache_stats(self):
        files = glob.glob(os.path.join(CACHE_DIR, '*.mp3'))
        total_bytes = sum(os.path.getsize(f) for f in files if os.path.exists(f))
        mb = total_bytes / (1024 * 1024)
        self.lbl_cache_info.setText(f'{len(files)} cached audio segments ({mb:.1f} MB)')

    def _clear_cache(self):
        files = glob.glob(os.path.join(CACHE_DIR, '*.mp3'))
        for f in files:
            try:
                os.remove(f)
            except OSError:
                pass
        self._refresh_cache_stats()
        self.lbl_status.setText('✓ Audio cache cleared.')


def main():
    app = QApplication(sys.argv)
    win = TTSSettingsWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
