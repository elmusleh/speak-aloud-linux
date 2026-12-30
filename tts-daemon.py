#!/usr/bin/env python3
"""
TTS Tray & Floating HUD Daemon — cross-desktop tray icon, floating on-screen
player popup (FloatingPlayerUI), chunked progress monitor (ChunkedProgressUI),
playback queue manager (QueueManagerUI), media keys, and structured logging.

Auto-started on login via ~/.config/autostart/tts-daemon.desktop or by speak.sh.
Single-instance enforced via /tmp/tts-daemon.lock.
"""

import fcntl
import json
import logging
import logging.handlers
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time

from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot
from PyQt6.QtDBus import QDBusMessage

# Optional media-key support
try:
    from pynput import keyboard
    PYNPUT_AVAILABLE = True
except ImportError:
    PYNPUT_AVAILABLE = False

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from tts_text_processor import (
    CONFIG_DIR,
    TTSSettingsStore,
    ensure_runtime_symlinks,
    get_effective_theme,
    get_hud_socket_path,
    get_mpv_socket_path,
    get_pid_path,
    get_queue_mode_path,
    get_runtime_dir,
    get_sanitized_env,
    get_status_path,
    invalidate_theme_cache,
    prune_audio_cache,
    prune_runtime_dir,
    read_bool_config,
    read_float_config,
    record_playback_activity,
)
from tts_synth_worker import start_synth_server_thread
from tts_ducking import AudioDucker
from tts_mpris import MPRISServer
from desktop_identity import set_process_name

ensure_runtime_symlinks()
RUNTIME_DIR = get_runtime_dir()
STATUS_FILE = get_status_path()
PID_FILE = get_pid_path()
QUEUE_MODE_FILE = get_queue_mode_path()
LOCK_FILE = os.path.join(RUNTIME_DIR, 'daemon.lock')
MPV_SOCKET = get_mpv_socket_path()
HUD_SOCKET = get_hud_socket_path()
LOG_DIR = os.path.join(
    os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share'),
    'speak-aloud',
)
LOG_FILE = os.path.join(LOG_DIR, 'daemon.log')

_STATE_LABELS = {
    'IDLE':       'Ready',
    'GENERATING': 'Generating…',
    'RETRYING':   'Retrying…',
    'PLAYING':    'Playing',
    'PAUSED':     'Paused',
    'ERROR':      'Error',
}

_TRAY_SPEED_PRESETS = (0.75, 1.0, 1.25, 1.5, 1.75, 2.0)

_WORKFLOW_MODES = (
    ('standard', 'Standard'),
    ('unobtrusive', 'Ghost'),
    ('edge_peek', 'Edge-Peek'),
    ('idle_orb', 'Idle Orb'),
)


def _format_speed_label(speed: float) -> str:
    """Format a playback speed cleanly (e.g., 1.0x, 1.25x, 1.75x, 2.0x)."""
    try:
        val = float(speed)
    except (TypeError, ValueError):
        val = 1.0
    if abs(val - round(val)) < 0.01:
        return f'{val:.1f}x'
    return f'{val:.2f}'.rstrip('0').rstrip('.') + 'x'


def _format_sec_label(seconds: float) -> str:
    """Format jump seconds cleanly (e.g., 25, 5, 2.5)."""
    try:
        val = float(seconds)
    except (TypeError, ValueError):
        val = 10.0
    if abs(val - round(val)) < 0.01:
        return str(int(round(val)))
    return f'{val:g}'


def _format_timecode(seconds: float) -> str:
    """Format elapsed/total seconds as M:SS or H:MM:SS."""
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


def _short_voice_name(voice_id: str) -> str:
    """Turn an edge-tts / Piper voice identifier into a friendly short name."""
    raw = (voice_id or '').strip()
    if not raw:
        return 'Auto'
    if '/' in raw or raw.lower().endswith('.onnx'):
        base = os.path.basename(raw)
        if base.lower().endswith('.onnx'):
            base = base[:-5]
        parts = [p for p in base.split('-') if p]
        if len(parts) >= 2:
            return parts[1].capitalize()
        return parts[0].capitalize() if parts else 'Piper'
    if '-' in raw:
        tail = raw.split('-')[-1]
        for suffix in ('MultilingualNeural', 'Neural', 'Multilingual'):
            if tail.endswith(suffix) and len(tail) > len(suffix):
                tail = tail[:-len(suffix)]
                break
        if tail:
            return tail
    return raw[:18]


def sd_notify(state: str) -> bool:
    """Send a status notification or watchdog ping to systemd via NOTIFY_SOCKET."""
    sock_addr = os.environ.get('NOTIFY_SOCKET')
    if not sock_addr:
        return False
    if sock_addr.startswith('@'):
        sock_addr = '\0' + sock_addr[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.sendto(state.encode('utf-8'), sock_addr)
        return True
    except Exception:
        return False


def _apply_log_level(level_name: str) -> str:
    """Dynamically set log level ('DEBUG' or 'INFO') across all Speak a Loud component loggers."""
    norm = str(level_name or 'DEBUG').strip().upper()
    if norm not in ('DEBUG', 'INFO'):
        norm = 'DEBUG'
    lvl = getattr(logging, norm, logging.DEBUG)
    for comp_name in ('tts-daemon', 'tts-hud', 'tts-libmpv', 'tts-synth', 'tts-mpris'):
        logging.getLogger(comp_name).setLevel(lvl)
    return norm


def _setup_logging():
    os.makedirs(LOG_DIR, mode=0o700, exist_ok=True)
    fmt = logging.Formatter(
        '%(asctime)s.%(msecs)03d [%(levelname)s] [%(name)s pid=%(process)d] %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S',
    )
    logger = logging.getLogger('tts-daemon')
    logger.setLevel(logging.DEBUG)
    if not logger.handlers:
        fh = logging.handlers.RotatingFileHandler(
            LOG_FILE, maxBytes=2_097_152, backupCount=3, encoding='utf-8'
        )
        fh.setFormatter(fmt)
        try:
            os.chmod(LOG_FILE, 0o600)
        except OSError:
            pass
        ch = logging.StreamHandler(sys.stderr)
        ch.setFormatter(logging.Formatter('%(levelname)s [%(name)s]: %(message)s'))
        logger.addHandler(fh)
        logger.addHandler(ch)

        # Route companion component loggers into the same rotating daemon.log
        for comp_name in ('tts-hud', 'tts-libmpv', 'tts-synth', 'tts-mpris'):
            comp_log = logging.getLogger(comp_name)
            comp_log.setLevel(logging.DEBUG)
            comp_log.propagate = False
            if not comp_log.handlers:
                comp_log.addHandler(fh)
                comp_log.addHandler(ch)

        # Capture any uncaught main-thread or background-thread crash into daemon.log
        _orig_excepthook = sys.excepthook

        def _log_uncaught(exc_type, exc_value, exc_tb):
            if issubclass(exc_type, KeyboardInterrupt):
                _orig_excepthook(exc_type, exc_value, exc_tb)
                return
            logger.critical('Uncaught exception in main thread', exc_info=(exc_type, exc_value, exc_tb))
            _orig_excepthook(exc_type, exc_value, exc_tb)

        sys.excepthook = _log_uncaught

        if hasattr(threading, 'excepthook'):
            _orig_thread_hook = threading.excepthook

            def _log_thread_uncaught(args):
                logger.critical(
                    'Uncaught exception in thread %s',
                    getattr(args.thread, 'name', 'unknown'),
                    exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
                )
                _orig_thread_hook(args)

            threading.excepthook = _log_thread_uncaught
    return logger


def _acquire_lock(log):
    try:
        fd = open(LOCK_FILE, 'w')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fd.write(str(os.getpid()))
        fd.flush()
        return fd
    except (IOError, OSError):
        log.error('Already running — exiting')
        sys.exit(0)


class NativeX11MediaKeyListener:
    """Fallback global media key listener using libX11 when pynput is not installed."""

    def __init__(self, callback):
        self.callback = callback
        self._running = False
        self._thread = None
        self._c_handler = None

    def start(self):
        if self._thread and not self._running and self._thread.is_alive():
            self._thread.join(timeout=0.2)
        if self._thread and self._thread.is_alive():
            return
        import ctypes
        try:
            x11 = ctypes.cdll.LoadLibrary('libX11.so.6')
        except OSError:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, args=(x11,), daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False

    def _loop(self, x11):
        import ctypes
        try:
            x11.XInitThreads()
        except Exception:
            pass

        # Explicitly declare 64-bit function prototypes to prevent pointer truncation / segfaults
        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x11.XDefaultScreen.restype = ctypes.c_int
        x11.XDefaultScreen.argtypes = [ctypes.c_void_p]
        x11.XRootWindow.restype = ctypes.c_ulong
        x11.XRootWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        x11.XKeysymToKeycode.restype = ctypes.c_ubyte
        x11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x11.XGrabKey.restype = ctypes.c_int
        x11.XGrabKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        x11.XFlush.restype = ctypes.c_int
        x11.XFlush.argtypes = [ctypes.c_void_p]
        x11.XPending.restype = ctypes.c_int
        x11.XPending.argtypes = [ctypes.c_void_p]
        x11.XNextEvent.restype = ctypes.c_int
        x11.XNextEvent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        x11.XCloseDisplay.restype = ctypes.c_int
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]

        disp = x11.XOpenDisplay(None)
        if not disp:
            return

        # Suppress X errors (e.g. BadAccess) if another process grabbed the key
        err_func_type = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
        self._c_handler = err_func_type(lambda dpy, err: 0)
        try:
            x11.XSetErrorHandler(self._c_handler)
        except Exception:
            pass

        try:
            screen = x11.XDefaultScreen(disp)
            root = x11.XRootWindow(disp, screen)
        except Exception:
            try:
                x11.XCloseDisplay(disp)
            except Exception:
                pass
            return

        keysyms = {
            0x1008FF14: 'play_pause',  # XF86AudioPlay
            0x1008FF31: 'play_pause',  # XF86AudioPause
            0x1008FF15: 'stop',        # XF86AudioStop
            0x1008FF17: 'next',        # XF86AudioNext
            0x1008FF16: 'prev',        # XF86AudioPrev
        }
        mod_masks = [0, 2, 16, 18]

        for ksym in keysyms:
            try:
                code = x11.XKeysymToKeycode(disp, ctypes.c_ulong(ksym))
                if code:
                    for mod in mod_masks:
                        x11.XGrabKey(disp, ctypes.c_int(code), ctypes.c_uint(mod), root, True, 1, 1)
            except Exception:
                pass

        try:
            x11.XFlush(disp)
        except Exception:
            pass

        event = (ctypes.c_char * 192)()
        while self._running:
            try:
                if x11.XPending(disp) > 0:
                    x11.XNextEvent(disp, event)
                    type_val = ctypes.c_int.from_buffer_copy(event[:4]).value
                    if type_val == 2:  # KeyPress
                        kc = (
                            ctypes.c_uint.from_buffer_copy(event[84:88]).value
                            if sys.maxsize > 2**32
                            else ctypes.c_uint.from_buffer_copy(event[52:56]).value
                        )
                        for ksym, action in keysyms.items():
                            if x11.XKeysymToKeycode(disp, ctypes.c_ulong(ksym)) == kc:
                                try:
                                    self.callback(action)
                                except Exception:
                                    pass
                                break
                else:
                    time.sleep(0.08)
            except Exception:
                break

        try:
            x11.XCloseDisplay(disp)
        except Exception:
            pass


