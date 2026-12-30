#!/usr/bin/env python3
"""
In-Process libmpv2 Audio Engine & JSON-IPC Server (`tts_libmpv.py`).

Runs libmpv2 (`libmpv.so.2`) directly inside `tts-daemon` via stdlib `ctypes`
(zero third-party Python dependencies) so Speak a Loud operates as a SINGLE
process (`tts-daemon`) with:
  - No external `mpv` process in System Monitor / ps / htop
  - Zero risk of orphaned or duplicate audio streams
  - Instant in-memory Play/Pause/Seek from the floating HUD
  - Full mpv JSON-IPC socket compatibility on `$MPV_SOCKET` for `speak.sh`,
    `speak-pause.sh`, `speak-stop.sh`, and `speak_aloud_cli.py`
"""

from __future__ import annotations

import ctypes
import ctypes.util
import json
import locale
import logging
import os
import socket
import struct
import threading
import time
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger('tts-libmpv')

_BOOL_PROPS = frozenset({'pause', 'core-idle', 'eof-reached', 'idle-active', 'mute'})
_INT_PROPS = frozenset({'playlist-pos', 'playlist-count', 'playlist-pos-1'})
_FLOAT_PROPS = frozenset({'time-pos', 'duration', 'speed', 'volume', 'percent-pos'})

_MPV_EVENT_NONE = 0
_MPV_EVENT_SHUTDOWN = 1
_MPV_EVENT_PROPERTY_CHANGE = 22
_MPV_FORMAT_NONE = 0
_OBSERVED_PROPS: Dict[int, str] = {
    1: 'pause',
    2: 'eof-reached',
    3: 'playlist-pos',
}


class _MpvEvent(ctypes.Structure):
    _fields_ = [
        ('event_id', ctypes.c_int),
        ('error', ctypes.c_int),
        ('reply_userdata', ctypes.c_uint64),
        ('data', ctypes.c_void_p),
    ]


def is_libmpv_available() -> bool:
    """Return True if libmpv.so.2 (or libmpv) can be located on this system."""
    return bool(ctypes.util.find_library('mpv') or os.path.exists('/usr/lib/x86_64-linux-gnu/libmpv.so.2'))


def _describe_peer_pid(pid: int) -> str:
    """Return a concise 'pid=1234(comm)' descriptor for IPC forensic logs."""
    if not pid or pid <= 0:
        return 'inprocess'
    try:
        with open(f'/proc/{pid}/comm', 'r', encoding='utf-8', errors='replace') as fh:
            comm = fh.read().strip() or '?'
    except OSError:
        comm = '?'
    return f'pid={pid}({comm})'


def _load_libmpv() -> ctypes.CDLL:
    lib_name = ctypes.util.find_library('mpv')
    if not lib_name and os.path.exists('/usr/lib/x86_64-linux-gnu/libmpv.so.2'):
        lib_name = '/usr/lib/x86_64-linux-gnu/libmpv.so.2'
    if not lib_name:
        raise RuntimeError('libmpv shared library not found')
    lib = ctypes.CDLL(lib_name)

    lib.mpv_create.argtypes = []
    lib.mpv_create.restype = ctypes.c_void_p

    lib.mpv_initialize.argtypes = [ctypes.c_void_p]
    lib.mpv_initialize.restype = ctypes.c_int

    lib.mpv_set_option_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.mpv_set_option_string.restype = ctypes.c_int

    lib.mpv_command.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_char_p)]
    lib.mpv_command.restype = ctypes.c_int

    lib.mpv_get_property_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.mpv_get_property_string.restype = ctypes.c_void_p

    lib.mpv_set_property_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.mpv_set_property_string.restype = ctypes.c_int

    lib.mpv_wait_event.argtypes = [ctypes.c_void_p, ctypes.c_double]
    lib.mpv_wait_event.restype = ctypes.POINTER(_MpvEvent)

    lib.mpv_observe_property.argtypes = [ctypes.c_void_p, ctypes.c_uint64, ctypes.c_char_p, ctypes.c_int]
    lib.mpv_observe_property.restype = ctypes.c_int

    lib.mpv_error_string.argtypes = [ctypes.c_int]
    lib.mpv_error_string.restype = ctypes.c_char_p

    lib.mpv_free.argtypes = [ctypes.c_void_p]
    lib.mpv_free.restype = None

    lib.mpv_terminate_destroy.argtypes = [ctypes.c_void_p]
    lib.mpv_terminate_destroy.restype = None

    return lib


def _coerce_property_value(prop: str, raw: str) -> Any:
    if prop in _BOOL_PROPS:
        return raw.lower() in ('yes', 'true', '1')
    if prop in _INT_PROPS:
        try:
            return int(raw)
        except ValueError:
            return 0
    if prop in _FLOAT_PROPS:
        try:
            return float(raw)
        except ValueError:
            return 0.0
    return raw


