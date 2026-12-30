#!/usr/bin/env python3
"""
Speak a Loud — Lumina-Grade Settings Studio (PyQt6).

Clean, approachable, searchable preferences window inspired by Lumina Ambient:
  - Top header bar with brand icon, Basic/Advanced switch (OFF by default), and Apply & Reload
  - Crisp 36px sidebar rows with monochrome Lucide vector SVG icons (zero emoji tofu)
  - Progressive disclosure: 1-2 focused cards per page by default; Advanced toggle or instant
    search reveals power-user cards seamlessly
  - 4 compact real-time visual previews:
      1. Voices & Pace      — Live pause cadence timeline
      2. Subtitles          — Live cinema rounded-pill karaoke mockup + Live on-screen positioner
      3. Floating Player    — Live Standard / Ghost / Edge-Peek / Idle Corner Orb desktop mockup
      4. Reading & Filters  — Live Before -> After text filter sandbox
      5. Audio & System     — Output device, Voice Clarity EQ, ducking, battery saver & diagnostics
"""

import glob
import json
import os
import shutil
import socket
import subprocess
import sys
from typing import Any, Dict, List, Optional, Tuple

from PyQt6.QtCore import QByteArray, QEvent, QObject, QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

from desktop_identity import set_process_name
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
    get_runtime_dir,
    get_sanitized_env,
    import_community_lexicon,
    invalidate_theme_cache,
    load_lexicon,
    save_lexicon,
)

CONFIG_DIR = os.path.expanduser('~/.config/tts_settings')
CACHE_DIR = os.path.expanduser('~/.cache/speak-aloud')
SHARED_JSON = os.path.join(SCRIPT_DIR, 'tts-shared.json')


# ── Lucide Monochrome Vector SVG Icons ────────────────────────────────────────

LUCIDE_SVGS: Dict[str, str] = {
    'mic': (
        '<path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" '
        'stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M19 10v2a7 7 0 0 1-14 0v-2" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<line x1="12" x2="12" y1="19" y2="22" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
    ),
    'subtitles': (
        '<rect x="2" y="5" width="20" height="14" rx="2" stroke="{color}" stroke-width="2" fill="none" stroke-linejoin="round"/>'
        '<path d="M7 15h4M15 15h2M7 11h2M13 11h4" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
    ),
    'sliders': (
        '<line x1="4" x2="4" y1="21" y2="14" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
        '<line x1="4" x2="4" y1="10" y2="3" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
        '<line x1="12" x2="12" y1="21" y2="12" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
        '<line x1="12" x2="12" y1="8" y2="3" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
        '<line x1="20" x2="20" y1="21" y2="16" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
        '<line x1="20" x2="20" y1="12" y2="3" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
        '<line x1="2" x2="6" y1="14" y2="14" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
        '<line x1="10" x2="14" y1="8" y2="8" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
        '<line x1="18" x2="22" y1="16" y2="16" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
    ),
    'book-open': (
        '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'volume-2': (
        '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5" stroke="{color}" stroke-width="2" fill="none" stroke-linejoin="round"/>'
        '<path d="M15.54 8.46a5 5 0 0 1 0 7.07M19.07 4.93a10 10 0 0 1 0 14.14" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round"/>'
    ),
    'search': (
        '<circle cx="11" cy="11" r="7" stroke="{color}" stroke-width="2" fill="none"/>'
        '<line x1="20" x2="16.2" y1="20" y2="16.2" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
    ),
    'play': (
        '<polygon points="6 4 20 12 6 20 6 4" fill="{color}" stroke="{color}" stroke-width="1.6" stroke-linejoin="round"/>'
    ),
    'move': (
        '<polyline points="5 9 2 12 5 15" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<polyline points="9 5 12 2 15 5" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<polyline points="15 19 12 22 9 19" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<polyline points="19 9 22 12 19 15" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<line x1="2" x2="22" y1="12" y2="12" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
        '<line x1="12" x2="12" y1="2" y2="22" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
    ),
    'refresh-cw': (
        '<path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M3 3v5h5" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M16 16h5v5" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'download': (
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3" '
        'stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'check': (
        '<path d="M20 6 9 17l-5-5" stroke="{color}" stroke-width="2.6" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'rotate-ccw': (
        '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M3 3v5h5" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'plus': (
        '<path d="M12 5v14M5 12h14" stroke="{color}" stroke-width="2.2" fill="none" stroke-linecap="round"/>'
    ),
    'trash-2': (
        '<path d="M3 6h18M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2" '
        'stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'activity': (
        '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'chevron-down': (
        '<path d="m6 9 6 6 6-6" stroke="{color}" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
}

_ICON_CACHE: Dict[Tuple[str, str, int], QIcon] = {}
_PIXMAP_CACHE: Dict[Tuple[str, str, int], QPixmap] = {}


def lucide_pixmap(name: str, color: str = '#94A3B8', size: int = 15) -> QPixmap:
    key = (name, color, size)
    cached = _PIXMAP_CACHE.get(key)
    if cached is not None:
        return cached
    body = LUCIDE_SVGS.get(name, LUCIDE_SVGS['sliders']).format(color=color)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 24 24">{body}</svg>'
    renderer = QSvgRenderer(QByteArray(svg.encode('utf-8')))
    px = QPixmap(size * 2, size * 2)
    px.fill(QColor(0, 0, 0, 0))
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, size * 2, size * 2))
    painter.end()
    px.setDevicePixelRatio(2.0)
    _PIXMAP_CACHE[key] = px
    return px


def lucide_icon(name: str, color: str = '#94A3B8', size: int = 15, selected_color: Optional[str] = None) -> QIcon:
    if selected_color is None:
        key = (name, color, size)
        cached = _ICON_CACHE.get(key)
        if cached is not None:
            return cached
        ico = QIcon(lucide_pixmap(name, color, size))
        _ICON_CACHE[key] = ico
        return ico
    ico = QIcon()
    ico.addPixmap(lucide_pixmap(name, color, size), QIcon.Mode.Normal, QIcon.State.Off)
    ico.addPixmap(lucide_pixmap(name, selected_color, size), QIcon.Mode.Selected, QIcon.State.Off)
    ico.addPixmap(lucide_pixmap(name, selected_color, size), QIcon.Mode.Selected, QIcon.State.On)
    return ico


def brand_badge_pixmap(size: int = 28) -> QPixmap:
    """Crisp branded rounded-square vector logo for the top header bar."""
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 28 28">'
        '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#6366F1"/><stop offset="100%" stop-color="#4338CA"/>'
        '</linearGradient></defs>'
        '<rect x="1" y="1" width="26" height="26" rx="7" fill="url(#g)"/>'
        '<polygon points="12.2 8.5 8.5 11.5 6 11.5 6 16.5 8.5 16.5 12.2 19.5 12.2 8.5" '
        'fill="#FFFFFF" stroke="#FFFFFF" stroke-width="1" stroke-linejoin="round"/>'
        '<path d="M15.8 11a4.2 4.2 0 0 1 0 6" stroke="#E0E7FF" stroke-width="2" fill="none" stroke-linecap="round"/>'
        '<path d="M18.8 8.4a7.6 7.6 0 0 1 0 11.2" stroke="#C7D2FE" stroke-width="2" fill="none" stroke-linecap="round"/>'
        '</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode('utf-8')))
    px = QPixmap(size * 2, size * 2)
    px.fill(QColor(0, 0, 0, 0))
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, size * 2, size * 2))
    painter.end()
    px.setDevicePixelRatio(2.0)
    return px


def color_swatch_icon(hex_color: str, border_hex: str = '#64748B', size: int = 14) -> QIcon:
    px = QPixmap(size * 2, size * 2)
    px.fill(QColor(0, 0, 0, 0))
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    col = QColor(hex_color)
    if not col.isValid():
        col = QColor('#FFFFFF')
    p.setBrush(col)
    p.setPen(QPen(QColor(border_hex), 2.0))
    p.drawRoundedRect(QRectF(2, 2, size * 2 - 4, size * 2 - 4), 6, 6)
    p.end()
    px.setDevicePixelRatio(2.0)
    return QIcon(px)


def _ensure_qss_svg_asset(filename: str, svg_content: str) -> str:
    """Write a tiny SVG asset into the per-user runtime dir for crisp Qt6 QSS indicators."""
    try:
        rdir = get_runtime_dir()
        os.makedirs(rdir, exist_ok=True)
        path = os.path.join(rdir, filename)
        if not os.path.isfile(path):
            with open(path, 'w', encoding='utf-8') as f:
                f.write(svg_content)
        return path.replace('\\', '/')
    except OSError:
        return ''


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
                        _sid, sname = parts[0].strip(), parts[1].strip()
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
                    {'id': 'en-US-ChristopherNeural', 'name': 'Christopher (US · Male)'},
                    {'id': 'en-US-BrianMultilingualNeural', 'name': 'Brian Multilingual (US · Male)'},
                    {'id': 'en-US-EmmaMultilingualNeural', 'name': 'Emma Multilingual (US · Female)'},
                    {'id': 'en-US-AriaNeural', 'name': 'Aria (US · Female)'},
                ],
                'german': [
                    {'id': 'de-DE-ConradNeural', 'name': 'Conrad (DE · Male)'},
                    {'id': 'de-DE-KatjaNeural', 'name': 'Katja (DE · Female)'},
                ],
                'arabic': [
                    {'id': 'ar-SA-HamedNeural', 'name': 'Hamed (Saudi · Male)'},
                    {'id': 'ar-SA-ZariyahNeural', 'name': 'Zariyah (Saudi · Female)'},
                ],
            }
        }


# ── Custom Pill Switch (for Lumina-style Header Advanced Toggle) ──────────────

class PillSwitch(QCheckBox):
    """Compact 38x22 Lumina-style toggle switch (subclass of QCheckBox)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._theme = 'dark'
        self.setFixedSize(38, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_theme(self, theme: str):
        self._theme = theme or 'dark'
        self.update()

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        checked = self.isChecked()
        if checked:
            p.setBrush(QColor('#4F46E5'))
            p.setPen(QPen(QColor('#6366F1'), 1.0))
        elif self._theme == 'light':
            p.setBrush(QColor('#CBD5E1'))
            p.setPen(QPen(QColor('#94A3B8'), 1.0))
        else:
            p.setBrush(QColor('#334155'))
            p.setPen(QPen(QColor('#475569'), 1.0))
        p.drawRoundedRect(r, r.height() / 2.0, r.height() / 2.0)

        knob_d = r.height() - 4.0
        knob_x = (r.right() - knob_d - 2.0) if checked else (r.left() + 2.0)
        p.setBrush(QColor('#FFFFFF'))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(knob_x, r.top() + 2.0, knob_d, knob_d))
        p.end()


# ── Live Graphical Preview Widgets ────────────────────────────────────────────

class CadenceVisualPreview(QWidget):
    """Compact 72px live pause rhythm timeline showing sentence, question, and paragraph breaths."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pacing: str = 'natural'
        self.speed: float = 1.0
        self.setFixedHeight(72)

    def update_preview(self, pacing: str, speed: float):
        self.pacing = pacing or 'natural'
        self.speed = max(0.5, min(2.5, float(speed or 1.0)))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        p.setBrush(QColor('#0F1522'))
        p.setPen(QPen(QColor('#263248'), 1.0))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), 8, 8)

        p_sent = compute_natural_pause_ms('Sentence.', is_paragraph_end=False, pacing=self.pacing, speed=self.speed)
        p_q = compute_natural_pause_ms('Question?', is_paragraph_end=False, pacing=self.pacing, speed=self.speed)
        p_para = compute_natural_pause_ms('Paragraph.', is_paragraph_end=True, pacing=self.pacing, speed=self.speed)

        p.setPen(QColor('#94A3B8'))
        p.setFont(QFont('Sans', 8, QFont.Weight.DemiBold))
        p.drawText(12, 17, f'LIVE RHYTHM  ·  {self.pacing.title()} Pacing  ·  {self.speed:g}x Speed')

        items = [
            ('speech', 'Sentence.', 1.0),
            ('pause', f'{p_sent}ms', max(0.32, p_sent / 420.0)),
            ('speech', 'Question?', 1.0),
            ('pause', f'{p_q}ms', max(0.35, p_q / 420.0)),
            ('speech', 'Paragraph', 1.05),
            ('pause', f'{p_para}ms', max(0.42, p_para / 420.0)),
            ('speech', 'Next…', 0.72),
        ]
        total_units = sum(it[2] for it in items)
        x = 12.0
        usable_w = max(120.0, w - 24.0)
        bar_y = 25.0
        bar_h = 24.0
        for kind, label, units in items:
            seg_w = (units / total_units) * usable_w
            rect = QRectF(x, bar_y, max(14.0, seg_w - 3.0), bar_h)
            if kind == 'speech':
                p.setBrush(QColor('#4F46E5'))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(rect, 5, 5)
                p.setPen(QColor('#FFFFFF'))
                p.setFont(QFont('Sans', 8, QFont.Weight.DemiBold))
                p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
            else:
                p.setBrush(QColor(16, 185, 129, 38))
                p.setPen(QPen(QColor(16, 185, 129, 145), 1.0, Qt.PenStyle.DashLine))
                p.drawRoundedRect(rect, 4, 4)
                p.setPen(QColor('#6EE7B7'))
                p.setFont(QFont('Sans', 7, QFont.Weight.DemiBold))
                p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
            x += seg_w

        p.setPen(QColor('#64748B'))
        p.setFont(QFont('Sans', 7))
        p.drawText(12, h - 7, 'Indigo = spoken speech   ·   Emerald = natural breathing pauses')
        p.end()