class ThemeWatcher(QObject):
    """Watches FreeDesktop Settings portal signals for instant theme changes."""

    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    @pyqtSlot(QDBusMessage)
    def on_setting_changed(self, msg: QDBusMessage):
        try:
            from tts_text_processor import invalidate_theme_cache
            invalidate_theme_cache()
            args = msg.arguments()
            ns = str(args[0]).lower() if len(args) > 0 else ''
            key = str(args[1]).lower() if len(args) > 1 else ''
            if 'interface' in ns or key in ('color-scheme', 'gtk-theme'):
                self.callback()
        except Exception:
            self.callback()


class NetworkWatcher(QObject):
    """Watches NetworkManager D-Bus StateChanged signals and pre-warms Piper models on offline transition."""

    def __init__(self, log):
        super().__init__()
        self.log = log

    @pyqtSlot(QDBusMessage)
    def on_state_changed(self, msg: QDBusMessage):
        try:
            args = msg.arguments()
            if not args:
                return
            state = int(args[0])
            state_file = os.path.join(RUNTIME_DIR, 'network_state')
            if state >= 70:
                with open(state_file, 'w', encoding='utf-8') as f:
                    f.write('online\n')
                self.log.info('Network connectivity: online (NM state %d)', state)
            elif state <= 40:
                with open(state_file, 'w', encoding='utf-8') as f:
                    f.write('offline\n')
                self.log.warning('Network connectivity: offline (NM state %d). Pre-warming Piper neural models in background...', state)
                threading.Thread(target=self._prewarm_piper_bg, name='PiperPrewarm', daemon=True).start()
        except Exception as e:
            self.log.debug('Network state check error: %s', e)

    def _prewarm_piper_bg(self):
        try:
            from tts_synth_worker import prewarm_piper_models
            warmed = prewarm_piper_models()
            self.log.info('Pre-warmed Piper models: %s', warmed)
        except Exception as e:
            self.log.debug('Background Piper prewarm error: %s', e)


class MediaKeyBridge(QObject):
    """Thread-safe signal bridge routing background media-key events to the Qt main thread."""
    keyAction = pyqtSignal(str)


# ── PyQt6 Tray + Floating HUD Implementation ──────────────────────────────────

