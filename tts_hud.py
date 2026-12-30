#!/usr/bin/env python3
"""
Floating Player HUD, Chunked Progress UI, and Playback Queue Manager
for Speak a Loud Universal.

Inspired by obsidian-edge-tts (FloatingPlayerUI.tsx, ChunkedProgressUI.tsx,
QueueManagerUI.tsx) and crafted for Linux desktops using PyQt6 + QtSvg.
"""

import datetime
import html
import json
import logging
import math
import os
import shutil
import signal
import socket
import subprocess
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

from PyQt6.QtCore import (
    QByteArray,
    QEasingCurve,
    QPoint,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QStyle,
    QStyleOptionSlider,
    QVBoxLayout,
    QWidget,
)

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
import sys
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from tts_text_processor import (
    CONFIG_DIR,
    TTSSettingsStore,
    assemble_full_mp3,
    atomic_write_json,
    atomic_write_text,
    build_mpv_cmd,
    ensure_runtime_symlinks,
    get_effective_theme,
    get_mpv_audio_env,
    get_mpv_owner_path,
    get_mpv_pid_path,
    get_mpv_socket_path,
    get_inprocess_engine_marker_path,
    VOICE_CLARITY_EQ_FILTER,
    read_bool_config,
    get_pid_path,
    get_queue_mode_path,
    get_queue_path,
    get_runtime_dir,
    get_sanitized_env,
    get_status_path,
    get_work_dir,
    group_chunks_into_sentences,
    invalidate_theme_cache,
    load_spoken_history,
    measure_audio_duration,
    parse_rate_multiplier,
    read_float_config,
    read_str_config,
    write_segment_duration,
)

ensure_runtime_symlinks()
TEMP_DIR = os.environ.get('TMPDIR', '/tmp')
RUNTIME_DIR = get_runtime_dir()
WORK_DIR = get_work_dir()
MPV_SOCKET = get_mpv_socket_path()
MPV_OWNER_FILE = get_mpv_owner_path()
MPV_PID_FILE = get_mpv_pid_path()
PID_FILE = get_pid_path()
STATUS_FILE = get_status_path()
QUEUE_FILE = get_queue_path()
QUEUE_MODE_FILE = get_queue_mode_path()
POSITIONS_FILE = os.path.join(CONFIG_DIR, 'ui_positions.json')

# ── Lucide SVG Paths (matching obsidian-edge-tts icons) ───────────────────────