class SubtitleLivePreview(QWidget):
    """Compact 140px cinema preview showing true wide rounded-pill karaoke captions."""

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
        self.setFixedHeight(140)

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

        p.setBrush(QColor('#0D1320'))
        p.setPen(QPen(QColor('#263248'), 1.0))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), 10, 10)

        # Subtle mock document window behind captions
        p.setBrush(QColor('#151E30'))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(14, 14, w - 28, h - 28), 6, 6)
        p.setBrush(QColor('#202C42'))
        for row in range(3):
            lw = (w - 80) * (0.90 if row % 2 == 0 else 0.68)
            p.drawRoundedRect(QRectF(26, 28 + row * 18, lw, 7), 3, 3)

        p.setPen(QColor('#64748B'))
        p.setFont(QFont('Sans', 7, QFont.Weight.DemiBold))
        mode_tag = 'CLICK-THROUGH LOCKED' if self.click_through else 'INTERACTIVE (DRAG / RESIZE)'
        p.drawText(QRectF(14, 6, w - 28, 15), Qt.AlignmentFlag.AlignRight, f'LIVE PREVIEW  ·  {mode_tag}')

        # Wide rounded-pill subtitle bar
        pill_w = max(170.0, (w - 28.0) * (self.width_pct / 100.0))
        scaled_pt = max(8, min(17, int(round(self.font_pt * 0.66))))
        pill_h = max(32.0, min(46.0, scaled_pt * 2.35))

        if 'left' in self.pos_mode:
            px = 16.0
        elif 'right' in self.pos_mode:
            px = w - pill_w - 16.0
        else:
            px = (w - pill_w) / 2.0

        py = 24.0 if 'top' in self.pos_mode else (h - pill_h - 14.0)

        bg_col = QColor(self.bg_hex)
        if not bg_col.isValid():
            bg_col = QColor('#0A0C10')
        bg_col.setAlpha(int(round(self.opacity * 255)))
        p.setBrush(bg_col)
        p.setPen(QPen(QColor('#6366F1'), 1.2, Qt.PenStyle.DashLine if not self.click_through else Qt.PenStyle.SolidLine))
        p.drawRoundedRect(QRectF(px, py, pill_w, pill_h), pill_h / 2.2, pill_h / 2.2)

        txt_col = QColor(self.text_hex)
        if not txt_col.isValid():
            txt_col = QColor('#FFFFFF')
        words = ['Speak', 'aloud', 'with', 'natural', 'captions.']
        fit_pt = scaled_pt
        while fit_pt > 8:
            font = QFont('Sans', fit_pt, QFont.Weight.DemiBold)
            p.setFont(font)
            fm = p.fontMetrics()
            space_w = fm.horizontalAdvance(' ')
            total_txt_w = sum(fm.horizontalAdvance(wd) for wd in words) + space_w * (len(words) - 1) + (12 if self.karaoke else 0)
            if total_txt_w <= pill_w - 22.0:
                break
            fit_pt -= 1
        font = QFont('Sans', fit_pt, QFont.Weight.DemiBold)
        p.setFont(font)
        fm = p.fontMetrics()
        space_w = fm.horizontalAdvance(' ')
        total_txt_w = sum(fm.horizontalAdvance(wd) for wd in words) + space_w * (len(words) - 1) + (12 if self.karaoke else 0)
        cx = px + max(12.0, (pill_w - total_txt_w) / 2.0)
        cy = py + (pill_h + fm.ascent() - fm.descent()) / 2.0

        for idx, wd in enumerate(words):
            wd_w = fm.horizontalAdvance(wd)
            if cx + wd_w > px + pill_w - 12:
                break
            if self.karaoke and idx == 3:
                hi = QRectF(cx - 5, py + (pill_h - fm.height()) / 2.0 - 1, wd_w + 10, fm.height() + 2)
                p.setBrush(QColor('#4F46E5'))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(hi, 6, 6)
                p.setPen(QColor('#FFFFFF'))
                p.drawText(QPointF(cx, cy), wd)
                cx += wd_w + space_w + 6
            else:
                c = QColor(txt_col)
                if self.karaoke and idx < 3:
                    c.setAlpha(140)
                p.setPen(c)
                p.drawText(QPointF(cx, cy), wd)
                cx += wd_w + space_w
        p.end()


