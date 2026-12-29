#!/usr/bin/env python3
"""
Speak a Loud — Visual Settings Studio (PyQt6).

Clean, searchable, visual-first preferences window organized into 5 intuitive
sections with real-time graphical previews:
  1. Voices & Pace      — Engine, voices, test playback, speed & live pause cadence graphic
  2. Subtitles (CC)     — Live cinema subtitle preview, colors, size, click-through & live on-screen positioner
  3. Floating Player    — Live desktop HUD preview (Standard / Ghost / Edge-Peek / Idle Orb), opacity & jumps
  4. Reading & Filters  — Live Before → After text filter sandbox, pronunciation lexicon & quick MP3 export
  5. Audio & System     — Output device, Voice Clarity EQ, ducking, translation, cache & health diagnostics
"""

import glob
import json
import os
import shutil
import socket
import subprocess
import sys
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QCursor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    QHeaderView,
)

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from tts_text_processor import (
    TTSSettingsStore,
    clean_and_filter_text,
    compute_natural_pause_ms,
    export_history_as_csv,
    export_history_as_markdown,
    generate_system_diagnostics,
    get_effective_theme,
    get_hud_socket_path,
    get_sanitized_env,
    import_community_lexicon,
    load_lexicon,
    save_lexicon,
)

CONFIG_DIR = os.path.expanduser('~/.config/tts_settings')
CACHE_DIR = os.path.expanduser('~/.cache/speak-aloud')
SHARED_JSON = os.path.join(SCRIPT_DIR, 'tts-shared.json')


# ── Config & Audio Helpers (backward-compatible public API) ───────────────────

def read_cfg(name: str, default: str = '') -> str:
    try:
        with open(os.path.join(CONFIG_DIR, name), 'r', encoding='utf-8') as f:
            val = f.readline().strip()
        return val if val else default
    except OSError:
        return default


def read_bool_cfg(name: str, default: bool = False) -> bool:
    val = read_cfg(name, '').lower()
    if val in ('yes', 'true', '1', 'on'):
        return True
    if val in ('no', 'false', '0', 'off'):
        return False
    return default


def read_int_cfg(name: str, default: int, strip_chars: str = '+%') -> int:
    raw = read_cfg(name, '')
    if strip_chars:
        for ch in strip_chars:
            raw = raw.replace(ch, '')
    try:
        return int(float(raw.strip()))
    except (ValueError, TypeError):
        return default


def write_cfg(name: str, value: str) -> None:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    path = os.path.join(CONFIG_DIR, name)
    tmp = f'{path}.tmp.{os.getpid()}'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(f'{value}\n')
        os.replace(tmp, path)
    except OSError:
        pass


def get_audio_output_devices() -> List[Dict[str, Any]]:
    """Query PipeWire (`wpctl`) or PulseAudio (`pactl`) for available audio output sinks."""
    devices: List[Dict[str, Any]] = []
    if shutil.which('wpctl'):
        try:
            res = subprocess.run(['wpctl', 'status'], capture_output=True, text=True, timeout=2.0, check=False)
            if res.returncode == 0 and res.stdout:
                in_sinks = False
                for line in res.stdout.splitlines():
                    if 'Sinks:' in line:
                        in_sinks = True
                        continue
                    if in_sinks and any(h in line for h in ('Sources:', 'Filters:', 'Streams:', 'Video', 'Settings')):
                        in_sinks = False
                        continue
                    if in_sinks or ('.' in line and ('Audio' in line or 'Sink' in line or 'Headset' in line or 'HDMI' in line)):
                        cleaned = line.replace('│', '').replace('├', '').replace('└', '').replace('─', '').strip()
                        is_default = cleaned.startswith('*')
                        cleaned = cleaned.lstrip('*').strip()
                        if '.' in cleaned:
                            dev_id, rest = cleaned.split('.', 1)
                            dev_id = dev_id.strip()
                            if dev_id.isdigit():
                                name = rest.split('[vol:')[0].strip()
                                devices.append({'id': dev_id, 'name': name or f'Sink {dev_id}', 'default': is_default, 'backend': 'wpctl'})
        except Exception:
            pass
    if not devices and shutil.which('pactl'):
        try:
            def_sink = ''
            d_res = subprocess.run(['pactl', 'get-default-sink'], capture_output=True, text=True, timeout=2.0, check=False)
            if d_res.returncode == 0:
                def_sink = (d_res.stdout or '').strip()
            res = subprocess.run(['pactl', 'list', 'short', 'sinks'], capture_output=True, text=True, timeout=2.0, check=False)
            if res.returncode == 0:
                for line in res.stdout.splitlines():
                    parts = line.split('\t')
                    if len(parts) >= 2:
                        sid, sname = parts[0].strip(), parts[1].strip()
                        devices.append({'id': sname, 'name': sname, 'default': (sname == def_sink), 'backend': 'pactl'})
        except Exception:
            pass
    return devices


def set_audio_output_device(dev_id: str, backend: str = 'wpctl') -> bool:
    if not dev_id:
        return False
    try:
        if backend == 'wpctl' and shutil.which('wpctl'):
            return subprocess.run(['wpctl', 'set-default', str(dev_id)], capture_output=True, timeout=2.0, check=False).returncode == 0
        if shutil.which('pactl'):
            return subprocess.run(['pactl', 'set-default-sink', str(dev_id)], capture_output=True, timeout=2.0, check=False).returncode == 0
    except Exception:
        pass
    return False


def send_hud_ipc(action: str) -> bool:
    sock_path = get_hud_socket_path()
    if not os.path.exists(sock_path):
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(1.0)
            s.connect(sock_path)
            s.sendall((json.dumps({'action': action}) + '\n').encode('utf-8'))
            return True
    except OSError:
        return False


def load_shared_catalog() -> dict:
    try:
        with open(SHARED_JSON, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {
            'voices': {
                'english': [
                    {'id': 'en-US-ChristopherNeural', 'label': 'Christopher (US Male · Natural)'},
                    {'id': 'en-US-BrianMultilingualNeural', 'label': 'Brian Multilingual (US Male)'},
                    {'id': 'en-US-EmmaMultilingualNeural', 'label': 'Emma Multilingual (US Female)'},
                    {'id': 'en-US-AriaNeural', 'label': 'Aria (US Female)'},
                ],
                'german': [
                    {'id': 'de-DE-ConradNeural', 'label': 'Conrad (DE Male)'},
                    {'id': 'de-DE-KatjaNeural', 'label': 'Katja (DE Female)'},
                ],
                'arabic': [
                    {'id': 'ar-SA-HamedNeural', 'label': 'Hamed (SA Male)'},
                    {'id': 'ar-SA-ZariyahNeural', 'label': 'Zariyah (SA Female)'},
                ],
            }
        }


# ── Live Graphical Preview Widgets ────────────────────────────────────────────

class CadenceVisualPreview(QWidget):
    """Live painted timeline showing how Pause Pacing + Speed affect sentence, question & paragraph breaths."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pacing: str = 'natural'
        self.speed: float = 1.0
        self.setFixedHeight(78)

    def update_preview(self, pacing: str, speed: float):
        self.pacing = pacing or 'natural'
        self.speed = max(0.5, min(2.5, float(speed or 1.0)))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        p.setBrush(QColor('#111622'))
        p.setPen(QPen(QColor('#263044'), 1))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 8, 8)

        p_sent = compute_natural_pause_ms('Sentence.', is_paragraph_end=False, pacing=self.pacing, speed=self.speed)
        p_q = compute_natural_pause_ms('Question?', is_paragraph_end=False, pacing=self.pacing, speed=self.speed)
        p_para = compute_natural_pause_ms('Paragraph.', is_paragraph_end=True, pacing=self.pacing, speed=self.speed)

        p.setPen(QColor('#94A3B8'))
        p.setFont(QFont('Sans', 8, QFont.Weight.DemiBold))
        p.drawText(12, 18, f'LIVE RHYTHM PREVIEW  ·  Pacing: {self.pacing.title()}  ·  Speed: {self.speed:g}x')

        # Visual proportional blocks: [Speech] (sent gap) [Question?] (q gap) [End ¶] (para gap) [Next ¶]
        items = [
            ('speech', 'Sentence.', 1.0),
            ('pause', f'{p_sent}ms', p_sent / 420.0),
            ('speech', 'Question?', 1.0),
            ('pause', f'{p_q}ms', p_q / 420.0),
            ('speech', 'Paragraph ¶', 1.05),
            ('pause', f'{p_para}ms', p_para / 420.0),
            ('speech', 'Next…', 0.75),
        ]
        total_units = sum(max(0.28, it[2]) for it in items)
        x = 12.0
        usable_w = max(120.0, w - 24.0)
        bar_y = 28.0
        bar_h = 26.0
        for kind, label, units in items:
            seg_w = (max(0.28, units) / total_units) * usable_w
            rect = QRectF(x, bar_y, max(12.0, seg_w - 3.0), bar_h)
            if kind == 'speech':
                p.setBrush(QColor('#4F46E5'))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(rect, 5, 5)
                p.setPen(QColor('#FFFFFF'))
                p.setFont(QFont('Sans', 8, QFont.Weight.Bold))
                p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
            else:
                p.setBrush(QColor(16, 185, 129, 45))
                p.setPen(QPen(QColor(16, 185, 129, 140), 1, Qt.PenStyle.DashLine))
                p.drawRoundedRect(rect, 4, 4)
                p.setPen(QColor('#6EE7B7'))
                p.setFont(QFont('Sans', 7, QFont.Weight.DemiBold))
                p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
            x += seg_w

        p.setPen(QColor('#64748B'))
        p.setFont(QFont('Sans', 7))
        p.drawText(12, h - 7, 'Blue = spoken speech   ·   Green dashed = natural breathing pauses (shorter at faster speeds)')
        p.end()


class SubtitleLivePreview(QWidget):
    """Live cinema desktop mockup updating in real time as subtitle sliders/colors change."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pos_mode = 'bottom_center'
        self.width_pct = 80
        self.font_pt = 16
        self.bg_hex = '#0A0C10'
        self.text_hex = '#FFFFFF'
        self.opacity = 0.85
        self.karaoke = True
        self.click_through = True
        self.setFixedHeight(156)

    def update_preview(
        self,
        pos_mode: str,
        width_pct: int,
        font_pt: int,
        bg_hex: str,
        text_hex: str,
        opacity: float,
        karaoke: bool,
        click_through: bool,
    ):
        self.pos_mode = pos_mode or 'bottom_center'
        self.width_pct = max(40, min(95, int(width_pct)))
        self.font_pt = max(10, min(36, int(font_pt)))
        self.bg_hex = bg_hex or '#0A0C10'
        self.text_hex = text_hex or '#FFFFFF'
        self.opacity = max(0.10, min(1.0, float(opacity)))
        self.karaoke = bool(karaoke)
        self.click_through = bool(click_through)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        # Mini desktop screen frame
        p.setBrush(QColor('#0D1320'))
        p.setPen(QPen(QColor('#2B364C'), 1.2))
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 10, 10)

        # Subtle mock document/browser content behind subtitles
        p.setBrush(QColor('#161F30'))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(16, 14, w - 32, h - 28), 6, 6)
        p.setBrush(QColor('#222E44'))
        for row in range(4):
            lw = (w - 84) * (0.92 if row % 2 == 0 else 0.72)
            p.drawRoundedRect(QRectF(28, 26 + row * 18, lw, 7), 3, 3)

        # Label in top-right
        p.setPen(QColor('#64748B'))
        p.setFont(QFont('Sans', 7, QFont.Weight.DemiBold))
        mode_tag = 'CLICK-THROUGH LOCKED' if self.click_through else 'INTERACTIVE (DRAG / RESIZE)'
        p.drawText(QRectF(14, 6, w - 28, 16), Qt.AlignmentFlag.AlignRight, f'LIVE SUBTITLE PREVIEW · {mode_tag}')

        # Subtitle pill geometry proportional to width_pct & position
        pill_w = max(170.0, (w - 28.0) * (self.width_pct / 100.0))
        scaled_pt = max(8, min(18, int(round(self.font_pt * 0.68))))
        pill_h = max(32.0, scaled_pt * 2.2)

        if 'left' in self.pos_mode:
            px = 18.0
        elif 'right' in self.pos_mode:
            px = w - pill_w - 18.0
        else:
            px = (w - pill_w) / 2.0

        if 'top' in self.pos_mode:
            py = 24.0
        else:
            py = h - pill_h - 14.0

        bg_col = QColor(self.bg_hex)
        if not bg_col.isValid():
            bg_col = QColor('#0A0C10')
        bg_col.setAlpha(int(round(self.opacity * 255)))
        p.setBrush(bg_col)
        border_pen = QPen(QColor('#6366F1'), 1.2, Qt.PenStyle.DashLine if not self.click_through else Qt.PenStyle.SolidLine)
        p.setPen(border_pen)
        pill_rect = QRectF(px, py, pill_w, pill_h)
        p.drawRoundedRect(pill_rect, 8, 8)

        # Draw sample sentence with optional karaoke pill on "natural"
        txt_col = QColor(self.text_hex)
        if not txt_col.isValid():
            txt_col = QColor('#FFFFFF')
        font = QFont('Sans', scaled_pt, QFont.Weight.DemiBold)
        p.setFont(font)
        fm = p.fontMetrics()
        words = ['Speak', 'aloud', 'with', 'natural', 'captions.']
        space_w = fm.horizontalAdvance(' ')
        total_txt_w = sum(fm.horizontalAdvance(wd) for wd in words) + space_w * (len(words) - 1) + (10 if self.karaoke else 0)
        cx = px + max(10.0, (pill_w - total_txt_w) / 2.0)
        cy = py + (pill_h + fm.ascent() - fm.descent()) / 2.0

        for idx, wd in enumerate(words):
            wd_w = fm.horizontalAdvance(wd)
            if cx + wd_w > px + pill_w - 8:
                break
            if self.karaoke and idx == 3:
                hi = QRectF(cx - 4, py + (pill_h - fm.height()) / 2.0 - 1, wd_w + 8, fm.height() + 2)
                p.setBrush(QColor('#4F46E5'))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(hi, 4, 4)
                p.setPen(QColor('#FFFFFF'))
                p.drawText(QPointF(cx, cy), wd)
                cx += wd_w + space_w + 6
            else:
                c = QColor(txt_col)
                if self.karaoke and idx < 3:
                    c.setAlpha(135)
                p.setPen(c)
                p.drawText(QPointF(cx, cy), wd)
                cx += wd_w + space_w
        p.end()