LUCIDE_SVGS: Dict[str, str] = {
    'play': '<polygon points="6 3 20 12 6 21 6 3" fill="{color}" stroke="{color}" stroke-width="1.8" stroke-linejoin="round"/>',
    'pause': '<rect x="6" y="4" width="4" height="16" rx="1" fill="{color}"/><rect x="14" y="4" width="4" height="16" rx="1" fill="{color}"/>',
    'square': '<rect x="5" y="5" width="14" height="14" rx="2" fill="{color}"/>',
    'rotate-ccw': (
        '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M3 3v5h5" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'rotate-cw': (
        '<path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M21 3v5h-5" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'x': '<path d="M18 6 6 18M6 6l12 12" stroke="{color}" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    'list-music': (
        '<path d="M21 15V6M18.5 18a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5ZM12 12H3M16 6H3M12 18H3" '
        'stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'plus': '<path d="M12 5v14M5 12h14" stroke="{color}" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    'trash-2': (
        '<path d="M3 6h18M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2M10 11v6M14 11v6" '
        'stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'repeat': (
        '<path d="m17 2 4 4-4 4" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M3 11v-1a4 4 0 0 1 4-4h14" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="m7 22-4-4 4-4" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M21 13v1a4 4 0 0 1-4 4H3" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'scroll-text': (
        '<path d="M8 21h12a2 2 0 0 0 2-2v-2H10v2a2 2 0 1 1-4 0V5a2 2 0 1 0-4 0v3h4" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M19 17V5a2 2 0 0 0-2-2H4" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M15 8h-5M15 12h-5" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'chevron-up': '<path d="m18 15-6-6-6 6" stroke="{color}" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    'chevron-down': '<path d="m6 9 6 6 6-6" stroke="{color}" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    'chevrons-up-down': (
        '<path d="m7 15 5 5 5-5" stroke="{color}" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="m7 9 5-5 5 5" stroke="{color}" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'chevron-right': '<path d="m9 18 6-6-6-6" stroke="{color}" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    'skip-back': (
        '<polygon points="19 20 9 12 19 4 19 20" fill="{color}" stroke="{color}" stroke-width="1.5" stroke-linejoin="round"/>'
        '<line x1="5" x2="5" y1="19" y2="5" stroke="{color}" stroke-width="2.2" stroke-linecap="round"/>'
    ),
    'skip-forward': (
        '<polygon points="5 4 15 12 5 20 5 4" fill="{color}" stroke="{color}" stroke-width="1.5" stroke-linejoin="round"/>'
        '<line x1="19" x2="19" y1="5" y2="19" stroke="{color}" stroke-width="2.2" stroke-linecap="round"/>'
    ),
    'volume-2': (
        '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5" fill="{color}" stroke="{color}" stroke-width="1.5" stroke-linejoin="round"/>'
        '<path d="M15.54 8.46a5 5 0 0 1 0 7.07M19.07 4.93a10 10 0 0 1 0 14.14" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round"/>'
    ),
    'download': (
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3" '
        'stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'bookmark': (
        '<path d="m19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16z" '
        'stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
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
    'check': '<path d="M20 6 9 17l-5-5" stroke="{color}" stroke-width="2.5" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    'clock': '<circle cx="12" cy="12" r="9" stroke="{color}" stroke-width="2" fill="none"/><polyline points="12 7 12 12 15 15" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round"/>',
    'loader-2': '<path d="M21 12a9 9 0 1 1-6.219-8.56" stroke="{color}" stroke-width="2.4" fill="none" stroke-linecap="round"/>',
    'alert-circle': '<circle cx="12" cy="12" r="9" stroke="{color}" stroke-width="2" fill="none"/><line x1="12" x2="12" y1="8" y2="12" stroke="{color}" stroke-width="2" stroke-linecap="round"/><line x1="12" x2="12.01" y1="16" y2="16" stroke="{color}" stroke-width="2" stroke-linecap="round"/>',
    'scan': (
        '<path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2" '
        'stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<line x1="7" x2="17" y1="12" y2="12" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
    ),
    'more-horizontal': (
        '<circle cx="12" cy="12" r="1.5" fill="{color}" stroke="{color}" stroke-width="1.5"/>'
        '<circle cx="19" cy="12" r="1.5" fill="{color}" stroke="{color}" stroke-width="1.5"/>'
        '<circle cx="5" cy="12" r="1.5" fill="{color}" stroke="{color}" stroke-width="1.5"/>'
    ),
    'subtitles': (
        '<path d="M4 5h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M7 15h4M15 15h2M7 11h2M13 11h4" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
    ),
    'layers': (
        '<polygon points="12 2 2 7 12 12 22 7 12 2" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<polyline points="2 17 12 22 22 17" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '<polyline points="2 12 12 17 22 12" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'moon': (
        '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'headphones': (
        '<path d="M3 14h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-7a9 9 0 0 1 18 0v7a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    'folder-open': (
        '<path d="m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2" stroke="{color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
}

_ICON_CACHE: Dict[Tuple[str, str, int], QIcon] = {}


def play_haptic_click() -> None:
    """Haptic feedback sound completely removed as per user preference."""
    pass


def lucide_pixmap(name: str, color: str = '#F3F4F6', size: int = 18) -> QPixmap:
    body = LUCIDE_SVGS.get(name, LUCIDE_SVGS['play']).format(color=color)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 24 24">{body}</svg>'
    renderer = QSvgRenderer(QByteArray(svg.encode('utf-8')))
    px = QPixmap(size * 2, size * 2)
    px.fill(QColor(0, 0, 0, 0))
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, size * 2, size * 2))
    painter.end()
    px.setDevicePixelRatio(2.0)
    return px


def lucide_icon(name: str, color: str = '#F3F4F6', size: int = 18) -> QIcon:
    key = (name, color, size)
    if key not in _ICON_CACHE:
        _ICON_CACHE[key] = QIcon(lucide_pixmap(name, color, size))
    return _ICON_CACHE[key]


def format_time(seconds: float) -> str:
    if seconds is None or seconds < 0 or seconds == float('inf'):
        return '0:00'
    total = int(round(seconds))
    if total >= 3600:
        hrs = total // 3600
        mins = (total % 3600) // 60
        secs = total % 60
        return f'{hrs}:{mins:02d}:{secs:02d}'
    mins = total // 60
    secs = total % 60
    return f'{mins}:{secs:02d}'


def format_duration_with_speed(seconds: float, speed: float = 1.0) -> str:
    """Format total audio duration, appending speed-adjusted finish time in parentheses
    when playback speed differs from 1.0x (e.g., `2:00 (1:00)` at `2.0x`)."""
    base = format_time(seconds)
    if seconds is None or seconds <= 0 or seconds == float('inf'):
        return base
    try:
        spd = float(speed)
    except (TypeError, ValueError):
        spd = 1.0
    if spd <= 0.0 or abs(spd - 1.0) < 0.01:
        return base
    adjusted = seconds / spd
    return f'{base} ({format_time(adjusted)})'


def format_duration_with_speed_html(seconds: float, speed: float = 1.0, theme: str = 'dark') -> str:
    """Format total duration with a subtle color cue on the parenthesized speed-adjusted
    finish time (indigo/emerald tint when faster >1.0x, amber when slower <1.0x)."""
    base = format_time(seconds)
    if seconds is None or seconds <= 0 or seconds == float('inf'):
        return base
    try:
        spd = float(speed)
    except (TypeError, ValueError):
        spd = 1.0
    if spd <= 0.0 or abs(spd - 1.0) < 0.01:
        return base
    adj_str = format_time(seconds / spd)
    is_light = (theme == 'light')
    if spd > 1.0:
        tint = '#4F46E5' if is_light else '#818CF8'
    else:
        tint = '#D97706' if is_light else '#F59E0B'
    return f'{base} <span style="color: {tint}; font-weight: 600;">({adj_str})</span>'


def load_ui_positions() -> dict:
    try:
        with open(POSITIONS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def save_ui_position(key: str, x: int, y: int) -> None:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    data = load_ui_positions()
    entry = dict(data.get(key) or {}) if isinstance(data.get(key), dict) else {}
    entry['x'] = int(x)
    entry['y'] = int(y)
    data[key] = entry
    tmp = POSITIONS_FILE + '.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, POSITIONS_FILE)
    except Exception:
        pass


def save_ui_size(key: str, w: int, h: int) -> None:
    """Persist custom window dimensions (width, height) in ui_positions.json."""
    os.makedirs(CONFIG_DIR, exist_ok=True)
    data = load_ui_positions()
    entry = dict(data.get(key) or {}) if isinstance(data.get(key), dict) else {}
    entry['w'] = int(w)
    entry['h'] = int(h)
    data[key] = entry
    tmp = POSITIONS_FILE + '.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, POSITIONS_FILE)
    except Exception:
        pass


def load_ui_size(key: str, default_w: int, default_h: int) -> Tuple[int, int]:
    """Load saved window dimensions (w, h) from ui_positions.json with safe fallback."""
    entry = load_ui_positions().get(key)
    if isinstance(entry, dict) and isinstance(entry.get('w'), int) and isinstance(entry.get('h'), int):
        return (max(260, entry['w']), max(160, entry['h']))
    return (default_w, default_h)


def detect_resize_edges(widget: QWidget, pos: QPoint, margin: int = 8) -> Qt.Edge:
    """Return Qt.Edge flags for 8-edge frameless resizing near widget borders."""
    edges = Qt.Edge(0)
    x, y = pos.x(), pos.y()
    w, h = widget.width(), widget.height()
    if x <= margin:
        edges |= Qt.Edge.LeftEdge
    elif x >= w - margin:
        edges |= Qt.Edge.RightEdge
    if y <= margin:
        edges |= Qt.Edge.TopEdge
    elif y >= h - margin:
        edges |= Qt.Edge.BottomEdge
    return edges


def cursor_for_edges(edges: Qt.Edge) -> Qt.CursorShape:
    """Map Qt.Edge flags to the appropriate resize cursor."""
    left = bool(edges & Qt.Edge.LeftEdge)
    right = bool(edges & Qt.Edge.RightEdge)
    top = bool(edges & Qt.Edge.TopEdge)
    bottom = bool(edges & Qt.Edge.BottomEdge)
    if (left and top) or (right and bottom):
        return Qt.CursorShape.SizeFDiagCursor
    if (right and top) or (left and bottom):
        return Qt.CursorShape.SizeBDiagCursor
    if left or right:
        return Qt.CursorShape.SizeHorCursor
    if top or bottom:
        return Qt.CursorShape.SizeVerCursor
    return Qt.CursorShape.ArrowCursor


def read_bool_config(filename: str, default: bool = True) -> bool:
    try:
        with open(os.path.join(CONFIG_DIR, filename), 'r', encoding='utf-8') as f:
            val = f.read().strip().lower()
        return val in ('yes', 'true', '1', 'on')
    except Exception:
        return default


def read_float_config(filename: str, default: float = 1.0) -> float:
    try:
        with open(os.path.join(CONFIG_DIR, filename), 'r', encoding='utf-8') as f:
            return max(0.25, min(3.0, float(f.read().strip())))
    except Exception:
        return default


def write_config(filename: str, value: str) -> None:
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(os.path.join(CONFIG_DIR, filename), 'w', encoding='utf-8') as f:
            f.write(str(value).strip() + '\n')
    except Exception:
        pass


def _get_scrollbar_qss(theme: str = 'dark') -> str:
    """Return sleek thin 6px dark or light QScrollBar CSS so native white scrollbars never appear."""
    if theme == 'light':
        handle = 'rgba(100, 116, 139, 0.35)'
        hover = 'rgba(71, 85, 105, 0.58)'
    else:
        handle = 'rgba(148, 163, 184, 0.32)'
        hover = 'rgba(148, 163, 184, 0.58)'
    return f"""
        QScrollBar:vertical {{
            background: transparent;
            width: 6px;
            margin: 2px 1px 2px 1px;
        }}
        QScrollBar::handle:vertical {{
            background: {handle};
            border-radius: 3px;
            min-height: 24px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: {hover};
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0px;
            background: none;
        }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
            background: none;
        }}
        QScrollBar:horizontal {{
            background: transparent;
            height: 6px;
            margin: 1px 2px 1px 2px;
        }}
        QScrollBar::handle:horizontal {{
            background: {handle};
            border-radius: 3px;
            min-width: 24px;
        }}
        QScrollBar::handle:horizontal:hover {{
            background: {hover};
        }}
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
            width: 0px;
            background: none;
        }}
        QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
            background: none;
        }}
    """


def get_player_hud_stylesheet(theme: str = 'dark') -> str:
    """Return dark or light stylesheet for FloatingPlayerWindow based on active theme."""
    sb_qss = _get_scrollbar_qss(theme)
    if theme == 'light':
        return """
            #playerDeck {
                background-color: #FFFFFF;
                border: 1px solid rgba(0, 0, 0, 0.14);
                border-radius: 10px;
            }
            #statusDot {
                color: #10B981;
                font-size: 11px;
                padding-right: 2px;
            }
            #playerTitle {
                color: #1E293B;
                font-size: 12px;
                font-weight: 600;
            }
            #speedPill {
                background-color: #EEF2FF;
                color: #4338CA;
                border: 1px solid rgba(99, 102, 241, 0.45);
                border-radius: 6px;
                font-size: 10.5px;
                font-weight: 700;
                padding: 0px 6px;
                min-height: 22px;
                max-height: 22px;
                min-width: 48px;
                max-width: 68px;
            }
            #speedPill:hover {
                background-color: #E0E7FF;
                border-color: #6366F1;
                color: #312E81;
            }
            #modeTag {
                color: #64748B;
                font-size: 11px;
                font-weight: 500;
            }
            #toolsDrawer {
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 7px;
                margin-top: 2px;
                margin-bottom: 2px;
            }
            #dockedPanel {
                background-color: transparent;
                border-top: 1px solid rgba(0, 0, 0, 0.08);
            }
            QPushButton.dockTabBtn {
                font-size: 11px;
                font-weight: 500;
                padding: 3px 10px;
                border-radius: 6px;
                background: transparent;
                color: #475569;
                border: 1px solid transparent;
            }
            QPushButton.dockTabBtn:hover {
                background: rgba(99, 102, 241, 0.10);
                color: #0F172A;
            }
            QPushButton.dockTabBtn:checked {
                background: #4F46E5;
                color: #FFFFFF;
                font-weight: 600;
            }
            QPushButton.utilBtn {
                background-color: transparent;
                border: 1px solid transparent;
                border-radius: 6px;
                min-width: 22px;
                max-width: 22px;
                min-height: 22px;
                max-height: 22px;
                padding: 0px;
            }
            QPushButton.utilBtn:hover {
                background-color: rgba(0, 0, 0, 0.06);
                border-color: rgba(0, 0, 0, 0.10);
            }
            QPushButton.utilBtn:checked {
                background-color: rgba(99, 102, 241, 0.15);
                border-color: #6366F1;
            }
            QPushButton.utilBtnComfortable {
                background-color: #F1F5F9;
                border: 1px solid rgba(0, 0, 0, 0.10);
                border-radius: 6px;
                min-width: 0px;
                min-height: 22px;
                max-height: 22px;
                padding: 0px 7px;
                font-size: 10.5px;
                font-weight: 600;
                color: #334155;
            }
            QPushButton.utilBtnComfortable:hover {
                background-color: #E2E8F0;
                border-color: #6366F1;
                color: #1E293B;
            }
            QPushButton.utilBtnComfortable:checked {
                background-color: rgba(99, 102, 241, 0.18);
                border-color: #6366F1;
                color: #4338CA;
            }
            #queueBanner {
                background-color: rgba(99, 102, 241, 0.10);
                color: #4338CA;
                border-radius: 5px;
                padding: 2px 6px;
                font-size: 11px;
                font-weight: 600;
            }
            #timeLabel {
                color: #475569;
                font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
                font-size: 11px;
                font-weight: 500;
                min-width: 32px;
            }
            #seekSlider {
                background: transparent;
                min-height: 18px;
                max-height: 18px;
            }
            #stateHint {
                color: #64748B;
                font-size: 11px;
                font-weight: 500;
                min-width: 68px;
            }
            #statusLed {
                min-width: 9px;
                max-width: 9px;
                min-height: 9px;
                max-height: 9px;
                border-radius: 4px;
                background-color: #10B981;
                border: 1px solid rgba(0, 0, 0, 0.20);
            }
            #transportSecondaryBtn {
                background-color: #F8FAFC;
                border: 1px solid rgba(0, 0, 0, 0.10);
                border-radius: 6px;
                min-width: 26px;
                max-width: 30px;
                min-height: 24px;
                max-height: 24px;
                padding: 0px;
                font-size: 10px;
                font-weight: 700;
                color: #334155;
            }
            #transportSecondaryBtn:hover {
                background-color: #F1F5F9;
                border-color: rgba(0, 0, 0, 0.18);
            }
            #transportSecondaryBtn:disabled {
                color: #94A3B8;
                background-color: #F1F5F9;
                border-color: rgba(0, 0, 0, 0.05);
            }
            #transportNavBtn {
                background-color: #F8FAFC;
                border: 1px solid rgba(0, 0, 0, 0.10);
                border-radius: 6px;
                min-width: 24px;
                max-width: 26px;
                min-height: 24px;
                max-height: 24px;
                padding: 0px;
            }
            #transportNavBtn:hover {
                background-color: #F1F5F9;
                border-color: rgba(0, 0, 0, 0.18);
            }
            #transportNavBtn:disabled {
                color: #94A3B8;
                background-color: #F1F5F9;
                border-color: rgba(0, 0, 0, 0.05);
            }
            #transportHeroBtn {
                background-color: #6366F1;
                border: 1px solid #4F46E5;
                border-radius: 13px;
                min-width: 30px;
                max-width: 30px;
                min-height: 26px;
                max-height: 26px;
                padding: 0px;
            }
            #transportHeroBtn:hover {
                background-color: #4F46E5;
            }
            #transportStopBtn {
                background-color: rgba(244, 63, 94, 0.10);
                border: 1px solid rgba(244, 63, 94, 0.25);
                border-radius: 6px;
                min-width: 24px;
                max-width: 26px;
                min-height: 24px;
                max-height: 24px;
                padding: 0px;
            }
            #transportStopBtn:hover {
                background-color: rgba(244, 63, 94, 0.20);
                border-color: #F43F5E;
            }
            #chunkBox {
                background-color: #F8FAFC;
                border: 1px solid rgba(0, 0, 0, 0.08);
                border-radius: 8px;
            }
            #chunkPhaseText {
                color: #475569;
                font-size: 11px;
                font-weight: 500;
            }
            #chunkPctText {
                color: #4338CA;
                font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
                font-size: 11px;
                font-weight: 600;
            }
            #chunkBarBg {
                background-color: #E2E8F0;
                border-radius: 2px;
            }
            #chunkBarFill {
                background-color: #6366F1;
                border-radius: 2px;
            }
            QLabel.chunkPillPending {
                background-color: #F1F5F9;
                color: #64748B;
                border: 1px solid rgba(0, 0, 0, 0.08);
                border-radius: 4px;
                font-size: 10px;
                font-weight: 600;
                padding: 1px 5px;
            }
            QLabel.chunkPillProcessing {
                background-color: rgba(99, 102, 241, 0.15);
                color: #4338CA;
                border: 1px solid #6366F1;
                border-radius: 4px;
                font-size: 10px;
                font-weight: 600;
                padding: 1px 5px;
            }
            QLabel.chunkPillCompleted {
                background-color: rgba(16, 185, 129, 0.14);
                color: #059669;
                border: 1px solid rgba(16, 185, 129, 0.35);
                border-radius: 4px;
                font-size: 10px;
                font-weight: 600;
                padding: 1px 5px;
            }
            QLabel.chunkPillFailed {
                background-color: rgba(244, 63, 94, 0.12);
                color: #E11D48;
                border: 1px solid rgba(244, 63, 94, 0.35);
                border-radius: 4px;
                font-size: 10px;
                font-weight: 600;
                padding: 1px 5px;
            }
            #transcriptBox {
                background-color: #F8FAFC;
                border: 1px solid rgba(0, 0, 0, 0.08);
                border-radius: 8px;
            }
            #transcriptHeader {
                color: #4338CA;
                font-size: 10px;
                font-weight: 600;
            }
            #hotkeyHint {
                color: #94A3B8;
                font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
                font-size: 9px;
            }
            #transcriptScroll, #transcriptListWidget {
                background: transparent;
                border: none;
            }
            QFrame.transcriptRow {
                background-color: #F1F5F9;
                border: 1px solid rgba(0, 0, 0, 0.06);
                border-radius: 6px;
            }
            QFrame.transcriptRow:hover {
                background-color: #E2E8F0;
                border-color: rgba(0, 0, 0, 0.12);
            }
            QFrame.transcriptRowActive {
                background-color: rgba(99, 102, 241, 0.12);
                border: 1px solid #6366F1;
                border-radius: 6px;
            }
            QLabel.transcriptText {
                color: #334155;
                font-size: 11px;
            }
            QLabel.transcriptTextActive {
                color: #0F172A;
                font-size: 11px;
                font-weight: 600;
            }
            QMenu {
                background-color: #FFFFFF;
                color: #1E293B;
                border: 1px solid rgba(0, 0, 0, 0.12);
                border-radius: 8px;
                padding: 4px;
            }
            QMenu::item {
                padding: 5px 16px;
                border-radius: 4px;
                font-size: 11px;
                color: #1E293B;
            }
            QMenu::item:selected {
                background-color: #6366F1;
                color: #FFFFFF;
            }
        """ + sb_qss

    # Default Dark (Studio Obsidian Slate)
    return """
        #playerDeck {
            background-color: #16181E;
            border: 1px solid rgba(255, 255, 255, 0.10);
            border-radius: 10px;
        }
        #statusDot {
            color: #10B981;
            font-size: 11px;
            padding-right: 2px;
        }
        #playerTitle {
            color: #F3F4F6;
            font-size: 12px;
            font-weight: 600;
        }
        #speedPill {
            background-color: #1E212B;
            color: #A5B4FC;
            border: 1px solid rgba(99, 102, 241, 0.45);
            border-radius: 6px;
            font-size: 10.5px;
            font-weight: 700;
            padding: 0px 6px;
            min-height: 22px;
            max-height: 22px;
            min-width: 48px;
            max-width: 68px;
        }
        #speedPill:hover {
            background-color: rgba(99, 102, 241, 0.28);
            border-color: #818CF8;
            color: #FFFFFF;
        }
        #modeTag {
            color: #94A3B8;
            font-size: 11px;
            font-weight: 500;
        }
        #toolsDrawer {
            background-color: rgba(30, 33, 43, 0.7);
            border: 1px solid rgba(255, 255, 255, 0.08);
            border-radius: 7px;
            margin-top: 2px;
            margin-bottom: 2px;
        }
        #dockedPanel {
            background-color: transparent;
            border-top: 1px solid rgba(255, 255, 255, 0.08);
        }
        QPushButton.dockTabBtn {
            font-size: 11px;
            font-weight: 500;
            padding: 3px 10px;
            border-radius: 6px;
            background: transparent;
            color: #9CA3AF;
            border: 1px solid transparent;
        }
        QPushButton.dockTabBtn:hover {
            background: rgba(99, 102, 241, 0.14);
            color: #F3F4F6;
        }
        QPushButton.dockTabBtn:checked {
            background: #4F46E5;
            color: #FFFFFF;
            font-weight: 600;
        }
        QPushButton.utilBtn {
            background-color: transparent;
            border: 1px solid transparent;
            border-radius: 6px;
            min-width: 22px;
            max-width: 22px;
            min-height: 22px;
            max-height: 22px;
            padding: 0px;
        }
        QPushButton.utilBtn:hover {
            background-color: rgba(255, 255, 255, 0.09);
            border-color: rgba(255, 255, 255, 0.12);
        }
        QPushButton.utilBtn:checked {
            background-color: rgba(99, 102, 241, 0.25);
            border-color: #6366F1;
        }
        QPushButton.utilBtnComfortable {
            background-color: rgba(255, 255, 255, 0.06);
            border: 1px solid rgba(255, 255, 255, 0.10);
            border-radius: 6px;
            min-width: 0px;
            min-height: 22px;
            max-height: 22px;
            padding: 0px 7px;
            font-size: 10.5px;
            font-weight: 600;
            color: #E2E8F0;
        }
        QPushButton.utilBtnComfortable:hover {
            background-color: rgba(255, 255, 255, 0.12);
            border-color: #818CF8;
            color: #FFFFFF;
        }
        QPushButton.utilBtnComfortable:checked {
            background-color: rgba(99, 102, 241, 0.35);
            border-color: #6366F1;
            color: #FFFFFF;
        }
        #queueBanner {
            background-color: rgba(99, 102, 241, 0.12);
            color: #A5B4FC;
            border-radius: 5px;
            padding: 2px 6px;
            font-size: 11px;
            font-weight: 500;
        }
        #timeLabel {
            color: #9CA3AF;
            font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
            font-size: 11px;
            font-weight: 500;
            min-width: 32px;
        }
        #seekSlider {
            background: transparent;
            min-height: 18px;
            max-height: 18px;
        }
        #stateHint {
            color: #6B7280;
            font-size: 11px;
            font-weight: 500;
            min-width: 68px;
        }
        #statusLed {
            min-width: 9px;
            max-width: 9px;
            min-height: 9px;
            max-height: 9px;
            border-radius: 4px;
            background-color: #10B981;
            border: 1px solid rgba(255, 255, 255, 0.25);
        }
        #transportSecondaryBtn {
            background-color: #1E212B;
            border: 1px solid rgba(255, 255, 255, 0.08);
            border-radius: 6px;
            min-width: 26px;
            max-width: 30px;
            min-height: 24px;
            max-height: 24px;
            padding: 0px;
            font-size: 10px;
            font-weight: 700;
            color: #E2E8F0;
        }
        #transportSecondaryBtn:hover {
            background-color: #282C3A;
            border-color: rgba(255, 255, 255, 0.18);
        }
        #transportSecondaryBtn:disabled {
            color: #4B5563;
            background-color: #15171F;
            border-color: rgba(255, 255, 255, 0.04);
        }
        #transportNavBtn {
            background-color: #1E212B;
            border: 1px solid rgba(255, 255, 255, 0.08);
            border-radius: 6px;
            min-width: 24px;
            max-width: 26px;
            min-height: 24px;
            max-height: 24px;
            padding: 0px;
        }
        #transportNavBtn:hover {
            background-color: #282C3A;
            border-color: rgba(255, 255, 255, 0.18);
        }
        #transportNavBtn:disabled {
            color: #4B5563;
            background-color: #15171F;
            border-color: rgba(255, 255, 255, 0.04);
        }
        #transportHeroBtn {
            background-color: #6366F1;
            border: 1px solid #818CF8;
            border-radius: 13px;
            min-width: 30px;
            max-width: 30px;
            min-height: 26px;
            max-height: 26px;
            padding: 0px;
        }
        #transportHeroBtn:hover {
            background-color: #818CF8;
        }
        #transportStopBtn {
            background-color: rgba(244, 63, 94, 0.12);
            border: 1px solid rgba(244, 63, 94, 0.28);
            border-radius: 6px;
            min-width: 24px;
            max-width: 26px;
            min-height: 24px;
            max-height: 24px;
            padding: 0px;
        }
        #transportStopBtn:hover {
            background-color: rgba(244, 63, 94, 0.24);
            border-color: #F43F5E;
        }
        #chunkBox {
            background-color: #111318;
            border: 1px solid rgba(255, 255, 255, 0.06);
            border-radius: 8px;
        }
        #chunkPhaseText {
            color: #9CA3AF;
            font-size: 11px;
            font-weight: 500;
        }
        #chunkPctText {
            color: #818CF8;
            font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
            font-size: 11px;
            font-weight: 600;
        }
        #chunkBarBg {
            background-color: #1E212B;
            border-radius: 2px;
        }
        #chunkBarFill {
            background-color: #6366F1;
            border-radius: 2px;
        }
        QLabel.chunkPillPending {
            background-color: #1C1F28;
            color: #6B7280;
            border: 1px solid rgba(255, 255, 255, 0.06);
            border-radius: 4px;
            font-size: 10px;
            font-weight: 600;
            padding: 1px 5px;
        }
        QLabel.chunkPillProcessing {
            background-color: rgba(99, 102, 241, 0.22);
            color: #A5B4FC;
            border: 1px solid #6366F1;
            border-radius: 4px;
            font-size: 10px;
            font-weight: 600;
            padding: 1px 5px;
        }
        QLabel.chunkPillCompleted {
            background-color: rgba(16, 185, 129, 0.16);
            color: #34D399;
            border: 1px solid rgba(16, 185, 129, 0.40);
            border-radius: 4px;
            font-size: 10px;
            font-weight: 600;
            padding: 1px 5px;
        }
        QLabel.chunkPillFailed {
            background-color: rgba(244, 63, 94, 0.18);
            color: #FB7185;
            border: 1px solid rgba(244, 63, 94, 0.45);
            border-radius: 4px;
            font-size: 10px;
            font-weight: 600;
            padding: 1px 5px;
        }
        #transcriptBox {
            background-color: #111318;
            border: 1px solid rgba(255, 255, 255, 0.07);
            border-radius: 8px;
        }
        #transcriptHeader {
            color: #A5B4FC;
            font-size: 10px;
            font-weight: 600;
        }
        #hotkeyHint {
            color: #6B7280;
            font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
            font-size: 9px;
        }
        #transcriptScroll, #transcriptListWidget {
            background: transparent;
            border: none;
        }
        QFrame.transcriptRow {
            background-color: #181B24;
            border: 1px solid rgba(255, 255, 255, 0.05);
            border-radius: 6px;
        }
        QFrame.transcriptRow:hover {
            background-color: #222634;
            border-color: rgba(255, 255, 255, 0.14);
        }
        QFrame.transcriptRowActive {
            background-color: rgba(99, 102, 241, 0.18);
            border: 1px solid #6366F1;
            border-radius: 6px;
        }
        QLabel.transcriptText {
            color: #D1D5DB;
            font-size: 11px;
        }
        QLabel.transcriptTextActive {
            color: #FFFFFF;
            font-size: 11px;
            font-weight: 600;
        }
        QMenu {
            background-color: #16181E;
            color: #F3F4F6;
            border: 1px solid rgba(255, 255, 255, 0.12);
            border-radius: 8px;
            padding: 4px;
        }
        QMenu::item {
            padding: 5px 16px;
            border-radius: 4px;
            font-size: 11px;
            color: #F3F4F6;
        }
        QMenu::item:selected {
            background-color: #6366F1;
            color: #FFFFFF;
        }
    """ + sb_qss


def get_transcript_stylesheet(theme: str = 'dark', docked: bool = False) -> str:
    """Return dark or light stylesheet for LiveTranscriptWindow companion window."""
    sb_qss = _get_scrollbar_qss(theme)
    if theme == 'light':
        card_rule = (
            "#transcriptCard { background: transparent; border: none; border-radius: 0px; }"
            if docked else
            "#transcriptCard { background-color: #FFFFFF; border: 1px solid rgba(0, 0, 0, 0.14); border-radius: 12px; }"
        )
        hdr_rule = (
            "#transcriptHeader { background: transparent; border: none; border-bottom: 1px solid rgba(0, 0, 0, 0.06); }"
            if docked else
            "#transcriptHeader { background-color: #F8FAFC; border-top-left-radius: 11px; border-top-right-radius: 11px; border-bottom: 1px solid rgba(0, 0, 0, 0.08); }"
        )
        return f"""
            {card_rule}
            {hdr_rule}
            #transcriptHeaderTitle {{
                color: #1E293B;
                font-size: 12px;
                font-weight: 600;
            }}
            #transcriptCountBadge {{
                background-color: rgba(99, 102, 241, 0.15);
                color: #4338CA;
                font-size: 10.5px;
                font-weight: 600;
                padding: 1px 6px;
                border-radius: 8px;
            }}
            #transcriptSearch {{
                background-color: #F1F5F9;
                border: 1px solid rgba(0, 0, 0, 0.10);
                border-radius: 6px;
                color: #1E293B;
                font-size: 11px;
                padding: 2px 8px;
            }}
            #transcriptSearch:focus {{
                border-color: #6366F1;
                background-color: #FFFFFF;
            }}
            QPushButton.transcriptMiniBtn {{
                background-color: #F1F5F9;
                border: 1px solid rgba(0, 0, 0, 0.08);
                border-radius: 5px;
                min-width: 22px;
                max-width: 22px;
                min-height: 22px;
                max-height: 22px;
                padding: 0px;
            }}
            QPushButton.transcriptMiniBtn:hover {{
                background-color: #E2E8F0;
                border-color: rgba(0, 0, 0, 0.15);
            }}
            #transcriptScroll, #transcriptListWidget {{
                background: transparent;
                border: none;
            }}
            QFrame.transcriptRow {{
                background-color: #F8FAFC;
                border: 1px solid rgba(0, 0, 0, 0.07);
                border-radius: 6px;
            }}
            QFrame.transcriptRow:hover {{
                background-color: #F1F5F9;
                border-color: rgba(99, 102, 241, 0.35);
            }}
            QFrame.transcriptRowActive {{
                background-color: rgba(99, 102, 241, 0.10);
                border: 1.5px solid #6366F1;
                border-radius: 6px;
            }}
            QLabel.transcriptText {{
                color: #334155;
                font-size: 11px;
            }}
            QLabel.transcriptTextActive {{
                color: #0F172A;
                font-size: 11px;
                font-weight: 600;
            }}
        """ + sb_qss
    card_rule = (
        "#transcriptCard { background: transparent; border: none; border-radius: 0px; }"
        if docked else
        "#transcriptCard { background-color: #16181E; border: 1px solid rgba(255, 255, 255, 0.10); border-radius: 12px; }"
    )
    hdr_rule = (
        "#transcriptHeader { background: transparent; border: none; border-bottom: 1px solid rgba(255, 255, 255, 0.06); }"
        if docked else
        "#transcriptHeader { background-color: #1A1D26; border-top-left-radius: 11px; border-top-right-radius: 11px; border-bottom: 1px solid rgba(255, 255, 255, 0.08); }"
    )
    return f"""
        {card_rule}
        {hdr_rule}
        #transcriptHeaderTitle {{
            color: #F3F4F6;
            font-size: 12px;
            font-weight: 600;
        }}
        #transcriptCountBadge {{
            background-color: rgba(99, 102, 241, 0.20);
            color: #A5B4FC;
            font-size: 10.5px;
            font-weight: 600;
            padding: 1px 6px;
            border-radius: 8px;
        }}
        #transcriptSearch {{
            background-color: #1E212B;
            border: 1px solid rgba(255, 255, 255, 0.10);
            border-radius: 6px;
            color: #F3F4F6;
            font-size: 11px;
            padding: 2px 8px;
        }}
        #transcriptSearch:focus {{
            border-color: #6366F1;
            background-color: #181A22;
        }}
        QPushButton.transcriptMiniBtn {{
            background-color: #1E212B;
            border: 1px solid rgba(255, 255, 255, 0.08);
            border-radius: 5px;
            min-width: 22px;
            max-width: 22px;
            min-height: 22px;
            max-height: 22px;
            padding: 0px;
        }}
        QPushButton.transcriptMiniBtn:hover {{
            background-color: rgba(255, 255, 255, 0.12);
            border-color: rgba(255, 255, 255, 0.18);
        }}
        #transcriptScroll, #transcriptListWidget {{
            background: transparent;
            border: none;
        }}
        QFrame.transcriptRow {{
            background-color: #181B24;
            border: 1px solid rgba(255, 255, 255, 0.05);
            border-radius: 6px;
        }}
        QFrame.transcriptRow:hover {{
            background-color: #222634;
            border-color: rgba(99, 102, 241, 0.45);
        }}
        QFrame.transcriptRowActive {{
            background-color: rgba(99, 102, 241, 0.20);
            border: 1.5px solid #6366F1;
            border-radius: 6px;
        }}
        QLabel.transcriptText {{
            color: #D1D5DB;
            font-size: 11px;
        }}
        QLabel.transcriptTextActive {{
            color: #FFFFFF;
            font-size: 11px;
            font-weight: 600;
        }}
    """ + sb_qss


def get_subtitles_stylesheet(bg_rgba: str = 'rgba(10, 12, 16, 0.88)', text_color: str = '#FFFFFF', font_size_pt: int = 16) -> str:
    """Return CSS for SubtitlesWindow / ClosedCaptionsOverlay."""
    return f"""
        #subtitlesCard {{
            background-color: {bg_rgba};
            border: 1px solid rgba(255, 255, 255, 0.12);
            border-radius: 10px;
        }}
        #subtitlesText {{
            color: {text_color};
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            font-size: {font_size_pt}pt;
            font-weight: 600;
        }}
    """


def get_queue_stylesheet(theme: str = 'dark', docked: bool = False) -> str:
    """Return dark or light stylesheet for QueueManagerWindow based on active theme."""
    sb_qss = _get_scrollbar_qss(theme)
    if theme == 'light':
        card_rule = (
            "#queueCard { background-color: #FFFFFF; border: none; border-radius: 0px; }"
            if docked else
            "#queueCard { background-color: #FFFFFF; border: 1px solid rgba(0, 0, 0, 0.14); border-radius: 12px; }"
        )
        hdr_rule = (
            "#queueHeader { background: transparent; border: none; border-bottom: 1px solid rgba(0, 0, 0, 0.06); }"
            if docked else
            "#queueHeader { background-color: #F8FAFC; border-top-left-radius: 11px; border-top-right-radius: 11px; border-bottom: 1px solid rgba(0, 0, 0, 0.08); }"
        )
        return f"""
            {card_rule}
            {hdr_rule}
            #queueHeaderTitle {{
                color: #1E293B;
                font-size: 12px;
                font-weight: 600;
            }}
            #queueCountBadge {{
                background-color: rgba(99, 102, 241, 0.15);
                color: #4338CA;
                font-size: 10.5px;
                font-weight: 600;
                padding: 1px 6px;
                border-radius: 8px;
            }}
            QPushButton.queueMiniBtn {{
                background-color: #F1F5F9;
                border: 1px solid rgba(0, 0, 0, 0.08);
                border-radius: 5px;
                min-width: 22px;
                max-width: 22px;
                min-height: 22px;
                max-height: 22px;
                padding: 0px;
            }}
            QPushButton.queueMiniBtn:hover {{
                background-color: #E2E8F0;
                border-color: rgba(0, 0, 0, 0.15);
            }}
            QPushButton.queueMiniBtn:checked, QPushButton.queueMiniBtnAccent {{
                background-color: #6366F1;
                border-color: #4F46E5;
            }}
            QPushButton.queueMiniBtnAccent:hover {{
                background-color: #4F46E5;
            }}
            #queueScroll, #queueListContainer {{
                background: transparent;
                border: none;
            }}
            QFrame.queueItem {{
                background-color: #F8FAFC;
                border: 1px solid rgba(0, 0, 0, 0.08);
                border-radius: 8px;
            }}
            QFrame.queueItem:hover {{
                background-color: #F1F5F9;
                border-color: rgba(0, 0, 0, 0.16);
            }}
            QFrame.queueItemPlaying {{
                background-color: rgba(99, 102, 241, 0.10);
                border: 1.5px solid #6366F1;
                border-radius: 8px;
            }}
            QLabel.queueBadge {{
                background-color: #E2E8F0;
                color: #475569;
                font-size: 11px;
                font-weight: 600;
                border-radius: 12px;
                min-width: 24px;
                max-width: 24px;
                min-height: 24px;
                max-height: 24px;
            }}
            QLabel.queueBadgePlaying {{
                background-color: #6366F1;
                color: #FFFFFF;
                border-radius: 12px;
                min-width: 24px;
                max-width: 24px;
                min-height: 24px;
                max-height: 24px;
            }}
            QLabel.queueItemTitle {{
                color: #1E293B;
                font-size: 12px;
            }}
            QLabel.queueItemTitlePlaying {{
                color: #4338CA;
                font-size: 12px;
                font-weight: 600;
            }}
            QLabel.queueEmptyTitle {{
                color: #1E293B;
                font-weight: 600;
                font-size: 12px;
            }}
            QLabel.queueEmptySub {{
                color: #64748B;
                font-size: 11px;
            }}
        """ + sb_qss

    # Default Dark
    card_rule = (
        "#queueCard { background-color: #16181E; border: none; border-radius: 0px; }"
        if docked else
        "#queueCard { background-color: #16181E; border: 1px solid rgba(255, 255, 255, 0.10); border-radius: 12px; }"
    )
    hdr_rule = (
        "#queueHeader { background: transparent; border: none; border-bottom: 1px solid rgba(255, 255, 255, 0.06); }"
        if docked else
        "#queueHeader { background-color: #1E212B; border-top-left-radius: 11px; border-top-right-radius: 11px; border-bottom: 1px solid rgba(255, 255, 255, 0.07); }"
    )
    return f"""
        {card_rule}
        {hdr_rule}
        #queueHeaderTitle {{
            color: #F3F4F6;
            font-size: 12px;
            font-weight: 600;
        }}
        #queueCountBadge {{
            background-color: rgba(99, 102, 241, 0.20);
            color: #A5B4FC;
            font-size: 10.5px;
            font-weight: 600;
            padding: 1px 6px;
            border-radius: 8px;
        }}
        QPushButton.queueMiniBtn {{
            background-color: rgba(255, 255, 255, 0.04);
            border: 1px solid rgba(255, 255, 255, 0.08);
            border-radius: 5px;
            min-width: 22px;
            max-width: 22px;
            min-height: 22px;
            max-height: 22px;
            padding: 0px;
        }}
        QPushButton.queueMiniBtn:hover {{
            background-color: rgba(255, 255, 255, 0.12);
            border-color: rgba(255, 255, 255, 0.18);
        }}
        QPushButton.queueMiniBtn:checked, QPushButton.queueMiniBtnAccent {{
            background-color: #6366F1;
            border-color: #818CF8;
        }}
        QPushButton.queueMiniBtnAccent:hover {{
            background-color: #818CF8;
        }}
        #queueScroll, #queueListContainer {{
            background: transparent;
            border: none;
        }}
        QFrame.queueItem {{
            background-color: #1C1F28;
            border: 1px solid rgba(255, 255, 255, 0.06);
            border-radius: 8px;
        }}
        QFrame.queueItem:hover {{
            background-color: #232733;
            border-color: rgba(255, 255, 255, 0.14);
        }}
        QFrame.queueItemPlaying {{
            background-color: rgba(99, 102, 241, 0.14);
            border: 1.5px solid #6366F1;
            border-radius: 8px;
        }}
        QLabel.queueBadge {{
            background-color: #252936;
            color: #9CA3AF;
            font-size: 11px;
            font-weight: 600;
            border-radius: 12px;
            min-width: 24px;
            max-width: 24px;
            min-height: 24px;
            max-height: 24px;
        }}
        QLabel.queueBadgePlaying {{
            background-color: #6366F1;
            color: #FFFFFF;
            border-radius: 12px;
            min-width: 24px;
            max-width: 24px;
            min-height: 24px;
            max-height: 24px;
        }}
        QLabel.queueItemTitle {{
            color: #E5E7EB;
            font-size: 12px;
        }}
        QLabel.queueItemTitlePlaying {{
            color: #A5B4FC;
            font-size: 12px;
            font-weight: 600;
        }}
        QLabel.queueEmptyTitle {{
            color: #F3F4F6;
            font-weight: 600;
            font-size: 12px;
        }}
        QLabel.queueEmptySub {{
            color: #9CA3AF;
            font-size: 11px;
        }}
    """ + sb_qss


# ── Direct mpv IPC & Multi-Segment Timeline Controller ────────────────────────

class MPVTimelineController:
    """
    Manages communication with mpv via Unix domain socket and computes a unified
    timeline across all chunks in /tmp/speak-aloud-work.
    """

    def __init__(self):
        self.session_id: str = ''
        self.title: str = 'Speak a Loud'
        self.total_chunks: int = 0
        self.chunks_meta: List[dict] = []
        self.chunk_durations: List[float] = []
        self.chunk_pauses: List[float] = []
        self.chunk_statuses: List[str] = []
        self.active_segment_index: int = 0
        self.current_time: float = 0.0
        self.total_duration: float = 0.0
        self.is_playing: bool = False
        self.is_paused: bool = False
        self.is_loading: bool = False
        self.is_buffering: bool = False
        self.is_at_end: bool = False
        self.transport_state: str = 'IDLE'  # IDLE | LOADING | PLAYING | PAUSED | BUFFERING | ENDED
        # Item #9: Initialize speed from persisted config instead of hardcoded 1.0 to avoid flicker
        try:
            _init_spd = float(read_float_config('global_speed', 1.0))
            self.speed: float = round(max(0.5, min(2.5, _init_spd)), 2)
        except Exception:
            self.speed = 1.0
        self._manual_speed_locked_session: str = ''
        self.had_active_session: bool = False
        self.active_lang: str = 'en'
        self._last_applied_speed_lang: Optional[str] = None
        self._last_speed_session_id: Optional[str] = None
        self.buffered_segments: List[Tuple[float, float, str]] = []
        self.buffered_ratio: float = 0.0
        self.downloaded_ratio: float = 0.0
        self._pending_seek_target: Optional[Tuple[int, float]] = None
        self._measured_durations: Dict[Tuple[str, int, int], float] = {}
        self._ipc_sock: Optional[socket.socket] = None
        self._ipc_sock_path: str = ''
        self._ipc_lock = threading.Lock()
        self._ipc_req_id: int = 0
        self._inprocess_engine: Any = None

    def set_inprocess_engine(self, engine: Any) -> None:
        """Attach an in-process LibMPVEngine so playback runs inside tts-daemon with zero mpv subprocess."""
        self._inprocess_engine = engine
        self._ipc_buf: bytes = b''

    def _segment_pause(self, idx: int) -> float:
        if 0 <= idx < len(self.chunk_pauses) and idx < max(0, len(self.chunk_durations) - 1):
            return max(0.0, float(self.chunk_pauses[idx]))
        return 0.0

    def _segment_start_time(self, seg_idx: int) -> float:
        acc = 0.0
        limit = min(max(0, seg_idx), len(self.chunk_durations))
        for i in range(limit):
            acc += self.chunk_durations[i] + self._segment_pause(i)
        return acc

    def _close_ipc_socket(self) -> None:
        if self._ipc_sock is not None:
            try:
                self._ipc_sock.close()
            except OSError:
                pass
            self._ipc_sock = None
            self._ipc_sock_path = ''
        self._ipc_buf = b''

    def mpv_command(self, cmd: list, timeout: float = 0.15) -> Optional[dict]:
        """Item #10: Direct in-process libmpv2 call when attached, else persistent Unix IPC socket."""
        if self._inprocess_engine is not None:
            try:
                return self._inprocess_engine.command(cmd)
            except Exception:
                return None
        with self._ipc_lock:
            if not os.path.exists(MPV_SOCKET):
                self._close_ipc_socket()
                return None
            self._ipc_req_id += 1
            req_id = self._ipc_req_id
            payload = (json.dumps({'command': cmd, 'request_id': req_id}) + '\n').encode('utf-8')
            for attempt in range(2):
                try:
                    if self._ipc_sock is None or self._ipc_sock_path != MPV_SOCKET:
                        self._close_ipc_socket()
                        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                        s.settimeout(timeout)
                        s.connect(MPV_SOCKET)
                        self._ipc_sock = s
                        self._ipc_sock_path = MPV_SOCKET
                    else:
                        self._ipc_sock.settimeout(timeout)
                    self._ipc_sock.sendall(payload)
                    deadline = time.monotonic() + max(timeout, 0.02)
                    while True:
                        while b'\n' in self._ipc_buf:
                            line_b, self._ipc_buf = self._ipc_buf.split(b'\n', 1)
                            line = line_b.decode('utf-8', errors='ignore').strip()
                            if not line:
                                continue
                            try:
                                msg = json.loads(line)
                            except Exception:
                                continue
                            if not isinstance(msg, dict) or 'event' in msg:
                                continue
                            if 'request_id' in msg and msg['request_id'] != req_id:
                                continue
                            if 'error' in msg:
                                return msg
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise socket.timeout('mpv ipc reply timeout')
                        self._ipc_sock.settimeout(max(0.005, remaining))
                        chunk = self._ipc_sock.recv(4096)
                        if not chunk:
                            raise ConnectionResetError('mpv ipc closed')
                        self._ipc_buf += chunk
                except Exception:
                    self._close_ipc_socket()
                    if attempt == 1:
                        return None
            return None

    def mpv_get(self, prop: str, default=None, timeout: float = 0.15):
        res = self.mpv_command(['get_property', prop], timeout=timeout)
        if res and res.get('error') == 'success':
            return res.get('data', default)
        return default

    def _collect_existing_mpv_pids(self) -> List[int]:
        """Collect PIDs of any running mpv/tts-mpv bound to our MPV_SOCKET or recorded in MPV_PID_FILE."""
        pids: set = set()
        my_pid = os.getpid()
        if os.path.isfile(MPV_PID_FILE):
            try:
                raw = open(MPV_PID_FILE, 'r', encoding='utf-8').read().strip()
                if raw.isdigit():
                    pid = int(raw)
                    if pid != my_pid:
                        os.kill(pid, 0)
                        pids.add(pid)
            except (OSError, ValueError):
                pass
        needle = f'--input-ipc-server={MPV_SOCKET}'.encode('utf-8')
        try:
            for entry in os.listdir('/proc'):
                if not entry.isdigit():
                    continue
                pid = int(entry)
                if pid == my_pid:
                    continue
                try:
                    with open(f'/proc/{pid}/cmdline', 'rb') as fh:
                        if needle in fh.read():
                            pids.add(pid)
                except OSError:
                    continue
        except OSError:
            pass
        return sorted(pids)

    def _terminate_existing_mpv(self) -> None:
        """Stop any existing TTS mpv instance cleanly BEFORE unlinking the socket or spawning another."""
        if os.path.exists(MPV_SOCKET):
            try:
                self.mpv_command(['quit'], timeout=0.2)
            except Exception:
                pass
        self._close_ipc_socket()

        # Wait briefly for graceful IPC exit, then escalate to SIGTERM / SIGKILL
        deadline = time.monotonic() + 0.25
        while time.monotonic() < deadline:
            if not self._collect_existing_mpv_pids():
                break
            time.sleep(0.025)

        remaining = self._collect_existing_mpv_pids()
        if remaining:
            for pid in remaining:
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError:
                    pass
            term_deadline = time.monotonic() + 0.3
            while time.monotonic() < term_deadline:
                if not self._collect_existing_mpv_pids():
                    break
                time.sleep(0.025)
            for pid in self._collect_existing_mpv_pids():
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass

        paths_to_remove = (MPV_PID_FILE,) if self._inprocess_engine is not None else (MPV_SOCKET, MPV_PID_FILE)
        for path in paths_to_remove:
            try:
                if os.path.exists(path):
                    os.unlink(path)
            except OSError:
                pass

    def mpv_set(self, prop: str, value) -> bool:
        res = self.mpv_command(['set_property', prop, value])
        return bool(res and res.get('error') == 'success')

    def refresh(self, daemon_state: str) -> dict:
        """Poll workdir manifest, segment statuses, and mpv IPC for live state."""
        manifest_path = os.path.join(WORK_DIR, 'manifest.json')
        if os.path.exists(manifest_path):
            try:
                with open(manifest_path, 'r', encoding='utf-8') as f:
                    m = json.load(f)
                new_sid = m.get('session_id', '')
                if new_sid != self.session_id:
                    self.session_id = new_sid
                    self.title = m.get('title', 'Speak a Loud')
                    self.chunks_meta = m.get('chunks', [])
                    self.total_chunks = len(self.chunks_meta)
                    self.chunk_durations = [float(c.get('est_duration', 2.0)) for c in self.chunks_meta]
                    self.chunk_pauses = [
                        0.0 if idx == self.total_chunks - 1
                        else max(0.0, float(c.get('pause_after_ms', 0) or 0) / 1000.0)
                        for idx, c in enumerate(self.chunks_meta)
                    ]
                    self.chunk_statuses = ['pending'] * self.total_chunks
                    self.current_time = 0.0
                    self.is_at_end = False
                    self.is_buffering = False
                    self._pending_seek_target = None
                    self._measured_durations.clear()
                    self._manual_speed_locked_session = ''
                    self.had_active_session = True
                    logging.getLogger('tts-hud').info(
                        'Session start sid=%s chunks=%d speed=%gx locked=%s',
                        self.session_id, self.total_chunks, self.speed,
                        'yes' if self._is_speed_locked() else 'no',
                    )
            except Exception as exc:
                logging.getLogger('tts-hud').debug('Manifest load error: %s', exc)

        # Update per-chunk status and accurately measured audio durations (cached in memory + .dur)
        completed_count = 0
        failed_count = 0
        for i in range(self.total_chunks):
            pad = f'{i:03d}'
            st_file = os.path.join(WORK_DIR, f'seg_{pad}.status')
            mp3_file = os.path.join(WORK_DIR, f'seg_{pad}.mp3')
            dur_file = os.path.join(WORK_DIR, f'seg_{pad}.dur')
            st = 'pending'
            if os.path.exists(st_file):
                try:
                    with open(st_file, 'r', encoding='utf-8') as f:
                        st = f.read().strip() or 'pending'
                except Exception:
                    pass
            if os.path.exists(mp3_file):
                try:
                    stat_res = os.stat(mp3_file)
                    sz = stat_res.st_size
                    mtime_ns = stat_res.st_mtime_ns
                    if sz > 256:
                        cache_key = (mp3_file, sz, mtime_ns)
                        measured = self._measured_durations.get(cache_key)
                        if measured is None and os.path.isfile(dur_file):
                            try:
                                with open(dur_file, 'r', encoding='utf-8') as df:
                                    d_val = float(df.read().strip())
                                if d_val > 0.0:
                                    measured = d_val
                                    self._measured_durations[cache_key] = measured
                            except Exception:
                                pass
                        if measured is None:
                            measured = measure_audio_duration(mp3_file)
                            if measured is not None and measured > 0.0:
                                self._measured_durations[cache_key] = measured
                                if st == 'completed' or not os.path.isfile(dur_file):
                                    write_segment_duration(mp3_file)
                            else:
                                # Fallback for synthetic/non-audio test fixtures only
                                measured = max(0.25, sz / 6000.0)
                                self._measured_durations[cache_key] = measured
                        self.chunk_durations[i] = max(0.1, measured)
                        st = 'completed'
                except Exception:
                    pass
            if i < len(self.chunk_statuses):
                self.chunk_statuses[i] = st
            if st == 'completed':
                completed_count += 1
            elif st == 'failed':
                failed_count += 1

        self.total_duration = (
            sum(self.chunk_durations[i] + self._segment_pause(i) for i in range(len(self.chunk_durations)))
            if self.chunk_durations else 0.0
        )

        # Compute YouTube-style normalized buffered segment spans [(start_ratio, end_ratio, status), ...]
        self.buffered_segments = []
        contiguous_dur = 0.0
        contiguous_open = True
        downloaded_dur = 0.0
        if self.total_duration > 0 and self.chunk_durations:
            acc_d = 0.0
            for i, dur in enumerate(self.chunk_durations):
                slot_dur = dur + self._segment_pause(i)
                st_i = self.chunk_statuses[i] if i < len(self.chunk_statuses) else 'pending'
                s_ratio = acc_d / self.total_duration
                e_ratio = min(1.0, (acc_d + slot_dur) / self.total_duration)
                self.buffered_segments.append((s_ratio, e_ratio, st_i))
                if st_i == 'completed':
                    downloaded_dur += slot_dur
                    if contiguous_open:
                        contiguous_dur += slot_dur
                else:
                    contiguous_open = False
                acc_d += slot_dur
            self.buffered_ratio = max(0.0, min(1.0, contiguous_dur / self.total_duration))
            self.downloaded_ratio = max(0.0, min(1.0, downloaded_dur / self.total_duration))
        else:
            self.buffered_ratio = 0.0
            self.downloaded_ratio = 0.0

        # Fulfill deferred seek target if the user clicked ahead on an unbuffered chunk that is now ready
        if self._pending_seek_target is not None:
            p_seg, p_off = self._pending_seek_target
            if 0 <= p_seg < len(self.chunk_statuses) and self.chunk_statuses[p_seg] == 'completed':
                self._pending_seek_target = None
                target_t = self._segment_start_time(p_seg) + p_off
                self.seek_global(target_t)

        # Query mpv live state if in-process engine has a loaded track or socket is active
        mpv_paused = None
        if self._inprocess_engine is not None:
            if int(self.mpv_get('playlist-count', 0) or 0) > 0:
                mpv_paused = self.mpv_get('pause', None)
        elif os.path.exists(MPV_SOCKET):
            mpv_paused = self.mpv_get('pause', None)

        if mpv_paused is not None:
            self.is_loading = False
            self.is_paused = bool(mpv_paused)
            self.is_playing = not self.is_paused
            self.is_at_end = False

            pl_pos = self.mpv_get('playlist-pos', 0)
            pl_count = int(self.mpv_get('playlist-count', 0) or 0)
            t_pos = self.mpv_get('time-pos', None)
            core_idle = bool(self.mpv_get('core-idle', False))
            eof_reached = bool(self.mpv_get('eof-reached', False))
            cur_speed = self.mpv_get('speed', None)
            if cur_speed is not None:
                try:
                    mpv_spd = round(float(cur_speed), 2)
                    if abs(mpv_spd - self.speed) > 0.01:
                        logging.getLogger('tts-hud').warning(
                            'Speed synced from mpv: %gx -> %gx (sid=%s, pl_pos=%s/%s)',
                            self.speed, mpv_spd, self.session_id, pl_pos, pl_count,
                        )
                    self.speed = mpv_spd
                except Exception:
                    pass

            # Note: if silence files are interleaved in mpv playlist, map playlist filename to seg_XXX
            filename = self.mpv_get('filename', '')
            is_single_full = isinstance(filename, str) and (
                filename == 'full.mp3' or filename.endswith('/full.mp3')
            )

            # With --keep-open=yes, mpv pauses at eof-reached=True on the final segment instead of quitting.
            # NEVER treat pl_pos >= pl_count - 1 alone as EOF when total_chunks > 1, because all segments may
            # be synthesized/cached on disk before speak.sh finishes appending them to mpv's playlist!
            final_seg_name = f'seg_{self.total_chunks - 1:03d}.mp3' if self.total_chunks > 0 else ''
            is_final_seg_file = isinstance(filename, str) and (
                (final_seg_name and (filename == final_seg_name or filename.endswith('/' + final_seg_name)))
                or (self.total_chunks == 1 and ('idx=0' in filename or filename.endswith('seg_000.mp3')))
            )
            at_final_track = is_single_full or (
                self.total_chunks > 0
                and completed_count >= self.total_chunks
                and (
                    is_final_seg_file
                    or (
                        self.total_chunks == 1
                        and pl_count > 0
                        and isinstance(pl_pos, int)
                        and pl_pos >= pl_count - 1
                    )
                )
            )
            if eof_reached and at_final_track:
                if not self.is_at_end:
                    logging.getLogger('tts-hud').info(
                        'Session reached EOF (sid=%s, file=%s, pl_pos=%s/%s, chunks=%d)',
                        self.session_id, filename, pl_pos, pl_count, self.total_chunks,
                    )
                self.is_buffering = False
                self.is_at_end = True
                self.is_playing = False
                self.is_paused = True
                self.active_segment_index = max(0, self.total_chunks - 1)
                if self.total_duration > 0:
                    self.current_time = self.total_duration
                if daemon_state == 'PLAYING':
                    try:
                        with open(STATUS_FILE, 'w', encoding='utf-8') as sf:
                            sf.write('IDLE')
                    except OSError:
                        pass
            # Watchdog: if mpv paused at EOF on a non-final segment while the next track is already queued,
            # automatically advance and unpause so playback never stalls mid-session.
            elif (
                eof_reached
                and self.is_paused
                and not at_final_track
                and isinstance(pl_pos, int)
                and pl_count > 0
                and pl_pos < pl_count - 1
            ):
                try:
                    logging.getLogger('tts-hud').warning(
                        'Watchdog auto-resume: mid-session EOF pause on %s (pl_pos=%d/%d, chunks=%d)',
                        filename, pl_pos, pl_count, self.total_chunks,
                    )
                except Exception:
                    pass
                self.mpv_command(['playlist-next'])
                self.mpv_set('pause', False)
                self.is_paused = False
                self.is_playing = True
                self.is_buffering = False
            # If mpv hit core-idle waiting for the next downloading chunk (YouTube buffering state),
            # HOLD current_time and active_segment_index instead of snapping the playhead back to 0:00!
            elif core_idle and not self.is_paused and (not filename or t_pos is None) and completed_count < self.total_chunks:
                self.is_buffering = True
            else:
                self.is_buffering = False
                if is_single_full and t_pos is not None:
                    # Item #20: Single-file full.mp3 playback maps global time-pos via segment offset table
                    global_t = min(self.total_duration, max(0.0, float(t_pos or 0.0)))
                    seg_idx, _ = self._target_segment_and_offset(global_t)
                    self.active_segment_index = seg_idx
                    self.current_time = global_t
                elif isinstance(filename, str) and filename.startswith('silence_'):
                    # Natural sentence/paragraph pause track — hold playhead smoothly without jumping
                    pass
                else:
                    seg_idx = self.active_segment_index
                    if isinstance(filename, str) and filename.startswith('seg_') and filename.endswith('.mp3'):
                        try:
                            seg_idx = int(filename[4:7])
                        except Exception:
                            seg_idx = int(pl_pos or 0)
                    elif isinstance(filename, str) and 'idx=' in filename:
                        try:
                            import urllib.parse as _up
                            _qs = _up.parse_qs(_up.urlparse(filename).query)
                            _raw_i = (_qs.get('idx') or [''])[0]
                            seg_idx = int(_raw_i) if _raw_i.isdigit() else int(pl_pos or 0)
                        except Exception:
                            seg_idx = int(pl_pos or 0)
                    elif isinstance(pl_pos, int) and pl_pos >= 0:
                        seg_idx = min(pl_pos, max(0, self.total_chunks - 1))

                    if t_pos is not None:
                        prefix_dur = self._segment_start_time(seg_idx) if seg_idx <= len(self.chunk_durations) else 0.0
                        local_t = float(t_pos or 0.0)
                        self.active_segment_index = seg_idx
                        self.current_time = min(self.total_duration, prefix_dur + local_t)
            self.had_active_session = True
        else:
            self.is_buffering = False
            if daemon_state in ('GENERATING', 'RETRYING'):
                self.is_loading = True
                self.is_playing = False
                self.is_paused = False
                self.is_at_end = False
                self.active_segment_index = 0
                self.current_time = 0.0
                self.had_active_session = True
            elif daemon_state == 'PLAYING':
                self.is_loading = completed_count == 0
                self.is_playing = completed_count > 0
                self.is_paused = False
            elif daemon_state == 'PAUSED':
                self.is_loading = False
                self.is_playing = False
                self.is_paused = True
            else:
                # IDLE
                self.is_loading = False
                self.is_playing = False
                self.is_paused = True
                if self.had_active_session and self.total_duration > 0 and completed_count > 0:
                    self.is_at_end = True
                    self.active_segment_index = max(0, self.total_chunks - 1)
                    self.current_time = self.total_duration

        overall_pct = 0
        if self.total_chunks > 0:
            proc_count = sum(1 for s in self.chunk_statuses if s == 'processing')
            overall_pct = int(min(100, round(((completed_count + 0.35 * proc_count) / self.total_chunks) * 100)))

        if self.total_chunks == 0:
            phase = 'splitting'
        elif completed_count + failed_count < self.total_chunks and daemon_state in ('GENERATING', 'RETRYING', 'PLAYING'):
            phase = 'generating'
        else:
            phase = 'completed'

        # Compute accurate language-aware speaking speed
        active_lang = 'en'
        active_rate_str = '+0%'
        active_rate_mult = 1.0
        active_idx = self.active_segment_index
        if 0 <= active_idx < len(self.chunks_meta):
            cm = self.chunks_meta[active_idx]
            active_lang = cm.get('lang', 'en')
            active_rate_str = cm.get('rate', '')
            active_rate_mult = float(cm.get('rate_multiplier', 0.0) or 0.0)

        if not active_rate_str or active_rate_mult <= 0.0:
            rate_file = os.path.join(WORK_DIR, f'seg_{active_idx:03d}.rate')
            if os.path.isfile(rate_file):
                try:
                    with open(rate_file, 'r', encoding='utf-8') as rf:
                        active_rate_str = rf.read().strip()
                except Exception:
                    pass
            if not active_rate_str:
                try:
                    from tts_text_processor import TTSSettingsStore
                    st = TTSSettingsStore().load()
                    active_rate_str = st.get(f'rate_{active_lang}', st.get('rate_en', '+0%'))
                except Exception:
                    active_rate_str = '+0%'
            active_rate_mult = parse_rate_multiplier(active_rate_str)

        curr_lang = active_lang.lower() if active_lang else 'en'
        prev_lang = getattr(self, '_last_applied_speed_lang', None)
        curr_sid = getattr(self, 'session_id', '')
        prev_sid = getattr(self, '_last_speed_session_id', None)
        
        # Check if speed lock is enabled (default ON so language shifts never auto-change speed)
        speed_lock_enabled = self._is_speed_locked()
        
        # Item #9: Do not silently overwrite a user's manual speed override during the same session
        manual_locked = bool(curr_sid and getattr(self, '_manual_speed_locked_session', '') == curr_sid)
        if (curr_lang != prev_lang or curr_sid != prev_sid) and curr_sid and not manual_locked and not speed_lock_enabled:
            self._last_applied_speed_lang = curr_lang
            self._last_speed_session_id = curr_sid
            try:
                lang_spd = read_float_config(f'speed_{curr_lang}', 0.0)
                if lang_spd <= 0.0:
                    lang_spd = read_float_config('global_speed', 1.0)
                if 0.5 <= lang_spd <= 2.5 and abs(lang_spd - self.speed) > 0.02:
                    logging.getLogger('tts-hud').info(
                        'Auto language speed switch: %gx -> %gx (lang=%s, sid=%s)',
                        self.speed, round(lang_spd, 2), curr_lang, curr_sid,
                    )
                    self.speed = round(lang_spd, 2)
                    if self._inprocess_engine is not None or os.path.exists(MPV_SOCKET):
                        self.mpv_set('speed', self.speed)
            except Exception:
                pass

        effective_speed = round(active_rate_mult * self.speed, 2)
        self.effective_speed = effective_speed
        self.active_lang = active_lang
        self.active_rate = active_rate_str
        self.active_rate_mult = active_rate_mult

        # Item #12: Derive single explicit transport state machine value
        if self.is_loading:
            self.transport_state = 'LOADING'
        elif self.is_buffering:
            self.transport_state = 'BUFFERING'
        elif self.is_at_end:
            self.transport_state = 'ENDED'
        elif self.is_playing:
            self.transport_state = 'PLAYING'
        elif self.is_paused and self.had_active_session:
            self.transport_state = 'PAUSED'
        else:
            self.transport_state = 'IDLE'

        return {
            'title': self.title,
            'current_time': self.current_time,
            'duration': self.total_duration,
            'is_playing': self.is_playing,
            'is_paused': self.is_paused,
            'is_loading': self.is_loading,
            'is_buffering': self.is_buffering,
            'is_at_end': self.is_at_end,
            'transport_state': self.transport_state,
            'speed': self.speed,
            'effective_speed': effective_speed,
            'active_lang': active_lang,
            'active_rate': active_rate_str,
            'rate_multiplier': active_rate_mult,
            'total_chunks': self.total_chunks,
            'completed_chunks': completed_count,
            'failed_chunks': failed_count,
            'chunk_statuses': list(self.chunk_statuses),
            'chunks_meta': list(self.chunks_meta),
            'buffered_segments': list(self.buffered_segments),
            'buffered_ratio': self.buffered_ratio,
            'downloaded_ratio': self.downloaded_ratio,
            'pending_seek_segment': self._pending_seek_target[0] if self._pending_seek_target else None,
            'active_segment_index': self.active_segment_index,
            'overall_progress': overall_pct,
            'phase': phase,
        }

    def jump_to_segment(self, seg_idx: int) -> None:
        if not self.chunk_durations:
            return
        seg_idx = max(0, min(seg_idx, len(self.chunk_durations) - 1))
        self.active_segment_index = seg_idx
        target_time = self._segment_start_time(seg_idx)
        self.seek_global(target_time)

    def _target_segment_and_offset(self, target_time: float) -> Tuple[int, float]:
        target_time = max(0.0, min(target_time, self.total_duration))
        acc = 0.0
        for idx, dur in enumerate(self.chunk_durations):
            slot = dur + self._segment_pause(idx)
            if acc + slot >= target_time or idx == len(self.chunk_durations) - 1:
                return idx, max(0.0, min(dur, target_time - acc))
            acc += slot
        return 0, 0.0

    def _request_stream_priority(self, seg_idx: int) -> None:
        """Signal the streaming synthesis coordinator to prioritize `seg_idx` immediately."""
        try:
            os.makedirs(WORK_DIR, mode=0o700, exist_ok=True)
            prio_path = os.path.join(WORK_DIR, 'priority_idx')
            tmp_path = prio_path + '.tmp'
            with open(tmp_path, 'w', encoding='utf-8') as f:
                f.write(f'{int(seg_idx)}\n')
            os.replace(tmp_path, prio_path)
        except OSError:
            pass

    def _claim_mpv_ownership(self) -> str:
        """Atomically claim ownership of MPV_SOCKET and STATUS_FILE so exiting old processes cannot clobber them."""
        owner_id = f'hud:{os.getpid()}:{time.time_ns()}'
        try:
            atomic_write_text(MPV_OWNER_FILE, owner_id + '\n', mode=0o600)
        except Exception:
            try:
                with open(MPV_OWNER_FILE, 'w', encoding='utf-8') as f:
                    f.write(owner_id + '\n')
            except OSError:
                pass
        return owner_id

    def _is_mpv_owner(self, owner_id: str) -> bool:
        """Return True iff `owner_id` is still the active owner recorded in MPV_OWNER_FILE."""
        try:
            with open(MPV_OWNER_FILE, 'r', encoding='utf-8') as f:
                return f.read().strip() == owner_id
        except OSError:
            return False

    def _ensure_local_seg0_in_playlist(self) -> bool:
        """
        Item #2: If mpv playlist/0 is a one-shot localhost HTTP stream URL, replace it
        with the local on-disk `seg_000.mp3` so Replay / seeking to chunk 0 works reliably.
        """
        pl0 = self.mpv_get('playlist/0/filename', '')
        if not (isinstance(pl0, str) and (pl0.startswith('http://') or pl0.startswith('https://'))):
            return False
        seg0_path = os.path.join(WORK_DIR, 'seg_000.mp3')
        if not (os.path.isfile(seg0_path) and os.path.getsize(seg0_path) > 128):
            return False
        pl_count = int(self.mpv_get('playlist-count', 0) or 0)
        if pl_count <= 0:
            return False
        self.mpv_command(['loadfile', seg0_path, 'append'])
        self.mpv_command(['playlist-move', pl_count, 0])
        # Switch to index 0 before removing index 1 (the old HTTP URL) so mpv never hits EOF
        self.mpv_set('playlist-pos', 0)
        self.mpv_command(['playlist-remove', 1])
        return True

    def _wait_for_playlist_pos(self, target_pos: int, timeout: float = 0.45) -> bool:
        """Wait briefly for mpv to finish switching to `target_pos` before issuing an absolute seek."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            cur_pos = self.mpv_get('playlist-pos', None)
            if cur_pos == target_pos:
                t_pos = self.mpv_get('time-pos', None)
                dur = self.mpv_get('duration', None)
                if t_pos is not None or (isinstance(dur, (int, float)) and dur > 0):
                    return True
            time.sleep(0.02)
        return self.mpv_get('playlist-pos', None) == target_pos

    def _has_fresh_full_mp3(self) -> bool:
        """Item #20: Return True when `full.mp3` exists, is valid, and is at least as new as all session segments."""
        full_mp3 = os.path.join(WORK_DIR, 'full.mp3')
        if not (os.path.isfile(full_mp3) and os.path.getsize(full_mp3) > 256):
            return False
        if self.total_chunks > 0 and self.chunk_statuses:
            if any(st != 'completed' for st in self.chunk_statuses[:self.total_chunks]):
                return False
        try:
            full_mtime = os.path.getmtime(full_mp3)
            seg_mtimes = [
                os.path.getmtime(os.path.join(WORK_DIR, f))
                for f in os.listdir(WORK_DIR)
                if f.startswith('seg_') and f.endswith('.mp3')
            ]
            return bool(seg_mtimes) and full_mtime >= max(seg_mtimes)
        except OSError:
            return False

    def _is_playing_full_mp3(self) -> bool:
        fname = self.mpv_get('filename', '')
        return isinstance(fname, str) and (fname == 'full.mp3' or fname.endswith('/full.mp3'))

    def seek_global(self, target_time: float) -> None:
        if self.total_duration <= 0:
            return
        target_time = max(0.0, min(target_time, self.total_duration))
        target_seg, local_offset = self._target_segment_and_offset(target_time)
        target_name = f'seg_{target_seg:03d}.mp3'
        target_path = os.path.join(WORK_DIR, target_name)

        # Check if the target segment audio file is already downloaded on disk
        is_ready = os.path.isfile(target_path) and os.path.getsize(target_path) > 128
        if not is_ready and target_seg < len(self.chunk_statuses):
            is_ready = (self.chunk_statuses[target_seg] == 'completed')

        if not is_ready:
            # Unbuffered seek (YouTube-style): boost download priority for target_seg
            # and defer the actual mpv seek until the chunk completes!
            self._request_stream_priority(target_seg)
            self._pending_seek_target = (target_seg, local_offset)
            self.is_buffering = True
            self.transport_state = 'BUFFERING'
            self.current_time = target_time
            self.active_segment_index = target_seg
            return

        self._pending_seek_target = None

        if os.path.exists(MPV_SOCKET) and self.mpv_get('pause', None) is not None:
            # Item #20: Deterministic single-file seek when mpv is playing full.mp3
            if self._is_playing_full_mp3():
                self.mpv_command(['seek', round(target_time, 2), 'absolute'])
                if self.is_at_end:
                    self.mpv_set('pause', False)
                    try:
                        with open(STATUS_FILE, 'w', encoding='utf-8') as f:
                            f.write('PLAYING')
                    except OSError:
                        pass
                self.current_time = target_time
                self.active_segment_index = target_seg
                self.is_at_end = False
                return

            if target_seg == 0:
                self._ensure_local_seg0_in_playlist()
            # Find playlist index matching seg_{target_seg:03d}.mp3 (Item #4: deduplicate by exact basename)
            pl_count = int(self.mpv_get('playlist-count', 0) or 0)
            target_pl_idx = None
            for p_i in range(pl_count):
                fname = self.mpv_get(f'playlist/{p_i}/filename', '')
                if isinstance(fname, str) and os.path.basename(fname) == target_name:
                    target_pl_idx = p_i
                    break

            if target_pl_idx is None and os.path.isfile(target_path):
                # Segment is downloaded on disk but not yet appended to mpv playlist
                self.mpv_command(['loadfile', target_path, 'append'])
                target_pl_idx = pl_count

            if target_pl_idx is not None:
                cur_pl = self.mpv_get('playlist-pos', 0)
                if cur_pl != target_pl_idx:
                    self.mpv_set('playlist-pos', target_pl_idx)
                    self._wait_for_playlist_pos(target_pl_idx, timeout=0.45)
                self.mpv_command(['seek', round(local_offset, 2), 'absolute'])
                if self.is_at_end:
                    self.mpv_set('pause', False)
                    try:
                        with open(STATUS_FILE, 'w', encoding='utf-8') as f:
                            f.write('PLAYING')
                    except OSError:
                        pass
                self.current_time = target_time
                self.active_segment_index = target_seg
                self.is_at_end = False
        else:
            # mpv already finished — relaunch from existing workdir (preferring full.mp3 when ready!)
            self._relaunch_from_workdir(start_seg=target_seg, start_offset=local_offset)

    def _relaunch_from_workdir(self, start_seg: int = 0, start_offset: float = 0.0) -> None:
        if not os.path.isdir(WORK_DIR):
            return

        # Item #7: Verify active manifest session_id if present and bound segments to 0..total_chunks-1
        manifest_path = os.path.join(WORK_DIR, 'manifest.json')
        manifest_chunks_count = self.total_chunks
        if os.path.isfile(manifest_path):
            try:
                with open(manifest_path, 'r', encoding='utf-8') as mf:
                    m = json.load(mf)
                if self.session_id and m.get('session_id') and m.get('session_id') != self.session_id:
                    return
                mc = int(m.get('total_chunks', 0) or 0)
                if mc > 0:
                    manifest_chunks_count = mc
            except Exception:
                pass

        use_full = self._has_fresh_full_mp3()
        full_mp3 = os.path.join(WORK_DIR, 'full.mp3')

        if use_full:
            media_files = [full_mp3]
            start_seg = max(0, min(start_seg, max(0, len(self.chunk_durations) - 1)))
            seek_target = max(0.0, self._segment_start_time(start_seg) + float(start_offset or 0.0))
            playlist_start = None
        else:
            if manifest_chunks_count > 0:
                seg_files = [
                    os.path.join(WORK_DIR, f'seg_{i:03d}.mp3')
                    for i in range(manifest_chunks_count)
                    if os.path.isfile(os.path.join(WORK_DIR, f'seg_{i:03d}.mp3'))
                    and os.path.getsize(os.path.join(WORK_DIR, f'seg_{i:03d}.mp3')) > 0
                ]
            else:
                seg_files = sorted(
                    os.path.join(WORK_DIR, f)
                    for f in os.listdir(WORK_DIR)
                    if f.startswith('seg_') and f.endswith('.mp3')
                )
            if not seg_files:
                return
            start_seg = max(0, min(start_seg, len(seg_files) - 1))
            media_files = seg_files
            seek_target = max(0.0, float(start_offset or 0.0))
            playlist_start = start_seg

        # Claim ownership BEFORE quitting old mpv / removing socket so exiting speak.sh cannot clobber us
        owner_id = self._claim_mpv_ownership()

        need_initial_seek = seek_target > 0.05

        # Preferred single-process path: play directly inside tts-daemon via libmpv2 (zero external mpv process)
        if self._inprocess_engine is not None:
            # Clean up any stray external mpv if one ever existed
            if self._collect_existing_mpv_pids():
                self._terminate_existing_mpv()
            try:
                with open(STATUS_FILE, 'w', encoding='utf-8') as f:
                    f.write('PLAYING')
            except OSError:
                pass
            af_str = VOICE_CLARITY_EQ_FILTER if read_bool_config('voice_clarity_eq', False) else ''
            self._inprocess_engine.load_session(
                media_files=media_files,
                speed=self.speed,
                playlist_start=playlist_start,
                pause=need_initial_seek,
                af=af_str,
            )
            if need_initial_seek:
                def _seek_inprocess():
                    deadline = time.monotonic() + 3.0
                    while time.monotonic() < deadline and self._is_mpv_owner(owner_id):
                        dur = self.mpv_get('duration', None)
                        t_pos = self.mpv_get('time-pos', None)
                        if t_pos is not None or (isinstance(dur, (int, float)) and dur > 0):
                            self.mpv_command(['seek', round(seek_target, 2), 'absolute'])
                            self.mpv_set('pause', False)
                            return
                        time.sleep(0.02)
                    if self._is_mpv_owner(owner_id):
                        self.mpv_set('pause', False)
                import threading
                threading.Thread(target=_seek_inprocess, daemon=True).start()
            self.is_at_end = False
            self.is_paused = False
            self.is_playing = True
            self.transport_state = 'PLAYING'
            self.active_segment_index = start_seg
            return

        # Fallback external-process path (when running without libmpv2)
        self._terminate_existing_mpv()

        try:
            with open(STATUS_FILE, 'w', encoding='utf-8') as f:
                f.write('PLAYING')
        except OSError:
            pass

        # Item #1 & #8: Shared build_mpv_cmd() (preserves Voice Clarity EQ, never passes global --start=+X)
        cmd = build_mpv_cmd(
            media_files=media_files,
            socket_path=MPV_SOCKET,
            speed=self.speed,
            playlist_start=playlist_start,
            pause=need_initial_seek,
        )

        env = get_mpv_audio_env(os.environ.copy())
        env['PATH'] = f"{os.path.join(SCRIPT_DIR, 'bin')}:{env.get('PATH', '')}"

        def _watch():
            proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
            try:
                atomic_write_text(MPV_PID_FILE, f'{proc.pid}\n')
            except Exception:
                pass
            if need_initial_seek:
                # Wait for IPC socket and loaded track, then seek ONCE and unpause
                deadline = time.monotonic() + 3.0
                while time.monotonic() < deadline and proc.poll() is None:
                    if os.path.exists(MPV_SOCKET):
                        dur = self.mpv_get('duration', None)
                        t_pos = self.mpv_get('time-pos', None)
                        if t_pos is not None or (isinstance(dur, (int, float)) and dur > 0):
                            self.mpv_command(['seek', round(seek_target, 2), 'absolute'])
                            self.mpv_set('pause', False)
                            break
                    time.sleep(0.025)
                else:
                    if proc.poll() is None and os.path.exists(MPV_SOCKET):
                        self.mpv_set('pause', False)
            proc.wait()
            # Only clean up shared socket/status if WE are still the active mpv owner
            if self._is_mpv_owner(owner_id):
                for path in (MPV_SOCKET, MPV_PID_FILE):
                    try:
                        if os.path.exists(path):
                            os.unlink(path)
                    except OSError:
                        pass
                try:
                    with open(STATUS_FILE, 'w', encoding='utf-8') as f:
                        f.write('IDLE')
                except OSError:
                    pass

        import threading
        threading.Thread(target=_watch, daemon=True).start()
        self.is_at_end = False
        self.is_paused = False
        self.is_playing = True
        self.transport_state = 'PLAYING'
        self.active_segment_index = start_seg

    def toggle_pause(self) -> None:
        """Item #12: Toggle Play/Pause directly via in-process libmpv2 or mpv IPC."""
        if self.is_at_end:
            self.replay()
            return
        logging.getLogger('tts-hud').info(
            'toggle_pause() sid=%s is_paused=%s is_at_end=%s inprocess=%s',
            self.session_id, self.is_paused, self.is_at_end, self._inprocess_engine is not None,
        )
        cur_paused = None
        if self._inprocess_engine is not None:
            if int(self.mpv_get('playlist-count', 0) or 0) > 0:
                cur_paused = self.mpv_get('pause', None)
        elif os.path.exists(MPV_SOCKET):
            cur_paused = self.mpv_get('pause', None, timeout=0.25)
            if cur_paused is None and self._collect_existing_mpv_pids():
                # mpv is still alive (briefly busy/buffering) — retry once before relaunching
                time.sleep(0.08)
                cur_paused = self.mpv_get('pause', None, timeout=0.35)
        if cur_paused is None:
            seg, off = self._target_segment_and_offset(self.current_time)
            logging.getLogger('tts-hud').info(
                'toggle_pause() relaunching from workdir seg=%d offset=%.2fs', seg, off,
            )
            self._relaunch_from_workdir(start_seg=seg, start_offset=off)
            return
        self.mpv_command(['cycle', 'pause'], timeout=0.25)
        new_paused = self.mpv_get('pause', None, timeout=0.25)
        if new_paused is not None:
            self.is_paused = bool(new_paused)
            self.is_playing = not self.is_paused
            self.transport_state = 'PAUSED' if self.is_paused else 'PLAYING'
            try:
                with open(STATUS_FILE, 'w', encoding='utf-8') as f:
                    f.write('PAUSED' if self.is_paused else 'PLAYING')
            except OSError:
                pass

    def replay(self) -> None:
        self.current_time = 0.0
        self.active_segment_index = 0
        self.is_at_end = False
        if os.path.exists(MPV_SOCKET) and self.mpv_get('pause', None) is not None:
            if not self._is_playing_full_mp3():
                # Item #2: Replace one-shot HTTP stream URL at playlist/0 with local seg_000.mp3
                self._ensure_local_seg0_in_playlist()
                cur_pl = self.mpv_get('playlist-pos', None)
                if cur_pl != 0:
                    self.mpv_set('playlist-pos', 0)
                    self._wait_for_playlist_pos(0, timeout=0.45)
            self.mpv_command(['seek', 0, 'absolute'])
            self.mpv_set('pause', False)
            # Verify mpv survived the switch; if it exited, relaunch cleanly from disk
            if self.mpv_get('pause', None) is None:
                self._relaunch_from_workdir(start_seg=0, start_offset=0.0)
                return
            self.is_paused = False
            self.is_playing = True
            self.transport_state = 'PLAYING'
            try:
                with open(STATUS_FILE, 'w', encoding='utf-8') as f:
                    f.write('PLAYING')
            except OSError:
                pass
        else:
            self._relaunch_from_workdir(start_seg=0, start_offset=0.0)

    def restart_playback(self) -> None:
        """Seek back to 0.0s (beginning of audio), resuming playback if paused."""
        if self.is_at_end:
            self.replay()
        else:
            self.seek_global(0.0)

    def skip_to_end(self) -> None:
        """Item #6: Skip to the end cleanly by matching filename or playlist-count - 1 (or full.mp3 end)."""
        if os.path.exists(MPV_SOCKET) and self.mpv_get('pause', None) is not None:
            self.mpv_set('pause', True)
            if self._is_playing_full_mp3():
                self.mpv_command(['seek', max(0.0, self.total_duration - 0.05), 'absolute'])
            else:
                pl_count = int(self.mpv_get('playlist-count', 0) or 0)
                target_pl_idx = None
                if self.total_chunks > 0:
                    last_name = f'seg_{self.total_chunks - 1:03d}.mp3'
                    for p_i in range(pl_count):
                        fname = self.mpv_get(f'playlist/{p_i}/filename', '')
                        if isinstance(fname, str) and os.path.basename(fname) == last_name:
                            target_pl_idx = p_i
                            break
                if target_pl_idx is None and pl_count > 0:
                    target_pl_idx = pl_count - 1
                if target_pl_idx is not None:
                    self.mpv_set('playlist-pos', target_pl_idx)
                    last_seg = max(0, self.total_chunks - 1)
                    last_dur = self.chunk_durations[last_seg] if last_seg < len(self.chunk_durations) else 0.0
                    self.mpv_command(['seek', max(0.0, last_dur - 0.05), 'absolute'])
        self.is_at_end = True
        self.is_playing = False
        self.is_paused = True
        self.transport_state = 'ENDED'
        self.active_segment_index = max(0, self.total_chunks - 1)
        if self.total_duration > 0:
            self.current_time = self.total_duration
        try:
            with open(STATUS_FILE, 'w', encoding='utf-8') as f:
                f.write('IDLE')
        except OSError:
            pass

    def seek_relative(self, delta: float) -> None:
        """Seek relative to current playback time (positive = forward, negative = backward)."""
        if delta < 0:
            self.jump_backward(abs(delta))
        elif delta > 0:
            self.jump_forward(delta)

    def jump_backward(self, delta: float = 10.0) -> None:
        self.seek_global(max(0.0, self.current_time - delta))

    def jump_forward(self, delta: float = 10.0) -> None:
        if self.total_duration > 0:
            self.seek_global(min(self.total_duration - 0.2, self.current_time + delta))

    def stop(self, wait: bool = False) -> None:
        stray_pids = self._collect_existing_mpv_pids()
        logging.getLogger('tts-hud').info(
            'Controller stop() (wait=%s, inprocess=%s, stray_mpv=%s, sid=%s)',
            wait, self._inprocess_engine is not None, stray_pids, self.session_id,
        )
        self.had_active_session = False
        self.is_at_end = False
        self.is_playing = False
        self.is_paused = True
        self.current_time = 0.0
        # 1. Immediately signal interrupt + bump ownership BEFORE stopping the engine so any
        #    in-flight speak.sh background appender cannot race and re-queue audio after stop().
        try:
            interrupt_path = os.path.join(RUNTIME_DIR, 'interrupt')
            with open(interrupt_path, 'w', encoding='utf-8') as f:
                f.write('1\n')
        except OSError:
            pass
        try:
            self._claim_mpv_ownership()
        except Exception:
            pass
        # 2. Stop BOTH the in-process libmpv2 engine AND any stray external mpv subprocesses
        try:
            if self._inprocess_engine is not None:
                self._inprocess_engine.stop()
            if self._collect_existing_mpv_pids():
                self._terminate_existing_mpv()
        except Exception:
            pass
        try:
            with open(STATUS_FILE, 'w', encoding='utf-8') as sf:
                sf.write('IDLE')
        except OSError:
            pass
        cmd = ['bash', os.path.join(SCRIPT_DIR, 'speak-stop.sh')]
        if wait:
            try:
                subprocess.run(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=3.0,
                    check=False,
                )
            except Exception:
                pass
        else:
            subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

    def _is_speed_locked(self) -> bool:
        """Return True when playback speed is locked (default ON) so language shifts never auto-change speed."""
        cfg_file = os.path.join(CONFIG_DIR, 'speed_lock')
        if os.path.isfile(cfg_file):
            return read_bool_config('speed_lock', True)
        override = getattr(self, '_speed_lock_enabled', None)
        if override is not None:
            return bool(override)
        return True

    def set_speed(self, new_speed: float, lang: Optional[str] = None, source: str = 'unknown') -> None:
        prev_speed = round(float(getattr(self, 'speed', 1.0) or 1.0), 2)
        self.speed = round(max(0.5, min(2.5, new_speed)), 2)
        target_lang = (lang or getattr(self, 'active_lang', 'en') or 'en').lower()
        self._last_applied_speed_lang = target_lang
        if self.session_id:
            self._manual_speed_locked_session = self.session_id
        write_config('global_speed', f'{self.speed}')
        speed_locked = self._is_speed_locked()
        if abs(self.speed - prev_speed) >= 0.005:
            try:
                import logging
                logging.getLogger('tts-daemon').info(
                    'Speed changed: %gx -> %gx (source=%s, lang=%s, locked=%s)',
                    prev_speed,
                    self.speed,
                    source,
                    target_lang,
                    'yes' if speed_locked else 'no',
                )
            except Exception:
                pass
        if speed_locked:
            for lk in ('en', 'ar', 'de'):
                write_config(f'speed_{lk}', f'{self.speed}')
        elif target_lang in ('en', 'ar', 'de'):
            write_config(f'speed_{target_lang}', f'{self.speed}')
        try:
            from tts_text_processor import TTSSettingsStore
            store = TTSSettingsStore(config_dir=CONFIG_DIR)
            st = store.load()
            st['global_speed'] = f'{self.speed}'
            if speed_locked:
                for lk in ('en', 'ar', 'de'):
                    st[f'speed_{lk}'] = f'{self.speed}'
            elif target_lang in ('en', 'ar', 'de'):
                st[f'speed_{target_lang}'] = f'{self.speed}'
            store.save(st)
        except Exception as exc:
            logging.getLogger('tts-hud').warning('Failed persisting speed %gx to settings store: %s', self.speed, exc)
        if self._inprocess_engine is not None or os.path.exists(MPV_SOCKET):
            self.mpv_set('speed', self.speed)

    def export_mp3(self, dest_path: str) -> bool:
        """
        Item #16: Export a clean, normalized, seekable MP3.
        Reuses `full.mp3` when present and up-to-date; otherwise assembles segments
        cleanly via `assemble_full_mp3()` (ffmpeg concat + normalization).
        """
        full_mp3 = os.path.join(WORK_DIR, 'full.mp3')
        full_fresh = False
        if os.path.isfile(full_mp3) and os.path.getsize(full_mp3) > 0:
            try:
                full_mtime = os.path.getmtime(full_mp3)
                seg_mtimes = [
                    os.path.getmtime(os.path.join(WORK_DIR, f))
                    for f in os.listdir(WORK_DIR)
                    if f.startswith('seg_') and f.endswith('.mp3')
                ]
                full_fresh = bool(seg_mtimes) and full_mtime >= max(seg_mtimes)
            except OSError:
                full_fresh = False

        if full_fresh:
            dest_dir = os.path.dirname(os.path.abspath(dest_path)) or '.'
            os.makedirs(dest_dir, exist_ok=True)
            tmp_dst = os.path.join(dest_dir, f'.{os.path.basename(dest_path)}.tmp.{os.getpid()}.mp3')
            try:
                shutil.copyfile(full_mp3, tmp_dst)
                os.replace(tmp_dst, dest_path)
                return True
            except OSError:
                if os.path.exists(tmp_dst):
                    try:
                        os.unlink(tmp_dst)
                    except OSError:
                        pass
                return False

        return assemble_full_mp3(
            WORK_DIR,
            dest_path,
            expected_count=(self.total_chunks if self.total_chunks > 0 else None),
        )


# ── Custom Click-to-Seek Slider ───────────────────────────────────────────────

class ClickJumpSlider(QSlider):
    """
    YouTube-style timeline scrubber with:
    - Direct click-anywhere-to-seek and smooth dragging
    - Multi-layer custom painting:
        1. Track groove (unbuffered / total duration)
        2. Buffered / downloaded chunk intervals (translucent YouTube buffer bar)
           + pulsing amber frontier for actively downloading chunks
           + indeterminate shimmer wave during initial text extraction
        3. Vivid indigo played progress bar
        4. Crisp scrubber handle with hover expansion
    - Sentence & chunk-readiness hover preview signal
    """
    seekRequested = pyqtSignal(float)
    hoverPreview = pyqtSignal(float, QPoint)

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setRange(0, 1000)
        self.setFixedHeight(18)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setMouseTracking(True)
        self._dragging = False
        self._hovered = False
        self._buffered_segments: List[Tuple[float, float, str]] = []
        self._buffered_ratio: float = 0.0
        self._is_loading: bool = False
        self._is_buffering: bool = False
        self._theme: str = 'dark'
        self._shimmer_phase: float = 0.0

    def is_dragging(self) -> bool:
        return self._dragging

    def set_buffer_state(
        self,
        buffered_segments: List[Tuple[float, float, str]],
        buffered_ratio: float = 0.0,
        is_loading: bool = False,
        is_buffering: bool = False,
        theme: Optional[str] = None,
    ) -> None:
        """Update YouTube-style buffered segments and animation state; repaints smoothly."""
        changed = (
            buffered_segments != self._buffered_segments
            or abs(buffered_ratio - self._buffered_ratio) > 0.005
            or is_loading != self._is_loading
            or is_buffering != self._is_buffering
        )
        if theme and theme != self._theme:
            self._theme = theme
            changed = True

        self._buffered_segments = list(buffered_segments)
        self._buffered_ratio = max(0.0, min(1.0, float(buffered_ratio)))
        self._is_loading = bool(is_loading)
        self._is_buffering = bool(is_buffering)

        has_active_dl = self._is_loading or self._is_buffering or any(
            st == 'processing' for _, _, st in self._buffered_segments
        )
        if has_active_dl:
            self._shimmer_phase = (self._shimmer_phase + 0.14) % 1.0
            changed = True

        if changed:
            self.update()

    def _track_geometry(self) -> Tuple[float, float, float, float]:
        """Return (left_x, right_x, center_y, track_h) for consistent painting & hit-testing."""
        pad_x = 7.0
        left_x = pad_x
        right_x = max(left_x + 1.0, float(self.width()) - pad_x)
        center_y = float(self.height()) / 2.0
        track_h = 6.0 if (self._hovered or self._dragging) else 5.0
        return left_x, right_x, center_y, track_h

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        left_x, right_x, center_y, track_h = self._track_geometry()
        span = max(1.0, right_x - left_x)
        top_y = center_y - track_h / 2.0
        radius = track_h / 2.0
        is_light = (self._theme == 'light')

        # 1. Base Groove Track (total duration)
        groove_rect = QRectF(left_x, top_y, span, track_h)
        groove_bg = QColor('#E2E8F0') if is_light else QColor('#131620')
        groove_border = QColor(0, 0, 0, 22) if is_light else QColor(255, 255, 255, 22)
        painter.setPen(QPen(groove_border, 1.0))
        painter.setBrush(groove_bg)
        painter.drawRoundedRect(groove_rect, radius, radius)

        # Clip inner progress fills cleanly to the rounded groove
        clip_path = QPainterPath()
        clip_path.addRoundedRect(groove_rect, radius, radius)
        painter.save()
        painter.setClipPath(clip_path)

        # 2. Buffered / Downloaded Segments Layer (YouTube-style buffer bar!)
        if self._is_loading and not self._buffered_segments:
            # Indeterminate sliding shimmer while extracting / splitting initial text
            bar_w = span * 0.36
            bar_x = left_x + (self._shimmer_phase * (span + bar_w)) - bar_w
            shim_grad = QLinearGradient(bar_x, 0, bar_x + bar_w, 0)
            shim_grad.setColorAt(0.0, QColor(99, 102, 241, 0))
            shim_grad.setColorAt(0.5, QColor(129, 140, 248, 190))
            shim_grad.setColorAt(1.0, QColor(99, 102, 241, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(shim_grad)
            painter.drawRect(QRectF(bar_x, top_y, bar_w, track_h))
        elif self._buffered_segments:
            buf_color = QColor(99, 102, 241, 82) if is_light else QColor(199, 210, 254, 115)
            # Subtle pulse on actively downloading chunk
            pulse_alpha = int(115 + 70 * abs(0.5 - self._shimmer_phase) * 2.0)
            dl_color = QColor(245, 158, 11, pulse_alpha)
            fail_color = QColor(244, 63, 94, 130)
            painter.setPen(Qt.PenStyle.NoPen)
            for s_ratio, e_ratio, st in self._buffered_segments:
                x1 = left_x + max(0.0, min(1.0, s_ratio)) * span
                x2 = left_x + max(0.0, min(1.0, e_ratio)) * span
                w = max(1.5, x2 - x1)
                if st == 'completed':
                    painter.setBrush(buf_color)
                    painter.drawRect(QRectF(x1, top_y, w, track_h))
                elif st == 'processing':
                    painter.setBrush(dl_color)
                    painter.drawRect(QRectF(x1, top_y, w, track_h))
                elif st == 'failed':
                    painter.setBrush(fail_color)
                    painter.drawRect(QRectF(x1, top_y, w, track_h))
        elif self._buffered_ratio > 0.0:
            buf_color = QColor(99, 102, 241, 82) if is_light else QColor(199, 210, 254, 115)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(buf_color)
            painter.drawRect(QRectF(left_x, top_y, span * self._buffered_ratio, track_h))

        # 3. Played Progress Layer (vivid indigo gradient from 0 to current playhead)
        denom = max(1, self.maximum() - self.minimum())
        val_ratio = max(0.0, min(1.0, (self.value() - self.minimum()) / float(denom)))
        played_w = val_ratio * span
        if played_w > 0.5:
            play_grad = QLinearGradient(left_x, 0, left_x + max(1.0, played_w), 0)
            if is_light:
                play_grad.setColorAt(0.0, QColor('#6366F1'))
                play_grad.setColorAt(1.0, QColor('#4F46E5'))
            else:
                play_grad.setColorAt(0.0, QColor('#6366F1'))
                play_grad.setColorAt(1.0, QColor('#818CF8'))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(play_grad)
            painter.drawRect(QRectF(left_x, top_y, played_w, track_h))

        painter.restore()

        # 4. Crisp Scrubber Thumb Handle
        if not (self._is_loading and not self._buffered_segments):
            hx = left_x + played_w
            h_rad = 6.0 if (self._hovered or self._dragging) else 5.0
            handle_fill = QColor('#FFFFFF') if is_light else QColor('#F9FAFB')
            ring_color = QColor('#F59E0B') if self._is_buffering else QColor('#6366F1')
            painter.setPen(QPen(ring_color, 2.0))
            painter.setBrush(handle_fill)
            painter.drawEllipse(QRectF(hx - h_rad, center_y - h_rad, h_rad * 2.0, h_rad * 2.0))

        painter.end()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def mousePressEvent(self, event):
        self._last_active_time = time.time()
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            val = self._pixel_pos_to_value(event.pos())
            self.setValue(val)
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        val = self._pixel_pos_to_value(event.pos())
        ratio = max(0.0, min(1.0, val / 1000.0))
        pt = event.globalPosition().toPoint() if hasattr(event, 'globalPosition') else event.globalPos()
        self.hoverPreview.emit(ratio, pt)
        if self._dragging:
            self.setValue(val)
            self.update()
            event.accept()
            return
        try:
            super().mouseMoveEvent(event)
        except TypeError:
            pass

    def leaveEvent(self, event):
        from PyQt6.QtWidgets import QToolTip
        self._hovered = False
        self.update()
        QToolTip.hideText()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            val = self._pixel_pos_to_value(event.pos())
            self.setValue(val)
            self.update()
            self.seekRequested.emit(val / 1000.0)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _pixel_pos_to_value(self, pos: QPoint) -> int:
        left_x, right_x, _, _ = self._track_geometry()
        span = max(1.0, right_x - left_x)
        rel = max(0.0, min(1.0, (float(pos.x()) - left_x) / span))
        return int(round(rel * (self.maximum() - self.minimum()) + self.minimum()))


# ── Playback Queue Manager Window (inspired by QueueManagerUI.tsx) ────────────

class QueueManagerWindow(QWidget):
    """
    Draggable floating Playback Queue & Recent History manager (Item #14).
    Supports Queue Mode toggle (auto-append selections while playing),
    1-click Recent History replay (reusing cached audio), and Promote-to-Queue.
    """
    playItemRequested = pyqtSignal(int)
    playQueueRequested = pyqtSignal()
    replayTextRequested = pyqtSignal(str)
    openFileUrlRequested = pyqtSignal()

    def __init__(self):
        super().__init__(None)
        self.setWindowTitle('Queue & History')
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMinimumSize(300, 220)
        self.setMaximumSize(1200, 900)
        self.resize(380, 340)

        self._dragging = False
        self._drag_offset = QPoint(0, 0)
        self.auto_scroll = True
        self.loop_enabled = False
        self.queue_mode_enabled: bool = self._read_queue_mode()
        self.active_tab: str = 'queue'  # 'queue' | 'history'
        self.queue_items: List[dict] = []
        self.current_index: int = -1
        self.is_playing_from_queue: bool = False
        self.playback_speed: float = 1.0
        self._last_mtime: float = 0.0
        self._current_theme: str = ''
        self._docked_mode: bool = False

        self._build_ui()
        self._restore_position()

    @staticmethod
    def _read_queue_mode() -> bool:
        try:
            if os.path.isfile(QUEUE_MODE_FILE):
                with open(QUEUE_MODE_FILE, 'r', encoding='utf-8') as f:
                    return f.read().strip().lower() == 'on'
        except OSError:
            pass
        return False

    def set_queue_mode(self, enabled: bool) -> None:
        """Item #14: Toggle Queue Mode (when ON, Super+S appends to queue instead of interrupting)."""
        self.queue_mode_enabled = bool(enabled)
        try:
            atomic_write_text(QUEUE_MODE_FILE, 'on\n' if self.queue_mode_enabled else 'off\n', mode=0o600)
        except Exception:
            try:
                with open(QUEUE_MODE_FILE, 'w', encoding='utf-8') as f:
                    f.write('on\n' if self.queue_mode_enabled else 'off\n')
            except OSError:
                pass
        if hasattr(self, 'btn_queue_mode'):
            self.btn_queue_mode.setChecked(self.queue_mode_enabled)
            self.btn_queue_mode.setText('Queue Mode: ON' if self.queue_mode_enabled else 'Queue Mode: OFF')

    def promote_history_to_queue(self, entry: dict) -> None:
        """Item #14: Add a Recent History entry into the active Playback Queue."""
        txt = str(entry.get('text', '')).strip()
        if not txt:
            return
        title = str(entry.get('title') or txt[:45]).strip()
        self.queue_items.append({
            'id': f'{int(time.time() * 1000)}',
            'title': title,
            'text': txt,
            'added_at': time.time(),
        })
        self.save_to_disk()
        self._rebuild_list()

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)

        self.card = QFrame(self)
        self.card.setObjectName('queueCard')
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        # Header (Draggable)
        self.header = QFrame(self.card)
        self.header.setObjectName('queueHeader')
        self.header.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
        self.header_layout = QHBoxLayout(self.header)
        h_layout = self.header_layout
        h_layout.setContentsMargins(12, 8, 8, 8)
        h_layout.setSpacing(6)

        self.header_icon_lbl = QLabel()
        self.header_icon_lbl.setPixmap(lucide_pixmap('list-music', '#4F46E5' if getattr(self, '_current_theme', '') == 'light' else '#818CF8', 16))
        h_layout.addWidget(self.header_icon_lbl)

        self.header_title_lbl = QLabel('Playback Queue')
        self.header_title_lbl.setObjectName('queueHeaderTitle')
        h_layout.addWidget(self.header_title_lbl)

        self.count_badge = QLabel('0')
        self.count_badge.setObjectName('queueCountBadge')
        h_layout.addWidget(self.count_badge)

        self.runtime_lbl = QLabel('')
        self.runtime_lbl.setObjectName('queueRuntimeLabel')
        self.runtime_lbl.setStyleSheet('color: #9CA3AF; font-size: 11px; font-weight: 500;')
        self.runtime_lbl.setVisible(False)
        h_layout.addWidget(self.runtime_lbl)
        h_layout.addStretch(1)

        # Header Mini Buttons
        self.btn_open_file = self._make_mini_btn('folder-open', 'Open PDF / EPUB / Text File or URL…')
        self.btn_open_file.clicked.connect(lambda: self.openFileUrlRequested.emit())
        h_layout.addWidget(self.btn_open_file)

        self.btn_add = self._make_mini_btn('plus', 'Add current selection to queue')
        self.btn_add.clicked.connect(self.enqueue_current_selection)
        h_layout.addWidget(self.btn_add)

        self.btn_play_all = self._make_mini_btn('play', 'Play Queue from Beginning', accent=True)
        self.btn_play_all.clicked.connect(lambda: self.playQueueRequested.emit())
        h_layout.addWidget(self.btn_play_all)

        self.btn_loop = self._make_mini_btn('repeat', 'Toggle Loop Queue')
        self.btn_loop.setCheckable(True)
        self.btn_loop.clicked.connect(self._toggle_loop)
        h_layout.addWidget(self.btn_loop)

        self.btn_clear = self._make_mini_btn('trash-2', 'Clear Queue')
        self.btn_clear.clicked.connect(self.clear_queue)
        h_layout.addWidget(self.btn_clear)

        self.btn_close = self._make_mini_btn('x', 'Close Queue')
        self.btn_close.clicked.connect(self.hide)
        h_layout.addWidget(self.btn_close)

        card_layout.addWidget(self.header)

        # Item #14: Sub-bar with Queue / Recent History tabs + Queue Mode toggle
        self.tab_bar = QFrame(self.card)
        self.tab_bar.setObjectName('queueTabBar')
        self.tab_bar_layout = QHBoxLayout(self.tab_bar)
        tb_layout = self.tab_bar_layout
        tb_layout.setContentsMargins(10, 4, 10, 4)
        tb_layout.setSpacing(6)

        self.btn_tab_queue = QPushButton('Queue')
        self.btn_tab_queue.setCheckable(True)
        self.btn_tab_queue.setChecked(True)
        self.btn_tab_queue.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_tab_queue.clicked.connect(lambda: self.switch_tab('queue'))
        tb_layout.addWidget(self.btn_tab_queue)

        self.btn_tab_history = QPushButton('Recent History')
        self.btn_tab_history.setCheckable(True)
        self.btn_tab_history.setChecked(False)
        self.btn_tab_history.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_tab_history.clicked.connect(lambda: self.switch_tab('history'))
        tb_layout.addWidget(self.btn_tab_history)

        tb_layout.addStretch(1)

        self.btn_queue_mode = QPushButton('Queue Mode: ON' if self.queue_mode_enabled else 'Queue Mode: OFF')
        self.btn_queue_mode.setCheckable(True)
        self.btn_queue_mode.setChecked(self.queue_mode_enabled)
        self.btn_queue_mode.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_queue_mode.setToolTip('When ON, Super+S appends new selections to the queue instead of interrupting current speech')
        self.btn_queue_mode.clicked.connect(lambda checked: self.set_queue_mode(checked))
        tb_layout.addWidget(self.btn_queue_mode)

        card_layout.addWidget(self.tab_bar)

        # Scrollable Content Area
        self.scroll = QScrollArea(self.card)
        self.scroll.setObjectName('queueScroll')
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.list_container = QWidget()
        self.list_container.setObjectName('queueListContainer')
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(8, 8, 8, 8)
        self.list_layout.setSpacing(6)
        self.scroll.setWidget(self.list_container)

        card_layout.addWidget(self.scroll, 1)
        outer.addWidget(self.card)

        self.apply_theme()
        self.load_from_disk(force=True)

    def _style_queue_controls(self, theme: str) -> None:
        is_light = (theme == 'light')
        tab_style = (
            'QPushButton { font-size: 11px; padding: 3px 8px; border-radius: 5px; '
            f'background: transparent; color: {"#334155" if is_light else "#CBD5E1"}; border: 1px solid transparent; }} '
            'QPushButton:checked { background-color: #4F46E5; color: #FFFFFF; font-weight: 600; }'
        )
        if hasattr(self, 'btn_tab_queue'):
            self.btn_tab_queue.setStyleSheet(tab_style)
        if hasattr(self, 'btn_tab_history'):
            self.btn_tab_history.setStyleSheet(tab_style)
        if hasattr(self, 'btn_queue_mode'):
            if is_light:
                qm_style = (
                    'QPushButton { font-size: 10px; font-weight: 600; padding: 2px 7px; border-radius: 5px; '
                    'background-color: #F1F5F9; color: #334155; border: 1px solid rgba(15, 23, 42, 0.18); } '
                    'QPushButton:hover { background-color: #E2E8F0; color: #0F172A; } '
                    'QPushButton:checked { background-color: #059669; color: #FFFFFF; border-color: #10B981; font-weight: 600; }'
                )
            else:
                qm_style = (
                    'QPushButton { font-size: 10px; font-weight: 600; padding: 2px 7px; border-radius: 5px; '
                    'background-color: #1E212B; color: #CBD5E1; border: 1px solid rgba(148, 163, 184, 0.32); } '
                    'QPushButton:hover { background-color: #282C3A; color: #F8FAFC; } '
                    'QPushButton:checked { background-color: #059669; color: #FFFFFF; border-color: #10B981; font-weight: 600; }'
                )
            self.btn_queue_mode.setStyleSheet(qm_style)

    def set_docked_mode(self, docked: bool) -> None:
        """Eliminate redundant chrome when embedded inside FloatingPlayerWindow.docked_stack."""
        self._docked_mode = bool(docked)
        if hasattr(self, 'header_icon_lbl'):
            self.header_icon_lbl.setVisible(not self._docked_mode)
        if hasattr(self, 'header_title_lbl'):
            self.header_title_lbl.setVisible(not self._docked_mode)
        if hasattr(self, 'btn_close'):
            self.btn_close.setVisible(not self._docked_mode)
        if hasattr(self, 'tab_bar'):
            self.tab_bar.setVisible(not self._docked_mode)
        if hasattr(self, 'header') and hasattr(self, 'header_layout'):
            if self._docked_mode:
                self.header.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
                self.header_layout.setContentsMargins(6, 2, 6, 2)
                self.header_layout.setSpacing(5)
                self.header.setFixedHeight(28)
                # Move Queue Mode pill into the single slim 28px action bar
                if hasattr(self, 'btn_queue_mode') and hasattr(self, 'tab_bar_layout'):
                    self.tab_bar_layout.removeWidget(self.btn_queue_mode)
                    self.btn_queue_mode.setParent(self.header)
                    self.header_layout.insertWidget(0, self.btn_queue_mode)
                    self.btn_queue_mode.setVisible(True)
            else:
                self.header.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
                self.header_layout.setContentsMargins(12, 8, 8, 8)
                self.header_layout.setSpacing(6)
                self.header.setMinimumHeight(0)
                self.header.setMaximumHeight(16777215)
                if hasattr(self, 'btn_queue_mode') and hasattr(self, 'tab_bar_layout'):
                    self.header_layout.removeWidget(self.btn_queue_mode)
                    self.btn_queue_mode.setParent(self.tab_bar)
                    self.tab_bar_layout.addWidget(self.btn_queue_mode)
        self._theme_applied = False
        self.apply_theme(self._current_theme or None)

    def switch_tab(self, tab: str) -> None:
        self.active_tab = 'history' if tab == 'history' else 'queue'
        if hasattr(self, 'btn_tab_queue'):
            self.btn_tab_queue.setChecked(self.active_tab == 'queue')
        if hasattr(self, 'btn_tab_history'):
            self.btn_tab_history.setChecked(self.active_tab == 'history')
        if self.active_tab == 'history':
            self._rebuild_history_list()
        else:
            self._rebuild_list()

    def _rebuild_history_list(self, config_dir: Optional[str] = None) -> None:
        """Render Recent Documents + Recent History entries with 1-click Replay and Promote-to-Queue buttons."""
        while self.list_layout.count():
            child = self.list_layout.takeAt(0)
            w = child.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        # Recent Documents (PDF / EPUB / TXT bookmarks from tts_reader when available)
        recent_docs = []
        try:
            from tts_reader import list_recent_documents
            recent_docs = list_recent_documents(limit=5) or []
        except Exception:
            recent_docs = []

        if recent_docs:
            doc_hdr = QLabel('Recent Documents')
            doc_hdr.setStyleSheet('color: #818CF8; font-size: 10px; font-weight: 700; padding: 2px 4px;')
            self.list_layout.addWidget(doc_hdr)
            for doc in recent_docs:
                d_path = str(doc.get('path', '') or '').strip()
                if not d_path:
                    continue
                d_title = str(doc.get('title') or os.path.basename(d_path)).strip()
                pct = doc.get('progress_pct')
                pct_str = f' · {int(round(float(pct)))}%' if pct is not None else ''
                d_row = QFrame()
                d_row.setProperty('class', 'queueItem')
                drl = QHBoxLayout(d_row)
                drl.setContentsMargins(8, 5, 8, 5)
                drl.setSpacing(6)
                d_lbl = QLabel(f'<b>{html.escape(d_title[:58])}</b><br><span style="font-size:10px;color:#9CA3AF;">Document{pct_str}</span>')
                d_lbl.setTextFormat(Qt.TextFormat.RichText)
                d_lbl.setWordWrap(True)
                d_lbl.setToolTip(d_path)
                drl.addWidget(d_lbl, 1)
                b_doc_play = self._make_mini_btn('play', 'Resume document', accent=True)
                b_doc_play.clicked.connect(
                    lambda _=False, p=d_path: subprocess.Popen(
                        ['bash', os.path.join(SCRIPT_DIR, 'speak.sh'), '--file', p],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                        env=get_sanitized_env(),
                    )
                )
                drl.addWidget(b_doc_play)
                self.list_layout.addWidget(d_row)

        records = list(reversed(load_spoken_history(limit=30, config_dir=config_dir)))
        if not records and not recent_docs:
            empty = QLabel('No recent spoken history yet.')
            empty.setObjectName('queueEmptyLabel')
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch(1)
            return

        if recent_docs and records:
            hist_hdr = QLabel('Recent Clips')
            hist_hdr.setStyleSheet('color: #9CA3AF; font-size: 10px; font-weight: 700; padding: 4px 4px 2px 4px;')
            self.list_layout.addWidget(hist_hdr)

        for rec in records:
            row = QFrame()
            row.setProperty('class', 'queueItem')
            rl = QHBoxLayout(row)
            rl.setContentsMargins(8, 6, 8, 6)
            rl.setSpacing(6)

            txt = str(rec.get('text', '')).strip()
            title = str(rec.get('title') or txt[:42]).strip()
            lang = str(rec.get('lang', 'en')).upper()
            ts = str(rec.get('timestamp', '')).replace('T', ' ')[-8:]
            dur_est = float(rec.get('duration_est', 0.0) or 0.0)
            lbl = QLabel(f'<b>{html.escape(title[:58])}</b><br><span style="font-size:10px;color:#9CA3AF;">[{lang}] {format_time(dur_est)} · {ts}</span>')
            lbl.setTextFormat(Qt.TextFormat.RichText)
            lbl.setWordWrap(True)
            lbl.setToolTip(txt[:300])
            rl.addWidget(lbl, 1)

            btn_play = self._make_mini_btn('play', 'Replay immediately (uses audio cache)', accent=True)
            btn_play.clicked.connect(lambda _=False, t=txt: self.replayTextRequested.emit(t))
            rl.addWidget(btn_play)

            btn_prom = self._make_mini_btn('plus', 'Promote to Playback Queue')
            btn_prom.clicked.connect(lambda _=False, r=rec: self.promote_history_to_queue(r))
            rl.addWidget(btn_prom)

            self.list_layout.addWidget(row)
        self.list_layout.addStretch(1)

    def apply_theme(self, theme: Optional[str] = None):
        target = theme or get_effective_theme(QApplication.instance())
        if target == getattr(self, '_current_theme', None) and getattr(self, '_theme_applied', False):
            return
        self._current_theme = target
        self._theme_applied = True
        self.setStyleSheet(get_queue_stylesheet(target, docked=getattr(self, '_docked_mode', False)))
        self._style_queue_controls(target)
        for btn in (
            getattr(self, 'btn_open_file', None),
            getattr(self, 'btn_add', None),
            getattr(self, 'btn_play_all', None),
            getattr(self, 'btn_loop', None),
            getattr(self, 'btn_clear', None),
            getattr(self, 'btn_close', None),
        ):
            if btn is not None:
                iname = btn.property('iconName')
                is_acc = btn.property('isAccent')
                if iname:
                    color = '#FFFFFF' if is_acc else ('#475569' if target == 'light' else '#D1D5DB')
                    btn.setIcon(lucide_icon(iname, color, 13))

        if hasattr(self, 'header_icon_lbl'):
            self.header_icon_lbl.setPixmap(lucide_pixmap('list-music', '#4F46E5' if target == 'light' else '#818CF8', 16))
        self.count_badge.setText(str(len(self.queue_items)))
        self._update_runtime_summary()
        if self.active_tab == 'history':
            self._rebuild_history_list()
        else:
            self._rebuild_list()

    def _make_mini_btn(self, icon_name: str, tooltip: str, accent: bool = False) -> QPushButton:
        btn = QPushButton()
        btn.setProperty('class', 'queueMiniBtn queueMiniBtnAccent' if accent else 'queueMiniBtn')
        btn.setProperty('iconName', icon_name)
        btn.setProperty('isAccent', accent)
        icon_color = '#FFFFFF' if accent else ('#475569' if getattr(self, '_current_theme', '') == 'light' else '#D1D5DB')
        btn.setIcon(lucide_icon(icon_name, icon_color, 13))
        btn.setIconSize(QSize(13, 13))
        btn.setToolTip(tooltip)
        btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        return btn

    def _restore_position(self):
        pos = load_ui_positions().get('queue_window')
        primary = QApplication.primaryScreen()
        avail = primary.availableGeometry() if primary else QRect(0, 0, 1920, 1080)
        target_x = max(40, int(avail.right()) - 380)
        target_y = max(180, int(avail.bottom()) - 520)

        if pos and isinstance(pos.get('x'), int) and isinstance(pos.get('y'), int):
            px, py = pos['x'], pos['y']
            target_pt = QPoint(px, py)
            screen = QApplication.screenAt(target_pt) or primary
            if screen is not None:
                s_avail = screen.availableGeometry()
                target_x = max(int(s_avail.left()) + 10, min(px, int(s_avail.right()) - self.width() - 10))
                target_y = max(int(s_avail.top()) + 10, min(py, int(s_avail.bottom()) - 260))
        self.move(target_x, target_y)

    def load_from_disk(self, force: bool = False) -> bool:
        try:
            mtime = os.path.getmtime(QUEUE_FILE) if os.path.exists(QUEUE_FILE) else 0.0
        except OSError:
            mtime = 0.0
        if not force and mtime == self._last_mtime:
            return False
        self._last_mtime = mtime
        try:
            with open(QUEUE_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            self.queue_items = data.get('items', [])
            self.loop_enabled = bool(data.get('loop', False))
            self.btn_loop.setChecked(self.loop_enabled)
        except Exception:
            self.queue_items = []
        self.count_badge.setText(str(len(self.queue_items)))
        self._update_runtime_summary()
        if self.active_tab == 'history':
            self._rebuild_history_list()
        else:
            self._rebuild_list()
        return True

    def save_to_disk(self):
        data = {
            'items': self.queue_items,
            'current_index': self.current_index,
            'is_playing': self.is_playing_from_queue,
            'loop': self.loop_enabled,
        }
        tmp = QUEUE_FILE + '.tmp'
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, QUEUE_FILE)
            self._last_mtime = os.path.getmtime(QUEUE_FILE)
        except Exception:
            pass

    def estimate_total_duration(self) -> float:
        """Estimate total base listening duration (seconds at 1.0x) across all queued items."""
        total = 0.0
        for item in self.queue_items:
            txt = str(item.get('text', '') or '')
            if txt.strip():
                total += max(1.2, len(txt) / 14.5)
        return total

    def set_playback_speed(self, speed: float) -> None:
        """Update queue runtime header display when player playback speed changes."""
        try:
            spd = round(max(0.25, min(3.0, float(speed))), 2)
        except (TypeError, ValueError):
            spd = 1.0
        if abs(spd - getattr(self, 'playback_speed', 1.0)) >= 0.01:
            self.playback_speed = spd
            self._update_runtime_summary()

    def _update_runtime_summary(self) -> None:
        if not hasattr(self, 'runtime_lbl'):
            return
        if not self.queue_items:
            self.runtime_lbl.setText('')
            self.runtime_lbl.setVisible(False)
            self._runtime_plain_text = ''
            return
        est_sec = self.estimate_total_duration()
        spd = getattr(self, 'playback_speed', 1.0) or 1.0
        theme = getattr(self, '_current_theme', 'dark')
        plain = f"~{format_duration_with_speed(est_sec, spd)}"
        self._runtime_plain_text = plain
        self.runtime_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.runtime_lbl.setText(f"~{format_duration_with_speed_html(est_sec, spd, theme=theme)}")
        self.runtime_lbl.setStyleSheet(
            f"color: {'#475569' if theme == 'light' else '#9CA3AF'}; font-size: 11px; font-weight: 500;"
        )
        if abs(spd - 1.0) >= 0.01:
            self.runtime_lbl.setToolTip(
                f"Estimated queue total: ~{format_time(est_sec)} · At {spd:g}x speed: ~{format_time(est_sec / spd)}"
            )
        else:
            self.runtime_lbl.setToolTip(f"Estimated queue total: ~{format_time(est_sec)}")
        self.runtime_lbl.setVisible(True)

    def _rebuild_list(self):
        while self.list_layout.count():
            child = self.list_layout.takeAt(0)
            w = child.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        self.count_badge.setText(str(len(self.queue_items)))
        self._update_runtime_summary()
        has_items = len(self.queue_items) > 0
        self.btn_play_all.setVisible(has_items)
        self.btn_clear.setVisible(has_items)

        if not has_items:
            empty = QWidget()
            el = QVBoxLayout(empty)
            el.setContentsMargins(12, 18, 12, 18)
            el.setSpacing(6)
            ic = QLabel()
            is_light = getattr(self, '_current_theme', '') == 'light'
            ic.setPixmap(lucide_pixmap('list-music', '#94A3B8' if is_light else '#4B5563', 32))
            ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.addWidget(ic)
            t1 = QLabel('Queue is empty')
            t1.setProperty('class', 'queueEmptyTitle')
            t1.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.addWidget(t1)
            t2 = QLabel('Highlight text anywhere and click +\nor run: speak.sh --queue')
            t2.setProperty('class', 'queueEmptySub')
            t2.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.addWidget(t2)
            self.list_layout.addWidget(empty)
            return

        for idx, item in enumerate(self.queue_items):
            playing_this = self.is_playing_from_queue and idx == self.current_index
            row = QFrame()
            row.setProperty('class', 'queueItemPlaying' if playing_this else 'queueItem')
            row.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            rl = QHBoxLayout(row)
            rl.setContentsMargins(8, 7, 8, 7)
            rl.setSpacing(8)

            badge = QLabel()
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setProperty('class', 'queueBadgePlaying' if playing_this else 'queueBadge')
            if playing_this:
                badge.setPixmap(lucide_pixmap('volume-2', '#FFFFFF', 13))
            else:
                badge.setText(str(idx + 1))
            rl.addWidget(badge)

            title_text = item.get('title') or 'Untitled Selection'
            display_title = title_text[:58] + '…' if len(title_text) > 59 else title_text
            lbl = QLabel(display_title)
            lbl.setProperty('class', 'queueItemTitlePlaying' if playing_this else 'queueItemTitle')
            lbl.setWordWrap(True)
            lbl.setToolTip(item.get('text', '')[:300])
            rl.addWidget(lbl, 1)

            if idx > 0:
                b_up = self._make_mini_btn('chevron-up', 'Move Up')
                b_up.clicked.connect(lambda _, i=idx: self.move_item(i, i - 1))
                rl.addWidget(b_up)
            if idx < len(self.queue_items) - 1:
                b_dn = self._make_mini_btn('chevron-down', 'Move Down')
                b_dn.clicked.connect(lambda _, i=idx: self.move_item(i, i + 1))
                rl.addWidget(b_dn)

            b_rm = self._make_mini_btn('x', 'Remove from Queue')
            b_rm.clicked.connect(lambda _, i=idx: self.remove_item(i))
            rl.addWidget(b_rm)

            row.mousePressEvent = lambda e, i=idx: (
                self.playItemRequested.emit(i) if e.button() == Qt.MouseButton.LeftButton else None
            )
            self.list_layout.addWidget(row)

        self.list_layout.addStretch(1)

    def _toggle_loop(self):
        self.loop_enabled = self.btn_loop.isChecked()
        self.save_to_disk()

    def enqueue_current_selection(self):
        subprocess.Popen(
            ['bash', os.path.join(SCRIPT_DIR, 'speak.sh'), '--queue'],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def move_item(self, from_idx: int, to_idx: int):
        if 0 <= from_idx < len(self.queue_items) and 0 <= to_idx < len(self.queue_items):
            item = self.queue_items.pop(from_idx)
            self.queue_items.insert(to_idx, item)
            if self.current_index == from_idx:
                self.current_index = to_idx
            elif from_idx < self.current_index <= to_idx:
                self.current_index -= 1
            elif to_idx <= self.current_index < from_idx:
                self.current_index += 1
            self.save_to_disk()
            self._rebuild_list()

    def remove_item(self, idx: int):
        if 0 <= idx < len(self.queue_items):
            self.queue_items.pop(idx)
            if idx < self.current_index:
                self.current_index -= 1
            elif idx == self.current_index:
                self.is_playing_from_queue = False
                self.current_index = -1
            self.save_to_disk()
            self._rebuild_list()

    def clear_queue(self):
        self.queue_items.clear()
        self.current_index = -1
        self.is_playing_from_queue = False
        self.save_to_disk()
        self._rebuild_list()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.header.underMouse():
            self._dragging = True
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.header.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
            event.accept()

    def mouseMoveEvent(self, event):
        if self._dragging:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event):
        if self._dragging:
            self._dragging = False
            self.header.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
            save_ui_position('queue_window', self.x(), self.y())
            event.accept()



# ── Closed Captions / Subtitles Overlay (SubtitleCanvas + SubtitlesWindow) ────

class SubtitleCanvas(QWidget):
    """
    Custom-painted wide cinema subtitle canvas.
    Wraps words manually using QFontMetrics against the actual target inner width
    (max_text_w = target_w - 44), rendering smooth 1.42x line height and a real
    rounded active-word karaoke pill (6px radius, 5px horizontal / 2px vertical
    padding) with zero width jitter.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._words: List[str] = []
        self._active_idx: int = -1
        self._karaoke_mode: bool = False
        self._font_size_pt: int = 16
        self._text_color: QColor = QColor('#FFFFFF')
        self._pill_color: QColor = QColor('#4F46E5')
        self._target_w: int = 900
        self._force_full_width: bool = False
        self._is_rtl: bool = False
        self._cached_lines: List[List[Tuple[int, str, float]]] = []
        self._cached_line_widths: List[float] = []
        self._cached_max_line_w: float = 0.0
        self._cached_line_h: int = 28
        self._cached_total_h: int = 28
        self._cached_wrap_w: int = -1
        self._font: QFont = self._make_font(16)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)

    @staticmethod
    def _make_font(pt: int) -> QFont:
        f = QFont()
        f.setStyleHint(QFont.StyleHint.SansSerif)
        f.setFamily('Sans Serif')
        f.setPointSize(max(10, min(36, int(pt))))
        f.setWeight(QFont.Weight.DemiBold)
        return f

    def set_style(self, font_size_pt: int, text_color: str = '#FFFFFF', pill_color: str = '#4F46E5') -> None:
        new_pt = max(10, min(36, int(font_size_pt)))
        font_changed = (new_pt != self._font_size_pt)
        self._font_size_pt = new_pt
        self._text_color = QColor(text_color) if QColor(text_color).isValid() else QColor('#FFFFFF')
        self._pill_color = QColor(pill_color) if QColor(pill_color).isValid() else QColor('#4F46E5')
        if font_changed:
            self._font = self._make_font(new_pt)
            self._cached_wrap_w = -1
            self._recompute_layout()
            self.updateGeometry()
        self.update()

    def set_target_width(self, target_w: int, force_full_width: bool = False) -> None:
        tw = max(240, int(target_w))
        if tw != self._target_w or force_full_width != self._force_full_width:
            self._target_w = tw
            self._force_full_width = bool(force_full_width)
            self._cached_wrap_w = -1
            self._recompute_layout()
            self.updateGeometry()
            self.update()

    def set_content(self, words: List[str], active_idx: int = -1, karaoke_mode: bool = False) -> bool:
        """Update words & active karaoke index. Returns True if layout/text changed (not just word tick)."""
        clean_words = [str(w) for w in words if str(w).strip()]
        words_changed = (clean_words != self._words)
        self._words = clean_words
        self._active_idx = active_idx
        self._karaoke_mode = bool(karaoke_mode)
        if words_changed:
            joined = ' '.join(clean_words)
            self._is_rtl = any('\u0600' <= ch <= '\u06FF' for ch in joined)
            self._cached_wrap_w = -1
            self._recompute_layout()
            self.updateGeometry()
        self.update()
        return words_changed

    def set_plain_text(self, text: str) -> bool:
        words = [w for w in str(text or '').strip().split() if w]
        return self.set_content(words, active_idx=-1, karaoke_mode=False)

    def clear(self) -> None:
        self.set_content([], active_idx=-1, karaoke_mode=False)

    def _recompute_layout(self, override_max_text_w: Optional[int] = None) -> None:
        max_text_w = max(180, int(override_max_text_w if override_max_text_w is not None else (self._target_w - 44)))
        if max_text_w == self._cached_wrap_w and self._cached_lines is not None:
            return
        self._cached_wrap_w = max_text_w
        fm = QFontMetrics(self._font)
        space_w = float(max(fm.horizontalAdvance(' '), 8))
        line_h = max(18, int(round(fm.height() * 1.42)))
        self._cached_line_h = line_h

        lines: List[List[Tuple[int, str, float]]] = []
        line_widths: List[float] = []
        cur_line: List[Tuple[int, str, float]] = []
        cur_w = 0.0

        for idx, w_str in enumerate(self._words):
            ww = float(fm.horizontalAdvance(w_str))
            if cur_line and (cur_w + space_w + ww > max_text_w):
                lines.append(cur_line)
                line_widths.append(cur_w)
                cur_line = [(idx, w_str, ww)]
                cur_w = ww
            else:
                if cur_line:
                    cur_w += space_w
                cur_line.append((idx, w_str, ww))
                cur_w += ww

        if cur_line:
            lines.append(cur_line)
            line_widths.append(cur_w)

        self._cached_lines = lines
        self._cached_line_widths = line_widths
        self._cached_max_line_w = max(line_widths) if line_widths else 0.0
        self._cached_total_h = max(line_h, len(lines) * line_h) if lines else line_h

    def sizeHint(self) -> QSize:
        self._recompute_layout()
        if self._force_full_width:
            w = self._target_w
        elif self._words:
            w = int(min(math.ceil(self._cached_max_line_w) + 40, self._target_w))
            w = max(160, w)
        else:
            w = min(280, self._target_w)
        h = self._cached_total_h + 20
        return QSize(w, h)

    def minimumSizeHint(self) -> QSize:
        sz = self.sizeHint()
        return QSize(min(160, sz.width()), sz.height())

    def paintEvent(self, event):
        if not self._words:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setFont(self._font)

        inner_wrap_w = max(180, self.width() - 32)
        self._recompute_layout(override_max_text_w=inner_wrap_w)

        fm = QFontMetrics(self._font)
        space_w = float(max(fm.horizontalAdvance(' '), 8))
        line_h = self._cached_line_h
        total_h = self._cached_total_h
        start_y = max(6.0, (float(self.height()) - float(total_h)) / 2.0)

        past_color = QColor(self._text_color)
        past_color.setAlpha(int(round(255 * 0.48)))
        active_text_color = QColor('#FFFFFF')

        for l_idx, line in enumerate(self._cached_lines):
            lw = self._cached_line_widths[l_idx]
            y_top = start_y + l_idx * line_h
            glyph_top = y_top + (line_h - fm.height()) / 2.0
            baseline_y = glyph_top + fm.ascent()

            if self._is_rtl:
                cursor_x = (float(self.width()) + lw) / 2.0
                for widx, w_str, ww in line:
                    wx = cursor_x - ww
                    self._draw_word(
                        painter, widx, w_str, wx, glyph_top, baseline_y, ww, fm.height(),
                        past_color, active_text_color,
                    )
                    cursor_x = wx - space_w
            else:
                cursor_x = (float(self.width()) - lw) / 2.0
                for widx, w_str, ww in line:
                    self._draw_word(
                        painter, widx, w_str, cursor_x, glyph_top, baseline_y, ww, fm.height(),
                        past_color, active_text_color,
                    )
                    cursor_x += ww + space_w

        painter.end()

    def _draw_word(
        self,
        painter: QPainter,
        widx: int,
        w_str: str,
        wx: float,
        glyph_top: float,
        baseline_y: float,
        ww: float,
        glyph_h: int,
        past_color: QColor,
        active_text_color: QColor,
    ) -> None:
        if self._karaoke_mode and self._active_idx >= 0:
            if widx == self._active_idx:
                pill_rect = QRectF(wx - 5.0, glyph_top - 2.0, ww + 10.0, float(glyph_h) + 4.0)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._pill_color)
                painter.drawRoundedRect(pill_rect, 6.0, 6.0)
                painter.setPen(active_text_color)
                painter.drawText(QPoint(int(round(wx)), int(round(baseline_y))), w_str)
                return
            elif widx < self._active_idx:
                painter.setPen(past_color)
                painter.drawText(QPoint(int(round(wx)), int(round(baseline_y))), w_str)
                return
        painter.setPen(self._text_color)
        painter.drawText(QPoint(int(round(wx)), int(round(baseline_y))), w_str)


class SubtitlesWindow(QWidget):
    """
    Floating, translucent, movie-style wide cinema subtitle / Closed Captions (CC)
    overlay with real-time word-level karaoke tracking and rounded pill highlights.
    """
    def __init__(self, controller: MPVTimelineController, config_dir: Optional[str] = None):
        super().__init__(None)
        self.controller = controller
        self.config_dir = config_dir or CONFIG_DIR
        self.setWindowTitle('Subtitles')
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._segment_words: Dict[int, List[Dict[str, Any]]] = {}
        self._current_session_id: str = ''
        self._active_idx: int = -1
        self._active_text: str = ''
        self._last_word_idx: int = -2
        self._last_canvas_size: QSize = QSize(0, 0)
        self.position_mode: str = 'bottom_center'
        self.karaoke_enabled: bool = True
        self.auto_show: bool = False
        self.font_size: int = 16
        self.width_percent: int = 80
        self.text_color: str = '#FFFFFF'
        self._sentence_groups: List[dict] = []
        self._edit_mode: bool = False
        self._custom_width_px: Optional[int] = None
        self._preview_until: float = 0.0
        self._last_wmctrl_time: float = 0.0
        self._anchor_pos: Optional[QPoint] = None
        self._dragging_sub: bool = False
        self._resizing_sub_edges: Qt.Edge = Qt.Edge(0)
        self._drag_sub_offset: QPoint = QPoint(0, 0)
        self._resize_start_geo: QRect = QRect()
        self._resize_start_global: QPoint = QPoint(0, 0)
        self.setMouseTracking(True)

        self._build_ui()
        self.load_settings()

    def contextMenuEvent(self, event):
        """Right-click menu for subtitle control: move, lock, close."""
        menu = QMenu(self)

        lock_text = 'Unlock' if getattr(self, '_edit_mode', False) else 'Lock'
        lock_action = menu.addAction(lock_text)
        lock_action.triggered.connect(self._toggle_edit_mode)

        move_action = menu.addAction('Move')
        move_action.triggered.connect(self._enter_move_mode)

        close_action = menu.addAction('Close')
        close_action.triggered.connect(self.hide)

        menu.addSeparator()

        click_through_action = menu.addAction('Toggle Click-Through')
        click_through_action.setCheckable(True)
        click_through_action.setChecked(not getattr(self, '_cfg_click_through', False))
        click_through_action.triggered.connect(self._toggle_click_through)

        menu.exec(event.globalPos())

    def _toggle_edit_mode(self):
        """Toggle edit mode for subtitle move/resize."""
        from tts_text_processor import TTSSettingsStore
        self._edit_mode = not getattr(self, '_edit_mode', False)
        self._dragging_sub = False
        self._resizing_sub_edges = Qt.Edge(0)
        if self._edit_mode:
            self.eb_hint.show()
            self.btn_lock_subs.setText('Unlock')
        else:
            self.eb_hint.hide()
            self.btn_lock_subs.setText('Lock')
            # Save position/size when locking
            try:
                TTSSettingsStore(CONFIG_DIR).save({
                    'subtitles_cx': self._anchor_pos.x() if self._anchor_pos else 0,
                    'subtitles_by': self._anchor_pos.y() if self._anchor_pos else 0,
                    'subtitles_width_percent': self.width_percent,
                })
            except Exception:
                pass

    def _enter_move_mode(self):
        """Enter drag mode to move subtitles."""
        self._dragging_sub = True
        # Offset will be set on the next mouse press event

    def _toggle_click_through(self):
        """Toggle click-through mode for subtitles."""
        self._cfg_click_through = not getattr(self, '_cfg_click_through', False)
        # Apply the flag to window
        if self._cfg_click_through:
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        else:
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.show()  # Required to apply attribute changes

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(0)

        self.card = QFrame(self)
        self.card.setObjectName('subtitlesCard')
        self.card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(8, 6, 8, 6)
        card_layout.setSpacing(4)

        # Compact interactive Move/Resize bar (only visible when unlocked for visual adjustment)
        self.edit_bar = QFrame(self.card)
        eb_layout = QHBoxLayout(self.edit_bar)
        eb_layout.setContentsMargins(4, 0, 4, 2)
        eb_layout.setSpacing(6)
        self.eb_hint = QLabel('Drag to move · Drag edges to resize · Scroll: font')
        self.eb_hint.setStyleSheet('color: #A5B4FC; font-size: 10px; font-weight: 600;')
        self.eb_hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.eb_hint.setMinimumWidth(0)
        eb_layout.addWidget(self.eb_hint, 1)

        self.btn_center_subs = QPushButton('Center')
        self.btn_center_subs.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_center_subs.setStyleSheet(
            'QPushButton { background-color: rgba(255, 255, 255, 0.10); color: #E2E8F0; font-size: 10px; '
            'font-weight: 600; padding: 2px 7px; border-radius: 4px; border: 1px solid rgba(255, 255, 255, 0.16); } '
            'QPushButton:hover { background-color: rgba(255, 255, 255, 0.18); color: #FFFFFF; }'
        )
        self.btn_center_subs.clicked.connect(self._center_on_active_screen)
        eb_layout.addWidget(self.btn_center_subs)

        self.btn_lock_subs = QPushButton('Lock')
        self.btn_lock_subs.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_lock_subs.setStyleSheet(
            'QPushButton { background-color: #4F46E5; color: #FFFFFF; font-size: 10px; '
            'font-weight: 600; padding: 2px 8px; border-radius: 4px; border: none; } '
            'QPushButton:hover { background-color: #6366F1; }'
        )
        self.btn_lock_subs.clicked.connect(lambda: self.set_edit_mode(False))
        eb_layout.addWidget(self.btn_lock_subs)
        self.edit_bar.setVisible(False)
        card_layout.addWidget(self.edit_bar)

        # Crisp custom-painted cinema subtitle canvas
        self.canvas = SubtitleCanvas(self.card)
        card_layout.addWidget(self.canvas)

        # Internal hidden text/HTML mirror preserved for 100% backward compatibility with tests
        self.lbl_text = QLabel('', self.card)
        self.lbl_text.setObjectName('subtitlesText')
        self.lbl_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_text.setWordWrap(True)
        self.lbl_text.setVisible(False)

        layout.addWidget(self.card)

    def _active_screen(self):
        ref = self._anchor_pos
        if ref is None and (self.isVisible() or self.x() != 0 or self.y() != 0):
            ref = self.frameGeometry().center()
        if ref is None:
            ref = QCursor.pos()
        return QApplication.screenAt(ref) or QGuiApplication.primaryScreen()

    def _save_subtitle_position(self) -> None:
        """Persist both center-X/bottom-Y (cx, by) and legacy (x, y) in ui_positions.json."""
        os.makedirs(CONFIG_DIR, exist_ok=True)
        data = load_ui_positions()
        entry = dict(data.get('subtitles_window') or {}) if isinstance(data.get('subtitles_window'), dict) else {}
        entry['x'] = int(self.x())
        entry['y'] = int(self.y())
        entry['cx'] = int(self.x() + self.width() // 2)
        entry['by'] = int(self.y() + self.height())
        data['subtitles_window'] = entry
        tmp = POSITIONS_FILE + '.tmp'
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, POSITIONS_FILE)
        except Exception:
            pass

    def _center_on_active_screen(self) -> None:
        screen = self._active_screen()
        if not screen:
            return
        geo = screen.availableGeometry()
        x = geo.left() + (geo.width() - self.width()) // 2
        y = max(geo.top() + 8, min(self.y(), geo.bottom() - self.height() - 8))
        if y <= geo.top() + 8:
            y = geo.bottom() - self.height() - 65
        self.move(x, y)
        self._save_subtitle_position()

    def set_plain_text(self, text: str) -> None:
        clean = str(text or '').strip()
        self.canvas.set_plain_text(clean)
        self.lbl_text.setText(f'<span>{html.escape(clean)}</span>' if clean else '')

    def _compute_window_size(self, geo: QRect) -> Tuple[int, int, int]:
        """Compute exact (win_w, win_h, target_card_w) for the current text & width budget."""
        max_screen_w = max(360, int(geo.width() * 0.96))
        if self._edit_mode and self._custom_width_px is not None:
            target_card_w = max(280, min(max_screen_w - 12, int(self._custom_width_px) - 12))
        else:
            target_card_w = max(320, min(max_screen_w - 12, int(geo.width() * (self.width_percent / 100.0)) - 12))

        self.canvas.set_target_width(target_card_w - 16, force_full_width=self._edit_mode)
        canvas_sz = self.canvas.sizeHint()

        if self._edit_mode:
            card_w = max(280, target_card_w)
            edit_h = max(22, self.edit_bar.sizeHint().height()) + 4
        else:
            card_w = max(180, min(target_card_w, canvas_sz.width() + 16))
            edit_h = 0

        win_w = card_w + 12
        win_h = canvas_sz.height() + edit_h + 20
        return win_w, win_h, target_card_w

    def set_edit_mode(self, enabled: bool):
        """Toggle interactive Move & Resize mode for the Cinema Subtitle Strip."""
        self._edit_mode = bool(enabled)
        if hasattr(self, 'edit_bar'):
            self.edit_bar.setVisible(self._edit_mode)
        screen = self._active_screen()
        geo = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)

        if self._edit_mode:
            max_screen_w = max(400, int(geo.width() * 0.96))
            # Lift maximumWidth constraints so the user can always drag wider than any saved %
            self.setMinimumWidth(280)
            self.setMaximumWidth(max_screen_w)
            self.card.setMinimumWidth(0)
            self.card.setMaximumWidth(max_screen_w)
            self.canvas.setMaximumWidth(max_screen_w)
            self.setMinimumHeight(0)
            self.setMaximumHeight(16777215)

            if not self.lbl_text.text().strip():
                self.set_plain_text(
                    'Subtitle preview — drag to move, drag edges to resize, scroll for font size.'
                )
            cfg_w = max(340, int(geo.width() * (self.width_percent / 100.0)))
            self._custom_width_px = max(cfg_w, self.width() if self.isVisible() else cfg_w)

            # Re-realize X11 input mask cleanly so Cinnamon/Muffin accepts mouse drags immediately
            was_vis = self.isVisible()
            if was_vis:
                self.hide()
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
            self.reposition()
            self.show()
            self.raise_()
            self._ensure_stays_on_top(force=True)
        else:
            # Compute width percentage relative to the ACTIVE screen (not primaryScreen)
            if geo.width() > 0 and self.width() > 0:
                pct = max(30, min(95, int(round((self.width() / float(geo.width())) * 100))))
            else:
                pct = self.width_percent
            self.width_percent = pct
            self._custom_width_px = None
            self._save_subtitle_position()
            try:
                TTSSettingsStore(self.config_dir).save({'subtitles_width_percent': str(pct)})
            except Exception:
                pass

            was_vis = self.isVisible()
            if was_vis:
                self.hide()
            self.load_settings(override_width_percent=pct)
            if was_vis:
                self.show()
                self._ensure_stays_on_top(force=True)

    def mousePressEvent(self, event):
        if self._edit_mode and event.button() == Qt.MouseButton.LeftButton:
            edges = detect_resize_edges(self, event.pos(), margin=14)
            if edges & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge):
                self._resizing_sub_edges = edges
                self._resize_start_geo = self.geometry()
                self._resize_start_global = event.globalPosition().toPoint()
                event.accept()
                return
            self._dragging_sub = True
            self._drag_sub_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._edit_mode:
            if self._resizing_sub_edges:
                screen = self._active_screen()
                sgeo = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
                max_w = max(360, int(sgeo.width() * 0.96))
                delta = event.globalPosition().toPoint() - self._resize_start_global
                geo = QRect(self._resize_start_geo)
                old_bottom = geo.bottom()
                if self._resizing_sub_edges & Qt.Edge.RightEdge:
                    new_w = max(280, min(max_w, geo.width() + delta.x()))
                    geo.setWidth(new_w)
                elif self._resizing_sub_edges & Qt.Edge.LeftEdge:
                    new_w = max(280, min(max_w, geo.width() - delta.x()))
                    geo.setLeft(geo.right() - new_w)
                else:
                    new_w = geo.width()

                self._custom_width_px = new_w
                _, new_h, _ = self._compute_window_size(sgeo)
                geo.setTop(max(sgeo.top() + 8, old_bottom - new_h + 1))
                geo.setHeight(new_h)
                self.setGeometry(geo)
                self.canvas.update()
                event.accept()
                return
            if self._dragging_sub:
                self.move(event.globalPosition().toPoint() - self._drag_sub_offset)
                event.accept()
                return
            # Always show arrow cursor - no resize hints on hover
            self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._edit_mode and (self._dragging_sub or self._resizing_sub_edges):
            self._dragging_sub = False
            self._resizing_sub_edges = Qt.Edge(0)
            self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
            self._save_subtitle_position()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def load_settings(self, override_width_percent: Optional[int] = None):
        try:
            store = TTSSettingsStore(self.config_dir)
            st = store.load()
        except Exception:
            st = {}

        click_through = (st.get('subtitles_click_through', 'yes') == 'yes') and not getattr(self, '_edit_mode', False)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, click_through)

        self.position_mode = st.get('subtitles_position', 'bottom_center').lower()
        self.karaoke_enabled = st.get('subtitles_karaoke', 'yes') == 'yes'
        self.auto_show = st.get('subtitles_auto_show', 'no') == 'yes'
        try:
            font_size = int(st.get('subtitles_font_size', '16'))
        except Exception:
            font_size = 16
        self.font_size = max(10, min(36, font_size))
        self.text_color = st.get('subtitles_text_color', '#FFFFFF')
        bg_color = st.get('subtitles_bg_color', '#0A0C10')
        try:
            bg_opacity = float(st.get('subtitles_bg_opacity', '0.85'))
        except Exception:
            bg_opacity = 0.85

        if override_width_percent is not None:
            self.width_percent = max(30, min(95, int(override_width_percent)))
        else:
            try:
                self.width_percent = max(30, min(95, int(st.get('subtitles_width_percent', '80'))))
            except Exception:
                self.width_percent = 80

        hex_clean = bg_color.lstrip('#')
        if len(hex_clean) == 6:
            r = int(hex_clean[0:2], 16)
            g = int(hex_clean[2:4], 16)
            b = int(hex_clean[4:6], 16)
            bg_rgba = f"rgba({r}, {g}, {b}, {bg_opacity:.2f})"
        else:
            bg_rgba = f"rgba(10, 12, 16, {bg_opacity:.2f})"

        self.canvas.set_style(self.font_size, text_color=self.text_color)
        self.setStyleSheet(get_subtitles_stylesheet(bg_rgba=bg_rgba, text_color=self.text_color, font_size_pt=self.font_size))
        self.reposition()

    def wheelEvent(self, event):
        """Item #15: Scroll (in edit mode) or Ctrl+Scroll resizes subtitle font live and persists it."""
        if self._edit_mode or (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            delta = event.angleDelta().y()
            if delta != 0:
                new_sz = max(10, min(36, self.font_size + (1 if delta > 0 else -1)))
                if new_sz != self.font_size:
                    self.font_size = new_sz
                    try:
                        TTSSettingsStore(self.config_dir).save({'subtitles_font_size': str(new_sz)})
                    except Exception:
                        pass
                    self.load_settings(override_width_percent=self.width_percent)
                event.accept()
                return
        super().wheelEvent(event)

    def _ensure_stays_on_top(self, force: bool = False):
        """Ensure SubtitlesWindow stays strictly above maximized windows on Cinnamon/X11."""
        self.raise_()
        if os.environ.get('XDG_SESSION_TYPE', '').lower() == 'wayland' and not os.environ.get('DISPLAY'):
            return
        now = time.time()
        if not force and (now - self._last_wmctrl_time) < 6.0:
            return
        self._last_wmctrl_time = now
        if shutil.which('wmctrl'):
            try:
                wid = int(self.winId())
                if wid:
                    subprocess.Popen(
                        ['wmctrl', '-i', '-r', hex(wid), '-b', 'add,above,sticky'],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
            except Exception:
                pass

    def showEvent(self, event):
        super().showEvent(event)
        self._ensure_stays_on_top(force=True)

    def reposition(self, anchor_pos: Optional[QPoint] = None):
        if anchor_pos is not None:
            self._anchor_pos = QPoint(anchor_pos)
        screen = self._active_screen()
        if not screen:
            return
        geo = screen.availableGeometry()
        max_screen_w = max(360, int(geo.width() * 0.96))

        win_w, win_h, target_card_w = self._compute_window_size(geo)
        self._last_canvas_size = self.canvas.sizeHint()

        if self._edit_mode:
            self.setMinimumWidth(280)
            self.setMaximumWidth(max_screen_w)
            self.card.setMinimumWidth(0)
            self.card.setMaximumWidth(max_screen_w)
            self.canvas.setMaximumWidth(max_screen_w)
        else:
            self.setMinimumWidth(0)
            self.setMaximumWidth(max(win_w, target_card_w + 16))
            self.card.setMinimumWidth(0)
            self.card.setMaximumWidth(max(win_w, target_card_w))
            self.canvas.setMaximumWidth(target_card_w)

        self.setMinimumHeight(0)
        self.setMaximumHeight(16777215)
        self.resize(win_w, win_h)

        w = self.width()
        h = self.height()

        saved_sub = load_ui_positions().get('subtitles_window')
        if isinstance(saved_sub, dict):
            if isinstance(saved_sub.get('cx'), int) and isinstance(saved_sub.get('by'), int):
                saved_pt = QPoint(saved_sub['cx'], saved_sub['by'])
                saved_scr = QApplication.screenAt(saved_pt) or screen
                sgeo = saved_scr.availableGeometry()
                x = int(round(saved_sub['cx'] - w / 2.0))
                y = int(round(saved_sub['by'] - h))
                x = max(sgeo.left() + 8, min(x, sgeo.right() - w - 8))
                y = max(sgeo.top() + 8, min(y, sgeo.bottom() - h - 8))
                self.move(x, y)
                return
            if isinstance(saved_sub.get('x'), int) and isinstance(saved_sub.get('y'), int):
                saved_pt = QPoint(saved_sub['x'], saved_sub['y'])
                saved_scr = QApplication.screenAt(saved_pt) or screen
                sgeo = saved_scr.availableGeometry()
                x = max(sgeo.left() + 8, min(saved_sub['x'], sgeo.right() - w - 8))
                y = max(sgeo.top() + 8, min(saved_sub['y'], sgeo.bottom() - h - 8))
                self.move(x, y)
                return

        if self.position_mode == 'top_center':
            x = geo.left() + (geo.width() - w) // 2
            y = geo.top() + 45
        elif self.position_mode == 'bottom_left':
            x = geo.left() + 40
            y = geo.bottom() - h - 65
        elif self.position_mode == 'bottom_right':
            x = geo.right() - w - 40
            y = geo.bottom() - h - 65
        elif self.position_mode == 'top_left':
            x = geo.left() + 40
            y = geo.top() + 45
        elif self.position_mode == 'top_right':
            x = geo.right() - w - 40
            y = geo.top() + 45
        else:  # 'bottom_center' (default)
            x = geo.left() + (geo.width() - w) // 2
            y = geo.bottom() - h - 65

        self.move(x, y)

    def sync_audio(
        self,
        session_id: str,
        chunks_meta: List[dict],
        active_idx: int,
        current_time: float,
        chunk_durations: List[float],
    ):
        if not self.isVisible():
            return
        if session_id != self._current_session_id:
            self._current_session_id = session_id
            self._segment_words.clear()
            self._sentence_groups = group_chunks_into_sentences(chunks_meta)
            self._active_idx = -1
            self._active_text = ''
            self._last_word_idx = -2

        if not chunks_meta or active_idx < 0 or active_idx >= len(chunks_meta):
            if self._edit_mode or time.time() < self._preview_until:
                return
            self.canvas.clear()
            self.lbl_text.setText('')
            self.hide()
            return

        # Display full natural sentence group instead of raw synthesis chunk fragment
        raw_text = str(chunks_meta[active_idx].get('text', '')).strip()
        active_grp = None
        if self._sentence_groups:
            for grp in self._sentence_groups:
                if grp['start_chunk'] <= active_idx <= grp['end_chunk']:
                    raw_text = grp['text']
                    active_grp = grp
                    break

        grp_chunk_indices = (
            list(active_grp.get('chunk_indices') or range(active_grp['start_chunk'], active_grp['end_chunk'] + 1))
            if active_grp is not None else [active_idx]
        )

        # Load & merge seg_XXX.words.json across ALL chunks in the active sentence group.
        # Never permanently cache empty [] so live streaming chunks pick up karaoke immediately!
        merged_words: List[Dict[str, Any]] = []
        if self.karaoke_enabled:
            group_offset = 0.0
            for c_idx in grp_chunk_indices:
                if c_idx not in self._segment_words:
                    pad = f'{c_idx:03d}'
                    wpath = os.path.join(WORK_DIR, f'seg_{pad}.words.json')
                    if os.path.isfile(wpath):
                        try:
                            with open(wpath, 'r', encoding='utf-8') as wf:
                                loaded_w = json.load(wf)
                            if loaded_w:
                                self._segment_words[c_idx] = loaded_w
                        except Exception:
                            pass
                c_words = self._segment_words.get(c_idx, [])
                for w in c_words:
                    merged_words.append({
                        'word': w.get('word', ''),
                        'start': float(w.get('start', 0.0)) + group_offset,
                        'end': float(w.get('end', 0.0)) + group_offset,
                    })
                c_dur = chunk_durations[c_idx] if c_idx < len(chunk_durations) else 0.0
                c_pause = self.controller._segment_pause(c_idx) if hasattr(self.controller, '_segment_pause') else 0.0
                group_offset += c_dur + c_pause

        if not merged_words or not self.karaoke_enabled:
            if self._active_idx != active_idx or self._active_text != raw_text:
                self._active_idx = active_idx
                self._active_text = raw_text
                self._last_word_idx = -2
                self.set_plain_text(raw_text)
                self.reposition()
            return

        # Calculate offset in current sentence group
        first_chunk = grp_chunk_indices[0]
        if hasattr(self.controller, '_segment_start_time'):
            grp_start = self.controller._segment_start_time(first_chunk)
        else:
            grp_start = sum(chunk_durations[:first_chunk])
        sec_in_grp = max(0.0, current_time - grp_start)

        active_w_idx = -1
        for widx, w in enumerate(merged_words):
            if float(w.get('start', 0.0)) <= sec_in_grp <= float(w.get('end', 0.0)):
                active_w_idx = widx
                break

        # During pauses between words or after last word, maintain preceding word position to prevent white flicker
        if active_w_idx == -1 and merged_words:
            if sec_in_grp >= float(merged_words[-1].get('end', 0.0)):
                active_w_idx = len(merged_words) - 1
            elif sec_in_grp >= float(merged_words[0].get('start', 0.0)):
                for widx in range(len(merged_words) - 1):
                    if float(merged_words[widx].get('end', 0.0)) <= sec_in_grp < float(merged_words[widx + 1].get('start', 0.0)):
                        active_w_idx = widx
                        break

        if active_w_idx == self._last_word_idx and self._active_text == raw_text:
            return

        text_changed = (self._active_text != raw_text)
        self._last_word_idx = active_w_idx
        self._active_idx = active_idx
        self._active_text = raw_text

        word_strs = [str(w.get('word', '')) for w in merged_words]
        layout_changed = self.canvas.set_content(word_strs, active_idx=active_w_idx, karaoke_mode=True)

        # Keep hidden lbl_text HTML mirror synchronized for backward-compatible tests
        parts = []
        for widx, w_str in enumerate(word_strs):
            w_esc = html.escape(w_str)
            if active_w_idx == -1:
                parts.append(f"<span style='color: {self.text_color};'>{w_esc}</span>")
            elif widx < active_w_idx:
                parts.append(f"<span style='color: rgba(255, 255, 255, 0.48);'>{w_esc}</span>")
            elif widx == active_w_idx:
                parts.append(
                    f"<span style='background-color: #4F46E5; color: #FFFFFF; font-weight: 700; "
                    f"border-radius: 6px; padding: 2px 5px;'>{w_esc}</span>"
                )
            else:
                parts.append(f"<span style='color: {self.text_color};'>{w_esc}</span>")
        self.lbl_text.setText(' '.join(parts))

        # Only reposition when text or canvas dimensions actually change (zero disk I/O spam on word ticks!)
        if text_changed or layout_changed or self.canvas.sizeHint() != self._last_canvas_size:
            self.reposition()


# ── Live Interactive Transcript Companion Window (LiveTranscriptWindow) ───────

class LiveTranscriptWindow(QWidget):
    """
    Independent floating companion window for Live Interactive Transcript and word karaoke.
    Keeps the main player popup compact while providing full interactive sentence seeking and search.
    """
    closedByUser = pyqtSignal()

    def __init__(self, controller: MPVTimelineController, config_dir: Optional[str] = None):
        super().__init__(None)
        self.controller = controller
        self.config_dir = config_dir or CONFIG_DIR
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        # Item #15: Resizable width & height for Live Transcript drawer
        self.setMinimumWidth(300)
        self.setMaximumWidth(900)
        self.setMinimumHeight(200)
        self.setMaximumHeight(900)
        self.resize(400, 320)

        self.setWindowTitle('Live Transcript')

        self._dragging = False
        self._drag_offset = QPoint(0, 0)
        self._current_theme: str = ''
        self._docked_mode: bool = False
        self._transcript_session_id: str = ''
        self._transcript_active_idx: int = -1
        self._transcript_rows: List[QFrame] = []
        self._sentence_groups: List[dict] = []
        self._segment_words: Dict[int, List[Dict[str, Any]]] = {}
        self._search_query: str = ''
        self._user_scrolled_transcript: bool = False
        self._programmatic_scroll: bool = False

        self._build_ui()
        self._restore_position()

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)

        self.card = QFrame(self)
        self.card.setObjectName('transcriptCard')
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        # Header (Draggable)
        self.header = QFrame(self.card)
        self.header.setObjectName('transcriptHeader')
        self.header.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
        self.header_layout = QHBoxLayout(self.header)
        h_layout = self.header_layout
        h_layout.setContentsMargins(12, 8, 8, 8)
        h_layout.setSpacing(6)

        self.header_icon_lbl = QLabel()
        self.header_icon_lbl.setPixmap(lucide_pixmap('scroll-text', '#818CF8', 16))
        h_layout.addWidget(self.header_icon_lbl)

        self.header_title_lbl = QLabel('Live Transcript')
        self.header_title_lbl.setObjectName('transcriptHeaderTitle')
        h_layout.addWidget(self.header_title_lbl)

        self.count_badge = QLabel('0')
        self.count_badge.setObjectName('transcriptCountBadge')
        h_layout.addWidget(self.count_badge)

        self.btn_follow = QPushButton('Follow', self.header)
        self.btn_follow.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_follow.setToolTip('Resume auto-scrolling with active sentence')
        self.btn_follow.setStyleSheet(
            'QPushButton { background-color: #4F46E5; color: #FFFFFF; border: none; '
            'border-radius: 9px; padding: 2px 8px; font-size: 10px; font-weight: 600; } '
            'QPushButton:hover { background-color: #6366F1; }'
        )
        self.btn_follow.setVisible(False)
        self.btn_follow.clicked.connect(self._resume_follow)
        h_layout.addWidget(self.btn_follow)
        self._header_stretch_item = h_layout.addStretch(1)

        self.search_edit = QLineEdit(self.header)
        self.search_edit.setObjectName('transcriptSearch')
        self.search_edit.setPlaceholderText('Filter transcript…')
        self.search_edit.setFixedWidth(120)
        self.search_edit.textChanged.connect(self._on_search_changed)
        h_layout.addWidget(self.search_edit)

        self.btn_close = QPushButton(self.header)
        self.btn_close.setProperty('class', 'transcriptMiniBtn')
        self.btn_close.setIcon(lucide_icon('x', '#9CA3AF', 14))
        self.btn_close.setToolTip('Close Live Transcript')
        self.btn_close.clicked.connect(self._on_close_btn_clicked)
        h_layout.addWidget(self.btn_close)

        card_layout.addWidget(self.header)

        # Scroll Area with Rows
        self.transcript_scroll = QScrollArea(self.card)
        self.transcript_scroll.setObjectName('transcriptScroll')
        self.transcript_scroll.setWidgetResizable(True)
        self.transcript_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.transcript_scroll.verticalScrollBar().valueChanged.connect(self._on_transcript_scroll_changed)

        self.transcript_list_widget = QWidget()
        self.transcript_list_widget.setObjectName('transcriptListWidget')
        self.transcript_list_layout = QVBoxLayout(self.transcript_list_widget)
        self.transcript_list_layout.setContentsMargins(6, 6, 6, 6)
        self.transcript_list_layout.setSpacing(5)
        self.transcript_scroll.setWidget(self.transcript_list_widget)

        card_layout.addWidget(self.transcript_scroll)

        # Item #15: Bottom-right resize grip for smooth width/height resizing (standalone only)
        self.grip_container = QWidget(self.card)
        grip_row = QHBoxLayout(self.grip_container)
        grip_row.setContentsMargins(0, 0, 4, 2)
        grip_row.addStretch(1)
        self.size_grip = QSizeGrip(self.card)
        self.size_grip.setFixedSize(14, 14)
        grip_row.addWidget(self.size_grip)
        card_layout.addWidget(self.grip_container)

        outer.addWidget(self.card)
        self.apply_theme()

    def set_docked_mode(self, docked: bool) -> None:
        """Eliminate redundant title/border/grip chrome when embedded inside docked_stack."""
        self._docked_mode = bool(docked)
        if hasattr(self, 'header_icon_lbl'):
            self.header_icon_lbl.setVisible(not self._docked_mode)
        if hasattr(self, 'header_title_lbl'):
            self.header_title_lbl.setVisible(not self._docked_mode)
        if hasattr(self, 'btn_close'):
            self.btn_close.setVisible(not self._docked_mode)
        if hasattr(self, 'grip_container'):
            self.grip_container.setVisible(not self._docked_mode)
        if hasattr(self, 'size_grip'):
            self.size_grip.setVisible(not self._docked_mode)
        if hasattr(self, 'header') and hasattr(self, 'header_layout'):
            if self._docked_mode:
                self.header.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
                self.header_layout.setContentsMargins(6, 2, 6, 2)
                self.header_layout.setSpacing(6)
                self.header.setFixedHeight(28)
                # Keep ONLY compact search_edit (expanding) + Follow + count_badge on one slim 28px bar
                self.header_layout.removeWidget(self.search_edit)
                self.header_layout.removeWidget(self.btn_follow)
                self.header_layout.removeWidget(self.count_badge)
                self.search_edit.setMinimumWidth(100)
                self.search_edit.setMaximumWidth(16777215)
                self.header_layout.insertWidget(0, self.search_edit, 1)
                self.header_layout.insertWidget(1, self.btn_follow, 0)
                self.header_layout.insertWidget(2, self.count_badge, 0)
            else:
                self.header.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
                self.header_layout.setContentsMargins(12, 8, 8, 8)
                self.header_layout.setSpacing(6)
                self.header.setMinimumHeight(0)
                self.header.setMaximumHeight(16777215)
                self.search_edit.setFixedWidth(120)
        self.apply_theme(self._current_theme or 'dark')

    def _restore_position(self):
        pos = load_ui_positions().get('live_transcript')
        if pos and isinstance(pos.get('x'), int) and isinstance(pos.get('y'), int):
            self.move(pos['x'], pos['y'])
            self._clamp_to_screens()
        else:
            screen = QGuiApplication.primaryScreen()
            if screen:
                geo = screen.availableGeometry()
                self.move(geo.left() + 50, geo.bottom() - 320)

    def _clamp_to_screens(self):
        screens = QGuiApplication.screens()
        if not screens:
            return
        geo = self.frameGeometry()
        on_screen = any(s.availableGeometry().intersects(geo) for s in screens)
        if not on_screen:
            primary = QGuiApplication.primaryScreen()
            if primary:
                pgeo = primary.availableGeometry()
                self.move(pgeo.left() + 50, pgeo.bottom() - 320)

    def apply_theme(self, theme: str = 'dark'):
        self._current_theme = theme
        self.setStyleSheet(get_transcript_stylesheet(theme, docked=getattr(self, '_docked_mode', False)))
        color = '#4F46E5' if theme == 'light' else '#818CF8'
        self.header_icon_lbl.setPixmap(lucide_pixmap('scroll-text', color, 16))

    def _on_search_changed(self, text: str):
        self._search_query = text.strip().lower()
        self._filter_rows()

    def _filter_rows(self):
        for idx, row in enumerate(self._transcript_rows):
            lbl = row.findChild(QLabel)
            if lbl:
                t = (lbl.toolTip() or lbl.text()).lower()
                row.setVisible(self._search_query in t if self._search_query else True)

    def _on_close_btn_clicked(self):
        self.hide()
        self.closedByUser.emit()

    def _on_transcript_scroll_changed(self, _value: int):
        if self._programmatic_scroll:
            return
        sb = self.transcript_scroll.verticalScrollBar()
        near_bottom = (sb.maximum() - sb.value()) <= 30
        active_visible = False
        if 0 <= self._transcript_active_idx < len(self._transcript_rows):
            act_row = self._transcript_rows[self._transcript_active_idx]
            vp_h = self.transcript_scroll.viewport().height()
            row_top = act_row.y() - sb.value()
            row_bot = row_top + act_row.height()
            active_visible = (row_bot >= 0 and row_top <= vp_h)
        if near_bottom or active_visible:
            self._user_scrolled_transcript = False
            if hasattr(self, 'btn_follow'):
                self.btn_follow.setVisible(False)
        else:
            self._user_scrolled_transcript = True
            if hasattr(self, 'btn_follow'):
                self.btn_follow.setVisible(True)

    def _resume_follow(self):
        self._user_scrolled_transcript = False
        if hasattr(self, 'btn_follow'):
            self.btn_follow.setVisible(False)
        if 0 <= self._transcript_active_idx < len(self._transcript_rows):
            self._programmatic_scroll = True
            try:
                self.transcript_scroll.ensureWidgetVisible(self._transcript_rows[self._transcript_active_idx], 0, 24)
            finally:
                self._programmatic_scroll = False

    def _show_row_context_menu(self, row: QFrame, pos: QPoint, grp: dict):
        menu = QMenu(self)
        act_fix = menu.addAction('Fix Pronunciation…')
        act_copy = menu.addAction('Copy Sentence')
        act_srt = menu.addAction('Export Subtitles (.srt)…')
        chosen = menu.exec(row.mapToGlobal(pos))
        if chosen == act_fix:
            self._fix_pronunciation_for_group(grp)
        elif chosen == act_copy:
            QApplication.clipboard().setText(str(grp.get('text', '')).strip())
        elif chosen == act_srt:
            self._export_srt_subtitles()

    def _fix_pronunciation_for_group(self, grp: dict):
        sent_text = str(grp.get('text', '')).strip()
        words = [w.strip('.,!?;:"\'()[]{}') for w in sent_text.split() if w.strip('.,!?;:"\'()[]{}')]
        default_word = words[0] if words else ''
        word, ok1 = QInputDialog.getText(
            self, 'Fix Pronunciation', 'Word or phrase to override:', text=default_word
        )
        word = word.strip()
        if not ok1 or not word:
            return
        alias, ok2 = QInputDialog.getText(
            self, 'Fix Pronunciation', f'How should "{word}" be pronounced?'
        )
        alias = alias.strip()
        if not ok2 or not alias:
            return
        try:
            from tts_text_processor import load_lexicon, save_lexicon
            lex = load_lexicon()
            lex[word] = alias
            save_lexicon(lex)
        except Exception:
            pass
        if sent_text:
            subprocess.Popen(
                ['bash', os.path.join(SCRIPT_DIR, 'speak.sh'), '--text', sent_text],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                env=get_sanitized_env(),
            )

    @staticmethod
    def _format_srt_timestamp(sec: float) -> str:
        sec = max(0.0, float(sec))
        ms = int(round((sec - int(sec)) * 1000))
        total_s = int(sec)
        if ms >= 1000:
            total_s += 1
            ms = 0
        h = total_s // 3600
        m = (total_s % 3600) // 60
        s = total_s % 60
        return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'

    def _export_srt_subtitles(self):
        if not self._sentence_groups:
            return
        safe_name = ''.join(c if c.isalnum() or c in ' -_' else '_' for c in self.controller.title).strip() or 'subtitles'
        default_path = os.path.expanduser(f'~/Downloads/{safe_name[:40]}.srt')
        dest, _ = QFileDialog.getSaveFileName(
            self, 'Export Subtitles (.srt)', default_path, 'SubRip Subtitles (*.srt)'
        )
        if not dest:
            return
        if not dest.lower().endswith('.srt'):
            dest += '.srt'
        lines = []
        durs = self.controller.chunk_durations
        for idx, grp in enumerate(self._sentence_groups, start=1):
            c_indices = list(grp.get('chunk_indices') or range(grp['start_chunk'], grp['end_chunk'] + 1))
            if not c_indices:
                continue
            start_t = self.controller._segment_start_time(c_indices[0]) if hasattr(self.controller, '_segment_start_time') else sum(durs[:c_indices[0]])
            end_c = c_indices[-1]
            end_t = (self.controller._segment_start_time(end_c) if hasattr(self.controller, '_segment_start_time') else sum(durs[:end_c])) + (durs[end_c] if end_c < len(durs) else 2.0)
            lines.append(f'{idx}')
            lines.append(f'{self._format_srt_timestamp(start_t)} --> {self._format_srt_timestamp(end_t)}')
            lines.append(str(grp.get('text', '')).strip())
            lines.append('')
        try:
            with open(dest, 'w', encoding='utf-8') as f:
                f.write('\n'.join(lines))
        except OSError:
            pass

    def _sync_transcript(self, session_id: str, chunks_meta: List[dict], active_idx: int):
        groups = group_chunks_into_sentences(chunks_meta) if chunks_meta else []
        if session_id != self._transcript_session_id or len(self._transcript_rows) != len(groups):
            self._transcript_session_id = session_id
            self._transcript_active_idx = -1
            self._transcript_rows.clear()
            self._sentence_groups = groups
            self._segment_words.clear()
            self._user_scrolled_transcript = False
            if hasattr(self, 'btn_follow'):
                self.btn_follow.setVisible(False)
            while self.transcript_list_layout.count():
                child = self.transcript_list_layout.takeAt(0)
                if child.widget():
                    child.widget().deleteLater()

            self.count_badge.setText(str(len(groups)))
            for g_idx, grp in enumerate(groups):
                row = QFrame()
                row.setProperty('class', 'transcriptRow')
                row.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
                row.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                row.customContextMenuRequested.connect(lambda pos, r=row, g=grp: self._show_row_context_menu(r, pos, g))
                rl = QHBoxLayout(row)
                rl.setContentsMargins(8, 6, 8, 6)
                rl.setSpacing(6)

                lang_tag = str(grp.get('lang', 'en')).upper()
                txt = str(grp.get('text', '')).strip()
                snippet = txt if len(txt) <= 180 else txt[:177].rstrip() + '…'
                lbl = QLabel(f'{g_idx + 1}. [{lang_tag}] {snippet}')
                lbl.setObjectName(f'transcriptLbl_{g_idx}')
                lbl.setProperty('class', 'transcriptText')
                lbl.setWordWrap(True)
                lbl.setToolTip(txt)
                rl.addWidget(lbl, 1)

                start_chunk = int(grp.get('start_chunk', g_idx))
                row.mousePressEvent = lambda e, i=start_chunk: (
                    (play_haptic_click(), self.controller.jump_to_segment(i)) if e.button() == Qt.MouseButton.LeftButton else None
                )
                self.transcript_list_layout.addWidget(row)
                self._transcript_rows.append(row)
            self.transcript_list_layout.addStretch(1)
            self._filter_rows()

        # Map active chunk index to sentence group index
        active_group_idx = -1
        for g_idx, grp in enumerate(self._sentence_groups):
            if grp['start_chunk'] <= active_idx <= grp['end_chunk']:
                active_group_idx = g_idx
                break

        # Update row active state styling when sentence group changes
        if active_group_idx != self._transcript_active_idx and 0 <= active_group_idx < len(self._transcript_rows):
            prev_idx = self._transcript_active_idx
            self._transcript_active_idx = active_group_idx
            if 0 <= prev_idx < len(self._transcript_rows) and prev_idx < len(self._sentence_groups):
                prev_row = self._transcript_rows[prev_idx]
                prev_row.setProperty('class', 'transcriptRow')
                prev_row.style().unpolish(prev_row)
                prev_row.style().polish(prev_row)
                prev_lbl = prev_row.findChild(QLabel)
                if prev_lbl is not None:
                    prev_grp = self._sentence_groups[prev_idx]
                    prev_lang = str(prev_grp.get('lang', 'en')).upper()
                    prev_txt = str(prev_grp.get('text', '')).strip()
                    prev_snip = prev_txt if len(prev_txt) <= 180 else prev_txt[:177].rstrip() + '…'
                    prev_lbl.setText(f'{prev_idx + 1}. [{prev_lang}] {prev_snip}')
                    prev_lbl.setProperty('class', 'transcriptText')
                    prev_lbl.style().unpolish(prev_lbl)
                    prev_lbl.style().polish(prev_lbl)

            act_row = self._transcript_rows[active_group_idx]
            act_row.setProperty('class', 'transcriptRowActive')
            act_row.style().unpolish(act_row)
            act_row.style().polish(act_row)
            act_lbl = act_row.findChild(QLabel)
            if act_lbl is not None:
                act_lbl.setProperty('class', 'transcriptTextActive')
                act_lbl.style().unpolish(act_lbl)
                act_lbl.style().polish(act_lbl)
            if not self._user_scrolled_transcript:
                self._programmatic_scroll = True
                try:
                    self.transcript_scroll.ensureWidgetVisible(act_row, 0, 24)
                finally:
                    self._programmatic_scroll = False

        # Dynamic word-level karaoke tracking indexed by active_group_idx (never raw active_idx!)
        if 0 <= active_group_idx < len(self._transcript_rows) and active_group_idx < len(self._sentence_groups):
            act_grp = self._sentence_groups[active_group_idx]
            grp_chunk_indices = list(
                act_grp.get('chunk_indices') or range(act_grp['start_chunk'], act_grp['end_chunk'] + 1)
            )
            merged_words: List[Dict[str, Any]] = []
            group_offset = 0.0
            for c_idx in grp_chunk_indices:
                if c_idx not in self._segment_words:
                    pad = f'{c_idx:03d}'
                    wpath = os.path.join(WORK_DIR, f'seg_{pad}.words.json')
                    if os.path.isfile(wpath):
                        try:
                            with open(wpath, 'r', encoding='utf-8') as wf:
                                loaded_w = json.load(wf)
                            if loaded_w:
                                self._segment_words[c_idx] = loaded_w
                        except Exception:
                            pass
                for w in self._segment_words.get(c_idx, []):
                    merged_words.append({
                        'word': w.get('word', ''),
                        'start': float(w.get('start', 0.0)) + group_offset,
                        'end': float(w.get('end', 0.0)) + group_offset,
                    })
                c_dur = self.controller.chunk_durations[c_idx] if c_idx < len(self.controller.chunk_durations) else 0.0
                c_pause = self.controller._segment_pause(c_idx) if hasattr(self.controller, '_segment_pause') else 0.0
                group_offset += c_dur + c_pause

            if merged_words:
                first_c = grp_chunk_indices[0]
                grp_start = (
                    self.controller._segment_start_time(first_c)
                    if hasattr(self.controller, '_segment_start_time')
                    else sum(self.controller.chunk_durations[:first_c])
                )
                sec_in_grp = max(0.0, self.controller.current_time - grp_start)

                active_w_idx = -1
                for widx, w in enumerate(merged_words):
                    if w.get('start', 0.0) <= sec_in_grp <= w.get('end', 0.0):
                        active_w_idx = widx
                        break

                act_lbl = self._transcript_rows[active_group_idx].findChild(QLabel)
                if act_lbl is not None and active_w_idx >= 0:
                    lang_tag = str(act_grp.get('lang', 'en')).upper()
                    is_light = self._current_theme == 'light'
                    hdr_color = '#4338CA' if is_light else '#818CF8'
                    past_color = '#64748B' if is_light else '#9CA3AF'
                    future_color = '#1E293B' if is_light else '#F3F4F6'
                    parts = [f"<span style='color: {hdr_color}; font-weight: 600;'>{active_group_idx + 1}. [{lang_tag}]</span>"]
                    for widx, w in enumerate(merged_words):
                        w_esc = html.escape(str(w.get('word', '')))
                        if widx < active_w_idx:
                            parts.append(f"<span style='color: {past_color};'>{w_esc}</span>")
                        elif widx == active_w_idx:
                            parts.append(f"<span style='background-color: #4F46E5; color: #FFFFFF; font-weight: 700; border-radius: 3px; padding: 1px 4px;'>{w_esc}</span>")
                        else:
                            parts.append(f"<span style='color: {future_color};'>{w_esc}</span>")
                    act_lbl.setText(' '.join(parts))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.header.underMouse():
            self._dragging = True
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.header.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
            event.accept()

    def mouseMoveEvent(self, event):
        if self._dragging:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event):
        if self._dragging:
            self._dragging = False
            self.header.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
            save_ui_position('live_transcript', self.x(), self.y())
            event.accept()


def _handle_dropped_mime_data(mime_data) -> bool:
    """Launch speak.sh for a dropped PDF/EPUB/text file, image (OCR), or URL."""
    if mime_data is None:
        return False
    speak_sh = os.path.join(SCRIPT_DIR, 'speak.sh')
    env = get_sanitized_env()
    img_exts = ('.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tiff', '.tif')
    if mime_data.hasUrls():
        for url in mime_data.urls():
            if url.isLocalFile():
                path = url.toLocalFile()
                if not path or not os.path.isfile(path):
                    continue
                ext = os.path.splitext(path)[1].lower()
                flag = '--ocr-image' if ext in img_exts else '--file'
                subprocess.Popen(
                    ['bash', speak_sh, flag, path],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                    env=env,
                )
                return True
            else:
                u_str = url.toString().strip()
                if u_str.startswith(('http://', 'https://')):
                    subprocess.Popen(
                        ['bash', speak_sh, '--url', u_str],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                        env=env,
                    )
                    return True
    if mime_data.hasText():
        txt = mime_data.text().strip()
        if txt.startswith(('http://', 'https://')):
            subprocess.Popen(
                ['bash', speak_sh, '--url', txt],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                env=env,
            )
            return True
        if txt:
            subprocess.Popen(
                ['bash', speak_sh, '--text', txt],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                env=env,
            )
            return True
    return False


# ── Idle Floating Corner Orb (OpenWhisper-style, Item #13) ────────────────────

class IdleCornerOrb(QWidget):
    """
    Compact circular corner orb (~42px) shown when playback is idle/finished
    in Idle Orb mode. Pinned to a user-chosen corner (default: bottom_left),
    subtle translucent idle styling, crisp hover highlight, 1-click expand,
    drag-and-drop file/URL speaking, and right-click quick actions menu.
    """
    expandRequested = pyqtSignal()
    speakClipboardRequested = pyqtSignal()
    summarizeClipboardRequested = pyqtSignal()
    openFileUrlRequested = pyqtSignal()
    ocrRequested = pyqtSignal()
    queueRequested = pyqtSignal()
    settingsRequested = pyqtSignal()
    cornerChanged = pyqtSignal(str)

    VALID_CORNERS = ('bottom_left', 'bottom_right', 'top_left', 'top_right')

    def __init__(self, corner: str = 'bottom_left', theme: str = 'dark'):
        super().__init__(None)
        self.setWindowTitle('Speak a Loud')
        self.corner: str = corner if corner in self.VALID_CORNERS else 'bottom_left'
        self._theme: str = theme
        self._hovered: bool = False
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAcceptDrops(True)
        self.setFixedSize(42, 42)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setToolTip('Speak a Loud — Click to expand, drop file/URL to speak (Right-click for quick actions)')
        self.setWindowOpacity(0.45)

    def dragEnterEvent(self, event):
        md = event.mimeData()
        if md and (md.hasUrls() or md.hasText()):
            event.acceptProposedAction()
            return
        event.ignore()

    def dropEvent(self, event):
        if _handle_dropped_mime_data(event.mimeData()):
            event.acceptProposedAction()
            return
        event.ignore()

    def pin_to_corner(self, corner: Optional[str] = None, margin: int = 18) -> QPoint:
        if corner and corner in self.VALID_CORNERS:
            self.corner = corner
        screen = QGuiApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        w, h = self.width(), self.height()
        if self.corner == 'bottom_right':
            pos = QPoint(geo.right() - w - margin, geo.bottom() - h - margin)
        elif self.corner == 'top_left':
            pos = QPoint(geo.left() + margin, geo.top() + margin)
        elif self.corner == 'top_right':
            pos = QPoint(geo.right() - w - margin, geo.top() + margin)
        else:  # bottom_left (OpenWhisper default)
            pos = QPoint(geo.left() + margin, geo.bottom() - h - margin)
        self.move(pos)
        return pos

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(2.5, 2.5, self.width() - 5.0, self.height() - 5.0)
        if self._hovered:
            bg = QColor('#4F46E5')
            border = QColor('#818CF8')
            icon_col = '#FFFFFF'
        elif self._theme == 'light':
            bg = QColor(241, 245, 249, 230)
            border = QColor(148, 163, 184, 200)
            icon_col = '#334155'
        else:
            bg = QColor(24, 28, 38, 225)
            border = QColor(100, 116, 139, 175)
            icon_col = '#CBD5E1'
        p.setBrush(bg)
        p.setPen(QPen(border, 1.6))
        p.drawEllipse(rect)
        pm = lucide_pixmap('volume-2' if 'volume-2' in LUCIDE_SVGS else 'play', icon_col, 18)
        dpr = pm.devicePixelRatio() or 1.0
        logical_w = pm.width() / dpr
        logical_h = pm.height() / dpr
        ix = round((self.width() - logical_w) / 2.0)
        iy = round((self.height() - logical_h) / 2.0)
        p.drawPixmap(ix, iy, pm)
        p.end()

    def enterEvent(self, event):
        self._hovered = True
        self.setWindowOpacity(1.0)
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.setWindowOpacity(0.45)
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.expandRequested.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        act_expand = menu.addAction('Expand Player Bar')
        act_clip = menu.addAction('Speak Clipboard')
        act_summ = menu.addAction('Summarize & Speak Clipboard')
        act_open = menu.addAction('Open PDF / EPUB / URL…')
        act_ocr = menu.addAction('OCR Screen Region')
        act_queue = menu.addAction('Queue & Recent History')
        menu.addSeparator()
        corner_menu = menu.addMenu('Orb Corner')
        corner_actions = {}
        labels = {
            'bottom_left': 'Bottom-Left (Default)',
            'bottom_right': 'Bottom-Right',
            'top_left': 'Top-Left',
            'top_right': 'Top-Right',
        }
        for key, label in labels.items():
            a = corner_menu.addAction(label)
            a.setCheckable(True)
            a.setChecked(self.corner == key)
            corner_actions[a] = key
        act_settings = menu.addAction('Settings Studio')
        menu.addSeparator()
        act_hide = menu.addAction('Hide Orb')

        chosen = menu.exec(event.globalPos())
        if chosen == act_expand:
            self.expandRequested.emit()
        elif chosen == act_clip:
            self.speakClipboardRequested.emit()
        elif chosen == act_summ:
            self.summarizeClipboardRequested.emit()
        elif chosen == act_open:
            self.openFileUrlRequested.emit()
        elif chosen == act_ocr:
            self.ocrRequested.emit()
        elif chosen == act_queue:
            self.queueRequested.emit()
        elif chosen == act_settings:
            self.settingsRequested.emit()
        elif chosen == act_hide:
            self.hide()
        elif chosen in corner_actions:
            new_corner = corner_actions[chosen]
            self.pin_to_corner(new_corner)
            self.cornerChanged.emit(new_corner)


# ── Floating On-Screen Player HUD (FloatingPlayerUI + ChunkedProgressUI) ──────

class FloatingPlayerWindow(QWidget):
    """
    Always-on-top, frameless, draggable floating TTS player HUD inspired by
    obsidian-edge-tts's FloatingPlayerUI.tsx and ChunkedProgressUI.tsx.
    """

    SPEED_STEPS = [0.75, 1.0, 1.25, 1.5, 1.75, 2.0]

    def __init__(
        self,
        controller: MPVTimelineController,
        queue_window: QueueManagerWindow,
        config_dir: Optional[str] = None,
    ):
        super().__init__(None)
        self.controller = controller
        self.queue_window = queue_window
        self.config_dir = config_dir or CONFIG_DIR
        self.setWindowTitle('Speak a Loud')
        self.user_dismissed_session: str = ''
        self._spin_angle: int = 0
        self._chunks_completed_at: float = 0.0
        self._transcript_session_id: str = ''
        self._transcript_active_idx: int = -1
        self._current_theme: str = ''
        self.manually_opened: bool = False
        self._last_active_time: float = time.time()
        self._last_hover_leave_time: float = time.time()
        self._last_daemon_state: str = 'IDLE'
        self._last_state_data: Dict[str, Any] = {}
        self._drawer_anim: Optional[QVariantAnimation] = None
        self._last_wmctrl_time: float = 0.0
        self.hud_workflow_mode: str = 'standard'
        self.hud_unobtrusive_opacity: float = 0.30
        self._cfg_show_chunk_strip: bool = False
        self._edge_peeked: bool = False
        self._edge_side: str = 'right'
        self._pre_peek_pos: Optional[QPoint] = None
        self._manual_peek_locked: bool = False
        self._peek_restore_timer: Optional[QTimer] = None
        self.hud_idle_orb_enabled: bool = False
        self.hud_idle_orb_corner: str = 'bottom_left'
        self._in_idle_orb: bool = False
        self.subtitles_persistence_mode: str = 'as long as turned on'

        # Decoupled independent companion windows (preserves compact HUD height)
        self.transcript_window = LiveTranscriptWindow(self.controller, config_dir=self.config_dir)
        self.transcript_window.closedByUser.connect(self._on_transcript_closed_by_user)
        self.transcript_box = self.transcript_window  # Alias for backward compatibility
        self.subtitles_window = SubtitlesWindow(self.controller, config_dir=self.config_dir)
        self.idle_orb = IdleCornerOrb(corner=self.hud_idle_orb_corner, theme='dark')
        self.idle_orb.expandRequested.connect(self._expand_from_orb)
        self.idle_orb.speakClipboardRequested.connect(self._on_orb_speak_clipboard)
        self.idle_orb.summarizeClipboardRequested.connect(self._on_summarize_clipboard)
        self.idle_orb.openFileUrlRequested.connect(self._on_open_file_or_url)
        self.idle_orb.ocrRequested.connect(self._on_ocr_clicked)
        self.idle_orb.queueRequested.connect(self._toggle_queue_window)
        self.idle_orb.settingsRequested.connect(self._on_open_settings)
        self.idle_orb.cornerChanged.connect(self._set_idle_orb_corner)
        self._transcript_remember_open: bool = True
        self._transcript_last_open: bool = False
        self._last_restored_transcript_sid: str = ''

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedWidth(315)

        self._dragging = False
        self._drag_offset = QPoint(0, 0)
        self._resizing_edges: Qt.Edge = Qt.Edge(0)
        self._resize_start_geo: QRect = QRect()
        self._resize_start_global: QPoint = QPoint(0, 0)
        self._docked_active_tab: str = ''
        self.setMouseTracking(True)

        self._build_ui()
        self._restore_position()

        # Connect Queue & History signals
        self.queue_window.playItemRequested.connect(self._play_queue_item)
        self.queue_window.playQueueRequested.connect(lambda: self._play_queue_item(0))
        self.queue_window.replayTextRequested.connect(self._on_replay_history_text)
        self.queue_window.openFileUrlRequested.connect(self._on_open_file_or_url)

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)
        outer.setSpacing(0)

        self.deck = QFrame(self)
        self.deck.setObjectName('playerDeck')
        deck_layout = QVBoxLayout(self.deck)
        deck_layout.setContentsMargins(8, 6, 8, 7)
        deck_layout.setSpacing(5)

        # Internal labels & widgets kept for backward compatibility with external scripts/tests
        self.status_dot = QLabel('')
        self.status_dot.setVisible(False)
        self.title_lbl = QLabel('Speak a Loud')
        self.title_lbl.setVisible(False)
        self.status_led = QLabel()
        self.status_led.setVisible(False)
        self.lbl_mode_tag = QLabel('Speech')
        self.lbl_mode_tag.setVisible(False)
        self.lbl_state_hint = QLabel('Ready')
        self.lbl_state_hint.setVisible(False)

        # ── Queue Context Banner (only visible when playing from Queue) ───────
        self.queue_banner = QLabel('')
        self.queue_banner.setObjectName('queueBanner')
        self.queue_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.queue_banner.setVisible(False)
        deck_layout.addWidget(self.queue_banner)

        # ── Row 1: Timeline Scrubber (Current Time | Seek Slider | Duration | Minimize) ──
        progress_row = QHBoxLayout()
        progress_row.setContentsMargins(0, 0, 0, 0)
        progress_row.setSpacing(6)

        self.lbl_current = QLabel('0:00')
        self.lbl_current.setObjectName('timeLabel')
        self.lbl_current.setMinimumWidth(34)
        self.lbl_current.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        progress_row.addWidget(self.lbl_current)

        self.slider = ClickJumpSlider(self.deck)
        self.slider.setObjectName('seekSlider')
        self.slider.valueChanged.connect(self._on_slider_moved)
        self.slider.seekRequested.connect(self._on_seek_requested)
        self.slider.hoverPreview.connect(self._on_slider_hover_preview)
        progress_row.addWidget(self.slider, 1)

        self.lbl_duration = QLabel('0:00')
        self.lbl_duration.setObjectName('timeLabel')
        self.lbl_duration.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_duration.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_duration.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.lbl_duration.mousePressEvent = self._on_duration_clicked
        self._show_remaining_time: bool = False
        self._duration_plain_text: str = '0:00'
        progress_row.addWidget(self.lbl_duration)

        # Minimize Floating Player to Traybar (x)
        self.btn_close = self._make_util_btn('x', 'Minimize to Traybar (Hotkey: Esc)')
        self.btn_close.clicked.connect(self._on_close_clicked)
        progress_row.addWidget(self.btn_close)

        deck_layout.addLayout(progress_row)

        # ── Row 2: Transport Controls (Speed | Start | -25 | Play/Pause/Replay | +5 | End | Expand) ──
        controls_row = QHBoxLayout()
        controls_row.setContentsMargins(0, 0, 0, 0)
        controls_row.setSpacing(3)

        controls_row.addStretch(1)

        # Speed Pill Button (0.75x .. 2.0x) - Left of controls
        self._popup_menu_open: bool = False
        self.btn_speed = QPushButton(f'{self.controller.speed:g}x')
        self.btn_speed.setObjectName('speedPill')
        self.btn_speed.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.btn_speed.setIcon(lucide_icon('chevrons-up-down', '#A5B4FC', 11))
        self.btn_speed.setIconSize(QSize(11, 11))
        self.btn_speed.setToolTip('Playback Speed (click for menu, Ctrl+Scroll ±0.05x)')
        self.btn_speed.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_speed.clicked.connect(lambda: self._show_speed_menu())
        self.btn_speed.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.btn_speed.customContextMenuRequested.connect(self._show_speed_menu)
        self.btn_speed.wheelEvent = self._on_speed_wheel
        controls_row.addWidget(self.btn_speed)
        controls_row.addSpacing(6)

        # 1. Start from beginning / Previous track (⏮)
        self.btn_start = QPushButton()
        self.btn_start.setObjectName('transportNavBtn')
        self.btn_start.setIcon(lucide_icon('skip-back', '#E2E8F0', 14))
        self.btn_start.setIconSize(QSize(14, 14))
        self.btn_start.setToolTip('Start from Beginning / Previous Audio (Hotkey: Home / [)')
        self.btn_start.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_start.clicked.connect(self._on_start_clicked)
        controls_row.addWidget(self.btn_start)

        # 2. Jump Backward Button (-25s default)
        self.btn_back = QPushButton('-25')
        self.btn_back.setObjectName('transportSecondaryBtn')
        self.btn_back.setToolTip('Jump Backward 25s (Hotkey: Left)')
        self.btn_back.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_back.clicked.connect(lambda: self.controller.jump_backward(getattr(self, 'jump_backward_sec', 25.0)))
        controls_row.addWidget(self.btn_back)

        # 3. Hero Play / Pause / Replay Button
        self.btn_play_pause = QPushButton()
        self.btn_play_pause.setObjectName('transportHeroBtn')
        self.btn_play_pause.setIcon(lucide_icon('pause', '#FFFFFF', 14))
        self.btn_play_pause.setIconSize(QSize(14, 14))
        self.btn_play_pause.setToolTip('Pause / Resume (Hotkey: Space)')
        self.btn_play_pause.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_play_pause.clicked.connect(self._on_hero_clicked)
        controls_row.addWidget(self.btn_play_pause)

        # 4. Jump Forward Button (+5s default)
        self.btn_fwd = QPushButton('+5')
        self.btn_fwd.setObjectName('transportSecondaryBtn')
        self.btn_fwd.setToolTip('Jump Forward 5s (Hotkey: Right)')
        self.btn_fwd.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_fwd.clicked.connect(lambda: self.controller.jump_forward(getattr(self, 'jump_forward_sec', 5.0)))
        controls_row.addWidget(self.btn_fwd)

        # 5. Move to End / Next audio (⏭ - Replaces old square stop cube)
        self.btn_end = QPushButton()
        self.btn_end.setObjectName('transportNavBtn')
        self.btn_end.setIcon(lucide_icon('skip-forward', '#E2E8F0', 14))
        self.btn_end.setIconSize(QSize(14, 14))
        self.btn_end.setToolTip('Move to End / Next Audio (Hotkey: End / ])')
        self.btn_end.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_end.clicked.connect(self._on_end_clicked)
        controls_row.addWidget(self.btn_end)

        # Backward compatibility alias for btn_stop
        self.btn_stop = self.btn_end
        controls_row.addSpacing(6)

        # Expand More Tools drawer button (•••)
        self.btn_more = self._make_util_btn('more-horizontal', 'More Options & Extra Features (Hotkey: M)')
        self.btn_more.setCheckable(True)
        self.btn_more.clicked.connect(self._toggle_tools_drawer)
        controls_row.addWidget(self.btn_more)

        controls_row.addStretch(1)

        deck_layout.addLayout(controls_row)

        # ── Expandable More Tools Drawer (collapsed by default) ───────────────
        self.tools_box = QFrame(self.deck)
        self.tools_box.setObjectName('toolsDrawer')
        self.tools_layout = QHBoxLayout(self.tools_box)
        self.tools_layout.setContentsMargins(6, 4, 6, 4)
        self.tools_layout.setSpacing(6)

        # Toggle Live Interactive Transcript (scroll-text)
        self.btn_transcript = self._make_util_btn('scroll-text', 'Show / Hide Live Transcript (Hotkey: T)', label_text='Transcript')
        self.btn_transcript.setCheckable(True)
        self.btn_transcript.clicked.connect(self._toggle_transcript)
        self.tools_layout.addWidget(self.btn_transcript)

        # Toggle Subtitles / Closed Captions (subtitles)
        self.btn_cc = self._make_util_btn('subtitles', 'Closed Captions / Subtitles Overlay (Click: Toggle · Right-click: Move/Resize · Hotkey: C)', label_text='Subtitles')
        self.btn_cc.setCheckable(True)
        self.btn_cc.clicked.connect(self._toggle_subtitles)
        self.btn_cc.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.btn_cc.customContextMenuRequested.connect(self._show_cc_menu)
        self.tools_layout.addWidget(self.btn_cc)

        # Toggle Queue Window (list-music)
        self.btn_queue = self._make_util_btn('list-music', 'Show / Hide Playback Queue (Hotkey: Q)', label_text='Playlist')
        self.btn_queue.setCheckable(True)
        self.btn_queue.clicked.connect(self._toggle_queue_window)
        self.tools_layout.addWidget(self.btn_queue)

        # OCR Screen Region Speak (scan)
        self.btn_ocr = self._make_util_btn('scan', 'Read Screen Region via OCR (Hotkey: O)', label_text='OCR')
        self.btn_ocr.clicked.connect(self._on_ocr_clicked)
        self.tools_layout.addWidget(self.btn_ocr)

        # Save Audio as MP3 (download)
        self.btn_save = self._make_util_btn('download', 'Save spoken audio as MP3', label_text='Save')
        self.btn_save.clicked.connect(self._on_save_mp3)
        self.tools_layout.addWidget(self.btn_save)

        # Open Settings (sliders)
        self.btn_settings = self._make_util_btn('sliders', 'Open TTS Settings Studio', label_text='Settings')
        self.btn_settings.clicked.connect(self._on_open_settings)
        self.tools_layout.addWidget(self.btn_settings)

        self.tools_box.setVisible(False)
        deck_layout.addWidget(self.tools_box)

        # ── Row 5: Chunked Generation Progress Strip (ChunkedProgressUI) ──────
        self.chunk_box = QFrame(self.deck)
        self.chunk_box.setObjectName('chunkBox')
        cb_layout = QVBoxLayout(self.chunk_box)
        cb_layout.setContentsMargins(10, 8, 10, 8)
        cb_layout.setSpacing(6)

        cb_top = QHBoxLayout()
        cb_top.setContentsMargins(0, 0, 0, 0)
        self.lbl_chunk_phase = QLabel('Generating audio chunks…')
        self.lbl_chunk_phase.setObjectName('chunkPhaseText')
        cb_top.addWidget(self.lbl_chunk_phase)
        cb_top.addStretch(1)
        self.lbl_chunk_pct = QLabel('0%')
        self.lbl_chunk_pct.setObjectName('chunkPctText')
        cb_top.addWidget(self.lbl_chunk_pct)
        cb_layout.addLayout(cb_top)

        # Overall chunk progress bar
        self.chunk_bar_bg = QFrame()
        self.chunk_bar_bg.setObjectName('chunkBarBg')
        self.chunk_bar_bg.setFixedHeight(5)
        self.chunk_bar_fill = QFrame(self.chunk_bar_bg)
        self.chunk_bar_fill.setObjectName('chunkBarFill')
        self.chunk_bar_fill.setGeometry(0, 0, 0, 5)
        cb_layout.addWidget(self.chunk_bar_bg)

        # Individual chunk status pills row
        self.chunk_pills_widget = QWidget()
        self.chunk_pills_layout = QHBoxLayout(self.chunk_pills_widget)
        self.chunk_pills_layout.setContentsMargins(0, 0, 0, 0)
        self.chunk_pills_layout.setSpacing(4)
        cb_layout.addWidget(self.chunk_pills_widget)

        self.chunk_box.setVisible(False)
        deck_layout.addWidget(self.chunk_box)

        # ── Unified Collapsible Tabbed Panel: [ Transcript | Playlist | History ] ──
        self.docked_panel = QFrame(self.deck)
        self.docked_panel.setObjectName('dockedPanel')
        dp_layout = QVBoxLayout(self.docked_panel)
        dp_layout.setContentsMargins(0, 5, 0, 0)
        dp_layout.setSpacing(4)

        dp_tab_row = QHBoxLayout()
        dp_tab_row.setContentsMargins(2, 0, 2, 0)
        dp_tab_row.setSpacing(4)
        self.btn_dock_transcript = QPushButton('Transcript')
        self.btn_dock_transcript.setProperty('class', 'dockTabBtn')
        self.btn_dock_transcript.setCheckable(True)
        self.btn_dock_transcript.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_dock_transcript.clicked.connect(lambda: self._open_docked_tab('transcript'))
        dp_tab_row.addWidget(self.btn_dock_transcript)

        self.btn_dock_playlist = QPushButton('Playlist')
        self.btn_dock_playlist.setProperty('class', 'dockTabBtn')
        self.btn_dock_playlist.setCheckable(True)
        self.btn_dock_playlist.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_dock_playlist.clicked.connect(lambda: self._open_docked_tab('playlist'))
        dp_tab_row.addWidget(self.btn_dock_playlist)

        self.btn_dock_history = QPushButton('History')
        self.btn_dock_history.setProperty('class', 'dockTabBtn')
        self.btn_dock_history.setCheckable(True)
        self.btn_dock_history.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_dock_history.clicked.connect(lambda: self._open_docked_tab('history'))
        dp_tab_row.addWidget(self.btn_dock_history)

        dp_tab_row.addStretch(1)

        self.btn_dock_close = QPushButton()
        self.btn_dock_close.setProperty('class', 'utilBtn')
        self.btn_dock_close.setProperty('iconName', 'x')
        self.btn_dock_close.setIcon(lucide_icon('x', '#9CA3AF', 13))
        self.btn_dock_close.setToolTip('Collapse panel back to Mini-Player Bar')
        self.btn_dock_close.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_dock_close.clicked.connect(self._close_docked_panel)
        dp_tab_row.addWidget(self.btn_dock_close)
        dp_layout.addLayout(dp_tab_row)

        self.docked_stack = QStackedWidget(self.docked_panel)
        # Embed Transcript & Queue/History directly inside this single window (no separate floating clutter!)
        self.transcript_window.setWindowFlags(Qt.WindowType.Widget)
        self.transcript_window.setMinimumSize(0, 0)
        self.transcript_window.setMaximumSize(16777215, 16777215)
        if self.transcript_window.layout():
            self.transcript_window.layout().setContentsMargins(0, 0, 0, 0)
        self.transcript_window.set_docked_mode(True)
        self.docked_stack.addWidget(self.transcript_window)

        self.queue_window.setWindowFlags(Qt.WindowType.Widget)
        self.queue_window.setMinimumSize(0, 0)
        self.queue_window.setMaximumSize(16777215, 16777215)
        if self.queue_window.layout():
            self.queue_window.layout().setContentsMargins(0, 0, 0, 0)
        self.queue_window.set_docked_mode(True)
        self.docked_stack.addWidget(self.queue_window)
        dp_layout.addWidget(self.docked_stack, 1)

        grip_bar = QHBoxLayout()
        grip_bar.setContentsMargins(0, 0, 2, 0)
        grip_bar.addStretch(1)
        self.dock_size_grip = QSizeGrip(self.docked_panel)
        self.dock_size_grip.setFixedSize(12, 12)
        grip_bar.addWidget(self.dock_size_grip)
        dp_layout.addLayout(grip_bar)

        self.docked_panel.setVisible(False)
        self.transcript_window.setVisible(False)
        deck_layout.addWidget(self.docked_panel, 1)

        # ── Sleek Edge-Peek Handle (only shown when tucked to screen edge) ────
        self.edge_handle = QFrame(self)
        self.edge_handle.setObjectName('edgePeekHandle')
        self.edge_handle.setFixedSize(14, 68)
        self.edge_handle.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.edge_handle.setToolTip('Speak a Loud — Hover or click to expand player (Hotkey: H)')
        eh_layout = QVBoxLayout(self.edge_handle)
        eh_layout.setContentsMargins(3, 6, 3, 6)
        eh_layout.setSpacing(0)
        self.edge_progress_fill = QFrame(self.edge_handle)
        self.edge_progress_fill.setStyleSheet('background-color: #6366F1; border-radius: 3px;')
        self.edge_progress_fill.setFixedWidth(6)
        self.edge_progress_fill.setMinimumHeight(10)
        eh_layout.addStretch(1)
        eh_layout.addWidget(self.edge_progress_fill, 0, Qt.AlignmentFlag.AlignHCenter)
        eh_layout.addStretch(1)
        self.edge_handle.setStyleSheet(
            '#edgePeekHandle { background-color: rgba(22, 24, 30, 0.88); '
            'border: 1px solid rgba(129, 140, 248, 0.55); border-radius: 7px; }'
        )
        self.edge_handle.setVisible(False)

        outer.addWidget(self.deck)
        outer.addWidget(self.edge_handle)
        self.apply_theme()
        self.apply_button_settings()

    def apply_button_settings(self, st: Optional[dict] = None):
        """Show/hide individual HUD and drawer buttons according to user settings."""
        explicit_st = st is not None
        if st is None:
            try:
                st = TTSSettingsStore(getattr(self, 'config_dir', CONFIG_DIR)).load()
            except Exception:
                st = {}
        self._cached_settings = dict(st)
        if 'subtitles_enabled' in st:
            self._cfg_subtitles_enabled = (st.get('subtitles_enabled', 'no') == 'yes')
        elif not hasattr(self, '_cfg_subtitles_enabled'):
            self._cfg_subtitles_enabled = read_bool_config('subtitles_enabled', False)
        if 'subtitles_auto_show' in st:
            self._cfg_subtitles_auto_show = (st.get('subtitles_auto_show', 'no') == 'yes')
        elif not hasattr(self, '_cfg_subtitles_auto_show'):
            self._cfg_subtitles_auto_show = read_bool_config('subtitles_auto_show', False)

        # Subtitle persistence mode
        if 'subtitles_persistence_mode' in st:
            self.subtitles_persistence_mode = str(st.get('subtitles_persistence_mode', 'as long as turned on'))
        elif not hasattr(self, 'subtitles_persistence_mode'):
            self.subtitles_persistence_mode = 'as long as turned on'
        
        # Speed lock setting (default ON so speed never changes automatically across languages)
        self._speed_lock_enabled = st.get('speed_lock', 'yes') == 'yes'
        if hasattr(self, 'controller') and self.controller is not None:
            self.controller._speed_lock_enabled = self._speed_lock_enabled

        # Primary / Essential Row Controls
        if hasattr(self, 'btn_speed'):
            self.btn_speed.setVisible(st.get('hud_btn_speed', 'yes') == 'yes')
        if hasattr(self, 'lbl_mode_tag'):
            self.lbl_mode_tag.setVisible(False)
        if hasattr(self, 'status_led'):
            self.status_led.setVisible(False)
        if hasattr(self, 'btn_close'):
            self.btn_close.setVisible(st.get('hud_btn_close', 'yes') == 'yes')
        if hasattr(self, 'btn_start'):
            self.btn_start.setVisible(st.get('hud_btn_start', 'yes') == 'yes')
        if hasattr(self, 'btn_back'):
            self.btn_back.setVisible(st.get('hud_btn_back', 'yes') == 'yes')
        if hasattr(self, 'btn_play_pause'):
            self.btn_play_pause.setVisible(st.get('hud_btn_play_pause', 'yes') == 'yes')
        if hasattr(self, 'btn_fwd'):
            self.btn_fwd.setVisible(st.get('hud_btn_fwd', 'yes') == 'yes')
        if hasattr(self, 'btn_end'):
            self.btn_end.setVisible(st.get('hud_btn_end', st.get('hud_btn_stop', 'yes')) == 'yes')
        elif hasattr(self, 'btn_stop'):
            self.btn_stop.setVisible(st.get('hud_btn_stop', 'yes') == 'yes')

        # Scrubber / Timeline Row
        show_prog = (st.get('hud_show_progress', 'yes') == 'yes')
        if hasattr(self, 'lbl_current'):
            self.lbl_current.setVisible(show_prog)
        if hasattr(self, 'slider'):
            self.slider.setVisible(show_prog)
        if hasattr(self, 'lbl_duration'):
            self.lbl_duration.setVisible(show_prog)

        # Chunk progress strip: YouTube-style buffered progress is always rendered inline
        # inside the main timeline scrubber without changing popup height. The legacy
        # expandable chunk pills strip is strictly opt-in (`hud_show_chunk_strip=yes`).
        self._cfg_show_chunks = (st.get('hud_show_chunks', 'yes') == 'yes')
        self._cfg_show_chunk_strip = (st.get('hud_show_chunk_strip', 'no') == 'yes')
        if hasattr(self, 'chunk_box'):
            if not (self._cfg_show_chunks and self._cfg_show_chunk_strip):
                self.chunk_box.setVisible(False)

        # More Tools Drawer Buttons
        drawer_buttons_map = {
            'transcript': getattr(self, 'btn_transcript', None),
            'cc': getattr(self, 'btn_cc', None),
            'queue': getattr(self, 'btn_queue', None),
            'ocr': getattr(self, 'btn_ocr', None),
            'save': getattr(self, 'btn_save', None),
            'settings': getattr(self, 'btn_settings', None),
        }

        # Dynamic reordering of drawer buttons if custom order configured
        order_str = st.get('hud_drawer_order', '').strip()
        custom_order = [k.strip() for k in order_str.split(',') if k.strip() in drawer_buttons_map] if order_str else []
        default_order = ['transcript', 'cc', 'queue', 'ocr', 'save', 'settings']
        final_order = custom_order + [k for k in default_order if k not in custom_order]

        if hasattr(self, 'tools_layout') and hasattr(self, 'tools_box'):
            for key in final_order:
                btn = drawer_buttons_map.get(key)
                if btn is not None:
                    self.tools_layout.removeWidget(btn)
                    self.tools_layout.addWidget(btn)

        drawer_buttons = [
            (drawer_buttons_map['transcript'], st.get('hud_btn_transcript', 'yes') == 'yes'),
            (drawer_buttons_map['cc'], st.get('hud_btn_cc', 'yes') == 'yes'),
            (drawer_buttons_map['queue'], st.get('hud_btn_queue', 'yes') == 'yes'),
            (drawer_buttons_map['ocr'], st.get('hud_btn_ocr', 'yes') == 'yes'),
            (drawer_buttons_map['save'], st.get('hud_btn_save', 'yes') == 'yes'),
            (drawer_buttons_map['settings'], st.get('hud_btn_settings', 'yes') == 'yes'),
        ]
        visible_drawer_count = 0
        for btn, is_vis in drawer_buttons:
            if btn is not None:
                btn.setVisible(is_vis)
                if is_vis:
                    visible_drawer_count += 1

        # View Mode: Compact (icon-only + tooltips) vs Comfortable (icon + label)
        prev_view_mode = getattr(self, 'hud_view_mode', None)
        view_mode = st.get('hud_view_mode', prev_view_mode or 'compact').lower()
        self.hud_view_mode = view_mode
        is_comfortable = (view_mode == 'comfortable')

        for btn in (
            getattr(self, 'btn_transcript', None),
            getattr(self, 'btn_cc', None),
            getattr(self, 'btn_queue', None),
            getattr(self, 'btn_ocr', None),
            getattr(self, 'btn_save', None),
            getattr(self, 'btn_settings', None),
        ):
            if btn is not None:
                if is_comfortable:
                    btn.setProperty('class', 'utilBtnComfortable')
                    btn.setText(getattr(btn, '_label_text', ''))
                else:
                    btn.setProperty('class', 'utilBtn')
                    btn.setText('')
                btn.style().unpolish(btn)
                btn.style().polish(btn)

        if hasattr(self, 'btn_transcript'):
            self.btn_transcript.setChecked(self._is_transcript_actually_open())
        if hasattr(self, 'subtitles_window') and hasattr(self, 'btn_cc'):
            self.btn_cc.setChecked(self.subtitles_window.isVisible())
        if hasattr(self, 'subtitles_window'):
            self.subtitles_window.load_settings()

        # More Tools Drawer Toggle (•••)
        show_more_cfg = (st.get('hud_btn_more', 'yes') == 'yes')
        can_show_more = show_more_cfg and (visible_drawer_count > 0)
        if hasattr(self, 'btn_more'):
            self.btn_more.setVisible(can_show_more)

        auto_expand = (st.get('hud_expand_tools_drawer', 'no') == 'yes')
        switched_to_comfortable = (
            explicit_st
            and prev_view_mode == 'compact'
            and is_comfortable
            and 'hud_expand_tools_drawer' not in st
            and can_show_more
        )
        if hasattr(self, 'tools_box'):
            if visible_drawer_count == 0 or not can_show_more:
                self.tools_box.setVisible(False)
                if hasattr(self, 'btn_more'):
                    self.btn_more.setChecked(False)
            elif auto_expand or switched_to_comfortable:
                self.tools_box.setVisible(True)
                if hasattr(self, 'btn_more'):
                    self.btn_more.setChecked(True)
            elif not getattr(self, '_user_toggled_drawer', False):
                self.tools_box.setVisible(False)
                if hasattr(self, 'btn_more'):
                    self.btn_more.setChecked(False)

        # Popup Opacity & Transparency Handling
        try:
            self.hud_opacity = float(st.get('hud_opacity', '1.00'))
        except (ValueError, TypeError):
            self.hud_opacity = 1.00
        self.hud_opacity = max(0.20, min(1.00, self.hud_opacity))

        self.hud_idle_fading_enabled = (st.get('hud_idle_fading_enabled', 'yes') == 'yes')

        try:
            self.hud_idle_opacity = float(st.get('hud_idle_opacity', '0.15'))
        except (ValueError, TypeError):
            self.hud_idle_opacity = 0.15
        self.hud_idle_opacity = max(0.05, min(1.00, self.hud_idle_opacity))

        try:
            self.hud_idle_timeout_sec = float(st.get('hud_idle_timeout_sec', '5'))
        except (ValueError, TypeError):
            self.hud_idle_timeout_sec = 5.0
        self.hud_idle_timeout_sec = max(1.0, min(60.0, self.hud_idle_timeout_sec))

        # Non-intrusive HUD Workflow Mode ('standard' | 'unobtrusive' | 'edge_peek' | 'idle_orb')
        wf_mode = str(st.get('hud_workflow_mode', getattr(self, 'hud_workflow_mode', 'standard'))).strip().lower()
        if wf_mode not in ('standard', 'unobtrusive', 'edge_peek', 'idle_orb'):
            wf_mode = 'standard'
        self.hud_workflow_mode = wf_mode
        self.hud_idle_orb_enabled = (st.get('hud_idle_orb_enabled', 'no') == 'yes') or (wf_mode == 'idle_orb')
        orb_corner = str(st.get('hud_idle_orb_corner', 'bottom_left')).strip().lower()
        if orb_corner in IdleCornerOrb.VALID_CORNERS:
            self.hud_idle_orb_corner = orb_corner
            if hasattr(self, 'idle_orb'):
                self.idle_orb.corner = orb_corner
        if wf_mode != 'edge_peek' and self._edge_peeked and not self._manual_peek_locked:
            self._set_edge_peeked(False)

        try:
            self.hud_unobtrusive_opacity = float(st.get('hud_unobtrusive_opacity', '0.30'))
        except (ValueError, TypeError):
            self.hud_unobtrusive_opacity = 0.30
        self.hud_unobtrusive_opacity = max(0.10, min(0.85, self.hud_unobtrusive_opacity))

        # Playback Jump Intervals
        try:
            self.jump_backward_sec = float(st.get('jump_backward_sec', '25'))
        except (ValueError, TypeError):
            self.jump_backward_sec = 25.0
        self.jump_backward_sec = max(1.0, min(120.0, self.jump_backward_sec))

        try:
            self.jump_forward_sec = float(st.get('jump_forward_sec', '5'))
        except (ValueError, TypeError):
            self.jump_forward_sec = 5.0
        self.jump_forward_sec = max(1.0, min(120.0, self.jump_forward_sec))

        if hasattr(self, 'btn_back'):
            back_txt = f"-{int(self.jump_backward_sec)}" if self.jump_backward_sec.is_integer() else f"-{self.jump_backward_sec:g}"
            self.btn_back.setIcon(QIcon())
            self.btn_back.setText(back_txt)
            self.btn_back.setToolTip(f"Jump Backward {self.jump_backward_sec:g}s (Hotkey: Left Arrow / J)")

        if hasattr(self, 'btn_fwd'):
            fwd_txt = f"+{int(self.jump_forward_sec)}" if self.jump_forward_sec.is_integer() else f"+{self.jump_forward_sec:g}"
            self.btn_fwd.setIcon(QIcon())
            self.btn_fwd.setText(fwd_txt)
            self.btn_fwd.setToolTip(f"Jump Forward {self.jump_forward_sec:g}s (Hotkey: Right Arrow / L)")

        self._transcript_remember_open = (st.get('transcript_remember_open', 'yes') == 'yes')
        self._transcript_last_open = (st.get('transcript_last_open', 'no') == 'yes')

        self._sync_window_opacity()

        # Custom hotkeys map
        self._custom_hotkeys = {}
        hotkey_str = st.get('custom_hotkeys', '')
        if hotkey_str:
            try:
                self._custom_hotkeys = json.loads(hotkey_str)
            except Exception:
                pass
        self._active_hud_profile = st.get('active_hud_profile', 'default')
        self._relayout_window()

    def _relayout_window(self):
        """Single deterministic layout engine that prevents unexpected shrinking,
        expanding, dead space, or off-screen clipping across all HUD states."""
        if getattr(self, '_edge_peeked', False):
            self.setMinimumWidth(20)
            self.setMaximumWidth(28)
            self.setMinimumHeight(76)
            self.setMaximumHeight(84)
            self.resize(26, 80)
            return

        # Unified Expanded Mode: allow full 8-edge resizing and restore user's preferred size
        if hasattr(self, 'docked_panel') and self.docked_panel.isVisible():
            self.setMinimumSize(340, 300)
            self.setMaximumSize(1200, 920)
            saved_w, saved_h = load_ui_size('floating_player_expanded', 440, 420)
            target_w = max(340, min(1200, self.width() if self.width() >= 340 else saved_w))
            target_h = max(300, min(920, self.height() if self.height() >= 300 else saved_h))
            orig_x, orig_y = self.x(), self.y()
            self.resize(target_w, target_h)
            screen = QApplication.screenAt(self.pos()) or QApplication.primaryScreen()
            if screen is not None:
                s_avail = screen.availableGeometry()
                cx = max(int(s_avail.left()) + 6, min(orig_x, int(s_avail.right()) - self.width() - 6))
                cy = max(int(s_avail.top()) + 6, min(orig_y, int(s_avail.bottom()) - self.height() - 6))
                if cx != self.x() or cy != self.y():
                    self.move(cx, cy)
            return

        is_comfortable = (getattr(self, 'hud_view_mode', 'compact') == 'comfortable')
        drawer_open = hasattr(self, 'tools_box') and self.tools_box.isVisible()
        if is_comfortable and drawer_open:
            if self.tools_box.layout():
                self.tools_box.layout().activate()
            drawer_hint = self.tools_box.sizeHint().width() + 28
            target_w = max(380, min(560, drawer_hint))
            self.setMinimumWidth(380)
            self.setMaximumWidth(560)
        else:
            target_w = 315
            self.setMinimumWidth(315)
            self.setMaximumWidth(315)

        self.setMinimumHeight(0)
        self.setMaximumHeight(16777215)
        if self.layout():
            self.layout().activate()
        # Item #11: Preserve top-left anchor so expanding/collapsing drawer never shifts the bar under the cursor
        orig_x, orig_y = self.x(), self.y()
        target_h = max(62, self.layout().sizeHint().height() if self.layout() else 72)
        self.resize(target_w, target_h)

        # Keep window safely clamped within active screen bounds
        screen = QApplication.screenAt(self.pos()) or QApplication.primaryScreen()
        if screen is not None:
            s_avail = screen.availableGeometry()
            cx = max(int(s_avail.left()) + 6, min(orig_x, int(s_avail.right()) - self.width() - 6))
            cy = max(int(s_avail.top()) + 6, min(orig_y, int(s_avail.bottom()) - self.height() - 6))
            if cx != self.x() or cy != self.y():
                self.move(cx, cy)

    def _shrink_to_orb(self):
        """Item #13: Smoothly collapse idle HUD into the compact corner orb."""
        if not hasattr(self, 'idle_orb') or self._in_idle_orb:
            return
        self._in_idle_orb = True
        self.idle_orb._theme = getattr(self, '_current_theme', 'dark')
        self.idle_orb.pin_to_corner(self.hud_idle_orb_corner)
        self.hide()
        self.idle_orb.show()
        self.idle_orb.raise_()

    def _expand_from_orb(self):
        """Item #13: Expand from corner orb back to the full floating HUD player bar."""
        self._in_idle_orb = False
        self._last_active_time = time.time()
        if hasattr(self, 'idle_orb') and self.idle_orb.isVisible():
            self.idle_orb.hide()
        self.manually_opened = True
        self.show()
        self.raise_()
        self._ensure_stays_on_top(force=True)

    def _on_orb_speak_clipboard(self):
        self._expand_from_orb()
        subprocess.Popen(
            ['bash', os.path.join(SCRIPT_DIR, 'speak.sh')],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=get_sanitized_env(),
        )

    def _on_summarize_clipboard(self):
        if getattr(self, '_in_idle_orb', False):
            self._expand_from_orb()

        # Collapse tools drawer so it is NEVER stacked right above the docked tab bar
        if hasattr(self, '_drawer_anim') and self._drawer_anim is not None:
            self._drawer_anim.stop()
        if hasattr(self, 'tools_box') and self.tools_box.isVisible():
            self.tools_box.setVisible(False)
        if hasattr(self, 'btn_more'):
            self.btn_more.setChecked(False)
        subprocess.Popen(
            ['bash', os.path.join(SCRIPT_DIR, 'speak.sh'), '--summarize'],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=get_sanitized_env(),
        )

    def _on_open_file_or_url(self):
        dlg = QDialog(self)
        dlg.setWindowTitle('Open PDF / EPUB / Text File or URL')
        dlg.setMinimumWidth(420)
        lay = QVBoxLayout(dlg)
        lay.setSpacing(10)

        lbl = QLabel('Enter a web URL or browse for a local document (PDF, EPUB, TXT, MD):')
        lbl.setWordWrap(True)
        lay.addWidget(lbl)

        ed = QLineEdit(dlg)
        ed.setPlaceholderText('https://example.com/article  or  /path/to/book.pdf')
        lay.addWidget(ed)

        btn_row = QHBoxLayout()
        btn_browse = QPushButton('Browse File…', dlg)
        btn_speak = QPushButton('Speak Now', dlg)
        btn_speak.setDefault(True)
        btn_cancel = QPushButton('Cancel', dlg)
        btn_row.addWidget(btn_browse)
        btn_row.addStretch(1)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_speak)
        lay.addLayout(btn_row)

        def _browse():
            fpath, _ = QFileDialog.getOpenFileName(
                dlg,
                'Select Document to Speak',
                os.path.expanduser('~'),
                'Documents (*.pdf *.epub *.txt *.md *.html *.htm);;Images (*.png *.jpg *.jpeg *.webp);;All Files (*)',
            )
            if fpath:
                ed.setText(fpath)

        btn_browse.clicked.connect(_browse)
        btn_cancel.clicked.connect(dlg.reject)
        btn_speak.clicked.connect(dlg.accept)

        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        target = ed.text().strip()
        if not target:
            return
        speak_sh = os.path.join(SCRIPT_DIR, 'speak.sh')
        env = get_sanitized_env()
        if target.startswith(('http://', 'https://')):
            cmd = ['bash', speak_sh, '--url', target]
        elif os.path.splitext(target)[1].lower() in ('.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tiff', '.tif'):
            cmd = ['bash', speak_sh, '--ocr-image', target]
        else:
            cmd = ['bash', speak_sh, '--file', target]
        subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=env,
        )

    def dragEnterEvent(self, event):
        md = event.mimeData()
        if md and (md.hasUrls() or md.hasText()):
            event.acceptProposedAction()
            return
        event.ignore()

    def dropEvent(self, event):
        if _handle_dropped_mime_data(event.mimeData()):
            event.acceptProposedAction()
            return
        event.ignore()

    def _set_idle_orb_corner(self, corner: str):
        if corner in IdleCornerOrb.VALID_CORNERS:
            self.hud_idle_orb_corner = corner
            try:
                TTSSettingsStore(getattr(self, 'config_dir', CONFIG_DIR)).save({'hud_idle_orb_corner': corner})
            except Exception:
                pass

    def _set_edge_peeked(self, peeked: bool, manual: bool = False):
        """Collapse the HUD into a sleek 14px screen-edge tab or expand it back out."""
        if not hasattr(self, 'edge_handle'):
            return
        if manual:
            self._manual_peek_locked = peeked
        if peeked == self._edge_peeked:
            return
        screen = QApplication.screenAt(self.pos()) or QApplication.primaryScreen()
        s_avail = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)

        if peeked:
            self._pre_peek_pos = QPoint(self.x(), self.y())
            center_x = self.x() + self.width() // 2
            self._edge_side = 'left' if (center_x - s_avail.left()) < (s_avail.right() - center_x) else 'right'
            self._edge_peeked = True
            self.deck.setVisible(False)
            self.edge_handle.setVisible(True)
            self._relayout_window()
            target_x = int(s_avail.left()) if self._edge_side == 'left' else int(s_avail.right()) - self.width() + 1
            target_y = max(int(s_avail.top()) + 12, min(self._pre_peek_pos.y(), int(s_avail.bottom()) - self.height() - 12))
            self.move(target_x, target_y)
        else:
            self._edge_peeked = False
            self.edge_handle.setVisible(False)
            self.deck.setVisible(True)
            self._relayout_window()
            if self._pre_peek_pos is not None:
                rx = max(int(s_avail.left()) + 6, min(self._pre_peek_pos.x(), int(s_avail.right()) - self.width() - 6))
                ry = max(int(s_avail.top()) + 6, min(self._pre_peek_pos.y(), int(s_avail.bottom()) - self.height() - 6))
                self.move(rx, ry)
            self._ensure_stays_on_top(force=True)

    def toggle_edge_peek(self):
        """Toggle collapsing/expanding the floating HUD into a non-blocking screen-edge handle (Hotkey: H)."""
        self._set_edge_peeked(not self._edge_peeked, manual=True)

    def dodge_to_opposite_corner(self):
        """Instantly zip the floating HUD to the opposite horizontal corner so it stops blocking clicks."""
        if self._edge_peeked:
            self._set_edge_peeked(False, manual=False)
        screen = QApplication.screenAt(self.pos()) or QApplication.primaryScreen()
        s_avail = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        mid_x = s_avail.left() + s_avail.width() // 2
        if (self.x() + self.width() // 2) >= mid_x:
            new_x = int(s_avail.left()) + 24
        else:
            new_x = int(s_avail.right()) - self.width() - 24
        new_y = max(int(s_avail.top()) + 12, min(self.y(), int(s_avail.bottom()) - self.height() - 12))
        self.move(new_x, new_y)
        self._anchor_y = new_y
        save_ui_position('floating_player', new_x, new_y)

    def set_workflow_mode(self, mode: str):
        """Switch HUD workflow mode ('standard' | 'unobtrusive' | 'edge_peek' | 'idle_orb') immediately and persist."""
        mode = (mode or 'standard').strip().lower()
        if mode not in ('standard', 'unobtrusive', 'edge_peek', 'idle_orb'):
            mode = 'standard'
        self.hud_workflow_mode = mode
        self.hud_idle_orb_enabled = (mode == 'idle_orb')
        self._manual_peek_locked = False
        if mode != 'edge_peek' and self._edge_peeked:
            self._set_edge_peeked(False)
        if mode != 'idle_orb' and getattr(self, '_in_idle_orb', False):
            self._expand_from_orb()
        try:
            store = TTSSettingsStore(getattr(self, 'config_dir', CONFIG_DIR))
            store.save({
                'hud_workflow_mode': mode,
                'hud_idle_orb_enabled': 'yes' if mode == 'idle_orb' else 'no',
            })
        except Exception:
            pass
        self._sync_window_opacity()

    def _sync_window_opacity(self, daemon_state: Optional[str] = None, data: Optional[Dict[str, Any]] = None):
        """Manage HUD opacity according to workflow mode:
        - standard: solid `hud_opacity` during active playback/paused, fades to `hud_idle_opacity` after idle timeout
        - unobtrusive: dims gently to `hud_unobtrusive_opacity` while playing when mouse is away so text stays readable
        - edge_peek: auto-tucks to a 14px screen-edge handle when mouse is away, expanding instantly on hover
        """
        now = time.time()
        if daemon_state is not None:
            self._last_daemon_state = daemon_state
        else:
            daemon_state = getattr(self, '_last_daemon_state', 'IDLE')

        if data is not None:
            self._last_state_data = data
        else:
            data = getattr(self, '_last_state_data', {})

        is_playing = bool(data.get('is_playing', False) or getattr(self.controller, 'is_playing', False))
        is_loading = bool(data.get('is_loading', False) or getattr(self.controller, 'is_loading', False))
        is_at_end = bool(data.get('is_at_end', False) or getattr(self.controller, 'is_at_end', False))

        # Audio is actively in use if daemon is generating/retrying/playing/paused,
        # or controller reports playing/loading, and it has not reached the end of passage.
        is_session_active = (
            daemon_state in ('GENERATING', 'RETRYING', 'PLAYING', 'PAUSED')
            or is_playing
            or is_loading
        ) and not is_at_end

        idle_fading_on = getattr(self, 'hud_idle_fading_enabled', True)
        wf_mode = getattr(self, 'hud_workflow_mode', 'standard')
        hover_away_sec = now - getattr(self, '_last_hover_leave_time', now)

        # Never collapse, shrink to orb, or fade while a popup menu (e.g. speed dropdown) is open
        popup_open = bool(
            getattr(self, '_popup_menu_open', False)
            or (QApplication.activePopupWidget() is not None)
        )
        if popup_open:
            self._last_hover_leave_time = now
            self._last_active_time = now
            if abs(self.windowOpacity() - 1.0) > 0.01:
                self.setWindowOpacity(1.0)
            return

        # Item #13: Idle Floating Corner Orb transition
        orb_mode = getattr(self, 'hud_idle_orb_enabled', False) or (wf_mode == 'idle_orb')
        if orb_mode:
            if is_session_active:
                self._last_active_time = now
                if getattr(self, '_in_idle_orb', False):
                    self._expand_from_orb()
            elif (
                not self.underMouse()
                and not self._dragging
                and not (hasattr(self, 'tools_box') and self.tools_box.isVisible())
                and (now - getattr(self, '_last_active_time', now)) >= getattr(self, 'hud_idle_timeout_sec', 5.0)
            ):
                self._shrink_to_orb()
                return

        # Edge-peek auto-tuck when mouse is away and tools drawer is closed
        if wf_mode == 'edge_peek' and not self.underMouse() and not self._dragging:
            drawer_open = hasattr(self, 'tools_box') and self.tools_box.isVisible()
            if not drawer_open and not self._edge_peeked and hover_away_sec >= 2.0:
                self._set_edge_peeked(True, manual=False)

        if self._edge_peeked:
            target_opacity = 0.72 if is_session_active else max(0.30, getattr(self, 'hud_idle_opacity', 0.15))
        elif wf_mode == 'unobtrusive' and not self.underMouse() and not self._dragging:
            if is_session_active:
                self._last_active_time = now
                if hover_away_sec >= 2.0:
                    target_opacity = getattr(self, 'hud_unobtrusive_opacity', 0.30)
                else:
                    target_opacity = getattr(self, 'hud_opacity', 1.0)
            elif idle_fading_on and (now - getattr(self, '_last_active_time', now)) >= getattr(self, 'hud_idle_timeout_sec', 5.0):
                target_opacity = getattr(self, 'hud_idle_opacity', 0.15)
            else:
                target_opacity = getattr(self, 'hud_unobtrusive_opacity', 0.30)
        elif is_session_active or not idle_fading_on:
            if is_session_active:
                self._last_active_time = now
            # Solid active opacity while synthesizing, playing, paused, or when idle fading is disabled
            target_opacity = getattr(self, 'hud_opacity', 1.0)
        else:
            idle_delay = getattr(self, 'hud_idle_timeout_sec', 5.0)
            idle_elapsed = now - getattr(self, '_last_active_time', now)
            if idle_elapsed >= idle_delay:
                target_opacity = getattr(self, 'hud_idle_opacity', 0.15)
            else:
                target_opacity = getattr(self, 'hud_opacity', 1.0)

        # Mouse hover always restores 100% full opacity immediately
        if self.underMouse():
            target_opacity = 1.0

        if abs(self.windowOpacity() - target_opacity) > 0.01:
            self.setWindowOpacity(target_opacity)

    def _ensure_stays_on_top(self, force: bool = True):
        """Guarantee the floating HUD window remains on top of all windows across virtual workspaces
        under X11 / Cinnamon (Muffin), throttling wmctrl spawns on background polling ticks."""
        try:
            self.raise_()
        except Exception:
            pass
        now = time.time()
        if not force and (now - getattr(self, '_last_wmctrl_time', 0.0)) < 8.0:
            return
        self._last_wmctrl_time = now
        # Skip wmctrl cleanly on Wayland sessions
        if os.environ.get('XDG_SESSION_TYPE', '').lower() == 'wayland' or (
            os.environ.get('WAYLAND_DISPLAY') and not os.environ.get('DISPLAY')
        ):
            return
        try:
            wid = int(self.winId())
            if wid > 0 and shutil.which('wmctrl'):
                subprocess.Popen(
                    ['wmctrl', '-i', '-r', hex(wid), '-b', 'add,above,sticky'],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
        except Exception:
            pass

    def showEvent(self, event):
        super().showEvent(event)
        self._ensure_stays_on_top(force=True)

    def enterEvent(self, event):
        """Boost opacity to 100% on hover, expand edge-peek if tucked, and ensure stays on top."""
        self._last_active_time = time.time()
        if getattr(self, '_edge_peeked', False):
            self._set_edge_peeked(False, manual=False)
        self.setWindowOpacity(1.0)
        self._ensure_stays_on_top(force=True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        """Restore appropriate opacity / schedule edge-peek when mouse leaves the floating player."""
        if getattr(self, '_popup_menu_open', False) or (QApplication.activePopupWidget() is not None):
            super().leaveEvent(event)
            return
        self._last_hover_leave_time = time.time()
        self._sync_window_opacity()
        super().leaveEvent(event)

    def wheelEvent(self, event):
        """Ctrl+Scroll anywhere over the HUD adjusts active opacity live in ±5% increments."""
        mods = event.modifiers() if hasattr(event, 'modifiers') else QApplication.keyboardModifiers()
        if mods & Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y()
            if delta != 0:
                step = 0.05 if delta > 0 else -0.05
                self.hud_opacity = round(max(0.20, min(1.00, getattr(self, 'hud_opacity', 1.0) + step)), 2)
                self.setWindowOpacity(self.hud_opacity)
                try:
                    store = TTSSettingsStore(getattr(self, 'config_dir', CONFIG_DIR))
                    store.save({'hud_opacity': f'{self.hud_opacity:.2f}'})
                except Exception:
                    pass
                event.accept()
                return
        super().wheelEvent(event)

    def cycle_hud_profile(self):
        """Re-assert Complete Layout with all buttons enabled (Shift+P)."""
        play_haptic_click()
        self._active_hud_profile = 'default'

        try:
            store = TTSSettingsStore(getattr(self, 'config_dir', CONFIG_DIR))
            patch = {
                'hud_btn_speed': 'yes', 'hud_btn_mode_tag': 'yes', 'hud_btn_start': 'yes',
                'hud_btn_back': 'yes', 'hud_btn_play_pause': 'yes', 'hud_btn_fwd': 'yes',
                'hud_btn_end': 'yes', 'hud_btn_stop': 'yes', 'hud_show_progress': 'yes',
                'hud_show_chunks': 'yes', 'hud_btn_close': 'yes', 'hud_btn_more': 'yes',
                'hud_btn_transcript': 'yes', 'hud_btn_cc': 'yes',
                'hud_btn_queue': 'yes', 'hud_btn_ocr': 'yes', 'hud_btn_save': 'yes',
                'hud_btn_settings': 'yes', 'hud_expand_tools_drawer': 'no',
                'active_hud_profile': 'default'
            }
            store.save(patch)
            self.apply_button_settings(patch)
            if hasattr(self, 'lbl_state_hint'):
                self.lbl_state_hint.setText("Profile: Complete (All Actions Enabled)")
        except Exception:
            pass

    @property
    def duration_display_text(self) -> str:
        """Plain-text representation of the current duration/remaining display."""
        return getattr(self, '_duration_plain_text', '0:00')

    def _on_duration_clicked(self, event):
        """Toggle `lbl_duration` between total duration `2:00 (1:00)` and speed-adjusted remaining `-0:45`."""
        if event.button() == Qt.MouseButton.LeftButton:
            self._show_remaining_time = not getattr(self, '_show_remaining_time', False)
            self._refresh_duration_label()
            event.accept()
            return
        event.ignore()

    def _refresh_duration_label(
        self,
        dur: Optional[float] = None,
        speed: Optional[float] = None,
        cur: Optional[float] = None,
    ):
        """Update `lbl_duration` with:
        - Total mode: `2:00 (1:00)` with subtle color tint on parenthesized speed time
        - Remaining mode (click to toggle): `-0:45` real-time countdown at active speed
        - Hover tooltip with wall-clock finish ETA (`Finishes at HH:MM`)
        Also keeps `queue_window`'s runtime summary synchronized with current speed."""
        if not hasattr(self, 'lbl_duration'):
            return
        d = self.controller.total_duration if dur is None else dur
        s = self.controller.speed if speed is None else speed
        c = self.controller.current_time if cur is None else cur
        try:
            spd = float(s) if s and float(s) > 0 else 1.0
        except (TypeError, ValueError):
            spd = 1.0
        theme = getattr(self, '_current_theme', 'dark')
        is_light = (theme == 'light')

        # Sync queue runtime summary header with live playback speed
        if hasattr(self, 'queue_window') and hasattr(self.queue_window, 'set_playback_speed'):
            self.queue_window.set_playback_speed(spd)

        rem_raw = max(0.0, float(d or 0.0) - float(c or 0.0))
        rem_wall = rem_raw / spd if d and d > 0 else 0.0

        eta_suffix = ''
        if d and d > 0 and rem_wall > 0.5:
            eta_dt = datetime.datetime.now() + datetime.timedelta(seconds=rem_wall)
            eta_suffix = f" · Finishes at {eta_dt.strftime('%H:%M')}"

        if getattr(self, '_show_remaining_time', False) and d and d > 0:
            rem_str = f'-{format_time(rem_wall)}'
            self._duration_plain_text = rem_str
            if abs(spd - 1.0) >= 0.01:
                tint = ('#4F46E5' if is_light else '#818CF8') if spd > 1.0 else ('#D97706' if is_light else '#F59E0B')
                self.lbl_duration.setText(f'<span style="color: {tint}; font-weight: 600;">{rem_str}</span>')
                self.lbl_duration.setToolTip(
                    f"Remaining: {format_time(rem_raw)} · At {spd:g}x speed: {format_time(rem_wall)}{eta_suffix}\nClick for total duration"
                )
            else:
                self.lbl_duration.setText(rem_str)
                self.lbl_duration.setToolTip(
                    f"Remaining: {format_time(rem_raw)}{eta_suffix}\nClick for total duration"
                )
        else:
            self._duration_plain_text = format_duration_with_speed(d, spd)
            self.lbl_duration.setText(format_duration_with_speed_html(d, spd, theme=theme))
            if d and d > 0 and abs(spd - 1.0) >= 0.01:
                self.lbl_duration.setToolTip(
                    f"Total audio: {format_time(d)} · At {spd:g}x speed: {format_time(d / spd)}{eta_suffix}\nClick for remaining countdown"
                )
            elif d and d > 0:
                self.lbl_duration.setToolTip(
                    f"Total audio: {format_time(d)}{eta_suffix}\nClick for remaining countdown"
                )
            else:
                self.lbl_duration.setToolTip("Total audio: 0:00")

    def _on_speed_wheel(self, event):
        """Allow fine-grained speed adjustment only with Ctrl+Scroll over the speed pill (+/- 0.05x)."""
        mods = event.modifiers() if hasattr(event, 'modifiers') else QApplication.keyboardModifiers()
        if not (mods & Qt.KeyboardModifier.ControlModifier):
            event.ignore()
            return
        delta = event.angleDelta().y()
        if delta != 0:
            step = 0.05 if delta > 0 else -0.05
            new_spd = round(self.controller.speed + step, 2)
            self.controller.set_speed(new_spd, source='hud_wheel')
            eff = round(new_spd * getattr(self.controller, 'active_rate_mult', 1.0), 2)
            self.btn_speed.setText(f"{eff:g}x")
            tip = f'Playback Speed: {eff:g}x (click for menu, Ctrl+Scroll ±0.05x)'
            self.btn_speed.setToolTip(tip)
            self._refresh_duration_label(speed=self.controller.speed)
            event.accept()
            return
        event.ignore()

    def apply_theme(self, theme: Optional[str] = None):
        target = theme or get_effective_theme(QApplication.instance())
        if target == getattr(self, '_current_theme', None) and getattr(self, '_theme_applied', False):
            return
        self._current_theme = target
        self._theme_applied = True
        self.setStyleSheet(get_player_hud_stylesheet(target))

        icon_color = '#475569' if target == 'light' else '#9CA3AF'
        sec_color = '#334155' if target == 'light' else '#E5E7EB'
        stop_color = '#E11D48' if target == 'light' else '#FCA5A5'

        for btn in (
            getattr(self, 'btn_more', None),
            getattr(self, 'btn_transcript', None),
            getattr(self, 'btn_cc', None),
            getattr(self, 'btn_queue', None),
            getattr(self, 'btn_ocr', None),
            getattr(self, 'btn_save', None),
            getattr(self, 'btn_settings', None),
            getattr(self, 'btn_close', None),
            getattr(self, 'btn_dock_close', None),
        ):
            if btn is not None:
                iname = btn.property('iconName')
                if iname:
                    btn.setIcon(lucide_icon(iname, icon_color, 13 if btn is getattr(self, 'btn_dock_close', None) else 14))

        if hasattr(self, 'btn_speed'):
            speed_icon_color = '#4338CA' if target == 'light' else '#A5B4FC'
            self.btn_speed.setIcon(lucide_icon('chevrons-up-down', speed_icon_color, 11))
            self.btn_speed.setIconSize(QSize(11, 11))
        if hasattr(self, 'btn_start'):
            self.btn_start.setIcon(lucide_icon('skip-back', sec_color, 14))
        if hasattr(self, 'btn_back'):
            self.btn_back.setIcon(QIcon())
        if hasattr(self, 'btn_fwd'):
            self.btn_fwd.setIcon(QIcon())
        if hasattr(self, 'btn_end'):
            self.btn_end.setIcon(lucide_icon('skip-forward', sec_color, 14))
        elif hasattr(self, 'btn_stop'):
            self.btn_stop.setIcon(lucide_icon('square', stop_color, 15))
        if hasattr(self, 'btn_more'):
            self.btn_more.setIcon(lucide_icon('more-horizontal', icon_color, 14))

        if hasattr(self, 'transcript_window'):
            self.transcript_window.apply_theme(target)
        if hasattr(self, 'subtitles_window'):
            self.subtitles_window.load_settings()

    def _make_util_btn(self, icon_name: str, tooltip: str, label_text: str = '') -> QPushButton:
        btn = QPushButton()
        btn.setProperty('class', 'utilBtn')
        btn.setProperty('iconName', icon_name)
        color = '#475569' if getattr(self, '_current_theme', '') == 'light' else '#9CA3AF'
        btn.setIcon(lucide_icon(icon_name, color, 14))
        btn.setIconSize(QSize(14, 14))
        btn.setToolTip(tooltip)
        btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn._icon_name = icon_name
        btn._tooltip_text = tooltip
        btn._label_text = label_text
        return btn

    def _restore_position(self):
        pos = load_ui_positions().get('floating_player')
        primary = QApplication.primaryScreen()
        avail = primary.availableGeometry() if primary else QRect(0, 0, 1920, 1080)
        target_x = max(10, int(avail.right()) - self.width() - 28)
        target_y = max(10, int(avail.bottom()) - 185)
        if pos and isinstance(pos.get('x'), int) and isinstance(pos.get('y'), int):
            px, py = pos['x'], pos['y']
            target_pt = QPoint(px, py)
            screen = QApplication.screenAt(target_pt) or primary
            if screen is not None:
                s_avail = screen.availableGeometry()
                target_x = max(int(s_avail.left()) + 10, min(px, int(s_avail.right()) - self.width() - 10))
                target_y = max(int(s_avail.top()) + 10, min(py, int(s_avail.bottom()) - 150))
        self._anchor_y = target_y
        self.move(target_x, target_y)

    def _is_transcript_actually_open(self) -> bool:
        """Return True only when the unified docked panel is genuinely visible on the Transcript tab."""
        return bool(
            hasattr(self, 'docked_panel')
            and self.docked_panel.isVisible()
            and getattr(self, '_docked_active_tab', '') == 'transcript'
        )

    def _shrink_to_fit(self):
        """Force the frameless window to collapse its height back to the exact content size,
        preserving the user's current position without jumping to a stale anchor."""
        self._relayout_window()
        self._anchor_y = self.y()
        self._ensure_stays_on_top(force=False)

    def update_from_state(self, daemon_state: str):
        try:
            self._update_from_state_internal(daemon_state)
        except Exception as exc:
            logger.debug("update_from_state error: %s", exc)

    def _update_from_state_internal(self, daemon_state: str):
        # Poll and adapt to OS or user theme changes (system default / dark / light)
        target_theme = get_effective_theme(QApplication.instance())
        if target_theme != getattr(self, '_current_theme', 'dark'):
            self.apply_theme(target_theme)
            if hasattr(self, 'queue_window'):
                self.queue_window.apply_theme(target_theme)

        # Dynamic live button settings reload when settings.json changes
        try:
            settings_file = os.path.join(getattr(self, 'config_dir', CONFIG_DIR), 'settings.json')
            if os.path.isfile(settings_file):
                mtime = os.path.getmtime(settings_file)
                if getattr(self, '_last_settings_mtime', 0.0) != mtime:
                    self._last_settings_mtime = mtime
                    self.apply_button_settings()
        except Exception:
            pass

        # Poll queue file changes
        self.queue_window.load_from_disk()
        self.btn_queue.setChecked(self.queue_window.isVisible())

        data = self.controller.refresh(daemon_state)
        sid = self.controller.session_id

        # Check if we should auto-advance the queue when an item finishes
        if data['is_at_end'] and self.queue_window.is_playing_from_queue:
            next_idx = self.queue_window.current_index + 1
            if next_idx < len(self.queue_window.queue_items):
                self._play_queue_item(next_idx)
                return
            elif self.queue_window.loop_enabled and len(self.queue_window.queue_items) > 0:
                self._play_queue_item(0)
                return
            else:
                self.queue_window.is_playing_from_queue = False
                self.queue_window.save_to_disk()
                self.queue_window._rebuild_list()

        # Auto-show floating player when active or in replay state (if enabled in settings)
        show_pref = read_bool_config('show_hud', read_bool_config('show_floating_player', True))
        replay_pref = read_bool_config('replay_at_end', read_bool_config('enable_replay', True))

        is_active = daemon_state in ('GENERATING', 'RETRYING', 'PLAYING', 'PAUSED') or data['is_playing']
        should_stay_for_replay = replay_pref and data['is_at_end'] and sid != '' and sid != self.user_dismissed_session
        is_pinned = getattr(self, 'manually_opened', False) or (hasattr(self, 'tools_box') and self.tools_box.isVisible())
        orb_mode = getattr(self, 'hud_idle_orb_enabled', False) or (getattr(self, 'hud_workflow_mode', 'standard') == 'idle_orb')

        if is_active and sid != self.user_dismissed_session and show_pref:
            if getattr(self, '_in_idle_orb', False):
                self._expand_from_orb()
            elif not self.isVisible():
                self.show()
                self._ensure_stays_on_top(force=True)
            else:
                self._ensure_stays_on_top(force=False)
            # Restore Live Transcript companion window if user left it open previously
            if sid and sid != getattr(self, '_last_restored_transcript_sid', ''):
                self._last_restored_transcript_sid = sid
                if (
                    getattr(self, '_transcript_remember_open', True)
                    and getattr(self, '_transcript_last_open', False)
                    and hasattr(self, 'transcript_window')
                    and not self.transcript_window.isVisible()
                ):
                    self.transcript_window._sync_transcript(sid, data.get('chunks_meta', []), data.get('active_segment_index', 0))
                    self.transcript_window.show()
                    if hasattr(self, 'btn_transcript'):
                        self.btn_transcript.setChecked(self._is_transcript_actually_open())
        elif not is_active and not should_stay_for_replay and not is_pinned:
            if orb_mode:
                self._sync_window_opacity(daemon_state, data)
                if not self.isVisible() and not getattr(self, '_in_idle_orb', False):
                    self._shrink_to_orb()
            elif self.isVisible() and not self.queue_window.isVisible():
                self.hide()
        elif self.isVisible():
            self._ensure_stays_on_top(force=False)

        # Always sync Subtitles Overlay BEFORE early return so captions keep running even when player bar is minimized/hidden!
        self._sync_subtitles_overlay(daemon_state, data, sid, is_active, persistence_mode=self.subtitles_persistence_mode)

        if not self.isVisible():
            if orb_mode and not is_active and not getattr(self, '_in_idle_orb', False):
                self._sync_window_opacity(daemon_state, data)
            return

        title = data.get('title', 'Speech')
        self.title_lbl.setText(title)
        self.title_lbl.setToolTip(title)

        if hasattr(self, 'lbl_mode_tag'):
            raw_title = str(title).strip()
            if not raw_title or raw_title.lower() in ('speak a loud', 'speech', 'selected text'):
                tag_txt = 'Speech'
            elif len(raw_title) > 16:
                tag_txt = raw_title[:15].rstrip() + '…'
            else:
                tag_txt = raw_title
            self.lbl_mode_tag.setText(tag_txt)
            self.lbl_mode_tag.setToolTip(raw_title)

        eff_spd = data.get('effective_speed', data.get('speed', 1.0))
        raw_spd = data.get('speed', 1.0)
        a_lang = data.get('active_lang', 'en').upper()
        a_rate = data.get('active_rate', '+0%')
        
        # Keep speed pill text clean and show lock status in tooltip
        self.btn_speed.setText(f"{eff_spd:g}x")
        
        lock_info = "\n🔒 Speed Lock: ON (per-language rates disabled)" if getattr(self, '_speed_lock_enabled', True) else ""
        self.btn_speed.setToolTip(
            f"Speaking Speed: {eff_spd:g}x [{a_lang} rate {a_rate} × player {raw_spd:g}x]{lock_info}\n"
            f"Click: speed menu | Ctrl+Scroll: ±0.05x"
        )

        prev_q_vis = self.queue_banner.isVisible()
        if self.queue_window.is_playing_from_queue and self.queue_window.queue_items:
            q_idx = self.queue_window.current_index + 1
            q_tot = len(self.queue_window.queue_items)
            self.queue_banner.setText(f'Queue: {q_idx}/{q_tot}')
            self.queue_banner.setVisible(True)
        else:
            self.queue_banner.setVisible(False)
        if self.queue_banner.isVisible() != prev_q_vis and not getattr(self, '_edge_peeked', False):
            self._relayout_window()

        # Update Timeline Scrubber & YouTube-style Buffered Progress Bar
        dur = data['duration']
        cur = data['current_time']
        tot_c = data['total_chunks']
        comp_c = data['completed_chunks']
        fail_c = data['failed_chunks']
        pct = data['overall_progress']
        is_buffering = bool(data.get('is_buffering', False))

        self._refresh_duration_label(dur=dur, speed=raw_spd, cur=cur)
        if not self.slider.is_dragging():
            self.lbl_current.setText(format_time(cur))
            if dur > 0:
                ratio = max(0.0, min(1.0, cur / dur))
                self.slider.blockSignals(True)
                self.slider.setValue(int(round(ratio * 1000)))
                self.slider.blockSignals(False)
            else:
                self.slider.blockSignals(True)
                self.slider.setValue(0)
                self.slider.blockSignals(False)

        self.slider.set_buffer_state(
            buffered_segments=data.get('buffered_segments', []),
            buffered_ratio=data.get('buffered_ratio', 0.0),
            is_loading=bool(data['is_loading']),
            is_buffering=is_buffering,
            theme=getattr(self, '_current_theme', 'dark'),
        )

        # Update slim edge-peek progress indicator when tucked
        if hasattr(self, 'edge_progress_fill') and getattr(self, '_edge_peeked', False):
            prog_ratio = max(0.0, min(1.0, (cur / dur) if dur > 0 else (pct / 100.0)))
            fill_h = max(10, int(round(prog_ratio * 52)))
            self.edge_progress_fill.setFixedHeight(fill_h)
            fill_col = '#F59E0B' if (data['is_loading'] or is_buffering) else ('#10B981' if data['is_playing'] else '#6366F1')
            self.edge_progress_fill.setStyleSheet(f'background-color: {fill_col}; border-radius: 3px;')

        # Allow seeking along the full timeline as soon as chunks exist (even while remaining chunks download!)
        can_seek = dur > 0 and (not data['is_loading'] or comp_c > 0)
        self.slider.setEnabled(can_seek)
        self.btn_back.setEnabled(can_seek)
        self.btn_fwd.setEnabled(can_seek)
        if hasattr(self, 'btn_start'):
            self.btn_start.setEnabled(can_seek)
        if hasattr(self, 'btn_end'):
            self.btn_end.setEnabled(can_seek)

        # Update Hero Button, Status LED & State Hint
        if data['is_loading'] or is_buffering:
            self.status_dot.setStyleSheet('color: #F59E0B; font-size: 11px;')
            if hasattr(self, 'status_led'):
                self.status_led.setStyleSheet(
                    'background-color: #F59E0B; border: 1px solid rgba(245, 158, 11, 0.6); '
                    'border-radius: 4px;'
                )
                self.status_led.setToolTip(
                    f'Status: Buffering audio ({comp_c}/{tot_c} chunks ready)…' if tot_c > 0
                    else 'Status: Extracting & synthesizing speech…'
                )
            self.lbl_state_hint.setText(f'Buffering {comp_c}/{tot_c}…' if tot_c > 0 else 'Preparing…')
            self.btn_play_pause.setIcon(lucide_icon('loader-2', '#FFFFFF', 14))
            self.btn_play_pause.setToolTip(
                f'Buffering audio ({comp_c}/{tot_c} chunks ready)…' if tot_c > 0
                else 'Preparing neural speech…'
            )
        elif data['is_at_end']:
            self.status_dot.setStyleSheet('color: #818CF8; font-size: 11px;')
            if hasattr(self, 'status_led'):
                self.status_led.setStyleSheet(
                    'background-color: #818CF8; border: 1px solid rgba(129, 140, 248, 0.6); '
                    'border-radius: 4px;'
                )
                self.status_led.setToolTip('Status: Finished / Replay')
            self.lbl_state_hint.setText('Finished')
            self.btn_play_pause.setIcon(lucide_icon('rotate-cw', '#FFFFFF', 14))
            self.btn_play_pause.setToolTip('Replay from beginning')
        elif data['is_playing']:
            self.status_dot.setStyleSheet('color: #10B981; font-size: 11px;')
            if hasattr(self, 'status_led'):
                self.status_led.setStyleSheet(
                    'background-color: #10B981; border: 1px solid rgba(16, 185, 129, 0.6); '
                    'border-radius: 4px;'
                )
                self.status_led.setToolTip('Status: Playing audio')
            self.lbl_state_hint.setText('Playing')
            self.btn_play_pause.setIcon(lucide_icon('pause', '#FFFFFF', 14))
            buf_tip = f' (Buffered {comp_c}/{tot_c})' if (tot_c > 1 and comp_c < tot_c) else ''
            self.btn_play_pause.setToolTip(f'Pause (Space / Super+P){buf_tip}')
        else:
            self.status_dot.setStyleSheet('color: #38BDF8; font-size: 11px;')
            if hasattr(self, 'status_led'):
                self.status_led.setStyleSheet(
                    'background-color: #38BDF8; border: 1px solid rgba(56, 189, 248, 0.6); '
                    'border-radius: 4px;'
                )
                self.status_led.setToolTip('Status: Paused')
            self.lbl_state_hint.setText('Paused')
            self.btn_play_pause.setIcon(lucide_icon('play', '#FFFFFF', 14))
            self.btn_play_pause.setToolTip('Resume (Space / Super+P)')

        # Opacity & Non-Intrusive Workflow Management
        self._sync_window_opacity(daemon_state, data)

        # Opt-in Legacy Chunked Progress Strip (disabled by default so the floating
        # popup maintains a 100% constant height; buffer state renders inline in the scrubber!)
        show_legacy_strip = getattr(self, '_cfg_show_chunks', True) and getattr(self, '_cfg_show_chunk_strip', False)
        if show_legacy_strip and tot_c > 0 and (comp_c + fail_c < tot_c or data['is_loading']):
            self._chunks_completed_at = 0.0
            if not self.chunk_box.isVisible():
                self.chunk_box.setVisible(True)
                self._relayout_window()
            self.lbl_chunk_phase.setText(f'Generating chunks ({comp_c}/{tot_c})…')
            self.lbl_chunk_pct.setText(f'{pct}%')
            bar_w = max(4, int((self.chunk_bar_bg.width() or 290) * (pct / 100.0)))
            self.chunk_bar_fill.setGeometry(0, 0, bar_w, 5)
            self._sync_chunk_pills(data['chunk_statuses'])
        else:
            if show_legacy_strip and self._chunks_completed_at == 0.0 and tot_c > 1 and self.chunk_box.isVisible():
                self._chunks_completed_at = time.time()
                self.lbl_chunk_phase.setText(f'All {tot_c} chunks ready')
                self.lbl_chunk_pct.setText('100%')
                self.chunk_bar_fill.setGeometry(0, 0, self.chunk_bar_bg.width() or 290, 5)
                self._sync_chunk_pills(data['chunk_statuses'])
            if self.chunk_box.isVisible() and (
                not show_legacy_strip
                or (self._chunks_completed_at > 0 and (time.time() - self._chunks_completed_at) > 1.8)
                or (tot_c <= 1 and not data['is_loading'])
            ):
                self.chunk_box.setVisible(False)
                self._shrink_to_fit()

        # Sync Interactive Transcript Window if visible
        if hasattr(self, 'transcript_window') and self.transcript_window.isVisible():
            self.transcript_window._sync_transcript(sid, data.get('chunks_meta', []), data.get('active_segment_index', 0))

    def _sync_subtitles_overlay(self, daemon_state: str, data: Dict[str, Any], sid: str, is_active: bool, persistence_mode: str = 'as long as turned on') -> None:
        """Sync SubtitlesWindow reliably even when the floating player bar is hidden/minimized,
        avoiding 6-7Hz show/hide flicker during GENERATING before chunks_meta arrives."""
        if not hasattr(self, 'subtitles_window'):
            return
        in_edit = getattr(self.subtitles_window, '_edit_mode', False)
        in_preview = time.time() < getattr(self.subtitles_window, '_preview_until', 0.0)
        cfg_dir = getattr(self, 'config_dir', CONFIG_DIR)
        has_json = os.path.isfile(os.path.join(cfg_dir, 'settings.json'))
        sub_enabled = bool(getattr(self, '_cfg_subtitles_enabled', False))
        if not has_json:
            sub_enabled = sub_enabled or read_bool_config('subtitles_enabled', False)
        auto_sub = (
            getattr(self.subtitles_window, 'auto_show', False)
            or bool(getattr(self, '_cfg_subtitles_auto_show', False))
            or (not has_json and read_bool_config('subtitles_auto_show', False))
        )
        chunks_meta = data.get('chunks_meta') or []
        has_chunks = bool(chunks_meta)

        # Handle persistence modes
        if persistence_mode == 'once selected':
            # Show only if it's the first active session and subtitles are enabled
            show = is_active and sub_enabled and not self.subtitles_window.isVisible()
        elif persistence_mode == 'as long as turned on':
            # Show when active and subtitles are enabled (current behavior)
            show = is_active and sub_enabled
        elif persistence_mode == 'only for selected text':
            # Show only when active, subtitles enabled, and text is selected
            show = is_active and sub_enabled and has_chunks and not in_edit and not in_preview
        else:
            show = is_active and sub_enabled

        if not is_active:
            if self.subtitles_window.isVisible() and not in_edit and not in_preview:
                self.subtitles_window.canvas.clear()
                self.subtitles_window.lbl_text.setText('')
                self.subtitles_window.hide()
            return

        if show:
            if not self.subtitles_window.isVisible():
                self.subtitles_window.load_settings()
                if self.isVisible():
                    self.subtitles_window.reposition(anchor_pos=self.pos())
                else:
                    self.subtitles_window.reposition()
                self.subtitles_window.show()
                self.subtitles_window._ensure_stays_on_top(force=True)
            if hasattr(self, 'btn_cc'):
                self.btn_cc.setChecked(True)

        if self.subtitles_window.isVisible() and has_chunks:
            if self.isVisible():
                self.subtitles_window._anchor_pos = self.pos()
            self.subtitles_window.sync_audio(
                sid,
                chunks_meta,
                data.get('active_segment_index', 0),
                self.controller.current_time,
                self.controller.chunk_durations,
            )
            self.subtitles_window._ensure_stays_on_top(force=False)

    @property
    def _transcript_rows(self) -> List[QFrame]:
        return self.transcript_window._transcript_rows

    @_transcript_rows.setter
    def _transcript_rows(self, val: List[QFrame]):
        self.transcript_window._transcript_rows = val

    @property
    def _segment_words(self) -> Dict[int, List[Dict[str, Any]]]:
        if hasattr(self, 'transcript_window'):
            return self.transcript_window._segment_words
        return {}

    @_segment_words.setter
    def _segment_words(self, val: Dict[int, List[Dict[str, Any]]]):
        if hasattr(self, 'transcript_window'):
            self.transcript_window._segment_words = val

    def _sync_transcript(self, session_id: str, chunks_meta: List[dict], active_idx: int):
        self.transcript_window._sync_transcript(session_id, chunks_meta, active_idx)

    def _sync_chunk_pills(self, statuses: List[str]):
        while self.chunk_pills_layout.count():
            item = self.chunk_pills_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        max_pills = min(len(statuses), 10)
        for idx in range(max_pills):
            st = statuses[idx]
            if st == 'completed':
                sym, cls = '✓', 'chunkPillCompleted'
            elif st == 'processing':
                sym, cls = '⟳', 'chunkPillProcessing'
            elif st == 'failed':
                sym, cls = '✕', 'chunkPillFailed'
            else:
                sym, cls = '○', 'chunkPillPending'
            pill = QLabel(f'{idx + 1} {sym}')
            pill.setProperty('class', cls)
            pill.setToolTip(f'Chunk {idx + 1}: {st}')
            self.chunk_pills_layout.addWidget(pill)
        if len(statuses) > max_pills:
            more = QLabel(f'+{len(statuses) - max_pills}')
            more.setProperty('class', 'chunkPillPending')
            self.chunk_pills_layout.addWidget(more)
        self.chunk_pills_layout.addStretch(1)

    def _on_slider_moved(self, val: int):
        if self.slider.is_dragging() and self.controller.total_duration > 0:
            preview_t = (val / 1000.0) * self.controller.total_duration
            self.lbl_current.setText(format_time(preview_t))
            if getattr(self, '_show_remaining_time', False):
                self._refresh_duration_label(dur=self.controller.total_duration, speed=self.controller.speed, cur=preview_t)

    def _on_seek_requested(self, ratio: float):
        if self.controller.total_duration > 0:
            target = ratio * self.controller.total_duration
            self.controller.seek_global(target)

    def _on_hero_clicked(self):
        if self.controller.is_loading:
            return
        play_haptic_click()
        if self.controller.is_at_end:
            self.controller.replay()
        else:
            self.controller.toggle_pause()

    def _on_start_clicked(self):
        play_haptic_click()
        if getattr(self.queue_window, 'is_playing_from_queue', False):
            if self.controller.current_time <= 2.5 and self.queue_window.current_index > 0:
                self._play_queue_item(self.queue_window.current_index - 1)
                return
        self.controller.restart_playback()

    def _on_end_clicked(self):
        play_haptic_click()
        if getattr(self.queue_window, 'is_playing_from_queue', False):
            next_idx = self.queue_window.current_index + 1
            if next_idx < len(self.queue_window.queue_items):
                self._play_queue_item(next_idx)
                return
            elif self.queue_window.loop_enabled and len(self.queue_window.queue_items) > 0:
                self._play_queue_item(0)
                return
        # Move progress to complete as if audio is finished and listened to, without closing the tool
        self.controller.skip_to_end()
        self.update_from_state('IDLE')

    def _on_stop_clicked(self):
        play_haptic_click()
        self.manually_opened = False
        if hasattr(self, 'tools_box'):
            self.tools_box.setVisible(False)
            if hasattr(self, 'btn_more'):
                self.btn_more.setChecked(False)
        self.user_dismissed_session = self.controller.session_id
        self.queue_window.is_playing_from_queue = False
        self.queue_window.save_to_disk()
        self.controller.stop()
        self.hide()

    def _on_close_clicked(self):
        play_haptic_click()
        self.manually_opened = False
        if hasattr(self, 'tools_box'):
            self.tools_box.setVisible(False)
            if hasattr(self, 'btn_more'):
                self.btn_more.setChecked(False)
        self.user_dismissed_session = self.controller.session_id
        save_ui_position('floating_player', self.x(), self.y())
        self.hide()

    def _cycle_speed(self):
        play_haptic_click()
        cur = self.controller.speed
        next_speed = 1.0
        for s in self.SPEED_STEPS:
            if s > cur + 0.02:
                next_speed = s
                break
        else:
            next_speed = self.SPEED_STEPS[0]
        self.controller.set_speed(next_speed, source='hud_cycle')
        self.btn_speed.setText(f"{next_speed:g}x")
        self._refresh_duration_label(speed=self.controller.speed)

    def _show_speed_menu(self, pos: Optional[QPoint] = None):
        is_light = getattr(self, '_current_theme', '') == 'light'
        bg_color = '#FFFFFF' if is_light else '#14161D'
        text_color = '#1E293B' if is_light else '#F3F4F6'
        border_color = 'rgba(99, 102, 241, 0.35)' if is_light else 'rgba(99, 102, 241, 0.45)'
        hover_bg = '#EEF2FF' if is_light else 'rgba(99, 102, 241, 0.28)'
        hover_fg = '#312E81' if is_light else '#FFFFFF'

        menu = QMenu(self)
        menu.setStyleSheet(f"""
            QMenu {{
                background-color: {bg_color};
                color: {text_color};
                border: 1px solid {border_color};
                border-radius: 8px;
                padding: 4px;
                min-width: 76px;
            }}
            QMenu::item {{
                padding: 5px 14px;
                border-radius: 5px;
                font-size: 11px;
                font-weight: 600;
                color: {text_color};
            }}
            QMenu::item:selected {{
                background-color: {hover_bg};
                color: {hover_fg};
            }}
        """)

        for s in [0.75, 1.0, 1.15, 1.25, 1.5, 1.75, 2.0]:
            chk = '  ✓' if abs(s - self.controller.speed) < 0.03 else ''
            label = f"{s:g}x{chk}"
            act = menu.addAction(label)
            act.triggered.connect(lambda _, spd=s: (
                self.controller.set_speed(spd, source='hud_menu'),
                self.btn_speed.setText(f"{spd:g}x"),
                self.btn_speed.setToolTip(f'Playback Speed: {spd:g}x (click for menu, Ctrl+Scroll ±0.05x)'),
                self._refresh_duration_label(speed=self.controller.speed),
            ))

        menu.addSeparator()
        locked_now = self.controller._is_speed_locked() if hasattr(self.controller, '_is_speed_locked') else getattr(self, '_speed_lock_enabled', True)
        act_lock = menu.addAction('🔒 Lock speed (all languages)')
        act_lock.setCheckable(True)
        act_lock.setChecked(locked_now)
        act_lock.triggered.connect(self._toggle_speed_lock)

        # Anchor left-click cleanly below the speed pill; right-click opens at cursor.
        self._popup_menu_open = True
        try:
            if pos is None:
                anchor = self.btn_speed.mapToGlobal(QPoint(0, self.btn_speed.height() + 3))
                menu.exec(anchor)
            else:
                menu.exec(self.btn_speed.mapToGlobal(pos))
        finally:
            self._popup_menu_open = False
            now = time.time()
            self._last_hover_leave_time = now
            self._last_active_time = now

    def _toggle_speed_lock(self, checked: bool) -> None:
        """Toggle Speed Lock directly from the HUD speed pill menu and persist immediately."""
        enabled = bool(checked)
        self._speed_lock_enabled = enabled
        if hasattr(self, 'controller') and self.controller is not None:
            self.controller._speed_lock_enabled = enabled
        write_config('speed_lock', 'yes' if enabled else 'no')
        cur_spd = round(float(getattr(self.controller, 'speed', 1.0) or 1.0), 2)
        if enabled:
            write_config('global_speed', f'{cur_spd}')
            for lk in ('en', 'ar', 'de'):
                write_config(f'speed_{lk}', f'{cur_spd}')
        try:
            from tts_text_processor import TTSSettingsStore
            store = TTSSettingsStore(config_dir=getattr(self, 'config_dir', CONFIG_DIR))
            patch = {'speed_lock': 'yes' if enabled else 'no'}
            if enabled:
                patch['global_speed'] = f'{cur_spd}'
                for lk in ('en', 'ar', 'de'):
                    patch[f'speed_{lk}'] = f'{cur_spd}'
            store.save(patch)
        except Exception:
            pass
        lock_info = "\n🔒 Speed Lock: ON (per-language rates disabled)" if enabled else "\nSpeed Lock: OFF (per-language speeds active)"
        if hasattr(self, 'btn_speed'):
            self.btn_speed.setToolTip(f"Playback Speed: {cur_spd:g}x{lock_info}\nClick: speed menu | Ctrl+Scroll: ±0.05x")

    def _open_docked_tab(self, tab: str):
        """Open the unified resizable docked panel on 'transcript' | 'playlist' | 'history'."""
        tab = (tab or 'transcript').lower()
        if tab not in ('transcript', 'playlist', 'history'):
            tab = 'transcript'
        self._docked_active_tab = tab
        self._last_active_time = time.time()
        self.manually_opened = True
        if getattr(self, '_in_idle_orb', False):
            self._expand_from_orb()

        # Collapse tools drawer so it is NEVER stacked right above the docked tab bar
        if hasattr(self, '_drawer_anim') and self._drawer_anim is not None:
            self._drawer_anim.stop()
        if hasattr(self, 'tools_box') and self.tools_box.isVisible():
            self.tools_box.setVisible(False)
        if hasattr(self, 'btn_more'):
            self.btn_more.setChecked(False)

        if hasattr(self, 'btn_dock_transcript'):
            self.btn_dock_transcript.setChecked(tab == 'transcript')
        if hasattr(self, 'btn_dock_playlist'):
            self.btn_dock_playlist.setChecked(tab == 'playlist')
        if hasattr(self, 'btn_dock_history'):
            self.btn_dock_history.setChecked(tab == 'history')

        if tab == 'transcript':
            self.transcript_window.setVisible(True)
            self.docked_stack.setCurrentWidget(self.transcript_window)
            self.transcript_window._sync_transcript(
                self.controller.session_id,
                self.controller.chunks_meta,
                self.controller.active_segment_index,
            )
            if hasattr(self, 'btn_transcript'):
                self.btn_transcript.setChecked(True)
            if hasattr(self, 'btn_queue'):
                self.btn_queue.setChecked(False)
            self._transcript_last_open = True
            try:
                TTSSettingsStore(getattr(self, 'config_dir', CONFIG_DIR)).save({'transcript_last_open': 'yes'})
            except Exception:
                pass
        else:
            self.docked_stack.setCurrentWidget(self.queue_window)
            self.queue_window.load_from_disk(force=True)
            self.queue_window.switch_tab('history' if tab == 'history' else 'queue')
            if hasattr(self, 'btn_queue'):
                self.btn_queue.setChecked(True)
            if hasattr(self, 'btn_transcript'):
                self.btn_transcript.setChecked(False)

        self.docked_panel.setVisible(True)
        saved_w, saved_h = load_ui_size('floating_player_expanded', 440, 420)
        self.setMinimumSize(340, 300)
        self.setMaximumSize(1200, 920)
        self.resize(max(340, saved_w), max(300, saved_h))
        self._relayout_window()
        self.show()
        self.raise_()
        self._ensure_stays_on_top(force=True)

    def _close_docked_panel(self):
        """Collapse the unified docked panel smoothly back to the compact Mini-Player Bar."""
        if hasattr(self, 'docked_panel') and self.docked_panel.isVisible():
            if self.width() >= 340 and self.height() >= 300:
                save_ui_size('floating_player_expanded', self.width(), self.height())
            self.docked_panel.setVisible(False)
        if hasattr(self, 'transcript_window'):
            self.transcript_window.setVisible(False)
        self._docked_active_tab = ''
        for b in (
            getattr(self, 'btn_dock_transcript', None),
            getattr(self, 'btn_dock_playlist', None),
            getattr(self, 'btn_dock_history', None),
            getattr(self, 'btn_transcript', None),
            getattr(self, 'btn_queue', None),
        ):
            if b is not None:
                b.setChecked(False)
        self._transcript_last_open = False
        try:
            TTSSettingsStore(getattr(self, 'config_dir', CONFIG_DIR)).save({'transcript_last_open': 'no'})
        except Exception:
            pass
        self._relayout_window()

    def _toggle_queue_window(self):
        play_haptic_click()
        if hasattr(self, 'docked_panel') and self.docked_panel.isVisible() and self._docked_active_tab in ('playlist', 'history'):
            self._close_docked_panel()
        else:
            self._open_docked_tab('playlist')

    def _play_queue_item(self, index: int):
        self.queue_window.load_from_disk(force=True)
        if 0 <= index < len(self.queue_window.queue_items):
            item = self.queue_window.queue_items[index]
            self.queue_window.current_index = index
            self.queue_window.is_playing_from_queue = True
            self.queue_window.save_to_disk()
            self.queue_window._rebuild_list()
            text = item.get('text', '')
            if text:
                self.user_dismissed_session = ''
                subprocess.Popen(
                    ['bash', os.path.join(SCRIPT_DIR, 'speak.sh'), '--text', text],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )

    def _on_replay_history_text(self, text: str):
        """Item #14: 1-click replay of a Recent History passage (reuses SHA256 audio cache)."""
        if not text or not text.strip():
            return
        self.user_dismissed_session = ''
        subprocess.Popen(
            ['bash', os.path.join(SCRIPT_DIR, 'speak.sh'), '--text', text.strip()],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def _on_save_mp3(self):
        safe_name = ''.join(c if c.isalnum() or c in ' -_' else '_' for c in self.controller.title).strip() or 'speech'
        default_path = os.path.expanduser(f'~/Downloads/{safe_name[:40]}.mp3')
        dest, _ = QFileDialog.getSaveFileName(
            self,
            'Save Spoken Audio as MP3',
            default_path,
            'MP3 Audio (*.mp3)',
        )
        if dest:
            if not dest.lower().endswith('.mp3'):
                dest += '.mp3'
            ok = self.controller.export_mp3(dest)
            if shutil.which('notify-send'):
                if ok:
                    def _notify_saved(saved_path: str):
                        try:
                            res = subprocess.run(
                                [
                                    'notify-send', '--action=open=Open Folder',
                                    '-t', '6000', '-a', 'Speak a Loud',
                                    '-i', 'document-save',
                                    'Audio Saved',
                                    f'Saved MP3 to {os.path.basename(saved_path)}',
                                ],
                                capture_output=True,
                                text=True,
                                timeout=8,
                            )
                            if res.returncode == 0:
                                if (res.stdout or '').strip() == 'open' and shutil.which('xdg-open'):
                                    subprocess.Popen(
                                        ['xdg-open', os.path.dirname(os.path.abspath(saved_path))],
                                        stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL,
                                        start_new_session=True,
                                        env=get_sanitized_env(),
                                    )
                            else:
                                subprocess.Popen(
                                    [
                                        'notify-send', '-t', '4500', '-a', 'Speak a Loud',
                                        '-i', 'document-save',
                                        'Audio Saved',
                                        f'Saved MP3 to {os.path.basename(saved_path)}',
                                    ],
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL,
                                )
                        except Exception:
                            pass
                    threading.Thread(target=_notify_saved, args=(dest,), daemon=True).start()
                else:
                    try:
                        subprocess.Popen(
                            [
                                'notify-send', '-t', '4500', '-a', 'Speak a Loud',
                                '-i', 'dialog-error',
                                'Save MP3 Failed',
                                'No completed audio segments available to export.',
                            ],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                    except OSError:
                        pass

    def _animate_drawer(self, expand: bool):
        if not hasattr(self, '_drawer_anim') or self._drawer_anim is None:
            self._drawer_anim = QVariantAnimation(self)
            self._drawer_anim.setDuration(180)
            self._drawer_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._drawer_anim.valueChanged.connect(self._on_drawer_anim_step)
            self._drawer_anim.finished.connect(self._on_drawer_anim_finished)

        self._drawer_anim.stop()
        start_rect = self.geometry()
        start_x, start_y = start_rect.x(), start_rect.y()
        start_w = max(315, start_rect.width())
        start_h = max(62, start_rect.height())

        if expand:
            self._pre_drawer_pos = QPoint(start_x, start_y)
            self.tools_box.setVisible(True)
            is_comfortable = (getattr(self, 'hud_view_mode', 'compact') == 'comfortable')
            docked_open = hasattr(self, 'docked_panel') and self.docked_panel.isVisible()
            if is_comfortable and not docked_open:
                if self.tools_box.layout():
                    self.tools_box.layout().activate()
                drawer_hint = self.tools_box.sizeHint().width() + 28
                end_w = max(380, min(560, drawer_hint))
            else:
                end_w = start_w if docked_open else 315
        else:
            self.tools_box.setVisible(False)
            docked_open = hasattr(self, 'docked_panel') and self.docked_panel.isVisible()
            end_w = start_w if docked_open else 315

        # Unlock size constraints during interpolation so X11/Muffin never jitters
        self.setMinimumSize(min(start_w, end_w), 0)
        self.setMaximumSize(max(start_w, end_w), 16777215)
        if self.layout():
            self.layout().activate()
        end_h = max(62, self.layout().sizeHint().height() if self.layout() else self.sizeHint().height())

        # Keep the window pinned in place; only gently slide inward if expanding crosses a screen edge,
        # and restore pre-expand position when collapsing.
        end_x, end_y = start_x, start_y
        if not expand and getattr(self, '_pre_drawer_pos', None) is not None:
            pre = self._pre_drawer_pos
            if abs(pre.x() - start_x) <= 260 and abs(pre.y() - start_y) <= 160:
                end_x, end_y = pre.x(), pre.y()
            self._pre_drawer_pos = None
        screen = QApplication.screenAt(QPoint(start_x, start_y)) or QApplication.primaryScreen()
        if screen is not None:
            s_avail = screen.availableGeometry()
            end_x = max(int(s_avail.left()) + 6, min(end_x, int(s_avail.right()) - end_w - 6))
            end_y = max(int(s_avail.top()) + 6, min(end_y, int(s_avail.bottom()) - end_h - 6))

        self._anim_expanding = expand
        self._anim_start_rect = (start_x, start_y, start_w, start_h)
        self._anim_end_rect = (end_x, end_y, end_w, end_h)
        self._drawer_anim.setStartValue(0.0)
        self._drawer_anim.setEndValue(1.0)
        self._drawer_anim.start()

    def _on_drawer_anim_step(self, val):
        try:
            t = float(val)
            sx, sy, sw, sh = getattr(self, '_anim_start_rect', (self.x(), self.y(), self.width(), self.height()))
            ex, ey, ew, eh = getattr(self, '_anim_end_rect', (sx, sy, sw, sh))
            nx = round(sx + (ex - sx) * t)
            ny = round(sy + (ey - sy) * t)
            nw = round(sw + (ew - sw) * t)
            nh = round(sh + (eh - sh) * t)
            self.setGeometry(nx, ny, max(60, nw), max(62, nh))
        except Exception:
            pass

    def _on_drawer_anim_finished(self):
        try:
            self.setMinimumHeight(0)
            self.setMaximumHeight(16777215)
            if not getattr(self, '_anim_expanding', True):
                self.tools_box.setVisible(False)
                self._shrink_to_fit()
            else:
                self._relayout_window()
                self._anchor_y = self.y()
        except Exception:
            pass

    def _toggle_tools_drawer(self):
        play_haptic_click()
        self._last_active_time = time.time()
        self.manually_opened = True
        vis = not self.tools_box.isVisible()
        self.btn_more.setChecked(vis)
        color = '#475569' if getattr(self, '_current_theme', '') == 'light' else '#9CA3AF'
        self.btn_more.setIcon(lucide_icon('more-horizontal', color, 14))
        # Always sync drawer toggle states with true panel visibility so buttons never look falsely checked
        if hasattr(self, 'btn_transcript'):
            self.btn_transcript.setChecked(self._is_transcript_actually_open())
        if hasattr(self, 'btn_queue'):
            q_open = bool(
                hasattr(self, 'docked_panel')
                and self.docked_panel.isVisible()
                and getattr(self, '_docked_active_tab', '') in ('playlist', 'history')
            )
            self.btn_queue.setChecked(q_open)
        self._user_toggled_drawer = True
        self._animate_drawer(vis)
        self.show()
        self._ensure_stays_on_top()

    def _step_speed(self, direction: int):
        cur = self.controller.speed
        idx = 0
        best_diff = 999.0
        for i, s in enumerate(self.SPEED_STEPS):
            if abs(s - cur) < best_diff:
                best_diff = abs(s - cur)
                idx = i
        new_idx = max(0, min(len(self.SPEED_STEPS) - 1, idx + direction))
        next_speed = self.SPEED_STEPS[new_idx]
        self.controller.set_speed(next_speed, source='hud_hotkey')
        self.btn_speed.setText(f"{next_speed:g}x")
        self._refresh_duration_label(speed=self.controller.speed)

    def _on_transcript_closed_by_user(self):
        if hasattr(self, 'btn_transcript'):
            self.btn_transcript.setChecked(False)
        self._transcript_last_open = False
        try:
            TTSSettingsStore(getattr(self, 'config_dir', CONFIG_DIR)).save({'transcript_last_open': 'no'})
        except Exception:
            pass

    def _toggle_transcript(self):
        play_haptic_click()
        if hasattr(self, 'docked_panel') and self.docked_panel.isVisible() and self._docked_active_tab == 'transcript':
            self._close_docked_panel()
        else:
            self._open_docked_tab('transcript')

    def _show_cc_menu(self, pos):
        menu = QMenu(self)
        act_toggle = menu.addAction('Hide Subtitles' if self.subtitles_window.isVisible() else 'Show Subtitles')
        act_edit = menu.addAction(
            '🔒 Lock Subtitles (Click-Through)'
            if getattr(self.subtitles_window, '_edit_mode', False)
            else '📐 Move / Resize Subtitles (Unlock)'
        )
        act_settings = menu.addAction('⚙️ Subtitle Settings…')
        chosen = menu.exec(self.btn_cc.mapToGlobal(pos))
        if chosen == act_toggle:
            self._toggle_subtitles()
        elif chosen == act_edit:
            self.subtitles_window._anchor_pos = self.pos()
            self.subtitles_window.reposition(anchor_pos=self.pos())
            self.subtitles_window.set_edit_mode(not getattr(self.subtitles_window, '_edit_mode', False))
        elif chosen == act_settings:
            self._on_open_settings()

    def _toggle_subtitles(self):
        play_haptic_click()
        vis = not self.subtitles_window.isVisible()
        self._cfg_subtitles_enabled = vis
        # Persist preference so CC stays enabled across sessions!
        try:
            TTSSettingsStore(getattr(self, 'config_dir', CONFIG_DIR)).save({
                'subtitles_enabled': 'yes' if vis else 'no',
            })
        except Exception:
            pass
        if hasattr(self, 'btn_cc'):
            self.btn_cc.setChecked(vis)
        if vis:
            self.subtitles_window.load_settings()
            self.subtitles_window.reposition(anchor_pos=self.pos())
            has_chunks = bool(self.controller.chunks_meta)
            if has_chunks:
                self.subtitles_window.show()
                self.subtitles_window.sync_audio(
                    self.controller.session_id,
                    self.controller.chunks_meta,
                    self.controller.active_segment_index,
                    self.controller.current_time,
                    self.controller.chunk_durations,
                )
            else:
                # Show immediate visual confirmation on the active screen when toggled while idle
                self.subtitles_window._preview_until = time.time() + 3.5
                self.subtitles_window.set_plain_text(
                    'Subtitles enabled — captions will appear here while speaking'
                )
                self.subtitles_window.reposition(anchor_pos=self.pos())
                self.subtitles_window.show()
            self.subtitles_window._ensure_stays_on_top(force=True)
        else:
            self.subtitles_window._edit_mode = False
            if hasattr(self.subtitles_window, 'edit_bar'):
                self.subtitles_window.edit_bar.setVisible(False)
            self.subtitles_window._preview_until = 0.0
            self.subtitles_window.hide()

    def _toggle_view_mode(self):
        play_haptic_click()
        cur = getattr(self, 'hud_view_mode', 'compact').lower()
        nxt = 'comfortable' if cur == 'compact' else 'compact'
        self.hud_view_mode = nxt
        # Auto-open tools drawer when switching to comfortable mode so button names are immediately visible
        if nxt == 'comfortable' and hasattr(self, 'tools_box') and not self.tools_box.isVisible():
            self._user_toggled_drawer = True
            self.tools_box.setVisible(True)
            if hasattr(self, 'btn_more'):
                self.btn_more.setChecked(True)
        try:
            store = TTSSettingsStore(getattr(self, 'config_dir', CONFIG_DIR))
            saved = store.save({'hud_view_mode': nxt})
            self.apply_button_settings(saved)
        except Exception:
            self.apply_button_settings({'hud_view_mode': nxt})

    def _get_session_full_text(self) -> str:
        """Assemble the full spoken text for the active/last session from controller or manifest."""
        chunks = getattr(self.controller, 'chunks_meta', None) or []
        if not chunks:
            manifest_path = os.path.join(WORK_DIR, 'manifest.json')
            if os.path.isfile(manifest_path):
                try:
                    with open(manifest_path, 'r', encoding='utf-8') as f:
                        chunks = json.load(f).get('chunks', []) or []
                except Exception:
                    chunks = []
        parts = [str(c.get('text', '')).strip() for c in chunks if str(c.get('text', '')).strip()]
        return ' '.join(parts).strip()

    def re_speak_with_lang(self, lang: str) -> bool:
        """Immediately re-speak the active session text forced to `lang` ('auto'|'en'|'de'|'ar')."""
        norm = (lang or 'auto').strip().lower()
        if norm not in ('auto', 'en', 'de', 'ar'):
            norm = 'auto'
        full_text = self._get_session_full_text()
        if not full_text:
            return False
        self._session_lang_override = norm
        self.user_dismissed_session = ''
        subprocess.Popen(
            ['bash', os.path.join(SCRIPT_DIR, 'speak.sh'), '--source-lang', norm, '--text', full_text],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=get_sanitized_env(),
        )
        return True

    def contextMenuEvent(self, event):
        play_haptic_click()
        menu = QMenu(self)

        act_settings = menu.addAction("⚙️  TTS Settings Studio…")
        act_settings.triggered.connect(self._on_open_settings)

        act_open_file = menu.addAction("📂  Open File / URL…")
        act_open_file.triggered.connect(self._on_open_file_or_url)

        menu.addSeparator()

        act_cc = menu.addAction("💬  Toggle Subtitles / CC Overlay (C)")
        act_cc.triggered.connect(self._toggle_subtitles)

        sub_edit_lbl = (
            "🔒  Lock Subtitles (Click-Through)"
            if getattr(self.subtitles_window, '_edit_mode', False)
            else "📐  Move / Resize Subtitles (Unlock)"
        )
        act_sub_edit = menu.addAction(sub_edit_lbl)
        act_sub_edit.triggered.connect(
            lambda: self.subtitles_window.set_edit_mode(not getattr(self.subtitles_window, '_edit_mode', False))
        )

        act_trans = menu.addAction("📜  Toggle Transcript Panel (T)")
        act_trans.triggered.connect(self._toggle_transcript)

        act_queue = menu.addAction("📋  Toggle Playlist & History Panel (Q)")
        act_queue.triggered.connect(self._toggle_queue_window)

        cur_vm = getattr(self, 'hud_view_mode', 'compact').lower()
        if cur_vm == 'comfortable':
            act_mode = menu.addAction("🗖  Hide Button Text (Icon-Only Mode) (V)")
        else:
            act_mode = menu.addAction("🗖  Display Name Next to Button Icon (Inside) (V)")
        act_mode.triggered.connect(self._toggle_view_mode)

        menu.addSeparator()

        # Per-session language override submenu (1-click escape hatch)
        lang_menu = menu.addMenu("🌐  Re-speak Language")
        cur_lang = getattr(self, '_session_lang_override', '') or getattr(self.controller, 'active_lang', 'auto')
        for l_key, l_label in (
            ('auto', 'Auto-Detect (Smart)'),
            ('en', 'Force English (EN)'),
            ('de', 'Force German (DE)'),
            ('ar', 'Force Arabic (AR)'),
        ):
            mark = '✓  ' if cur_lang == l_key else '    '
            act_l = lang_menu.addAction(f"{mark}{l_label}")
            act_l.triggered.connect(lambda _, lg=l_key: self.re_speak_with_lang(lg))

        # Non-intrusive HUD workflow submenu
        wf_menu = menu.addMenu("🎯  HUD Workflow Mode")
        cur_wf = getattr(self, 'hud_workflow_mode', 'standard')
        for wf_key, wf_label in (
            ('standard', 'Standard (Solid While Playing)'),
            ('unobtrusive', 'Unobtrusive Ghost (Dim While Playing)'),
            ('edge_peek', 'Auto Edge-Peek (Tuck to Screen Edge)'),
            ('idle_orb', 'Idle Corner Orb (Compact Orb When Idle)'),
        ):
            mark = '✓  ' if cur_wf == wf_key else '    '
            act_wf = wf_menu.addAction(f"{mark}{wf_label}")
            act_wf.triggered.connect(lambda _, m=wf_key: self.set_workflow_mode(m))

        peek_lbl = "📌  Expand from Screen Edge (H)" if getattr(self, '_edge_peeked', False) else "📌  Tuck to Screen Edge (H)"
        act_peek = menu.addAction(peek_lbl)
        act_peek.triggered.connect(self.toggle_edge_peek)

        act_dodge = menu.addAction("↔  Move to Opposite Corner (Shift+D / Middle-Click)")
        act_dodge.triggered.connect(self.dodge_to_opposite_corner)

        menu.addSeparator()

        act_min = menu.addAction("✕  Minimize to Traybar (Esc)")
        act_min.triggered.connect(self._on_close_clicked)

        menu.exec(event.globalPos())

    def _on_slider_hover_preview(self, ratio: float, global_pos: QPoint):
        from PyQt6.QtWidgets import QToolTip
        tot = getattr(self.controller, 'total_duration', 0.0) or 0.0
        target_sec = ratio * tot
        chunks = getattr(self.controller, 'chunks_meta', []) or []
        durations = getattr(self.controller, 'chunk_durations', []) or []
        statuses = getattr(self.controller, 'chunk_statuses', []) or []

        snippet = ''
        lang = ''
        target_idx = 0
        if chunks:
            if tot > 0:
                accum = 0.0
                for idx, c in enumerate(chunks):
                    dur = durations[idx] if idx < len(durations) else float(c.get('est_duration', 2.0))
                    pause = self.controller._segment_pause(idx) if hasattr(self.controller, '_segment_pause') else 0.0
                    slot = dur + pause
                    if accum + slot >= target_sec or idx == len(chunks) - 1:
                        snippet = str(c.get('text', '')).strip()
                        lang = str(c.get('lang', 'en')).upper()
                        target_idx = idx
                        break
                    accum += slot
            else:
                idx = min(len(chunks) - 1, max(0, int(ratio * len(chunks))))
                snippet = str(chunks[idx].get('text', '')).strip()
                lang = str(chunks[idx].get('lang', 'en')).upper()
                target_idx = idx

        st_label = ''
        if 0 <= target_idx < len(statuses):
            st_val = statuses[target_idx]
            st_map = {
                'completed': '✓ Ready',
                'processing': '⟳ Downloading…',
                'pending': '○ Queued (click to prioritize)',
                'failed': '✕ Failed',
            }
            st_label = f" · {st_map.get(st_val, st_val)}"

        comp_cnt = sum(1 for s in statuses if s == 'completed')
        buf_summary = f"  [Buffered {comp_cnt}/{len(statuses)}]" if statuses and comp_cnt < len(statuses) else ''

        spd_now = getattr(self.controller, 'speed', 1.0) or 1.0
        dur_disp = format_duration_with_speed(tot, spd_now)
        if snippet:
            if len(snippet) > 85:
                snippet = snippet[:82].rstrip() + '…'
            time_str = f"{format_time(target_sec)} / {dur_disp}"
            tip = f"⏱ {time_str} (#{target_idx + 1}{st_label}){buf_summary}\n[{lang}] {snippet}"
        else:
            tip = f"⏱ {format_time(target_sec)} / {dur_disp}{buf_summary}"

        QToolTip.showText(global_pos, tip, self.slider)

    def _on_ocr_clicked(self):
        subprocess.Popen(
            ['bash', os.path.join(SCRIPT_DIR, 'speak.sh'), '--ocr'],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=get_sanitized_env(),
        )

    def _on_open_settings(self):
        if subprocess.run(['pgrep', '-f', 'tts-settings'], capture_output=True).returncode == 0:
            return
        log_path = os.path.join(RUNTIME_DIR, 'settings.log')
        try:
            with open(log_path, 'a', encoding='utf-8') as log_f:
                subprocess.Popen(
                    [os.path.join(SCRIPT_DIR, 'tts-settings')],
                    stdout=subprocess.DEVNULL,
                    stderr=log_f,
                    env=get_sanitized_env(),
                )
        except OSError:
            subprocess.Popen(
                [os.path.join(SCRIPT_DIR, 'tts-settings')],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=get_sanitized_env(),
            )

    def keyPressEvent(self, event):
        key = event.key()
        key_txt = event.text().upper().strip()
        mods = event.modifiers()
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)

        # Profile Switcher shortcut (Shift+P)
        if key == Qt.Key.Key_P and shift:
            self.cycle_hud_profile()
            event.accept()
            return

        hk = getattr(self, '_custom_hotkeys', {}) or {}
        hk_t = hk.get('transcript', 'T').upper()
        hk_c = hk.get('subtitles', 'C').upper()
        hk_m = hk.get('more', 'M').upper()
        hk_q = hk.get('queue', 'Q').upper()
        hk_o = hk.get('ocr', 'O').upper()
        hk_s = hk.get('stop', 'S').upper()

        if key in (Qt.Key.Key_Space, Qt.Key.Key_K):
            self._on_hero_clicked()
            event.accept()
            return
        if key in (Qt.Key.Key_Left, Qt.Key.Key_J):
            if hasattr(self, 'btn_back') and self.btn_back.isHidden():
                pass
            else:
                back_sec = getattr(self, 'jump_backward_sec', 25.0)
                self.controller.jump_backward(back_sec * 2 if shift else back_sec)
                event.accept()
                return
        if key in (Qt.Key.Key_Right, Qt.Key.Key_L):
            if hasattr(self, 'btn_fwd') and self.btn_fwd.isHidden():
                pass
            else:
                fwd_sec = getattr(self, 'jump_forward_sec', 5.0)
                self.controller.jump_forward(fwd_sec * 2 if shift else fwd_sec)
                event.accept()
                return
        if key in (Qt.Key.Key_BracketLeft, Qt.Key.Key_Minus):
            if hasattr(self, 'btn_speed') and self.btn_speed.isHidden():
                pass
            else:
                self._step_speed(-1)
                event.accept()
                return
        if key in (Qt.Key.Key_BracketRight, Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            if hasattr(self, 'btn_speed') and self.btn_speed.isHidden():
                pass
            else:
                self._step_speed(1)
                event.accept()
                return
        if key == Qt.Key.Key_T or (key_txt and key_txt == hk_t):
            if hasattr(self, 'btn_transcript') and not self.btn_transcript.isHidden():
                self._toggle_transcript()
                event.accept()
                return
        if key == Qt.Key.Key_C or (key_txt and key_txt == hk_c):
            if hasattr(self, 'btn_cc') and not self.btn_cc.isHidden():
                self._toggle_subtitles()
                event.accept()
                return
        if key == Qt.Key.Key_V:
            self._toggle_view_mode()
            event.accept()
            return
        if key == Qt.Key.Key_H:
            self.toggle_edge_peek()
            event.accept()
            return
        if key == Qt.Key.Key_D and shift:
            self.dodge_to_opposite_corner()
            event.accept()
            return
        if key == Qt.Key.Key_M or (key_txt and key_txt == hk_m):
            if hasattr(self, 'btn_more') and not self.btn_more.isHidden():
                self._toggle_tools_drawer()
                event.accept()
                return
        if key == Qt.Key.Key_Q or (key_txt and key_txt == hk_q):
            if hasattr(self, 'btn_queue') and not self.btn_queue.isHidden():
                self._toggle_queue_window()
                event.accept()
                return
        if key == Qt.Key.Key_O or (key_txt and key_txt == hk_o):
            if hasattr(self, 'btn_ocr') and not self.btn_ocr.isHidden():
                self._on_ocr_clicked()
                event.accept()
                return
        if key == Qt.Key.Key_S or (key_txt and key_txt == hk_s):
            if hasattr(self, 'btn_stop') and not self.btn_stop.isHidden():
                self._on_stop_clicked()
                event.accept()
                return
        if key == Qt.Key.Key_Home:
            self._on_start_clicked()
            event.accept()
            return
        if key == Qt.Key.Key_End:
            self._on_end_clicked()
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self._on_close_clicked()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        self._last_active_time = time.time()
        if event.button() == Qt.MouseButton.MiddleButton:
            self.dodge_to_opposite_corner()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            if getattr(self, '_edge_peeked', False):
                self._set_edge_peeked(False, manual=True)
                event.accept()
                return
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            # 8-edge native frameless resizing when unified docked panel is open
            if hasattr(self, 'docked_panel') and self.docked_panel.isVisible():
                edges = detect_resize_edges(self, event.pos(), margin=8)
                if edges != Qt.Edge(0):
                    wh = self.windowHandle()
                    if wh is not None and wh.startSystemResize(edges):
                        event.accept()
                        return
                    self._resizing_edges = edges
                    self._resize_start_geo = self.geometry()
                    self._resize_start_global = event.globalPosition().toPoint()
                    event.accept()
                    return
            child = self.childAt(event.pos())
            if isinstance(child, (QPushButton, QSlider)):
                super().mousePressEvent(event)
                return
            self._dragging = True
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
            event.accept()

    def mouseMoveEvent(self, event):
        if self._resizing_edges:
            delta = event.globalPosition().toPoint() - self._resize_start_global
            geo = QRect(self._resize_start_geo)
            if self._resizing_edges & Qt.Edge.RightEdge:
                geo.setWidth(max(340, min(1200, geo.width() + delta.x())))
            elif self._resizing_edges & Qt.Edge.LeftEdge:
                new_w = max(340, min(1200, geo.width() - delta.x()))
                geo.setLeft(geo.right() - new_w)
            if self._resizing_edges & Qt.Edge.BottomEdge:
                geo.setHeight(max(300, min(920, geo.height() + delta.y())))
            elif self._resizing_edges & Qt.Edge.TopEdge:
                new_h = max(300, min(920, geo.height() - delta.y()))
                geo.setTop(geo.bottom() - new_h)
            self.setGeometry(geo)
            event.accept()
            return
        if self._dragging:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        if hasattr(self, 'docked_panel') and self.docked_panel.isVisible():
            edges = detect_resize_edges(self, event.pos(), margin=8)
            self.setCursor(QCursor(cursor_for_edges(edges)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'docked_panel') and self.docked_panel.isVisible():
            if self.width() >= 340 and self.height() >= 300:
                save_ui_size('floating_player_expanded', self.width(), self.height())

    def mouseReleaseEvent(self, event):
        if self._resizing_edges:
            self._resizing_edges = Qt.Edge(0)
            self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
            if self.width() >= 340 and self.height() >= 300:
                save_ui_size('floating_player_expanded', self.width(), self.height())
            event.accept()
            return
        if self._dragging:
            self._dragging = False
            self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
            # Magnetic screen-edge snapping (16px threshold) for crisp border docking
            screen = QApplication.screenAt(self.pos()) or QApplication.primaryScreen()
            if screen is not None:
                s_avail = screen.availableGeometry()
                nx, ny = self.x(), self.y()
                snap = 16
                if abs(nx - s_avail.left()) <= snap:
                    nx = int(s_avail.left()) + 4
                elif abs((nx + self.width()) - s_avail.right()) <= snap:
                    nx = int(s_avail.right()) - self.width() - 4
                if abs(ny - s_avail.top()) <= snap:
                    ny = int(s_avail.top()) + 4
                elif abs((ny + self.height()) - s_avail.bottom()) <= snap:
                    ny = int(s_avail.bottom()) - self.height() - 4
                if nx != self.x() or ny != self.y():
                    self.move(nx, ny)
            self._anchor_y = self.y()
            self._pre_drawer_pos = None
            save_ui_position('floating_player', self.x(), self.y())
            event.accept()