class HudModeVisualPreview(QWidget):
    """Compact 136px desktop preview showing Standard / Ghost / Edge-Peek / Idle Corner Orb live."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.workflow_mode = 'standard'
        self.orb_corner = 'bottom_left'
        self.active_opacity = 1.0
        self.idle_opacity = 0.15
        self.show_labels = False
        self.setFixedHeight(136)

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
        p.setPen(QPen(QColor('#263248'), 1.0))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), 10, 10)

        p.setBrush(QColor('#1C2638'))
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(4):
            p.drawRoundedRect(QRectF(20, 22 + i * 19, max(80, w - 120 - (i % 2) * 35), 6), 3, 3)

        mode_names = {
            'standard': 'STANDARD BAR — Solid while playing',
            'unobtrusive': 'GHOST MODE — Dimmed so text shows through',
            'edge_peek': 'EDGE-PEEK — Tucks into a 14px screen-edge tab',
            'idle_orb': f'IDLE ORB — Shrinks to {self.orb_corner.replace("_", "-")} corner',
        }
        p.setPen(QColor('#94A3B8'))
        p.setFont(QFont('Sans', 7, QFont.Weight.DemiBold))
        p.drawText(QRectF(12, 6, w - 24, 15), Qt.AlignmentFlag.AlignRight, mode_names.get(self.workflow_mode, ''))

        if self.workflow_mode == 'edge_peek':
            tab = QRectF(w - 16, (h - 52) / 2.0, 12, 52)
            p.setBrush(QColor(22, 24, 30, 235))
            p.setPen(QPen(QColor('#818CF8'), 1.3))
            p.drawRoundedRect(tab, 6, 6)
            p.setBrush(QColor('#10B981'))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(w - 12.5, (h - 52) / 2.0 + 16, 5, 26), 2.5, 2.5)
        elif self.workflow_mode == 'idle_orb':
            r = 15.0
            ox = 16.0 if 'left' in self.orb_corner else (w - 16.0 - r * 2)
            oy = 22.0 if 'top' in self.orb_corner else (h - 14.0 - r * 2)
            p.setBrush(QColor(79, 70, 229, 225))
            p.setPen(QPen(QColor('#A5B4FC'), 1.5))
            p.drawEllipse(QRectF(ox, oy, r * 2, r * 2))
            vol_px = lucide_pixmap('volume-2', '#FFFFFF', 14)
            p.drawPixmap(int(ox + r - 7), int(oy + r - 7), vol_px)
            self._draw_mini_bar(p, (w - 180) / 2.0, (h - 44) / 2.0, 180, 44, 0.88)
        else:
            op = 0.35 if self.workflow_mode == 'unobtrusive' else self.active_opacity
            bw = 236.0 if self.show_labels else 186.0
            bh = 54.0 if self.show_labels else 44.0
            self._draw_mini_bar(p, (w - bw) / 2.0, h - bh - 14.0, bw, bh, op)
        p.end()

    def _draw_mini_bar(self, p: QPainter, x: float, y: float, bw: float, bh: float, opacity: float):
        bg = QColor('#181B22')
        bg.setAlpha(int(round(opacity * 245)))
        p.setBrush(bg)
        bd = QColor('#4F46E5')
        bd.setAlpha(int(round(opacity * 210)))
        p.setPen(QPen(bd, 1.2))
        p.drawRoundedRect(QRectF(x, y, bw, bh), 10, 10)

        p.setBrush(QColor(148, 163, 184, int(opacity * 90)))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(x + 12, y + 9, bw - 24, 4), 2, 2)
        p.setBrush(QColor(99, 102, 241, int(opacity * 255)))
        p.drawRoundedRect(QRectF(x + 12, y + 9, (bw - 24) * 0.58, 4), 2, 2)

        mid_x = x + bw / 2.0
        p.setBrush(QColor(79, 70, 229, int(opacity * 255)))
        p.drawEllipse(QRectF(mid_x - 10, y + 18, 20, 20))
        p.setOpacity(opacity)
        play_px = lucide_pixmap('play', '#FFFFFF', 10)
        p.drawPixmap(int(mid_x - 4.5), int(y + 23), play_px)
        p.setOpacity(1.0)

        if self.show_labels:
            p.setPen(QColor(203, 213, 225, int(opacity * 220)))
            p.setFont(QFont('Sans', 7))
            p.drawText(QRectF(x + 8, y + bh - 14, bw - 16, 12), Qt.AlignmentFlag.AlignCenter, 'Transcript · Subtitles · Playlist · OCR · Save')


# ── Reusable Lumina-Style Settings Card ───────────────────────────────────────

class SettingsCard(QFrame):
    """Clean rounded card with Lumina-style 2-column rows and search metadata."""

    def __init__(
        self,
        title: str,
        subtitle: str = '',
        keywords: Optional[List[str]] = None,
        section_idx: int = 0,
        is_advanced: bool = False,
    ):
        super().__init__()
        self.setObjectName('settingsCard')
        self.card_title = title
        self.card_subtitle = subtitle
        self.section_idx = section_idx
        self.is_advanced = is_advanced
        self._row_count = 0
        self.search_blob = ' '.join([title, subtitle] + (keywords or [])).lower()

        self.card_layout = QVBoxLayout(self)
        self.card_layout.setContentsMargins(16, 14, 16, 14)
        self.card_layout.setSpacing(10)

        hdr_row = QHBoxLayout()
        hdr_row.setContentsMargins(0, 0, 0, 0)
        hdr_row.setSpacing(8)
        hdr = QLabel(title)
        hdr.setObjectName('cardTitle')
        hdr_row.addWidget(hdr)
        if is_advanced:
            badge = QLabel('ADVANCED')
            badge.setObjectName('advBadge')
            hdr_row.addWidget(badge)
        hdr_row.addStretch(1)
        self.card_layout.addLayout(hdr_row)

        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName('cardSubtitle')
            sub.setWordWrap(True)
            self.card_layout.addWidget(sub)

    def add_row(self, title: str, description: str, control: QWidget) -> None:
        """Add a neat Lumina-style 2-column row: bold label + dim description | compact control."""
        if self._row_count > 0:
            sep = QFrame()
            sep.setObjectName('rowDivider')
            sep.setFixedHeight(1)
            self.card_layout.addWidget(sep)
        self._row_count += 1
        self.search_blob += f' {title.lower()} {description.lower()}'

        row = QHBoxLayout()
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(16)

        lbl_col = QVBoxLayout()
        lbl_col.setContentsMargins(0, 0, 0, 0)
        lbl_col.setSpacing(2)
        t_lbl = QLabel(title)
        t_lbl.setObjectName('rowTitle')
        t_lbl.setWordWrap(True)
        lbl_col.addWidget(t_lbl)
        if description:
            d_lbl = QLabel(description)
            d_lbl.setObjectName('rowDesc')
            d_lbl.setWordWrap(True)
            lbl_col.addWidget(d_lbl)
        row.addLayout(lbl_col, 1)

        row.addWidget(control, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.card_layout.addLayout(row)


# ── Main Lumina-Grade Settings Studio Window ──────────────────────────────────

class NoWheelEventFilter(QObject):
    """Prevent mouse-wheel scrolling from accidentally mutating sliders, spinboxes, or dropdowns."""

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Wheel:
            event.ignore()
            return True
        return super().eventFilter(obj, event)


class TTSSettingsWindow(QWidget):
    """Lumina-grade visual Settings Studio with Basic/Advanced disclosure and instant search."""

    SAMPLE_FILTER_TEXT = (
        "## Neural Speech Demo\n"
        "Modern local voices sound remarkably clear [1, 2] (Smith et al., 2024).\n"
        "Check https://example.com/docs for details.\n"
        "Figure 1: Latency comparison across CPU models.\n"
        "```python\nprint('Hello world')\n```\n"
        "Resolution: 1920 x 1080 -> smooth playback."
    )

    NAV_SPECS: Tuple[Tuple[str, str, str, str], ...] = (
        ('mic', 'Voices & Pace', 'Voices & Pace', 'Choose your speech engine, voices, speed, and natural pause rhythm.'),
        ('subtitles', 'Subtitles', 'Subtitles', 'Customize movie-style captions with a live preview and on-screen positioning.'),
        ('sliders', 'Floating Player', 'Floating Player', 'Control how the floating player appears and stays out of your way.'),
        ('book-open', 'Reading & Filters', 'Reading & Filters', 'Control how text is cleaned before reading and test filters live.'),
        ('volume-2', 'Audio & System', 'Audio & System', 'Output device, voice clarity, background ducking, and battery saver.'),
    )

    def __init__(self):
        super().__init__()
        self.setWindowTitle('Settings Studio')
        self.setMinimumSize(860, 620)
        self.resize(900, 650)
        self.catalog = load_shared_catalog()
        self.cards: List[SettingsCard] = []
        self._adv_groups: Dict[int, Tuple[QWidget, List[SettingsCard]]] = {}
        self._adv_toggles: Dict[int, QPushButton] = {}
        self._adv_sections: Dict[int, QWidget] = {}
        self._advanced_mode: bool = False
        self._audio_devices: List[Dict[str, Any]] = []
        self._sub_text_color = '#FFFFFF'
        self._sub_bg_color = '#0A0C10'
        self._search_icon_action = None
        self._icon_buttons: List[Tuple[QPushButton, str, int, bool]] = []
        self._loading_values: bool = False
        self._is_dirty: bool = False
        self._saved_snapshot: Tuple[Dict[str, str], Dict[str, str]] = ({}, {})
        self._no_wheel_filter = NoWheelEventFilter(self)

        self._init_compat_button_flags()
        self._build_ui()
        self._install_no_wheel_guards()
        self._connect_dirty_signals()
        self._apply_stylesheet()
        self._load_values()
        self._sync_advanced_visibility()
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

    # ── UI Construction ───────────────────────────────────────────────────────

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Top Header Bar (52px Lumina-style) ────────────────────────────────
        header = QFrame()
        header.setObjectName('headerBar')
        header.setFixedHeight(52)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 0, 16, 0)
        hl.setSpacing(10)

        logo_lbl = QLabel()
        logo_lbl.setPixmap(brand_badge_pixmap(28))
        logo_lbl.setFixedSize(28, 28)
        hl.addWidget(logo_lbl)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(0)
        brand = QLabel('Speak a Loud')
        brand.setObjectName('brandTitle')
        brand_sub = QLabel('Simple, natural text-to-speech')
        brand_sub.setObjectName('brandSub')
        title_col.addWidget(brand)
        title_col.addWidget(brand_sub)
        hl.addLayout(title_col)

        hl.addStretch(1)

        self.btn_discard = QPushButton('Discard')
        self.btn_discard.setObjectName('secondaryBtn')
        self.btn_discard.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_discard.setToolTip('Discard unsaved changes and restore saved settings')
        self.btn_discard.clicked.connect(self._discard_changes)
        self.btn_discard.setVisible(False)
        hl.addWidget(self.btn_discard)

        self.btn_apply = QPushButton('Save && Apply')
        self.btn_apply.setObjectName('primaryBtn')
        self.btn_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply.setToolTip('Save changes and apply them live immediately')
        self.btn_apply.clicked.connect(self._save_all)
        self._register_icon_btn(self.btn_apply, 'check', 14, on_primary=True)
        self.btn_apply.setVisible(False)
        hl.addWidget(self.btn_apply)

        root.addWidget(header)

        # ── Main Body: Left Sidebar + Right Page Stack ────────────────────────
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName('sidebar')
        sidebar.setFixedWidth(206)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(12, 14, 12, 12)
        sb_layout.setSpacing(10)

        self.search_input = QLineEdit()
        self.search_input.setObjectName('searchBox')
        self.search_input.setPlaceholderText('Search settings…')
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
        self.nav_list.setUniformItemSizes(True)
        self.nav_list.setIconSize(QSize(15, 15))
        self.nav_list.setSpacing(2)
        self.nav_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_list.setCursor(Qt.CursorShape.PointingHandCursor)

        for _ico_name, nav_label, _ptitle, _pdesc in self.NAV_SPECS:
            it = QListWidgetItem(nav_label)
            it.setSizeHint(QSize(180, 36))
            self.nav_list.addItem(it)

        self.nav_list.setFixedHeight(len(self.NAV_SPECS) * 42 + 8)
        self.nav_list.setCurrentRow(0)
        self.nav_list.currentRowChanged.connect(self._on_nav_changed)
        sb_layout.addWidget(self.nav_list)

        sb_layout.addStretch(1)

        tip_box = QLabel('Expand Advanced Settings on any page for power-user controls, or search above to jump straight to any setting.')
        tip_box.setObjectName('sidebarTip')
        tip_box.setWordWrap(True)
        sb_layout.addWidget(tip_box)

        body.addWidget(sidebar)

        # ── Right Content Stack (5 Clean Scrollable Pages) ────────────────────
        self.pages = QStackedWidget()
        self.pages.setObjectName('contentStack')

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
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

            page_w = QWidget()
            page_w.setObjectName('pageWidget')
            pl = QVBoxLayout(page_w)
            pl.setContentsMargins(22, 18, 22, 22)
            pl.setSpacing(14)

            p_title = QLabel(self.NAV_SPECS[idx][2])
            p_title.setObjectName('pageTitle')
            pl.addWidget(p_title)

            p_desc = QLabel(self.NAV_SPECS[idx][3])
            p_desc.setObjectName('pageDesc')
            p_desc.setWordWrap(True)
            pl.addWidget(p_desc)

            builder(pl, idx)
            pl.addStretch(1)

            scroll.setWidget(page_w)
            self.pages.addWidget(scroll)

        body.addWidget(self.pages, 1)
        root.addLayout(body, 1)

        # ── Clean Footer Bar (Lumina-style: Reset | Live Feedback | Close) ────
        footer = QFrame()
        footer.setObjectName('footerBar')
        footer.setFixedHeight(48)
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(16, 0, 16, 0)
        fl.setSpacing(12)

        btn_reset = QPushButton('Reset Defaults')
        btn_reset.setObjectName('secondaryBtn')
        btn_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_reset.clicked.connect(self._reset_defaults)
        self._register_icon_btn(btn_reset, 'rotate-ccw', 13)
        fl.addWidget(btn_reset)

        self.status_lbl = QLabel('Ready — click Apply & Reload to apply changes live.')
        self.status_lbl.setObjectName('footerStatus')
        self.status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        fl.addWidget(self.status_lbl, 1)

        btn_close = QPushButton('Close')
        btn_close.setObjectName('secondaryBtn')
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(self.close)
        fl.addWidget(btn_close)

        root.addWidget(footer)

    # ── Helpers for Clean Controls & Cards ────────────────────────────────────

    def _register_icon_btn(self, btn: QPushButton, icon_name: str, size: int = 14, on_primary: bool = False):
        self._icon_buttons.append((btn, icon_name, size, on_primary))
        btn.setIconSize(QSize(size, size))

    def _add_card(
        self,
        layout: QVBoxLayout,
        title: str,
        subtitle: str,
        keywords: List[str],
        section_idx: int,
    ) -> SettingsCard:
        card = SettingsCard(title, subtitle, keywords, section_idx=section_idx, is_advanced=False)
        self.cards.append(card)
        layout.addWidget(card)
        return card

    def _add_advanced_cards(
        self,
        page_layout: QVBoxLayout,
        section_idx: int,
        specs: List[Tuple[str, str, List[str]]],
    ) -> List[SettingsCard]:
        """Always render an inline collapsible Advanced Settings section (collapsed by default) on each page."""
        section = QWidget()
        section.setObjectName('advSection')
        sl = QVBoxLayout(section)
        sl.setContentsMargins(0, 4, 0, 0)
        sl.setSpacing(8)

        toggle_btn = QPushButton('▸  Advanced Settings')
        toggle_btn.setObjectName('advToggleBtn')
        toggle_btn.setCheckable(True)
        toggle_btn.setChecked(False)
        toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        sl.addWidget(toggle_btn)

        wrapper = QWidget()
        wrapper.setObjectName('advGroup')
        wrapper.setVisible(False)
        wl = QVBoxLayout(wrapper)
        wl.setContentsMargins(0, 2, 0, 0)
        wl.setSpacing(12)

        adv_cards: List[SettingsCard] = []
        for title, subtitle, keywords in specs:
            card = SettingsCard(title, subtitle, keywords, section_idx=section_idx, is_advanced=True)
            self.cards.append(card)
            adv_cards.append(card)
            wl.addWidget(card)

        def _on_toggle(checked: bool, btn: QPushButton = toggle_btn, box: QWidget = wrapper):
            btn.setText('▾  Advanced Settings' if checked else '▸  Advanced Settings')
            box.setVisible(bool(checked))

        toggle_btn.toggled.connect(_on_toggle)
        sl.addWidget(wrapper)
        page_layout.addWidget(section)
        self._adv_groups[section_idx] = (wrapper, adv_cards)
        self._adv_toggles[section_idx] = toggle_btn
        self._adv_sections[section_idx] = section
        return adv_cards

    def _make_combo(self, min_w: int = 215, max_w: int = 250) -> QComboBox:
        cb = QComboBox()
        cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        cb.setMinimumContentsLength(14)
        cb.setMinimumWidth(min_w)
        cb.setMaximumWidth(max_w)
        return cb

    def _make_slider_control(self, slider: QSlider, value_lbl: QLabel, total_w: int = 220) -> QWidget:
        box = QWidget()
        box.setObjectName('controlGroup')
        box.setFixedWidth(total_w)
        hl = QHBoxLayout(box)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(10)
        value_lbl.setFixedWidth(48)
        value_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        value_lbl.setObjectName('sliderValue')
        hl.addWidget(slider, 1)
        hl.addWidget(value_lbl, 0)
        return box

    def _make_voice_control(self, cb: QComboBox, sample: str) -> QWidget:
        box = QWidget()
        box.setObjectName('controlGroup')
        hl = QHBoxLayout(box)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(8)
        cb.setMinimumWidth(195)
        cb.setMaximumWidth(220)
        btn_t = QPushButton('Test')
        btn_t.setObjectName('secondaryBtn')
        btn_t.setFixedWidth(68)
        btn_t.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_t.clicked.connect(lambda _, c=cb, s=sample: self._test_voice(c.currentData(), s))
        self._register_icon_btn(btn_t, 'play', 12)
        hl.addWidget(cb)
        hl.addWidget(btn_t)
        return box

    # ── Page 0: Voices & Pace ─────────────────────────────────────────────────

    def _build_voices_page(self, layout: QVBoxLayout, sec_idx: int):
        c_voices = self._add_card(
            layout,
            'Engine & Language Voices',
            'Speak a Loud auto-detects English, German, and Arabic. Click Test to audition any voice.',
            ['engine', 'edge', 'supertonic', 'kokoro', 'piper', 'offline', 'online', 'voice', 'english', 'german', 'arabic', 'test', 'audition'],
            sec_idx,
        )

        self.cb_en_engine = self._make_combo(235, 260)
        self.cb_en_engine.addItem('Auto (Online + Offline)', 'auto')
        self.cb_en_engine.addItem('Edge TTS (Online Neural)', 'edge')
        self.cb_en_engine.addItem('Supertonic 3 (Offline CPU)', 'supertonic')
        self.cb_en_engine.addItem('Kokoro-82M (Offline EN)', 'kokoro')
        self.cb_en_engine.addItem('Piper (Battery Saver)', 'piper')
        c_voices.add_row(
            'Speech Engine',
            'Auto uses crisp Microsoft Edge online and falls back offline automatically.',
            self.cb_en_engine,
        )

        def _populate_voices(cb: QComboBox, items: List[dict]):
            for v in items:
                label = v.get('name') or v.get('label') or v['id']
                cb.addItem(label, v['id'])

        self.cb_en_voice = self._make_combo(195, 220)
        _populate_voices(self.cb_en_voice, self.catalog.get('voices', {}).get('english', []))
        self.cb_de_voice = self._make_combo(195, 220)
        _populate_voices(self.cb_de_voice, self.catalog.get('voices', {}).get('german', []))
        self.cb_ar_voice = self._make_combo(195, 220)
        _populate_voices(self.cb_ar_voice, self.catalog.get('voices', {}).get('arabic', []))

        c_voices.add_row(
            'English Voice',
            'Default voice for English documents and web pages.',
            self._make_voice_control(self.cb_en_voice, 'Hello! This is a quick voice preview with natural sentence flow.'),
        )
        c_voices.add_row(
            'German Voice',
            'Automatically used when reading German passages.',
            self._make_voice_control(self.cb_de_voice, 'Hallo! Dies ist eine kurze Hörprobe mit natürlicher Betonung.'),
        )
        c_voices.add_row(
            'Arabic Voice',
            'Automatically used when reading Arabic passages.',
            self._make_voice_control(self.cb_ar_voice, 'مرحباً! هذه تجربة سريعة للصوت بنبرة طبيعية وواضحة.'),
        )

        c_pace = self._add_card(
            layout,
            'Speed & Pause Rhythm',
            'Adjust speaking pace and how long voices pause at sentences and paragraphs.',
            ['speed', 'pace', 'pause', 'pacing', 'rhythm', 'cadence', 'breath', 'paragraph', 'question'],
            sec_idx,
        )
        self.cadence_preview = CadenceVisualPreview()
        c_pace.card_layout.addWidget(self.cadence_preview)

        self.sl_speed = QSlider(Qt.Orientation.Horizontal)
        self.sl_speed.setRange(50, 250)
        self.sl_speed.setValue(100)
        self.lbl_speed = QLabel('1.00x')
        self.sl_speed.valueChanged.connect(lambda v: (self.lbl_speed.setText(f'{v / 100.0:.2f}x'), self._update_cadence_preview()))
        c_pace.add_row(
            'Playback Speed',
            'Overall reading pace from 0.50x to 2.50x.',
            self._make_slider_control(self.sl_speed, self.lbl_speed),
        )

        self.cb_pause_pacing = self._make_combo(235, 260)
        self.cb_pause_pacing.addItem('Tight (65% · Snappy)', 'tight')
        self.cb_pause_pacing.addItem('Natural (Recommended)', 'natural')
        self.cb_pause_pacing.addItem('Relaxed (135% · Calm)', 'relaxed')
        self.cb_pause_pacing.currentIndexChanged.connect(self._update_cadence_preview)
        c_pace.add_row(
            'Pause Pacing',
            'Breathing duration at periods, questions, and paragraph breaks.',
            self.cb_pause_pacing,
        )

        # Advanced Card (hidden until Advanced toggled ON or matched by search)
        (c_adv,) = self._add_advanced_cards(
            layout,
            sec_idx,
            [(
                'Voice Fine-Tuning & Overrides',
                'Power-user options for Kokoro offline voice, custom Edge voice ID, base synthesis rate, and pitch warmth.',
                ['custom', 'voice id', 'kokoro', 'base rate', 'rate', 'pitch', 'compensation', 'chipmunk', 'advanced'],
            )],
        )

        self.cb_kokoro_voice = self._make_combo(225, 260)
        for kv, kl in (
            ('af_heart', 'Heart (US · Female · Warm)'),
            ('af_bella', 'Bella (US · Female · Clear)'),
            ('af_sarah', 'Sarah (US · Female · Smooth)'),
            ('am_adam', 'Adam (US · Male · Deep)'),
            ('am_michael', 'Michael (US · Male · Natural)'),
            ('bf_emma', 'Emma (UK · Female)'),
            ('bm_george', 'George (UK · Male)'),
        ):
            self.cb_kokoro_voice.addItem(kl, kv)
        c_adv.add_row('Kokoro Offline Voice', 'Voice preset used when the Kokoro-82M offline engine is active.', self.cb_kokoro_voice)

        self.ed_custom_voice = QLineEdit()
        self.ed_custom_voice.setPlaceholderText('e.g. en-GB-RyanNeural')
        self.ed_custom_voice.setFixedWidth(225)
        c_adv.add_row('Custom Voice ID', 'Optional manual Edge TTS voice override.', self.ed_custom_voice)

        self.sl_en_rate = QSlider(Qt.Orientation.Horizontal)
        self.sl_en_rate.setRange(-50, 100)
        self.sl_en_rate.setValue(0)
        self.lbl_en_rate = QLabel('+0%')
        self.sl_en_rate.valueChanged.connect(lambda v: self.lbl_en_rate.setText(f'{v:+d}%'))
        c_adv.add_row(
            'Voice Base Rate (EN)',
            'Server-side synthesis speed adjustment (-50% to +100%).',
            self._make_slider_control(self.sl_en_rate, self.lbl_en_rate),
        )

        self.chk_speed_pitch = QCheckBox()
        self.chk_speed_pitch.setAccessibleName('Pitch Compensation')
        c_adv.add_row(
            'Pitch Compensation',
            'Keep voices warm and prevent shrillness above 1.5x speed.',
            self.chk_speed_pitch,
        )

        # Speed lock toggle
        self.chk_speed_lock = QCheckBox()
        self.chk_speed_lock.setAccessibleName('Speed Lock')
        self.chk_speed_lock.setText('Speed Lock (override per-language rates)')
        self.chk_speed_lock.setToolTip('When enabled, locks playback speed at the currently selected rate, ignoring per-language speed overrides')
        c_adv.add_row(
            'Speed Lock',
            'Prevents playback speed from compounding across languages; disables per-language rate adjustments.',
            self.chk_speed_lock,
        )

    # ── Page 1: Subtitles (CC) ────────────────────────────────────────────────

    def _build_subtitles_page(self, layout: QVBoxLayout, sec_idx: int):
        c_prev = self._add_card(
            layout,
            'Live Cinema Preview',
            'See how your rounded-pill captions look in real time, or drag and resize them directly on your desktop.',
            ['subtitle', 'subtitles', 'cc', 'caption', 'movie', 'preview', 'position', 'move', 'resize'],
            sec_idx,
        )
        self.sub_preview = SubtitleLivePreview()
        c_prev.card_layout.addWidget(self.sub_preview)

        # Dedicated uncluttered action row (never crammed with checkboxes)
        act_row = QHBoxLayout()
        act_row.setContentsMargins(0, 2, 0, 2)
        act_row.setSpacing(10)
        btn_live_pos = QPushButton('Move && Resize Live on Screen')
        btn_live_pos.setObjectName('primaryBtn')
        btn_live_pos.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_live_pos.clicked.connect(self._launch_live_subtitle_positioner)
        self._register_icon_btn(btn_live_pos, 'move', 14, on_primary=True)

        btn_reset_sub_pos = QPushButton('Reset Position')
        btn_reset_sub_pos.setObjectName('secondaryBtn')
        btn_reset_sub_pos.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_reset_sub_pos.clicked.connect(self._reset_subtitle_position)
        self._register_icon_btn(btn_reset_sub_pos, 'rotate-ccw', 13)

        act_row.addWidget(btn_live_pos)
        act_row.addWidget(btn_reset_sub_pos)
        act_row.addStretch(1)
        c_prev.card_layout.addLayout(act_row)

        self.chk_subtitles_enabled = QCheckBox()
        self.chk_subtitles_enabled.setAccessibleName('Enable Movie Subtitles (CC)')
        c_prev.add_row(
            'Enable Movie Subtitles (CC)',
            'Show floating cinema captions while text is being read aloud.',
            self.chk_subtitles_enabled,
        )

        self.chk_subtitles_auto_show = QCheckBox()
        self.chk_subtitles_auto_show.setAccessibleName('Auto-show while speaking')
        c_prev.add_row(
            'Auto-Show While Speaking',
            'Appear automatically during playback and hide cleanly when idle.',
            self.chk_subtitles_auto_show,
        )

        c_style = self._add_card(
            layout,
            'Caption Size & Placement',
            'Adjust where captions sit, how wide the bar is, and live word highlighting.',
            ['subtitle', 'font', 'size', 'width', 'opacity', 'karaoke', 'highlight', 'position', 'appearance'],
            sec_idx,
        )

        self.cb_sub_pos = self._make_combo(220, 250)
        for k, lbl in (
            ('bottom_center', 'Bottom Center (Default)'),
            ('top_center', 'Top Center'),
            ('bottom_left', 'Bottom Left'),
            ('bottom_right', 'Bottom Right'),
            ('top_left', 'Top Left'),
            ('top_right', 'Top Right'),
        ):
            self.cb_sub_pos.addItem(lbl, k)
        self.cb_sub_pos.currentIndexChanged.connect(self._update_subtitle_preview)
        c_style.add_row('Screen Position', 'Default screen alignment when not manually dragged.', self.cb_sub_pos)

        self.sl_sub_font = QSlider(Qt.Orientation.Horizontal)
        self.sl_sub_font.setRange(10, 36)
        self.sl_sub_font.setValue(16)
        self.lbl_sub_font = QLabel('16 pt')
        self.sl_sub_font.valueChanged.connect(lambda v: (self.lbl_sub_font.setText(f'{v} pt'), self._update_subtitle_preview()))
        c_style.add_row('Font Size', 'Caption text size in points.', self._make_slider_control(self.sl_sub_font, self.lbl_sub_font))

        self.sl_subtitles_width = QSlider(Qt.Orientation.Horizontal)
        self.sl_subtitles_width.setRange(40, 95)
        self.sl_subtitles_width.setValue(80)
        self.lbl_subtitles_width = QLabel('80%')
        self.sl_subtitles_width.valueChanged.connect(lambda v: (self.lbl_subtitles_width.setText(f'{v}%'), self._update_subtitle_preview()))
        c_style.add_row('Bar Width', 'Percentage of screen width used by the subtitle pill.', self._make_slider_control(self.sl_subtitles_width, self.lbl_subtitles_width))

        self.sl_subtitles_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sl_subtitles_opacity.setRange(10, 100)
        self.sl_subtitles_opacity.setValue(85)
        self.lbl_subtitles_opacity = QLabel('85%')
        self.sl_subtitles_opacity.valueChanged.connect(lambda v: (self.lbl_subtitles_opacity.setText(f'{v}%'), self._update_subtitle_preview()))
        c_style.add_row('Background Opacity', 'Transparency of the dark caption backdrop.', self._make_slider_control(self.sl_subtitles_opacity, self.lbl_subtitles_opacity))

        self.chk_subtitles_karaoke = QCheckBox()
        self.chk_subtitles_karaoke.setAccessibleName('Word-by-Word Karaoke Highlight')
        self.chk_subtitles_karaoke.toggled.connect(self._update_subtitle_preview)
        c_style.add_row(
            'Word-by-Word Karaoke Highlight',
            'Highlight each spoken word live (works online and offline).',
            self.chk_subtitles_karaoke,
        )

        # Advanced Card on Subtitles
        (c_sub_adv,) = self._add_advanced_cards(
            layout,
            sec_idx,
            [(
                'Colors & Click-Through Lock',
                'Customize caption text and backdrop colors, or toggle mouse pass-through.',
                ['color', 'text color', 'background color', 'click-through', 'mouse', 'lock', 'advanced'],
            )],
        )

        col_ctrl = QWidget()
        col_ctrl.setObjectName('controlGroup')
        col_hl = QHBoxLayout(col_ctrl)
        col_hl.setContentsMargins(0, 0, 0, 0)
        col_hl.setSpacing(8)
        self.btn_sub_text_col = QPushButton('Text')
        self.btn_sub_text_col.setObjectName('secondaryBtn')
        self.btn_sub_text_col.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sub_text_col.clicked.connect(lambda: self._pick_color('text'))
        self.btn_sub_bg_col = QPushButton('Backdrop')
        self.btn_sub_bg_col.setObjectName('secondaryBtn')
        self.btn_sub_bg_col.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sub_bg_col.clicked.connect(lambda: self._pick_color('bg'))
        col_hl.addWidget(self.btn_sub_text_col)
        col_hl.addWidget(self.btn_sub_bg_col)
        c_sub_adv.add_row('Custom Colors', 'Pick custom caption text and pill background colors.', col_ctrl)

        self.chk_subtitles_click_through = QCheckBox()
        self.chk_subtitles_click_through.setAccessibleName('Click-Through Mode')
        self.chk_subtitles_click_through.toggled.connect(self._update_subtitle_preview)
        c_sub_adv.add_row(
            'Click-Through Mode',
            'Let mouse clicks pass straight through captions to windows underneath.',
            self.chk_subtitles_click_through,
        )

        # Subtitle persistence mode selector
        self.cmb_subtitles_persistence = QComboBox()
        self.cmb_subtitles_persistence.addItems([
            'once selected',
            'as long as turned on',
            'only for selected text',
        ])
        persistence_val = TTSSettingsStore(CONFIG_DIR).load().get('subtitles_persistence_mode', 'as long as turned on')
        self.cmb_subtitles_persistence.setCurrentText(persistence_val)
        self.cmb_subtitles_persistence.setAccessibleName('Subtitle persistence mode')
        self.cmb_subtitles_persistence.currentTextChanged.connect(self._update_subtitle_preview)

        # Subtitle auto-pruning cap
        self.sb_cache_max_mb = QDoubleSpinBox()
        self.sb_cache_max_mb.setRange(10, 5000)
        self.sb_cache_max_mb.setValue(float(TTSSettingsStore(CONFIG_DIR).load().get('cache_max_mb', '500')))
        self.sb_cache_max_mb.setSingleStep(50)
        self.sb_cache_max_mb.setSuffix(' MB')
        self.sb_cache_max_mb.setAccessibleName('Max audio cache size')
        self.sb_cache_max_mb.valueChanged.connect(self._update_subtitle_preview)

        c_sub_adv.add_row(
            'Subtitle Persistence Mode',
            'Controls how long subtitles remain visible after selection/playback.',
            self.cmb_subtitles_persistence,
        )
        c_sub_adv.add_row(
            'Audio Cache Max Size (MB)',
            'Maximum total size of cached audio segments in ~/.cache/speak-aloud. '
            'Oldest segments are automatically removed when exceeded.',
            self.sb_cache_max_mb,
        )

    # ── Page 2: Floating Player ───────────────────────────────────────────────

    def _build_player_page(self, layout: QVBoxLayout, sec_idx: int):
        c_vis = self._add_card(
            layout,
            'Player Behavior (Live Preview)',
            'Pick how the floating player stays unobtrusive while you read and work.',
            ['hud', 'player', 'floating', 'orb', 'corner', 'edge', 'peek', 'ghost', 'theme', 'replay'],
            sec_idx,
        )
        self.hud_preview = HudModeVisualPreview()
        c_vis.card_layout.addWidget(self.hud_preview)

        self.cb_workflow_mode = self._make_combo(235, 260)
        self.cb_workflow_mode.addItem('Standard Bar', 'standard')
        self.cb_workflow_mode.addItem('Unobtrusive Ghost', 'unobtrusive')
        self.cb_workflow_mode.addItem('Auto Edge-Peek Tab', 'edge_peek')
        self.cb_workflow_mode.addItem('Idle Corner Orb', 'idle_orb')
        self.cb_workflow_mode.currentIndexChanged.connect(self._update_hud_preview)
        c_vis.add_row('Workflow Style', 'How the floating bar behaves during playback and idle time.', self.cb_workflow_mode)

        self.cb_idle_orb_corner = self._make_combo(225, 260)
        self.cb_idle_orb_corner.addItem('Bottom-Left (Default)', 'bottom_left')
        self.cb_idle_orb_corner.addItem('Bottom-Right', 'bottom_right')
        self.cb_idle_orb_corner.addItem('Top-Left', 'top_left')
        self.cb_idle_orb_corner.addItem('Top-Right', 'top_right')
        self.cb_idle_orb_corner.currentIndexChanged.connect(self._update_hud_preview)
        c_vis.add_row('Idle Orb Corner', 'Screen corner used when Idle Corner Orb mode is active.', self.cb_idle_orb_corner)

        self.cb_theme = self._make_combo(225, 260)
        self.cb_theme.addItem('Match System (Auto)', 'auto')
        self.cb_theme.addItem('Studio Dark', 'dark')
        self.cb_theme.addItem('Clean Light', 'light')
        c_vis.add_row('Color Theme', 'Appearance for the Floating Player, Queue, and Settings.', self.cb_theme)

        self.chk_show_player = QCheckBox()
        self.chk_show_player.setAccessibleName('Show Floating Player Automatically')
        c_vis.add_row('Show Automatically', 'Open the floating player whenever speaking starts.', self.chk_show_player)

        self.chk_enable_replay = QCheckBox()
        self.chk_enable_replay.setAccessibleName('Keep Open for Replay')
        c_vis.add_row('Keep Open for Replay', 'Stay visible after speech ends for 1-click replay and seeking.', self.chk_enable_replay)

        c_btns = self._add_card(
            layout,
            'Button Labels',
            'Show plain icons with tooltips or display text labels inside each button.',
            ['button', 'label', 'text', 'icon', 'compact', 'comfortable', 'view mode'],
            sec_idx,
        )
        # Backward-compatible hidden combo synced with radios
        self.cb_view_mode = QComboBox()
        self.cb_view_mode.addItem('Compact', 'compact')
        self.cb_view_mode.addItem('Comfortable', 'comfortable')
        self.cb_view_mode.setVisible(False)

        self.rb_hide_text = QRadioButton('Hide text (compact icon-only buttons with tooltips)')
        self.rb_show_text = QRadioButton('Display the name next to each button icon (comfortable)')
        self._bg_view = QButtonGroup(self)
        self._bg_view.addButton(self.rb_hide_text)
        self._bg_view.addButton(self.rb_show_text)
        self.rb_show_text.toggled.connect(self._sync_view_mode_radios)
        self.rb_hide_text.toggled.connect(self._sync_view_mode_radios)
        c_btns.card_layout.addWidget(self.rb_hide_text)
        c_btns.card_layout.addWidget(self.rb_show_text)

        # Advanced Card on Floating Player
        (c_hud_adv,) = self._add_advanced_cards(
            layout,
            sec_idx,
            [(
                'Opacity, Jump Intervals & Window Layout',
                'Fine-tune active/idle transparency, seek jump durations, and saved window positions.',
                ['opacity', 'fade', 'idle', 'jump', 'skip', 'rewind', 'forward', 'timeout', 'position', 'reset', 'advanced'],
            )],
        )

        self.sl_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sl_opacity.setRange(20, 100)
        self.sl_opacity.setValue(100)
        self.lbl_opacity = QLabel('100%')
        self.sl_opacity.valueChanged.connect(lambda v: (self.lbl_opacity.setText(f'{v}%'), self._update_hud_preview()))
        c_hud_adv.add_row('Active Opacity', 'Player visibility while speaking.', self._make_slider_control(self.sl_opacity, self.lbl_opacity))

        self.sl_idle_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sl_idle_opacity.setRange(5, 100)
        self.sl_idle_opacity.setValue(15)
        self.lbl_idle_opacity = QLabel('15%')
        self.sl_idle_opacity.valueChanged.connect(lambda v: (self.lbl_idle_opacity.setText(f'{v}%'), self._update_hud_preview()))
        c_hud_adv.add_row('Idle Opacity', 'Faded visibility after playback pauses or stops.', self._make_slider_control(self.sl_idle_opacity, self.lbl_idle_opacity))

        self.chk_idle_fading = QCheckBox()
        self.chk_idle_fading.setAccessibleName('Fade or Shrink After Idle Timeout')
        c_hud_adv.add_row('Idle Auto-Fade', 'Fade or shrink the floating bar after the idle timeout.', self.chk_idle_fading)

        self.sp_jump_back = QSpinBox()
        self.sp_jump_back.setRange(1, 120)
        self.sp_jump_back.setSuffix(' s')
        self.sp_jump_back.setFixedWidth(92)
        c_hud_adv.add_row('Jump Back Interval', 'Seconds rewound by the jump-back button.', self.sp_jump_back)

        self.sp_jump_fwd = QSpinBox()
        self.sp_jump_fwd.setRange(1, 120)
        self.sp_jump_fwd.setSuffix(' s')
        self.sp_jump_fwd.setFixedWidth(92)
        c_hud_adv.add_row('Jump Forward Interval', 'Seconds skipped by the jump-forward button.', self.sp_jump_fwd)

        self.sp_idle_timeout = QSpinBox()
        self.sp_idle_timeout.setRange(1, 60)
        self.sp_idle_timeout.setSuffix(' s')
        self.sp_idle_timeout.setFixedWidth(92)
        c_hud_adv.add_row('Idle Delay', 'Seconds before the player fades or shrinks.', self.sp_idle_timeout)

        btn_reset_pos = QPushButton('Reset Positions')
        btn_reset_pos.setObjectName('secondaryBtn')
        btn_reset_pos.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_reset_pos.clicked.connect(self._reset_positions)
        self._register_icon_btn(btn_reset_pos, 'rotate-ccw', 13)
        c_hud_adv.add_row('Saved Window Geometry', 'Reset remembered player, transcript, and subtitle coordinates.', btn_reset_pos)

    # ── Page 3: Reading & Filters ─────────────────────────────────────────────

    def _build_reading_page(self, layout: QVBoxLayout, sec_idx: int):
        c_flt = self._add_card(
            layout,
            'Smart Text Cleaning & Live Preview',
            'Toggle any filter below to see exactly how raw text is cleaned before it is spoken.',
            ['filter', 'markdown', 'url', 'link', 'code', 'symbol', 'sandbox', 'preview', 'mp3'],
            sec_idx,
        )

        self.chk_filter_md = QCheckBox()
        self.chk_filter_md.toggled.connect(self._update_filter_sandbox)
        c_flt.add_row('Clean Markdown', 'Strip headings, bold asterisks, link URLs, and table pipes.', self.chk_filter_md)

        self.chk_filter_urls = QCheckBox()
        self.chk_filter_urls.toggled.connect(self._update_filter_sandbox)
        c_flt.add_row('Strip Raw URLs', 'Skip long https:// links instead of spelling them aloud.', self.chk_filter_urls)

        self.chk_replace_symbols = QCheckBox()
        self.chk_replace_symbols.toggled.connect(self._update_filter_sandbox)
        c_flt.add_row('Speak Math and Arrow Symbols', 'Read 1920 x 1080 as "by" and arrows as "to".', self.chk_replace_symbols)

        self.cb_code_block_mode = self._make_combo(215, 250)
        self.cb_code_block_mode.addItem('Read code aloud', 'read')
        self.cb_code_block_mode.addItem('Say "Code block." instead', 'announce')
        self.cb_code_block_mode.addItem('Skip completely', 'skip')
        self.cb_code_block_mode.currentIndexChanged.connect(self._update_filter_sandbox)
        c_flt.add_row('Fenced Code Blocks', 'How to handle ```code``` snippets in articles or notes.', self.cb_code_block_mode)

        # Compact Before -> After Sandbox
        sep = QFrame()
        sep.setObjectName('rowDivider')
        sep.setFixedHeight(1)
        c_flt.card_layout.addWidget(sep)

        sbx = QHBoxLayout()
        sbx.setSpacing(10)

        left_col = QVBoxLayout()
        left_col.setSpacing(4)
        l_in = QLabel('Raw Input (editable)')
        l_in.setObjectName('rowDesc')
        left_col.addWidget(l_in)
        self.ed_sandbox_in = QPlainTextEdit(self.SAMPLE_FILTER_TEXT)
        self.ed_sandbox_in.setFixedHeight(96)
        self.ed_sandbox_in.textChanged.connect(self._update_filter_sandbox)
        left_col.addWidget(self.ed_sandbox_in)

        right_col = QVBoxLayout()
        right_col.setSpacing(4)
        l_out = QLabel('Cleaned Spoken Output')
        l_out.setObjectName('rowDesc')
        right_col.addWidget(l_out)
        self.ed_sandbox_out = QPlainTextEdit()
        self.ed_sandbox_out.setReadOnly(True)
        self.ed_sandbox_out.setFixedHeight(96)
        right_col.addWidget(self.ed_sandbox_out)

        sbx.addLayout(left_col, 1)
        sbx.addLayout(right_col, 1)
        c_flt.card_layout.addLayout(sbx)

        sbtn_row = QHBoxLayout()
        sbtn_row.setSpacing(8)
        btn_speak_sbx = QPushButton('Speak Preview')
        btn_speak_sbx.setObjectName('secondaryBtn')
        btn_speak_sbx.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_speak_sbx.clicked.connect(self._speak_sandbox_text)
        self._register_icon_btn(btn_speak_sbx, 'play', 12)

        btn_export_sbx = QPushButton('Save MP3…')
        btn_export_sbx.setObjectName('secondaryBtn')
        btn_export_sbx.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_export_sbx.clicked.connect(self._export_sandbox_mp3)
        self._register_icon_btn(btn_export_sbx, 'download', 13)

        sbtn_row.addWidget(btn_speak_sbx)
        sbtn_row.addWidget(btn_export_sbx)
        sbtn_row.addStretch(1)
        c_flt.card_layout.addLayout(sbtn_row)

        # Advanced Cards on Reading & Filters
        c_acad, c_lex = self._add_advanced_cards(
            layout,
            sec_idx,
            [
                (
                    'Academic Skip Filters & Prosody',
                    'Tailor research-paper reading by skipping citations, captions, and adding natural aside pauses.',
                    ['citation', 'academic', 'footnote', 'caption', 'figure', 'table', 'prosody', 'parenthetical', 'advanced'],
                ),
                (
                    'Pronunciation Dictionary (Lexicon)',
                    'Teach custom pronunciations (for example: nginx -> engine X, PyQt6 -> Pie Cute 6).',
                    ['lexicon', 'pronunciation', 'dictionary', 'word', 'acronym', 'jargon', 'advanced'],
                ),
            ],
        )

        self.chk_adaptive_prosody = QCheckBox()
        self.chk_adaptive_prosody.toggled.connect(self._update_filter_sandbox)
        c_acad.add_row('Natural Aside Pauses', 'Add subtle conversational breaths around (parenthetical) asides.', self.chk_adaptive_prosody)

        self.chk_skip_citations = QCheckBox()
        self.chk_skip_citations.toggled.connect(self._update_filter_sandbox)
        c_acad.add_row('Skip Academic Citations', 'Skip inline references like [1, 2] and (Smith et al., 2024).', self.chk_skip_citations)

        self.chk_skip_footnotes = QCheckBox()
        self.chk_skip_footnotes.toggled.connect(self._update_filter_sandbox)
        c_acad.add_row('Skip Captions and Footnotes', 'Skip Figure/Table captions and footnote marker lines.', self.chk_skip_footnotes)

        self.chk_use_lexicon = QCheckBox()
        self.chk_use_lexicon.toggled.connect(self._update_filter_sandbox)
        c_lex.add_row('Enable Pronunciation Lexicon', 'Replace matching words using the table below before synthesis.', self.chk_use_lexicon)

        self.tbl_lexicon = QTableWidget(0, 2)
        self.tbl_lexicon.setHorizontalHeaderLabels(['Written Word', 'Spoken As'])
        self.tbl_lexicon.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_lexicon.verticalHeader().setVisible(False)
        self.tbl_lexicon.setFixedHeight(128)
        c_lex.card_layout.addWidget(self.tbl_lexicon)

        lrow = QHBoxLayout()
        lrow.setSpacing(8)
        btn_add_l = QPushButton('Add Word')
        btn_add_l.setObjectName('secondaryBtn')
        btn_add_l.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add_l.clicked.connect(lambda: self.tbl_lexicon.insertRow(self.tbl_lexicon.rowCount()))
        self._register_icon_btn(btn_add_l, 'plus', 13)

        btn_del_l = QPushButton('Remove')
        btn_del_l.setObjectName('secondaryBtn')
        btn_del_l.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_del_l.clicked.connect(lambda: self.tbl_lexicon.removeRow(self.tbl_lexicon.currentRow()) if self.tbl_lexicon.currentRow() >= 0 else None)
        self._register_icon_btn(btn_del_l, 'trash-2', 13)

        btn_imp_l = QPushButton('Import Dev Pack')
        btn_imp_l.setObjectName('secondaryBtn')
        btn_imp_l.setCursor(Qt.CursorShape.PointingHandCursor)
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
            'Audio Output & Playback',
            'Choose your output speakers or headphones, boost voice clarity, and duck background apps.',
            ['audio', 'output', 'speaker', 'headphone', 'device', 'sink', 'eq', 'clarity', 'duck', 'bluetooth', 'battery'],
            sec_idx,
        )

        dev_ctrl = QWidget()
        dev_ctrl.setObjectName('controlGroup')
        dev_hl = QHBoxLayout(dev_ctrl)
        dev_hl.setContentsMargins(0, 0, 0, 0)
        dev_hl.setSpacing(6)
        self.cb_audio_device = self._make_combo(190, 220)
        btn_ref = QPushButton()
        btn_ref.setObjectName('iconBtn')
        btn_ref.setFixedSize(32, 30)
        btn_ref.setToolTip('Refresh audio output devices')
        btn_ref.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ref.clicked.connect(self._refresh_audio_devices)
        self._register_icon_btn(btn_ref, 'refresh-cw', 13)

        btn_set_dev = QPushButton('Use')
        btn_set_dev.setObjectName('secondaryBtn')
        btn_set_dev.setFixedWidth(56)
        btn_set_dev.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_set_dev.clicked.connect(self._apply_audio_device)

        dev_hl.addWidget(self.cb_audio_device)
        dev_hl.addWidget(btn_ref)
        dev_hl.addWidget(btn_set_dev)
        c_aud.add_row('Output Device', 'Active PipeWire or PulseAudio playback sink.', dev_ctrl)

        # Live Active Audio Instances monitor + one-click Stop All / Restart
        inst_ctrl = QWidget()
        inst_ctrl.setObjectName('controlGroup')
        inst_hl = QHBoxLayout(inst_ctrl)
        inst_hl.setContentsMargins(0, 0, 0, 0)
        inst_hl.setSpacing(6)
        self.lbl_audio_instances = QLabel('Checking…')
        self.lbl_audio_instances.setObjectName('valueLbl')
        self.lbl_audio_instances.setWordWrap(True)
        btn_inst_ref = QPushButton()
        btn_inst_ref.setObjectName('iconBtn')
        btn_inst_ref.setFixedSize(30, 28)
        btn_inst_ref.setToolTip('Refresh running audio instances')
        btn_inst_ref.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_inst_ref.clicked.connect(self._refresh_audio_instances)
        self._register_icon_btn(btn_inst_ref, 'refresh-cw', 13)

        btn_stop_all = QPushButton('Stop All')
        btn_stop_all.setObjectName('secondaryBtn')
        btn_stop_all.setToolTip('Stop all active Speak a Loud audio instances immediately')
        btn_stop_all.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_stop_all.clicked.connect(self._stop_all_audio_instances)

        inst_hl.addWidget(self.lbl_audio_instances, 1)
        inst_hl.addWidget(btn_inst_ref)
        inst_hl.addWidget(btn_stop_all)
        c_aud.add_row(
            'Active Audio Instances',
            'See currently running TTS audio engines and stop any background playback immediately.',
            inst_ctrl,
        )

        self.chk_voice_clarity = QCheckBox()
        c_aud.add_row('Voice Clarity EQ', 'Apply crisp vocal shaping for laptop speakers.', self.chk_voice_clarity)

        self.chk_duck_audio = QCheckBox()
        c_aud.add_row('Background Ducking', 'Temporarily lower music and browser audio while speaking.', self.chk_duck_audio)

        self.sl_duck_vol = QSlider(Qt.Orientation.Horizontal)
        self.sl_duck_vol.setRange(5, 90)
        self.sl_duck_vol.setValue(40)
        self.lbl_duck_vol = QLabel('40%')
        self.sl_duck_vol.valueChanged.connect(lambda v: self.lbl_duck_vol.setText(f'{v}%'))
        c_aud.add_row(
            'Ducked Background Volume',
            'Target volume for other apps while Speak a Loud is talking.',
            self._make_slider_control(self.sl_duck_vol, self.lbl_duck_vol),
        )

        self.chk_auto_pause_bt = QCheckBox()
        c_aud.add_row('Bluetooth Auto-Pause', 'Pause automatically if headphones disconnect and rewind 3s on reconnect.', self.chk_auto_pause_bt)

        self.chk_battery_saver = QCheckBox()
        c_aud.add_row('Battery Saver', 'Limit parallel speech synthesis workers when running on battery.', self.chk_battery_saver)

        # Advanced Cards on Audio & System
        c_tr, c_sys = self._add_advanced_cards(
            layout,
            sec_idx,
            [
                (
                    'Optional Translation',
                    'Automatically translate highlighted text into another language before reading it aloud.',
                    ['translate', 'translation', 'deepl', 'google', 'language', 'advanced'],
                ),
                (
                    'Cache Encryption, History & Health Check',
                    'Encrypt cached audio at rest, clear cached MP3s, export reading history, or run diagnostics.',
                    ['cache', 'clear', 'encrypt', 'encryption', 'aes', 'history', 'export', 'markdown', 'csv', 'diagnostics', 'health', 'doctor', 'advanced'],
                ),
            ],
        )

        self.chk_translate = QCheckBox()
        c_tr.add_row('Translate Before Speaking', 'Send selected text through the chosen translator before synthesis.', self.chk_translate)

        self.cb_trans_to = self._make_combo(180, 220)
        for code, name in (('en', 'English'), ('de', 'German'), ('ar', 'Arabic'), ('fr', 'French'), ('es', 'Spanish')):
            self.cb_trans_to.addItem(name, code)
        c_tr.add_row('Target Language', 'Language to translate into before speaking.', self.cb_trans_to)

        self.cb_trans_prov = self._make_combo(180, 220)
        self.cb_trans_prov.addItem('Google (Free)', 'google')
        self.cb_trans_prov.addItem('DeepL API', 'deepl')
        c_tr.add_row('Translation Provider', 'Backend service used for on-the-fly translation.', self.cb_trans_prov)

        self.chk_encrypt_cache = QCheckBox()
        c_sys.add_row('Encrypt Audio Cache', 'Protect cached MP3 segments on disk with AES-256 encryption.', self.chk_encrypt_cache)

        self.cb_log_level = self._make_combo(180, 220)
        self.cb_log_level.addItem('Verbose (DEBUG)', 'DEBUG')
        self.cb_log_level.addItem('Standard (INFO)', 'INFO')
        c_sys.add_row(
            'Diagnostic Log Level',
            'Control detail written to daemon.log (metadata only, never logs spoken text).',
            self.cb_log_level,
        )

        cache_ctrl = QWidget()
        cache_ctrl.setObjectName('controlGroup')
        cache_hl = QHBoxLayout(cache_ctrl)
        cache_hl.setContentsMargins(0, 0, 0, 0)
        cache_hl.setSpacing(8)
        self.lbl_cache_size = QLabel('0 files (0.0 MB)')
        self.lbl_cache_size.setObjectName('rowDesc')
        btn_clr = QPushButton('Clear Cache')
        btn_clr.setObjectName('secondaryBtn')
        btn_clr.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_clr.clicked.connect(self._clear_cache)
        self._register_icon_btn(btn_clr, 'trash-2', 13)
        cache_hl.addWidget(self.lbl_cache_size)
        cache_hl.addWidget(btn_clr)
        c_sys.add_row('Audio Cache Storage', 'Remove temporary synthesized audio files from disk.', cache_ctrl)

        tools_ctrl = QWidget()
        tools_ctrl.setObjectName('controlGroup')
        tools_hl = QHBoxLayout(tools_ctrl)
        tools_hl.setContentsMargins(0, 0, 0, 0)
        tools_hl.setSpacing(8)
        btn_md = QPushButton('Export History')
        btn_md.setObjectName('secondaryBtn')
        btn_md.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_md.clicked.connect(self._export_history_md)
        self._register_icon_btn(btn_md, 'download', 13)

        btn_diag = QPushButton('Health Check')
        btn_diag.setObjectName('secondaryBtn')
        btn_diag.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_diag.clicked.connect(self._run_diagnostics)
        self._register_icon_btn(btn_diag, 'activity', 13)

        btn_snap = QPushButton('Copy Debug Snapshot')
        btn_snap.setObjectName('secondaryBtn')
        btn_snap.setToolTip('Copy doctor audit, active audio instances, and recent metadata-only logs to clipboard')
        btn_snap.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_snap.clicked.connect(self._copy_debug_snapshot)
        self._register_icon_btn(btn_snap, 'copy', 13)

        tools_hl.addWidget(btn_md)
        tools_hl.addWidget(btn_diag)
        tools_hl.addWidget(btn_snap)
        c_sys.add_row('History and Diagnostics', 'Export reading logs, inspect system health, or copy a debug snapshot.', tools_ctrl)

    # ── Navigation, Progressive Disclosure & Instant Search ───────────────────

    def _on_nav_changed(self, row: int):
        if 0 <= row < self.pages.count():
            self.pages.setCurrentIndex(row)

    def _on_advanced_toggled(self, checked: bool):
        self._advanced_mode = bool(checked)
        for btn in self._adv_toggles.values():
            btn.setChecked(self._advanced_mode)
        if self.search_input.text().strip():
            self._on_search_changed(self.search_input.text())
        else:
            self._sync_advanced_visibility()

    def _sync_advanced_visibility(self):
        for sec_idx, (wrapper, _adv_cards) in self._adv_groups.items():
            section = self._adv_sections.get(sec_idx)
            if section is not None:
                section.setVisible(True)
            btn = self._adv_toggles.get(sec_idx)
            expanded = bool(btn.isChecked()) if btn is not None else self._advanced_mode
            wrapper.setVisible(expanded)

    def _on_search_changed(self, query: str):
        q = (query or '').strip().lower()
        if not q:
            for c in self.cards:
                c.setVisible(True)
            self._sync_advanced_visibility()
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

        # Temporarily reveal any Advanced group that contains a matching card
        for sec_idx, (wrapper, adv_cards) in self._adv_groups.items():
            has_match = any(not c.isHidden() for c in adv_cards)
            wrapper.setVisible(has_match)
            section = self._adv_sections.get(sec_idx)
            if section is not None:
                section.setVisible(has_match)

        if total_matches == 0:
            self.search_hint_lbl.setText('No matching settings found.')
            self.search_hint_lbl.setVisible(True)
        else:
            first_sec = min(matches_by_section.keys())
            self.nav_list.setCurrentRow(first_sec)
            self.search_hint_lbl.setText(f'{total_matches} matching section(s)')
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
        self._refresh_color_swatches()

    def _refresh_color_swatches(self):
        self.btn_sub_text_col.setIcon(color_swatch_icon(self._sub_text_color))
        self.btn_sub_text_col.setIconSize(QSize(13, 13))
        self.btn_sub_text_col.setText(f'Text {self._sub_text_color}')
        self.btn_sub_bg_col.setIcon(color_swatch_icon(self._sub_bg_color))
        self.btn_sub_bg_col.setIconSize(QSize(13, 13))
        self.btn_sub_bg_col.setText(f'Bg {self._sub_bg_color}')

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

    # ── Status Feedback ───────────────────────────────────────────────────────

    def _set_feedback(self, message: str, status: str = 'neutral'):
        self.status_lbl.setText(message)
        if status == 'ok':
            self.status_lbl.setStyleSheet('color: #10B981; font-weight: 600; background: transparent;')
        elif status == 'error':
            self.status_lbl.setStyleSheet('color: #EF4444; font-weight: 600; background: transparent;')
        else:
            self.status_lbl.setStyleSheet('')

    # ── Actions & Load/Save ───────────────────────────────────────────────────

    def _refresh_audio_instances(self):
        if not hasattr(self, 'lbl_audio_instances'):
            return
        try:
            from tts_text_processor import list_active_tts_audio_instances
            insts = list_active_tts_audio_instances()
            if not insts:
                self.lbl_audio_instances.setText('None running (Idle)')
            else:
                engines = [i for i in insts if i['kind'] in ('libmpv2', 'mpv')]
                prefix = f'⚠ {len(engines)} engines: ' if len(engines) > 1 else ''
                self.lbl_audio_instances.setText(prefix + ' · '.join(i['label'] for i in insts))
        except Exception:
            self.lbl_audio_instances.setText('Unavailable')

    def _stop_all_audio_instances(self):
        stop_sh = os.path.join(SCRIPT_DIR, 'speak-stop.sh')
        try:
            subprocess.run(['bash', stop_sh], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3.0, check=False)
        except Exception:
            pass
        self._refresh_audio_instances()
        self._set_feedback('Stopped all active Speak a Loud audio instances.', 'ok')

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
            if ok:
                self._set_feedback('Audio output switched.', 'ok')
                self._refresh_audio_devices()
            else:
                self._set_feedback('Could not switch audio output device.', 'error')

    def _pick_color(self, which: str):
        cur = QColor(self._sub_text_color if which == 'text' else self._sub_bg_color)
        chosen = QColorDialog.getColor(cur, self, 'Pick Subtitle Color')
        if chosen.isValid():
            if which == 'text':
                self._sub_text_color = chosen.name().upper()
            else:
                self._sub_bg_color = chosen.name().upper()
            self._update_subtitle_preview()
            self._check_dirty()

    def _test_voice(self, voice_id: str, sample_text: str):
        if not voice_id:
            return
        self._set_feedback(f'Playing preview ({voice_id})…', 'neutral')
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
            self._set_feedback('Speaking preview text…', 'neutral')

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
            self._set_feedback(f'Exporting MP3 to {os.path.basename(dest)}…', 'ok')

    def _launch_live_subtitle_positioner(self):
        self.chk_subtitles_enabled.setChecked(True)
        self._save_all()
        if send_hud_ipc('edit-subtitles'):
            self._set_feedback('Live Subtitle bar unlocked — drag to move/resize, then click Lock.', 'ok')
        else:
            self._set_feedback('Saved. Start speak-aloud-daemon to position live on screen.', 'neutral')

    def _reset_subtitle_position(self):
        pos_file = os.path.join(CONFIG_DIR, 'ui_positions.json')
        try:
            if os.path.isfile(pos_file):
                with open(pos_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                data.pop('subtitles_window', None)
                with open(pos_file, 'w', encoding='utf-8') as f:
                    json.dump(data, f, indent=2)
            send_hud_ipc('reload-settings')
            self._set_feedback('Subtitle position reset to preset alignment.', 'ok')
        except Exception:
            self._set_feedback('Could not reset subtitle position.', 'error')

    def _reset_positions(self):
        pos_file = os.path.join(CONFIG_DIR, 'ui_positions.json')
        try:
            if os.path.isfile(pos_file):
                os.unlink(pos_file)
            self._set_feedback('Saved window positions reset to defaults.', 'ok')
        except OSError:
            self._set_feedback('Could not reset window positions.', 'error')

    def _import_dev_lexicon(self):
        added = import_community_lexicon(config_dir=CONFIG_DIR)
        self._load_lexicon_table()
        self._set_feedback(f'Imported {added} developer pronunciation entries.', 'ok')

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
        self.lbl_cache_size.setText(f'{count} files ({mb:.1f} MB)')

    def _clear_cache(self):
        if os.path.isdir(CACHE_DIR):
            for p in glob.glob(os.path.join(CACHE_DIR, '**', '*.mp3'), recursive=True):
                try:
                    os.unlink(p)
                except OSError:
                    pass
        self._refresh_cache_label()
        self._set_feedback('Audio cache cleared.', 'ok')

    def _export_history_md(self):
        dest, _ = QFileDialog.getSaveFileName(self, 'Export Spoken History', os.path.expanduser('~/Downloads/spoken_history.md'), 'Markdown (*.md);;CSV (*.csv)')
        if dest:
            ok = export_history_as_csv(dest) if dest.lower().endswith('.csv') else export_history_as_markdown(dest)
            if ok:
                self._set_feedback(f'Exported history to {os.path.basename(dest)}.', 'ok')
            else:
                self._set_feedback('No spoken history to export yet.', 'neutral')

    def _run_diagnostics(self):
        try:
            report = generate_system_diagnostics()
            QMessageBox.information(self, 'Speak a Loud — System Health', str(report)[:3000])
        except Exception as exc:
            self._set_feedback(f'Diagnostics failed: {exc}', 'error')

    def _copy_debug_snapshot(self):
        try:
            from tts_text_processor import collect_debug_snapshot
            snap = collect_debug_snapshot(tail_lines=60, config_dir=CONFIG_DIR)
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(snap)
            self._set_feedback('Copied metadata-only debug snapshot to clipboard.', 'ok')
        except Exception as exc:
            self._set_feedback(f'Could not build debug snapshot: {exc}', 'error')

    def _set_combo_by_data(self, cb: QComboBox, val: str):
        idx = cb.findData(val)
        cb.setCurrentIndex(idx if idx >= 0 else 0)

    def _load_values(self):
        self._loading_values = True
        try:
            self._load_values_inner()
        finally:
            self._loading_values = False
        self._saved_snapshot = self._collect_payload_and_lexicon()
        self._set_dirty(False)

    def _load_values_inner(self):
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
        self.chk_speed_lock.setChecked(st.get('speed_lock', 'yes') == 'yes')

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

        # Subtitle persistence mode
        persistence = st.get('subtitles_persistence_mode', 'as long as turned on')
        if persistence in ('once selected', 'as long as turned on', 'only for selected text'):
            self.cmb_subtitles_persistence.setCurrentText(persistence)
        else:
            self.cmb_subtitles_persistence.setCurrentText('as long as turned on')

        # Audio cache max size
        try:
            cache_mb = max(10, min(5000, int(float(st.get('cache_max_mb', '500')))))
            self.sb_cache_max_mb.setValue(cache_mb)
        except (ValueError, TypeError):
            self.sb_cache_max_mb.setValue(500)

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
        self._refresh_audio_instances()
        self.chk_voice_clarity.setChecked(st.get('voice_clarity_eq', 'no') == 'yes')
        self.chk_duck_audio.setChecked(st.get('duck_background_audio', 'no') == 'yes')
        self.sl_duck_vol.setValue(max(5, min(90, int(float(st.get('duck_volume_percent', '40'))))))
        self.chk_auto_pause_bt.setChecked(st.get('auto_pause_bluetooth', 'yes') == 'yes')
        self.chk_battery_saver.setChecked(st.get('battery_saver', 'yes') == 'yes')
        self.chk_translate.setChecked(st.get('translate_enabled', 'no') == 'yes')
        self._set_combo_by_data(self.cb_trans_to, st.get('translate_to', 'en'))
        self._set_combo_by_data(self.cb_trans_prov, st.get('translate_provider', 'google'))
        self.chk_encrypt_cache.setChecked(st.get('encrypt_audio_cache', 'no') == 'yes')
        self._set_combo_by_data(self.cb_log_level, str(st.get('log_level', 'DEBUG')).upper())
        self._refresh_cache_label()

        # Max output volume cap
        self.sb_max_volume = QDoubleSpinBox()
        self.sb_max_volume.setRange(50, 300)
        self.sb_max_volume = QDoubleSpinBox()
        self.sb_max_volume.setRange(50, 300)
        self.sb_max_volume.setValue(float(st.get('max_output_volume', '100')))
        self.sb_max_volume.setSingleStep(10)
        self.sb_max_volume.setSuffix(' %')
        self.sb_max_volume.setToolTip('Maximum output volume ceiling (applies to mpv/SynthWorker)')
        self.chk_duck_audio.setToolTip(f'{self.sb_max_volume.toolTip()} | Duck volume: {self.sl_duck_vol.value()}%')

    def _install_no_wheel_guards(self) -> None:
        """Prevent mouse wheel scrolling from changing dropdowns, sliders, or spinboxes."""
        for w in self.findChildren((QComboBox, QSlider, QSpinBox, QDoubleSpinBox)):
            w.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            w.installEventFilter(self._no_wheel_filter)

    def _connect_dirty_signals(self) -> None:
        """Track changes across all settings controls to reveal Save & Apply / Discard only when dirty."""
        ignored = {getattr(self, 'search_input', None), getattr(self, 'cb_audio_device', None)}
        for cb in self.findChildren(QComboBox):
            if cb not in ignored:
                cb.currentIndexChanged.connect(self._check_dirty)
        for sl in self.findChildren(QSlider):
            sl.valueChanged.connect(self._check_dirty)
        for sp in self.findChildren((QSpinBox, QDoubleSpinBox)):
            sp.valueChanged.connect(self._check_dirty)
        for chk in self.findChildren((QCheckBox, QRadioButton)):
            chk.toggled.connect(self._check_dirty)
        for ed in self.findChildren(QLineEdit):
            if ed not in ignored:
                ed.textChanged.connect(self._check_dirty)
        if hasattr(self, 'tbl_lexicon'):
            self.tbl_lexicon.itemChanged.connect(self._check_dirty)

    def _set_dirty(self, dirty: bool) -> None:
        self._is_dirty = bool(dirty)
        if hasattr(self, 'btn_apply'):
            self.btn_apply.setVisible(self._is_dirty)
        if hasattr(self, 'btn_discard'):
            self.btn_discard.setVisible(self._is_dirty)

    def _check_dirty(self, *_args) -> None:
        if getattr(self, '_loading_values', False):
            return
        try:
            current = self._collect_payload_and_lexicon()
            self._set_dirty(current != self._saved_snapshot)
        except Exception:
            pass

    def _discard_changes(self) -> None:
        self._load_values()
        self._update_all_previews()
        self._set_feedback('Unsaved changes discarded.', 'neutral')

    def closeEvent(self, event) -> None:
        if getattr(self, '_is_dirty', False):
            box = QMessageBox(self)
            box.setWindowTitle('Unsaved Changes')
            box.setText('You have unsaved settings changes.')
            box.setInformativeText('Do you want to save and apply them before closing?')
            btn_save = box.addButton('Save && Apply', QMessageBox.ButtonRole.AcceptRole)
            btn_disc = box.addButton('Discard', QMessageBox.ButtonRole.DestructiveRole)
            box.addButton('Cancel', QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(btn_save)
            box.exec()
            clicked = box.clickedButton()
            if clicked == btn_save:
                self._save_all()
                event.accept()
                return
            if clicked == btn_disc:
                self._set_dirty(False)
                event.accept()
                return
            event.ignore()
            return
        super().closeEvent(event)

    def _collect_payload_and_lexicon(self) -> Tuple[Dict[str, str], Dict[str, str]]:
        wf = self.cb_workflow_mode.currentData() or 'standard'
        en_rate_str = f'{self.sl_en_rate.value():+d}%'
        spd_str = f'{self.sl_speed.value() / 100.0:.2f}'
        vm = 'comfortable' if self.rb_show_text.isChecked() else 'compact'
        code_mode = self.cb_code_block_mode.currentData() or 'read'
        speed_lock_on = self.chk_speed_lock.isChecked()
        max_vol_val = int(self.sb_max_volume.value()) if hasattr(self, 'sb_max_volume') else 100
        payload = {
            'en_engine': self.cb_en_engine.currentData() or 'auto',
            'kokoro_voice': self.cb_kokoro_voice.currentData() or 'af_heart',
            'voice_en': self.cb_en_voice.currentData() or 'en-US-ChristopherNeural',
            'voice_de': self.cb_de_voice.currentData() or 'de-DE-ConradNeural',
            'voice_ar': self.cb_ar_voice.currentData() or 'ar-SA-HamedNeural',
            'custom_voice': self.ed_custom_voice.text().strip(),
            'global_speed': spd_str,
            'speed_lock': 'yes' if speed_lock_on else 'no',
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
            'subtitles_persistence_mode': self.cmb_subtitles_persistence.currentText(),
            'cache_max_mb': str(int(self.sb_cache_max_mb.value())),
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
            'max_output_volume': str(max_vol_val),
            'auto_pause_bluetooth': 'yes' if self.chk_auto_pause_bt.isChecked() else 'no',
            'battery_saver': 'yes' if self.chk_battery_saver.isChecked() else 'no',
            'translate_enabled': 'yes' if self.chk_translate.isChecked() else 'no',
            'translate_to': self.cb_trans_to.currentData() or 'en',
            'translate_provider': self.cb_trans_prov.currentData() or 'google',
            'encrypt_audio_cache': 'yes' if self.chk_encrypt_cache.isChecked() else 'no',
            'log_level': self.cb_log_level.currentData() or 'DEBUG',
        }
        if speed_lock_on:
            payload['speed_en'] = spd_str
            payload['speed_ar'] = spd_str
            payload['speed_de'] = spd_str

        lex: Dict[str, str] = {}
        for r in range(self.tbl_lexicon.rowCount()):
            k_it = self.tbl_lexicon.item(r, 0)
            v_it = self.tbl_lexicon.item(r, 1)
            k = k_it.text().strip() if k_it else ''
            v = v_it.text().strip() if v_it else ''
            if k and v:
                lex[k] = v
        return payload, lex

    def _save_all(self):
        payload, lex = self._collect_payload_and_lexicon()
        TTSSettingsStore(CONFIG_DIR).save(payload)
        save_lexicon(lex, config_dir=CONFIG_DIR)
        self._saved_snapshot = (payload, lex)
        self._set_dirty(False)

        invalidate_theme_cache()
        self._apply_stylesheet()
        send_hud_ipc('reload-settings')
        self._set_feedback('Saved and applied live to your Floating Player and Subtitles.', 'ok')

    def _reset_defaults(self):
        TTSSettingsStore(CONFIG_DIR).save(dict(TTSSettingsStore.DEFAULTS))
        self._load_values()
        self._update_all_previews()
        invalidate_theme_cache()
        self._apply_stylesheet()
        send_hud_ipc('reload-settings')
        self._set_feedback('Restored clean factory defaults.', 'ok')

    # ── Theme-Aware Stylesheet & Vector Icons ─────────────────────────────────

    def _refresh_icons(self, theme: str):
        icon_fg = '#475569' if theme == 'light' else '#94A3B8'
        btn_fg = '#334155' if theme == 'light' else '#CBD5E1'

        # Sidebar 15px crisp Lucide vector icons (normal + selected white)
        for idx, (ico_name, _lbl, _pt, _pd) in enumerate(self.NAV_SPECS):
            it = self.nav_list.item(idx)
            if it is not None:
                it.setIcon(lucide_icon(ico_name, color=icon_fg, size=15, selected_color='#FFFFFF'))

        # Search input leading vector icon
        if self._search_icon_action is not None:
            self.search_input.removeAction(self._search_icon_action)
        self._search_icon_action = self.search_input.addAction(
            lucide_icon('search', color=icon_fg, size=14),
            QLineEdit.ActionPosition.LeadingPosition,
        )

        # Registered buttons
        for btn, ico_name, sz, on_primary in self._icon_buttons:
            btn.setIcon(lucide_icon(ico_name, color='#FFFFFF' if on_primary else btn_fg, size=sz))

    def _apply_stylesheet(self):
        theme = get_effective_theme(QApplication.instance())
        self._refresh_icons(theme)

        check_svg = _ensure_qss_svg_asset(
            'settings_check_white.svg',
            '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 24 24">'
            '<path d="M20 6 9 17l-5-5" stroke="#FFFFFF" stroke-width="3.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
            '</svg>',
        )
        chev_color = '#475569' if theme == 'light' else '#94A3B8'
        chev_svg = _ensure_qss_svg_asset(
            f'settings_chevron_{theme}.svg',
            f'<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 24 24">'
            f'<path d="m6 9 6 6 6-6" stroke="{chev_color}" stroke-width="2.4" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
            '</svg>',
        )

        if theme == 'light':
            bg = '#F8FAFC'
            chrome = '#FFFFFF'
            sb = '#F1F5F9'
            card = '#FFFFFF'
            input_bg = '#F8FAFC'
            border = '#CBD5E1'
            divider = '#E2E8F0'
            fg = '#0F172A'
            sub = '#475569'
            chk_bg = '#FFFFFF'
            chk_border = '#64748B'
            groove = '#CBD5E1'
            scroll_h = 'rgba(71, 85, 105, 0.30)'
            scroll_h_hov = 'rgba(71, 85, 105, 0.55)'
            nav_hover = 'rgba(79, 70, 229, 0.10)'
            badge_bg = '#EEF2FF'
            badge_fg = '#4338CA'
        else:
            bg = '#0E121A'
            chrome = '#131824'
            sb = '#121722'
            card = '#171D2B'
            input_bg = '#0F141E'
            border = '#263146'
            divider = '#202A3C'
            fg = '#F1F5F9'
            sub = '#94A3B8'
            chk_bg = '#111622'
            chk_border = '#475569'
            groove = '#283347'
            scroll_h = 'rgba(148, 163, 184, 0.30)'
            scroll_h_hov = 'rgba(148, 163, 184, 0.55)'
            nav_hover = 'rgba(99, 102, 241, 0.16)'
            badge_bg = 'rgba(99, 102, 241, 0.18)'
            badge_fg = '#A5B4FC'

        check_img_rule = f'image: url("{check_svg}");' if check_svg else ''
        chev_img_rule = f'image: url("{chev_svg}");' if chev_svg else ''

        self.setStyleSheet(f"""
            QWidget {{
                background-color: {bg};
                color: {fg};
                font-family: 'Inter', 'Segoe UI', 'Noto Sans', sans-serif;
                font-size: 13px;
            }}

            QFrame#headerBar {{
                background-color: {chrome};
                border-bottom: 1px solid {border};
            }}
            QLabel#brandTitle {{
                font-size: 14px;
                font-weight: 700;
                color: {fg};
                background: transparent;
            }}
            QLabel#brandSub {{
                font-size: 11px;
                color: {sub};
                background: transparent;
            }}
            QLabel#advLabel {{
                font-size: 12px;
                font-weight: 600;
                color: {sub};
                background: transparent;
            }}

            QFrame#sidebar {{
                background-color: {sb};
                border-right: 1px solid {border};
            }}
            QLineEdit#searchBox {{
                background-color: {card};
                border: 1px solid {border};
                border-radius: 8px;
                padding: 6px 8px;
                font-size: 12px;
            }}
            QLineEdit#searchBox:focus {{
                border-color: #6366F1;
            }}
            QLabel#searchHint {{
                font-size: 11px;
                color: #818CF8;
                background: transparent;
            }}
            QListWidget#navList {{
                background: transparent;
                outline: none;
                border: none;
            }}
            QListWidget#navList::item {{
                padding: 0px 10px;
                border-radius: 8px;
                color: {fg};
                font-size: 13px;
                font-weight: 500;
            }}
            QListWidget#navList::item:selected {{
                background-color: #4F46E5;
                color: #FFFFFF;
                font-weight: 600;
            }}
            QListWidget#navList::item:hover:!selected {{
                background-color: {nav_hover};
            }}
            QLabel#sidebarTip {{
                font-size: 11px;
                color: {sub};
                background: transparent;
                line-height: 1.35;
            }}

            QWidget#pageWidget {{
                background-color: {bg};
            }}
            QLabel#pageTitle {{
                font-size: 19px;
                font-weight: 700;
                color: {fg};
                background: transparent;
            }}
            QLabel#pageDesc {{
                font-size: 12px;
                color: {sub};
                background: transparent;
                margin-bottom: 2px;
            }}

            QFrame#settingsCard {{
                background-color: {card};
                border: 1px solid {border};
                border-radius: 12px;
            }}
            QWidget#controlGroup, QWidget#advGroup {{
                background: transparent;
            }}
            QLabel#cardTitle {{
                font-size: 14px;
                font-weight: 700;
                color: {fg};
                background: transparent;
            }}
            QLabel#cardSubtitle {{
                font-size: 12px;
                color: {sub};
                background: transparent;
            }}
            QLabel#advBadge {{
                font-size: 10px;
                font-weight: 700;
                color: {badge_fg};
                background-color: {badge_bg};
                border-radius: 4px;
                padding: 2px 6px;
            }}
            QLabel#rowTitle {{
                font-size: 13px;
                font-weight: 600;
                color: {fg};
                background: transparent;
            }}
            QLabel#rowDesc {{
                font-size: 11.5px;
                color: {sub};
                background: transparent;
            }}
            QLabel#sliderValue {{
                font-size: 12px;
                font-weight: 600;
                color: {fg};
                background: transparent;
            }}
            QFrame#rowDivider {{
                background-color: {divider};
                border: none;
            }}
            QLabel {{
                background: transparent;
            }}

            /* Crisp Checkboxes & Radios */
            QCheckBox, QRadioButton {{
                background: transparent;
                spacing: 8px;
                color: {fg};
            }}
            QCheckBox::indicator {{
                width: 16px;
                height: 16px;
                border-radius: 4px;
                border: 1.5px solid {chk_border};
                background-color: {chk_bg};
            }}
            QCheckBox::indicator:hover {{
                border-color: #6366F1;
            }}
            QCheckBox::indicator:checked {{
                background-color: #4F46E5;
                border: 1.5px solid #4F46E5;
                {check_img_rule}
            }}
            QRadioButton::indicator {{
                width: 16px;
                height: 16px;
                border-radius: 8px;
                border: 1.5px solid {chk_border};
                background-color: {chk_bg};
            }}
            QRadioButton::indicator:hover {{
                border-color: #6366F1;
            }}
            QRadioButton::indicator:checked {{
                border: 5px solid #4F46E5;
                background-color: #FFFFFF;
            }}

            /* Modern Sliders */
            QSlider::groove:horizontal {{
                height: 4px;
                background: {groove};
                border-radius: 2px;
            }}
            QSlider::sub-page:horizontal {{
                background: #4F46E5;
                border-radius: 2px;
            }}
            QSlider::handle:horizontal {{
                background: #FFFFFF;
                border: 2px solid #4F46E5;
                width: 14px;
                height: 14px;
                margin: -6px 0;
                border-radius: 8px;
            }}
            QSlider::handle:horizontal:hover {{
                border-color: #6366F1;
                background: #EEF2FF;
            }}

            /* Inputs, Combos & Tables */
            QComboBox, QLineEdit, QSpinBox, QPlainTextEdit, QTableWidget {{
                background-color: {input_bg};
                border: 1px solid {border};
                border-radius: 7px;
                padding: 5px 8px;
                color: {fg};
            }}
            QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QPlainTextEdit:focus {{
                border-color: #6366F1;
            }}
            QComboBox {{
                padding-right: 26px;
            }}
            QComboBox::drop-down {{
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 24px;
                border: none;
                background: transparent;
            }}
            QComboBox::down-arrow {{
                width: 12px;
                height: 12px;
                {chev_img_rule}
            }}
            QComboBox QAbstractItemView {{
                background-color: {card};
                color: {fg};
                border: 1px solid {border};
                selection-background-color: #4F46E5;
                selection-color: #FFFFFF;
                outline: none;
            }}
            QHeaderView::section {{
                background-color: {sb};
                color: {sub};
                border: none;
                border-bottom: 1px solid {border};
                padding: 5px 8px;
                font-size: 12px;
                font-weight: 600;
            }}

            /* Buttons */
            QPushButton#primaryBtn {{
                background-color: #4F46E5;
                color: #FFFFFF;
                border: none;
                border-radius: 8px;
                padding: 7px 14px;
                font-weight: 600;
            }}
            QPushButton#primaryBtn:hover {{
                background-color: #6366F1;
            }}
            QPushButton#secondaryBtn {{
                background-color: {card};
                color: {fg};
                border: 1px solid {border};
                border-radius: 8px;
                padding: 6px 12px;
                font-weight: 500;
            }}
            QPushButton#secondaryBtn:hover {{
                border-color: #6366F1;
            }}
            QPushButton#advToggleBtn {{
                background-color: transparent;
                color: {sub};
                border: 1px dashed {border};
                border-radius: 8px;
                padding: 7px 12px;
                text-align: left;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton#advToggleBtn:hover {{
                color: {fg};
                border-color: #6366F1;
                background-color: {card};
            }}
            QPushButton#advToggleBtn:checked {{
                color: #6366F1;
                border-style: solid;
                border-color: rgba(99, 102, 241, 0.45);
                background-color: {card};
            }}
            QPushButton#iconBtn {{
                background-color: {card};
                color: {fg};
                border: 1px solid {border};
                border-radius: 7px;
                padding: 4px;
            }}
            QPushButton#iconBtn:hover {{
                border-color: #6366F1;
            }}

            /* Slim 6px Modern Scrollbars */
            QScrollArea {{
                background: transparent;
                border: none;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 6px;
                margin: 4px 1px 4px 0px;
            }}
            QScrollBar::handle:vertical {{
                background: {scroll_h};
                border-radius: 3px;
                min-height: 28px;
            }}
            QScrollBar::handle:vertical:hover {{
                background: {scroll_h_hov};
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
                background: none;
                height: 0px;
                border: none;
            }}
            QScrollBar:horizontal {{
                height: 0px;
                background: transparent;
            }}

            /* Footer Bar */
            QFrame#footerBar {{
                background-color: {chrome};
                border-top: 1px solid {border};
            }}
            QLabel#footerStatus {{
                font-size: 12px;
                color: {sub};
                background: transparent;
            }}
        """)


def main() -> int:
    set_process_name('tts-settings')
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName('Speak a Loud')
    app.setApplicationDisplayName('Speak a Loud')
    app.setDesktopFileName('speak-aloud')
    # Window icon for the settings window.
    try:
        from PyQt6.QtGui import QIcon

        icon = QIcon.fromTheme('speak-aloud')
        if icon.isNull():
            _fallback_svg = os.path.join(SCRIPT_DIR, 'assets', 'speak-aloud.svg')
            if os.path.isfile(_fallback_svg):
                icon = QIcon(_fallback_svg)
            else:
                _fallback_png = os.path.join(SCRIPT_DIR, 'assets', 'speak-aloud.png')
                if os.path.isfile(_fallback_png):
                    icon = QIcon(_fallback_png)
                else:
                    print(
                        "Warning: Speak a Loud icon not found (theme/svg/png); "
                        "taskbar will show generic icon",
                        file=sys.stderr,
                    )
        if not icon.isNull():
            app.setWindowIcon(icon)
    except Exception:
        pass
    win = TTSSettingsWindow()
    win.show()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