def _encode_property_value(val: Any) -> bytes:
    if isinstance(val, bool):
        return b'yes' if val else b'no'
    return str(val).encode('utf-8')


class LibMPVEngine:
    """Thread-safe in-process libmpv2 playback engine."""

    def __init__(self, on_property_change: Optional[Callable[[str], None]] = None) -> None:
        # libmpv requires LC_NUMERIC=C (Qt may have set a locale-specific decimal separator)
        try:
            locale.setlocale(locale.LC_NUMERIC, 'C')
        except locale.Error:
            pass

        self._lib = _load_libmpv()
        self._lock = threading.RLock()
        self._closed = False
        self._session_gen: int = 0
        self._on_property_change = on_property_change
        self._handle = self._lib.mpv_create()
        if not self._handle:
            raise RuntimeError('mpv_create() returned NULL')

        opts = [
            ('vid', 'no'),
            ('terminal', 'no'),
            ('audio-client-name', 'speak-aloud'),
            ('title', 'Speak a Loud'),
            ('idle', 'yes'),
            ('keep-open', 'yes'),
            ('gapless-audio', 'yes'),
            ('audio-stream-silence', 'yes'),
            ('audio-buffer', '0.25'),
            ('msg-level', 'all=no'),
        ]
        for k, v in opts:
            rc = self._lib.mpv_set_option_string(self._handle, k.encode('utf-8'), v.encode('utf-8'))
            if rc < 0:
                logger.debug('libmpv option %s=%s returned %d', k, v, rc)

        rc = self._lib.mpv_initialize(self._handle)
        if rc < 0:
            self._lib.mpv_terminate_destroy(self._handle)
            self._handle = None
            raise RuntimeError(f'mpv_initialize() failed: {self._err(rc)}')

        # Subscribe to key transport property changes for instant event-driven HUD sync
        for prop_id, prop_name in _OBSERVED_PROPS.items():
            self._lib.mpv_observe_property(
                self._handle,
                ctypes.c_uint64(prop_id),
                prop_name.encode('utf-8'),
                _MPV_FORMAT_NONE,
            )

        # Drain libmpv's internal event queue on a background daemon thread
        self._stop_evt = threading.Event()
        self._ev_thread = threading.Thread(target=self._drain_events, name='libmpv-events', daemon=True)
        self._ev_thread.start()

    def set_property_callback(self, cb: Optional[Callable[[str], None]]) -> None:
        self._on_property_change = cb

    def _err(self, rc: int) -> str:
        raw = self._lib.mpv_error_string(rc)
        return raw.decode('utf-8', errors='ignore') if raw else f'error {rc}'

    def _drain_events(self) -> None:
        while not self._stop_evt.is_set() and self._handle:
            try:
                ev_ptr = self._lib.mpv_wait_event(self._handle, 0.25)
                if not ev_ptr:
                    continue
                ev_id = ev_ptr.contents.event_id
                if ev_id == _MPV_EVENT_SHUTDOWN:
                    break
                if ev_id == _MPV_EVENT_PROPERTY_CHANGE:
                    cb = self._on_property_change
                    prop_name = _OBSERVED_PROPS.get(int(ev_ptr.contents.reply_userdata))
                    if prop_name:
                        logger.debug('libmpv property event: %s (gen=%d)', prop_name, self._session_gen)
                    if cb is not None and prop_name:
                        try:
                            cb(prop_name)
                        except Exception as exc:
                            logger.warning('libmpv property callback failed (%s): %s', prop_name, exc)
            except Exception as exc:
                logger.warning('libmpv event loop exited on error: %s', exc)
                break

    def _mpv_cmd(self, args: List[str]) -> int:
        c_args = (ctypes.c_char_p * (len(args) + 1))()
        for i, a in enumerate(args):
            c_args[i] = str(a).encode('utf-8')
        c_args[len(args)] = None
        return self._lib.mpv_command(self._handle, c_args)

    def get_property(self, prop: str, default: Any = None) -> Any:
        with self._lock:
            if self._closed or not self._handle:
                return default
            ptr = self._lib.mpv_get_property_string(self._handle, str(prop).encode('utf-8'))
            if not ptr:
                return default
            try:
                raw = ctypes.cast(ptr, ctypes.c_char_p).value
                text = raw.decode('utf-8', errors='replace') if raw is not None else ''
            finally:
                self._lib.mpv_free(ptr)
            return _coerce_property_value(prop, text)

    def set_property(self, prop: str, value: Any) -> bool:
        with self._lock:
            if self._closed or not self._handle:
                return False
            rc = self._lib.mpv_set_property_string(
                self._handle,
                str(prop).encode('utf-8'),
                _encode_property_value(value),
            )
            return rc >= 0

    def stop(self) -> None:
        """Stop playback immediately and clear playlist while keeping the engine alive."""
        with self._lock:
            if self._closed or not self._handle:
                return
            self._session_gen += 1
            logger.info('libmpv stop() -> gen=%d', self._session_gen)
            self._mpv_cmd(['stop'])
            self._mpv_cmd(['playlist-clear'])
            self.set_property('pause', False)

    def load_session(
        self,
        media_files: List[str],
        speed: float = 1.0,
        playlist_start: Optional[int] = None,
        pause: bool = False,
        af: str = '',
    ) -> bool:
        """Atomically replace playback with a new file or playlist inside this process."""
        if not media_files:
            return False
        with self._lock:
            if self._closed or not self._handle:
                return False
            self._session_gen += 1
            first_label = os.path.basename(str(media_files[0]).split('?', 1)[0])
            logger.info(
                'libmpv load_session gen=%d files=%d first=%s speed=%g pause=%s af=%s',
                self._session_gen, len(media_files), first_label, round(float(speed), 2), bool(pause), af or 'none',
            )
            self._mpv_cmd(['stop'])
            self._mpv_cmd(['playlist-clear'])
            self.set_property('speed', round(float(speed), 2))
            self.set_property('af', af or '')
            self.set_property('pause', bool(pause))
            rc = self._mpv_cmd(['loadfile', str(media_files[0]), 'replace'])
            if rc < 0:
                logger.warning('libmpv loadfile failed for %s: %s', media_files[0], self._err(rc))
                return False
            for fpath in media_files[1:]:
                self._mpv_cmd(['loadfile', str(fpath), 'append'])
            if playlist_start is not None and int(playlist_start) > 0 and len(media_files) > 1:
                self.set_property('playlist-pos', int(playlist_start))
            return True

    def command(self, cmd: list, expected_gen: Optional[int] = None, peer_desc: str = 'inprocess') -> Dict[str, Any]:
        """Execute an mpv JSON-IPC-style command list and return an mpv-compatible response dict."""
        if not cmd:
            return {'error': 'invalid parameter'}
        op = str(cmd[0])
        with self._lock:
            if self._closed or not self._handle:
                return {'error': 'engine closed'}

            if op == 'loadfile' and expected_gen is not None:
                try:
                    if int(expected_gen) != self._session_gen:
                        target_lbl = os.path.basename(str(cmd[1]).split('?', 1)[0]) if len(cmd) > 1 else '?'
                        logger.warning(
                            'Rejected stale loadfile: file=%s req_gen=%s active_gen=%d peer=%s',
                            target_lbl, expected_gen, self._session_gen, peer_desc,
                        )
                        return {'error': 'stale_session', 'data': None}
                except (TypeError, ValueError):
                    return {'error': 'stale_session', 'data': None}

            if op == 'get_property' and len(cmd) >= 2:
                prop = str(cmd[1])
                ptr = self._lib.mpv_get_property_string(self._handle, prop.encode('utf-8'))
                if not ptr:
                    return {'error': 'property unavailable'}
                try:
                    raw = ctypes.cast(ptr, ctypes.c_char_p).value
                    text = raw.decode('utf-8', errors='replace') if raw is not None else ''
                finally:
                    self._lib.mpv_free(ptr)
                return {'error': 'success', 'data': _coerce_property_value(prop, text)}

            if op == 'set_property' and len(cmd) >= 3:
                prop = str(cmd[1])
                ok = self.set_property(prop, cmd[2])
                if prop in ('speed', 'pause', 'playlist-pos', 'af'):
                    logger.info(
                        'libmpv set_property %s=%r ok=%s gen=%d peer=%s',
                        prop, cmd[2], ok, self._session_gen, peer_desc,
                    )
                return {'error': 'success' if ok else 'property error', 'data': None}

            if op == 'cycle' and len(cmd) >= 2:
                prop = str(cmd[1])
                cur = self.get_property(prop, False)
                ok = self.set_property(prop, not bool(cur))
                logger.info('libmpv cycle %s -> %s ok=%s gen=%d peer=%s', prop, not bool(cur), ok, self._session_gen, peer_desc)
                return {'error': 'success' if ok else 'property error', 'data': None}

            if op in ('quit', 'stop'):
                # Never destroy the daemon's embedded engine on IPC quit — just stop audio cleanly
                logger.info('libmpv IPC %s received (peer=%s)', op, peer_desc)
                self.stop()
                return {'error': 'success', 'data': None}

            if op == 'load_session' and len(cmd) >= 2 and isinstance(cmd[1], dict):
                spec = cmd[1]
                logger.info('libmpv IPC load_session (peer=%s)', peer_desc)
                ok = self.load_session(
                    media_files=list(spec.get('files', [])),
                    speed=float(spec.get('speed', 1.0)),
                    playlist_start=spec.get('playlist_start'),
                    pause=bool(spec.get('pause', False)),
                    af=str(spec.get('af', '')),
                )
                return {
                    'error': 'success' if ok else 'command failed',
                    'data': {'gen': self._session_gen} if ok else None,
                }

            # Generic mpv command (loadfile, seek, playlist-remove, playlist-move, etc.)
            str_args = [str(a) for a in cmd]
            if op in ('loadfile', 'seek', 'playlist-next', 'playlist-prev'):
                arg_lbl = os.path.basename(str_args[1].split('?', 1)[0]) if len(str_args) > 1 else ''
                mode_lbl = str_args[2] if len(str_args) > 2 else ''
                logger.debug('libmpv cmd=%s arg=%s mode=%s gen=%d peer=%s', op, arg_lbl, mode_lbl, self._session_gen, peer_desc)
            rc = self._mpv_cmd(str_args)
            if rc < 0:
                return {'error': self._err(rc)}
            return {'error': 'success', 'data': None}

    def shutdown(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._stop_evt.set()
            handle = self._handle
            self._handle = None
        if handle:
            try:
                self._lib.mpv_terminate_destroy(handle)
            except Exception:
                pass


class LibMPVIPCServer:
    """Unix domain socket server exposing LibMPVEngine via standard mpv JSON-IPC."""

    def __init__(self, engine: LibMPVEngine, socket_path: str, marker_path: str) -> None:
        self.engine = engine
        self.socket_path = socket_path
        self.marker_path = marker_path
        self._stop_evt = threading.Event()
        self._sock: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        os.makedirs(os.path.dirname(self.socket_path), exist_ok=True)
        try:
            if os.path.exists(self.socket_path):
                os.unlink(self.socket_path)
        except OSError:
            pass

        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(self.socket_path)
        try:
            os.chmod(self.socket_path, 0o600)
        except OSError:
            pass
        srv.listen(16)
        srv.settimeout(0.25)
        self._sock = srv

        try:
            with open(self.marker_path, 'w', encoding='utf-8') as fh:
                fh.write(f'{os.getpid()}\n')
        except OSError:
            pass

        self._thread = threading.Thread(target=self._serve, name='libmpv-ipc', daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while not self._stop_evt.is_set() and self._sock is not None:
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle_client, args=(conn,), daemon=True).start()

    def _verify_peer_uid(self, conn: socket.socket) -> tuple:
        """Verify connecting UNIX socket peer runs as the same UID (Linux SO_PEERCRED).
        Returns `(allowed: bool, peer_pid: int)`."""
        if not hasattr(socket, 'SO_PEERCRED'):
            return True, 0
        try:
            creds = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i'))
            peer_pid, peer_uid, _gid = struct.unpack('3i', creds)
            if peer_uid != os.getuid():
                logger.warning('Rejected libmpv IPC connection from foreign UID %d (expected %d)', peer_uid, os.getuid())
                return False, 0
            return True, int(peer_pid)
        except OSError:
            return False, 0

    def _handle_client(self, conn: socket.socket) -> None:
        buf = b''
        try:
            ok_peer, peer_pid = self._verify_peer_uid(conn)
            if not ok_peer:
                return
            peer_desc = _describe_peer_pid(peer_pid)
            conn.settimeout(2.0)
            while not self._stop_evt.is_set():
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buf += chunk
                while b'\n' in buf:
                    line_b, buf = buf.split(b'\n', 1)
                    line = line_b.decode('utf-8', errors='ignore').strip()
                    if not line:
                        continue
                    try:
                        req = json.loads(line)
                    except Exception:
                        resp = {'error': 'invalid json'}
                    else:
                        cmd = req.get('command', []) if isinstance(req, dict) else []
                        expected_gen = req.get('gen') if isinstance(req, dict) else None
                        resp = self.engine.command(
                            cmd if isinstance(cmd, list) else [],
                            expected_gen=expected_gen,
                            peer_desc=peer_desc,
                        )
                        if isinstance(req, dict) and 'request_id' in req:
                            resp['request_id'] = req['request_id']
                    conn.sendall((json.dumps(resp, separators=(',', ':')) + '\n').encode('utf-8'))
        except Exception as exc:
            logger.debug('libmpv IPC client connection closed with error: %s', exc)
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def stop(self) -> None:
        self._stop_evt.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None
        # Only unlink marker & socket if this process still owns them (never clobber another live daemon)
        owns_marker = False
        try:
            if os.path.isfile(self.marker_path):
                with open(self.marker_path, 'r', encoding='utf-8') as fh:
                    owns_marker = fh.read().strip() == str(os.getpid())
        except OSError:
            owns_marker = False
        if owns_marker:
            for p in (self.marker_path, self.socket_path):
                try:
                    if os.path.exists(p):
                        os.unlink(p)
                except OSError:
                    pass
