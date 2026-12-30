#!/usr/bin/env python3
"""
Smart Text Processor & Trilingual Segmenter for Speak a Loud Universal.

Combines:
1. Input sanitization (control chars, bidi marks, length cap)
2. Markdown / URL / code / comparison-symbol cleaning (inspired by obsidian-edge-tts)
3. Trilingual language detection & segmentation (Arabic, German, English)
4. Fast-first-chunk sentence & bullet-list splitting (~220 chars for seg_000, ~480 for rest)
5. Manifest generation (/tmp/speak-aloud-work/manifest.json) for Floating Player HUD
"""

import argparse
import datetime
try:
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None
import glob
import hashlib
import json
import os
import re
import socket
import sys
import shutil
import subprocess
import tempfile
import time
import unicodedata
from typing import Any, Dict, List, Optional

# ── Runtime Directory & Paths ($XDG_RUNTIME_DIR/speak-aloud-$UID) ─────────────

CONFIG_DIR = os.path.expanduser('~/.config/tts_settings')
SETTINGS_JSON_PATH = os.path.join(CONFIG_DIR, 'settings.json')
LEXICON_JSON_PATH = os.path.join(CONFIG_DIR, 'lexicon.json')
AUDIO_CACHE_DIR = os.path.expanduser('~/.cache/speak-aloud/audio')
READING_STATE_PATH = os.path.expanduser('~/.local/share/speak-aloud/reading_state.json')
STATS_JSON_PATH = os.path.expanduser('~/.local/share/speak-aloud/stats.json')
CACHE_KEY_PATH = os.path.join(CONFIG_DIR, '.cache_key')

SSML_TAGS = {
    'speak', 'emphasis', 'break', 'prosody', 'say-as',
    'phoneme', 'sub', 'voice', 'lang', 'p', 's', 'mstts:express-as'
}
SSML_TAG_PATTERN = re.compile(
    r'</?(?:speak|emphasis|break|prosody|say-as|phoneme|sub|voice|lang|mstts:express-as)(?:\s+[^>]*)?>',
    re.IGNORECASE
)


def has_ssml_tags(text: str) -> bool:
    """Return True if text contains recognized SSML markup tags."""
    if not text:
        return False
    return bool(SSML_TAG_PATTERN.search(text))


def get_runtime_dir() -> str:
    """Return per-user 0700 runtime directory (${XDG_RUNTIME_DIR:-/tmp}/speak-aloud-$UID)."""
    uid = os.getuid()
    base = os.environ.get('XDG_RUNTIME_DIR') or '/tmp'
    if not os.path.isdir(base) or not os.access(base, os.W_OK):
        base = '/tmp'
    rdir = os.path.join(base, f'speak-aloud-{uid}')
    os.makedirs(rdir, mode=0o700, exist_ok=True)
    try:
        os.chmod(rdir, 0o700)
    except OSError:
        pass
    return rdir


def get_work_dir() -> str:
    wdir = os.path.join(get_runtime_dir(), 'work')
    os.makedirs(wdir, mode=0o700, exist_ok=True)
    return wdir


def get_mpv_socket_path() -> str:
    return os.path.join(get_runtime_dir(), 'mpv.sock')


def get_synth_socket_path() -> str:
    return os.path.join(get_runtime_dir(), 'synth.sock')


def get_hud_socket_path() -> str:
    return os.path.join(get_runtime_dir(), 'hud.sock')


def get_stream_info_path() -> str:
    return os.path.join(get_runtime_dir(), 'stream_info.json')


def get_status_path() -> str:
    return os.path.join(get_runtime_dir(), 'status')


def get_pid_path() -> str:
    return os.path.join(get_runtime_dir(), 'pid')


def get_mpv_owner_path() -> str:
    return os.path.join(get_runtime_dir(), 'mpv_owner')


def get_mpv_pid_path() -> str:
    return os.path.join(get_runtime_dir(), 'mpv.pid')


def get_inprocess_engine_marker_path() -> str:
    return os.path.join(get_runtime_dir(), 'inprocess_engine')


def resolve_mpv_binary() -> str:
    """Return a path to a `tts-mpv` symlink pointing to `mpv` so Linux sets
    `/proc/<pid>/comm` to `tts-mpv` (visible in System Monitor, ps, htop).
    Falls back to plain `mpv` if symlink creation fails.
    """
    script_dir = os.path.dirname(os.path.abspath(__file__))
    bin_dir = os.path.join(script_dir, 'bin')
    symlink_path = os.path.join(bin_dir, 'tts-mpv')
    target = shutil.which('mpv')
    if not target:
        local_mpv = os.path.join(bin_dir, 'mpv')
        if os.path.isfile(local_mpv) and os.access(local_mpv, os.X_OK):
            target = local_mpv
    if target:
        try:
            os.makedirs(bin_dir, exist_ok=True)
            if os.path.islink(symlink_path):
                if os.readlink(symlink_path) != target:
                    os.unlink(symlink_path)
                    os.symlink(target, symlink_path)
            elif not os.path.exists(symlink_path):
                os.symlink(target, symlink_path)
            if os.path.islink(symlink_path) and os.access(symlink_path, os.X_OK):
                return symlink_path
        except OSError:
            pass
    return target or 'mpv'


def get_mpv_audio_env(base_env: Optional[dict] = None) -> dict:
    """Return an env dict that brands mpv's PipeWire/PulseAudio audio stream as
    `Speak a Loud` with the `speak-aloud` icon instead of `mpv Media Player`.
    """
    env = dict(base_env) if base_env is not None else os.environ.copy()
    env['PULSE_PROP'] = 'application.name="Speak a Loud" application.icon_name="speak-aloud" media.role="speech"'
    return env


def get_queue_path() -> str:
    return os.path.join(get_runtime_dir(), 'queue.json')


def get_queue_state_path() -> str:
    return os.path.join(get_runtime_dir(), 'queue_state.json')


def get_queue_mode_path() -> str:
    return os.path.join(get_runtime_dir(), 'queue_mode')


def read_bool_config(filename: str, default: bool = True) -> bool:
    """Read a boolean value ('yes'/'no', 'true'/'false') from a config file in CONFIG_DIR."""
    try:
        with open(os.path.join(CONFIG_DIR, filename), 'r', encoding='utf-8') as f:
            val = f.read().strip().lower()
        return val in ('yes', 'true', '1', 'on')
    except Exception:
        return default


def read_str_config(filename: str, default: str = '') -> str:
    """Read a single-line string value from a config file in CONFIG_DIR."""
    try:
        with open(os.path.join(CONFIG_DIR, filename), 'r', encoding='utf-8') as f:
            val = f.readline().strip()
        return val if val else default
    except Exception:
        return default


def read_float_config(filename: str, default: float = 1.0) -> float:
    """Read a float value from a config file in CONFIG_DIR."""
    try:
        with open(os.path.join(CONFIG_DIR, filename), 'r', encoding='utf-8') as f:
            val = float(f.read().strip())
        return val
    except Exception:
        return default


_THEME_CACHE: Dict[str, Any] = {'time': 0.0, 'val': 'dark'}


def invalidate_theme_cache() -> None:
    """Invalidate cached system theme detection to force immediate re-query."""
    _THEME_CACHE['time'] = 0.0


def parse_rate_multiplier(rate_str: str) -> float:
    """Convert a rate string (e.g. '+50%', '+30%', '-20%', '0%') to a multiplier float (e.g. 1.50, 1.30, 0.80, 1.00)."""
    if not rate_str:
        return 1.0
    m = re.search(r'([+-]?\d+)', str(rate_str))
    if not m:
        return 1.0
    try:
        pct = float(m.group(1))
        return max(0.2, min(4.0, round(1.0 + (pct / 100.0), 3)))
    except Exception:
        return 1.0


def get_effective_theme(app: Any = None, max_age_sec: float = 3.0) -> str:
    """Determine effective UI theme ('dark' or 'light') matching system default or user override."""
    pref = read_str_config('ui_theme', 'auto').strip().lower()
    if pref in ('dark', 'light'):
        return pref

    now = time.time()
    if max_age_sec > 0 and (now - _THEME_CACHE['time']) < max_age_sec:
        return _THEME_CACHE['val']

    resolved = _THEME_CACHE.get('val', 'dark')
    theme_detected = False

    # 1. Primary on Cinnamon/Linux Mint: Check Cinnamon desktop themes
    for schema in ('org.cinnamon.desktop.interface', 'org.gnome.desktop.interface', 'org.cinnamon.theme'):
        try:
            key = 'name' if schema == 'org.cinnamon.theme' else 'gtk-theme'
            res = subprocess.run(
                ['gsettings', 'get', schema, key],
                capture_output=True, text=True, timeout=0.6
            )
            if res.returncode == 0:
                t_name = res.stdout.strip().strip("'\"").lower()
                if t_name:
                    if 'dark' in t_name or 'black' in t_name:
                        resolved = 'dark'
                        theme_detected = True
                        break
                    elif 'light' in t_name or 'mint-y' in t_name or 'adwaita' in t_name or 'arc' in t_name or 'yaru' in t_name:
                        resolved = 'light'
                        theme_detected = True
                        break
        except Exception:
            pass

    # 2. Check FreeDesktop / GNOME color-scheme portal
    if not theme_detected:
        try:
            res = subprocess.run(
                ['gsettings', 'get', 'org.gnome.desktop.interface', 'color-scheme'],
                capture_output=True, text=True, timeout=0.6
            )
            if res.returncode == 0:
                out = res.stdout.strip().lower()
                if 'prefer-dark' in out:
                    resolved = 'dark'
                    theme_detected = True
                elif 'prefer-light' in out:
                    resolved = 'light'
                    theme_detected = True
        except Exception:
            pass

    # 3. Check Qt application palette background lightness
    if not theme_detected and app is not None:
        try:
            lightness = app.palette().window().color().lightness()
            resolved = 'dark' if lightness < 128 else 'light'
            theme_detected = True
        except Exception:
            pass

    _THEME_CACHE['time'] = now
    _THEME_CACHE['val'] = resolved
    return resolved