class HudModeVisualPreview(QWidget):
    """Live desktop mockup visualizing Standard / Ghost / Edge-Peek / Idle Corner Orb + button labels."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.workflow_mode = 'standard'
        self.orb_corner = 'bottom_left'
        self.active_opacity = 1.0
        self.idle_opacity = 0.15
        self.show_labels = False
        self.setFixedHeight(148)

    def update_preview(
        self,
        workflow_mode: str,
        orb_corner: str,
        active_opacity: float,
        idle_opacity: float,
        show_labels: bool,
    ):
        self.workflow_mode = workflow_mode or 'standard'
        self.orb_corner = orb_corner or 'bottom_left'
        self.active_opacity = max(0.2, min(1.0, float(active_opacity)))
        self.idle_opacity = max(0.05, min(1.0, float(idle_opacity)))
        self.show_labels = bool(show_labels)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        p.setBrush(QColor('#0D1320'))
        p.setPen(QPen(QColor('#2B364C'), 1.2))
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 10, 10)

        # Mock desktop text lines
        p.setBrush(QColor('#1E293B'))
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(4):
            p.drawRoundedRect(QRectF(22, 24 + i * 20, w - 120 - (i % 2) * 35, 7), 3, 3)

        mode_names = {
            'standard': 'STANDARD BAR — Solid while playing',
            'unobtrusive': 'GHOST MODE — Dimmed so text shows through',
            'edge_peek': 'EDGE-PEEK — Tucks into a 14px screen-edge tab',
            'idle_orb': f'IDLE CORNER ORB — Shrinks to {self.orb_corner.replace("_", "-")} orb when idle',
        }
        p.setPen(QColor('#94A3B8'))
        p.setFont(QFont('Sans', 7, QFont.Weight.DemiBold))
        p.drawText(QRectF(12, 6, w - 24, 15), Qt.AlignmentFlag.AlignRight, mode_names.get(self.workflow_mode, ''))

        if self.workflow_mode == 'edge_peek':
            tab = QRectF(w - 16, (h - 54) / 2.0, 13, 54)
            p.setBrush(QColor(22, 24, 30, 230))
            p.setPen(QPen(QColor('#818CF8'), 1.4))
            p.drawRoundedRect(tab, 6, 6)
            p.setBrush(QColor('#10B981'))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(w - 12, (h - 54) / 2.0 + 18, 5, 28), 2.5, 2.5)
        elif self.workflow_mode == 'idle_orb':
            # Draw corner orb in selected corner
            r = 16.0
            ox = 16.0 if 'left' in self.orb_corner else (w - 16.0 - r * 2)
            oy = 22.0 if 'top' in self.orb_corner else (h - 14.0 - r * 2)
            p.setBrush(QColor(79, 70, 229, 210))
            p.setPen(QPen(QColor('#A5B4FC'), 1.6))
            p.drawEllipse(QRectF(ox, oy, r * 2, r * 2))
            p.setPen(QColor('#FFFFFF'))
            p.setFont(QFont('Sans', 9, QFont.Weight.Bold))
            p.drawText(QRectF(ox, oy, r * 2, r * 2), Qt.AlignmentFlag.AlignCenter, '🔊')

            # Also show mini active bar in center-right for context
            self._draw_mini_bar(p, (w - 180) / 2.0, (h - 46) / 2.0, 180, 46, 0.88)
        else:
            op = 0.35 if self.workflow_mode == 'unobtrusive' else self.active_opacity
            bw = 230.0 if self.show_labels else 185.0
            bh = 56.0 if self.show_labels else 46.0
            self._draw_mini_bar(p, (w - bw) / 2.0, h - bh - 16.0, bw, bh, op)
        p.end()

    def _draw_mini_bar(self, p: QPainter, x: float, y: float, bw: float, bh: float, opacity: float):
        bg = QColor('#181B22')
        bg.setAlpha(int(round(opacity * 245)))
        p.setBrush(bg)
        bd = QColor('#4F46E5')
        bd.setAlpha(int(round(opacity * 210)))
        p.setPen(QPen(bd, 1.3))
        p.drawRoundedRect(QRectF(x, y, bw, bh), 10, 10)
        # Timeline track + progress
        p.setBrush(QColor(148, 163, 184, int(opacity * 90)))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(x + 12, y + 10, bw - 24, 4), 2, 2)
        p.setBrush(QColor(99, 102, 241, int(opacity * 255)))
        p.drawRoundedRect(QRectF(x + 12, y + 10, (bw - 24) * 0.58, 4), 2, 2)
        # Transport buttons
        mid_x = x + bw / 2.0
        p.setBrush(QColor(79, 70, 229, int(opacity * 255)))
        p.drawEllipse(QRectF(mid_x - 10, y + 20, 20, 20))
        p.setPen(QColor(255, 255, 255, int(opacity * 255)))
        p.setFont(QFont('Sans', 7, QFont.Weight.Bold))
        p.drawText(QRectF(mid_x - 10, y + 20, 20, 20), Qt.AlignmentFlag.AlignCenter, '▶')
        if self.show_labels:
            p.setPen(QColor(203, 213, 225, int(opacity * 220)))
            p.setFont(QFont('Sans', 7))
            p.drawText(QRectF(x + 8, y + bh - 14, bw - 16, 12), Qt.AlignmentFlag.AlignCenter, 'Transcript · Subtitles · Playlist · OCR · Save')


# ── Reusable Searchable Settings Card ─────────────────────────────────────────

class SettingsCard(QFrame):
    """Clean rounded section card with title, plain-English description, and search metadata."""

    def __init__(self, title: str, subtitle: str = '', keywords: Optional[List[str]] = None, section_idx: int = 0):
        super().__init__()
        self.setObjectName('settingsCard')
        self.card_title = title
        self.card_subtitle = subtitle
        self.section_idx = section_idx
        self.search_blob = ' '.join([title, subtitle] + (keywords or [])).lower()

        self.card_layout = QVBoxLayout(self)
        self.card_layout.setContentsMargins(16, 14, 16, 14)
        self.card_layout.setSpacing(10)

        hdr = QLabel(title)
        hdr.setObjectName('cardTitle')
        self.card_layout.addWidget(hdr)

        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName('cardSubtitle')
            sub.setWordWrap(True)
            self.card_layout.addWidget(sub)


# ── Main Visual Settings Studio Window ────────────────────────────────────────

class TTSSettingsWindow(QWidget):
    """Clean, visual, searchable Settings Studio with 5 intuitive sidebar sections."""

    SAMPLE_FILTER_TEXT = (
        "## Neural Speech Demo\n"
        "Modern local voices sound remarkably clear [1, 2] (Smith et al., 2024).\n"
        "Check https://example.com/docs for details.\n"
        "Figure 1: Latency comparison across CPU models.\n"
        "```python\nprint('Hello world')\n```\n"
        "Resolution: 1920 x 1080 -> smooth playback."
    )

    def __init__(self):
        super().__init__()
        self.setWindowTitle('Speak a Loud — Settings Studio')
        self.setMinimumSize(860, 620)
        self.resize(980, 700)
        self.catalog = load_shared_catalog()
        self.cards: List[SettingsCard] = []
        self._audio_devices: List[Dict[str, Any]] = []
        self._sub_text_color = '#FFFFFF'
        self._sub_bg_color = '#0A0C10'

        # Backward-compatible button preset checkboxes (always Enable All per user preference)
        self._init_compat_button_flags()

        self._build_ui()
        self._apply_stylesheet()
        self._load_values()
        self._update_all_previews()

    def _init_compat_button_flags(self):
        """Maintain legacy checkbox attributes expected by automated tests (Enable All mode)."""
        for attr in (
            'chk_btn_speed', 'chk_btn_stop', 'chk_btn_ocr', 'chk_btn_more',
            'chk_btn_settings', 'chk_btn_transcript', 'chk_btn_cc', 'chk_btn_queue',
            'chk_btn_back', 'chk_btn_fwd', 'chk_btn_save', 'chk_btn_close',
        ):
            cb = QCheckBox()
            cb.setChecked(True)
            setattr(self, attr, cb)

    def _apply_button_preset(self, preset: str = 'all'):
        """Preserve Enable All complete mode across all presets (no destructive dead-ends)."""
        for attr in (
            'chk_btn_speed', 'chk_btn_stop', 'chk_btn_ocr', 'chk_btn_more',
            'chk_btn_settings', 'chk_btn_transcript', 'chk_btn_cc', 'chk_btn_queue',
            'chk_btn_back', 'chk_btn_fwd', 'chk_btn_save', 'chk_btn_close',
        ):
            getattr(self, attr).setChecked(True)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        # ── Left Sidebar (Search + 5 Clean Sections) ──────────────────────────
        sidebar = QFrame()
        sidebar.setObjectName('sidebar')
        sidebar.setFixedWidth(226)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(14, 16, 14, 14)
        sb_layout.setSpacing(10)

        brand = QLabel('Speak a Loud')
        brand.setObjectName('brandTitle')
        sb_layout.addWidget(brand)

        brand_sub = QLabel('Simple, visual preferences')
        brand_sub.setObjectName('brandSub')
        sb_layout.addWidget(brand_sub)

        self.search_input = QLineEdit()
        self.search_input.setObjectName('searchBox')
        self.search_input.setPlaceholderText('🔍  Search settings…')
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._on_search_changed)
        sb_layout.addWidget(self.search_input)

        self.search_hint_lbl = QLabel('')
        self.search_hint_lbl.setObjectName('searchHint')
        self.search_hint_lbl.setVisible(False)
        sb_layout.addWidget(self.search_hint_lbl)

        self.nav_list = QListWidget()
        self.nav_list.setObjectName('navList')
        self.nav_list.setFrameShape(QFrame.Shape.NoFrame)
        self.nav_list.setSpacing(3)
        nav_items = [
            '🎙️   Voices & Pace',
            '💬   Subtitles (CC)',
            '🎛️   Floating Player',
            '📖   Reading & Filters',
            '🔊   Audio & System',
        ]
        for label in nav_items:
            it = QListWidgetItem(label)
            it.setSizeHint(it.sizeHint().expandedTo(QPointF(0, 38).toPoint().toSize() if hasattr(QPointF(0, 38).toPoint(), 'toSize') else self.nav_list.sizeHint()))
            self.nav_list.addItem(it)
        self.nav_list.setCurrentRow(0)
        self.nav_list.currentRowChanged.connect(self._on_nav_changed)
        sb_layout.addWidget(self.nav_list, 1)

        tip_box = QLabel('Tip: Hover any slider or option to see live visual examples before saving.')
        tip_box.setObjectName('sidebarTip')
        tip_box.setWordWrap(True)
        sb_layout.addWidget(tip_box)

        body.addWidget(sidebar)

        # ── Right Content Stack (5 Clean Scrollable Pages) ────────────────────
        self.pages = QStackedWidget()
        self.pages.setObjectName('contentStack')
        self._section_layouts: List[QVBoxLayout] = []
        self._section_titles = [
            ('Voices & Pace', 'Choose your speech engine, voices, speed, and natural pause rhythm.'),
            ('Subtitles (CC)', 'Customize your movie-style captions with a real-time preview.'),
            ('Floating Player', 'Pick how the floating player behaves when active or idle.'),
            ('Reading & Filters', 'Control what gets skipped, fix pronunciations, and test cleaned text live.'),
            ('Audio & System', 'Output device, sound clarity, background ducking, translation & health.'),
        ]

        builders = [
            self._build_voices_page,
            self._build_subtitles_page,
            self._build_player_page,
            self._build_reading_page,
            self._build_audio_system_page,
        ]
        for idx, builder in enumerate(builders):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            page_w = QWidget()
            page_w.setObjectName('pageWidget')
            pl = QVBoxLayout(page_w)
            pl.setContentsMargins(24, 20, 24, 24)
            pl.setSpacing(14)

            p_title = QLabel(self._section_titles[idx][0])
            p_title.setObjectName('pageTitle')
            pl.addWidget(p_title)
            p_desc = QLabel(self._section_titles[idx][1])
            p_desc.setObjectName('pageDesc')
            p_desc.setWordWrap(True)
            pl.addWidget(p_desc)

            self._section_layouts.append(pl)
            builder(pl, idx)
            pl.addStretch(1)
            scroll.setWidget(page_w)
            self.pages.addWidget(scroll)

        body.addWidget(self.pages, 1)
        root.addLayout(body, 1)

        # ── Sticky Bottom Footer Bar ──────────────────────────────────────────
        footer = QFrame()
        footer.setObjectName('footerBar')
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(18, 10, 18, 10)
        fl.setSpacing(10)

        self.status_lbl = QLabel('Ready — changes apply immediately when you click Save & Apply.')
        self.status_lbl.setObjectName('footerStatus')
        fl.addWidget(self.status_lbl, 1)

        btn_reset = QPushButton('Reset Defaults')
        btn_reset.setObjectName('secondaryBtn')
        btn_reset.clicked.connect(self._reset_defaults)
        fl.addWidget(btn_reset)

        btn_close = QPushButton('Close')
        btn_close.setObjectName('secondaryBtn')
        btn_close.clicked.connect(self.close)
        fl.addWidget(btn_close)

        btn_save = QPushButton('Save && Apply')
        btn_save.setObjectName('primaryBtn')
        btn_save.clicked.connect(self._save_all)
        fl.addWidget(btn_save)

        root.addWidget(footer)

    def _add_card(self, layout: QVBoxLayout, title: str, subtitle: str, keywords: List[str], section_idx: int) -> SettingsCard:
        card = SettingsCard(title, subtitle, keywords, section_idx=section_idx)
        self.cards.append(card)
        layout.addWidget(card)
        return card

    # ── Page 0: Voices & Pace ─────────────────────────────────────────────────

    def _build_voices_page(self, layout: QVBoxLayout, sec_idx: int):
        c_eng = self._add_card(
            layout,
            'Speech Engine',
            'Auto uses crisp Microsoft Edge voices online and seamlessly switches to offline voices when disconnected.',
            ['engine', 'edge', 'supertonic', 'kokoro', 'piper', 'offline', 'online', 'ai', 'neural'],
            sec_idx,
        )
        row_e = QHBoxLayout()
        row_e.addWidget(QLabel('Primary Engine:'))
        self.cb_en_engine = QComboBox()
        self.cb_en_engine.addItem('Auto (Edge Online + Offline Fallback)', 'auto')
        self.cb_en_engine.addItem('Edge TTS (Online Neural — EN/DE/AR)', 'edge')
        self.cb_en_engine.addItem('Supertonic 3 (Fast Offline CPU — EN/DE/AR)', 'supertonic')
        self.cb_en_engine.addItem('Kokoro-82M (Natural Offline English)', 'kokoro')
        self.cb_en_engine.addItem('Piper (Ultra-Light Battery Saver)', 'piper')
        row_e.addWidget(self.cb_en_engine, 1)
        c_eng.card_layout.addLayout(row_e)

        row_k = QHBoxLayout()
        row_k.addWidget(QLabel('Kokoro Offline Voice:'))
        self.cb_kokoro_voice = QComboBox()
        for kv, kl in (
            ('af_heart', 'Heart (US Female · Warm)'),
            ('af_bella', 'Bella (US Female · Clear)'),
            ('af_sarah', 'Sarah (US Female · Smooth)'),
            ('am_adam', 'Adam (US Male · Deep)'),
            ('am_michael', 'Michael (US Male · Natural)'),
            ('bf_emma', 'Emma (UK Female)'),
            ('bm_george', 'George (UK Male)'),
        ):
            self.cb_kokoro_voice.addItem(kl, kv)
        row_k.addWidget(self.cb_kokoro_voice, 1)
        c_eng.card_layout.addLayout(row_k)

        c_voices = self._add_card(
            layout,
            'Language Voices & Instant Audition',
            'Speak a Loud auto-detects English, German, and Arabic. Click Test to hear any voice right away.',
            ['voice', 'english', 'german', 'arabic', 'test', 'audition', 'christopher', 'conrad', 'hamed', 'custom'],
            sec_idx,
        )
        grid = QGridLayout()
        grid.setSpacing(8)

        def _populate(cb: QComboBox, items: List[dict]):
            for v in items:
                cb.addItem(v.get('label', v['id']), v['id'])

        self.cb_en_voice = QComboBox()
        _populate(self.cb_en_voice, self.catalog.get('voices', {}).get('english', []))
        self.cb_de_voice = QComboBox()
        _populate(self.cb_de_voice, self.catalog.get('voices', {}).get('german', []))
        self.cb_ar_voice = QComboBox()
        _populate(self.cb_ar_voice, self.catalog.get('voices', {}).get('arabic', []))

        for r, (lbl, cb, sample) in enumerate((
            ('English:', self.cb_en_voice, 'Hello! This is a quick voice preview with natural sentence flow.'),
            ('German:', self.cb_de_voice, 'Hallo! Dies ist eine kurze Hörprobe mit natürlicher Betonung.'),
            ('Arabic:', self.cb_ar_voice, 'مرحباً! هذه تجربة سريعة للصوت بنبرة طبيعية وواضحة.'),
        )):
            grid.addWidget(QLabel(lbl), r, 0)
            grid.addWidget(cb, r, 1)
            btn_t = QPushButton('▶ Test')
            btn_t.setObjectName('secondaryBtn')
            btn_t.setFixedWidth(74)
            btn_t.clicked.connect(lambda _, c=cb, s=sample: self._test_voice(c.currentData(), s))
            grid.addWidget(btn_t, r, 2)

        grid.addWidget(QLabel('Custom Voice ID:'), 3, 0)
        self.ed_custom_voice = QLineEdit()
        self.ed_custom_voice.setPlaceholderText('Optional override (e.g. en-GB-RyanNeural)')
        grid.addWidget(self.ed_custom_voice, 3, 1, 1, 2)
        c_voices.card_layout.addLayout(grid)

        c_pace = self._add_card(
            layout,
            'Speed & Natural Pause Rhythm',
            'Adjust how fast voices speak and how long they breathe at periods, question marks, and paragraph breaks.',
            ['speed', 'rate', 'pause', 'pacing', 'rhythm', 'cadence', 'breath', 'paragraph', 'question', 'period'],
            sec_idx,
        )
        self.cadence_preview = CadenceVisualPreview()
        c_pace.card_layout.addWidget(self.cadence_preview)

        pace_grid = QGridLayout()
        pace_grid.setSpacing(8)
        pace_grid.addWidget(QLabel('Playback Speed:'), 0, 0)
        self.sl_speed = QSlider(Qt.Orientation.Horizontal)
        self.sl_speed.setRange(50, 250)
        self.sl_speed.setValue(100)
        self.lbl_speed = QLabel('1.00x')
        self.lbl_speed.setFixedWidth(48)
        self.sl_speed.valueChanged.connect(lambda v: (self.lbl_speed.setText(f'{v / 100.0:.2f}x'), self._update_cadence_preview()))
        pace_grid.addWidget(self.sl_speed, 0, 1)
        pace_grid.addWidget(self.lbl_speed, 0, 2)

        pace_grid.addWidget(QLabel('Pause Pacing:'), 1, 0)
        self.cb_pause_pacing = QComboBox()
        self.cb_pause_pacing.addItem('Tight — Snappy, short breaths (65%)', 'tight')
        self.cb_pause_pacing.addItem('Natural — Balanced conversational pauses (Recommended)', 'natural')
        self.cb_pause_pacing.addItem('Relaxed — Calm audiobook pauses (135%)', 'relaxed')
        self.cb_pause_pacing.currentIndexChanged.connect(self._update_cadence_preview)
        pace_grid.addWidget(self.cb_pause_pacing, 1, 1, 1, 2)

        # Fine-grained synthesis rate (-50% .. +100%)
        pace_grid.addWidget(QLabel('Voice Base Rate (EN):'), 2, 0)
        self.sl_en_rate = QSlider(Qt.Orientation.Horizontal)
        self.sl_en_rate.setRange(-50, 100)
        self.sl_en_rate.setValue(0)
        self.lbl_en_rate = QLabel('+0%')
        self.lbl_en_rate.setFixedWidth(48)
        self.sl_en_rate.valueChanged.connect(lambda v: self.lbl_en_rate.setText(f'{v:+d}%'))
        pace_grid.addWidget(self.sl_en_rate, 2, 1)
        pace_grid.addWidget(self.lbl_en_rate, 2, 2)

        self.chk_speed_pitch = QCheckBox('Keep voice warm at high speeds (prevents chipmunk shrillness above 1.5x)')
        c_pace.card_layout.addLayout(pace_grid)
        c_pace.card_layout.addWidget(self.chk_speed_pitch)

    # ── Page 1: Subtitles (CC) ────────────────────────────────────────────────

    def _build_subtitles_page(self, layout: QVBoxLayout, sec_idx: int):
        c_prev = self._add_card(
            layout,
            'Live Cinema Subtitle Preview',
            'See exactly how your movie-style captions look on screen as you adjust size, position, and colors.',
            ['subtitle', 'subtitles', 'cc', 'caption', 'movie', 'preview', 'karaoke', 'position', 'size'],
            sec_idx,
        )
        self.sub_preview = SubtitleLivePreview()
        c_prev.card_layout.addWidget(self.sub_preview)

        act_row = QHBoxLayout()
        self.chk_subtitles_enabled = QCheckBox('Enable Movie Subtitles (CC)')
        self.chk_subtitles_auto_show = QCheckBox('Auto-show while speaking & auto-hide when idle')
        act_row.addWidget(self.chk_subtitles_enabled)
        act_row.addWidget(self.chk_subtitles_auto_show)
        act_row.addStretch(1)
        btn_live_pos = QPushButton('📐 Move && Resize Live on Screen')
        btn_live_pos.setObjectName('primaryBtn')
        btn_live_pos.clicked.connect(self._launch_live_subtitle_positioner)
        act_row.addWidget(btn_live_pos)
        c_prev.card_layout.addLayout(act_row)

        c_style = self._add_card(
            layout,
            'Subtitle Appearance & Behavior',
            'Customize placement, width, text size, colors, and click-through locking.',
            ['subtitle', 'font', 'width', 'color', 'opacity', 'click-through', 'karaoke', 'highlight'],
            sec_idx,
        )
        sg = QGridLayout()
        sg.setSpacing(8)

        sg.addWidget(QLabel('Screen Position:'), 0, 0)
        self.cb_sub_pos = QComboBox()
        for k, lbl in (
            ('bottom_center', 'Bottom Center (Cinema Default)'),
            ('top_center', 'Top Center'),
            ('bottom_left', 'Bottom Left'),
            ('bottom_right', 'Bottom Right'),
            ('top_left', 'Top Left'),
            ('top_right', 'Top Right'),
        ):
            self.cb_sub_pos.addItem(lbl, k)
        self.cb_sub_pos.currentIndexChanged.connect(self._update_subtitle_preview)
        sg.addWidget(self.cb_sub_pos, 0, 1, 1, 2)

        sg.addWidget(QLabel('Bar Width (% of screen):'), 1, 0)
        self.sl_subtitles_width = QSlider(Qt.Orientation.Horizontal)
        self.sl_subtitles_width.setRange(40, 95)
        self.sl_subtitles_width.setValue(80)
        self.lbl_subtitles_width = QLabel('80%')
        self.lbl_subtitles_width.setFixedWidth(44)
        self.sl_subtitles_width.valueChanged.connect(lambda v: (self.lbl_subtitles_width.setText(f'{v}%'), self._update_subtitle_preview()))
        sg.addWidget(self.sl_subtitles_width, 1, 1)
        sg.addWidget(self.lbl_subtitles_width, 1, 2)

        sg.addWidget(QLabel('Font Size:'), 2, 0)
        self.sl_sub_font = QSlider(Qt.Orientation.Horizontal)
        self.sl_sub_font.setRange(10, 36)
        self.sl_sub_font.setValue(16)
        self.lbl_sub_font = QLabel('16 pt')
        self.lbl_sub_font.setFixedWidth(44)
        self.sl_sub_font.valueChanged.connect(lambda v: (self.lbl_sub_font.setText(f'{v} pt'), self._update_subtitle_preview()))
        sg.addWidget(self.sl_sub_font, 2, 1)
        sg.addWidget(self.lbl_sub_font, 2, 2)

        sg.addWidget(QLabel('Background Opacity:'), 3, 0)
        self.sl_subtitles_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sl_subtitles_opacity.setRange(10, 100)
        self.sl_subtitles_opacity.setValue(85)
        self.lbl_subtitles_opacity = QLabel('85%')
        self.lbl_subtitles_opacity.setFixedWidth(44)
        self.sl_subtitles_opacity.valueChanged.connect(lambda v: (self.lbl_subtitles_opacity.setText(f'{v}%'), self._update_subtitle_preview()))
        sg.addWidget(self.sl_subtitles_opacity, 3, 1)
        sg.addWidget(self.lbl_subtitles_opacity, 3, 2)

        col_row = QHBoxLayout()
        self.btn_sub_text_col = QPushButton('Text Color')
        self.btn_sub_text_col.setObjectName('secondaryBtn')
        self.btn_sub_text_col.clicked.connect(lambda: self._pick_color('text'))
        self.btn_sub_bg_col = QPushButton('Background Color')
        self.btn_sub_bg_col.setObjectName('secondaryBtn')
        self.btn_sub_bg_col.clicked.connect(lambda: self._pick_color('bg'))
        btn_reset_sub_pos = QPushButton('Reset Custom Position')
        btn_reset_sub_pos.setObjectName('secondaryBtn')
        btn_reset_sub_pos.clicked.connect(self._reset_subtitle_position)
        col_row.addWidget(self.btn_sub_text_col)
        col_row.addWidget(self.btn_sub_bg_col)
        col_row.addWidget(btn_reset_sub_pos)
        col_row.addStretch(1)
        sg.addLayout(col_row, 4, 0, 1, 3)
        c_style.card_layout.addLayout(sg)

        self.chk_subtitles_karaoke = QCheckBox('Live word-by-word karaoke highlight (works online & offline)')
        self.chk_subtitles_karaoke.toggled.connect(self._update_subtitle_preview)
        self.chk_subtitles_click_through = QCheckBox('Click-through mode (mouse clicks pass right through captions)')
        self.chk_subtitles_click_through.toggled.connect(self._update_subtitle_preview)
        c_style.card_layout.addWidget(self.chk_subtitles_karaoke)
        c_style.card_layout.addWidget(self.chk_subtitles_click_through)

    # ── Page 2: Floating Player ───────────────────────────────────────────────

    def _build_player_page(self, layout: QVBoxLayout, sec_idx: int):
        c_vis = self._add_card(
            layout,
            'Floating Player Behavior (Live Preview)',
            'Pick how the floating player stays out of your way while you read and work.',
            ['hud', 'player', 'floating', 'orb', 'corner', 'edge', 'peek', 'ghost', 'opacity', 'theme'],
            sec_idx,
        )
        self.hud_preview = HudModeVisualPreview()
        c_vis.card_layout.addWidget(self.hud_preview)

        pg = QGridLayout()
        pg.setSpacing(8)
        pg.addWidget(QLabel('Workflow Style:'), 0, 0)
        self.cb_workflow_mode = QComboBox()
        self.cb_workflow_mode.addItem('Standard — Solid while playing, fades when idle', 'standard')
        self.cb_workflow_mode.addItem('Unobtrusive Ghost — Dims while playing so you can read behind it', 'unobtrusive')
        self.cb_workflow_mode.addItem('Auto Edge-Peek — Tucks into a 14px screen-edge tab', 'edge_peek')
        self.cb_workflow_mode.addItem('Idle Corner Orb — Shrinks into a tiny corner orb when idle', 'idle_orb')
        self.cb_workflow_mode.currentIndexChanged.connect(self._update_hud_preview)
        pg.addWidget(self.cb_workflow_mode, 0, 1, 1, 2)

        pg.addWidget(QLabel('Idle Orb Corner:'), 1, 0)
        self.cb_idle_orb_corner = QComboBox()
        self.cb_idle_orb_corner.addItem('Bottom-Left (OpenWhisper Default)', 'bottom_left')
        self.cb_idle_orb_corner.addItem('Bottom-Right', 'bottom_right')
        self.cb_idle_orb_corner.addItem('Top-Left', 'top_left')
        self.cb_idle_orb_corner.addItem('Top-Right', 'top_right')
        self.cb_idle_orb_corner.currentIndexChanged.connect(self._update_hud_preview)
        pg.addWidget(self.cb_idle_orb_corner, 1, 1, 1, 2)

        pg.addWidget(QLabel('Active Opacity:'), 2, 0)
        self.sl_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sl_opacity.setRange(20, 100)
        self.sl_opacity.setValue(100)
        self.lbl_opacity = QLabel('100%')
        self.lbl_opacity.setFixedWidth(44)
        self.sl_opacity.valueChanged.connect(lambda v: (self.lbl_opacity.setText(f'{v}%'), self._update_hud_preview()))
        pg.addWidget(self.sl_opacity, 2, 1)
        pg.addWidget(self.lbl_opacity, 2, 2)

        pg.addWidget(QLabel('Idle Opacity:'), 3, 0)
        self.sl_idle_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sl_idle_opacity.setRange(5, 100)
        self.sl_idle_opacity.setValue(15)
        self.lbl_idle_opacity = QLabel('15%')
        self.lbl_idle_opacity.setFixedWidth(44)
        self.sl_idle_opacity.valueChanged.connect(lambda v: (self.lbl_idle_opacity.setText(f'{v}%'), self._update_hud_preview()))
        pg.addWidget(self.sl_idle_opacity, 3, 1)
        pg.addWidget(self.lbl_idle_opacity, 3, 2)

        pg.addWidget(QLabel('Color Theme:'), 4, 0)
        self.cb_theme = QComboBox()
        self.cb_theme.addItem('Match System (Auto)', 'auto')
        self.cb_theme.addItem('Studio Dark', 'dark')
        self.cb_theme.addItem('Clean Light', 'light')
        pg.addWidget(self.cb_theme, 4, 1, 1, 2)
        c_vis.card_layout.addLayout(pg)

        self.chk_show_player = QCheckBox('Show Floating Player automatically when speaking starts')
        self.chk_enable_replay = QCheckBox('Keep player open at end of speech for 1-click Replay & Seeking')
        self.chk_idle_fading = QCheckBox('Fade or shrink player after idle timeout')
        c_vis.card_layout.addWidget(self.chk_show_player)
        c_vis.card_layout.addWidget(self.chk_enable_replay)
        c_vis.card_layout.addWidget(self.chk_idle_fading)

        c_btns = self._add_card(
            layout,
            'Button Labels & Jump Intervals',
            'Choose plain icons or labeled buttons, and set how many seconds the -/+ jump buttons skip.',
            ['button', 'label', 'text', 'icon', 'compact', 'comfortable', 'jump', 'skip', 'rewind', 'forward'],
            sec_idx,
        )
        # Backward-compatible view mode combo + plain-language radio options
        self.cb_view_mode = QComboBox()
        self.cb_view_mode.addItem('Compact', 'compact')
        self.cb_view_mode.addItem('Comfortable', 'comfortable')
        self.cb_view_mode.setVisible(False)

        self.rb_show_text = QRadioButton('Display the name next to each button icon (inside)')
        self.rb_hide_text = QRadioButton('Hide the text (icon-only buttons with tooltips)')
        self._bg_view = QButtonGroup(self)
        self._bg_view.addButton(self.rb_show_text)
        self._bg_view.addButton(self.rb_hide_text)
        self.rb_show_text.toggled.connect(self._sync_view_mode_radios)
        self.rb_hide_text.toggled.connect(self._sync_view_mode_radios)
        c_btns.card_layout.addWidget(self.rb_show_text)
        c_btns.card_layout.addWidget(self.rb_hide_text)

        jrow = QHBoxLayout()
        jrow.addWidget(QLabel('Jump Back (sec):'))
        self.sp_jump_back = QSpinBox()
        self.sp_jump_back.setRange(1, 120)
        self.sp_jump_back.setValue(25)
        jrow.addWidget(self.sp_jump_back)
        jrow.addSpacing(16)
        jrow.addWidget(QLabel('Jump Forward (sec):'))
        self.sp_jump_fwd = QSpinBox()
        self.sp_jump_fwd.setRange(1, 120)
        self.sp_jump_fwd.setValue(5)
        jrow.addWidget(self.sp_jump_fwd)
        jrow.addSpacing(16)
        jrow.addWidget(QLabel('Idle Delay (sec):'))
        self.sp_idle_timeout = QSpinBox()
        self.sp_idle_timeout.setRange(1, 60)
        self.sp_idle_timeout.setValue(5)
        jrow.addWidget(self.sp_idle_timeout)
        jrow.addStretch(1)
        c_btns.card_layout.addLayout(jrow)

        btn_reset_pos = QPushButton('Reset Saved Window Positions && Sizes')
        btn_reset_pos.setObjectName('secondaryBtn')
        btn_reset_pos.clicked.connect(self._reset_positions)
        c_btns.card_layout.addWidget(btn_reset_pos)

    # ── Page 3: Reading & Filters ─────────────────────────────────────────────

    def _build_reading_page(self, layout: QVBoxLayout, sec_idx: int):
        c_flt = self._add_card(
            layout,
            'Smart Reading Filters (Live Before → After Preview)',
            'Toggle any filter below and immediately see how raw text is cleaned before it is spoken aloud.',
            ['filter', 'markdown', 'url', 'link', 'code', 'citation', 'academic', 'footnote', 'caption', 'symbol', 'prosody', 'sandbox'],
            sec_idx,
        )
        fg = QGridLayout()
        fg.setSpacing(6)
        self.chk_filter_md = QCheckBox('Clean Markdown (headings, bold, links, tables)')
        self.chk_filter_urls = QCheckBox('Strip raw URLs (https://…)')
        self.chk_replace_symbols = QCheckBox('Speak math & arrow symbols (1920x1080 → by, → to)')
        self.chk_adaptive_prosody = QCheckBox('Natural aside pauses around (parentheticals)')
        self.chk_skip_citations = QCheckBox('Skip academic citations [1, 2], (Smith, 2024)')
        self.chk_skip_footnotes = QCheckBox('Skip Figure/Table captions & footnote lines')

        for idx_c, cb in enumerate((
            self.chk_filter_md, self.chk_filter_urls,
            self.chk_replace_symbols, self.chk_adaptive_prosody,
            self.chk_skip_citations, self.chk_skip_footnotes,
        )):
            cb.toggled.connect(self._update_filter_sandbox)
            fg.addWidget(cb, idx_c // 2, idx_c % 2)

        cb_row = QHBoxLayout()
        cb_row.addWidget(QLabel('Fenced Code Blocks (```…```):'))
        self.cb_code_block_mode = QComboBox()
        self.cb_code_block_mode.addItem('Read code aloud', 'read')
        self.cb_code_block_mode.addItem('Say "Code block." instead', 'announce')
        self.cb_code_block_mode.addItem('Skip completely', 'skip')
        self.cb_code_block_mode.currentIndexChanged.connect(self._update_filter_sandbox)
        cb_row.addWidget(self.cb_code_block_mode, 1)
        c_flt.card_layout.addLayout(fg)
        c_flt.card_layout.addLayout(cb_row)

        # Live side-by-side Before -> After Sandbox
        sbx = QHBoxLayout()
        sbx.setSpacing(10)
        left_col = QVBoxLayout()
        left_col.addWidget(QLabel('Raw Input (editable sample):'))
        self.ed_sandbox_in = QPlainTextEdit(self.SAMPLE_FILTER_TEXT)
        self.ed_sandbox_in.setFixedHeight(104)
        self.ed_sandbox_in.textChanged.connect(self._update_filter_sandbox)
        left_col.addWidget(self.ed_sandbox_in)

        right_col = QVBoxLayout()
        right_col.addWidget(QLabel('What Speak a Loud Actually Reads:'))
        self.ed_sandbox_out = QPlainTextEdit()
        self.ed_sandbox_out.setReadOnly(True)
        self.ed_sandbox_out.setFixedHeight(104)
        right_col.addWidget(self.ed_sandbox_out)

        sbx.addLayout(left_col, 1)
        sbx.addLayout(right_col, 1)
        c_flt.card_layout.addLayout(sbx)

        sbtn_row = QHBoxLayout()
        btn_speak_sbx = QPushButton('▶ Speak Preview Text')
        btn_speak_sbx.setObjectName('secondaryBtn')
        btn_speak_sbx.clicked.connect(self._speak_sandbox_text)
        btn_export_sbx = QPushButton('💾 Save Preview as MP3…')
        btn_export_sbx.setObjectName('secondaryBtn')
        btn_export_sbx.clicked.connect(self._export_sandbox_mp3)
        sbtn_row.addWidget(btn_speak_sbx)
        sbtn_row.addWidget(btn_export_sbx)
        sbtn_row.addStretch(1)
        c_flt.card_layout.addLayout(sbtn_row)

        c_lex = self._add_card(
            layout,
            'Pronunciation Dictionary (Lexicon)',
            'Teach custom pronunciations (for example: nginx → engine X, PyQt6 → Pie Cute 6).',
            ['lexicon', 'pronunciation', 'dictionary', 'word', 'acronym', 'jargon'],
            sec_idx,
        )
        self.chk_use_lexicon = QCheckBox('Enable custom pronunciation dictionary')
        self.chk_use_lexicon.toggled.connect(self._update_filter_sandbox)
        c_lex.card_layout.addWidget(self.chk_use_lexicon)

        self.tbl_lexicon = QTableWidget(0, 2)
        self.tbl_lexicon.setHorizontalHeaderLabels(['Written Word', 'Spoken As'])
        self.tbl_lexicon.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_lexicon.setFixedHeight(130)
        c_lex.card_layout.addWidget(self.tbl_lexicon)

        lrow = QHBoxLayout()
        btn_add_l = QPushButton('+ Add Word')
        btn_add_l.setObjectName('secondaryBtn')
        btn_add_l.clicked.connect(lambda: self.tbl_lexicon.insertRow(self.tbl_lexicon.rowCount()))
        btn_del_l = QPushButton('Remove Selected')
        btn_del_l.setObjectName('secondaryBtn')
        btn_del_l.clicked.connect(lambda: self.tbl_lexicon.removeRow(self.tbl_lexicon.currentRow()) if self.tbl_lexicon.currentRow() >= 0 else None)
        btn_imp_l = QPushButton('Import Dev Pack')
        btn_imp_l.setObjectName('secondaryBtn')
        btn_imp_l.clicked.connect(self._import_dev_lexicon)
        lrow.addWidget(btn_add_l)
        lrow.addWidget(btn_del_l)
        lrow.addWidget(btn_imp_l)
        lrow.addStretch(1)
        c_lex.card_layout.addLayout(lrow)

    # ── Page 4: Audio & System ────────────────────────────────────────────────

    def _build_audio_system_page(self, layout: QVBoxLayout, sec_idx: int):
        c_aud = self._add_card(
            layout,
            'Audio Output & Sound Quality',
            'Choose your speakers/headphones, enhance speech clarity, and automatically lower background music.',
            ['audio', 'output', 'speaker', 'headphone', 'device', 'sink', 'eq', 'clarity', 'duck', 'bluetooth'],
            sec_idx,
        )
        arow = QHBoxLayout()
        arow.addWidget(QLabel('Output Device:'))
        self.cb_audio_device = QComboBox()
        arow.addWidget(self.cb_audio_device, 1)
        btn_ref = QPushButton('↻ Refresh')
        btn_ref.setObjectName('secondaryBtn')
        btn_ref.clicked.connect(self._refresh_audio_devices)
        btn_set_dev = QPushButton('Use Device')
        btn_set_dev.setObjectName('secondaryBtn')
        btn_set_dev.clicked.connect(self._apply_audio_device)
        arow.addWidget(btn_ref)
        arow.addWidget(btn_set_dev)
        c_aud.card_layout.addLayout(arow)

        self.chk_voice_clarity = QCheckBox('Voice Clarity EQ (crisper speech on laptop speakers)')
        self.chk_duck_audio = QCheckBox('Lower background apps (YouTube, Spotify) while speaking')
        self.chk_auto_pause_bt = QCheckBox('Auto-pause if Bluetooth headphones disconnect (rewind 3s on reconnect)')
        self.chk_battery_saver = QCheckBox('Battery Saver (limit parallel synthesis on battery power)')
        for cb in (self.chk_voice_clarity, self.chk_duck_audio, self.chk_auto_pause_bt, self.chk_battery_saver):
            c_aud.card_layout.addWidget(cb)

        drow = QHBoxLayout()
        drow.addWidget(QLabel('Background Volume While Speaking:'))
        self.sl_duck_vol = QSlider(Qt.Orientation.Horizontal)
        self.sl_duck_vol.setRange(5, 90)
        self.sl_duck_vol.setValue(40)
        self.lbl_duck_vol = QLabel('40%')
        self.lbl_duck_vol.setFixedWidth(40)
        self.sl_duck_vol.valueChanged.connect(lambda v: self.lbl_duck_vol.setText(f'{v}%'))
        drow.addWidget(self.sl_duck_vol, 1)
        drow.addWidget(self.lbl_duck_vol)
        c_aud.card_layout.addLayout(drow)

        c_tr = self._add_card(
            layout,
            'Optional Translation',
            'Automatically translate highlighted text before reading it aloud.',
            ['translate', 'translation', 'deepl', 'google', 'language'],
            sec_idx,
        )
        self.chk_translate = QCheckBox('Translate text before speaking')
        c_tr.card_layout.addWidget(self.chk_translate)
        tg = QGridLayout()
        tg.addWidget(QLabel('Target Language:'), 0, 0)
        self.cb_trans_to = QComboBox()
        for code, name in (('en', 'English'), ('de', 'German'), ('ar', 'Arabic'), ('fr', 'French'), ('es', 'Spanish')):
            self.cb_trans_to.addItem(name, code)
        tg.addWidget(self.cb_trans_to, 0, 1)
        tg.addWidget(QLabel('Provider:'), 0, 2)
        self.cb_trans_prov = QComboBox()
        self.cb_trans_prov.addItem('Google (Free)', 'google')
        self.cb_trans_prov.addItem('DeepL API', 'deepl')
        tg.addWidget(self.cb_trans_prov, 0, 3)
        c_tr.card_layout.addLayout(tg)

        c_sys = self._add_card(
            layout,
            'Cache, History Export & System Health',
            'Manage cached audio files, export your spoken reading log, or run a quick health check.',
            ['cache', 'clear', 'encrypt', 'history', 'export', 'markdown', 'csv', 'diagnostics', 'health', 'doctor'],
            sec_idx,
        )
        self.chk_encrypt_cache = QCheckBox('Encrypt cached audio files at rest (AES-256)')
        c_sys.card_layout.addWidget(self.chk_encrypt_cache)

        sys_row = QHBoxLayout()
        self.lbl_cache_size = QLabel('Cache: …')
        sys_row.addWidget(self.lbl_cache_size)
        sys_row.addStretch(1)
        btn_clr = QPushButton('Clear Cache')
        btn_clr.setObjectName('secondaryBtn')
        btn_clr.clicked.connect(self._clear_cache)
        btn_md = QPushButton('Export History (.md)')
        btn_md.setObjectName('secondaryBtn')
        btn_md.clicked.connect(self._export_history_md)
        btn_diag = QPushButton('Run Health Check')
        btn_diag.setObjectName('secondaryBtn')
        btn_diag.clicked.connect(self._run_diagnostics)
        sys_row.addWidget(btn_clr)
        sys_row.addWidget(btn_md)
        sys_row.addWidget(btn_diag)
        c_sys.card_layout.addLayout(sys_row)

    # ── Navigation & Instant Search ───────────────────────────────────────────

    def _on_nav_changed(self, row: int):
        if 0 <= row < self.pages.count():
            self.pages.setCurrentIndex(row)

    def _on_search_changed(self, query: str):
        q = (query or '').strip().lower()
        if not q:
            for c in self.cards:
                c.setVisible(True)
            self.search_hint_lbl.setVisible(False)
            return

        matches_by_section: Dict[int, int] = {}
        total_matches = 0
        for c in self.cards:
            hit = q in c.search_blob
            c.setVisible(hit)
            if hit:
                total_matches += 1
                matches_by_section[c.section_idx] = matches_by_section.get(c.section_idx, 0) + 1

        if total_matches == 0:
            self.search_hint_lbl.setText('No matching settings found.')
            self.search_hint_lbl.setVisible(True)
        else:
            # Automatically jump to the first section that has a match
            first_sec = min(matches_by_section.keys())
            self.nav_list.setCurrentRow(first_sec)
            self.search_hint_lbl.setText(f'Showing {total_matches} matching card(s)')
            self.search_hint_lbl.setVisible(True)

    # ── Live Preview Updaters ─────────────────────────────────────────────────

    def _sync_view_mode_radios(self):
        is_show = self.rb_show_text.isChecked()
        idx = self.cb_view_mode.findData('comfortable' if is_show else 'compact')
        if idx >= 0:
            self.cb_view_mode.setCurrentIndex(idx)
        self._update_hud_preview()

    def _update_cadence_preview(self):
        self.cadence_preview.update_preview(
            pacing=self.cb_pause_pacing.currentData() or 'natural',
            speed=self.sl_speed.value() / 100.0,
        )

    def _update_subtitle_preview(self):
        self.sub_preview.update_preview(
            pos_mode=self.cb_sub_pos.currentData() or 'bottom_center',
            width_pct=self.sl_subtitles_width.value(),
            font_pt=self.sl_sub_font.value(),
            bg_hex=self._sub_bg_color,
            text_hex=self._sub_text_color,
            opacity=self.sl_subtitles_opacity.value() / 100.0,
            karaoke=self.chk_subtitles_karaoke.isChecked(),
            click_through=self.chk_subtitles_click_through.isChecked(),
        )

    def _update_hud_preview(self):
        self.hud_preview.update_preview(
            workflow_mode=self.cb_workflow_mode.currentData() or 'standard',
            orb_corner=self.cb_idle_orb_corner.currentData() or 'bottom_left',
            active_opacity=self.sl_opacity.value() / 100.0,
            idle_opacity=self.sl_idle_opacity.value() / 100.0,
            show_labels=self.rb_show_text.isChecked(),
        )

    def _update_filter_sandbox(self):
        raw = self.ed_sandbox_in.toPlainText()
        cleaned = clean_and_filter_text(
            raw,
            filter_markdown=self.chk_filter_md.isChecked(),
            filter_urls=self.chk_filter_urls.isChecked(),
            filter_code=(self.cb_code_block_mode.currentData() == 'skip'),
            replace_symbols=self.chk_replace_symbols.isChecked(),
            use_lexicon=self.chk_use_lexicon.isChecked(),
            adaptive_prosody=self.chk_adaptive_prosody.isChecked(),
            skip_citations=self.chk_skip_citations.isChecked(),
            skip_footnotes_captions=self.chk_skip_footnotes.isChecked(),
            code_block_mode=self.cb_code_block_mode.currentData() or 'read',
        )
        self.ed_sandbox_out.setPlainText(cleaned)

    def _update_all_previews(self):
        self._update_cadence_preview()
        self._update_subtitle_preview()
        self._update_hud_preview()
        self._update_filter_sandbox()

    # ── Actions & Load/Save ───────────────────────────────────────────────────

    def _refresh_audio_devices(self):
        self._audio_devices = get_audio_output_devices()
        self.cb_audio_device.clear()
        def_idx = 0
        for i, d in enumerate(self._audio_devices):
            tag = ' (Active)' if d.get('default') else ''
            self.cb_audio_device.addItem(f"{d.get('name', d.get('id'))}{tag}", d)
            if d.get('default'):
                def_idx = i
        if self.cb_audio_device.count() == 0:
            self.cb_audio_device.addItem('System Default Audio Output', None)
        else:
            self.cb_audio_device.setCurrentIndex(def_idx)

    def _apply_audio_device(self):
        dev = self.cb_audio_device.currentData()
        if isinstance(dev, dict):
            ok = set_audio_output_device(dev.get('id', ''), dev.get('backend', 'wpctl'))
            self.status_lbl.setText('Audio output switched!' if ok else 'Could not switch audio device.')
            if ok:
                self._refresh_audio_devices()

    def _pick_color(self, which: str):
        cur = QColor(self._sub_text_color if which == 'text' else self._sub_bg_color)
        chosen = QColorDialog.getColor(cur, self, 'Pick Subtitle Color')
        if chosen.isValid():
            if which == 'text':
                self._sub_text_color = chosen.name().upper()
            else:
                self._sub_bg_color = chosen.name().upper()
            self._update_subtitle_preview()

    def _test_voice(self, voice_id: str, sample_text: str):
        if not voice_id:
            return
        self.status_lbl.setText(f'Playing voice preview ({voice_id})…')
        subprocess.Popen(
            ['bash', os.path.join(SCRIPT_DIR, 'speak.sh'), '--en-voice', voice_id, '--de-voice', voice_id, '--ar-voice', voice_id, '--text', sample_text],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=get_sanitized_env(),
        )

    def _speak_sandbox_text(self):
        txt = self.ed_sandbox_out.toPlainText().strip()
        if txt:
            subprocess.Popen(
                ['bash', os.path.join(SCRIPT_DIR, 'speak.sh'), '--text', txt],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=get_sanitized_env(),
            )

    def _export_sandbox_mp3(self):
        txt = self.ed_sandbox_out.toPlainText().strip()
        if not txt:
            return
        dest, _ = QFileDialog.getSaveFileName(self, 'Save Preview as MP3', os.path.expanduser('~/Downloads/preview.mp3'), 'MP3 Audio (*.mp3)')
        if dest:
            if not dest.lower().endswith('.mp3'):
                dest += '.mp3'
            subprocess.Popen(
                ['bash', os.path.join(SCRIPT_DIR, 'speak.sh'), '--generate-only', '--output', dest, '--text', txt],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=get_sanitized_env(),
            )
            self.status_lbl.setText(f'Exporting MP3 to {os.path.basename(dest)}…')

    def _launch_live_subtitle_positioner(self):
        self.chk_subtitles_enabled.setChecked(True)
        self._save_all()
        if send_hud_ipc('edit-subtitles'):
            self.status_lbl.setText('Live Subtitle bar unlocked on screen — drag to move, drag edges to resize, then click Lock!')
        else:
            self.status_lbl.setText('Saved! Start or restart speak-aloud-daemon to position live on screen.')

    def _reset_subtitle_position(self):
        pos_file = os.path.join(CONFIG_DIR, 'ui_positions.json')
        try:
            if os.path.isfile(pos_file):
                data = json.load(open(pos_file, 'r', encoding='utf-8'))
                data.pop('subtitles_window', None)
                with open(pos_file, 'w', encoding='utf-8') as f:
                    json.dump(data, f, indent=2)
            send_hud_ipc('reload-settings')
            self.status_lbl.setText('Subtitle position reset to preset alignment.')
        except Exception:
            pass

    def _reset_positions(self):
        pos_file = os.path.join(CONFIG_DIR, 'ui_positions.json')
        try:
            if os.path.isfile(pos_file):
                os.unlink(pos_file)
            self.status_lbl.setText('Window positions & sizes reset to defaults.')
        except OSError:
            pass

    def _import_dev_lexicon(self):
        added = import_community_lexicon(config_dir=CONFIG_DIR)
        self._load_lexicon_table()
        self.status_lbl.setText(f'Added {added} developer pronunciation entries.')

    def _load_lexicon_table(self):
        lex = load_lexicon(config_dir=CONFIG_DIR)
        self.tbl_lexicon.setRowCount(0)
        for k, v in sorted(lex.items()):
            r = self.tbl_lexicon.rowCount()
            self.tbl_lexicon.insertRow(r)
            self.tbl_lexicon.setItem(r, 0, QTableWidgetItem(str(k)))
            self.tbl_lexicon.setItem(r, 1, QTableWidgetItem(str(v)))

    def _refresh_cache_label(self):
        total = 0
        count = 0
        if os.path.isdir(CACHE_DIR):
            for p in glob.glob(os.path.join(CACHE_DIR, '**', '*'), recursive=True):
                if os.path.isfile(p):
                    count += 1
                    try:
                        total += os.path.getsize(p)
                    except OSError:
                        pass
        mb = total / (1024 * 1024)
        self.lbl_cache_size.setText(f'Audio Cache: {count} files ({mb:.1f} MB)')

    def _clear_cache(self):
        if os.path.isdir(CACHE_DIR):
            for p in glob.glob(os.path.join(CACHE_DIR, '**', '*.mp3'), recursive=True):
                try:
                    os.unlink(p)
                except OSError:
                    pass
        self._refresh_cache_label()
        self.status_lbl.setText('Audio cache cleared.')

    def _export_history_md(self):
        dest, _ = QFileDialog.getSaveFileName(self, 'Export Spoken History', os.path.expanduser('~/Downloads/spoken_history.md'), 'Markdown (*.md);;CSV (*.csv)')
        if dest:
            ok = export_history_as_csv(dest) if dest.lower().endswith('.csv') else export_history_as_markdown(dest)
            self.status_lbl.setText(f'Exported history to {os.path.basename(dest)}' if ok else 'No history to export yet.')

    def _run_diagnostics(self):
        report = generate_system_diagnostics()
        QMessageBox.information(self, 'Speak a Loud — System Health', str(report)[:3000])

    def _set_combo_by_data(self, cb: QComboBox, val: str):
        idx = cb.findData(val)
        cb.setCurrentIndex(idx if idx >= 0 else 0)

    def _load_values(self):
        st = TTSSettingsStore(CONFIG_DIR).load()

        # Voices & Pace
        self._set_combo_by_data(self.cb_en_engine, st.get('en_engine', 'auto'))
        self._set_combo_by_data(self.cb_kokoro_voice, st.get('kokoro_voice', 'af_heart'))
        self._set_combo_by_data(self.cb_en_voice, st.get('voice_en', 'en-US-ChristopherNeural'))
        self._set_combo_by_data(self.cb_de_voice, st.get('voice_de', 'de-DE-ConradNeural'))
        self._set_combo_by_data(self.cb_ar_voice, st.get('voice_ar', 'ar-SA-HamedNeural'))
        self.ed_custom_voice.setText(st.get('custom_voice', ''))

        try:
            spd = float(st.get('global_speed', '1.0'))
        except ValueError:
            spd = 1.0
        self.sl_speed.setValue(max(50, min(250, int(round(spd * 100)))))
        self._set_combo_by_data(self.cb_pause_pacing, st.get('pause_pacing', 'natural'))
        self.sl_en_rate.setValue(max(-50, min(100, read_int_cfg('rate', 0, strip_chars='+%'))))
        self.chk_speed_pitch.setChecked(st.get('speed_pitch_compensation', 'yes') == 'yes')

        # Subtitles
        self.chk_subtitles_enabled.setChecked(st.get('subtitles_enabled', 'no') == 'yes')
        self.chk_subtitles_auto_show.setChecked(st.get('subtitles_auto_show', 'no') == 'yes')
        self._set_combo_by_data(self.cb_sub_pos, st.get('subtitles_position', 'bottom_center'))
        self.sl_subtitles_width.setValue(max(40, min(95, int(float(st.get('subtitles_width_percent', '80'))))))
        self.sl_sub_font.setValue(max(10, min(36, int(float(st.get('subtitles_font_size', '16'))))))
        self.sl_subtitles_opacity.setValue(max(10, min(100, int(round(float(st.get('subtitles_bg_opacity', '0.85')) * 100)))))
        self._sub_text_color = st.get('subtitles_text_color', '#FFFFFF')
        self._sub_bg_color = st.get('subtitles_bg_color', '#0A0C10')
        self.chk_subtitles_karaoke.setChecked(st.get('subtitles_karaoke', 'yes') == 'yes')
        self.chk_subtitles_click_through.setChecked(st.get('subtitles_click_through', 'yes') == 'yes')

        # Floating Player
        self._set_combo_by_data(self.cb_workflow_mode, st.get('hud_workflow_mode', 'standard'))
        self._set_combo_by_data(self.cb_idle_orb_corner, st.get('hud_idle_orb_corner', 'bottom_left'))
        self.sl_opacity.setValue(max(20, min(100, int(round(float(st.get('hud_opacity', '1.0')) * 100)))))
        self.sl_idle_opacity.setValue(max(5, min(100, int(round(float(st.get('hud_idle_opacity', '0.15')) * 100)))))
        self._set_combo_by_data(self.cb_theme, st.get('ui_theme', 'auto'))
        self.chk_show_player.setChecked(st.get('show_hud', 'yes') == 'yes')
        self.chk_enable_replay.setChecked(st.get('replay_at_end', 'yes') == 'yes')
        self.chk_idle_fading.setChecked(st.get('hud_idle_fading_enabled', 'yes') == 'yes')

        vm = st.get('hud_view_mode', 'compact').lower()
        if vm == 'comfortable':
            self.rb_show_text.setChecked(True)
        else:
            self.rb_hide_text.setChecked(True)
        self._sync_view_mode_radios()

        self.sp_jump_back.setValue(max(1, min(120, int(float(st.get('jump_backward_sec', '25'))))))
        self.sp_jump_fwd.setValue(max(1, min(120, int(float(st.get('jump_forward_sec', '5'))))))
        self.sp_idle_timeout.setValue(max(1, min(60, int(float(st.get('hud_idle_timeout_sec', '5'))))))

        # Reading & Filters
        self.chk_filter_md.setChecked(st.get('filter_markdown', 'yes') == 'yes')
        self.chk_filter_urls.setChecked(st.get('filter_urls', 'yes') == 'yes')
        self.chk_replace_symbols.setChecked(st.get('replace_symbols', 'yes') == 'yes')
        self.chk_adaptive_prosody.setChecked(st.get('adaptive_prosody', 'yes') == 'yes')
        self.chk_skip_citations.setChecked(st.get('skip_citations', 'no') == 'yes')
        self.chk_skip_footnotes.setChecked(st.get('skip_footnotes_captions', 'no') == 'yes')
        self._set_combo_by_data(self.cb_code_block_mode, st.get('code_block_mode', 'read'))
        self.chk_use_lexicon.setChecked(st.get('use_lexicon', 'yes') == 'yes')
        self._load_lexicon_table()

        # Audio & System
        self._refresh_audio_devices()
        self.chk_voice_clarity.setChecked(st.get('voice_clarity_eq', 'no') == 'yes')
        self.chk_duck_audio.setChecked(st.get('duck_background_audio', 'no') == 'yes')
        self.sl_duck_vol.setValue(max(5, min(90, int(float(st.get('duck_volume_percent', '40'))))))
        self.chk_auto_pause_bt.setChecked(st.get('auto_pause_bluetooth', 'yes') == 'yes')
        self.chk_battery_saver.setChecked(st.get('battery_saver', 'yes') == 'yes')
        self.chk_translate.setChecked(st.get('translate_enabled', 'no') == 'yes')
        self._set_combo_by_data(self.cb_trans_to, st.get('translate_to', 'en'))
        self._set_combo_by_data(self.cb_trans_prov, st.get('translate_provider', 'google'))
        self.chk_encrypt_cache.setChecked(st.get('encrypt_audio_cache', 'no') == 'yes')
        self._refresh_cache_label()

    def _save_all(self):
        wf = self.cb_workflow_mode.currentData() or 'standard'
        en_rate_str = f'{self.sl_en_rate.value():+d}%'
        spd_str = f'{self.sl_speed.value() / 100.0:.2f}'
        vm = 'comfortable' if self.rb_show_text.isChecked() else 'compact'
        code_mode = self.cb_code_block_mode.currentData() or 'read'

        payload = {
            'en_engine': self.cb_en_engine.currentData() or 'auto',
            'kokoro_voice': self.cb_kokoro_voice.currentData() or 'af_heart',
            'voice_en': self.cb_en_voice.currentData() or 'en-US-ChristopherNeural',
            'voice_de': self.cb_de_voice.currentData() or 'de-DE-ConradNeural',
            'voice_ar': self.cb_ar_voice.currentData() or 'ar-SA-HamedNeural',
            'custom_voice': self.ed_custom_voice.text().strip(),
            'global_speed': spd_str,
            'rate_en': en_rate_str,
            'pause_pacing': self.cb_pause_pacing.currentData() or 'natural',
            'speed_pitch_compensation': 'yes' if self.chk_speed_pitch.isChecked() else 'no',
            'subtitles_enabled': 'yes' if self.chk_subtitles_enabled.isChecked() else 'no',
            'subtitles_auto_show': 'yes' if self.chk_subtitles_auto_show.isChecked() else 'no',
            'subtitles_position': self.cb_sub_pos.currentData() or 'bottom_center',
            'subtitles_width_percent': str(self.sl_subtitles_width.value()),
            'subtitles_font_size': str(self.sl_sub_font.value()),
            'subtitles_bg_opacity': f'{self.sl_subtitles_opacity.value() / 100.0:.2f}',
            'subtitles_text_color': self._sub_text_color,
            'subtitles_bg_color': self._sub_bg_color,
            'subtitles_karaoke': 'yes' if self.chk_subtitles_karaoke.isChecked() else 'no',
            'subtitles_click_through': 'yes' if self.chk_subtitles_click_through.isChecked() else 'no',
            'hud_workflow_mode': wf,
            'hud_idle_orb_enabled': 'yes' if wf == 'idle_orb' else 'no',
            'hud_idle_orb_corner': self.cb_idle_orb_corner.currentData() or 'bottom_left',
            'hud_opacity': f'{self.sl_opacity.value() / 100.0:.2f}',
            'hud_idle_opacity': f'{self.sl_idle_opacity.value() / 100.0:.2f}',
            'hud_idle_fading_enabled': 'yes' if self.chk_idle_fading.isChecked() else 'no',
            'hud_idle_timeout_sec': str(self.sp_idle_timeout.value()),
            'ui_theme': self.cb_theme.currentData() or 'auto',
            'show_hud': 'yes' if self.chk_show_player.isChecked() else 'no',
            'replay_at_end': 'yes' if self.chk_enable_replay.isChecked() else 'no',
            'hud_view_mode': vm,
            'jump_backward_sec': str(self.sp_jump_back.value()),
            'jump_forward_sec': str(self.sp_jump_fwd.value()),
            'filter_markdown': 'yes' if self.chk_filter_md.isChecked() else 'no',
            'filter_urls': 'yes' if self.chk_filter_urls.isChecked() else 'no',
            'replace_symbols': 'yes' if self.chk_replace_symbols.isChecked() else 'no',
            'adaptive_prosody': 'yes' if self.chk_adaptive_prosody.isChecked() else 'no',
            'skip_citations': 'yes' if self.chk_skip_citations.isChecked() else 'no',
            'skip_footnotes_captions': 'yes' if self.chk_skip_footnotes.isChecked() else 'no',
            'code_block_mode': code_mode,
            'skip_code': 'yes' if code_mode == 'skip' else 'no',
            'use_lexicon': 'yes' if self.chk_use_lexicon.isChecked() else 'no',
            'voice_clarity_eq': 'yes' if self.chk_voice_clarity.isChecked() else 'no',
            'duck_background_audio': 'yes' if self.chk_duck_audio.isChecked() else 'no',
            'duck_volume_percent': str(self.sl_duck_vol.value()),
            'auto_pause_bluetooth': 'yes' if self.chk_auto_pause_bt.isChecked() else 'no',
            'battery_saver': 'yes' if self.chk_battery_saver.isChecked() else 'no',
            'translate_enabled': 'yes' if self.chk_translate.isChecked() else 'no',
            'translate_to': self.cb_trans_to.currentData() or 'en',
            'translate_provider': self.cb_trans_prov.currentData() or 'google',
            'encrypt_audio_cache': 'yes' if self.chk_encrypt_cache.isChecked() else 'no',
        }

        TTSSettingsStore(CONFIG_DIR).save(payload)

        # Save pronunciation lexicon table
        lex: Dict[str, str] = {}
        for r in range(self.tbl_lexicon.rowCount()):
            k_it = self.tbl_lexicon.item(r, 0)
            v_it = self.tbl_lexicon.item(r, 1)
            k = k_it.text().strip() if k_it else ''
            v = v_it.text().strip() if v_it else ''
            if k and v:
                lex[k] = v
        save_lexicon(lex, config_dir=CONFIG_DIR)

        send_hud_ipc('reload-settings')
        self.status_lbl.setText('✓ Saved and applied live to your Floating Player & Subtitles!')

    def _reset_defaults(self):
        TTSSettingsStore(CONFIG_DIR).save(dict(TTSSettingsStore.DEFAULTS))
        self._load_values()
        self._update_all_previews()
        send_hud_ipc('reload-settings')
        self.status_lbl.setText('Restored clean factory defaults.')

    def _apply_stylesheet(self):
        theme = get_effective_theme(QApplication.instance())
        if theme == 'light':
            bg, sb, card, border, fg, sub = '#F8FAFC', '#EEF2F7', '#FFFFFF', '#CBD5E1', '#0F172A', '#475569'
        else:
            bg, sb, card, border, fg, sub = '#0F131B', '#141925', '#181E2C', '#283247', '#F1F5F9', '#94A3B8'

        self.setStyleSheet(f"""
            QWidget {{ background-color: {bg}; color: {fg}; font-family: 'Inter', 'Segoe UI', sans-serif; font-size: 13px; }}
            QFrame#sidebar {{ background-color: {sb}; border-right: 1px solid {border}; }}
            QLabel#brandTitle {{ font-size: 17px; font-weight: 700; color: #818CF8; background: transparent; }}
            QLabel#brandSub {{ font-size: 11px; color: {sub}; background: transparent; margin-bottom: 4px; }}
            QLineEdit#searchBox {{ background-color: {card}; border: 1px solid {border}; border-radius: 8px; padding: 7px 10px; }}
            QLineEdit#searchBox:focus {{ border-color: #6366F1; }}
            QLabel#searchHint {{ font-size: 11px; color: #818CF8; background: transparent; }}
            QListWidget#navList {{ background: transparent; outline: none; }}
            QListWidget#navList::item {{ padding: 9px 10px; border-radius: 8px; color: {fg}; font-weight: 500; }}
            QListWidget#navList::item:selected {{ background-color: #4F46E5; color: #FFFFFF; font-weight: 600; }}
            QListWidget#navList::item:hover:!selected {{ background-color: rgba(99, 102, 241, 0.16); }}
            QLabel#sidebarTip {{ font-size: 11px; color: {sub}; background: transparent; padding-top: 6px; }}
            QLabel#pageTitle {{ font-size: 20px; font-weight: 700; background: transparent; }}
            QLabel#pageDesc {{ font-size: 12px; color: {sub}; background: transparent; margin-bottom: 4px; }}
            QFrame#settingsCard {{ background-color: {card}; border: 1px solid {border}; border-radius: 12px; }}
            QLabel#cardTitle {{ font-size: 14px; font-weight: 700; background: transparent; }}
            QLabel#cardSubtitle {{ font-size: 12px; color: {sub}; background: transparent; }}
            QLabel {{ background: transparent; }}
            QCheckBox, QRadioButton {{ background: transparent; spacing: 8px; }}
            QComboBox, QLineEdit, QSpinBox, QPlainTextEdit, QTableWidget {{
                background-color: {bg}; border: 1px solid {border}; border-radius: 7px; padding: 5px 8px; color: {fg};
            }}
            QPushButton#primaryBtn {{
                background-color: #4F46E5; color: #FFFFFF; border: none; border-radius: 8px;
                padding: 8px 16px; font-weight: 600;
            }}
            QPushButton#primaryBtn:hover {{ background-color: #6366F1; }}
            QPushButton#secondaryBtn {{
                background-color: {card}; color: {fg}; border: 1px solid {border}; border-radius: 8px;
                padding: 6px 12px; font-weight: 500;
            }}
            QPushButton#secondaryBtn:hover {{ border-color: #6366F1; }}
            QFrame#footerBar {{ background-color: {sb}; border-top: 1px solid {border}; }}
            QLabel#footerStatus {{ font-size: 12px; color: {sub}; background: transparent; }}
        """)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    win = TTSSettingsWindow()
    win.show()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