def _make_tray_qicon(state: str):
    """Render a crisp dark-slate rounded speaker-wave badge recognizable at 16–22px on any panel."""
    from PyQt6.QtCore import QPointF, QRectF, Qt
    from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF

    px = QPixmap(64, 64)
    px.fill(QColor(0, 0, 0, 0))
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    # Dark-slate rounded badge with subtle state-tinted hairline border for light & dark panels
    border_colors = {
        'PLAYING':    QColor(52, 211, 153, 185),   # Emerald
        'PAUSED':     QColor(56, 189, 248, 185),   # Sky-blue
        'GENERATING': QColor(251, 191, 36, 190),   # Amber
        'RETRYING':   QColor(251, 191, 36, 190),   # Amber
        'ERROR':      QColor(248, 113, 113, 210),  # Red
    }
    border_col = border_colors.get(state, QColor(148, 163, 184, 135))
    p.setBrush(QColor(30, 41, 59))  # Dark slate (#1E293B)
    p.setPen(QPen(border_col, 2.2))
    p.drawRoundedRect(QRectF(3.0, 3.0, 58.0, 58.0), 14.0, 14.0)

    # Recognizable crisp white speaker cone on left side
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255))
    p.drawRoundedRect(QRectF(11.0, 24.0, 9.0, 16.0), 2.5, 2.5)
    cone = QPolygonF([
        QPointF(18.5, 24.0),
        QPointF(32.0, 13.5),
        QPointF(32.0, 50.5),
        QPointF(18.5, 40.0),
    ])
    p.drawPolygon(cone)

    # State-specific right-side glyph
    if state == 'PLAYING':
        pen = QPen(QColor(52, 211, 153), 5.2)  # Emerald sound-wave arcs
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(pen)
        p.drawArc(QRectF(27.0, 21.5, 16.0, 21.0), -48 * 16, 96 * 16)
        p.drawArc(QRectF(25.0, 13.0, 27.5, 38.0), -50 * 16, 100 * 16)
    elif state == 'PAUSED':
        p.setBrush(QColor(56, 189, 248))  # Sky-blue pause bars
        p.drawRoundedRect(QRectF(37.5, 19.5, 6.5, 25.0), 2.5, 2.5)
        p.drawRoundedRect(QRectF(47.5, 19.5, 6.5, 25.0), 2.5, 2.5)
    elif state in ('GENERATING', 'RETRYING'):
        # Amber pulse dot + outer pulse arc
        p.setBrush(QColor(251, 191, 36))
        p.drawEllipse(QRectF(37.5, 26.5, 11.0, 11.0))
        pen = QPen(QColor(251, 191, 36, 220), 4.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(pen)
        p.drawArc(QRectF(31.0, 15.5, 23.0, 33.0), -52 * 16, 104 * 16)
    elif state == 'ERROR':
        # Bold red exclamation mark
        p.setBrush(QColor(248, 113, 113))
        p.drawRoundedRect(QRectF(42.0, 16.0, 7.0, 20.0), 3.0, 3.0)
        p.drawEllipse(QRectF(42.0, 40.5, 7.0, 7.0))
    else:
        # IDLE: crisp neutral white sound-wave arcs
        p.setBrush(Qt.BrushStyle.NoBrush)
        inner_pen = QPen(QColor(255, 255, 255, 220), 4.6)
        inner_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(inner_pen)
        p.drawArc(QRectF(27.0, 22.0, 16.0, 20.0), -46 * 16, 92 * 16)
        outer_pen = QPen(QColor(255, 255, 255, 140), 4.6)
        outer_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(outer_pen)
        p.drawArc(QRectF(25.0, 14.0, 26.0, 36.0), -48 * 16, 96 * 16)

    p.end()
    return QIcon(px)


class HUDCommandServer(QObject):
    """
    Lightweight 0600 UNIX domain socket listener (`$RUNTIME_DIR/hud.sock`) that lets
    global desktop shortcuts (`Super+H`, `Super+Shift+D`, `speak.sh --hud <action>`)
    control the floating HUD without focusing it or interrupting audio playback.
    """
    commandReceived = pyqtSignal(str)

    def __init__(self, socket_path: str = HUD_SOCKET, log=None):
        super().__init__()
        self.socket_path = socket_path
        self.log = log
        self._stop_evt = threading.Event()
        self._sock = None
        self._thread = None

    def start(self):
        parent = os.path.dirname(os.path.abspath(self.socket_path))
        os.makedirs(parent, mode=0o700, exist_ok=True)
        if os.path.exists(self.socket_path):
            try:
                os.unlink(self.socket_path)
            except OSError:
                pass
        try:
            self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self._sock.bind(self.socket_path)
            os.chmod(self.socket_path, 0o600)
            self._sock.listen(8)
            self._sock.settimeout(0.5)
        except Exception as exc:
            if self.log:
                self.log.warning('Failed to bind HUD command socket %s: %s', self.socket_path, exc)
            self._sock = None
            return
        self._thread = threading.Thread(target=self._loop, name='HUDCommandServer', daemon=True)
        self._thread.start()

    def _loop(self):
        while not self._stop_evt.is_set() and self._sock is not None:
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                conn.settimeout(1.0)
                raw = conn.recv(1024).decode('utf-8', errors='ignore').strip()
                action = ''
                if raw.startswith('{'):
                    try:
                        action = str(json.loads(raw).get('action', '')).strip()
                    except Exception:
                        action = ''
                else:
                    action = raw.splitlines()[0].strip() if raw else ''
                if action:
                    self.commandReceived.emit(action)
                    conn.sendall((json.dumps({'ok': True, 'action': action}) + '\n').encode('utf-8'))
                else:
                    conn.sendall((json.dumps({'ok': False, 'error': 'empty_action'}) + '\n').encode('utf-8'))
            except Exception:
                pass
            finally:
                try:
                    conn.close()
                except Exception:
                    pass

    def stop(self):
        self._stop_evt.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None
        if os.path.exists(self.socket_path):
            try:
                os.unlink(self.socket_path)
            except OSError:
                pass


def send_hud_command(action: str, socket_path: str = HUD_SOCKET, timeout: float = 1.5) -> bool:
    """Send an action command to the running daemon's HUD UNIX socket."""
    if not action or not os.path.exists(socket_path):
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(socket_path)
            s.sendall((json.dumps({'action': action.strip()}) + '\n').encode('utf-8'))
            resp = s.recv(1024).decode('utf-8', errors='ignore').strip()
            if resp:
                return bool(json.loads(resp.splitlines()[0]).get('ok'))
    except Exception:
        pass
    return False


class QtTTSDaemon:
    def __init__(self):
        from PyQt6.QtCore import QTimer
        from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon
        from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow, save_ui_position

        self.log = _setup_logging()
        self._lock_fd = _acquire_lock(self.log)
        self._code_mtimes = self._snapshot_code_mtimes()
        self.log.info(
            'QtTTSDaemon started (PID=%d, runtime=%s, config=%s)',
            os.getpid(), RUNTIME_DIR, CONFIG_DIR,
        )
        try:
            _st_boot = TTSSettingsStore(config_dir=CONFIG_DIR).load()
            _applied_lvl = _apply_log_level(_st_boot.get('log_level', 'DEBUG'))
            self.log.info(
                'Startup config snapshot: global_speed=%s speed_lock=%s speed_en=%s speed_de=%s speed_ar=%s en_engine=%s log_level=%s rates=(en=%s,de=%s,ar=%s)',
                _st_boot.get('global_speed'), _st_boot.get('speed_lock'),
                _st_boot.get('speed_en'), _st_boot.get('speed_de'), _st_boot.get('speed_ar'),
                _st_boot.get('en_engine'), _applied_lvl,
                _st_boot.get('rate_en'), _st_boot.get('rate_de'), _st_boot.get('rate_ar'),
            )
        except Exception as exc:
            self.log.warning('Startup config snapshot failed: %s', exc)

        # Show a clear, recognisable name in process lists instead of "python3".
        set_process_name('tts-daemon')

        # Clean up any leftover interrupt flag or dead runtime sockets from abrupt exits
        self._cleanup_stale_runtime_artifacts()

        # Start persistent async edge_tts synthesis worker thread on synth.sock
        self.synth_thread = start_synth_server_thread()
        self.log.info('AsyncSynthServer started on UNIX socket')

        self.app = QApplication(sys.argv)
        self.app.setQuitOnLastWindowClosed(False)
        self.app.setApplicationName('Speak a Loud')
        self.app.setApplicationDisplayName('Speak a Loud')
        self.app.setDesktopFileName('speak-aloud')
        # Give Qt windows the Speak a Loud icon (taskbar / window lists).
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
                        self.log.warning(
                            'Speak a Loud icon not found (theme/svg/png); '
                            'taskbar will show generic icon'
                        )
            if not icon.isNull():
                self.app.setWindowIcon(icon)
        except Exception:
            pass

        self._state = 'IDLE'
        self._listener = None
        self._save_ui_position = save_ui_position
        self._syncing_menu = False
        self._last_tooltip = ''
        self._tray_theme = None
        self._voice_cache_time = 0.0
        self._voice_cache = {}

        self._icons = {
            'IDLE':       _make_tray_qicon('IDLE'),
            'GENERATING': _make_tray_qicon('GENERATING'),
            'RETRYING':   _make_tray_qicon('RETRYING'),
            'PLAYING':    _make_tray_qicon('PLAYING'),
            'PAUSED':     _make_tray_qicon('PAUSED'),
            'ERROR':      _make_tray_qicon('ERROR'),
        }

        self.controller = MPVTimelineController()
        self._libmpv_engine = None
        self._libmpv_ipc_server = None
        self._libmpv_bridge = None
        try:
            from PyQt6.QtCore import QObject as _QObject, Qt as _Qt, pyqtSignal as _pyqtSignal
            from tts_libmpv import LibMPVEngine, LibMPVIPCServer, is_libmpv_available
            from tts_text_processor import get_inprocess_engine_marker_path, get_mpv_socket_path
            if is_libmpv_available():
                class _LibMPVEventBridge(_QObject):
                    changed = _pyqtSignal(str)
                self._libmpv_bridge = _LibMPVEventBridge(self.app)
                self._libmpv_bridge.changed.connect(lambda _p: self._tick(), _Qt.ConnectionType.QueuedConnection)
                self._libmpv_engine = LibMPVEngine(
                    on_property_change=self._libmpv_bridge.changed.emit
                )
                self._libmpv_ipc_server = LibMPVIPCServer(
                    self._libmpv_engine,
                    socket_path=get_mpv_socket_path(),
                    marker_path=get_inprocess_engine_marker_path(),
                )
                self._libmpv_ipc_server.start()
                self.controller.set_inprocess_engine(self._libmpv_engine)
                self.log.info('In-process libmpv2 engine active (single-process mode, event-driven HUD sync)')
        except Exception as exc:
            self.log.warning('In-process libmpv2 unavailable, falling back to external mpv: %s', exc)
            self._libmpv_engine = None
            self._libmpv_ipc_server = None
            self._libmpv_bridge = None
        self.queue_window = QueueManagerWindow()
        self.player_window = FloatingPlayerWindow(self.controller, self.queue_window)

        # Smart PipeWire / PulseAudio background audio ducking & MPRIS2 D-Bus service
        self.ducker = AudioDucker()
        self.mpris = MPRISServer(self)

        # Global desktop shortcut IPC listener ($RUNTIME_DIR/hud.sock)
        self.hud_cmd_server = HUDCommandServer(socket_path=HUD_SOCKET, log=self.log)
        self.hud_cmd_server.commandReceived.connect(self._on_hud_command)
        self.hud_cmd_server.start()

        self._build_tray(QSystemTrayIcon, QMenu)

        # Poll status & mpv IPC every 150ms for smooth timeline scrubber updates
        self._last_watchdog_time = 0.0
        self._last_scroll_idx = -1
        self.timer = QTimer()
        self.timer.timeout.connect(self._tick)
        self.timer.start(150)
        sd_notify('READY=1\nSTATUS=QtTTSDaemon active')

        # Handle SIGINT / SIGTERM gracefully
        signal.signal(signal.SIGINT, lambda *_: self._on_quit())
        signal.signal(signal.SIGTERM, lambda *_: self._on_quit())

        # Real-time desktop theme change listener (org.freedesktop.portal.Settings)
        try:
            from PyQt6.QtDBus import QDBusConnection
            self._theme_watcher = ThemeWatcher(self._on_theme_changed)
            ok = QDBusConnection.sessionBus().connect(
                'org.freedesktop.portal.Desktop',
                '/org/freedesktop/portal/desktop',
                'org.freedesktop.portal.Settings',
                'SettingChanged',
                self._theme_watcher.on_setting_changed,
            )
            if ok:
                self.log.debug('Connected to portal SettingChanged D-Bus signal')
        except Exception as e:
            self.log.debug('Portal D-Bus theme listener unavailable: %s', e)

        # NetworkManager D-Bus StateChanged listener & offline pre-warming
        try:
            self._net_watcher = NetworkWatcher(self.log)
            sb = QDBusConnection.systemBus()
            if sb.isConnected():
                ok_nm = sb.connect(
                    'org.freedesktop.NetworkManager',
                    '/org/freedesktop/NetworkManager',
                    'org.freedesktop.NetworkManager',
                    'StateChanged',
                    self._net_watcher.on_state_changed,
                )
                if ok_nm:
                    self.log.debug('Connected to NetworkManager StateChanged D-Bus signal')
        except Exception as e:
            self.log.debug('NetworkManager D-Bus listener unavailable: %s', e)

        # Initial garbage collection of old cache and runtime tmpfs artifacts
        self._last_prune_time = time.time()
        try:
            cache_max_mb = read_float_config('cache_max_mb', 500)
            prune_audio_cache(max_size_mb=int(cache_max_mb), max_age_days=14)
            prune_runtime_dir(max_age_hours=24)
        except Exception:
            pass

        # Reading Analytics activity accumulator & Bluetooth disconnect monitor
        self._playing_accum_sec = 0.0
        self._prev_sink_is_bt = None
        self._paused_by_bluetooth = False
        self._last_bt_check = 0.0

        # Thread-safe Qt signal bridge for media keys (pynput & NativeX11MediaKeyListener)
        self._media_key_bridge = MediaKeyBridge()
        self._media_key_bridge.keyAction.connect(self._on_key_action)

        if PYNPUT_AVAILABLE:
            self.log.debug('pynput available for media keys')
            self._x11_listener = None
        else:
            self.log.info('Using native X11 fallback for global media keys')
            self._x11_listener = NativeX11MediaKeyListener(self._media_key_bridge.keyAction.emit)

    def _apply_tray_theme(self, theme=None):
        """Style the tray context menu and submenus dynamically for Light or Dark desktop themes."""
        menu = getattr(self, 'menu', None)
        if menu is None:
            return
        target = (theme or get_effective_theme(getattr(self, 'app', None))).strip().lower()
        if target not in ('light', 'dark'):
            target = 'dark'
        self._tray_theme = target

        if target == 'light':
            bg = '#FFFFFF'
            fg = '#1E293B'
            disabled_fg = '#64748B'
            border = 'rgba(15, 23, 42, 0.14)'
            sep = 'rgba(15, 23, 42, 0.09)'
            sel_bg = '#4F46E5'
            sel_fg = '#FFFFFF'
        else:
            bg = '#181B22'
            fg = '#F1F5F9'
            disabled_fg = '#94A3B8'
            border = 'rgba(255, 255, 255, 0.12)'
            sep = 'rgba(255, 255, 255, 0.09)'
            sel_bg = '#6366F1'
            sel_fg = '#FFFFFF'

        qss = f"""
            QMenu {{
                background-color: {bg};
                color: {fg};
                border: 1px solid {border};
                border-radius: 8px;
                padding: 5px;
            }}
            QMenu::item {{
                padding: 6px 20px 6px 14px;
                border-radius: 5px;
                font-size: 12px;
                color: {fg};
            }}
            QMenu::item:selected {{
                background-color: {sel_bg};
                color: {sel_fg};
            }}
            QMenu::item:disabled {{
                color: {disabled_fg};
                background-color: transparent;
            }}
            QMenu::separator {{
                height: 1px;
                background: {sep};
                margin: 4px 8px;
            }}
            QMenu::indicator {{
                width: 14px;
                height: 14px;
                margin-left: 4px;
            }}
        """
        for m in (
            menu,
            getattr(self, 'speed_menu', None),
            getattr(self, 'player_menu', None),
            getattr(self, 'workflow_menu', None),
        ):
            if m is not None:
                m.setStyleSheet(qss)

    def _on_theme_changed(self):
        """Refresh HUD, Queue window, and Tray menu styling on desktop theme change."""
        try:
            invalidate_theme_cache()
            eff = get_effective_theme(getattr(self, 'app', None), max_age_sec=0)
            if hasattr(self, 'player_window') and self.player_window is not None:
                self.player_window.apply_theme(eff)
                qw = getattr(self.player_window, 'queue_window', None)
                if qw is not None:
                    qw.apply_theme(eff)
            self._apply_tray_theme(eff)
        except Exception as exc:
            self.log.debug('Theme refresh error: %s', exc)

    def _build_tray(self, QSystemTrayIcon, QMenu):
        self._syncing_menu = False
        self._last_tooltip = ''
        self.tray = QSystemTrayIcon(self._icons['IDLE'], self.app)

        menu = QMenu()
        self.menu = menu

        # ── Live 2-line status header (insensitive labels) ──
        self.act_status_main = menu.addAction('Ready  ·  1.0x  ·  Auto')
        self.act_status_main.setEnabled(False)
        self.act_status_sub = menu.addAction('Left-click: Player · Middle-click: Pause')
        self.act_status_sub.setEnabled(False)

        menu.addSeparator()

        # ── Direct daily actions ──
        self.act_speak = menu.addAction('Speak Selection / Clipboard  (Super+S)')
        self.act_speak.triggered.connect(lambda: self._run('speak.sh'))

        self.act_ocr = menu.addAction('Read Screen Region (OCR)…  (Alt+Super+O)')
        self.act_ocr.triggered.connect(self.player_window._on_ocr_clicked)

        self.act_open = menu.addAction('Open File or URL…')
        self.act_open.triggered.connect(self._open_file_or_url_from_tray)

        menu.addSeparator()

        # ── Contextual Playback controls ──
        self.act_pause = menu.addAction('Pause')
        self.act_pause.triggered.connect(self._on_pause)

        self.act_stop = menu.addAction('Stop Speaking')
        self.act_stop.triggered.connect(self._on_stop)
        self.act_stop.setVisible(False)

        back_sec = float(getattr(self.player_window, 'jump_backward_sec', 25.0) or 25.0)
        fwd_sec = float(getattr(self.player_window, 'jump_forward_sec', 5.0) or 5.0)
        self.act_back = menu.addAction(f'Jump -{_format_sec_label(back_sec)}s')
        self.act_back.triggered.connect(self._on_seek_back)

        self.act_fwd = menu.addAction(f'Jump +{_format_sec_label(fwd_sec)}s')
        self.act_fwd.triggered.connect(self._on_seek_forward)

        menu.addSeparator()

        # ── Checkable 1-Click Toggles & Clean Submenus ──
        self.act_cc = menu.addAction('Movie Subtitles (CC)')
        self.act_cc.setCheckable(True)
        self.act_cc.toggled.connect(self._on_cc_toggled)

        self.act_edit_subs = menu.addAction('Move / Resize Subtitles…')
        self.act_edit_subs.triggered.connect(self._on_edit_subtitles_from_tray)

        self.act_queue_mode = menu.addAction('Queue Mode (Append Selections)  (Super+Q)')
        self.act_queue_mode.setCheckable(True)
        self.act_queue_mode.toggled.connect(self._on_queue_mode_toggled)

        self.speed_menu = menu.addMenu('Speed (1.0x)')
        self._speed_actions = {}
        for spd in _TRAY_SPEED_PRESETS:
            act_spd = self.speed_menu.addAction(_format_speed_label(spd))
            act_spd.setCheckable(True)
            act_spd.triggered.connect(lambda _checked=False, s=spd: self._on_speed_selected(s))
            self._speed_actions[spd] = act_spd

        self.player_menu = menu.addMenu('Player Window')
        self.act_player = self.player_menu.addAction('Show / Hide Floating Bar')
        self.act_player.triggered.connect(self._toggle_player)

        self.act_transcript = self.player_menu.addAction('Transcript Panel')
        self.act_transcript.triggered.connect(self._toggle_transcript_from_tray)

        self.act_queue = self.player_menu.addAction('Playlist & History')
        self.act_queue.triggered.connect(self._toggle_queue_from_tray)

        self.player_menu.addSeparator()

        self.workflow_menu = self.player_menu.addMenu('Workflow Mode')
        self._workflow_actions = {}
        for wf_key, wf_label in _WORKFLOW_MODES:
            act_wf = self.workflow_menu.addAction(wf_label)
            act_wf.setCheckable(True)
            act_wf.triggered.connect(lambda _checked=False, m=wf_key: self._on_workflow_mode_selected(m))
            self._workflow_actions[wf_key] = act_wf

        self.player_menu.addSeparator()

        self.act_peek = self.player_menu.addAction('Tuck / Expand  (Super+H)')
        self.act_peek.triggered.connect(self._toggle_edge_peek_from_tray)

        self.act_dodge = self.player_menu.addAction('Dodge Corner  (Shift+Super+D)')
        self.act_dodge.triggered.connect(self._dodge_corner_from_tray)

        self.act_reset_pos = self.player_menu.addAction('Reset Window Position')
        self.act_reset_pos.triggered.connect(self._reset_player_position)

        menu.addSeparator()

        self.instances_menu = menu.addMenu('Audio Instances')
        self.act_instances_summary = self.instances_menu.addAction('Scanning audio instances…')
        self.act_instances_summary.setEnabled(False)
        self.instances_menu.addSeparator()
        self.act_stop_all_audio = self.instances_menu.addAction('Stop All Audio Instances')
        self.act_stop_all_audio.triggered.connect(self._on_stop_all_audio)
        self.act_restart_daemon = self.instances_menu.addAction('Restart Daemon')
        self.act_restart_daemon.triggered.connect(self._on_restart_daemon)

        self.act_settings = menu.addAction('Settings…  (Super+T)')
        self.act_settings.triggered.connect(self._on_show_settings)

        self.act_quit = menu.addAction('Quit Tray & Stop Audio')
        self.act_quit.triggered.connect(self._on_quit)

        menu.aboutToShow.connect(lambda: self._sync_tray_menu(force=True))

        self._apply_tray_theme()
        self._sync_tray_menu(force=True)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _get_voice_label(self, state: str) -> str:
        """Return a short human voice name (e.g. 'Christopher' or 'Auto') with lightweight caching."""
        now = time.time()
        cache_t = getattr(self, '_voice_cache_time', 0.0)
        cfg = getattr(self, '_voice_cache', None)
        if not isinstance(cfg, dict) or (now - cache_t) >= 2.0:
            try:
                cdir = getattr(getattr(self, 'player_window', None), 'config_dir', CONFIG_DIR)
                cfg = TTSSettingsStore(config_dir=cdir).load()
            except Exception:
                cfg = {}
            self._voice_cache = cfg
            self._voice_cache_time = now

        if state in ('PLAYING', 'PAUSED', 'GENERATING', 'RETRYING'):
            ctrl = getattr(self, 'controller', None)
            lang = str(getattr(ctrl, 'active_lang', 'en') or 'en').lower()
            voice_id = cfg.get(f'voice_{lang}') or cfg.get('voice_en', '')
            return _short_voice_name(voice_id)

        src_lang = str(cfg.get('translate_from', 'auto') or 'auto').strip().lower()
        if src_lang in ('en', 'ar', 'de'):
            return _short_voice_name(cfg.get(f'voice_{src_lang}', ''))
        return 'Auto'

    def _get_active_title(self) -> str:
        """Extract a concise, single-line title for the active speech session."""
        ctrl = getattr(self, 'controller', None)
        raw = str(getattr(ctrl, 'title', '') or '').strip()
        if not raw and ctrl is not None:
            chunks = getattr(ctrl, 'chunks_meta', None) or []
            idx = int(getattr(ctrl, 'active_segment_index', 0) or 0)
            if 0 <= idx < len(chunks):
                raw = str(chunks[idx].get('text', '') or '').strip()
            elif chunks:
                raw = str(chunks[0].get('text', '') or '').strip()
        if not raw:
            return 'Speak a Loud'
        first_line = ' '.join(raw.splitlines()).strip()
        if len(first_line) > 38:
            return first_line[:37].rstrip() + '…'
        return first_line

    def _has_session(self) -> bool:
        ctrl = getattr(self, 'controller', None)
        if ctrl is None:
            return False
        if getattr(self, '_state', 'IDLE') in ('PLAYING', 'PAUSED', 'GENERATING', 'RETRYING'):
            return True
        if getattr(ctrl, 'had_active_session', False) or getattr(ctrl, 'is_at_end', False):
            return True
        if float(getattr(ctrl, 'total_duration', 0.0) or 0.0) > 0.0:
            return True
        if getattr(ctrl, 'chunks_meta', None):
            return True
        return False

    def _is_subtitles_on(self) -> bool:
        pw = getattr(self, 'player_window', None)
        sub = getattr(pw, 'subtitles_window', None) if pw is not None else None
        if sub is not None:
            try:
                if sub.isVisible():
                    return True
            except Exception:
                pass
        return bool(read_bool_config('subtitles_enabled', False))

    def _set_subtitles_enabled(self, enabled: bool) -> None:
        """Enable or disable live Movie Subtitles (CC) cleanly and persist preference."""
        pw = getattr(self, 'player_window', None)
        sub = getattr(pw, 'subtitles_window', None) if pw is not None else None
        cdir = getattr(pw, 'config_dir', CONFIG_DIR) if pw is not None else CONFIG_DIR
        try:
            TTSSettingsStore(config_dir=cdir).save({
                'subtitles_enabled': 'yes' if enabled else 'no',
            })
        except Exception:
            pass

        if pw is not None and hasattr(pw, 'btn_cc'):
            try:
                pw.btn_cc.setChecked(bool(enabled))
            except Exception:
                pass

        if sub is not None:
            if enabled:
                try:
                    from PyQt6.QtGui import QCursor
                    anchor = pw.pos() if (pw is not None and pw.isVisible()) else QCursor.pos()
                except Exception:
                    anchor = pw.pos() if pw is not None else None
                sub.load_settings()
                sub.reposition(anchor_pos=anchor)
                ctrl = getattr(self, 'controller', None)
                has_chunks = bool(getattr(ctrl, 'chunks_meta', None)) if ctrl is not None else False
                if has_chunks and self._state in ('PLAYING', 'PAUSED', 'GENERATING', 'RETRYING'):
                    sub.show()
                    sub.sync_audio(
                        ctrl.session_id,
                        ctrl.chunks_meta,
                        ctrl.active_segment_index,
                        ctrl.current_time,
                        ctrl.chunk_durations,
                    )
                else:
                    sub._preview_until = time.time() + 3.5
                    sub.lbl_text.setText(
                        '<span>Subtitles enabled — captions will appear here while speaking</span>'
                    )
                    sub.reposition(anchor_pos=anchor)
                    sub.show()
                sub._ensure_stays_on_top(force=True)
            else:
                sub._edit_mode = False
                sub._preview_until = 0.0
                if hasattr(sub, 'edit_bar'):
                    sub.edit_bar.setVisible(False)
                sub.hide()

        self._sync_tray_menu(force=True)

    def _reset_subtitles_position(self) -> None:
        """Clear saved subtitle geometry and restore default bottom-center position."""
        pw = getattr(self, 'player_window', None)
        sub = getattr(pw, 'subtitles_window', None) if pw is not None else None
        cdir = getattr(pw, 'config_dir', CONFIG_DIR) if pw is not None else CONFIG_DIR
        try:
            from tts_hud import POSITIONS_FILE, load_ui_positions
            data = load_ui_positions()
            if 'subtitles_window' in data:
                data.pop('subtitles_window', None)
                os.makedirs(os.path.dirname(POSITIONS_FILE), exist_ok=True)
                tmp = POSITIONS_FILE + '.tmp'
                with open(tmp, 'w', encoding='utf-8') as f:
                    json.dump(data, f, indent=2)
                os.replace(tmp, POSITIONS_FILE)
        except Exception as exc:
            self.log.debug('Failed clearing saved subtitles position: %s', exc)
        try:
            TTSSettingsStore(config_dir=cdir).save({
                'subtitles_position': 'bottom_center',
                'subtitles_width_percent': '80',
            })
        except Exception as exc:
            self.log.debug('Failed resetting subtitles settings: %s', exc)
        if sub is not None:
            sub._edit_mode = False
            if hasattr(sub, 'edit_bar'):
                sub.edit_bar.setVisible(False)
            sub.load_settings()
            anchor = pw.pos() if (pw is not None and pw.isVisible()) else None
            sub.reposition(anchor_pos=anchor)
            if sub.isVisible():
                sub._ensure_stays_on_top(force=True)

    def _sync_tray_menu(self, force: bool = False):
        """Sync live tray status header, contextual controls, checkmarks, and 4-line tooltip."""
        state = getattr(self, '_state', 'IDLE')
        is_active = state in ('PLAYING', 'PAUSED', 'GENERATING', 'RETRYING')
        ctrl = getattr(self, 'controller', None)
        pw = getattr(self, 'player_window', None)
        qw = getattr(self, 'queue_window', None)

        base_speed = float(getattr(ctrl, 'speed', 1.0) or 1.0)
        eff_speed = float(getattr(ctrl, 'effective_speed', 0.0) or base_speed)
        spd_display = _format_speed_label(eff_speed if is_active else base_speed)
        spd_menu_txt = _format_speed_label(base_speed)

        state_word = _STATE_LABELS.get(state, 'Ready')
        cur_t = float(getattr(ctrl, 'current_time', 0.0) or 0.0)
        dur_t = float(getattr(ctrl, 'total_duration', 0.0) or 0.0)
        has_session = self._has_session()
        title = self._get_active_title()
        sub_on = self._is_subtitles_on()
        q_mode = bool(qw._read_queue_mode()) if (qw is not None and hasattr(qw, '_read_queue_mode')) else False

        # Rich 4-line hover tooltip (only sent to Qt when changed)
        if is_active:
            line2 = f'{title}  ·  {_format_timecode(cur_t)} / {_format_timecode(dur_t)}' if dur_t > 0 else title
        elif has_session and dur_t > 0:
            line2 = f'{title}  ·  {_format_timecode(dur_t)}'
        else:
            line2 = 'No active speech — press Super+S to speak selection'

        tooltip = (
            f'Speak a Loud  ·  {state_word} ({spd_display})\n'
            f'{line2}\n'
            f"Subtitles: {'On' if sub_on else 'Off'}  ·  Queue Mode: {'On' if q_mode else 'Off'}\n"
            'Left-click: Show/Hide Player  ·  Middle-click: Pause/Resume  ·  Right-click: Menu'
        )
        tray = getattr(self, 'tray', None)
        if tray is not None and (force or tooltip != getattr(self, '_last_tooltip', '')):
            self._last_tooltip = tooltip
            tray.setToolTip(tooltip)

        # Guard for minimal test mocks that instantiate QtTTSDaemon via __new__ without _build_tray
        if not hasattr(self, 'act_status_main'):
            return

        voice_name = self._get_voice_label(state)
        back_sec = float(getattr(pw, 'jump_backward_sec', 25.0) or 25.0)
        fwd_sec = float(getattr(pw, 'jump_forward_sec', 5.0) or 5.0)
        wf_mode = str(getattr(pw, 'hud_workflow_mode', 'standard') or 'standard').strip().lower()

        self._syncing_menu = True
        try:
            self.act_status_main.setText(f'{state_word}  ·  {spd_display}  ·  {voice_name}')
            if is_active:
                self.act_status_sub.setText(line2)
            else:
                self.act_status_sub.setText('Left-click: Player · Middle-click: Pause')

            # Dynamic Pause / Resume / Replay verb (disabled only if no session exists)
            if state == 'PLAYING':
                self.act_pause.setText('Pause  (Super+P)')
                self.act_pause.setEnabled(True)
            elif state == 'PAUSED':
                self.act_pause.setText('Resume  (Super+P)')
                self.act_pause.setEnabled(True)
            elif state in ('GENERATING', 'RETRYING'):
                self.act_pause.setText('Pause  (Super+P)')
                self.act_pause.setEnabled(True)
            elif has_session:
                self.act_pause.setText('Replay  (Super+P)')
                self.act_pause.setEnabled(True)
            else:
                self.act_pause.setText('Pause  (Super+P)')
                self.act_pause.setEnabled(False)

            # Stop Speaking is hidden when IDLE / ERROR (Lumina pattern)
            self.act_stop.setVisible(is_active)

            # Dynamic jump labels & enabled state
            self.act_back.setText(f'Jump -{_format_sec_label(back_sec)}s')
            self.act_fwd.setText(f'Jump +{_format_sec_label(fwd_sec)}s')
            can_seek = state in ('PLAYING', 'PAUSED')
            self.act_back.setEnabled(can_seek)
            self.act_fwd.setEnabled(can_seek)

            # Live checkable toggles
            self.act_cc.setChecked(sub_on)
            self.act_queue_mode.setChecked(q_mode)

            # Speed submenu title & live checkmark
            if hasattr(self, 'speed_menu'):
                self.speed_menu.setTitle(f'Speed ({spd_menu_txt})')
            for s, act_spd in getattr(self, '_speed_actions', {}).items():
                act_spd.setChecked(abs(s - base_speed) < 0.03)

            # Workflow Mode submenu live checkmarks
            for mode_key, act_wf in getattr(self, '_workflow_actions', {}).items():
                act_wf.setChecked(mode_key == wf_mode)

            # Live Audio Instances submenu summary
            if hasattr(self, 'instances_menu') and hasattr(self, 'act_instances_summary'):
                try:
                    from tts_text_processor import list_active_tts_audio_instances
                    insts = list_active_tts_audio_instances(RUNTIME_DIR)
                    engine_insts = [i for i in insts if i['kind'] in ('libmpv2', 'mpv')]
                    if len(engine_insts) > 1:
                        self.instances_menu.setTitle(f'⚠ Audio Instances ({len(engine_insts)} engines)')
                    elif engine_insts:
                        self.instances_menu.setTitle(f'Audio Instances ({engine_insts[0]["state"]})')
                    else:
                        self.instances_menu.setTitle('Audio Instances (Idle)')
                    if insts:
                        summary = ' | '.join(i['label'] for i in insts[:3])
                        if len(insts) > 3:
                            summary += f' (+{len(insts) - 3} more)'
                    else:
                        summary = 'No active audio instances'
                    self.act_instances_summary.setText(summary)
                except Exception:
                    pass
            if hasattr(self, 'act_restart_daemon'):
                self.act_restart_daemon.setText(
                    'Restart Daemon (update ready)' if self._has_updated_code_on_disk() else 'Restart Daemon'
                )
        finally:
            self._syncing_menu = False

    def _on_cc_toggled(self, checked: bool):
        if getattr(self, '_syncing_menu', False):
            return
        self._set_subtitles_enabled(bool(checked))

    def _on_edit_subtitles_from_tray(self):
        sub = getattr(self.player_window, 'subtitles_window', None)
        if sub is None:
            return
        try:
            from PyQt6.QtGui import QCursor
            anchor = QCursor.pos()
        except Exception:
            anchor = self.player_window.pos()
        sub._anchor_pos = anchor
        sub.load_settings()
        sub.reposition(anchor_pos=anchor)
        sub.set_edit_mode(True)
        sub._ensure_stays_on_top(force=True)
        self._sync_tray_menu(force=True)

    def _on_queue_mode_toggled(self, checked: bool):
        if getattr(self, '_syncing_menu', False):
            return
        self.queue_window.set_queue_mode(bool(checked))
        self._sync_tray_menu(force=True)

    def _snapshot_code_mtimes(self) -> dict:
        """Snapshot modification timestamps of core daemon modules at startup."""
        mtimes = {}
        for fname in ('tts-daemon.py', 'tts_hud.py', 'tts_libmpv.py', 'tts_text_processor.py'):
            fpath = os.path.join(SCRIPT_DIR, fname)
            try:
                mtimes[fname] = os.path.getmtime(fpath)
            except OSError:
                pass
        return mtimes

    def _has_updated_code_on_disk(self) -> bool:
        """Return True if any core Python module on disk is newer than this daemon's startup."""
        for fname, old_mt in getattr(self, '_code_mtimes', {}).items():
            try:
                if os.path.getmtime(os.path.join(SCRIPT_DIR, fname)) > old_mt + 0.01:
                    return True
            except OSError:
                continue
        return False

    def _cleanup_stale_runtime_artifacts(self) -> None:
        """Remove leftover interrupt flags and dead UNIX sockets before binding daemon sockets."""
        cleaned = []
        interrupt_path = os.path.join(RUNTIME_DIR, 'interrupt')
        if os.path.exists(interrupt_path):
            try:
                os.unlink(interrupt_path)
                cleaned.append('interrupt')
            except OSError:
                pass
        for sock_name in ('synth.sock', 'hud.sock'):
            sock_path = os.path.join(RUNTIME_DIR, sock_name)
            if not os.path.exists(sock_path):
                continue
            alive = False
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
                    probe.settimeout(0.15)
                    probe.connect(sock_path)
                    alive = True
            except OSError:
                alive = False
            if not alive:
                try:
                    os.unlink(sock_path)
                    cleaned.append(sock_name)
                except OSError:
                    pass
        if cleaned:
            self.log.info('Cleaned stale runtime artifacts on startup: %s', ', '.join(cleaned))

    def _on_speed_selected(self, speed: float):
        if getattr(self, '_syncing_menu', False):
            return
        try:
            self.controller.set_speed(speed, source='tray_menu')
            if hasattr(self.player_window, 'btn_speed'):
                self.player_window.btn_speed.setText(_format_speed_label(speed))
            if hasattr(self.player_window, '_refresh_duration_label'):
                self.player_window._refresh_duration_label(speed=self.controller.speed)
            self._sync_tray_menu(force=True)
        except Exception as exc:
            self.log.error('Tray speed selection failed (%s): %s', speed, exc, exc_info=True)

    def _on_workflow_mode_selected(self, mode: str):
        if getattr(self, '_syncing_menu', False):
            return
        try:
            self.log.info('Workflow mode selected: %s', mode)
            self.player_window.set_workflow_mode(mode)
            self._sync_tray_menu(force=True)
        except Exception as exc:
            self.log.error('Workflow mode change failed (%s): %s', mode, exc, exc_info=True)

    def _open_file_or_url_from_tray(self):
        self.player_window._on_open_file_or_url()

    def _toggle_edge_peek_from_tray(self):
        if getattr(self.player_window, '_in_idle_orb', False) and hasattr(self.player_window, '_expand_from_orb'):
            self.player_window._expand_from_orb()
        if not self.player_window.isVisible():
            self.player_window.manually_opened = True
            self.player_window.user_dismissed_session = ''
            self.player_window.show()
        self.player_window.toggle_edge_peek()

    def _dodge_corner_from_tray(self):
        if getattr(self.player_window, '_in_idle_orb', False) and hasattr(self.player_window, '_expand_from_orb'):
            self.player_window._expand_from_orb()
        if not self.player_window.isVisible():
            self.player_window.manually_opened = True
            self.player_window.user_dismissed_session = ''
            self.player_window.show()
        self.player_window.dodge_to_opposite_corner()

    def _on_tray_activated(self, reason):
        from PyQt6.QtWidgets import QSystemTrayIcon
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._toggle_player()
        elif reason == QSystemTrayIcon.ActivationReason.MiddleClick:
            self._on_pause()

    def _on_hud_command(self, raw_action: str):
        """Dispatch HUD control actions received over $RUNTIME_DIR/hud.sock on the Qt main thread."""
        action = (raw_action or '').strip().lower()
        self.log.info('HUD IPC command received: action=%s', action or '(empty)')
        self.log.info('HUD IPC action: %s', action)
        if action in ('toggle_edge_peek', 'toggle-edge-peek', 'peek'):
            if not self.player_window.isVisible():
                self.player_window.manually_opened = True
                self.player_window.user_dismissed_session = ''
                self.player_window.show()
            self.player_window.toggle_edge_peek()
        elif action in ('dodge_corner', 'dodge-corner', 'dodge'):
            if not self.player_window.isVisible():
                self.player_window.manually_opened = True
                self.player_window.user_dismissed_session = ''
                self.player_window.show()
            self.player_window.dodge_to_opposite_corner()
        elif action in ('toggle_player', 'toggle-player', 'toggle'):
            self._toggle_player()
        elif action in ('cycle_workflow_mode', 'cycle-workflow', 'cycle-workflow-mode'):
            order = ['standard', 'unobtrusive', 'edge_peek', 'idle_orb']
            cur = getattr(self.player_window, 'hud_workflow_mode', 'standard')
            nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else 'unobtrusive'
            self.player_window.set_workflow_mode(nxt)
            self._sync_tray_menu(force=True)
        elif action.startswith('set_workflow_mode:') or action.startswith('set-workflow-mode:'):
            mode = action.split(':', 1)[1].strip()
            self.player_window.set_workflow_mode(mode)
            self._sync_tray_menu(force=True)
        elif action in ('toggle-queue-mode', 'toggle_queue_mode'):
            new_state = not self.queue_window._read_queue_mode()
            self.queue_window.set_queue_mode(new_state)
            self._sync_tray_menu(force=True)
            label = 'Queue Mode: ON' if new_state else 'Queue Mode: OFF'
            body = 'New selections will append to queue.' if new_state else 'New selections will play immediately.'
            self.log.info('HUD IPC %s', label)
            if shutil.which('notify-send'):
                try:
                    subprocess.Popen(
                        ['notify-send', '-a', 'Speak a Loud', '-t', '2500', label, body],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                except OSError:
                    pass
        elif action in ('cc-on', 'cc_on'):
            self._set_subtitles_enabled(True)
        elif action in ('cc-off', 'cc_off'):
            self._set_subtitles_enabled(False)
        elif action in ('cc-toggle', 'cc_toggle'):
            self._set_subtitles_enabled(not self._is_subtitles_on())
        elif action in ('cc-lock', 'cc_lock'):
            sub = getattr(self.player_window, 'subtitles_window', None)
            if sub is not None:
                sub.set_edit_mode(False)
            self._sync_tray_menu(force=True)
        elif action in ('cc-reset', 'cc_reset'):
            self._reset_subtitles_position()
            self._sync_tray_menu(force=True)
        elif action in ('edit-subtitles', 'edit_subtitles', 'cc-edit', 'cc_edit'):
            sub = getattr(self.player_window, 'subtitles_window', None)
            if sub is not None:
                sub._anchor_pos = self.player_window.pos()
                sub.load_settings()
                sub.reposition(anchor_pos=self.player_window.pos())
                sub.set_edit_mode(True)
                sub._ensure_stays_on_top(force=True)
            self._sync_tray_menu(force=True)
        elif action in ('reload-settings', 'reload_settings'):
            try:
                self._voice_cache_time = 0.0
                invalidate_theme_cache()
                self.player_window.apply_button_settings()
                # Push updated global_speed & log_level live to the active daemon/mpv engine
                try:
                    st_now = TTSSettingsStore().load()
                    new_lvl = _apply_log_level(st_now.get('log_level', 'DEBUG'))
                    self.log.info('Settings reloaded live (log_level=%s, speed_lock=%s)', new_lvl, st_now.get('speed_lock'))
                    new_spd = round(max(0.5, min(2.5, float(st_now.get('global_speed', 1.0)))), 2)
                    prev_spd = round(float(getattr(self.controller, 'speed', 1.0) or 1.0), 2)
                    if abs(new_spd - prev_spd) > 0.01:
                        self.controller.speed = new_spd
                        self.log.info('Speed changed: %gx -> %gx (source=settings_reload)', prev_spd, new_spd)
                        if (
                            getattr(self.controller, '_inprocess_engine', None) is not None
                            or os.path.exists(MPV_SOCKET)
                        ):
                            self.controller.mpv_set('speed', new_spd)
                        if hasattr(self.player_window, 'btn_speed'):
                            self.player_window.btn_speed.setText(_format_speed_label(new_spd))
                        if hasattr(self.player_window, '_refresh_duration_label'):
                            self.player_window._refresh_duration_label(speed=new_spd)
                except Exception as exc:
                    self.log.warning('Failed syncing live speed/log_level on reload: %s', exc)
                if hasattr(self.player_window, 'subtitles_window'):
                    self.player_window.subtitles_window.load_settings()
                    self.player_window.subtitles_window.reposition(anchor_pos=self.player_window.pos())
                self.player_window.apply_theme()
                if getattr(self.player_window, 'queue_window', None):
                    self.player_window.queue_window.apply_theme()
                self._apply_tray_theme()
                self._sync_tray_menu(force=True)
            except Exception as exc:
                self.log.warning('Failed to reload settings on HUD: %s', exc)

    def _toggle_player(self):
        if getattr(self.player_window, '_in_idle_orb', False):
            if hasattr(self.player_window, '_expand_from_orb'):
                self.player_window._expand_from_orb()
            else:
                self.player_window._in_idle_orb = False
            self.player_window.manually_opened = True
            self.player_window.user_dismissed_session = ''
            self.player_window.show()
            self.player_window.raise_()
            return
        if self.player_window.isVisible():
            self.player_window.manually_opened = False
            self.player_window.hide()
        else:
            self.player_window.manually_opened = True
            self.player_window.user_dismissed_session = ''
            self.player_window.show()
            self.player_window.raise_()

    def _toggle_transcript_from_tray(self):
        was_hidden = not self.player_window.isVisible() or getattr(self.player_window, '_in_idle_orb', False)
        if getattr(self.player_window, '_in_idle_orb', False) and hasattr(self.player_window, '_expand_from_orb'):
            self.player_window._expand_from_orb()
        if getattr(self.player_window, '_edge_peeked', False) and hasattr(self.player_window, '_set_edge_peeked'):
            self.player_window._set_edge_peeked(False, manual=False)
        if was_hidden:
            self.player_window.manually_opened = True
            self.player_window.user_dismissed_session = ''
            self.player_window.show()
            self.player_window.raise_()
            self.player_window._open_docked_tab('transcript')
        else:
            self.player_window._toggle_transcript()

    def _toggle_queue_from_tray(self):
        was_hidden = not self.player_window.isVisible() or getattr(self.player_window, '_in_idle_orb', False)
        if getattr(self.player_window, '_in_idle_orb', False) and hasattr(self.player_window, '_expand_from_orb'):
            self.player_window._expand_from_orb()
        if getattr(self.player_window, '_edge_peeked', False) and hasattr(self.player_window, '_set_edge_peeked'):
            self.player_window._set_edge_peeked(False, manual=False)
        if was_hidden:
            self.player_window.manually_opened = True
            self.player_window.user_dismissed_session = ''
            self.player_window.show()
            self.player_window.raise_()
            self.player_window._open_docked_tab('playlist')
        else:
            self.player_window._toggle_queue_window()

    def _reset_player_position(self):
        from PyQt6.QtWidgets import QApplication
        if getattr(self.player_window, '_in_idle_orb', False):
            if hasattr(self.player_window, '_expand_from_orb'):
                self.player_window._expand_from_orb()
            else:
                self.player_window._in_idle_orb = False
                orb = getattr(self.player_window, 'idle_orb', None)
                if orb is not None:
                    orb.hide()
        if getattr(self.player_window, '_edge_peeked', False):
            if hasattr(self.player_window, '_set_edge_peeked'):
                self.player_window._set_edge_peeked(False, manual=False)
            else:
                self.player_window._edge_peeked = False
        self.player_window._manual_peek_locked = False
        screen = QApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            x = int(avail.right()) - self.player_window.width() - 28
            y = int(avail.bottom()) - max(self.player_window.height() + 28, 185)
            self.player_window.move(x, y)
            if hasattr(self.player_window, '_anchor_y'):
                self.player_window._anchor_y = y
            self._save_ui_position('floating_player', x, y)
        self.player_window.manually_opened = True
        self.player_window.user_dismissed_session = ''
        self.player_window.show()
        self.player_window.raise_()

    def _tick(self):
        try:
            self._tick_internal()
        except Exception as exc:
            self.log.error('Unexpected error in daemon _tick: %s', exc, exc_info=True)

    def _tick_internal(self):
        # Self-heal in-process libmpv2 IPC socket if anything externally removed it
        if (
            getattr(self, '_libmpv_engine', None) is not None
            and getattr(self, '_libmpv_ipc_server', None) is not None
            and not os.path.exists(MPV_SOCKET)
        ):
            try:
                self._libmpv_ipc_server.stop()
                self._libmpv_ipc_server.start()
                self.log.warning('Rebound missing in-process libmpv2 IPC socket on %s', MPV_SOCKET)
            except Exception as exc:
                self.log.warning('Failed to rebind in-process libmpv2 socket: %s', exc)

        try:
            with open(STATUS_FILE, 'r', encoding='utf-8') as f:
                state = f.read().strip()
        except (FileNotFoundError, OSError):
            state = 'IDLE'

        # Self-correction: if status is active but neither speak.sh PID nor mpv socket is alive, force IDLE
        if state in ('PLAYING', 'GENERATING', 'PAUSED', 'RETRYING'):
            if not os.path.exists(MPV_SOCKET):
                speak_alive = False
                try:
                    if os.path.isfile(PID_FILE):
                        with open(PID_FILE, 'r', encoding='utf-8') as pf:
                            pid_val = int(pf.read().strip())
                        if pid_val > 0:
                            try:
                                os.kill(pid_val, 0)
                                speak_alive = True
                            except PermissionError:
                                speak_alive = True
                            except ProcessLookupError:
                                speak_alive = False
                except Exception:
                    speak_alive = False
                if not speak_alive:
                    state = 'IDLE'
                    try:
                        with open(STATUS_FILE, 'w', encoding='utf-8') as f:
                            f.write('IDLE')
                    except OSError:
                        pass
                    self.log.info('Self-correct: speak.sh PID & mpv gone — forcing IDLE')

        prev_state = self._state
        if state != self._state:
            self._state = state
            self.tray.setIcon(self._icons.get(state, self._icons['IDLE']))
            self.log.info('State: %s — icon updated', state)
            self._sync_media_keys(state)

            # Smart PipeWire / PulseAudio background audio ducking
            if state == 'PLAYING':
                if read_bool_config('duck_background_audio', False):
                    self.ducker.duck()
            elif prev_state == 'PLAYING' and state in ('IDLE', 'PAUSED'):
                self.ducker.unduck()

        # Reading Analytics activity tracking
        if state == 'PLAYING':
            self._playing_accum_sec += 0.15
            if self._playing_accum_sec >= 10.0:
                spd = float(getattr(self.controller, 'speed', 1.0) or 1.0)
                words = int(self._playing_accum_sec * (230.0 / 60.0) * spd)
                record_playback_activity(self._playing_accum_sec, words, spd)
                self._playing_accum_sec = 0.0
        elif prev_state == 'PLAYING' and self._playing_accum_sec > 0.0:
            spd = float(getattr(self.controller, 'speed', 1.0) or 1.0)
            words = int(self._playing_accum_sec * (230.0 / 60.0) * spd)
            record_playback_activity(self._playing_accum_sec, words, spd)
            self._playing_accum_sec = 0.0

        now = time.time()

        # Systemd watchdog heartbeat ping (every 10 seconds)
        if now - getattr(self, '_last_watchdog_time', 0.0) >= 10.0:
            self._last_watchdog_time = now
            sd_notify('WATCHDOG=1')

        # Speech-driven auto-scrolling in active window
        if state == 'PLAYING':
            cur_seg = getattr(self.controller, 'active_segment_index', 0)
            if cur_seg != getattr(self, '_last_scroll_idx', -1):
                if getattr(self, '_last_scroll_idx', -1) >= 0 and cur_seg > self._last_scroll_idx:
                    self._check_auto_scroll()
                self._last_scroll_idx = cur_seg
        else:
            self._last_scroll_idx = -1

        # Bluetooth headphone monitoring (every 1 second)
        if now - getattr(self, '_last_bt_check', 0.0) >= 1.0:
            self._last_bt_check = now
            self._check_bluetooth_audio()

        # Update Floating Player HUD & Queue Manager
        self.player_window.update_from_state(state)

        # Keep Tray Menu & 4-line Tooltip live-synced
        self._sync_tray_menu()

        # Periodic cache & tmpfs garbage collection (every 6 hours)
        if now - getattr(self, '_last_prune_time', 0.0) > 21600:
            self._last_prune_time = now
            try:
                prune_audio_cache(max_size_mb=500, max_age_days=14)
                prune_runtime_dir(max_age_hours=24)
            except Exception:
                pass

    def _check_auto_scroll(self):
        if not read_bool_config('auto_scroll_window', False):
            return
        xdotool = shutil.which('xdotool')
        if not xdotool:
            return
        try:
            # Send 2 gentle Down arrow keypresses to smoothly scroll active reader window
            subprocess.Popen(
                [xdotool, 'key', '--clearmodifiers', 'Down', 'Down'],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception as e:
            self.log.debug('Auto-scroll keystroke failed: %s', e)

    def _check_bluetooth_audio(self):
        if not read_bool_config('auto_pause_bluetooth', True):
            return
        pactl = shutil.which('pactl')
        if not pactl:
            return
        try:
            res = subprocess.run([pactl, 'get-default-sink'], capture_output=True, text=True, timeout=0.4)
            if res.returncode != 0:
                return
            cur_sink = res.stdout.strip().lower()
            is_bt = 'bluez' in cur_sink

            if self._prev_sink_is_bt is None:
                self._prev_sink_is_bt = is_bt
                return

            if self._prev_sink_is_bt and not is_bt:
                # Bluetooth disconnected while playing
                if self._state == 'PLAYING':
                    self.log.info('Bluetooth audio disconnected — auto-pausing playback')
                    self._paused_by_bluetooth = True
                    self._on_pause()
                    subprocess.run(
                        ['notify-send', '-a', 'Speak a Loud', '-u', 'normal', 'Headphones Disconnected', 'Speech playback paused automatically.'],
                        timeout=1.0, check=False
                    )
            elif not self._prev_sink_is_bt and is_bt:
                # Bluetooth reconnected
                if getattr(self, '_paused_by_bluetooth', False):
                    self.log.info('Bluetooth audio reconnected — rewinding 3s and resuming')
                    self._paused_by_bluetooth = False
                    self.controller.seek_relative(-3.0)
                    self._on_pause()
                    subprocess.run(
                        ['notify-send', '-a', 'Speak a Loud', '-u', 'normal', 'Headphones Reconnected', 'Resuming playback (rewound 3 seconds).'],
                        timeout=1.0, check=False
                    )
            self._prev_sink_is_bt = is_bt
        except Exception as exc:
            self.log.debug('Bluetooth sink monitor error: %s', exc)

    def _on_portal_setting_changed(self, namespace, key, value):
        try:
            ns = str(namespace).lower()
            k = str(key).lower()
            if 'interface' in ns or k in ('color-scheme', 'gtk-theme'):
                self.log.info('Desktop theme signal received (%s.%s) — updating HUD & tray', ns, k)
                self._on_theme_changed()
        except Exception as e:
            self.log.debug('Theme change handling error: %s', e)

    def _sync_media_keys(self, state):
        active = state in ('PLAYING', 'PAUSED')
        if PYNPUT_AVAILABLE:
            if active and self._listener is None:
                self._start_keys()
            elif not active and self._listener is not None:
                self._stop_keys()
        elif getattr(self, '_x11_listener', None) is not None:
            if active:
                self._x11_listener.start()
            else:
                self._x11_listener.stop()

    def _on_key_action(self, action: str):
        self.log.debug('Native X11 media key pressed: %s', action)
        if action == 'play_pause':
            self._on_pause()
        elif action == 'stop':
            self._on_stop()
        elif action == 'prev':
            self._on_seek_back()
        elif action == 'next':
            self._on_seek_forward()

    def _start_keys(self):
        try:
            self._listener = keyboard.Listener(on_press=self._on_key)
            self._listener.start()
            self.log.debug('Media keys active')
        except Exception as e:
            self.log.warning('Media keys failed: %s', e)
            self._listener = None

    def _stop_keys(self):
        if self._listener:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None
            self.log.debug('Media keys released')

    def _on_key(self, key):
        try:
            name = getattr(key, 'name', None)
            if name in ('media_play_pause', 'play_pause'):
                self._media_key_bridge.keyAction.emit('play_pause')
            elif name == 'media_stop':
                self._media_key_bridge.keyAction.emit('stop')
            elif name in ('media_previous', 'previous'):
                self._media_key_bridge.keyAction.emit('prev')
            elif name in ('media_next', 'next'):
                self._media_key_bridge.keyAction.emit('next')
        except Exception as e:
            self.log.error('Key handler error: %s', e)

    def _run(self, script):
        path = os.path.join(SCRIPT_DIR, script)
        self.log.info('Run: %s', script)
        try:
            subprocess.Popen(
                ['bash', path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=get_sanitized_env(),
            )
        except Exception as e:
            self.log.error('Failed to run %s: %s', script, e)

    def _on_show_settings(self):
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
            try:
                subprocess.Popen(
                    [os.path.join(SCRIPT_DIR, 'tts-settings')],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    env=get_sanitized_env(),
                )
            except Exception as e:
                self.log.error('Failed to launch tts-settings: %s', e)
        except Exception as e:
            self.log.error('Failed to launch tts-settings: %s', e)

    def _on_pause(self):
        if self._state in ('PLAYING', 'PAUSED'):
            self.controller.toggle_pause()
        elif self._has_session():
            if getattr(self.controller, 'is_at_end', False):
                self.controller.replay()
            else:
                self.controller.toggle_pause()
        else:
            self.log.debug('Play/Pause ignored: no active or previous session')

    def _on_stop(self):
        self.player_window._on_stop_clicked()
        self._sync_tray_menu(force=True)

    def _on_stop_all_audio(self):
        self.log.info('Stop All Audio Instances requested from tray')
        ctrl = getattr(self, 'controller', None)
        if ctrl is not None and hasattr(ctrl, 'stop'):
            try:
                ctrl.stop(wait=True)
            except TypeError:
                ctrl.stop()
        self._sync_tray_menu(force=True)

    def _on_restart_daemon(self):
        self.log.info('Restart Daemon requested from tray')
        if hasattr(self, 'timer') and self.timer is not None:
            self.timer.stop()
        self._stop_keys()
        if getattr(self, '_x11_listener', None) is not None:
            self._x11_listener.stop()
        if hasattr(self, 'hud_cmd_server') and self.hud_cmd_server is not None:
            self.hud_cmd_server.stop()
        if getattr(self, '_libmpv_ipc_server', None) is not None:
            try:
                self._libmpv_ipc_server.stop()
            except Exception:
                pass
        if getattr(self, '_libmpv_engine', None) is not None:
            try:
                self._libmpv_engine.shutdown()
            except Exception:
                pass
        ctrl = getattr(self, 'controller', None)
        if ctrl is not None and hasattr(ctrl, 'stop'):
            try:
                ctrl.stop(wait=True)
            except TypeError:
                ctrl.stop()
        try:
            if getattr(self, '_lock_fd', None) is not None:
                self._lock_fd.close()
        except Exception:
            pass
        os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])

    def _on_seek_back(self):
        sec = float(getattr(getattr(self, 'player_window', None), 'jump_backward_sec', 25.0) or 25.0)
        self.log.info('Seek -%gs', sec)
        self.controller.jump_backward(sec)

    def _on_seek_forward(self):
        sec = float(getattr(getattr(self, 'player_window', None), 'jump_forward_sec', 5.0) or 5.0)
        self.log.info('Seek +%gs', sec)
        self.controller.jump_forward(sec)

    def _on_quit(self):
        self.log.info('Quit requested')
        if getattr(self, '_playing_accum_sec', 0.0) > 0.0:
            try:
                spd = float(getattr(self.controller, 'speed', 1.0) or 1.0)
                words = int(self._playing_accum_sec * (230.0 / 60.0) * spd)
                record_playback_activity(self._playing_accum_sec, words, spd)
                self._playing_accum_sec = 0.0
            except Exception:
                pass
        if hasattr(self, 'timer') and self.timer is not None:
            self.timer.stop()
        self._stop_keys()
        if getattr(self, '_x11_listener', None) is not None:
            self._x11_listener.stop()
        if hasattr(self, 'hud_cmd_server') and self.hud_cmd_server is not None:
            self.hud_cmd_server.stop()
        if getattr(self, '_libmpv_ipc_server', None) is not None:
            try:
                self._libmpv_ipc_server.stop()
            except Exception:
                pass
        if getattr(self, '_libmpv_engine', None) is not None:
            try:
                self._libmpv_engine.shutdown()
            except Exception:
                pass
        # Cleanly stop any active mpv / speak.sh process synchronously so quitting never leaves orphaned audio
        ctrl = getattr(self, 'controller', None)
        if ctrl is not None and hasattr(ctrl, 'stop'):
            try:
                ctrl.stop(wait=True)
            except TypeError:
                ctrl.stop()
            except Exception as exc:
                self.log.debug('Error stopping active playback on quit: %s', exc)
        # Hide overlay windows (Subtitles, Idle Orb, Floating Player)
        pw = getattr(self, 'player_window', None)
        if pw is not None:
            sub = getattr(pw, 'subtitles_window', None)
            if sub is not None:
                try:
                    sub._edit_mode = False
                    sub._preview_until = 0.0
                    sub.hide()
                except Exception:
                    pass
            orb = getattr(pw, 'idle_orb', None)
            if orb is not None:
                try:
                    orb.hide()
                except Exception:
                    pass
            try:
                pw.hide()
            except Exception:
                pass
        if hasattr(self, 'ducker') and self.ducker is not None:
            self.ducker.unduck()
        if getattr(self, '_lock_fd', None):
            try:
                fcntl.flock(self._lock_fd, fcntl.LOCK_UN)
                self._lock_fd.close()
            except OSError:
                pass
        if hasattr(self, 'tray') and self.tray is not None:
            self.tray.hide()
        if hasattr(self, 'app') and self.app is not None:
            self.app.quit()

    def run(self):
        sys.exit(self.app.exec())


def main():
    QtTTSDaemon().run()


if __name__ == '__main__':
    main()