def get_sanitized_env(extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Return a hardened, sanitized environment dictionary for subprocess execution."""
    safe_keys = {
        'DISPLAY', 'XAUTHORITY', 'DBUS_SESSION_BUS_ADDRESS',
        'XDG_RUNTIME_DIR', 'XDG_CURRENT_DESKTOP', 'XDG_SESSION_TYPE',
        'PULSE_SERVER', 'WAYLAND_DISPLAY', 'HOME', 'USER',
        'LANG', 'LC_ALL', 'TERM',
    }
    clean = {k: os.environ[k] for k in safe_keys if k in os.environ}
    home_bin = os.path.expanduser('~/.local/bin')
    clean['PATH'] = f"/usr/local/bin:/usr/bin:/bin:/snap/bin:{home_bin}"
    if extra:
        clean.update(extra)
    return clean


def format_pitch_str(raw: Any) -> str:
    """Format and validate pitch string (e.g. '+0Hz', '-5Hz', '+10Hz')."""
    if raw is None:
        return '+0Hz'
    s = str(raw).strip()
    m = re.match(r'^([+-]?[0-9]+)\s*(Hz|%)?$', s, re.IGNORECASE)
    if m:
        val = int(m.group(1))
        val = max(-50, min(50, val))
        unit = m.group(2) or 'Hz'
        return f"{val:+d}{unit}"
    return '+0Hz'


def get_audio_cache_path(text: str, voice: str, rate: str, pitch: str = '+0Hz') -> str:
    """Generate SHA256 content-addressed cache path for an audio segment."""
    os.makedirs(AUDIO_CACHE_DIR, mode=0o700, exist_ok=True)
    norm_txt = text.strip()
    norm_voice = voice.strip()
    norm_rate = _format_rate_str(rate)
    norm_pitch = format_pitch_str(pitch)
    key = hashlib.sha256(f"{norm_txt}:{norm_voice}:{norm_rate}:{norm_pitch}".encode('utf-8')).hexdigest()
    return os.path.join(AUDIO_CACHE_DIR, f"{key}.mp3")


def prune_audio_cache(max_size_mb: int = 500, max_age_days: int = 14) -> Dict[str, int]:
    """Prune audio cache using LRU order when size > max_size_mb or age > max_age_days."""
    if not os.path.isdir(AUDIO_CACHE_DIR):
        return {'deleted_files': 0, 'reclaimed_bytes': 0}

    now = time.time()
    max_age_sec = max_age_days * 86400
    max_bytes = max_size_mb * 1024 * 1024

    files_info: List[tuple] = []
    total_bytes = 0
    deleted_files = 0
    reclaimed_bytes = 0

    try:
        for entry in os.scandir(AUDIO_CACHE_DIR):
            if entry.is_file():
                try:
                    stat = entry.stat()
                    total_bytes += stat.st_size
                    # Check file age first
                    if (now - stat.st_mtime) > max_age_sec:
                        os.unlink(entry.path)
                        words_file = os.path.splitext(entry.path)[0] + '.words.json'
                        if os.path.exists(words_file):
                            try:
                                os.unlink(words_file)
                            except OSError:
                                pass
                        deleted_files += 1
                        reclaimed_bytes += stat.st_size
                        continue
                    files_info.append((stat.st_atime or stat.st_mtime, stat.st_size, entry.path))
                except OSError:
                    continue
    except OSError:
        pass

    # If cache still exceeds max_bytes, delete oldest accessed
    cur_bytes = total_bytes - reclaimed_bytes
    if cur_bytes > max_bytes:
        files_info.sort(key=lambda x: x[0])  # Oldest accessed first
        for atime, fsize, fpath in files_info:
            try:
                os.unlink(fpath)
                words_file = os.path.splitext(fpath)[0] + '.words.json'
                if os.path.exists(words_file):
                    try:
                        os.unlink(words_file)
                    except OSError:
                        pass
                deleted_files += 1
                reclaimed_bytes += fsize
                cur_bytes -= fsize
                if cur_bytes <= max_bytes * 0.85:  # Headroom
                    break
            except OSError:
                continue

    return {'deleted_files': deleted_files, 'reclaimed_bytes': reclaimed_bytes}


def prune_runtime_dir(max_age_hours: int = 24) -> int:
    """Prune old session workdirs and temporary artifacts in runtime directory."""
    rdir = get_runtime_dir()
    if not os.path.isdir(rdir):
        return 0
    now = time.time()
    cutoff = now - (max_age_hours * 3600)
    pruned = 0
    try:
        for entry in os.scandir(rdir):
            if entry.is_dir() and entry.name.startswith(('work_', 'session_')):
                try:
                    stat = entry.stat()
                    if stat.st_mtime < cutoff:
                        shutil.rmtree(entry.path, ignore_errors=True)
                        pruned += 1
                except OSError:
                    pass
            elif entry.is_file() and entry.name.endswith(('.tmp', '.mp3', '.wav', '.log')):
                try:
                    stat = entry.stat()
                    if stat.st_mtime < cutoff:
                        os.unlink(entry.path)
                        pruned += 1
                except OSError:
                    pass
    except OSError:
        pass
    return pruned


def _default_queue_state() -> Dict[str, Any]:
    return {
        'items': [],
        'current_index': -1,
        'is_playing': False,
        'loop': False,
    }


def _normalize_queue_state(data: Any) -> Dict[str, Any]:
    state = _default_queue_state()
    if isinstance(data, list):
        state['items'] = data
        return state
    if isinstance(data, dict):
        items = data.get('items')
        state['items'] = items if isinstance(items, list) else []
        try:
            state['current_index'] = int(data.get('current_index', -1))
        except (TypeError, ValueError):
            state['current_index'] = -1
        state['is_playing'] = bool(data.get('is_playing', False))
        state['loop'] = bool(data.get('loop', False))
    return state


def _get_queue_lock_path() -> str:
    return get_queue_path() + '.lock'


def load_queue_state() -> Dict[str, Any]:
    """Load full playback queue state dict from $RUNTIME_DIR/queue.json (supports legacy list schema)."""
    path = get_queue_path()
    lock_path = _get_queue_lock_path()
    if not os.path.exists(path):
        return _default_queue_state()
    lock_f = None
    try:
        if fcntl is not None:
            os.makedirs(os.path.dirname(lock_path), mode=0o700, exist_ok=True)
            lock_f = open(lock_path, 'a+', encoding='utf-8')
            fcntl.flock(lock_f.fileno(), fcntl.LOCK_SH)
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return _normalize_queue_state(data)
    except Exception:
        return _default_queue_state()
    finally:
        if lock_f is not None:
            try:
                fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                lock_f.close()
            except OSError:
                pass


def save_queue_state(state: Dict[str, Any]) -> None:
    """Atomically persist full playback queue state dict to $RUNTIME_DIR/queue.json under flock."""
    path = get_queue_path()
    lock_path = _get_queue_lock_path()
    payload = _normalize_queue_state(state)
    lock_f = None
    try:
        if fcntl is not None:
            os.makedirs(os.path.dirname(lock_path), mode=0o700, exist_ok=True)
            lock_f = open(lock_path, 'a+', encoding='utf-8')
            fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX)
        atomic_write_json(path, payload, mode=0o600)
    finally:
        if lock_f is not None:
            try:
                fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                lock_f.close()
            except OSError:
                pass


def load_queue() -> List[Dict[str, Any]]:
    """Load playback queue items from $RUNTIME_DIR/queue.json (supports dict & legacy list schemas)."""
    return load_queue_state()['items']


def save_queue(items: List[Dict[str, Any]]) -> None:
    """Atomically persist playback queue items to $RUNTIME_DIR/queue.json while preserving dict metadata."""
    path = get_queue_path()
    lock_path = _get_queue_lock_path()
    lock_f = None
    try:
        if fcntl is not None:
            os.makedirs(os.path.dirname(lock_path), mode=0o700, exist_ok=True)
            lock_f = open(lock_path, 'a+', encoding='utf-8')
            fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX)
        existing = _default_queue_state()
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    existing = _normalize_queue_state(json.load(f))
            except Exception:
                existing = _default_queue_state()
        existing['items'] = list(items) if isinstance(items, list) else []
        atomic_write_json(path, existing, mode=0o600)
    finally:
        if lock_f is not None:
            try:
                fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                lock_f.close()
            except OSError:
                pass


def get_keyring_api_key() -> Optional[str]:
    """Retrieve translation API key from desktop keyring (secret-tool) if available."""
    if not shutil.which('secret-tool'):
        return None
    try:
        res = subprocess.run(
            ['secret-tool', 'lookup', 'application', 'speak-aloud'],
            capture_output=True, text=True, timeout=1.0
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except Exception:
        pass
    return None


def store_keyring_api_key(key: str) -> bool:
    """Store translation API key securely in system keyring via secret-tool."""
    if not shutil.which('secret-tool'):
        return False
    try:
        if key:
            res = subprocess.run(
                ['secret-tool', 'store', '--label=Speak a Loud Translation API Key', 'application', 'speak-aloud'],
                input=key, text=True, capture_output=True, timeout=2.0
            )
            return res.returncode == 0
        else:
            res = subprocess.run(
                ['secret-tool', 'clear', 'application', 'speak-aloud'],
                capture_output=True, timeout=1.0
            )
            return res.returncode == 0
    except Exception:
        return False


def ensure_runtime_symlinks() -> None:
    """Maintain user-owned symlinks in /tmp for backward compatibility."""
    uid = os.getuid()
    links = {
        '/tmp/speak-aloud-work': get_work_dir(),
        '/tmp/speak-aloud-mpv.sock': get_mpv_socket_path(),
        '/tmp/speak-aloud-synth.sock': get_synth_socket_path(),
        '/tmp/speak-aloud-status': get_status_path(),
        '/tmp/speak-aloud.pid': get_pid_path(),
        '/tmp/speak-aloud-queue.json': get_queue_path(),
        '/tmp/speak-aloud-queue-state.json': get_queue_state_path(),
    }
    for legacy_path, target_path in links.items():
        if os.path.abspath(legacy_path) == os.path.abspath(target_path):
            continue
        try:
            if os.path.islink(legacy_path):
                st = os.lstat(legacy_path)
                if st.st_uid == uid:
                    if os.readlink(legacy_path) != target_path:
                        os.unlink(legacy_path)
                        os.symlink(target_path, legacy_path)
                continue
            if os.path.exists(legacy_path):
                st = os.lstat(legacy_path)
                if st.st_uid != uid:
                    continue
                if os.path.isdir(legacy_path):
                    import shutil
                    shutil.rmtree(legacy_path, ignore_errors=True)
                else:
                    os.unlink(legacy_path)
            os.symlink(target_path, legacy_path)
        except OSError:
            pass


# ── Atomic File & JSON Helpers ────────────────────────────────────────────────

def atomic_write_text(path: str, content: str, mode: int = 0o600) -> None:
    """Atomically write text to `path` via tempfile + fsync + os.replace."""
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, mode=0o700, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix='.tmp_', dir=parent, text=True)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.chmod(tmp_path, mode)
        except OSError:
            pass
        os.replace(tmp_path, path)
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
        except OSError:
            pass
        raise


def atomic_write_json(path: str, data: Any, mode: int = 0o600) -> None:
    """Atomically serialize `data` as JSON to `path`."""
    text = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
    atomic_write_text(path, text, mode=mode)


# ── Pronunciation Lexicon / Custom Alias Dictionary ───────────────────────────

DEFAULT_LEXICON: Dict[str, str] = {
    'kubectl': 'kube control',
    'PyQt6': 'Pie Cute 6',
    'PyQt5': 'Pie Cute 5',
    'nginx': 'engine X',
    'SQLite': 'S Q Lite',
    'PostgreSQL': 'Postgres Q L',
    'MySQL': 'My S Q L',
    'systemd': 'system D',
    'journalctl': 'journal control',
    'systemctl': 'system control',
    'FastAPI': 'Fast A P I',
    'WebSocket': 'Web Socket',
    'stdio': 'standard I O',
    'stdin': 'standard in',
    'stdout': 'standard out',
    'stderr': 'standard error',
    'regex': 'reg-ex',
    'mpv': 'M P V',
    'xclip': 'X clip',
    'xdotool': 'X do tool',
    'PipeWire': 'Pipe Wire',
    'PulseAudio': 'Pulse Audio',
}


def load_lexicon(config_dir: Optional[str] = None) -> Dict[str, str]:
    """Load pronunciation lexicon from lexicon.json, initializing defaults if missing."""
    cdir = config_dir or CONFIG_DIR
    lpath = os.path.join(cdir, 'lexicon.json')
    if not os.path.exists(lpath):
        try:
            atomic_write_json(lpath, DEFAULT_LEXICON)
        except OSError:
            pass
        return dict(DEFAULT_LEXICON)
    try:
        with open(lpath, 'r', encoding='utf-8') as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            return dict(DEFAULT_LEXICON)
        cleaned: Dict[str, str] = {}
        for k, v in raw.items():
            ks = str(k).strip()
            vs = str(v).strip()
            if ks and vs and len(ks) <= 80 and len(vs) <= 160:
                cleaned[ks] = vs
        return cleaned
    except Exception:
        return dict(DEFAULT_LEXICON)


def save_lexicon(mapping: Dict[str, str], config_dir: Optional[str] = None) -> Dict[str, str]:
    """Validate and atomically save pronunciation lexicon to lexicon.json."""
    cdir = config_dir or CONFIG_DIR
    lpath = os.path.join(cdir, 'lexicon.json')
    cleaned: Dict[str, str] = {}
    for k, v in (mapping or {}).items():
        ks = CTRL_CHARS_RE.sub('', str(k)).strip()
        vs = CTRL_CHARS_RE.sub('', str(v)).strip()
        if ks and vs and len(ks) <= 80 and len(vs) <= 160:
            cleaned[ks] = vs
    atomic_write_json(lpath, cleaned)
    return cleaned


def levenshtein_distance(s1: str, s2: str) -> int:
    """Compute the Levenshtein edit distance between two strings."""
    if s1 == s2:
        return 0
    if len(s1) < len(s2):
        return levenshtein_distance(s2, s1)
    if len(s2) == 0:
        return len(s1)
    prev = list(range(len(s2) + 1))
    for i, c1 in enumerate(s1):
        curr = [i + 1] * (len(s2) + 1)
        for j, c2 in enumerate(s2):
            insertions = prev[j + 1] + 1
            deletions = curr[j] + 1
            substitutions = prev[j] + (0 if c1 == c2 else 1)
            curr[j + 1] = min(insertions, deletions, substitutions)
        prev = curr
    return prev[-1]


def compute_speed_compensated_pitch(base_pitch: str, speed_multiplier: float) -> str:
    """
    Apply subtle pitch grounding (-2Hz to -4Hz) when playback speed > 1.5x
    to preserve conversational resonance and prevent shrillness.
    """
    pitch_str = format_pitch_str(base_pitch)
    if speed_multiplier < 1.55:
        return pitch_str
    m = re.match(r'^([+-]?[0-9]+)', pitch_str)
    curr_hz = int(m.group(1)) if m else 0
    if speed_multiplier >= 2.0:
        offset = -4
    elif speed_multiplier >= 1.8:
        offset = -3
    else:
        offset = -2
    new_hz = max(-50, min(50, curr_hz + offset))
    return f"{new_hz:+d}Hz"


def apply_lexicon(
    text: str,
    lexicon: Optional[Dict[str, str]] = None,
    config_dir: Optional[str] = None,
    fuzzy: bool = True,
) -> str:
    """
    Apply case-insensitive word-boundary pronunciation replacements with
    support for plurals, hyphenation stripping, and distance-1 fuzzy matching.
    """
    if not text:
        return text
    lex = lexicon if lexicon is not None else load_lexicon(config_dir=config_dir)
    if not lex:
        return text

    # 1. Exact term replacements (longest terms first)
    for term in sorted(lex.keys(), key=len, reverse=True):
        spoken = lex[term]
        pattern = re.compile(r'(?<!\w)' + re.escape(term) + r'(?!\w)', re.IGNORECASE)
        text = pattern.sub(spoken, text)
        p_plural = re.compile(r'(?<!\w)' + re.escape(term) + r"('s|s)(?!\w)", re.IGNORECASE)
        text = p_plural.sub(spoken + r'\1', text)
        if '-' in term or '_' in term:
            stripped = re.sub(r'[-_]', '', term)
            p_strip = re.compile(r'(?<!\w)' + re.escape(stripped) + r'(?!\w)', re.IGNORECASE)
            text = p_strip.sub(spoken, text)
        else:
            m_num = re.search(r'([A-Za-z]+)(\d+)', term)
            if m_num:
                hyph = f"{m_num.group(1)}-{m_num.group(2)}"
                p_hyph = re.compile(r'(?<!\w)' + re.escape(hyph) + r'(?!\w)', re.IGNORECASE)
                text = p_hyph.sub(spoken, text)

    # 2. Fuzzy Levenshtein Distance Matching (threshold 1 for tokens of len >= 5)
    if fuzzy:
        words = re.findall(r'\b[A-Za-z0-9_-]{5,}\b', text)
        lex_lower_map = {k.lower(): (k, v) for k, v in lex.items() if len(k) >= 5}
        seen = set()
        for w in words:
            wl = w.lower().strip('-_')
            if wl in seen or wl in lex_lower_map:
                continue
            seen.add(wl)
            for k_lower, (term, spoken) in lex_lower_map.items():
                if abs(len(wl) - len(k_lower)) <= 1 and levenshtein_distance(wl, k_lower) == 1:
                    p_fuzz = re.compile(r'(?<!\w)' + re.escape(w) + r'(?!\w)')
                    text = p_fuzz.sub(spoken, text)
                    break

    return text


COMMUNITY_LEXICON = {
    'kubectl': 'kube control',
    'k8s': 'kates',
    'nginx': 'engine x',
    'postgresql': 'post gress Q L',
    'postgres': 'post gress',
    'scikit-learn': 'sigh kit learn',
    'sklearn': 'S K learn',
    'pytorch': 'pie torch',
    'cuda': 'koo duh',
    'vllm': 'V L L M',
    'gui': 'gooey',
    'cli': 'C L I',
    'api': 'A P I',
    'sdk': 'S D K',
    'jwt': 'jot',
    'json': 'jay son',
    'yaml': 'yamel',
    'ci/cd': 'C I C D',
    'pr': 'P R',
    'repo': 'ree po',
    'stdout': 'standard out',
    'stderr': 'standard error',
    'stdin': 'standard in',
    'sysadmin': 'sys admin',
    'regex': 'reg ex',
    'uuid': 'U U I D',
    'guid': 'goo id',
    'sudo': 'sue due',
    'chown': 'C H own',
    'chmod': 'C H mod',
    'tmux': 'tea mucks',
    'vim': 'vim',
    'neovim': 'neo vim',
    'pyqt6': 'pie cute 6',
    'pyside6': 'pie side 6',
    'fastapi': 'fast A P I',
    'django': 'jang go',
    'celery': 'celery',
    'redis': 'red iss',
    'sqlite': 'sequel lite',
    'mysql': 'my sequel',
    'nosql': 'no sequel',
    'graphql': 'graph Q L',
    'oauth': 'O auth',
    'wasm': 'wah zum',
    'npm': 'N P M',
    'pnpm': 'P N P M',
    'pipx': 'pip X',
    'venv': 'V env',
    'dockerfile': 'docker file',
    'kubernetes': 'koo ber net ees',
}


def import_community_lexicon(url_or_path: Optional[str] = None, config_dir: Optional[str] = None) -> int:
    """Merge community developer pronunciations into lexicon.json."""
    current = load_lexicon(config_dir=config_dir)
    imported_dict: Dict[str, str] = dict(COMMUNITY_LEXICON)

    if url_or_path:
        url_s = url_or_path.strip()
        if url_s.startswith(('http://', 'https://')):
            import urllib.request
            try:
                req = urllib.request.Request(url_s, headers={'User-Agent': 'SpeakALoud-Lexicon-Importer'})
                with urllib.request.urlopen(req, timeout=5.0) as resp:
                    raw_text = resp.read().decode('utf-8', errors='replace')
                # Try parsing as JSON first
                try:
                    parsed = json.loads(raw_text)
                    if isinstance(parsed, dict):
                        imported_dict.update({str(k): str(v) for k, v in parsed.items()})
                except Exception:
                    # Parse as line-separated "key = value"
                    for line in raw_text.splitlines():
                        if '=' in line:
                            k, v = line.split('=', 1)
                            if k.strip() and v.strip():
                                imported_dict[k.strip()] = v.strip()
            except Exception:
                pass
        elif os.path.isfile(url_s):
            try:
                with open(url_s, 'r', encoding='utf-8') as f:
                    raw_text = f.read()
                try:
                    parsed = json.loads(raw_text)
                    if isinstance(parsed, dict):
                        imported_dict.update({str(k): str(v) for k, v in parsed.items()})
                except Exception:
                    for line in raw_text.splitlines():
                        if '=' in line:
                            k, v = line.split('=', 1)
                            if k.strip() and v.strip():
                                imported_dict[k.strip()] = v.strip()
            except Exception:
                pass

    count_new = 0
    for k, v in imported_dict.items():
        if k not in current:
            current[k] = v
            count_new += 1

    save_lexicon(current, config_dir=config_dir)
    return count_new


def get_or_create_cache_encryption_key() -> bytes:
    """Retrieve or generate 32-byte Fernet key for encrypting audio cache at rest."""
    import base64
    # 1. Try keyring
    keyring_key = None
    if shutil.which('secret-tool'):
        try:
            res = subprocess.run(
                ['secret-tool', 'lookup', 'application', 'speak-aloud', 'key', 'cache_encryption'],
                capture_output=True, text=True, timeout=1.0
            )
            val = res.stdout.strip()
            if val and len(val) >= 32:
                keyring_key = val.encode('utf-8')
        except Exception:
            pass

    if keyring_key:
        return keyring_key

    # 2. Check hidden local key file
    if os.path.isfile(CACHE_KEY_PATH):
        try:
            with open(CACHE_KEY_PATH, 'rb') as f:
                k = f.read().strip()
            if len(k) >= 32:
                return k
        except OSError:
            pass

    # 3. Generate fresh Fernet key
    from cryptography.fernet import Fernet
    new_key = Fernet.generate_key()
    try:
        os.makedirs(os.path.dirname(os.path.abspath(CACHE_KEY_PATH)), mode=0o700, exist_ok=True)
        with open(CACHE_KEY_PATH, 'wb') as f:
            f.write(new_key)
        os.chmod(CACHE_KEY_PATH, 0o600)
    except OSError:
        pass

    # Save to keyring as well if available
    if shutil.which('secret-tool'):
        try:
            subprocess.run(
                ['secret-tool', 'store', '--label=Speak a Loud Cache Key', 'application', 'speak-aloud', 'key', 'cache_encryption'],
                input=new_key.decode('utf-8') + '\n', text=True, timeout=1.5, stdout=subprocess.DEVNULL
            )
        except Exception:
            pass

    return new_key


def encrypt_audio_data(data: bytes, key: Optional[bytes] = None) -> bytes:
    """Encrypt raw audio bytes using Fernet authenticated symmetric encryption."""
    from cryptography.fernet import Fernet
    k = key or get_or_create_cache_encryption_key()
    f = Fernet(k)
    return f.encrypt(data)


def decrypt_audio_data(data: bytes, key: Optional[bytes] = None) -> bytes:
    """Decrypt Fernet-encrypted raw audio bytes."""
    from cryptography.fernet import Fernet
    k = key or get_or_create_cache_encryption_key()
    f = Fernet(k)
    return f.decrypt(data)


def record_playback_activity(delta_seconds: float, words_count: int = 0, speed: float = 1.0) -> None:
    """Record listening activity into ~/.local/share/speak-aloud/stats.json."""
    if delta_seconds <= 0:
        return
    os.makedirs(os.path.dirname(STATS_JSON_PATH), mode=0o700, exist_ok=True)
    today = time.strftime('%Y-%m-%d')
    stats: Dict[str, Any] = {}
    if os.path.isfile(STATS_JSON_PATH):
        try:
            with open(STATS_JSON_PATH, 'r', encoding='utf-8') as f:
                stats = json.load(f)
        except Exception:
            stats = {}

    day_entry = stats.get(today, {'seconds': 0.0, 'words': 0, 'sessions': 0, 'speed': speed})
    day_entry['seconds'] = round(day_entry.get('seconds', 0.0) + delta_seconds, 1)
    day_entry['words'] = day_entry.get('words', 0) + max(0, words_count)
    day_entry['speed'] = round(speed, 2)
    stats[today] = day_entry

    tmp_p = f"{STATS_JSON_PATH}.tmp.{os.getpid()}"
    try:
        with open(tmp_p, 'w', encoding='utf-8') as f:
            json.dump(stats, f, indent=2)
        os.replace(tmp_p, STATS_JSON_PATH)
    finally:
        if os.path.exists(tmp_p):
            try:
                os.unlink(tmp_p)
            except OSError:
                pass


def get_analytics_summary() -> Dict[str, Any]:
    """Calculate daily and weekly listening metrics."""
    today_str = time.strftime('%Y-%m-%d')
    stats: Dict[str, Any] = {}
    if os.path.isfile(STATS_JSON_PATH):
        try:
            with open(STATS_JSON_PATH, 'r', encoding='utf-8') as f:
                stats = json.load(f)
        except Exception:
            pass

    today_sec = stats.get(today_str, {}).get('seconds', 0.0)
    today_words = stats.get(today_str, {}).get('words', 0)

    # Calculate past 7 days
    now = time.time()
    week_sec = 0.0
    total_words = 0
    for day_offset in range(7):
        ds = time.strftime('%Y-%m-%d', time.localtime(now - (day_offset * 86400)))
        entry = stats.get(ds, {})
        week_sec += entry.get('seconds', 0.0)
        total_words += entry.get('words', 0)

    # Average human visual reading speed is ~230 wpm; TTS at 1.5x saves ~35% time
    saved_minutes = round((week_sec / 60.0) * 0.35, 1)

    return {
        'today_minutes': round(today_sec / 60.0, 1),
        'today_words': today_words,
        'week_minutes': round(week_sec / 60.0, 1),
        'week_words': total_words,
        'saved_minutes': saved_minutes,
    }


# ── Strict Schema Validation & Atomic Settings Store ──────────────────────────

VALID_PROVIDERS = {'google', 'mymemory', 'libretranslate', 'deepl', 'openai'}
VALID_LANGS = {'auto', 'en', 'ar', 'de', 'es', 'fr', 'it', 'pt', 'ru', 'zh', 'ja', 'ko', 'tr', 'nl', 'pl'}


def _parse_rate_int(val: Any, default: int = 0) -> int:
    if val is None:
        return default
    m = re.search(r'[+-]?\d+', str(val))
    num = int(m.group(0)) if m else default
    return max(-50, min(100, num))


def _format_rate_str(val: Any) -> str:
    num = _parse_rate_int(val, 0)
    return f'+{num}%' if num >= 0 else f'{num}%'


def _parse_float_clamped(val: Any, low: float, high: float, default: float) -> float:
    try:
        v = float(str(val).strip().rstrip('x'))
    except (ValueError, TypeError):
        v = default
    return round(max(low, min(high, v)), 2)


def _parse_int_clamped(val: Any, low: int, high: int, default: int) -> int:
    try:
        v = int(float(str(val).strip()))
    except (ValueError, TypeError):
        v = default
    return max(low, min(high, v))


def _norm_yes_no(val: Any, default: bool = False) -> str:
    return 'yes' if to_bool(str(val) if val is not None else '', default) else 'no'


def _sanitize_str(val: Any, max_len: int = 256, default: str = '') -> str:
    if val is None:
        return default
    s = CTRL_CHARS_RE.sub('', str(val)).strip()
    return s[:max_len] if s else default


class TTSSettingsStore:
    """Schema-validated, atomic settings manager for ~/.config/tts_settings."""

    DEFAULTS: Dict[str, Any] = {
        'voice_en': 'en-US-ChristopherNeural',
        'voice_ar': 'ar-SA-HamedNeural',
        'voice_de': 'de-DE-ConradNeural',
        'custom_voice': '',
        'rate_en': '+0%',
        'rate_ar': '+0%',
        'rate_de': '+0%',
        'global_speed': '1.0',
        'speed_en': '1.0',
        'speed_ar': '1.0',
        'speed_de': '1.0',
        'speed_lock': 'yes',
        'show_hud': 'yes',
        'replay_at_end': 'yes',
        'filter_markdown': 'yes',
        'filter_urls': 'yes',
        'skip_code': 'no',
        'code_block_mode': 'read',
        'skip_citations': 'no',
        'skip_footnotes_captions': 'no',
        'pdf_margin_crop_pct': '0',
        'replace_symbols': 'yes',
        'use_lexicon': 'yes',
        'pause_punctuation': 'no',
        'pause_pacing': 'natural',
        'pause_delay': '150',
        'translate_enabled': 'no',
        'translate_to': 'en',
        'translate_from': 'auto',
        'translate_provider': 'google',
        'translate_api_key': '',
        'piper_model_en': '',
        'piper_model_de': '',
        'piper_model_ar': '',
        'en_engine': 'auto',
        'supertonic_voice': 'F1',
        'kokoro_voice': 'af_heart',
        'kokoro_model_path': '',
        'openai_api_enabled': 'no',
        'openai_api_port': '8880',
        'duck_background_audio': 'no',
        'duck_volume_percent': '40',
        'ui_theme': 'auto',
        'pitch': '+0Hz',
        'obsidian_vault': '',
        'obsidian_folder': 'Reading Notes',
        'sleep_timer_minutes': '0',
        'encrypt_audio_cache': 'no',
        'crossfade_audio': 'yes',
        'crossfade_duration': '40',
        'auto_pause_bluetooth': 'yes',
        'adaptive_prosody': 'yes',
        'auto_scroll_window': 'no',
        'anki_deck': 'Default',
        'anki_model': 'Basic',
        'first_chunk_max': '140',
        'max_segment_chars': '280',
        'voice_clarity_eq': 'no',
        # Popup Player HUD button visibility controls
        'hud_btn_speed': 'yes',
        'hud_btn_mode_tag': 'yes',
        'hud_btn_start': 'yes',
        'hud_btn_back': 'yes',
        'hud_btn_play_pause': 'yes',
        'hud_btn_fwd': 'yes',
        'hud_btn_end': 'yes',
        'hud_btn_stop': 'yes',
        'hud_show_progress': 'yes',
        'hud_show_chunks': 'yes',
        'hud_show_chunk_strip': 'no',
        'hud_workflow_mode': 'standard',
        'hud_unobtrusive_opacity': '0.30',
        'hud_idle_orb_enabled': 'no',
        'hud_idle_orb_corner': 'bottom_left',
        'subtitles_auto_show': 'no',
        'transcript_remember_open': 'yes',
        'transcript_last_open': 'no',
        'hud_btn_more': 'yes',
        'hud_btn_close': 'yes',
        'hud_btn_enqueue': 'yes',
        'hud_btn_transcript': 'yes',
        'hud_btn_queue': 'yes',
        'hud_btn_ocr': 'yes',
        'hud_btn_save': 'yes',
        'hud_btn_bookmark': 'yes',
        'hud_btn_anki': 'yes',
        'hud_btn_sleep': 'yes',
        'hud_btn_settings': 'yes',
        'hud_btn_audio_device': 'yes',
        'hud_expand_tools_drawer': 'no',
        'hud_opacity': '1.00',
        'hud_idle_fading_enabled': 'yes',
        'hud_idle_opacity': '0.15',
        'hud_idle_timeout_sec': '5',
        'jump_backward_sec': '25',
        'jump_forward_sec': '5',
        'hud_primary_order': '',
        'hud_drawer_order': '',
        'custom_hotkeys': '',
        'active_hud_profile': 'default',
        'battery_saver': 'yes',
        'ocr_restore_punctuation': 'yes',
        'speed_pitch_compensation': 'yes',
        'log_level': 'DEBUG',
        'hud_haptic_feedback': 'yes',
        'hud_view_mode': 'compact',
        'hud_btn_cc': 'yes',
        'subtitles_enabled': 'no',
        'subtitles_position': 'bottom_center',
        'subtitles_font_size': '16',
        'subtitles_text_color': '#FFFFFF',
        'subtitles_bg_color': '#0A0C10',
        'subtitles_bg_opacity': '0.85',
        'subtitles_karaoke': 'yes',
        'subtitles_click_through': 'yes',
        'subtitles_width_percent': '80',
    }

    def __init__(self, config_dir: Optional[str] = None):
        self.config_dir = config_dir or sys.modules.get('tts_text_processor', sys.modules[__name__]).CONFIG_DIR
        self.json_path = os.path.join(self.config_dir, 'settings.json')

    @classmethod
    def validate(cls, raw: Dict[str, Any]) -> Dict[str, str]:
        """Validate and normalize a raw settings dictionary against strict schema rules."""
        src = dict(cls.DEFAULTS)
        if isinstance(raw, dict):
            src.update({k: v for k, v in raw.items() if v is not None})

        provider = _sanitize_str(src.get('translate_provider'), 32, 'google').lower()
        if provider not in VALID_PROVIDERS:
            provider = 'google'

        trans_to = _sanitize_str(src.get('translate_to'), 10, 'en').lower()
        if trans_to not in VALID_LANGS or trans_to == 'auto':
            trans_to = 'en'

        trans_from = _sanitize_str(src.get('translate_from'), 10, 'auto').lower()
        if trans_from not in VALID_LANGS:
            trans_from = 'auto'

        ui_theme = _sanitize_str(src.get('ui_theme'), 16, 'auto').lower()
        if ui_theme not in ('auto', 'dark', 'light'):
            ui_theme = 'auto'

        validated: Dict[str, str] = {
            'voice_en': _sanitize_str(src.get('voice_en'), 80, cls.DEFAULTS['voice_en']),
            'voice_ar': _sanitize_str(src.get('voice_ar'), 80, cls.DEFAULTS['voice_ar']),
            'voice_de': _sanitize_str(src.get('voice_de'), 80, cls.DEFAULTS['voice_de']),
            'custom_voice': _sanitize_str(src.get('custom_voice'), 80, ''),
            'rate_en': _format_rate_str(src.get('rate_en')),
            'rate_ar': _format_rate_str(src.get('rate_ar')),
            'rate_de': _format_rate_str(src.get('rate_de')),
            'global_speed': str(_parse_float_clamped(src.get('global_speed'), 0.5, 3.0, 1.0)),
            'speed_en': str(_parse_float_clamped(src.get('speed_en'), 0.5, 3.0, 1.0)),
            'speed_ar': str(_parse_float_clamped(src.get('speed_ar'), 0.5, 3.0, 1.0)),
            'speed_de': str(_parse_float_clamped(src.get('speed_de'), 0.5, 3.0, 1.0)),
            'speed_lock': _norm_yes_no(src.get('speed_lock'), True),
            'show_hud': _norm_yes_no(src.get('show_hud'), True),
            'replay_at_end': _norm_yes_no(src.get('replay_at_end'), True),
            'filter_markdown': _norm_yes_no(src.get('filter_markdown'), True),
            'filter_urls': _norm_yes_no(src.get('filter_urls'), True),
            'skip_code': _norm_yes_no(src.get('skip_code'), False),
            'code_block_mode': (
                _sanitize_str(src.get('code_block_mode'), 16, 'read').lower()
                if _sanitize_str(src.get('code_block_mode'), 16, 'read').lower() in ('read', 'announce', 'skip')
                else 'read'
            ),
            'skip_citations': _norm_yes_no(src.get('skip_citations'), False),
            'skip_footnotes_captions': _norm_yes_no(src.get('skip_footnotes_captions'), False),
            'pdf_margin_crop_pct': str(_parse_int_clamped(src.get('pdf_margin_crop_pct'), 0, 25, 0)),
            'replace_symbols': _norm_yes_no(src.get('replace_symbols'), True),
            'use_lexicon': _norm_yes_no(src.get('use_lexicon'), True),
            'pause_punctuation': _norm_yes_no(src.get('pause_punctuation'), False),
            'pause_pacing': (
                _sanitize_str(src.get('pause_pacing'), 16, 'natural').lower()
                if _sanitize_str(src.get('pause_pacing'), 16, 'natural').lower() in ('tight', 'natural', 'relaxed')
                else 'natural'
            ),
            'pause_delay': str(_parse_int_clamped(src.get('pause_delay'), 0, 2000, 150)),
            'translate_enabled': _norm_yes_no(src.get('translate_enabled'), False),
            'translate_to': trans_to,
            'translate_from': trans_from,
            'translate_provider': provider,
            'translate_api_key': _sanitize_str(src.get('translate_api_key'), 256, ''),
            'piper_model_en': _sanitize_str(src.get('piper_model_en'), 512, ''),
            'piper_model_de': _sanitize_str(src.get('piper_model_de'), 512, ''),
            'piper_model_ar': _sanitize_str(src.get('piper_model_ar'), 512, ''),
            'en_engine': (
                _sanitize_str(src.get('en_engine'), 16, 'auto').lower()
                if _sanitize_str(src.get('en_engine'), 16, 'auto').lower() in ('auto', 'edge', 'supertonic', 'kokoro', 'piper')
                else 'auto'
            ),
            'supertonic_voice': _sanitize_str(src.get('supertonic_voice'), 40, 'F1'),
            'kokoro_voice': _sanitize_str(src.get('kokoro_voice'), 40, 'af_heart'),
            'kokoro_model_path': _sanitize_str(src.get('kokoro_model_path'), 512, ''),
            'openai_api_enabled': _norm_yes_no(src.get('openai_api_enabled'), False),
            'openai_api_port': str(_parse_int_clamped(src.get('openai_api_port'), 1024, 65535, 8880)),
            'duck_background_audio': _norm_yes_no(src.get('duck_background_audio'), False),
            'duck_volume_percent': str(_parse_int_clamped(src.get('duck_volume_percent'), 5, 90, 40)),
            'ui_theme': ui_theme,
            'pitch': format_pitch_str(src.get('pitch')),
            'obsidian_vault': _sanitize_str(src.get('obsidian_vault'), 128, ''),
            'obsidian_folder': _sanitize_str(src.get('obsidian_folder'), 128, 'Reading Notes'),
            'sleep_timer_minutes': str(_parse_int_clamped(src.get('sleep_timer_minutes'), 0, 240, 0)),
            'encrypt_audio_cache': _norm_yes_no(src.get('encrypt_audio_cache'), False),
            'crossfade_audio': _norm_yes_no(src.get('crossfade_audio'), True),
            'crossfade_duration': str(_parse_int_clamped(src.get('crossfade_duration'), 10, 200, 40)),
            'auto_pause_bluetooth': _norm_yes_no(src.get('auto_pause_bluetooth'), True),
            'volume_ceiling_percent': str(_parse_int_clamped(src.get('volume_ceiling_percent'), 50, 300, 100)),
            'adaptive_prosody': _norm_yes_no(src.get('adaptive_prosody'), True),
            'auto_scroll_window': _norm_yes_no(src.get('auto_scroll_window'), False),
            'anki_deck': _sanitize_str(src.get('anki_deck'), 128, 'Default'),
            'anki_model': _sanitize_str(src.get('anki_model'), 128, 'Basic'),
            'first_chunk_max': str(_parse_int_clamped(src.get('first_chunk_max'), 60, 400, 140)),
            'max_segment_chars': str(_parse_int_clamped(src.get('max_segment_chars'), 100, 800, 280)),
            'voice_clarity_eq': _norm_yes_no(src.get('voice_clarity_eq'), False),
            'hud_btn_speed': _norm_yes_no(src.get('hud_btn_speed'), True),
            'hud_btn_mode_tag': _norm_yes_no(src.get('hud_btn_mode_tag'), True),
            'hud_btn_start': _norm_yes_no(src.get('hud_btn_start'), True),
            'hud_btn_back': _norm_yes_no(src.get('hud_btn_back'), True),
            'hud_btn_play_pause': _norm_yes_no(src.get('hud_btn_play_pause'), True),
            'hud_btn_fwd': _norm_yes_no(src.get('hud_btn_fwd'), True),
            'hud_btn_end': _norm_yes_no(src.get('hud_btn_end', src.get('hud_btn_stop')), True),
            'hud_btn_stop': _norm_yes_no(src.get('hud_btn_stop'), True),
            'hud_show_progress': _norm_yes_no(src.get('hud_show_progress'), True),
            'hud_show_chunks': _norm_yes_no(src.get('hud_show_chunks'), True),
            'hud_show_chunk_strip': _norm_yes_no(src.get('hud_show_chunk_strip'), False),
            'hud_workflow_mode': (
                _sanitize_str(src.get('hud_workflow_mode'), 24, 'standard').lower()
                if _sanitize_str(src.get('hud_workflow_mode'), 24, 'standard').lower() in ('standard', 'unobtrusive', 'edge_peek', 'idle_orb')
                else 'standard'
            ),
            'hud_unobtrusive_opacity': f"{_parse_float_clamped(src.get('hud_unobtrusive_opacity'), 0.10, 0.85, 0.30):.2f}",
            'hud_idle_orb_enabled': _norm_yes_no(src.get('hud_idle_orb_enabled'), False),
            'hud_idle_orb_corner': (
                _sanitize_str(src.get('hud_idle_orb_corner'), 24, 'bottom_left').lower()
                if _sanitize_str(src.get('hud_idle_orb_corner'), 24, 'bottom_left').lower() in ('bottom_left', 'bottom_right', 'top_left', 'top_right')
                else 'bottom_left'
            ),
            'subtitles_auto_show': _norm_yes_no(src.get('subtitles_auto_show'), False),
            'transcript_remember_open': _norm_yes_no(src.get('transcript_remember_open'), True),
            'transcript_last_open': _norm_yes_no(src.get('transcript_last_open'), False),
            'hud_btn_more': _norm_yes_no(src.get('hud_btn_more'), True),
            'hud_btn_close': _norm_yes_no(src.get('hud_btn_close'), True),
            'hud_btn_enqueue': _norm_yes_no(src.get('hud_btn_enqueue'), True),
            'hud_btn_transcript': _norm_yes_no(src.get('hud_btn_transcript'), True),
            'hud_btn_queue': _norm_yes_no(src.get('hud_btn_queue'), True),
            'hud_btn_ocr': _norm_yes_no(src.get('hud_btn_ocr'), True),
            'hud_btn_save': _norm_yes_no(src.get('hud_btn_save'), True),
            'hud_btn_bookmark': _norm_yes_no(src.get('hud_btn_bookmark'), True),
            'hud_btn_anki': _norm_yes_no(src.get('hud_btn_anki'), True),
            'hud_btn_sleep': _norm_yes_no(src.get('hud_btn_sleep'), True),
            'hud_btn_settings': _norm_yes_no(src.get('hud_btn_settings'), True),
            'hud_btn_audio_device': _norm_yes_no(src.get('hud_btn_audio_device'), True),
            'hud_btn_cc': _norm_yes_no(src.get('hud_btn_cc'), True),
            'hud_expand_tools_drawer': _norm_yes_no(src.get('hud_expand_tools_drawer'), False),
            'hud_haptic_feedback': _norm_yes_no(src.get('hud_haptic_feedback'), True),
            'hud_view_mode': 'comfortable' if _sanitize_str(src.get('hud_view_mode'), 16, 'compact').lower() == 'comfortable' else 'compact',
            'subtitles_enabled': _norm_yes_no(src.get('subtitles_enabled'), False),
            'subtitles_position': _sanitize_str(src.get('subtitles_position'), 32, 'bottom_center').lower(),
            'subtitles_font_size': str(_parse_int_clamped(src.get('subtitles_font_size'), 10, 36, 16)),
            'subtitles_text_color': _sanitize_str(src.get('subtitles_text_color'), 16, '#FFFFFF'),
            'subtitles_bg_color': _sanitize_str(src.get('subtitles_bg_color'), 16, '#0A0C10'),
            'subtitles_bg_opacity': f"{_parse_float_clamped(src.get('subtitles_bg_opacity'), 0.10, 1.00, 0.85):.2f}",
            'subtitles_karaoke': _norm_yes_no(src.get('subtitles_karaoke'), True),
            'subtitles_click_through': _norm_yes_no(src.get('subtitles_click_through'), True),
            'subtitles_width_percent': str(_parse_int_clamped(src.get('subtitles_width_percent'), 40, 95, 80)),
            'hud_opacity': f"{_parse_float_clamped(src.get('hud_opacity'), 0.20, 1.00, 1.00):.2f}",
            'hud_idle_fading_enabled': _norm_yes_no(src.get('hud_idle_fading_enabled'), True),
            'hud_idle_opacity': f"{_parse_float_clamped(src.get('hud_idle_opacity'), 0.05, 1.00, 0.15):.2f}",
            'hud_idle_timeout_sec': str(_parse_int_clamped(src.get('hud_idle_timeout_sec'), 1, 60, 5)),
            'jump_backward_sec': str(_parse_int_clamped(src.get('jump_backward_sec'), 1, 120, 25)),
            'jump_forward_sec': str(_parse_int_clamped(src.get('jump_forward_sec'), 1, 120, 5)),
            'hud_primary_order': _sanitize_str(src.get('hud_primary_order'), 256, ''),
            'hud_drawer_order': _sanitize_str(src.get('hud_drawer_order'), 256, ''),
            'custom_hotkeys': _sanitize_str(src.get('custom_hotkeys'), 1024, ''),
            'active_hud_profile': _sanitize_str(src.get('active_hud_profile'), 32, 'default'),
            'battery_saver': _norm_yes_no(src.get('battery_saver'), True),
            'ocr_restore_punctuation': _norm_yes_no(src.get('ocr_restore_punctuation'), True),
            'speed_pitch_compensation': _norm_yes_no(src.get('speed_pitch_compensation'), True),
            'log_level': (
                _sanitize_str(src.get('log_level'), 10, 'DEBUG').upper()
                if _sanitize_str(src.get('log_level'), 10, 'DEBUG').upper() in ('DEBUG', 'INFO')
                else 'DEBUG'
            ),
        }
        return validated

    LEGACY_KEY_MAP: Dict[str, str] = {
        'voice': 'voice_en',
        'arabic_voice': 'voice_ar',
        'german_voice': 'voice_de',
        'rate': 'rate_en',
        'arabic_rate': 'rate_ar',
        'german_rate': 'rate_de',
        'source_language': 'translate_from',
        'show_floating_player': 'show_hud',
        'enable_replay': 'replay_at_end',
        'filter_code': 'skip_code',
        'pause_delay_ms': 'pause_delay',
        'translate_target': 'translate_to',
    }

    def load(self) -> Dict[str, str]:
        """Load settings from settings.json and overlay any flat config files."""
        try:
            os.makedirs(self.config_dir, mode=0o700, exist_ok=True)
        except OSError:
            pass
        merged: Dict[str, Any] = dict(self.DEFAULTS)

        # First read legacy flat files as base fallback
        for legacy_key, schema_key in self.LEGACY_KEY_MAP.items():
            lpath = os.path.join(self.config_dir, legacy_key)
            if os.path.exists(lpath):
                try:
                    with open(lpath, 'r', encoding='utf-8') as f:
                        val = f.readline().strip()
                    if val:
                        merged[schema_key] = val
                except OSError:
                    pass

        if os.path.exists(self.json_path):
            try:
                with open(self.json_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    merged.update(data)
            except Exception:
                pass

        for key in self.DEFAULTS:
            flat_path = os.path.join(self.config_dir, key)
            if os.path.exists(flat_path):
                try:
                    with open(flat_path, 'r', encoding='utf-8') as f:
                        val = f.readline().strip()
                    if val:
                        merged[key] = val
                except OSError:
                    pass

        # Only query desktop keyring when translation is actually enabled or explicitly
        # backed by [KEYRING], preventing synchronous secret-tool spawns on every HUD tick.
        raw_trans_val = str(merged.get('translate_api_key') or '').strip()
        trans_enabled = _norm_yes_no(merged.get('translate_enabled'), False) == 'yes'
        if raw_trans_val == '[KEYRING]' or (trans_enabled and not raw_trans_val):
            now_kr = time.time()
            cached_ts = getattr(TTSSettingsStore, '_keyring_cache_ts', 0.0)
            if (now_kr - cached_ts) >= 30.0:
                TTSSettingsStore._keyring_cache_val = get_keyring_api_key()
                TTSSettingsStore._keyring_cache_ts = now_kr
            kr_key = getattr(TTSSettingsStore, '_keyring_cache_val', None)
            if kr_key:
                merged['translate_api_key'] = kr_key

        return self.validate(merged)

    def get(self, key: str, default: Any = None) -> Any:
        """Convenience accessor to get a single validated setting value."""
        return self.load().get(key, default)

    def save(self, updates: Dict[str, Any]) -> Dict[str, str]:
        """Validate and atomically write both settings.json and flat key files (with trailing newline)."""
        current = self.load()
        current.update(updates or {})
        validated = self.validate(current)

        # Store sensitive API key in system keyring if available
        if 'translate_api_key' in (updates or {}):
            store_keyring_api_key(validated.get('translate_api_key', ''))

        atomic_write_json(self.json_path, validated, mode=0o600)
        for key, val in validated.items():
            flat_path = os.path.join(self.config_dir, key)
            atomic_write_text(flat_path, f'{val}\n', mode=0o600)
        for legacy_key, schema_key in self.LEGACY_KEY_MAP.items():
            lpath = os.path.join(self.config_dir, legacy_key)
            atomic_write_text(lpath, f'{validated[schema_key]}\n', mode=0o600)
        return validated

# ── Regexes ───────────────────────────────────────────────────────────────────

BIDI_TRANSLATE = {
    0x200E: None, 0x200F: None,
    0x202A: None, 0x202B: None, 0x202C: None, 0x202D: None, 0x202E: None,
    0x2066: None, 0x2067: None, 0x2068: None, 0x2069: None,
}

CTRL_CHARS_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')

ARABIC_RUN_RE = re.compile(
    r'[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]'
    r'[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF\s]*'
)

GERMAN_CHARS_RE = re.compile(r'[äöüßÄÖÜẞ]')

# Unambiguously German function/high-frequency words (excludes English homographs
# such as "an", "am", "die", "in", "is", "man", "so", "um", "war", "was", "hat").
FALLBACK_DE_WORDS = {
    'der', 'das', 'den', 'dem', 'des', 'ein', 'eine', 'einen', 'einem', 'einer', 'eines',
    'und', 'mit', 'zu', 'von', 'vom', 'bei', 'beim', 'nach', 'ist', 'sind', 'seid', 'bist',
    'du', 'ich', 'wir', 'ihr', 'euch', 'uns', 'sich', 'mich', 'dich', 'mir', 'dir',
    'nicht', 'kein', 'keine', 'keinen', 'keinem', 'keiner', 'im', 'zum', 'zur',
    'für', 'oder', 'aber', 'wenn', 'dass', 'weil', 'obwohl', 'jedoch', 'sondern', 'denn',
    'wird', 'werden', 'wurde', 'wurden', 'habe', 'haben', 'habt', 'hatte', 'hatten',
    'kann', 'kannst', 'können', 'könnte', 'soll', 'sollen', 'sollte', 'muss', 'müssen',
    'musste', 'darf', 'dürfen', 'möchte', 'möchten', 'willst', 'wollen',
    'ja', 'nein', 'auch', 'auf', 'über', 'unter', 'durch', 'gegen', 'ohne', 'zwischen',
    'aus', 'seit', 'bis', 'vor', 'hinter', 'neben', 'dieser', 'diese', 'dieses', 'diesem',
    'diesen', 'welche', 'welcher', 'welches', 'sehr', 'mehr', 'hier', 'dort', 'heute',
    'morgen', 'gestern', 'immer', 'schon', 'noch', 'nur', 'wie', 'wo', 'wer', 'warum',
    'bitte', 'danke', 'vielen', 'dank', 'hallo', 'guten', 'schönen', 'geht', 'gibt',
    'ihre', 'ihren', 'ihrem', 'seine', 'seinen', 'meine', 'meinen', 'deine', 'unser', 'unsere',
}

# Weak German words that also exist in English (only counted alongside other German cues)
WEAK_DE_WORDS = {'die', 'an', 'am', 'in', 'man', 'so', 'um', 'war', 'was', 'hat', 'es', 'sie'}

# Unambiguously English function/high-frequency words (excludes German homographs)
STRICT_EN_WORDS = {
    'the', 'and', 'are', 'were', 'have', 'has', 'had', 'that', 'this', 'these', 'those',
    'with', 'from', 'for', 'they', 'them', 'their', 'there', 'would', 'could', 'should',
    'shall', 'been', 'being', 'which', 'what', 'where', 'when', 'why', 'how', 'about',
    'into', 'through', 'during', 'before', 'after', 'above', 'below', 'between', 'because',
    'while', 'until', 'although', 'though', 'very', 'just', 'only', 'than', 'then', 'some',
    'such', 'each', 'every', 'both', 'few', 'more', 'most', 'other', 'out', 'over', 'under',
    'again', 'further', 'once', 'here', 'your', 'our', 'his', 'her', 'its', 'who', 'whom',
    'whose', 'does', 'did', 'doing', 'done', 'not', 'cannot', 'you', 'she', 'him', 'we',
    'they', 'it', 'is', 'of', 'to', 'by', 'on', 'at', 'as', 'or', 'if', 'but', 'my',
    'yes', 'no', 'please', 'thanks', 'thank', 'hello', 'will', 'can', 'may', 'might',
}

# English words commonly spelled with diaeresis/umlauts that should never trigger German
ENGLISH_UMLAUT_LOANWORDS = {
    'naïve', 'naïvely', 'naïveté', 'coöperate', 'coöperation', 'coördinate',
    'reëlect', 'zoölogy', 'brontë', 'chloë', 'noël', 'über', 'doppelgänger',
    'schadenfreude', 'führers', 'schrödinger', 'gödel', 'möbius', 'müller',
}

ABBREV_RE = re.compile(
    r'\b(?:Dr|Mr|Mrs|Ms|Prof|Jr|Sr|vs|etc|e\.g|i\.e|Inc|Ltd|Corp|No|no|fig|Fig|vol|pg|p|sec|approx|min|max)\.'
)

SENT_SPLIT_RE = re.compile(r'(?<=[.!?؟。])\s+')
CLAUSE_SPLIT_RE = re.compile(r'(?<=[;؛:])\s+')
COMMA_SPLIT_RE = re.compile(r'(?<=[,،])\s+')
PUNCT_PAUSE_RE = re.compile(r'(?<=[,;:!?،؛؟。])\s+|(?<=\.)\s+(?!\d)')


def split_text_into_sentences(text: str) -> List[str]:
    """Split clean text into individual sentence strings."""
    if not text:
        return []
    return [s.strip() for s in SENT_SPLIT_RE.split(text) if s.strip()]


split_into_sentences = split_text_into_sentences


def to_bool(val: str, default: bool = False) -> bool:
    if val is None or val == '':
        return default
    return str(val).strip().lower() in ('yes', 'true', '1', 'on')


def speakable_count(s: str) -> int:
    return sum(1 for ch in s if unicodedata.category(ch)[0] in ('L', 'N'))


_TARGETED_MARKUP_TAG_RE = re.compile(
    r'</?(?:break|speak|prosody|emphasis|say-as|phoneme|sub|voice|lang|mstts:[a-z-]+'
    r'|p|br|div|span|a|img|h[1-6]|ul|ol|li|code|pre|strong|em|b|i|table|tr|td|th|script|style)'
    r'(?:\s+[a-zA-Z_:][\w:.-]*(?:\s*=\s*(?:"[^"]*"|\'[^\']*\'|[^\s"\'=<>`]+))?)*\s*/?>',
    re.IGNORECASE,
)


def apply_adaptive_prosody(text: str) -> str:
    """
    Format parenthetical clauses and bracketed citations with natural punctuation boundaries
    (commas and spacing) so neural speech models inflect and pace aside remarks naturally,
    without injecting raw XML or SSML tags that would otherwise be spoken aloud by Edge TTS.
    """
    if not text:
        return ''

    # Clean targeted HTML/SSML/XML tags while preserving code generics like List<String> or a<b && c>d
    clean = _TARGETED_MARKUP_TAG_RE.sub(' ', text)

    def _wrap_parenthesis(m):
        content = m.group(1).strip()
        if not content or len(content) < 2:
            return m.group(0)
        # Add conversational aside pauses using natural commas around parenthetical clauses
        return f", ({content}), "

    def _wrap_bracket(m):
        content = m.group(1).strip()
        if not content or len(content) < 2:
            return m.group(0)
        return f", [{content}], "

    # Wrap (parentheticals) and [brackets] between 2 and 160 characters
    res = re.sub(r'(?<!,)\s*\(([^()\n]{2,160})\)', _wrap_parenthesis, clean)
    res = re.sub(r'(?<!,)\s*\[([^\[\]\n]{2,160})\]', _wrap_bracket, res)

    # Normalize double punctuation, strip dangling commas before terminal punctuation
    # (prevents ", ." / ", :" / ", ?" artifacts that neural TTS mispronounces)
    res = re.sub(r',\s*,+', ',', res)
    res = re.sub(r',\s*([.!?:;؟])', r'\1', res)
    res = re.sub(r'(^|[.!?:;؟]\s*),\s*', r'\1', res)
    res = re.sub(r'\s*;\s*', '; ', res)
    res = re.sub(r'[ \t]{2,}', ' ', res)
    return res.strip()


def restore_punctuation_for_ocr(text: str) -> str:
    """
    Restore sentence boundaries and punctuation in OCR text.
    Raw OCR often drops periods at line breaks, collapses multiple lines,
    or loses punctuation between clauses. This heuristic pass restores
    natural sentence stops so neural voices pause naturally.
    """
    if not text:
        return ''
    clean_txt = re.sub(r'\s+([,.;:!?])', r'\1', text)
    lines = [ln.strip() for ln in clean_txt.splitlines() if ln.strip()]
    if not lines:
        return ''

    restored_lines = []
    for i, line in enumerate(lines):
        if line and line[0].islower():
            line = line[0].upper() + line[1:]
        if not re.search(r'[.?!:;]$', line):
            if i + 1 < len(lines):
                next_ln = lines[i + 1]
                if re.match(r'^[A-Z0-9\u0621-\u064A\u0671-\u06D3\u00C0-\u017F]', next_ln):
                    line = line + '.'
            else:
                line = line + '.'
        restored_lines.append(line)

    result = ' '.join(restored_lines)
    result = re.sub(r'([.?!])([A-Za-z\u0621-\u064A])', r'\1 \2', result)
    result = re.sub(r'\s{2,}', ' ', result)
    return result.strip()


def get_history_file(config_dir: Optional[str] = None) -> str:
    if config_dir:
        os.makedirs(config_dir, mode=0o700, exist_ok=True)
        return os.path.join(config_dir, 'history.jsonl')
    hdir = os.path.expanduser('~/.local/share/speak-aloud')
    os.makedirs(hdir, mode=0o700, exist_ok=True)
    return os.path.join(hdir, 'history.jsonl')


def record_spoken_history(
    title: str,
    text: str = '',
    lang: str = 'en',
    duration: float = 0.0,
    voice: str = '',
    config_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Append a spoken reading entry to history.jsonl."""
    if not text:
        text = title
        title = 'Untitled Passage'
    entry = {
        'timestamp': datetime.datetime.now().isoformat(timespec='seconds'),
        'title': title or 'Untitled Passage',
        'chars': len(text),
        'words': len(text.split()),
        'lang': lang,
        'voice': voice,
        'duration_est': round(duration if duration > 0 else (len(text) / 15.0), 1),
        'text': text,
    }
    hfile = get_history_file(config_dir)
    try:
        with open(hfile, 'a', encoding='utf-8') as f:
            f.write(json.dumps(entry, ensure_ascii=False) + '\n')
    except Exception:
        pass
    return entry


def load_spoken_history(limit: int = 100, config_dir: Optional[str] = None) -> List[Dict[str, Any]]:
    hfile = get_history_file(config_dir)
    if not os.path.isfile(hfile):
        return []
    records = []
    try:
        with open(hfile, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        records.append(json.loads(line))
                    except Exception:
                        pass
    except Exception:
        return []
    return records[-limit:]


def export_history_as_markdown(out_path: str, config_dir: Optional[str] = None) -> bool:
    records = load_spoken_history(limit=500, config_dir=config_dir)
    if not records:
        return False
    try:
        with open(out_path, 'w', encoding='utf-8') as f:
            f.write('# Speak a Loud — Spoken Reading History\n\n')
            f.write(f'Generated: {datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")}\n\n')
            f.write('| Date / Time | Title | Language | Words | Est. Duration |\n')
            f.write('| :--- | :--- | :--- | :--- | :--- |\n')
            for r in reversed(records):
                ts = r.get('timestamp', '').replace('T', ' ')
                title = (r.get('text') or r.get('title') or 'Untitled')[:40].replace('|', '-')
                lang = r.get('lang', 'en').upper()
                words = r.get('words', len((r.get('text') or '').split()))
                dur = f"{r.get('duration_est', 0)}s"
                f.write(f'| {ts} | {title} | {lang} | {words} | {dur} |\n')
        return True
    except Exception:
        return False


def export_history_as_csv(out_path: str, config_dir: Optional[str] = None) -> bool:
    import csv
    records = load_spoken_history(limit=1000, config_dir=config_dir)
    if not records:
        return False
    try:
        with open(out_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=['Timestamp', 'Language', 'Voice', 'DurationSec', 'WordCount', 'Chars', 'Text'])
            writer.writeheader()
            for r in reversed(records):
                txt = r.get('text') or r.get('title') or ''
                writer.writerow({
                    'Timestamp': r.get('timestamp', ''),
                    'Language': r.get('lang', ''),
                    'Voice': r.get('voice', ''),
                    'DurationSec': r.get('duration_est', 0.0),
                    'WordCount': r.get('words', len(txt.split())),
                    'Chars': r.get('chars', len(txt)),
                    'Text': txt,
                })
        return True
    except Exception:
        return False


def run_doctor_audit(
    fix: bool = False,
    config_dir: Optional[str] = None,
    runtime_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Comprehensive self-check health, socket, and permission audit (`speak.sh --doctor`).
    When `fix=True`, auto-repairs insecure permissions (0700/0600), removes stale dead
    PID/interrupt files, and cleans up orphaned dead UNIX sockets.
    """
    import stat

    cfg_dir = config_dir or CONFIG_DIR
    rdir = runtime_dir or get_runtime_dir()
    uid = os.getuid()
    checks: List[Dict[str, str]] = []
    fixed: List[str] = []

    def _add(name: str, status: str, detail: str) -> None:
        checks.append({'name': name, 'status': status, 'detail': detail})

    # 1. Runtime directory ownership & 0700 permissions
    if not os.path.isdir(rdir):
        if fix:
            try:
                os.makedirs(rdir, mode=0o700, exist_ok=True)
                fixed.append(f'Created {rdir} (0700)')
                _add('runtime_dir', 'ok', f'{rdir} created (0700)')
            except OSError as exc:
                _add('runtime_dir', 'fail', f'Missing and could not create {rdir}: {exc}')
        else:
            _add('runtime_dir', 'fail', f'Missing runtime dir: {rdir}')
    else:
        st = os.stat(rdir)
        perm = stat.S_IMODE(st.st_mode)
        if st.st_uid != uid:
            _add('runtime_dir', 'fail', f'Unexpected owner UID {st.st_uid} != {uid} on {rdir}')
        elif perm & 0o077:
            if fix:
                try:
                    os.chmod(rdir, 0o700)
                    fixed.append(f'Tightened {rdir} permissions {oct(perm)} -> 0o700')
                    _add('runtime_dir', 'ok', f'{rdir} tightened to 0700')
                except OSError as exc:
                    _add('runtime_dir', 'fail', f'Insecure mode {oct(perm)} on {rdir}: {exc}')
            else:
                _add('runtime_dir', 'warn', f'Permissive mode {oct(perm)} on {rdir} (expected 0o700)')
        else:
            _add('runtime_dir', 'ok', f'{rdir} ({oct(perm)})')

    # 2. Config directory & sensitive key file permissions
    if os.path.isdir(cfg_dir):
        st_c = os.stat(cfg_dir)
        perm_c = stat.S_IMODE(st_c.st_mode)
        if perm_c & 0o077:
            if fix:
                try:
                    os.chmod(cfg_dir, 0o700)
                    fixed.append(f'Tightened {cfg_dir} permissions {oct(perm_c)} -> 0o700')
                    _add('config_dir', 'ok', f'{cfg_dir} tightened to 0700')
                except OSError as exc:
                    _add('config_dir', 'warn', f'Could not chmod {cfg_dir}: {exc}')
            else:
                _add('config_dir', 'warn', f'Permissive mode {oct(perm_c)} on {cfg_dir} (expected 0o700)')
        else:
            _add('config_dir', 'ok', f'{cfg_dir} ({oct(perm_c)})')

    key_file = os.path.join(cfg_dir, '.cache_key')
    if os.path.isfile(key_file):
        perm_k = stat.S_IMODE(os.stat(key_file).st_mode)
        if perm_k & 0o077:
            if fix:
                try:
                    os.chmod(key_file, 0o600)
                    fixed.append(f'Tightened {key_file} permissions {oct(perm_k)} -> 0o600')
                    _add('cache_key_perms', 'ok', f'{key_file} tightened to 0600')
                except OSError as exc:
                    _add('cache_key_perms', 'fail', f'Could not chmod {key_file}: {exc}')
            else:
                _add('cache_key_perms', 'fail', f'Insecure mode {oct(perm_k)} on {key_file} (expected 0o600)')
        else:
            _add('cache_key_perms', 'ok', f'{key_file} (0600)')

    # 3. Settings JSON schema integrity
    sjson = os.path.join(cfg_dir, 'settings.json')
    if os.path.isfile(sjson):
        try:
            with open(sjson, 'r', encoding='utf-8') as sf:
                raw_s = json.load(sf)
            if isinstance(raw_s, dict):
                TTSSettingsStore.validate(raw_s)
                _add('settings_schema', 'ok', f'{sjson} valid JSON ({len(raw_s)} keys)')
            else:
                _add('settings_schema', 'fail', f'{sjson} is not a JSON object')
        except Exception as exc:
            _add('settings_schema', 'fail', f'Corrupt {sjson}: {exc}')
    else:
        _add('settings_schema', 'ok', 'Using validated defaults (no custom settings.json yet)')

    # 4. UNIX sockets audit (permissions + liveness / stale socket cleanup)
    for sock_name in ('synth.sock', 'hud.sock', 'mpv.sock'):
        sp = os.path.join(rdir, sock_name)
        if not os.path.exists(sp):
            if sock_name == 'mpv.sock':
                _add(f'socket:{sock_name}', 'ok', 'Not active (idle)')
            else:
                _add(f'socket:{sock_name}', 'warn', f'Not listening ({sp}) — daemon may be stopped')
            continue

        try:
            st_s = os.stat(sp)
            perm_s = stat.S_IMODE(st_s.st_mode)
            alive = False
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
                    probe.settimeout(0.4)
                    probe.connect(sp)
                    alive = True
            except OSError:
                alive = False

            if not alive:
                if fix:
                    try:
                        os.unlink(sp)
                        fixed.append(f'Removed stale dead socket {sp}')
                        _add(f'socket:{sock_name}', 'ok', f'Removed stale dead socket ({sp})')
                    except OSError as exc:
                        _add(f'socket:{sock_name}', 'warn', f'Stale socket could not be removed: {exc}')
                else:
                    _add(f'socket:{sock_name}', 'warn', f'Stale/unresponsive socket ({sp}); run with --fix')
            elif perm_s & 0o077:
                if fix:
                    try:
                        os.chmod(sp, 0o600)
                        fixed.append(f'Tightened {sp} permissions {oct(perm_s)} -> 0o600')
                        _add(f'socket:{sock_name}', 'ok', f'Listening & tightened to 0600')
                    except OSError as exc:
                        _add(f'socket:{sock_name}', 'warn', f'Listening but mode {oct(perm_s)}: {exc}')
                else:
                    _add(f'socket:{sock_name}', 'warn', f'Listening with permissive mode {oct(perm_s)} (expected 0o600)')
            else:
                _add(f'socket:{sock_name}', 'ok', f'Listening ({oct(perm_s)})')
        except OSError as exc:
            _add(f'socket:{sock_name}', 'fail', str(exc))

    # 5. Stale PID / interrupt flag cleanup
    pid_file = os.path.join(rdir, 'pid')
    if os.path.isfile(pid_file):
        try:
            raw_pid = open(pid_file, 'r', encoding='utf-8').read().strip()
            pid_alive = False
            if raw_pid.isdigit():
                try:
                    os.kill(int(raw_pid), 0)
                    pid_alive = True
                except OSError:
                    pid_alive = False
            if not pid_alive:
                if fix:
                    os.unlink(pid_file)
                    fixed.append(f'Removed stale PID file ({raw_pid})')
                    _add('stale_pid', 'ok', f'Cleaned stale PID file ({raw_pid})')
                else:
                    _add('stale_pid', 'warn', f'Stale PID file points to dead process {raw_pid}; run with --fix')
            else:
                _add('stale_pid', 'ok', f'Active speak.sh PID {raw_pid}')
        except OSError as exc:
            _add('stale_pid', 'warn', str(exc))
    else:
        _add('stale_pid', 'ok', 'No stale PID file')

    int_file = os.path.join(rdir, 'interrupt')
    if os.path.isfile(int_file):
        if fix:
            try:
                os.unlink(int_file)
                fixed.append('Cleared leftover interrupt flag')
                _add('interrupt_flag', 'ok', 'Cleared leftover interrupt flag')
            except OSError as exc:
                _add('interrupt_flag', 'warn', str(exc))
        else:
            _add('interrupt_flag', 'warn', f'Leftover interrupt flag at {int_file}; run with --fix')
    else:
        _add('interrupt_flag', 'ok', 'Clean')

    # 6. Core binary & audio engine availability
    for bin_name, required in (('mpv', True), ('python3', True), ('ffmpeg', False), ('socat', False), ('espeak-ng', False)):
        found = shutil.which(bin_name)
        if found:
            _add(f'bin:{bin_name}', 'ok', found)
        elif required:
            _add(f'bin:{bin_name}', 'fail', f'Required binary missing from PATH: {bin_name}')
        else:
            _add(f'bin:{bin_name}', 'warn', f'Optional helper missing: {bin_name}')

    # 7. Audio server sink check
    if shutil.which('wpctl') or shutil.which('pactl'):
        _add('audio_server', 'ok', 'PipeWire/PulseAudio CLI available')
    else:
        _add('audio_server', 'warn', 'Neither wpctl nor pactl found in PATH')

    # 8. Single-process in-process libmpv2 health & stray external mpv check
    import ctypes.util
    libmpv_path = ctypes.util.find_library('mpv')
    marker_file = os.path.join(rdir, 'inprocess_engine')
    inproc_pid = None
    if os.path.isfile(marker_file):
        try:
            raw_mp = open(marker_file, 'r', encoding='utf-8').read().strip()
            if raw_mp.isdigit():
                os.kill(int(raw_mp), 0)
                inproc_pid = int(raw_mp)
        except OSError:
            inproc_pid = None
    if not libmpv_path:
        _add('libmpv2_engine', 'warn', 'libmpv2 not installed (falling back to external mpv subprocess)')
    elif inproc_pid is not None:
        _add('libmpv2_engine', 'ok', f'In-process libmpv2 active in tts-daemon (PID {inproc_pid})')
    else:
        _add('libmpv2_engine', 'warn', f'{libmpv_path} installed, but in-process engine not active (daemon stopped?)')

    mpv_sock_needle = f'--input-ipc-server={os.path.join(rdir, "mpv.sock")}'.encode('utf-8')
    stray_mpv_pids: List[int] = []
    try:
        for entry in os.listdir('/proc'):
            if not entry.isdigit():
                continue
            try:
                if mpv_sock_needle in open(f'/proc/{entry}/cmdline', 'rb').read():
                    stray_mpv_pids.append(int(entry))
            except OSError:
                continue
    except OSError:
        pass
    if stray_mpv_pids:
        _add('stray_mpv', 'warn', f'External mpv process(es) running on TTS socket: {stray_mpv_pids}')
    else:
        _add('stray_mpv', 'ok', 'Zero stray external mpv processes')

    # 9. Desktop icons (SVG + all 6 PNG sizes in hicolor)
    hicolor = os.path.expanduser('~/.local/share/icons/hicolor')
    expected_icons = [os.path.join(hicolor, 'scalable', 'apps', 'speak-aloud.svg')] + [
        os.path.join(hicolor, f'{sz}x{sz}', 'apps', 'speak-aloud.png')
        for sz in (16, 32, 48, 64, 128, 256)
    ]
    missing_icons = [p for p in expected_icons if not os.path.isfile(p)]
    if missing_icons:
        _add('desktop_icons', 'warn', f'Missing {len(missing_icons)} icon file(s) in hicolor (re-run install.sh)')
    else:
        _add('desktop_icons', 'ok', 'SVG + all 6 PNG sizes (16..256px) installed in hicolor')

    # 10. Playback speed consistency & compounding check
    try:
        st_store = TTSSettingsStore(config_dir=cfg_dir)
        st = st_store.load()
        g_spd = _parse_float_clamped(st.get('global_speed'), 0.5, 3.0, 1.0)
        s_lock = _norm_yes_no(st.get('speed_lock'), True) == 'yes'
        divergent = [
            lk for lk in ('en', 'ar', 'de')
            if abs(_parse_float_clamped(st.get(f'speed_{lk}'), 0.5, 3.0, g_spd) - g_spd) > 0.01
        ]
        nonzero_rates = [
            f'rate_{lk}={st.get(f"rate_{lk}", "+0%")}'
            for lk in ('en', 'ar', 'de')
            if _parse_rate_int(st.get(f'rate_{lk}', '+0%'), 0) != 0
        ]
        if s_lock and divergent:
            if fix:
                patch = {f'speed_{lk}': f'{g_spd:g}' for lk in divergent}
                patch['speed_lock'] = 'yes'
                st_store.save(patch)
                fixed.append(f'Synced {", ".join(f"speed_{lk}" for lk in divergent)} to global_speed={g_spd:g}x')
                _add('speed_consistency', 'ok', f'Synced per-language speeds to {g_spd:g}x (speed_lock=yes)')
            else:
                _add(
                    'speed_consistency',
                    'warn',
                    f'speed_lock=yes but {", ".join(f"speed_{lk}" for lk in divergent)} diverge from global_speed={g_spd:g}x (run --fix)',
                )
        elif nonzero_rates and abs(g_spd - 1.0) > 0.01:
            _add(
                'speed_consistency',
                'warn',
                f'Non-zero synthesis rate ({", ".join(nonzero_rates)}) compounds with global_speed={g_spd:g}x',
            )
        else:
            lock_txt = 'locked' if s_lock else 'per-language'
            _add('speed_consistency', 'ok', f'Playback speed consistent at {g_spd:g}x ({lock_txt})')
    except Exception as exc:
        _add('speed_consistency', 'warn', f'Could not audit speed settings: {exc}')

    fail_cnt = sum(1 for c in checks if c['status'] == 'fail')
    warn_cnt = sum(1 for c in checks if c['status'] == 'warn')
    return {
        'ok': fail_cnt == 0,
        'fails': fail_cnt,
        'warnings': warn_cnt,
        'fixed': fixed,
        'checks': checks,
    }


def list_active_tts_audio_instances(runtime_dir: Optional[str] = None) -> List[Dict[str, Any]]:
    """Return live Speak a Loud audio instances (in-process libmpv2, external mpv, and speak.sh)."""
    rdir = runtime_dir or get_runtime_dir()
    instances: List[Dict[str, Any]] = []

    status_txt = 'IDLE'
    status_path = os.path.join(rdir, 'status')
    if os.path.isfile(status_path):
        try:
            with open(status_path, 'r', encoding='utf-8') as sf:
                status_txt = (sf.read().strip() or 'IDLE').upper()
        except OSError:
            pass

    # 1. In-process libmpv2 engine inside tts-daemon
    inproc_path = os.path.join(rdir, 'inprocess_engine')
    if os.path.isfile(inproc_path):
        try:
            pid = int(open(inproc_path, 'r', encoding='utf-8').read().strip())
            if pid > 0 and os.path.isdir(f'/proc/{pid}'):
                instances.append({
                    'kind': 'libmpv2',
                    'pid': pid,
                    'state': status_txt,
                    'label': f'In-process libmpv2 (PID {pid}) · {status_txt}',
                })
        except (OSError, ValueError):
            pass

    # 2. Scan /proc for external mpv/tts-mpv bound to this runtime socket and active speak.sh workers
    mpv_needle = os.path.join(rdir, 'mpv.sock').encode('utf-8', errors='ignore')
    seen_pids = {it['pid'] for it in instances}
    try:
        for entry in os.listdir('/proc'):
            if not entry.isdigit():
                continue
            pid = int(entry)
            if pid in seen_pids or pid == os.getpid():
                continue
            try:
                raw_cmd = open(f'/proc/{pid}/cmdline', 'rb').read()
            except OSError:
                continue
            if not raw_cmd:
                continue
            if mpv_needle in raw_cmd and (b'mpv' in raw_cmd):
                instances.append({
                    'kind': 'mpv',
                    'pid': pid,
                    'state': 'PLAYING',
                    'label': f'External mpv (PID {pid})',
                })
                seen_pids.add(pid)
            elif b'speak.sh' in raw_cmd and b'speak-stop.sh' not in raw_cmd:
                instances.append({
                    'kind': 'speak.sh',
                    'pid': pid,
                    'state': status_txt,
                    'label': f'Speech pipeline speak.sh (PID {pid})',
                })
                seen_pids.add(pid)
    except OSError:
        pass

    return instances


def collect_debug_snapshot(
    tail_lines: int = 60,
    config_dir: Optional[str] = None,
    runtime_dir: Optional[str] = None,
    log_dir: Optional[str] = None,
) -> str:
    """Build a paste-ready, metadata-only forensic debug bundle (doctor + instances + recent logs)."""
    cdir = config_dir or CONFIG_DIR
    rdir = runtime_dir or get_runtime_dir()
    ldir = log_dir or os.path.join(
        os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share'),
        'speak-aloud',
    )
    n = max(10, min(500, int(tail_lines or 60)))

    def _tail_file(path: str, limit: int) -> str:
        if not os.path.isfile(path):
            return f'(not found: {path})'
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as fh:
                lines = fh.readlines()
            if not lines:
                return '(empty)'
            return ''.join(lines[-limit:]).rstrip('\n')
        except OSError as exc:
            return f'(unreadable: {exc})'

    parts: List[str] = [
        f'=== Speak a Loud Debug Snapshot ({datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")}) ===',
        '',
        format_doctor_report(run_doctor_audit(fix=False, config_dir=cdir, runtime_dir=rdir)),
        '',
        '=== Active Audio Instances ===',
    ]
    try:
        insts = list_active_tts_audio_instances(rdir)
        if insts:
            for item in insts:
                parts.append(f"  - {item['label']}")
        else:
            parts.append('  (none running)')
    except Exception as exc:
        parts.append(f'  (error listing instances: {exc})')

    daemon_log = os.path.join(ldir, 'daemon.log')
    speak_log = os.path.join(rdir, 'speak-debug.log')
    parts.extend([
        '',
        f'=== daemon.log (last {n} lines) ===',
        _tail_file(daemon_log, n),
        '',
        f'=== speak-debug.log (last {n} lines) ===',
        _tail_file(speak_log, n),
    ])
    return '\n'.join(parts)


def format_doctor_report(audit: Dict[str, Any]) -> str:
    """Format `run_doctor_audit()` results into a crisp human-readable CLI report."""
    sym_map = {'ok': '✓', 'warn': '!', 'fail': '✗'}
    lines = [
        '=== Speak a Loud Health & Security Audit (Doctor) ===',
        f"Overall: {'HEALTHY' if audit.get('ok') else 'ISSUES FOUND'} "
        f"(fails={audit.get('fails', 0)}, warnings={audit.get('warnings', 0)})",
        '',
    ]
    for chk in audit.get('checks', []):
        sym = sym_map.get(chk['status'], '?')
        lines.append(f"  [{sym}] {chk['name']:<20} {chk['detail']}")
    if audit.get('fixed'):
        lines.append('')
        lines.append('Auto-Repaired:')
        for item in audit['fixed']:
            lines.append(f'  • {item}')
    return '\n'.join(lines)


def generate_system_diagnostics(config_dir: Optional[str] = None) -> str:
    """Generate a comprehensive health and diagnostics report for Speak a Loud."""
    lines = []
    lines.append("=== Speak a Loud Universal — System Diagnostics ===")
    lines.append(f"Generated at: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"Platform: {sys.platform} | Python: {sys.version.split()[0]}")
    lines.append(f"Runtime Dir: {get_runtime_dir()} (Exists: {os.path.isdir(get_runtime_dir())})")

    # 1. Systemd Daemon Service Status
    try:
        proc = subprocess.run(
            ['systemctl', '--user', 'is-active', 'speak-aloud-daemon.service'],
            capture_output=True, text=True, timeout=2.0
        )
        daemon_active = proc.stdout.strip()
    except Exception as e:
        daemon_active = f"unknown ({e})"
    lines.append(f"Daemon Service: {daemon_active}")

    # 2. Synthesis Worker Socket Ping
    sock_path = get_synth_socket_path()
    sock_status = "unavailable"
    if os.path.exists(sock_path):
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(1.5)
                s.connect(sock_path)
                s.sendall(b'{"action":"ping"}\n')
                resp = s.recv(1024).decode('utf-8')
                sock_status = f"active ({resp.strip()})"
        except Exception as e:
            sock_status = f"socket error ({e})"
    lines.append(f"Synth Worker Socket: {sock_status}")

    # 3. Audio Drivers & Default Sink
    audio_info = "unknown"
    if shutil.which('wpctl'):
        try:
            res = subprocess.run(['wpctl', 'status'], capture_output=True, text=True, timeout=2.0)
            audio_info = "PipeWire active"
            for ln in res.stdout.splitlines():
                if '*' in ln and ('Sink' in ln or 'Audio' in ln):
                    audio_info += f" | Default: {ln.strip()}"
                    break
        except Exception:
            pass
    elif shutil.which('pactl'):
        try:
            res = subprocess.run(['pactl', 'info'], capture_output=True, text=True, timeout=2.0)
            for ln in res.stdout.splitlines():
                if 'Server Name:' in ln or 'Default Sink:' in ln:
                    audio_info += f" | {ln.strip()}"
        except Exception:
            pass
    lines.append(f"Audio Server: {audio_info}")

    # 4. Neural Voices & Fallback Engines
    edge_available = "unavailable"
    try:
        candidates = glob.glob(os.path.expanduser('~/.local/share/pipx/venvs/edge-tts/lib/python*/site-packages'))
        for sp in sorted(candidates, reverse=True):
            if sp not in sys.path:
                sys.path.insert(0, sp)
        import edge_tts
        edge_available = f"installed ({getattr(edge_tts, '__version__', 'ready')})"
    except Exception as e:
        edge_available = f"import error: {e}"
    lines.append(f"Edge TTS: {edge_available}")

    piper_bin = shutil.which('piper') or shutil.which('piper-tts') or os.path.expanduser('~/.local/bin/piper')
    lines.append(f"Piper Neural: {'found at ' + piper_bin if os.path.isfile(str(piper_bin)) else 'not installed (sudo apt install piper-tts)'}")
    lines.append(f"eSpeak-NG: {'installed' if shutil.which('espeak-ng') else 'not installed'}")
    lines.append(f"mpv Player: {'installed' if shutil.which('mpv') else 'not installed'}")
    lines.append(f"Tesseract OCR: {'installed' if shutil.which('tesseract') else 'not installed'}")

    # 5. Network Connectivity
    net_file = os.path.join(get_runtime_dir(), 'network_state')
    net_state = "online"
    if os.path.isfile(net_file):
        try:
            with open(net_file, 'r', encoding='utf-8') as f:
                net_state = f.read().strip() or "online"
        except Exception:
            pass
    lines.append(f"Network State: {net_state}")

    # 6. Audio Cache Size
    cache_dir = os.path.expanduser('~/.cache/speak-aloud')
    cache_cnt = len(glob.glob(os.path.join(cache_dir, '*.mp3'))) if os.path.isdir(cache_dir) else 0
    cache_mb = round(sum(os.path.getsize(f) for f in glob.glob(os.path.join(cache_dir, '*'))) / (1024 * 1024), 2) if os.path.isdir(cache_dir) else 0.0
    lines.append(f"Audio Cache: {cache_cnt} files (~{cache_mb} MB)")
    lines.append("==================================================")
    return "\n".join(lines)


_INLINE_NUM_CITATION_RE = re.compile(r'\s*\[\s*\d+(?:\s*[-–—,]\s*\d+)*\s*\]')
_INLINE_AUTHOR_YEAR_CITATION_RE = re.compile(
    r'\s*\(\s*[A-Z][A-Za-z\u00C0-\u024F\'-]+'
    r'(?:\s+(?:et\s+al\.?|&|and)\s+[A-Z][A-Za-z\u00C0-\u024F\'-]+|\s+et\s+al\.?)?'
    r'(?:,\s*|\s+)\d{4}[a-z]?'
    r'(?:\s*;\s*[A-Z][A-Za-z\u00C0-\u024F\'-]+'
    r'(?:\s+(?:et\s+al\.?|&|and)\s+[A-Z][A-Za-z\u00C0-\u024F\'-]+|\s+et\s+al\.?)?'
    r'(?:,\s*|\s+)\d{4}[a-z]?)*\s*\)'
)
_FOOTNOTE_CAPTION_LINE_RE = re.compile(
    r'(?im)^\s*(?:(?:Figure|Fig\.?|Table|Tab\.?)\s+\d+[a-zA-Z]?\s*[:.\-–—]?.*|Footnote(?:\s+\d+)?\s*[:.\-–—]?.*)$'
)


def clean_and_filter_text(
    text: str,
    filter_markdown: bool = True,
    filter_urls: bool = True,
    filter_code: bool = False,
    replace_symbols: bool = True,
    use_lexicon: bool = True,
    lexicon: Optional[Dict[str, str]] = None,
    max_chars: int = 20000,
    adaptive_prosody: bool = False,
    restore_ocr_punct: bool = False,
    skip_citations: bool = False,
    skip_footnotes_captions: bool = False,
    code_block_mode: Optional[str] = None,
) -> str:
    """Clean control characters, markdown formatting, URLs, technical symbols, and lexicon aliases."""
    if not text:
        return ''

    if restore_ocr_punct:
        text = restore_punctuation_for_ocr(text)

    # 1. Strip ASCII control chars & Unicode bidi marks
    text = CTRL_CHARS_RE.sub('', text)
    text = text.translate(BIDI_TRANSLATE)

    eff_code_mode = (code_block_mode or '').strip().lower()
    if eff_code_mode not in ('read', 'announce', 'skip'):
        eff_code_mode = 'skip' if filter_code else 'read'

    if filter_markdown:
        # Strip YAML frontmatter
        text = re.sub(r'^(?:---|\.\.\.)\n[\s\S]*?\n(?:---|\.\.\.)\n?', '', text)
        # Strip HTML & Obsidian comments
        text = re.sub(r'<!--[\s\S]*?-->', ' ', text)
        text = re.sub(r'%%[\s\S]*?%%', ' ', text)
        # Fenced code blocks
        if eff_code_mode == 'skip':
            text = re.sub(r'```[\s\S]*?```', ' ', text)
        elif eff_code_mode == 'announce':
            text = re.sub(r'```[\s\S]*?```', '\nCode block.\n', text)
        else:
            text = re.sub(r'```[a-zA-Z0-9_-]*\n?', ' ', text)
        # Inline code backticks
        text = text.replace('`', '')
        # Images ![alt](url) -> alt
        text = re.sub(r'!\[([^\]]*)\]\([^)]+\)', r'\1', text)
        # Markdown links [label](url) -> label
        text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
        # Obsidian wikilinks [[target|label]] -> label, [[target]] -> target
        text = re.sub(r'\[\[([^\]|]+)\|([^\]]+)\]\]', r'\2', text)
        text = re.sub(r'\[\[([^\]]+)\]\]', r'\1', text)
        # Strip all HTML and XML markup tags completely so TTS engines never speak markup aloud
        text = re.sub(r'<break[^>]*>', ', ', text)
        text = re.sub(r'</?[a-zA-Z][a-zA-Z0-9_:-]*(?:\s+[^>]*)?>', ' ', text)
        # Strip Markdown table separator lines
        text = re.sub(r'(?m)^\s*\|?[\s:-]+\|[\s|:-]*$', '', text)
        text = text.replace('|', ' , ')
        # Strip heading markers, blockquotes, bold/italic/strikethrough
        text = re.sub(r'(?m)^\s*#{1,6}\s+', '', text)
        text = re.sub(r'(?m)^\s*>\s+', '', text)
        text = re.sub(r'(\*\*|__|~~)', '', text)
        text = re.sub(r'(?<!\w)\*([^\s*][^*]*?)\*(?!\w)', r'\1', text)
    elif eff_code_mode == 'skip':
        text = re.sub(r'```[\s\S]*?```', ' ', text)
    elif eff_code_mode == 'announce':
        text = re.sub(r'```[\s\S]*?```', '\nCode block.\n', text)

    if skip_footnotes_captions:
        text = _FOOTNOTE_CAPTION_LINE_RE.sub('', text)

    if skip_citations:
        text = _INLINE_NUM_CITATION_RE.sub('', text)
        text = _INLINE_AUTHOR_YEAR_CITATION_RE.sub('', text)

    if filter_urls:
        text = re.sub(r'https?://\S+', ' ', text)
        text = re.sub(r'www\.\S+', ' ', text)

    if replace_symbols:
        # Dimension / multiplication between numbers: 320 x 240 -> 320 by 240
        text = re.sub(r'(\d)\s*[×x]\s*(\d)', r'\1 by \2', text)
        # Comparison and math symbols
        text = re.sub(r'(\w)\s*(?:>=|≥)\s*(\w)', r'\1 greater than or equal to \2', text)
        text = re.sub(r'(\w)\s*(?:<=|≤)\s*(\w)', r'\1 less than or equal to \2', text)
        text = re.sub(r'(\w)\s*(?:!=|≠)\s*(\w)', r'\1 not equal to \2', text)
        text = text.replace('≈', ' approximately ')
        text = re.sub(r'~(?=\d)', ' approximately ', text)
        text = text.replace('→', ' to ').replace('->', ' to ')
        text = text.replace('←', ' from ').replace('<-', ' from ')

    if use_lexicon:
        text = apply_lexicon(text, lexicon=lexicon)

    if adaptive_prosody:
        text = apply_adaptive_prosody(text)

    # Normalize bullets and list items cleanly without creating orphan leading periods (". Item")
    text = re.sub(r'(?m)^\s*[•◦▪▸►●○]\s*', '', text)
    text = re.sub(r'(?<=\w)\s*[•◦▪▸►●○]\s*', '. ', text)
    text = re.sub(r'[•◦▪▸►●○]', ' ', text)
    text = re.sub(r'(?m)^\s*[-*+]\s+', '', text)

    # Convert line breaks smartly:
    # - Preserve blank lines as paragraph breaks (\n\n)
    # - Join soft-wrapped mid-sentence lines (next line starts lowercase) with a space instead of fake '.'
    # - Do NOT append '.' when line already ends with terminal punctuation before closing quote/bracket
    raw_lines = text.splitlines()
    lines = []
    for idx_l, raw_line in enumerate(raw_lines):
        line = raw_line.strip()
        if not line:
            lines.append('\n\n')
            continue
        stripped_end = line.rstrip('"\')]}»”’')
        ends_with_punct = bool(stripped_end) and (stripped_end[-1] in '.!?;:،؛؟。>')
        if not ends_with_punct:
            # Peek next non-empty line to detect soft-wrapped continuation
            next_is_continuation = False
            if idx_l + 1 < len(raw_lines):
                nxt = raw_lines[idx_l + 1].strip()
                if nxt and nxt[0].islower():
                    next_is_continuation = True
            if not next_is_continuation:
                line = line + '.'
        lines.append(line)

    text = ' '.join(lines)
    text = re.sub(r'\s*\n\s*\n\s*', '\n\n', text)

    # Final punctuation hygiene: remove orphan periods / dangling commas / double dots that TTS glitches on
    text = re.sub(r',\s*([.!?;:؟])', r'\1', text)
    text = re.sub(r'(?<!\.)\.\.(?!\.)', '.', text)
    text = re.sub(r'\s+([.,!?;:؟])', r'\1', text)
    text = re.sub(r'(?m)^\s*\.\s+', '', text)
    text = re.sub(r'([!?])\1+', r'\1', text)
    text = re.sub(r'[ \t]{2,}', ' ', text).strip()

    if len(text) > max_chars:
        text = text[:max_chars]

    return text


clean_text_for_tts = clean_and_filter_text


def condense_or_summarize_text(raw_text: str, max_sentences: int = 5) -> str:
    """
    Summarize long documents or articles before speech synthesis.
    Attempts local Ollama API (localhost:11434) if running, with a smart
    extractive sentence-frequency summarizer fallback for 100% offline usage.
    """
    if not raw_text or len(raw_text.strip()) < 150:
        return raw_text

    text = raw_text.strip()

    # Fast path: Try local Ollama if responding
    try:
        import urllib.request
        ollama_url = 'http://127.0.0.1:11434/api/generate'
        prompt = (
            "Summarize the following text into 3-5 concise, natural spoken sentences "
            "suitable for text-to-speech. Return ONLY the spoken summary text without bullet points or preamble:\n\n"
            + text[:8000]
        )
        payload = json.dumps({
            'model': 'llama3.2',
            'prompt': prompt,
            'stream': False,
        }).encode('utf-8')
        req = urllib.request.Request(ollama_url, data=payload, headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=3.5) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            summary = data.get('response', '').strip()
            if summary and len(summary) > 40:
                return summary
    except Exception:
        pass

    # High-accuracy offline extractive summarizer fallback (Word frequency scoring)
    try:
        from collections import Counter
        sentences = split_text_into_sentences(text)
        if len(sentences) <= max_sentences:
            return text

        words = re.findall(r'\b[a-zA-Z\u00C0-\u024F\u0600-\u06FF]{3,}\b', text.lower())
        stop_words = {
            'the', 'and', 'for', 'that', 'this', 'with', 'from', 'have', 'were', 'which',
            'they', 'their', 'about', 'there', 'been', 'would', 'could', 'should', 'der',
            'die', 'das', 'und', 'mit', 'von', 'eine', 'einer', 'einem', 'einen', 'oder',
            'aber', 'wurde', 'haben', 'werden', 'sind', 'auch', 'dass', 'nicht', 'nach',
        }
        filtered = [w for w in words if w not in stop_words]
        if not filtered:
            return ' '.join(sentences[:max_sentences])

        freq = Counter(filtered)
        max_freq = max(freq.values())
        norm_freq = {k: v / max_freq for k, v in freq.items()}

        scores = []
        for idx, s in enumerate(sentences):
            s_words = re.findall(r'\b[a-zA-Z\u00C0-\u024F\u0600-\u06FF]{3,}\b', s.lower())
            if not s_words:
                continue
            raw_score = sum(norm_freq.get(w, 0.0) for w in s_words) / len(s_words)
            pos_bonus = 1.3 if idx == 0 else (1.15 if idx < 3 else 1.0)
            scores.append((raw_score * pos_bonus, idx, s))

        scores.sort(key=lambda x: x[0], reverse=True)
        top = scores[:max_sentences]
        top.sort(key=lambda x: x[1])
        return ' '.join(s for _, _, s in top)
    except Exception:
        return text


def _has_umlaut(text: str) -> bool:
    return bool(GERMAN_CHARS_RE.search(text))


def _analyze_latin_sentence(sent: str) -> Dict[str, Any]:
    """Extract lexical & orthographic signals for EN vs DE classification."""
    alpha_words = re.findall(r'[^\W\d_]+', sent, flags=re.UNICODE)
    lower_words = [w.lower() for w in alpha_words]
    total = len(lower_words)
    de_hits = sum(1 for w in lower_words if w in FALLBACK_DE_WORDS)
    weak_de_hits = sum(1 for w in lower_words if w in WEAK_DE_WORDS)
    en_hits = sum(1 for w in lower_words if w in STRICT_EN_WORDS)
    umlaut_words = sum(
        1 for w in lower_words
        if GERMAN_CHARS_RE.search(w) and w not in ENGLISH_UMLAUT_LOANWORDS
    )
    return {
        'total': total,
        'de_hits': de_hits,
        'weak_de_hits': weak_de_hits,
        'en_hits': en_hits,
        'umlaut_words': umlaut_words,
    }


def _fallback_detect(text: str, default_lang: str = 'en') -> str:
    sig = _analyze_latin_sentence(text)
    total = sig['total']
    if total == 0:
        return default_lang
    de_hits = sig['de_hits']
    weak_de = sig['weak_de_hits']
    en_hits = sig['en_hits']
    umlaut_w = sig['umlaut_words']

    # Clear English grammatical dominance always stays English, even with borrowed German terms
    if en_hits >= 2 and en_hits > de_hits * 1.5:
        return 'en'
    if en_hits >= 1 and de_hits == 0 and (umlaut_w == 0 or total >= 4):
        return 'en'

    # Strong German evidence
    if de_hits >= 2 and de_hits > en_hits:
        return 'de'
    if de_hits >= 1 and en_hits == 0 and (de_hits + weak_de >= 1):
        return 'de'
    if umlaut_w >= 1 and en_hits == 0:
        # Short pure-umlaut German fragment (e.g. "Schönen Abend", "Straße")
        if total <= 3 or umlaut_w >= 2 or (de_hits + weak_de) >= 1:
            return 'de'
    return default_lang


_INLINE_QUOTE_RE = re.compile(
    r'"([^"\n]{8,})"|„([^“"\n]{8,})[“"]|“([^”\n]{8,})”|«([^»\n]{8,})»'
)


def _detect_contrasting_quote_lang(host_lang: str, inner_text: str) -> Optional[str]:
    """Return contrasting language ('de' or 'en') if a quoted span has >=3 words and
    strong lexical evidence of the opposite language; returns None for short or same-lang quotes."""
    sig = _analyze_latin_sentence(inner_text)
    if sig['total'] < 3:
        return None
    if host_lang == 'en':
        if sig['en_hits'] == 0 and (
            sig['de_hits'] >= 2
            or (sig['de_hits'] >= 1 and (sig['umlaut_words'] >= 1 or sig['weak_de_hits'] >= 1))
        ):
            return 'de'
    elif host_lang == 'de':
        if sig['de_hits'] == 0 and sig['umlaut_words'] == 0 and sig['en_hits'] >= 2:
            return 'en'
    return None


def _split_inline_bilingual_quotes(host_lang: str, sent: str) -> List[tuple]:
    """Split explicit multi-word foreign quotes (>=3 words) out of a host sentence so
    quoted German/English clauses are spoken natively while single foreign words stay in host voice."""
    if host_lang not in ('en', 'de'):
        return [(host_lang, sent)]
    matches = list(_INLINE_QUOTE_RE.finditer(sent))
    if not matches:
        return [(host_lang, sent)]

    pieces: List[tuple] = []
    cursor = 0
    found_switch = False
    for m in matches:
        inner = next((g for g in m.groups() if g is not None), '').strip()
        q_lang = _detect_contrasting_quote_lang(host_lang, inner)
        if not q_lang:
            continue
        found_switch = True
        prefix = sent[cursor:m.start()].strip(' ,;:-')
        if prefix and speakable_count(prefix) >= 2:
            pieces.append((host_lang, prefix))
        if inner and speakable_count(inner) >= 2:
            pieces.append((q_lang, inner))
        cursor = m.end()

    if not found_switch:
        return [(host_lang, sent)]

    tail = sent[cursor:].strip(' ,;:-')
    if tail and speakable_count(tail) >= 2:
        pieces.append((host_lang, tail))
    return pieces if pieces else [(host_lang, sent)]


def classify_non_arabic_block(chunk: str):
    """
    Classify non-Arabic sentences as English ('en') or German ('de') using balanced
    multi-signal scoring (strict function-word ratios, umlaut density, langdetect
    probabilities, and block-level context smoothing) so a single German word or
    umlaut inside an English sentence never flips the entire sentence to German,
    while explicit multi-word foreign quotes (>=3 words) switch naturally.
    """
    chunk = chunk.strip()
    if not chunk:
        return []

    paragraphs = [p.strip() for p in re.split(r'\n{2,}', chunk) if p.strip()]
    if not paragraphs:
        paragraphs = [chunk]

    sentences_with_para = []
    for para_idx, para in enumerate(paragraphs):
        para_sents = [s.strip() for s in SENT_SPLIT_RE.split(para) if s.strip()]
        if not para_sents:
            para_sents = [para]
        for s in para_sents:
            sentences_with_para.append((para_idx, s))

    # Pass 1: Score each sentence independently with confidence tags ('strong' vs 'weak')
    scored = []
    for para_idx, sent in sentences_with_para:
        # When evaluating host-sentence language, ignore multi-word quoted spans if enough
        # host text exists outside quotes so a long German quote doesn't flip the English host.
        eval_text = sent
        if _INLINE_QUOTE_RE.search(sent):
            stripped_host = re.sub(r'\s+', ' ', _INLINE_QUOTE_RE.sub(' ', sent)).strip()
            if len(re.findall(r'[^\W\d_]+', stripped_host, flags=re.UNICODE)) >= 3:
                eval_text = stripped_host

        sig = _analyze_latin_sentence(eval_text)
        total = sig['total']
        de_hits = sig['de_hits']
        weak_de = sig['weak_de_hits']
        en_hits = sig['en_hits']
        umlaut_w = sig['umlaut_words']

        if total == 0:
            # Keep pure digit/punctuation tokens separate so Pass 3 can attach
            # numbers (e.g. "2026.") directly to adjacent Arabic runs.
            scored.append(('non_letter', 'en', sent, para_idx))
            continue

        # Rule 1: Strong English lexical dominance (prevents 1-2 German words/names
        # like "Schrödinger", "München", "über", "Straße" from flipping an English sentence)
        if total >= 4 and en_hits >= 2 and en_hits >= (de_hits * 2) and (de_hits == 0 or en_hits >= de_hits + 2):
            scored.append(('strong', 'en', sent, para_idx))
            continue

        # Rule 2: Strong German lexical dominance (even if sentence contains English tech terms)
        if total >= 4 and de_hits >= 2 and de_hits >= (en_hits * 2) and (en_hits == 0 or de_hits >= en_hits + 2):
            scored.append(('strong', 'de', sent, para_idx))
            continue

        # Rule 3: Short sentences (< 4 words)
        if total < 4:
            if en_hits > 0 and de_hits == 0:
                scored.append(('strong', 'en', sent, para_idx))
            elif de_hits > 0 and en_hits == 0:
                scored.append(('strong', 'de', sent, para_idx))
            elif umlaut_w >= 1 and en_hits == 0:
                # Single umlaut word with no English cues: weak DE if 1 word, strong DE if 2+ words/umlauts
                conf = 'strong' if (umlaut_w >= 2 or (de_hits + weak_de) >= 1 or total >= 2) else 'weak'
                scored.append((conf, 'de', sent, para_idx))
            else:
                scored.append(('neutral', 'en', sent, para_idx))
            continue

        # Rule 4: Full sentence (>= 4 words) with mixed/subtle signals -> combine langdetect + lexical evidence
        de_prob = 0.0
        en_prob = 0.0
        try:
            from langdetect import DetectorFactory, detect_langs
            DetectorFactory.seed = 0
            probs = detect_langs(eval_text)
            de_prob = next((p.prob for p in probs if p.lang == 'de'), 0.0)
            en_prob = next((p.prob for p in probs if p.lang == 'en'), 0.0)
        except Exception:
            fb = _fallback_detect(eval_text)
            scored.append(('weak', fb, sent, para_idx))
            continue

        # Compute balanced German vs English composite score
        umlaut_ratio = umlaut_w / float(max(1, total))
        # A single umlaut in a long English sentence is NOT German unless supported by DE grammar/langdetect
        has_de_grammar = (de_hits >= 1) or (de_hits == 0 and weak_de >= 2 and en_hits == 0)
        if en_hits >= 2 and en_hits > de_hits and de_prob < 0.85:
            scored.append(('strong', 'en', sent, para_idx))
        elif de_prob >= 0.75 and (has_de_grammar or umlaut_w >= 2) and en_hits <= de_hits:
            scored.append(('strong', 'de', sent, para_idx))
        elif de_prob >= 0.55 and de_hits >= 1 and umlaut_w >= 1 and en_hits == 0:
            scored.append(('strong', 'de', sent, para_idx))
        elif umlaut_ratio >= 0.35 and en_hits == 0 and en_prob < 0.50:
            scored.append(('strong', 'de', sent, para_idx))
        elif en_prob >= 0.65 and de_hits == 0:
            scored.append(('strong', 'en', sent, para_idx))
        else:
            # Ambiguous sentence -> lean on lexical balance
            if de_hits > en_hits and de_prob >= 0.45:
                scored.append(('weak', 'de', sent, para_idx))
            elif en_hits > de_hits:
                scored.append(('weak', 'en', sent, para_idx))
            else:
                scored.append(('neutral', 'de' if (de_prob > en_prob and has_de_grammar) else 'en', sent, para_idx))

    # Pass 2: Block-level context smoothing so neutral/single-word fragments
    # inherit the dominant language of surrounding sentences instead of flickering.
    strong_en = sum(1 for c, l, _, _ in scored if c == 'strong' and l == 'en')
    strong_de = sum(1 for c, l, _, _ in scored if c == 'strong' and l == 'de')
    dominant = 'de' if strong_de > strong_en else 'en'

    results = []
    for idx, (conf, lang, sent, para_idx) in enumerate(scored):
        if conf == 'non_letter':
            results.append(('__num__', sent, para_idx))
            continue
        if conf == 'neutral':
            # Prefer immediate neighbor if strong, otherwise block dominant
            if results and results[-1][0] in ('en', 'de'):
                lang = results[-1][0]
            else:
                lang = dominant
        elif conf == 'weak' and len(scored) >= 2:
            # Avoid flipping for a single 1-word weak fragment inside a homogeneous block
            if lang != dominant and len(re.findall(r'[^\W\d_]+', sent)) <= 2:
                prev_lang = results[-1][0] if (results and results[-1][0] in ('en', 'de')) else dominant
                next_lang = scored[idx + 1][1] if (idx + 1 < len(scored) and scored[idx + 1][0] == 'strong') else dominant
                if prev_lang == dominant and next_lang == dominant:
                    lang = dominant
        results.append((lang, sent, para_idx))

    merged = []
    for lang, t, para_idx in results:
        if lang == '__num__':
            merged.append(('en', t, para_idx))
            continue
        for sub_lang, sub_t in _split_inline_bilingual_quotes(lang, t):
            if merged and merged[-1][0] == sub_lang and not is_non_letter_chunk(merged[-1][1]):
                sep = '\n\n' if para_idx != merged[-1][2] else ' '
                merged[-1] = (sub_lang, merged[-1][1] + sep + sub_t, para_idx)
            else:
                merged.append((sub_lang, sub_t, para_idx))
    return [(lang, t) for lang, t, _ in merged]


def is_non_letter_chunk(s: str) -> bool:
    s = s.strip()
    if not s:
        return False
    for ch in s:
        if unicodedata.category(ch)[0] == 'L':
            return False
    return any(unicodedata.category(ch)[0] == 'N' for ch in s)


def sanitize_for_voice(lang: str, text: str) -> str:
    if lang == 'ar':
        return re.sub(
            r'[^\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF\s\d.,;:!?\'"\-–—()\[\]%+/=]+',
            ' ',
            text,
        )
    return re.sub(
        r'[^\u0000-\u024F\u1E00-\u1EFF\u2000-\u206F\s\d.,;:!?\'"\-–—()\[\]%+/=]+'
        r'|\u200B|\u200C|\u200D|\uFEFF'
        r'|[\U0001F300-\U0001F9FF\U0001FA00-\U0001FA6F\U0001FA70-\U0001FAFF\U00002600-\U000026FF\U00002700-\U000027BF]',
        ' ',
        text,
    )


def _normalize_segment_whitespace(s: str) -> str:
    """Collapse horizontal spaces while preserving \\n\\n paragraph breaks."""
    s = re.sub(r'[ \t]+', ' ', s)
    s = re.sub(r'[ \t]*\n{2,}[ \t]*', '\n\n', s)
    s = re.sub(r'(?<!\n)\n(?!\n)', ' ', s)
    return s.strip()


def segment_by_language(text: str, source_lang: str = 'auto'):
    source_lang = (source_lang or 'auto').strip().lower()
    if source_lang not in ('en', 'ar', 'de'):
        source_lang = 'auto'
    if source_lang != 'auto':
        cleaned = _normalize_segment_whitespace(sanitize_for_voice(source_lang, text))
        if speakable_count(cleaned) >= 2:
            return [(source_lang, cleaned)]
        return [(source_lang, _normalize_segment_whitespace(text))] if speakable_count(text) >= 2 else []

    # Pass 1: Arabic script runs
    raw_segs, last = [], 0
    for m in ARABIC_RUN_RE.finditer(text):
        if m.start() > last:
            chunk = text[last:m.start()].strip()
            if chunk:
                raw_segs.append(chunk)
        ar_chunk = m.group().strip()
        if ar_chunk:
            raw_segs.append(('ar', ar_chunk))
        last = m.end()
    if last < len(text):
        chunk = text[last:].strip()
        if chunk:
            raw_segs.append(chunk)
    if not raw_segs:
        raw_segs.append(text)

    # Pass 2: Classify non-Arabic runs as EN or DE
    segs = []
    for item in raw_segs:
        if isinstance(item, tuple):
            segs.append(item)
        else:
            chunk = item.strip()
            if chunk:
                segs.extend(classify_non_arabic_block(chunk))

    # Merge digit-only runs into adjacent Arabic runs
    merged_digits = []
    i = 0
    while i < len(segs):
        lang, chunk = segs[i]
        if lang in ('en', 'de') and is_non_letter_chunk(chunk):
            if merged_digits and merged_digits[-1][0] == 'ar':
                pl, pc = merged_digits[-1]
                merged_digits[-1] = ('ar', pc + ' ' + chunk)
            elif i + 1 < len(segs) and segs[i + 1][0] == 'ar':
                nl, nc = segs[i + 1]
                segs[i + 1] = ('ar', chunk + ' ' + nc)
            else:
                merged_digits.append((lang, chunk))
        else:
            merged_digits.append((lang, chunk))
        i += 1
    segs = merged_digits

    # Merge consecutive same-language segments
    merged, last_lang, acc = [], None, ''
    for lang, chunk in segs:
        stripped = chunk.strip()
        if not stripped or speakable_count(stripped) < 2:
            continue
        if lang == last_lang:
            acc += ' ' + stripped
        else:
            if last_lang is not None:
                merged.append((last_lang, acc))
            last_lang = lang
            acc = stripped
    if last_lang is not None:
        merged.append((last_lang, acc))

    sanitized = []
    for lang, chunk in merged:
        cleaned = _normalize_segment_whitespace(sanitize_for_voice(lang, chunk))
        if cleaned and speakable_count(cleaned) >= 2:
            sanitized.append((lang, cleaned))

    if not sanitized and speakable_count(text) >= 2:
        try:
            from unidecode import unidecode
            roman = _normalize_segment_whitespace(unidecode(text))
            if speakable_count(roman) >= 2:
                sanitized = [('en', roman)]
        except Exception:
            pass

    return sanitized


def _split_oversized_sentence(sent: str, max_len: int):
    """Break a single long sentence into clause/word pieces <= max_len."""
    if len(sent) <= max_len:
        return [sent]
    pieces = []
    clauses = CLAUSE_SPLIT_RE.split(sent)
    current = ''
    for cl in clauses:
        cl = cl.strip()
        if not cl:
            continue
        if len(cl) > max_len:
            if current:
                pieces.append(current)
                current = ''
            # Try comma split
            sub_clauses = COMMA_SPLIT_RE.split(cl)
            for sc in sub_clauses:
                sc = sc.strip()
                if not sc:
                    continue
                if len(sc) > max_len:
                    if current:
                        pieces.append(current)
                        current = ''
                    # Word split
                    words = sc.split()
                    wbuf = ''
                    for w in words:
                        cand = (wbuf + ' ' + w).strip() if wbuf else w
                        if len(cand) > max_len and wbuf:
                            pieces.append(wbuf)
                            wbuf = w
                        else:
                            wbuf = cand
                    if wbuf:
                        current = wbuf
                else:
                    cand = (current + ', ' + sc).strip() if current else sc
                    if len(cand) <= max_len:
                        current = cand
                    else:
                        if current:
                            pieces.append(current)
                        current = sc
        else:
            cand = (current + ' ' + cl).strip() if current else cl
            if len(cand) <= max_len:
                current = cand
            else:
                if current:
                    pieces.append(current)
                current = cl
    if current:
        pieces.append(current)
    return [p for p in pieces if speakable_count(p) >= 2]


def compute_natural_pause_ms(
    chunk_text: str,
    is_paragraph_end: bool = False,
    pacing: str = 'natural',
    speed: float = 1.0,
) -> int:
    """
    Compute a natural human-like pause duration (in ms) after a speech chunk:
      - Paragraph boundary: 550ms
      - Question mark (? / ؟): 400ms (lets rising intonation land naturally)
      - Exclamation mark (!): 350ms
      - Sentence period / colon (. / 。 / :): 280ms
      - Mid-sentence split (no terminal punctuation): 0ms (gapless continuation)
    Applies pacing multiplier ('tight'=0.65, 'natural'=1.0, 'relaxed'=1.35)
    and sub-linear speed scaling (1 / sqrt(speed)) when speed > 1.1.
    """
    txt = (chunk_text or '').strip().rstrip('"\')]}»”’')
    if not txt:
        return 0
    last = txt[-1]
    if is_paragraph_end:
        base = 550
    elif last in ('?', '؟'):
        base = 400
    elif last == '!':
        base = 350
    elif last in ('.', '。', ':', ';', '؛'):
        base = 280
    else:
        return 0

    pacing_key = (pacing or 'natural').strip().lower()
    pacing_mult = {'tight': 0.65, 'natural': 1.0, 'relaxed': 1.35}.get(pacing_key, 1.0)
    scaled = base * pacing_mult
    try:
        spd = float(speed)
    except (TypeError, ValueError):
        spd = 1.0
    if spd > 1.1:
        scaled = scaled / (spd ** 0.5)
    return int(round(scaled))


def split_into_chunks(
    lang_segments,
    first_chunk_max: int = 140,
    max_segment_chars: int = 280,
    pause_punctuation: bool = False,
):
    """
    Split language segments into speech chunks while preserving natural paragraph
    boundaries and question-mark pauses.
    - Chunk 0 is capped at `first_chunk_max` (~140 chars) so initial audio starts in <0.8s.
    - Subsequent chunks are capped at `max_segment_chars` (~280 chars) for natural prosody.
    - Paragraph breaks (`\\n\\n`) always flush the current chunk so separate paragraphs
      never run together without a pause.
    - Questions (`?` / `؟`) flush cleanly so rising intonation gets a natural beat.
    """
    final_chunks = []

    for lang, seg_text in lang_segments:
        # Protect abbreviations
        masked = ABBREV_RE.sub(lambda m: m.group().replace('.', '\x00'), seg_text)

        paragraphs = [p.strip() for p in masked.split('\n\n') if p.strip()]
        if not paragraphs and speakable_count(seg_text) >= 2:
            paragraphs = [masked.strip()]

        for para in paragraphs:
            if pause_punctuation:
                raw_parts = PUNCT_PAUSE_RE.split(para)
            else:
                raw_parts = SENT_SPLIT_RE.split(para)

            sentences = []
            for p in raw_parts:
                restored = p.replace('\x00', '.').strip()
                if restored and speakable_count(restored) >= 2:
                    sentences.append(restored)

            if not sentences and speakable_count(para) >= 2:
                sentences = [para.replace('\x00', '.').strip()]

            current = ''
            for sent in sentences:
                target_max = first_chunk_max if (len(final_chunks) == 0 and not current) else max_segment_chars

                if pause_punctuation:
                    if current and len(current) >= 45:
                        final_chunks.append((lang, current))
                        current = ''
                        target_max = max_segment_chars

                if len(sent) > target_max:
                    if current:
                        final_chunks.append((lang, current))
                        current = ''
                    sub_parts = _split_oversized_sentence(
                        sent,
                        first_chunk_max if len(final_chunks) == 0 else max_segment_chars,
                    )
                    for sp in sub_parts[:-1]:
                        final_chunks.append((lang, sp))
                    if sub_parts:
                        current = sub_parts[-1]
                else:
                    cand = (current + ' ' + sent).strip() if current else sent
                    limit = first_chunk_max if len(final_chunks) == 0 else max_segment_chars
                    if len(cand) <= limit:
                        current = cand
                    else:
                        if current:
                            final_chunks.append((lang, current))
                        current = sent

                # Flush cleanly after a question so rising intonation gets a natural conversational beat
                if current and current.rstrip('"\')]}»”’').endswith(('?', '؟')) and len(current) >= 20:
                    final_chunks.append((lang, current))
                    current = ''

            # Always flush at paragraph boundary so paragraphs never merge breathlessly
            if current and speakable_count(current) >= 2:
                final_chunks.append((lang, current))

    return final_chunks


def derive_title(text: str, max_len: int = 48) -> str:
    """Create a clean human-readable title from the first line/sentence."""
    first_line = text.strip().splitlines()[0] if text.strip() else 'Speech'
    first_line = re.sub(r'\s+', ' ', first_line).strip(' .,-:;!?"\'')
    if not first_line:
        return 'Selected Text'
    if len(first_line) > max_len:
        return first_line[:max_len - 1].rstrip() + '…'
    return first_line


def process_and_write_segments(
    raw_text: str,
    workdir: str,
    source_lang: str = 'auto',
    pause_punctuation: bool = False,
    first_chunk_max: int = 140,
    max_segment_chars: int = 280,
    filter_markdown: bool = True,
    filter_urls: bool = True,
    filter_code: bool = False,
    replace_symbols: bool = True,
    use_lexicon: bool = True,
    adaptive_prosody: bool = True,
    restore_ocr_punct: bool = False,
    skip_citations: Optional[bool] = None,
    skip_footnotes_captions: Optional[bool] = None,
    code_block_mode: Optional[str] = None,
) -> int:
    os.makedirs(workdir, mode=0o700, exist_ok=True)
    ensure_runtime_symlinks()

    settings_data = TTSSettingsStore().load()
    eff_skip_citations = (
        to_bool(settings_data.get('skip_citations', 'no'), False)
        if skip_citations is None
        else bool(skip_citations)
    )
    eff_skip_footnotes = (
        to_bool(settings_data.get('skip_footnotes_captions', 'no'), False)
        if skip_footnotes_captions is None
        else bool(skip_footnotes_captions)
    )
    eff_code_mode = code_block_mode
    if eff_code_mode is None:
        cfg_mode = settings_data.get('code_block_mode', 'read')
        eff_code_mode = 'skip' if (filter_code and cfg_mode == 'read') else cfg_mode

    cleaned_text = clean_and_filter_text(
        raw_text,
        filter_markdown=filter_markdown,
        filter_urls=filter_urls,
        filter_code=filter_code,
        replace_symbols=replace_symbols,
        use_lexicon=use_lexicon,
        adaptive_prosody=adaptive_prosody,
        restore_ocr_punct=restore_ocr_punct,
        skip_citations=eff_skip_citations,
        skip_footnotes_captions=eff_skip_footnotes,
        code_block_mode=eff_code_mode,
    )

    if speakable_count(cleaned_text) < 2:
        return 0

    lang_segs = segment_by_language(cleaned_text, source_lang=source_lang)
    if not lang_segs:
        return 0

    chunks = split_into_chunks(
        lang_segs,
        first_chunk_max=first_chunk_max,
        max_segment_chars=max_segment_chars,
        pause_punctuation=pause_punctuation,
    )
    if not chunks:
        return 0

    # Item #7: Clean stale session artifacts atomically before writing new segments
    for stale_name in os.listdir(workdir):
        if (
            stale_name.startswith('seg_')
            or stale_name.startswith('err_')
            or stale_name in ('full.mp3', 'full.mp3.tmp', 'priority_idx', 'priority_idx.tmp')
        ):
            try:
                os.unlink(os.path.join(workdir, stale_name))
            except OSError:
                pass

    # Compute paragraph-end tails from cleaned_text so chunks ending a paragraph get a 550ms natural pause
    para_tails = [p.strip()[-24:] for p in cleaned_text.split('\n\n') if p.strip()]
    para_tail_idx = 0

    manifest_chunks = []
    pause_pacing = settings_data.get('pause_pacing', 'natural')
    speed_lock = _norm_yes_no(settings_data.get('speed_lock'), True) == 'yes'
    global_speed = _parse_float_clamped(settings_data.get('global_speed'), 0.5, 3.0, 1.0)
    for idx, (lang, chunk_text) in enumerate(chunks):
        pad = f'{idx:03d}'
        rate_key = f'rate_{lang}'
        seg_rate = settings_data.get(rate_key, settings_data.get('rate_en', '+0%'))
        rate_mult = parse_rate_multiplier(seg_rate)
        lang_speed = global_speed if speed_lock else _parse_float_clamped(settings_data.get(f'speed_{lang}'), 0.5, 3.0, global_speed)
        eff_speed = max(0.5, lang_speed * rate_mult)

        is_para_end = False
        if para_tail_idx < len(para_tails) and len(para_tails) > 1:
            tail = para_tails[para_tail_idx]
            if tail and chunk_text.strip().endswith(tail):
                is_para_end = True
                para_tail_idx += 1
        pause_ms = (
            0
            if idx == len(chunks) - 1
            else compute_natural_pause_ms(
                chunk_text,
                is_paragraph_end=is_para_end,
                pacing=pause_pacing,
                speed=eff_speed,
            )
        )

        with open(os.path.join(workdir, f'seg_{pad}.txt'), 'w', encoding='utf-8') as f:
            f.write(chunk_text)
        with open(os.path.join(workdir, f'seg_{pad}.lang'), 'w', encoding='utf-8') as f:
            f.write(lang)
        with open(os.path.join(workdir, f'seg_{pad}.rate'), 'w', encoding='utf-8') as f:
            f.write(seg_rate)
        with open(os.path.join(workdir, f'seg_{pad}.pause'), 'w', encoding='utf-8') as f:
            f.write(f'{pause_ms}\n')
        with open(os.path.join(workdir, f'seg_{pad}.status'), 'w', encoding='utf-8') as f:
            f.write('pending')

        est_dur = round(max(1.2, (len(chunk_text) / 14.5) / max(0.5, rate_mult)) + (pause_ms / 1000.0), 2)
        manifest_chunks.append({
            'id': idx,
            'pad': pad,
            'lang': lang,
            'rate': seg_rate,
            'rate_multiplier': rate_mult,
            'text': chunk_text,
            'chars': len(chunk_text),
            'pause_after_ms': pause_ms,
            'est_duration': est_dur,
        })

    manifest = {
        'session_id': f'{time.time():.3f}',
        'title': derive_title(cleaned_text),
        'total_chunks': len(chunks),
        'created_at': time.time(),
        'chunks': manifest_chunks,
    }
    tmp_manifest = os.path.join(workdir, 'manifest.json.tmp')
    final_manifest = os.path.join(workdir, 'manifest.json')
    with open(tmp_manifest, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    os.replace(tmp_manifest, final_manifest)

    return len(chunks)


VOICE_CLARITY_EQ_FILTER = (
    'highpass=f=100,equalizer=f=3000:width_type=h:width=1000:g=3.5,acompressor'
)


def build_mpv_cmd(
    media_files: List[str],
    socket_path: str,
    speed: float = 1.0,
    playlist_start: Optional[int] = None,
    pause: bool = False,
    voice_clarity_eq: Optional[bool] = None,
) -> List[str]:
    """
    Item #8: Shared mpv command builder so initial launch and HUD relaunch use
    identical flags, gapless settings, and Voice Clarity EQ audio filters.
    Never passes global `--start=+X` (Item #1).
    """
    if voice_clarity_eq is None:
        voice_clarity_eq = read_bool_config('voice_clarity_eq', False)
    cmd = [
        resolve_mpv_binary(),
        *media_files,
        '--no-video',
        '--no-terminal',
        '--title=Speak a Loud',
        '--audio-client-name=speak-aloud',
        '--idle=yes',
        '--keep-open=yes',
        '--gapless-audio=yes',
        '--audio-stream-silence=yes',
        '--audio-buffer=0.25',
        f'--speed={round(float(speed), 2)}',
        f'--input-ipc-server={socket_path}',
    ]
    if playlist_start is not None and len(media_files) > 1:
        cmd.append(f'--playlist-start={int(playlist_start)}')
    if voice_clarity_eq:
        cmd.append(f'--af={VOICE_CLARITY_EQ_FILTER}')
    if pause:
        cmd.append('--pause')
    return cmd


def group_chunks_into_sentences(chunks_meta: List[dict]) -> List[dict]:
    """
    Item #15: Group raw TTS synthesis chunks into natural complete sentence blocks
    so the Movie Subtitle Bar and Live Transcript Drawer display clean sentences
    instead of mechanically chopped synthesis fragments.
    """
    if not chunks_meta:
        return []
    groups: List[dict] = []
    buf_texts: List[str] = []
    buf_indices: List[int] = []
    buf_lang: str = str(chunks_meta[0].get('lang', 'en'))
    sentence_end_re = re.compile(r'[.!?؟…]["\')\]]*$')

    def _flush():
        if not buf_texts:
            return
        groups.append({
            'text': ' '.join(buf_texts).strip(),
            'lang': buf_lang,
            'start_chunk': buf_indices[0],
            'end_chunk': buf_indices[-1],
            'chunk_indices': list(buf_indices),
        })
        buf_texts.clear()
        buf_indices.clear()

    for idx, cm in enumerate(chunks_meta):
        txt = str(cm.get('text', '')).strip()
        lang = str(cm.get('lang', 'en'))
        if not txt:
            continue
        # Flush when language changes OR previous chunk had no terminal punctuation and next starts a new capitalized heading/item
        if buf_texts and (lang != buf_lang or (not sentence_end_re.search(buf_texts[-1]) and txt[0].isupper())):
            _flush()
        if not buf_texts:
            buf_lang = lang
        buf_texts.append(txt)
        buf_indices.append(idx)
        if sentence_end_re.search(txt) or sum(len(t) for t in buf_texts) >= 220:
            _flush()

    _flush()
    return groups


def _is_wav_file(path: str) -> bool:
    """Return True if the file starts with a RIFF/WAVE header."""
    try:
        with open(path, 'rb') as f:
            hdr = f.read(12)
        return len(hdr) >= 12 and hdr[:4] == b'RIFF' and hdr[8:12] == b'WAVE'
    except OSError:
        return False


def _is_mp3_file(path: str) -> bool:
    """Return True if the file starts with an ID3 tag or MPEG frame sync."""
    try:
        with open(path, 'rb') as f:
            hdr = f.read(4)
        if len(hdr) < 2:
            return False
        if hdr[:3] == b'ID3':
            return True
        return hdr[0] == 0xFF and (hdr[1] & 0xE0) == 0xE0
    except OSError:
        return False


def measure_audio_duration(audio_path: str) -> Optional[float]:
    """
    Accurately measure the duration (in seconds) of an audio file (MP3, WAV, etc.).
    Priority:
      1. Stdlib `wave` for RIFF/WAVE files (Piper / eSpeak fallback) — <0.1ms
      2. `mutagen` in-process parser for MP3/OGG/WAV — <0.5ms, VBR & CBR accurate
      3. `ffprobe` CLI fallback when mutagen is unavailable or returns None
    Returns None if the file is missing, empty, or not valid audio.
    """
    if not audio_path or not os.path.isfile(audio_path):
        return None
    try:
        if os.path.getsize(audio_path) < 64:
            return None
    except OSError:
        return None

    # 1. Fast WAV header parse (stdlib, zero subprocess)
    if _is_wav_file(audio_path):
        try:
            import wave
            with wave.open(audio_path, 'rb') as wf:
                fr = wf.getframerate()
                nf = wf.getnframes()
                if fr > 0 and nf > 0:
                    return round(nf / float(fr), 4)
        except Exception:
            pass

    # 2. Fast in-process mutagen parser (handles CBR & VBR MP3, WAV, OGG, etc.)
    try:
        import mutagen  # type: ignore
        mf = mutagen.File(audio_path)
        if mf is not None and getattr(mf, 'info', None) is not None:
            length = float(getattr(mf.info, 'length', 0.0) or 0.0)
            if length > 0.0:
                return round(length, 4)
    except Exception:
        pass

    # 3. Fallback to ffprobe CLI
    if shutil.which('ffprobe'):
        try:
            res = subprocess.run(
                [
                    'ffprobe', '-v', 'error',
                    '-show_entries', 'format=duration',
                    '-of', 'default=noprint_wrappers=1:nokey=1',
                    audio_path,
                ],
                capture_output=True,
                text=True,
                timeout=3.0,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                val = float(res.stdout.strip().splitlines()[0])
                if val > 0.0:
                    return round(val, 4)
        except Exception:
            pass

    return None


def write_segment_duration(audio_path: str) -> Optional[float]:
    """Measure `audio_path` and atomically cache its duration in a sibling `.dur` file."""
    dur = measure_audio_duration(audio_path)
    if dur is None or dur <= 0.0:
        return None
    base, _ = os.path.splitext(audio_path)
    dur_path = base + '.dur'
    try:
        tmp = f'{dur_path}.tmp.{os.getpid()}'
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(f'{dur:.4f}\n')
        os.replace(tmp, dur_path)
    except OSError:
        pass
    return dur


def _collect_segment_files(work_dir: str, expected_count: Optional[int] = None) -> List[str]:
    """Return ordered list of existing non-empty `seg_XXX.mp3` files in `work_dir`."""
    if not os.path.isdir(work_dir):
        return []
    count = expected_count
    if count is None:
        manifest_path = os.path.join(work_dir, 'manifest.json')
        if os.path.isfile(manifest_path):
            try:
                with open(manifest_path, 'r', encoding='utf-8') as f:
                    m = json.load(f)
                mc = int(m.get('total_chunks', 0) or 0)
                if mc > 0:
                    count = mc
            except Exception:
                pass
    if count is not None and count > 0:
        files: List[str] = []
        for i in range(count):
            p = os.path.join(work_dir, f'seg_{i:03d}.mp3')
            if os.path.isfile(p) and os.path.getsize(p) > 0:
                files.append(p)
        return files
    return sorted(
        os.path.join(work_dir, f)
        for f in os.listdir(work_dir)
        if f.startswith('seg_') and f.endswith('.mp3') and os.path.getsize(os.path.join(work_dir, f)) > 0
    )


def assemble_full_mp3(
    work_dir: str,
    dest_path: str,
    expected_count: Optional[int] = None,
    normalize_audio: bool = False,
) -> bool:
    """
    Assemble segment audio files in `work_dir` into a clean, seekable, normalized MP3 at `dest_path`.
    Handles mixed Edge TTS (MP3) + Piper/eSpeak (WAV) segments via `ffmpeg` concat & normalization,
    writing atomically via a temporary file + `os.replace`. Falls back to binary concatenation only
    when `ffmpeg` is unavailable or inputs are synthetic non-audio test fixtures.
    """
    seg_files = _collect_segment_files(work_dir, expected_count=expected_count)
    if not seg_files:
        return False

    dest_dir = os.path.dirname(os.path.abspath(dest_path)) or '.'
    os.makedirs(dest_dir, exist_ok=True)
    tmp_out = os.path.join(dest_dir, f'.{os.path.basename(dest_path)}.tmp.{os.getpid()}.mp3')

    ffmpeg_bin = shutil.which('ffmpeg')
    if ffmpeg_bin:
        try:
            with tempfile.TemporaryDirectory(prefix='speak-aloud-concat-') as tmpdir:
                concat_inputs: List[str] = []
                all_valid_mp3 = True
                for idx, sf in enumerate(seg_files):
                    if _is_wav_file(sf) or not _is_mp3_file(sf):
                        all_valid_mp3 = False
                        norm_mp3 = os.path.join(tmpdir, f'norm_{idx:04d}.mp3')
                        conv = subprocess.run(
                            [
                                ffmpeg_bin, '-y', '-v', 'error',
                                '-i', sf,
                                '-vn', '-c:a', 'libmp3lame', '-b:a', '64k', '-ar', '24000', '-ac', '1',
                                norm_mp3,
                            ],
                            capture_output=True,
                            timeout=30.0,
                            check=False,
                        )
                        if conv.returncode == 0 and os.path.isfile(norm_mp3) and os.path.getsize(norm_mp3) > 0:
                            concat_inputs.append(norm_mp3)
                        else:
                            concat_inputs = []
                            break
                    else:
                        concat_inputs.append(sf)

                if concat_inputs:
                    # Interleave natural sentence/question/paragraph silence files when seg_XXX.pause > 0
                    cache_dir = os.path.expanduser('~/.cache/speak-aloud')
                    os.makedirs(cache_dir, exist_ok=True)
                    final_concat_inputs: List[str] = []
                    for c_idx, p in enumerate(concat_inputs):
                        final_concat_inputs.append(p)
                        if c_idx < len(concat_inputs) - 1:
                            orig_sf = seg_files[c_idx]
                            pause_path = os.path.splitext(orig_sf)[0] + '.pause'
                            p_ms = 0
                            if os.path.isfile(pause_path):
                                try:
                                    p_ms = int(open(pause_path, 'r', encoding='utf-8').read().strip() or '0')
                                except Exception:
                                    p_ms = 0
                            if 50 <= p_ms <= 2000:
                                sil_mp3 = os.path.join(cache_dir, f'silence_{p_ms}ms.mp3')
                                if not (os.path.isfile(sil_mp3) and os.path.getsize(sil_mp3) > 64):
                                    sil_tmp = os.path.join(tmpdir, f'sil_{p_ms}.mp3')
                                    s_res = subprocess.run(
                                        [
                                            ffmpeg_bin, '-y', '-v', 'error',
                                            '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
                                            '-t', f'{p_ms / 1000.0:.3f}',
                                            '-c:a', 'libmp3lame', '-b:a', '64k', '-ar', '24000', '-ac', '1',
                                            sil_tmp,
                                        ],
                                        capture_output=True,
                                        timeout=10.0,
                                        check=False,
                                    )
                                    if s_res.returncode == 0 and os.path.isfile(sil_tmp) and os.path.getsize(sil_tmp) > 64:
                                        sil_cache_tmp = os.path.join(
                                            cache_dir,
                                            f'.silence_{p_ms}ms.tmp.{os.getpid()}.{time.time_ns()}.mp3',
                                        )
                                        try:
                                            shutil.copyfile(sil_tmp, sil_cache_tmp)
                                            os.replace(sil_cache_tmp, sil_mp3)
                                        except OSError:
                                            try:
                                                if os.path.exists(sil_cache_tmp):
                                                    os.unlink(sil_cache_tmp)
                                            except OSError:
                                                pass
                                            sil_mp3 = sil_tmp
                                if os.path.isfile(sil_mp3) and os.path.getsize(sil_mp3) > 64:
                                    final_concat_inputs.append(sil_mp3)

                    list_file = os.path.join(tmpdir, 'concat_list.txt')
                    with open(list_file, 'w', encoding='utf-8') as lf:
                        for p in final_concat_inputs:
                            escaped = p.replace("'", "'\\''")
                            lf.write(f"file '{escaped}'\n")

                    # Normalize & re-encode to a single clean Xing-headered MP3 stream
                    res = None
                    if normalize_audio:
                        af_chain = 'silenceremove=start_periods=1:start_silence=0.05:start_threshold=-50dB,dynaudnorm=f=150:g=15'
                        res = subprocess.run(
                            [
                                ffmpeg_bin, '-y', '-v', 'error',
                                '-f', 'concat', '-safe', '0', '-i', list_file,
                                '-vn', '-af', af_chain,
                                '-c:a', 'libmp3lame', '-b:a', '64k', '-ar', '24000', '-ac', '1',
                                '-write_xing', '1',
                                tmp_out,
                            ],
                            capture_output=True,
                            timeout=60.0,
                            check=False,
                        )
                    if res is None or res.returncode != 0 or not os.path.isfile(tmp_out) or os.path.getsize(tmp_out) == 0:
                        res = subprocess.run(
                            [
                                ffmpeg_bin, '-y', '-v', 'error',
                                '-f', 'concat', '-safe', '0', '-i', list_file,
                                '-vn', '-c:a', 'libmp3lame', '-b:a', '64k', '-ar', '24000', '-ac', '1',
                                '-write_xing', '1',
                                tmp_out,
                            ],
                            capture_output=True,
                            timeout=60.0,
                            check=False,
                        )
                    if res.returncode != 0 or not os.path.isfile(tmp_out) or os.path.getsize(tmp_out) == 0:
                        # Fallback to stream-copy concat if libmp3lame is unavailable
                        if all_valid_mp3:
                            res = subprocess.run(
                                [
                                    ffmpeg_bin, '-y', '-v', 'error',
                                    '-f', 'concat', '-safe', '0', '-i', list_file,
                                    '-c', 'copy',
                                    tmp_out,
                                ],
                                capture_output=True,
                                timeout=60.0,
                                check=False,
                            )
                    if res.returncode == 0 and os.path.isfile(tmp_out) and os.path.getsize(tmp_out) > 0:
                        os.replace(tmp_out, dest_path)
                        return True
        except Exception:
            pass
        finally:
            if os.path.exists(tmp_out):
                try:
                    os.unlink(tmp_out)
                except OSError:
                    pass

    # Last-resort fallback (e.g. ffmpeg absent or synthetic non-audio test bytes)
    try:
        with open(tmp_out, 'wb') as out_f:
            for sf in seg_files:
                with open(sf, 'rb') as in_f:
                    shutil.copyfileobj(in_f, out_f)
        if os.path.isfile(tmp_out) and os.path.getsize(tmp_out) > 0:
            os.replace(tmp_out, dest_path)
            return True
    except OSError:
        if os.path.exists(tmp_out):
            try:
                os.unlink(tmp_out)
            except OSError:
                pass
    return False


def _escape_ffmetadata(val: str) -> str:
    """Escape special characters for FFMETADATA1 values."""
    s = str(val or '')
    s = s.replace('\\', '\\\\').replace('=', '\\=').replace(';', '\\;').replace('#', '\\#').replace('\n', '\\\n')
    return s


def assemble_m4b_audiobook(
    work_dir: str,
    dest_path: str,
    title: str = 'Audiobook',
    chapters: Optional[List[dict]] = None,
    cover_image: str = '',
) -> bool:
    """
    Assemble segment audio files in `work_dir` into a chaptered `.m4b` audiobook
    using `ffmpeg` AAC encoding, `FFMETADATA1` chapter markers, and optional cover art.
    """
    seg_files = _collect_segment_files(work_dir)
    if not seg_files:
        return False

    ffmpeg_bin = shutil.which('ffmpeg')
    if not ffmpeg_bin:
        return False

    dest_dir = os.path.dirname(os.path.abspath(dest_path)) or '.'
    os.makedirs(dest_dir, exist_ok=True)
    tmp_out = os.path.join(dest_dir, f'.{os.path.basename(dest_path)}.tmp.{os.getpid()}.m4b')

    try:
        with tempfile.TemporaryDirectory(prefix='speak-aloud-m4b-') as tmpdir:
            concat_inputs: List[str] = []
            seg_durations_ms: List[int] = []
            for idx, sf in enumerate(seg_files):
                dur = measure_audio_duration(sf)
                dur_ms = max(100, int(round((dur or 0.5) * 1000.0)))
                if _is_wav_file(sf) or not _is_mp3_file(sf):
                    norm_mp3 = os.path.join(tmpdir, f'norm_{idx:04d}.mp3')
                    conv = subprocess.run(
                        [
                            ffmpeg_bin, '-y', '-v', 'error',
                            '-i', sf,
                            '-vn', '-c:a', 'libmp3lame', '-b:a', '96k', '-ar', '24000', '-ac', '1',
                            norm_mp3,
                        ],
                        capture_output=True,
                        timeout=30.0,
                        check=False,
                    )
                    if conv.returncode == 0 and os.path.isfile(norm_mp3) and os.path.getsize(norm_mp3) > 0:
                        concat_inputs.append(norm_mp3)
                        seg_durations_ms.append(dur_ms)
                    else:
                        return False
                else:
                    concat_inputs.append(sf)
                    seg_durations_ms.append(dur_ms)

            if not concat_inputs:
                return False

            list_file = os.path.join(tmpdir, 'concat_list.txt')
            with open(list_file, 'w', encoding='utf-8') as lf:
                for p in concat_inputs:
                    escaped = p.replace("'", "'\\''")
                    lf.write(f"file '{escaped}'\n")

            # Build chapter list if caller did not supply explicit chapters
            chapter_entries: List[Dict[str, Any]] = []
            if chapters:
                for idx, ch in enumerate(chapters):
                    ch_title = str(ch.get('title') or f'Chapter {idx + 1}')
                    if 'start_ms' in ch and 'end_ms' in ch:
                        s_ms = max(0, int(ch['start_ms']))
                        e_ms = max(s_ms + 1, int(ch['end_ms']))
                    else:
                        s_ms = max(0, int(round(float(ch.get('start_sec', 0.0)) * 1000.0)))
                        e_ms = max(s_ms + 1, int(round(float(ch.get('end_sec', (s_ms + 1000) / 1000.0)) * 1000.0)))
                    chapter_entries.append({'title': ch_title, 'start_ms': s_ms, 'end_ms': e_ms})
            else:
                cursor_ms = 0
                manifest_chunks = []
                manifest_path = os.path.join(work_dir, 'manifest.json')
                if os.path.isfile(manifest_path):
                    try:
                        with open(manifest_path, 'r', encoding='utf-8') as mf:
                            manifest_chunks = json.load(mf).get('chunks', []) or []
                    except Exception:
                        manifest_chunks = []
                for idx, d_ms in enumerate(seg_durations_ms):
                    ch_title = f'Section {idx + 1}'
                    if idx < len(manifest_chunks) and isinstance(manifest_chunks[idx], dict):
                        txt_snip = str(manifest_chunks[idx].get('text', '')).strip()
                        if txt_snip:
                            ch_title = derive_title(txt_snip, max_len=48)
                    chapter_entries.append({
                        'title': ch_title,
                        'start_ms': cursor_ms,
                        'end_ms': cursor_ms + d_ms,
                    })
                    cursor_ms += d_ms

            meta_file = os.path.join(tmpdir, 'ffmetadata.txt')
            with open(meta_file, 'w', encoding='utf-8') as mf:
                mf.write(';FFMETADATA1\n')
                mf.write(f'title={_escape_ffmetadata(title)}\n')
                mf.write('artist=Speak a Loud Universal\n')
                mf.write(f'album={_escape_ffmetadata(title)}\n\n')
                for ch in chapter_entries:
                    mf.write('[CHAPTER]\n')
                    mf.write('TIMEBASE=1/1000\n')
                    mf.write(f"START={ch['start_ms']}\n")
                    mf.write(f"END={ch['end_ms']}\n")
                    mf.write(f"title={_escape_ffmetadata(ch['title'])}\n\n")

            has_cover = bool(cover_image and os.path.isfile(cover_image))
            base_cmd = [
                ffmpeg_bin, '-y', '-v', 'error',
                '-f', 'concat', '-safe', '0', '-i', list_file,
                '-i', meta_file,
            ]
            if has_cover:
                base_cmd.extend(['-i', cover_image])

            cmd = list(base_cmd)
            if has_cover:
                cmd.extend([
                    '-map', '0:a', '-map', '2:v',
                    '-map_metadata', '1', '-map_chapters', '1',
                    '-c:a', 'aac', '-b:a', '96k', '-ar', '24000', '-ac', '1',
                    '-c:v', 'mjpeg', '-disposition:v:0', 'attached_pic',
                    '-movflags', '+faststart', '-f', 'ipod',
                    tmp_out,
                ])
            else:
                cmd.extend([
                    '-map', '0:a',
                    '-map_metadata', '1', '-map_chapters', '1',
                    '-c:a', 'aac', '-b:a', '96k', '-ar', '24000', '-ac', '1',
                    '-movflags', '+faststart', '-f', 'ipod',
                    tmp_out,
                ])

            res = subprocess.run(cmd, capture_output=True, timeout=120.0, check=False)
            if res.returncode != 0 or not os.path.isfile(tmp_out) or os.path.getsize(tmp_out) == 0:
                # Fallback to mp4 container muxer without cover art if ipod/mjpeg failed
                fb_cmd = [
                    ffmpeg_bin, '-y', '-v', 'error',
                    '-f', 'concat', '-safe', '0', '-i', list_file,
                    '-i', meta_file,
                    '-map', '0:a', '-map_metadata', '1', '-map_chapters', '1',
                    '-c:a', 'aac', '-b:a', '96k', '-ar', '24000', '-ac', '1',
                    '-movflags', '+faststart', '-f', 'mp4',
                    tmp_out,
                ]
                res = subprocess.run(fb_cmd, capture_output=True, timeout=120.0, check=False)

            if res.returncode == 0 and os.path.isfile(tmp_out) and os.path.getsize(tmp_out) > 0:
                os.replace(tmp_out, dest_path)
                return True
    except Exception:
        pass
    finally:
        if os.path.exists(tmp_out):
            try:
                os.unlink(tmp_out)
            except OSError:
                pass
    return False


def main():
    parser = argparse.ArgumentParser(description='Process and segment text for TTS.')
    parser.add_argument('--workdir', default='', help='Work directory for segment files')
    parser.add_argument('--print-runtime-dir', action='store_true', help='Print per-user runtime dir and exit')
    parser.add_argument('--sync-settings', action='store_true', help='Validate and sync ~/.config/tts_settings')
    parser.add_argument('--doctor', action='store_true', help='Run health, socket, and permission audit')
    parser.add_argument('--fix', action='store_true', help='Auto-repair safe issues during --doctor')
    parser.add_argument('--assemble-mp3', nargs=2, metavar=('WORKDIR', 'DEST'), help='Assemble clean full MP3 from segment files')
    parser.add_argument('--assemble-m4b', nargs=2, metavar=('WORKDIR', 'DEST'), help='Assemble chaptered M4B audiobook from segment files')
    parser.add_argument('--title', default='Audiobook', help='Title for --assemble-m4b')
    parser.add_argument('--cover', default='', help='Optional cover image path for --assemble-m4b')
    parser.add_argument('--seg-count', type=int, default=0, help='Expected segment count for --assemble-mp3')
    parser.add_argument('--source-lang', default='auto', help='Source language code or auto')
    parser.add_argument('--pause-punctuation', default='no', help='yes/no')
    parser.add_argument('--first-chunk-max', type=int, default=140)
    parser.add_argument('--max-segment-chars', type=int, default=280)
    parser.add_argument('--filter-markdown', default='yes')
    parser.add_argument('--filter-urls', default='yes')
    parser.add_argument('--filter-code', default='no')
    parser.add_argument('--replace-symbols', default='yes')
    parser.add_argument('--use-lexicon', default='yes')
    parser.add_argument('--adaptive-prosody', default='yes')
    parser.add_argument('--restore-ocr-punct', default='no')
    parser.add_argument('--summarize', default='no')
    args = parser.parse_args()

    if args.print_runtime_dir:
        ensure_runtime_symlinks()
        print(get_runtime_dir())
        return

    if args.sync_settings:
        store = TTSSettingsStore()
        store.save({})
        return

    if args.doctor:
        audit = run_doctor_audit(fix=bool(args.fix))
        print(format_doctor_report(audit))
        sys.exit(0 if audit.get('ok') else 1)

    if args.assemble_mp3:
        wdir, dest = args.assemble_mp3
        ok = assemble_full_mp3(wdir, dest, expected_count=(args.seg_count or None))
        sys.exit(0 if ok else 1)

    if args.assemble_m4b:
        wdir, dest = args.assemble_m4b
        ok = assemble_m4b_audiobook(wdir, dest, title=args.title, cover_image=args.cover)
        sys.exit(0 if ok else 1)

    workdir = args.workdir or get_work_dir()
    raw_text = sys.stdin.read()
    if to_bool(args.summarize, False):
        raw_text = condense_or_summarize_text(raw_text)
    count = process_and_write_segments(
        raw_text=raw_text,
        workdir=workdir,
        source_lang=args.source_lang,
        pause_punctuation=to_bool(args.pause_punctuation, False),
        first_chunk_max=args.first_chunk_max,
        max_segment_chars=args.max_segment_chars,
        filter_markdown=to_bool(args.filter_markdown, True),
        filter_urls=to_bool(args.filter_urls, True),
        filter_code=to_bool(args.filter_code, False),
        replace_symbols=to_bool(args.replace_symbols, True),
        use_lexicon=to_bool(args.use_lexicon, True),
        adaptive_prosody=to_bool(args.adaptive_prosody, True),
        restore_ocr_punct=to_bool(args.restore_ocr_punct, False),
    )
    print(count)


if __name__ == '__main__':
    main()
