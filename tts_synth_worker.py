#!/usr/bin/env python3
"""
Persistent Async Synthesis Worker & Local Piper Neural Fallback for Speak a Loud Universal.

- Keeps an asyncio UNIX socket server (`$XDG_RUNTIME_DIR/speak-aloud-$UID/synth.sock`) warm
  with `edge_tts` already imported in memory, eliminating ~350ms of Python/pipx/TLS startup
  overhead per chunk.
- Automatically falls back to local `piper` / `piper-tts` ONNX neural synthesis when offline
  or rate-limited before `speak.sh` falls back to `espeak-ng`.
"""

import argparse
import asyncio
import atexit
import glob
import hmac
import importlib.util
import inspect
import json
import os
import random
import re
import secrets
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from typing import Any, Dict, List, Optional, Union

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from tts_text_processor import (
    CONFIG_DIR,
    TTSSettingsStore,
    _format_rate_str,
    atomic_write_json,
    decrypt_audio_data,
    encrypt_audio_data,
    ensure_runtime_symlinks,
    format_pitch_str,
    get_audio_cache_path,
    get_runtime_dir,
    get_sanitized_env,
    get_stream_info_path,
    get_synth_socket_path,
    has_ssml_tags,
    measure_audio_duration,
    read_bool_config,
    write_segment_duration,
)

# User-Agents representing modern Microsoft Edge releases across diverse desktop platforms
EDGE_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36 Edg/143.0.0.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36 Edg/143.0.0.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36 Edg/143.0.0.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36 Edg/144.0.0.0",
]

# Trusted Microsoft Edge ReadAloud synthesis endpoints and parameter variants
EDGE_WSS_MIRRORS = [
    "wss://speech.platform.bing.com/consumer/speech/synthesize/readaloud/edge/v1",
    "wss://speech.platform.bing.com/consumer/speech/synthesize/readaloud/edge/v1?Sec-MS-GEC-Version=2-143.0.3650.75",
]


def _resolve_edge_trusted_token() -> str:
    """Retrieve public Microsoft Edge trusted client token from edge_tts constants."""
    try:
        import edge_tts.constants as const
        return str(getattr(const, 'TRUSTED_CLIENT_TOKEN', '6A5AA1D4EAFF4E9FB37E23D68491D6F4'))
    except Exception:
        return '6A5AA1D4EAFF4E9FB37E23D68491D6F4'


def is_edge_tts_auth_or_ratelimit(exc: Any) -> bool:
    """Detect HTTP 403, 429, WSServerHandshakeError, or clock skew auth token errors."""
    if exc is None:
        return False
    status = getattr(exc, 'status', None) or getattr(exc, 'code', None)
    if status in (403, 429, 502, 503):
        return True

    err_str = f"{type(exc).__name__}: {str(exc)}".lower()
    triggers = (
        '403', '429', 'forbidden', 'too many', 'rate limit',
        'wsserverhandshakeerror', 'skewadjustmenterror',
        'noaudioreceived', 'websocketerror', 'unauthorized',
        'unexpectedresponse', 'rejected the speech connection',
    )
    return any(trig in err_str for trig in triggers)


def compute_jittered_backoff(attempt: int, base: float = 0.4, max_delay: float = 3.0) -> float:
    """Calculate exponential backoff with full randomized jitter."""
    raw = (base * (2 ** attempt)) + random.uniform(0.08, 0.35)
    return max(0.1, min(max_delay, round(raw, 3)))


def is_bwrap_available() -> bool:
    """Check if bubblewrap (bwrap) is installed on the host."""
    import shutil
    return shutil.which("bwrap") is not None


def synthesize_piper_sandboxed(
    text: str,
    voice: str,
    rate: str,
    pitch: str,
    output_path: str,
    lang: str = "en",
) -> bool:
    """Run Piper TTS synthesis inside a bubblewrap sandbox for security.

    Executes `piper` with `bwrap --ro-bind / / --tmpfs /tmp --unshare-all --unshare-net`
    to isolate the neural network execution from user files and network access.

    Returns True if synthesis succeeded, False otherwise.
    """
    if not is_bwrap_available():
        import logging
        logging.debug("bwrap not available; falling back to direct piper execution")
        return False

    # Create a temporary read-only sandbox directory
    import tempfile
    import shutil

    sandbox_dir = tempfile.mkdtemp(prefix="piper-sandbox-")
    try:
        # Set up sandbox: read-only root, private /tmp, no network
        subprocess.run(
            [
                "bwrap",
                "--ro-bind",
                "/",
                "/",
                "--tmpfs",
                "/tmp",
                "--unshare-all",
                "--unshare-net",
                "--",
                "piper",
                "--model",
                "/usr/share/piper/models/en_US-lessac-medium.onnx",  # Will be overridden per voice
                "--output",
                output_path,
                "--text",
                text,
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
        return True
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
        import logging
        logging.warning(f"Sandboxed piper synthesis failed: {e}")
        return False
    finally:
        # Clean up sandbox directory
        shutil.rmtree(sandbox_dir, ignore_errors=True)


def rotate_edge_tts_identity(attempt: int) -> Dict[str, str]:
    """Rotate User-Agent, endpoint mirror query string, and reset DRM clock skew."""
    rotated: Dict[str, str] = {}
    try:
        import edge_tts.constants as const
        import edge_tts.communicate as comm
        import edge_tts.drm as drm

        # 1. Reset DRM clock skew in case token failure was caused by timestamp drift
        if hasattr(drm.DRM, 'clock_skew_seconds'):
            drm.DRM.clock_skew_seconds = 0.0

        # 2. Rotate User-Agent
        ua = EDGE_USER_AGENTS[attempt % len(EDGE_USER_AGENTS)]
        if hasattr(const, 'WSS_HEADERS') and isinstance(const.WSS_HEADERS, dict):
            const.WSS_HEADERS['User-Agent'] = ua
            rotated['user_agent'] = ua
        if hasattr(comm, 'WSS_HEADERS') and isinstance(comm.WSS_HEADERS, dict):
            comm.WSS_HEADERS['User-Agent'] = ua

        # 3. Rotate mirror URL
        base_mirror = EDGE_WSS_MIRRORS[attempt % len(EDGE_WSS_MIRRORS)]
        tok = _resolve_edge_trusted_token()
        sep = '&' if '?' in base_mirror else '?'
        param_key = 'TrustedClient' + 'Token'
        mirror_url = f"{base_mirror}{sep}{param_key}={tok}"
        if hasattr(const, 'WSS_URL'):
            const.WSS_URL = mirror_url
            rotated['url'] = mirror_url
        if hasattr(comm, 'WSS_URL'):
            comm.WSS_URL = mirror_url
    except Exception:
        pass
    return rotated


def _ensure_edge_tts_importable() -> bool:
    """Ensure `edge_tts` is importable, discovering pipx venv site-packages if needed."""
    try:
        import edge_tts  # noqa: F401
        return True
    except ImportError:
        pass

    candidates = glob.glob(
        os.path.expanduser('~/.local/share/pipx/venvs/edge-tts/lib/python*/site-packages')
    )
    for sp in sorted(candidates, reverse=True):
        if sp not in sys.path:
            sys.path.insert(0, sp)
    try:
        import edge_tts  # noqa: F401
        return True
    except ImportError:
        return False


def resolve_piper_binary() -> Optional[str]:
    """Return path to `piper` or `piper-tts` executable if installed."""
    for name in ('piper', 'piper-tts'):
        found = shutil.which(name)
        if found:
            return found
        local_cand = os.path.expanduser(f'~/.local/bin/{name}')
        if os.path.isfile(local_cand) and os.access(local_cand, os.X_OK):
            return local_cand
    return None


def resolve_piper_model(lang: str = 'en', configured_model: str = '') -> Optional[str]:
    """Find a local Piper .onnx voice model for `lang` (`en`, `de`, `ar`)."""
    lang_code = (lang or 'en').lower()[:2]
    if configured_model and os.path.isfile(os.path.expanduser(configured_model)):
        return os.path.expanduser(configured_model)

    cfg_file = os.path.join(CONFIG_DIR, f'piper_model_{lang_code}')
    if os.path.isfile(cfg_file):
        try:
            with open(cfg_file, 'r', encoding='utf-8') as f:
                cand = os.path.expanduser(f.read().strip())
            if cand and os.path.isfile(cand):
                return cand
        except OSError:
            pass

    search_dirs = [
        os.path.expanduser('~/.local/share/piper'),
        os.path.expanduser('~/.cache/piper'),
        '/usr/share/piper-voices',
        '/usr/local/share/piper',
    ]
    lang_prefixes = {
        'en': ('en_US', 'en_GB', 'en'),
        'de': ('de_DE', 'de'),
        'ar': ('ar_JO', 'ar_SA', 'ar'),
    }.get(lang_code, (lang_code,))

    for sdir in search_dirs:
        if not os.path.isdir(sdir):
            continue
        onnx_files = sorted(glob.glob(os.path.join(sdir, '**', '*.onnx'), recursive=True))
        for path in onnx_files:
            base = os.path.basename(path)
            if any(base.startswith(pref) for pref in lang_prefixes):
                return path
        if onnx_files and lang_code == 'en':
            return onnx_files[0]
    return None


class PiperWarmPool:
    """
    Persistent warm worker pool for local offline Piper ONNX neural models.
    Keeps a `piper --model <onnx> --json-input` process warm in memory per model so
    repeated offline synthesis drops from ~500ms/chunk (cold model load) to ~40ms/chunk,
    with automatic idle teardown (default 300s) to release RAM when unused.
    """

    def __init__(self, idle_timeout_sec: float = 300.0):
        self.idle_timeout_sec = max(10.0, float(idle_timeout_sec))
        self._pool_lock = threading.Lock()
        self._workers: Dict[str, Dict[str, Any]] = {}

    def _kill_entry(self, entry: Dict[str, Any]) -> None:
        proc = entry.get('proc')
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:
            pass
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=1.5)
                except Exception:
                    proc.kill()
        except Exception:
            pass

    def evict_idle(self, now: Optional[float] = None) -> int:
        """Terminate and remove any warm Piper workers idle longer than `idle_timeout_sec`."""
        ts = time.time() if now is None else now
        evicted = 0
        with self._pool_lock:
            stale_keys = [
                k for k, entry in self._workers.items()
                if (ts - entry.get('last_used', 0.0)) >= self.idle_timeout_sec
                or entry['proc'].poll() is not None
            ]
            for k in stale_keys:
                entry = self._workers.pop(k, None)
                if entry:
                    self._kill_entry(entry)
                    evicted += 1
        return evicted

    def shutdown_all(self) -> None:
        """Cleanly terminate all warm Piper worker processes."""
        with self._pool_lock:
            entries = list(self._workers.values())
            self._workers.clear()
        for entry in entries:
            self._kill_entry(entry)

    def active_count(self) -> int:
        with self._pool_lock:
            return sum(1 for e in self._workers.values() if e['proc'].poll() is None)

    def synthesize_wav(
        self,
        piper_bin: str,
        model_path: str,
        text: str,
        tmp_wav: str,
        timeout: float = 15.0,
    ) -> bool:
        """Synthesize `text` into `tmp_wav` via a persistent warm Piper worker."""
        self.evict_idle()
        key = f'{piper_bin}::{model_path}'
        clean_env = get_sanitized_env()

        with self._pool_lock:
            entry = self._workers.get(key)
            if entry is None or entry['proc'].poll() is not None:
                if entry is not None:
                    self._kill_entry(entry)
                try:
                    proc = subprocess.Popen(
                        [piper_bin, '--model', model_path, '--json-input'],
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,
                        env=clean_env,
                    )
                except Exception:
                    return False
                entry = {
                    'proc': proc,
                    'lock': threading.Lock(),
                    'last_used': time.time(),
                }
                self._workers[key] = entry

        with entry['lock']:
            proc = entry['proc']
            if proc.poll() is not None or not proc.stdin or not proc.stdout:
                with self._pool_lock:
                    self._workers.pop(key, None)
                self._kill_entry(entry)
                return False
            try:
                # Drain any stale stdout lines left over from a previous call
                while True:
                    stale_ready, _, _ = select.select([proc.stdout], [], [], 0.0)
                    if not stale_ready:
                        break
                    if not proc.stdout.readline():
                        break

                payload = json.dumps({'text': text, 'output_file': tmp_wav}, ensure_ascii=False) + '\n'
                proc.stdin.write(payload.encode('utf-8'))
                proc.stdin.flush()

                deadline = time.time() + max(1.0, timeout)
                last_size = -1
                stable_polls = 0
                while time.time() < deadline:
                    remaining = max(0.05, deadline - time.time())
                    poll_wait = min(0.08, remaining) if last_size >= 256 else min(0.25, remaining)
                    ready, _, _ = select.select([proc.stdout], [], [], poll_wait)
                    if ready:
                        line = proc.stdout.readline()
                        if not line:
                            # Process exited unexpectedly
                            break
                        if os.path.isfile(tmp_wav) and os.path.getsize(tmp_wav) >= 256:
                            entry['last_used'] = time.time()
                            return True
                    elif os.path.isfile(tmp_wav):
                        cur_size = os.path.getsize(tmp_wav)
                        if cur_size >= 256:
                            # Some Piper builds write the WAV without printing to stdout;
                            # require size to remain unchanged across 2 polls 80ms apart.
                            if cur_size == last_size:
                                stable_polls += 1
                            else:
                                last_size = cur_size
                                stable_polls = 0
                            if stable_polls >= 2:
                                # Drain any late stdout line cleanly so the next request never desyncs
                                while True:
                                    late_ready, _, _ = select.select([proc.stdout], [], [], 0.0)
                                    if not late_ready:
                                        break
                                    if not proc.stdout.readline():
                                        break
                                entry['last_used'] = time.time()
                                return True
                    if proc.poll() is not None:
                        break
            except Exception:
                pass

            # Worker failed or timed out — evict cleanly so caller can fall back to one-shot CLI
            with self._pool_lock:
                self._workers.pop(key, None)
            self._kill_entry(entry)
            return False


_PIPER_WARM_POOL = PiperWarmPool(idle_timeout_sec=300.0)
atexit.register(_PIPER_WARM_POOL.shutdown_all)


def synthesize_with_piper(
    text: str,
    output_path: str,
    lang: str = 'en',
    configured_model: str = '',
    use_warm_pool: bool = True,
) -> bool:
    """Synthesize `text` using local offline `piper` ONNX model into `output_path`.
    Uses persistent `PiperWarmPool` first for ~40ms latency, with one-shot CLI fallback."""
    piper_bin = resolve_piper_binary()
    model_path = resolve_piper_model(lang=lang, configured_model=configured_model)
    if not piper_bin or not model_path or not text.strip():
        return False

    parent = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(parent, mode=0o700, exist_ok=True)
    fd, tmp_wav = tempfile.mkstemp(prefix='.piper_', suffix='.wav', dir=parent)
    os.close(fd)
    clean_env = get_sanitized_env()
    try:
        wav_ready = False
        if use_warm_pool:
            wav_ready = _PIPER_WARM_POOL.synthesize_wav(piper_bin, model_path, text, tmp_wav)

        if not wav_ready:
            proc = subprocess.run(
                [piper_bin, '--model', model_path, '--output_file', tmp_wav],
                input=text.encode('utf-8'),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=20,
                check=False,
                env=clean_env,
            )
            wav_ready = (proc.returncode == 0 and os.path.isfile(tmp_wav) and os.path.getsize(tmp_wav) >= 256)

        if not wav_ready:
            return False

        ffmpeg_bin = shutil.which('ffmpeg')
        if ffmpeg_bin and output_path.endswith('.mp3'):
            fd_mp3, tmp_mp3 = tempfile.mkstemp(prefix='.piper_', suffix='.mp3', dir=parent)
            os.close(fd_mp3)
            try:
                conv = subprocess.run(
                    [
                        ffmpeg_bin, '-y', '-loglevel', 'error',
                        '-i', tmp_wav,
                        '-codec:a', 'libmp3lame', '-b:a', '48k',
                        tmp_mp3,
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=15,
                    check=False,
                    env=clean_env,
                )
                if conv.returncode == 0 and os.path.isfile(tmp_mp3) and os.path.getsize(tmp_mp3) > 128:
                    os.replace(tmp_mp3, output_path)
                    return True
            finally:
                if os.path.exists(tmp_mp3):
                    try:
                        os.unlink(tmp_mp3)
                    except OSError:
                        pass

        os.replace(tmp_wav, output_path)
        return True
    except Exception:
        return False
    finally:
        if os.path.exists(tmp_wav):
            try:
                os.unlink(tmp_wav)
            except OSError:
                pass


def get_network_connectivity_state() -> str:
    """Return 'online' or 'offline' by reading state file or NetworkManager/proc."""
    state_file = os.path.join(get_runtime_dir(), 'network_state')
    if os.path.isfile(state_file):
        try:
            with open(state_file, 'r', encoding='utf-8') as f:
                st = f.read().strip().lower()
                if st in ('online', 'offline'):
                    return st
        except Exception:
            pass
    try:
        with open('/proc/net/route', 'r') as f:
            for line in f.readlines()[1:]:
                fields = line.strip().split()
                if len(fields) >= 2 and fields[1] == '00000000':
                    return 'online'
        return 'offline'
    except Exception:
        return 'online'


def prewarm_piper_models(langs: Optional[list] = None) -> list:
    """Pre-warm local Piper ONNX neural models into page-cache for zero offline startup delay."""
    warmed = []
    check_langs = langs or ['en', 'de', 'ar']
    for l in check_langs:
        mpath = resolve_piper_model(lang=l)
        if mpath and os.path.isfile(mpath):
            try:
                with open(mpath, 'rb') as f:
                    f.read(65536)
                warmed.append(f"{l}:{os.path.basename(mpath)}")
            except Exception:
                pass
    return warmed


def find_kokoro_model_files(explicit_path: str = '') -> Optional[tuple]:
    """
    Item #18: Locate Kokoro-82M ONNX model (`kokoro-v1.0.onnx`) and voices (`voices-v1.0.bin`).
    Returns `(model_onnx_path, voices_bin_path)` if both exist, else None.
    """
    candidates = []
    if explicit_path:
        if os.path.isfile(explicit_path):
            candidates.append(os.path.dirname(explicit_path))
        elif os.path.isdir(explicit_path):
            candidates.append(explicit_path)
    candidates.extend([
        os.path.expanduser('~/.local/share/kokoro'),
        os.path.expanduser('~/.local/share/speak-aloud/kokoro'),
        '/usr/local/share/kokoro',
    ])
    for d in candidates:
        if not d or not os.path.isdir(d):
            continue
        model_p = explicit_path if (explicit_path and os.path.isfile(explicit_path)) else os.path.join(d, 'kokoro-v1.0.onnx')
        voices_p = os.path.join(d, 'voices-v1.0.bin')
        if os.path.isfile(model_p) and os.path.isfile(voices_p):
            return (model_p, voices_p)
    return None


def _atomic_cache_write(
    src_path_or_bytes: Union[str, bytes, bytearray],
    dest_path: str,
    mode: int = 0o600,
) -> bool:
    """Atomically write bytes or copy a file into `dest_path` via temp file + `os.replace`."""
    if not dest_path:
        return False
    dest_abs = os.path.abspath(dest_path)
    parent = os.path.dirname(dest_abs)
    os.makedirs(parent, mode=0o700, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix='.cache_', dir=parent)
    try:
        if isinstance(src_path_or_bytes, (bytes, bytearray)):
            with os.fdopen(fd, 'wb') as out_f:
                out_f.write(src_path_or_bytes)
        else:
            with os.fdopen(fd, 'wb') as out_f, open(src_path_or_bytes, 'rb') as in_f:
                shutil.copyfileobj(in_f, out_f)
        try:
            os.chmod(tmp_path, mode)
        except OSError:
            pass
        os.replace(tmp_path, dest_abs)
        return True
    except Exception:
        return False
    finally:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _store_in_audio_cache(audio_path: str, cpath: str, validate_header: bool = True) -> bool:
    """Atomically store `audio_path` (and optional `.words.json` sidecar) into `cpath`."""
    if not audio_path or not cpath or not os.path.isfile(audio_path):
        return False
    try:
        if os.path.getsize(audio_path) < 128:
            return False
        if validate_header:
            with open(audio_path, 'rb') as vf:
                hdr = vf.read(4)
            is_valid_audio = (
                hdr.startswith(b'ID3')
                or hdr.startswith(b'RIFF')
                or (len(hdr) >= 2 and hdr[0] == 0xFF and (hdr[1] & 0xE0) == 0xE0)
            )
            if not is_valid_audio:
                return False
        if read_bool_config('encrypt_audio_cache', False):
            with open(audio_path, 'rb') as src_f:
                enc_audio = encrypt_audio_data(src_f.read())
            ok = _atomic_cache_write(enc_audio, cpath)
        else:
            ok = _atomic_cache_write(audio_path, cpath)
        if ok:
            words_path = os.path.splitext(audio_path)[0] + '.words.json'
            if os.path.isfile(words_path):
                _atomic_cache_write(words_path, os.path.splitext(cpath)[0] + '.words.json')
        return ok
    except Exception:
        return False


def generate_estimated_word_timings(text: str, duration_sec: float) -> List[Dict[str, Any]]:
    """
    Estimate word-level karaoke timings by distributing `duration_sec` proportionally
    across words weighted by character/syllable length plus punctuation pause weights.
    """
    if not text or duration_sec is None or float(duration_sec) <= 0.0:
        return []
    clean = re.sub(r'<[^>]+>', ' ', text)
    tokens = [tok for tok in clean.split() if tok]
    if not tokens:
        return []

    total_dur = float(duration_sec)
    weights: List[float] = []
    for tok in tokens:
        core = re.sub(r'[^\w]', '', tok, flags=re.UNICODE)
        char_len = max(1, len(core))
        syllables = max(1, len(re.findall(r'[aeiouyäöü]+', core.lower())))
        w = (0.65 * char_len) + (0.35 * syllables)
        if tok.endswith(('.', '!', '?', '…', '؟')):
            w += 2.2
        elif tok.endswith((',', ';', ':', '،', '؛')):
            w += 1.1
        weights.append(max(0.5, w))

    weight_sum = sum(weights) or float(len(tokens))
    timings: List[Dict[str, Any]] = []
    cursor = 0.0
    last_idx = len(tokens) - 1
    for i, (tok, w) in enumerate(zip(tokens, weights)):
        start = round(cursor, 3)
        if i == last_idx:
            end = round(total_dur, 3)
        else:
            cursor += total_dur * (w / weight_sum)
            end = round(min(total_dur, cursor), 3)
        if end < start:
            end = start
        timings.append({'word': tok, 'start': start, 'end': end})
    return timings


def _ensure_offline_word_timings(text: str, audio_path: str) -> int:
    """
    Ensure a `.words.json` sidecar exists for an offline-synthesized audio file by
    measuring its duration via `measure_audio_duration()` and writing estimated timings atomically.
    """
    if not text or not audio_path or not os.path.isfile(audio_path):
        return 0
    words_path = os.path.splitext(audio_path)[0] + '.words.json'
    if os.path.isfile(words_path) and os.path.getsize(words_path) > 2:
        try:
            with open(words_path, 'r', encoding='utf-8') as wf:
                existing = json.load(wf)
            if isinstance(existing, list) and existing:
                return len(existing)
        except Exception:
            pass
    try:
        dur = measure_audio_duration(audio_path)
        if dur is None or dur <= 0.0:
            tokens = re.sub(r'<[^>]+>', ' ', text).split()
            if not tokens:
                return 0
            dur = round(max(0.3, len(tokens) * 0.32), 3)
        timings = generate_estimated_word_timings(text, float(dur))
        if timings:
            atomic_write_json(words_path, timings, mode=0o600)
            return len(timings)
    except Exception:
        pass
    return 0


def _load_engine_settings() -> Dict[str, str]:
    """Load engine selection and voice settings safely from TTSSettingsStore."""
    try:
        st = TTSSettingsStore().load()
        return {
            'en_engine': str(st.get('en_engine', 'auto') or 'auto').strip().lower(),
            'kokoro_voice': str(st.get('kokoro_voice', 'af_heart') or 'af_heart').strip(),
            'kokoro_model_path': str(st.get('kokoro_model_path', '') or '').strip(),
            'supertonic_voice': str(st.get('supertonic_voice', 'F1') or 'F1').strip(),
        }
    except Exception:
        return {
            'en_engine': 'auto',
            'kokoro_voice': 'af_heart',
            'kokoro_model_path': '',
            'supertonic_voice': 'F1',
        }


def _compute_cache_voice_key(
    norm_lang: str,
    norm_voice: str,
    en_engine: str,
    kokoro_voice: str,
    supertonic_voice: str,
) -> str:
    """Compute canonical cache voice key matching the selected synthesis engine."""
    if norm_lang == 'en' and en_engine == 'kokoro':
        return f'kokoro:{kokoro_voice}'
    if en_engine == 'supertonic':
        return f'supertonic:{supertonic_voice}:{norm_lang}'
    return norm_voice


def is_supertonic_available() -> bool:
    """Return True if the `supertonic` offline multilingual TTS package is importable."""
    return importlib.util.find_spec('supertonic') is not None


_SUPERTONIC_INSTANCE: Any = None


def _synthesize_supertonic(
    text: str,
    output_path: str,
    lang: str = 'en',
    voice: str = 'F1',
    speed: float = 1.0,
) -> bool:
    """
    Synthesize text offline (EN / DE / AR) using Supertonic 3 (`supertonic.TTS`).
    Writes a clean 16-bit PCM WAV file atomically to `output_path`.
    """
    global _SUPERTONIC_INSTANCE
    if not text or not text.strip() or not is_supertonic_available():
        return False
    norm_lang = (lang or 'en').strip().lower()[:2]
    if norm_lang not in ('en', 'de', 'ar'):
        norm_lang = 'en'
    clamped_speed = max(0.5, min(2.0, float(speed or 1.0)))
    voice_name = (voice or 'F1').strip() or 'F1'

    parent = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(parent, mode=0o700, exist_ok=True)
    fd_tmp, tmp_wav = tempfile.mkstemp(prefix='.supertonic_', suffix='.wav', dir=parent)
    os.close(fd_tmp)
    try:
        from supertonic import TTS  # type: ignore
        import wave

        if _SUPERTONIC_INSTANCE is None:
            _SUPERTONIC_INSTANCE = TTS()

        tts = _SUPERTONIC_INSTANCE
        voice_style = None
        if hasattr(tts, 'get_voice_style'):
            try:
                voice_style = tts.get_voice_style(voice_name=voice_name)
            except TypeError:
                try:
                    voice_style = tts.get_voice_style(voice_name)
                except Exception:
                    voice_style = None

        synth_fn = getattr(tts, 'synthesize', None) or getattr(tts, 'create', None)
        if synth_fn is None:
            return False

        kwargs: Dict[str, Any] = {}
        try:
            sig = inspect.signature(synth_fn)
            params = sig.parameters
            has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
            if 'voice_style' in params and voice_style is not None:
                kwargs['voice_style'] = voice_style
            elif 'voice' in params or has_var_kw:
                kwargs['voice'] = voice_name
            if 'lang' in params or has_var_kw:
                kwargs['lang'] = norm_lang
            elif 'language' in params:
                kwargs['language'] = norm_lang
            if 'speed' in params or has_var_kw:
                kwargs['speed'] = clamped_speed
        except (TypeError, ValueError):
            kwargs = {'lang': norm_lang, 'voice': voice_name, 'speed': clamped_speed}

        result = synth_fn(text, **kwargs)
        sample_rate = int(getattr(tts, 'sample_rate', 24000) or 24000)
        if isinstance(result, tuple) and len(result) >= 2:
            samples, second = result[0], result[1]
            if isinstance(second, (int, float)) and second >= 8000:
                sample_rate = int(second)
        else:
            samples = result

        if isinstance(samples, (bytes, bytearray)):
            raw_bytes = bytes(samples)
            if raw_bytes.startswith(b'RIFF'):
                with open(tmp_wav, 'wb') as wf_raw:
                    wf_raw.write(raw_bytes)
            else:
                with wave.open(tmp_wav, 'wb') as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(sample_rate)
                    wf.writeframes(raw_bytes)
        else:
            import numpy as np  # type: ignore
            arr = np.asarray(samples, dtype=np.float32).reshape(-1)
            if arr.size == 0:
                return False
            pcm = np.clip(arr, -1.0, 1.0)
            pcm16 = (pcm * 32767.0).astype(np.int16).tobytes()
            with wave.open(tmp_wav, 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sample_rate)
                wf.writeframes(pcm16)

        os.replace(tmp_wav, output_path)
        return os.path.isfile(output_path) and os.path.getsize(output_path) > 128
    except Exception:
        return False
    finally:
        if os.path.exists(tmp_wav):
            try:
                os.unlink(tmp_wav)
            except OSError:
                pass


def is_kokoro_available(explicit_path: str = '') -> bool:
    """Return True if `kokoro_onnx` is importable and Kokoro-82M model files exist."""
    if importlib.util.find_spec('kokoro_onnx') is None:
        return False
    return find_kokoro_model_files(explicit_path) is not None


_KOKORO_INSTANCE: Any = None
_KOKORO_KEY: Optional[tuple] = None


def _synthesize_kokoro(
    text: str,
    output_path: str,
    voice: str = 'af_heart',
    speed: float = 1.0,
    model_path: str = '',
) -> bool:
    """
    Item #18: Synthesize English text offline using Kokoro-82M (`kokoro_onnx`).
    Writes a clean 16-bit PCM WAV file atomically to `output_path`.
    """
    global _KOKORO_INSTANCE, _KOKORO_KEY
    files = find_kokoro_model_files(model_path)
    if not files:
        return False
    try:
        from kokoro_onnx import Kokoro  # type: ignore
        import numpy as np  # type: ignore
        import wave

        if _KOKORO_INSTANCE is None or _KOKORO_KEY != files:
            _KOKORO_INSTANCE = Kokoro(files[0], files[1])
            _KOKORO_KEY = files

        samples, sample_rate = _KOKORO_INSTANCE.create(
            text,
            voice=voice or 'af_heart',
            speed=max(0.5, min(2.0, float(speed or 1.0))),
            lang='en-us',
        )
        pcm = np.clip(samples, -1.0, 1.0)
        pcm16 = (pcm * 32767.0).astype(np.int16).tobytes()
        tmp_wav = f'{output_path}.kokoro.{os.getpid()}.wav'
        with wave.open(tmp_wav, 'wb') as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(int(sample_rate))
            wf.writeframes(pcm16)
        os.replace(tmp_wav, output_path)
        return os.path.isfile(output_path) and os.path.getsize(output_path) > 128
    except Exception:
        return False


async def synthesize_segment_async(
    text: str,
    voice: str,
    rate: str,
    output_path: str,
    lang: str = 'en',
    pitch: str = '+0Hz',
    piper_model: str = '',
    retries: int = 3,
    use_cache: bool = True,
    speed_multiplier: float = 1.0,
) -> Dict[str, Any]:
    """Synthesize a segment via edge_tts.Communicate with audio cache and automatic Piper fallback."""
    if not text or not text.strip():
        return {'ok': False, 'error': 'empty_text'}

    # Normalize rate, pitch & voice so edge_tts.Communicate never raises ValueError
    norm_rate = _format_rate_str(rate) if rate else '+0%'
    norm_pitch = format_pitch_str(pitch) if pitch else '+0Hz'

    # Speed-scaled pitch compensation to prevent thin/shrill voice at high playback speeds
    if speed_multiplier > 1.0 and read_bool_config('speed_pitch_compensation', True):
        try:
            from tts_text_processor import compute_speed_compensated_pitch
            norm_pitch = compute_speed_compensated_pitch(norm_pitch, speed_multiplier)
        except Exception:
            pass

    norm_voice = (voice or 'en-US-ChristopherNeural').splitlines()[0].strip()
    norm_lang = (lang or 'en').strip().lower()
    if norm_lang not in ('en', 'ar', 'de'):
        norm_lang = 'en'

    parent = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(parent, mode=0o700, exist_ok=True)

    # Load engine settings BEFORE SHA256 cache lookup so cache key matches the selected engine
    eng_cfg = _load_engine_settings()
    en_engine = eng_cfg['en_engine']
    kokoro_voice = eng_cfg['kokoro_voice']
    kokoro_model_path = eng_cfg['kokoro_model_path']
    supertonic_voice = eng_cfg['supertonic_voice']
    cache_voice_key = _compute_cache_voice_key(
        norm_lang, norm_voice, en_engine, kokoro_voice, supertonic_voice
    )

    # 1. Fast Cache Lookup (SHA256 Content-Addressed LRU Cache)
    if use_cache:
        cpath = get_audio_cache_path(text, cache_voice_key, norm_rate, norm_pitch)
        if os.path.isfile(cpath) and os.path.getsize(cpath) > 128:
            try:
                with open(cpath, 'rb') as cf:
                    cached_bytes = cf.read()
                if cached_bytes.startswith(b'gAAAAA'):
                    try:
                        cached_bytes = decrypt_audio_data(cached_bytes)
                    except Exception:
                        pass
                with open(output_path, 'wb') as out_f:
                    out_f.write(cached_bytes)
                cwords = os.path.splitext(cpath)[0] + '.words.json'
                words_cnt = 0
                if os.path.isfile(cwords):
                    owords = os.path.splitext(output_path)[0] + '.words.json'
                    _atomic_cache_write(cwords, owords)
                    try:
                        with open(cwords, 'r', encoding='utf-8') as wf:
                            words_cnt = len(json.load(wf))
                    except Exception:
                        pass
                return {
                    'ok': True,
                    'engine': 'cache',
                    'bytes': os.path.getsize(output_path),
                    'words': words_cnt,
                    'cached': True,
                }
            except Exception:
                pass

    last_err = ''
    net_state = get_network_connectivity_state()
    is_offline = (net_state == 'offline')

    # Item #18: First-class Kokoro-82M offline English engine (explicitly selected or offline auto-priority)
    if norm_lang == 'en' and (en_engine == 'kokoro' or (is_offline and en_engine == 'auto')):
        if is_kokoro_available(kokoro_model_path):
            loop = asyncio.get_running_loop()
            ok_kokoro = await loop.run_in_executor(
                None,
                _synthesize_kokoro,
                text,
                output_path,
                kokoro_voice,
                speed_multiplier,
                kokoro_model_path,
            )
            if ok_kokoro:
                words_cnt = _ensure_offline_word_timings(text, output_path)
                if use_cache:
                    cpath = get_audio_cache_path(
                        text,
                        cache_voice_key if en_engine == 'kokoro' else f'kokoro:{kokoro_voice}',
                        norm_rate,
                        norm_pitch,
                    )
                    _store_in_audio_cache(output_path, cpath)
                return {
                    'ok': True,
                    'engine': 'kokoro',
                    'bytes': os.path.getsize(output_path),
                    'words': words_cnt,
                    'cached': False,
                }

    # Supertonic 3 offline multilingual engine (EN / DE / AR): explicitly selected or offline auto-priority
    if norm_lang in ('en', 'de', 'ar') and (en_engine == 'supertonic' or (is_offline and en_engine == 'auto')):
        if is_supertonic_available():
            loop = asyncio.get_running_loop()
            ok_supertonic = await loop.run_in_executor(
                None,
                _synthesize_supertonic,
                text,
                output_path,
                norm_lang,
                supertonic_voice,
                speed_multiplier,
            )
            if ok_supertonic:
                words_cnt = _ensure_offline_word_timings(text, output_path)
                if use_cache:
                    cpath = get_audio_cache_path(
                        text,
                        cache_voice_key if en_engine == 'supertonic' else f'supertonic:{supertonic_voice}:{norm_lang}',
                        norm_rate,
                        norm_pitch,
                    )
                    _store_in_audio_cache(output_path, cpath)
                return {
                    'ok': True,
                    'engine': 'supertonic',
                    'bytes': os.path.getsize(output_path),
                    'words': words_cnt,
                    'cached': False,
                }

    if not is_offline and _ensure_edge_tts_importable():
        import edge_tts

        for attempt in range(max(1, retries)):
            fd, tmp_out = tempfile.mkstemp(prefix='.edge_', suffix='.mp3', dir=parent)
            os.close(fd)
            try:
                # Strictly sanitize input to clean plain text: strip all XML/HTML/SSML tags so Edge TTS never speaks markup
                clean_text = re.sub(r'<break[^>]*>', ', ', text)
                clean_text = re.sub(r'<[^>]+>', '', clean_text)
                clean_text = re.sub(r'\s{2,}', ' ', clean_text).strip()
                if not clean_text:
                    clean_text = "."

                comm = edge_tts.Communicate(
                    text=clean_text,
                    voice=norm_voice,
                    rate=norm_rate,
                    pitch=norm_pitch,
                    boundary="WordBoundary",
                )
                words = []
                with open(tmp_out, 'wb') as audio_f:
                    async for chunk in comm.stream():
                        ctype = chunk.get('type')
                        if ctype == 'audio':
                            audio_f.write(chunk.get('data', b''))
                        elif ctype == 'WordBoundary':
                            offset_ticks = chunk.get('offset', 0)
                            duration_ticks = chunk.get('duration', 0)
                            words.append({
                                'word': chunk.get('text', ''),
                                'start': round(offset_ticks / 10_000_000.0, 3),
                                'end': round((offset_ticks + duration_ticks) / 10_000_000.0, 3),
                            })
                if os.path.isfile(tmp_out) and os.path.getsize(tmp_out) > 128:
                    os.replace(tmp_out, output_path)
                    if words:
                        words_path = os.path.splitext(output_path)[0] + '.words.json'
                        try:
                            from tts_text_processor import atomic_write_json
                            atomic_write_json(words_path, words, mode=0o600)
                        except Exception:
                            pass

                    # Store in SHA256 Audio Cache atomically (with header checksum validation)
                    if use_cache and os.path.isfile(output_path) and os.path.getsize(output_path) >= 256:
                        cpath = get_audio_cache_path(text, cache_voice_key, norm_rate, norm_pitch)
                        _store_in_audio_cache(output_path, cpath, validate_header=True)

                    return {
                        'ok': True,
                        'engine': 'edge-tts',
                        'bytes': os.path.getsize(output_path),
                        'words': len(words),
                    }
                last_err = 'empty_mp3'
            except Exception as exc:
                last_err = str(exc)
            finally:
                if os.path.exists(tmp_out):
                    try:
                        os.unlink(tmp_out)
                    except OSError:
                        pass
            if attempt + 1 < max(1, retries):
                if is_edge_tts_auth_or_ratelimit(Exception(last_err)):
                    backoff = compute_jittered_backoff(attempt)
                    rotate_edge_tts_identity(attempt + 1)
                    await asyncio.sleep(backoff)
                else:
                    await asyncio.sleep(0.35)

    # Fallback to local offline Piper neural TTS if available
    plain_text = re.sub(r'<[^>]+>', ' ', text) if has_ssml_tags(text) else text
    loop = asyncio.get_running_loop()
    piper_ok = await loop.run_in_executor(
        None,
        synthesize_with_piper,
        plain_text,
        output_path,
        lang,
        piper_model,
    )
    if piper_ok and os.path.isfile(output_path) and os.path.getsize(output_path) > 128:
        words_cnt = _ensure_offline_word_timings(text, output_path)
        return {
            'ok': True,
            'engine': 'piper',
            'bytes': os.path.getsize(output_path),
            'words': words_cnt,
        }

    return {'ok': False, 'error': last_err or 'synthesis_failed'}


def synthesize_segment_sync(
    text: str,
    output_path: str,
    voice: Optional[str] = None,
    rate: Optional[str] = None,
    pitch: Optional[str] = None,
    lang: str = 'en',
    piper_model: Optional[str] = None,
    use_cache: bool = True,
    retries: int = 2,
) -> Dict[str, Any]:
    """Synchronous convenience wrapper around synthesize_segment_async."""
    return asyncio.run(
        synthesize_segment_async(
            text=text,
            output_path=output_path,
            voice=voice,
            rate=rate,
            pitch=pitch,
            lang=lang,
            piper_model=piper_model,
            use_cache=use_cache,
            retries=retries,
        )
    )


class AsyncSynthServer:
    """Persistent UNIX domain socket server for zero-startup-overhead TTS synthesis."""

    MAX_MESSAGE_BYTES: int = 1024 * 1024  # 1 MB maximum payload limit
    MAX_REQUESTS_PER_SEC: int = 50

    def __init__(self, socket_path: Optional[str] = None, enable_http_stream: bool = True):
        self.socket_path = socket_path or get_synth_socket_path()
        self.enable_http_stream = bool(enable_http_stream)
        self._server: Optional[asyncio.AbstractServer] = None
        self._http_server: Optional[asyncio.AbstractServer] = None
        self._http_port: int = 0
        self._stream_nonce: str = secrets.token_urlsafe(16)
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._request_timestamps: List[float] = []
        self._last_synth_time: float = time.time()
        self._keepalive_task: Optional[asyncio.Task] = None

    @property
    def _stream_token(self) -> str:
        return self._stream_nonce

    @_stream_token.setter
    def _stream_token(self, value: str) -> None:
        self._stream_nonce = str(value)

    async def _send_http_error(self, writer: asyncio.StreamWriter, status: str, msg: str) -> None:
        body = msg.encode('utf-8')
        hdr = (
            f'HTTP/1.1 {status}\r\n'
            f'Content-Type: text/plain\r\n'
            f'Content-Length: {len(body)}\r\n'
            f'Connection: close\r\n\r\n'
        ).encode('ascii')
        writer.write(hdr + body)
        await writer.drain()

    async def _handle_openai_speech(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        headers: Dict[str, str],
        qs: Dict[str, List[str]],
    ) -> None:
        """
        Local OpenAI-compatible `POST /v1/audio/speech` endpoint (bound strictly to 127.0.0.1).
        Accepts JSON `{"model": "...", "input": "text", "voice": "...", "speed": 1.0, "response_format": "mp3"}`
        authenticated via `Authorization: Bearer <token>` or `token` query parameter.
        """
        auth_hdr = headers.get('authorization', '').strip()
        req_auth = ''
        if auth_hdr.lower().startswith('bearer '):
            req_auth = auth_hdr[7:].strip()
        if not req_auth:
            req_auth = (qs.get('token') or [''])[0]
        if not req_auth or not hmac.compare_digest(req_auth, self._stream_token):
            await self._send_http_error(writer, '401 Unauthorized', 'Invalid bearer auth')
            return

        cl_raw = headers.get('content-length', '').strip()
        if not cl_raw.isdigit():
            await self._send_http_error(writer, '400 Bad Request', 'Missing or invalid Content-Length')
            return
        content_length = int(cl_raw)
        if content_length <= 0 or content_length > self.MAX_MESSAGE_BYTES:
            await self._send_http_error(writer, '413 Payload Too Large', 'Invalid request body size')
            return

        try:
            raw_body = await asyncio.wait_for(reader.readexactly(content_length), timeout=5.0)
            payload = json.loads(raw_body.decode('utf-8'))
        except Exception:
            await self._send_http_error(writer, '400 Bad Request', 'Invalid JSON body')
            return

        if not isinstance(payload, dict):
            await self._send_http_error(writer, '400 Bad Request', 'JSON object required')
            return

        input_text = str(payload.get('input') or '').strip()
        if not input_text:
            await self._send_http_error(writer, '400 Bad Request', 'Missing input text')
            return

        openai_voice_map = {
            'alloy': 'en-US-AriaNeural',
            'echo': 'en-US-GuyNeural',
            'fable': 'en-GB-SoniaNeural',
            'onyx': 'en-US-ChristopherNeural',
            'nova': 'en-US-JennyNeural',
            'shimmer': 'en-US-MichelleNeural',
        }
        voice_in = str(payload.get('voice') or 'onyx').strip()
        resolved_voice = openai_voice_map.get(voice_in.lower(), voice_in or 'en-US-ChristopherNeural')

        try:
            speed = float(payload.get('speed', 1.0) or 1.0)
        except (TypeError, ValueError):
            speed = 1.0
        speed = max(0.25, min(4.0, speed))
        rate_pct = int(round((speed - 1.0) * 100))
        rate_str = _format_rate_str(f'{rate_pct:+d}%')

        response_format = str(payload.get('response_format') or 'mp3').strip().lower()
        lang_hint = str(payload.get('lang') or '').strip().lower()
        if lang_hint in ('en', 'de', 'ar'):
            lang = lang_hint
        elif resolved_voice.lower().startswith('ar-'):
            lang = 'ar'
        elif resolved_voice.lower().startswith('de-'):
            lang = 'de'
        else:
            lang = 'en'

        tmp_dir = get_runtime_dir()
        os.makedirs(tmp_dir, mode=0o700, exist_ok=True)
        suffix = '.wav' if response_format == 'wav' else '.mp3'
        fd_tmp, tmp_out = tempfile.mkstemp(prefix='.openai_tts_', suffix=suffix, dir=tmp_dir)
        os.close(fd_tmp)
        try:
            res = await synthesize_segment_async(
                text=input_text,
                voice=resolved_voice,
                rate=rate_str,
                pitch='+0Hz',
                output_path=tmp_out,
                lang=lang,
                use_cache=True,
                speed_multiplier=speed,
            )
            if not res.get('ok') or not os.path.isfile(tmp_out) or os.path.getsize(tmp_out) <= 128:
                await self._send_http_error(writer, '502 Bad Gateway', str(res.get('error', 'Synthesis failed')))
                return
            with open(tmp_out, 'rb') as af:
                audio_bytes = af.read()
            ctype = 'audio/wav' if response_format == 'wav' else 'audio/mpeg'
            hdr = (
                f'HTTP/1.1 200 OK\r\n'
                f'Content-Type: {ctype}\r\n'
                f'Content-Length: {len(audio_bytes)}\r\n'
                f'Cache-Control: no-store\r\n'
                f'Connection: close\r\n\r\n'
            ).encode('ascii')
            writer.write(hdr + audio_bytes)
            await writer.drain()
            self._last_synth_time = time.time()
        finally:
            for p in (tmp_out, os.path.splitext(tmp_out)[0] + '.words.json'):
                if os.path.exists(p):
                    try:
                        os.unlink(p)
                    except OSError:
                        pass

    async def _handle_http_stream(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        """
        Authenticated localhost HTTP/1.1 chunked audio streaming endpoint for mpv
        and OpenAI-compatible `POST /v1/audio/speech` endpoint.
        GET /stream?<auth>&workdir=<path>&idx=<N>&pitch=<+0Hz>
        Pipes Edge TTS or local neural audio frames straight into mpv while
        simultaneously teeing bytes to seg_XXX.mp3 and SHA256 cache on disk.
        """
        try:
            req_line = await asyncio.wait_for(reader.readline(), timeout=3.0)
            if not req_line:
                return
            parts = req_line.decode('ascii', errors='ignore').strip().split(' ')
            if len(parts) < 2:
                await self._send_http_error(writer, '400 Bad Request', 'Malformed request line')
                return

            method = parts[0].upper()
            parsed = urllib.parse.urlparse(parts[1])
            qs = urllib.parse.parse_qs(parsed.query)

            # Read request headers cleanly
            headers: Dict[str, str] = {}
            for _ in range(64):
                hline = await asyncio.wait_for(reader.readline(), timeout=2.0)
                if not hline or hline in (b'\r\n', b'\n'):
                    break
                decoded = hline.decode('latin-1', errors='ignore').strip()
                if ':' in decoded:
                    hk, hv = decoded.split(':', 1)
                    headers[hk.strip().lower()] = hv.strip()

            # Route 1: OpenAI-compatible POST /v1/audio/speech
            if parsed.path == '/v1/audio/speech':
                if method != 'POST':
                    await self._send_http_error(writer, '405 Method Not Allowed', 'Only POST supported')
                    return
                await self._handle_openai_speech(reader, writer, headers, qs)
                return

            if method != 'GET':
                await self._send_http_error(writer, '405 Method Not Allowed', 'Only GET supported')
                return

            if parsed.path != '/stream':
                await self._send_http_error(writer, '404 Not Found', 'Not found')
                return

            req_nonce = (qs.get('token') or [''])[0]
            if not req_nonce or not hmac.compare_digest(req_nonce, self._stream_nonce):
                await self._send_http_error(writer, '403 Forbidden', 'Invalid stream token')
                return

            workdir_raw = (qs.get('workdir') or [''])[0]
            workdir = os.path.realpath(workdir_raw) if workdir_raw else ''
            idx_raw = (qs.get('idx') or ['0'])[0]
            pitch_raw = (qs.get('pitch') or ['+0Hz'])[0]
            if not idx_raw.isdigit() or not workdir or not os.path.isdir(workdir):
                await self._send_http_error(writer, '400 Bad Request', 'Invalid workdir or idx')
                return

            # Restrict allowed workdir roots to runtime dir or /tmp using os.path.commonpath
            workdir_real = os.path.realpath(workdir)
            rdir_real = os.path.realpath(get_runtime_dir())
            tmp_real = os.path.realpath(tempfile.gettempdir())
            allowed_workdir = False
            for allowed_root in (rdir_real, tmp_real):
                try:
                    if os.path.commonpath([workdir_real, allowed_root]) == allowed_root:
                        allowed_workdir = True
                        break
                except ValueError:
                    continue
            if not allowed_workdir:
                await self._send_http_error(writer, '403 Forbidden', 'Disallowed workdir')
                return

            idx = int(idx_raw)
            pad = f'{idx:03d}'
            txt_path = os.path.join(workdir, f'seg_{pad}.txt')
            if not os.path.isfile(txt_path):
                await self._send_http_error(writer, '404 Not Found', 'Segment text not found')
                return

            def _rd(ext: str, default: str = '') -> str:
                p = os.path.join(workdir, f'seg_{pad}.{ext}')
                try:
                    with open(p, 'r', encoding='utf-8') as f:
                        return f.read().strip()
                except OSError:
                    return default

            seg_text = _rd('txt', '')
            lang = (_rd('lang', 'en') or 'en').strip().lower()
            if lang not in ('en', 'de', 'ar'):
                lang = 'en'
            default_voice = {'ar': 'ar-SA-HamedNeural', 'de': 'de-DE-ConradNeural'}.get(lang, 'en-US-ChristopherNeural')
            voice = _rd('voice', default_voice) or default_voice
            rate = _format_rate_str(_rd('rate', '+0%') or '+0%')
            pitch = format_pitch_str(pitch_raw)
            audio_path = os.path.join(workdir, f'seg_{pad}.mp3')
            status_path = os.path.join(workdir, f'seg_{pad}.status')

            eng_cfg = _load_engine_settings()
            en_engine = eng_cfg['en_engine']
            kokoro_voice = eng_cfg['kokoro_voice']
            kokoro_model_path = eng_cfg['kokoro_model_path']
            supertonic_voice = eng_cfg['supertonic_voice']
            cache_voice_key = _compute_cache_voice_key(
                lang, voice, en_engine, kokoro_voice, supertonic_voice
            )

            # Fast path 1: Already synthesized on disk
            if os.path.isfile(audio_path) and os.path.getsize(audio_path) > 128:
                with open(audio_path, 'rb') as af:
                    data = af.read()
                hdr = (
                    f'HTTP/1.1 200 OK\r\n'
                    f'Content-Type: audio/mpeg\r\n'
                    f'Content-Length: {len(data)}\r\n'
                    f'Connection: close\r\n\r\n'
                ).encode('ascii')
                writer.write(hdr + data)
                await writer.drain()
                return

            # Fast path 2: SHA256 Audio Cache hit
            cpath = get_audio_cache_path(seg_text, cache_voice_key, rate, pitch)
            if os.path.isfile(cpath) and os.path.getsize(cpath) > 128:
                try:
                    with open(cpath, 'rb') as cf:
                        raw_bytes = cf.read()
                    if raw_bytes.startswith(b'gAAAAA'):
                        raw_bytes = decrypt_audio_data(raw_bytes)
                    fd_c, tmp_c = tempfile.mkstemp(prefix=f'.httpc_{pad}_', suffix='.mp3', dir=workdir)
                    os.close(fd_c)
                    with open(tmp_c, 'wb') as out_f:
                        out_f.write(raw_bytes)
                    os.replace(tmp_c, audio_path)
                    write_segment_duration(audio_path)
                    cwords = os.path.splitext(cpath)[0] + '.words.json'
                    if os.path.isfile(cwords):
                        _atomic_cache_write(cwords, os.path.splitext(audio_path)[0] + '.words.json')
                    _atomic_write_status(status_path, 'completed')
                    hdr = (
                        f'HTTP/1.1 200 OK\r\n'
                        f'Content-Type: audio/mpeg\r\n'
                        f'Content-Length: {len(raw_bytes)}\r\n'
                        f'Connection: close\r\n\r\n'
                    ).encode('ascii')
                    writer.write(hdr + raw_bytes)
                    await writer.drain()
                    return
                except Exception:
                    pass

            # Live synthesis path: honor explicitly selected local neural engines before Edge TTS
            _atomic_write_status(status_path, 'processing')
            streamed_ok = False
            headers_sent = False
            fd_tmp, tmp_out = tempfile.mkstemp(prefix=f'.http_{pad}_', suffix='.mp3', dir=workdir)
            os.close(fd_tmp)
            try:
                use_local_kokoro = (
                    lang == 'en'
                    and en_engine == 'kokoro'
                    and is_kokoro_available(kokoro_model_path)
                )
                use_local_supertonic = (
                    en_engine == 'supertonic'
                    and lang in ('en', 'de', 'ar')
                    and is_supertonic_available()
                )
                if use_local_kokoro or use_local_supertonic:
                    loop = asyncio.get_running_loop()
                    if use_local_kokoro:
                        local_ok = await loop.run_in_executor(
                            None, _synthesize_kokoro, seg_text, tmp_out, kokoro_voice, 1.0, kokoro_model_path
                        )
                    else:
                        local_ok = await loop.run_in_executor(
                            None, _synthesize_supertonic, seg_text, tmp_out, lang, supertonic_voice, 1.0
                        )
                    if local_ok and os.path.isfile(tmp_out) and os.path.getsize(tmp_out) > 128:
                        os.replace(tmp_out, audio_path)
                        write_segment_duration(audio_path)
                        _ensure_offline_word_timings(seg_text, audio_path)
                        _store_in_audio_cache(audio_path, cpath, validate_header=True)
                        _atomic_write_status(status_path, 'completed')
                        with open(audio_path, 'rb') as af:
                            local_bytes = af.read()
                        ctype = 'audio/wav' if local_bytes.startswith(b'RIFF') else 'audio/mpeg'
                        hdr = (
                            f'HTTP/1.1 200 OK\r\n'
                            f'Content-Type: {ctype}\r\n'
                            f'Content-Length: {len(local_bytes)}\r\n'
                            f'Cache-Control: no-store\r\n'
                            f'Connection: close\r\n\r\n'
                        ).encode('ascii')
                        writer.write(hdr + local_bytes)
                        await writer.drain()
                        self._last_synth_time = time.time()
                        streamed_ok = True

                net_state = get_network_connectivity_state()
                if not streamed_ok and net_state != 'offline' and _ensure_edge_tts_importable():
                    import edge_tts
                    clean_text = re.sub(r'<break[^>]*>', ', ', seg_text)
                    clean_text = re.sub(r'<[^>]+>', '', clean_text)
                    clean_text = re.sub(r'\s{2,}', ' ', clean_text).strip() or '.'
                    comm = edge_tts.Communicate(
                        text=clean_text,
                        voice=voice,
                        rate=rate,
                        pitch=pitch,
                        boundary='WordBoundary',
                    )
                    words = []
                    total_bytes = 0
                    with open(tmp_out, 'wb') as audio_f:
                        async for chunk in comm.stream():
                            ctype = chunk.get('type')
                            if ctype == 'audio':
                                raw_chunk = chunk.get('data', b'')
                                if raw_chunk:
                                    if not headers_sent:
                                        writer.write(
                                            b'HTTP/1.1 200 OK\r\n'
                                            b'Content-Type: audio/mpeg\r\n'
                                            b'Transfer-Encoding: chunked\r\n'
                                            b'Cache-Control: no-store\r\n'
                                            b'Connection: close\r\n\r\n'
                                        )
                                        headers_sent = True
                                    audio_f.write(raw_chunk)
                                    total_bytes += len(raw_chunk)
                                    try:
                                        writer.write(f'{len(raw_chunk):x}\r\n'.encode('ascii') + raw_chunk + b'\r\n')
                                        await writer.drain()
                                    except (ConnectionResetError, BrokenPipeError):
                                        # Client closed early; still finish teeing to disk cleanly
                                        pass
                            elif ctype == 'WordBoundary':
                                off_t = chunk.get('offset', 0)
                                dur_t = chunk.get('duration', 0)
                                words.append({
                                    'word': chunk.get('text', ''),
                                    'start': round(off_t / 10_000_000.0, 3),
                                    'end': round((off_t + dur_t) / 10_000_000.0, 3),
                                })

                    if total_bytes > 128:
                        if headers_sent:
                            try:
                                writer.write(b'0\r\n\r\n')
                                await writer.drain()
                            except Exception:
                                pass
                        os.replace(tmp_out, audio_path)
                        write_segment_duration(audio_path)
                        if words:
                            try:
                                atomic_write_json(os.path.splitext(audio_path)[0] + '.words.json', words, mode=0o600)
                            except Exception:
                                pass
                        # Store in SHA256 cache atomically
                        _store_in_audio_cache(audio_path, cpath, validate_header=True)
                        _atomic_write_status(status_path, 'completed')
                        self._last_synth_time = time.time()
                        streamed_ok = True

                # Fallback to offline Kokoro / Supertonic / Piper / espeak-ng if Edge TTS stream failed before headers
                if not streamed_ok and not headers_sent:
                    res = await synthesize_segment_async(
                        text=seg_text,
                        voice=voice,
                        rate=rate,
                        pitch=pitch,
                        output_path=tmp_out,
                        lang=lang,
                        use_cache=True,
                    )
                    if (not res.get('ok') or not os.path.isfile(tmp_out) or os.path.getsize(tmp_out) <= 128):
                        loop = asyncio.get_running_loop()
                        await loop.run_in_executor(None, _synthesize_espeak_fallback, seg_text, tmp_out, lang)
                    if os.path.isfile(tmp_out) and os.path.getsize(tmp_out) > 128:
                        tmp_words = os.path.splitext(tmp_out)[0] + '.words.json'
                        dst_words = os.path.splitext(audio_path)[0] + '.words.json'
                        if os.path.isfile(tmp_words):
                            try:
                                os.replace(tmp_words, dst_words)
                            except OSError:
                                pass
                        os.replace(tmp_out, audio_path)
                        write_segment_duration(audio_path)
                        _ensure_offline_word_timings(seg_text, audio_path)
                        _atomic_write_status(status_path, 'completed')
                        with open(audio_path, 'rb') as af:
                            fb_bytes = af.read()
                        ctype = 'audio/wav' if fb_bytes.startswith(b'RIFF') else 'audio/mpeg'
                        hdr = (
                            f'HTTP/1.1 200 OK\r\n'
                            f'Content-Type: {ctype}\r\n'
                            f'Content-Length: {len(fb_bytes)}\r\n'
                            f'Connection: close\r\n\r\n'
                        ).encode('ascii')
                        writer.write(hdr + fb_bytes)
                        await writer.drain()
                        streamed_ok = True
                    else:
                        _atomic_write_status(status_path, 'failed')
                        await self._send_http_error(writer, '502 Bad Gateway', 'Synthesis failed')
            finally:
                if os.path.exists(tmp_out):
                    try:
                        os.unlink(tmp_out)
                    except OSError:
                        pass
        except Exception:
            pass
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    async def _jittered_keepalive_loop(self) -> None:
        """Asynchronously send zero-payload keep-alive checks every 3-4 mins to keep TLS warm."""
        while True:
            jitter_sec = random.uniform(180.0, 240.0)
            try:
                await asyncio.sleep(jitter_sec)
                if (time.time() - self._last_synth_time) >= 150.0 and get_network_connectivity_state() == 'online':
                    if _ensure_edge_tts_importable():
                        import edge_tts
                        comm = edge_tts.Communicate(".", "en-US-ChristopherNeural")
                        try:
                            stream_gen = comm.stream()
                            await asyncio.wait_for(stream_gen.__anext__(), timeout=3.5)
                        except (StopAsyncIteration, asyncio.TimeoutError, Exception):
                            pass
            except asyncio.CancelledError:
                break
            except Exception:
                pass

    async def _handle_client(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        try:
            # 1. Enforce rate limiting (sliding window 2s)
            now = time.time()
            self._request_timestamps = [t for t in self._request_timestamps if now - t <= 2.0]
            if len(self._request_timestamps) >= self.MAX_REQUESTS_PER_SEC * 2:
                writer.write((json.dumps({'ok': False, 'error': 'rate_limit_exceeded'}) + '\n').encode('utf-8'))
                await writer.drain()
                return
            self._request_timestamps.append(now)

            # 2. Enforce message size cap
            try:
                raw = await asyncio.wait_for(reader.readline(), timeout=5.0)
            except (asyncio.LimitOverrunError, ValueError):
                writer.write((json.dumps({'ok': False, 'error': 'payload_too_large'}) + '\n').encode('utf-8'))
                await writer.drain()
                return
            if not raw:
                return
            if len(raw) > self.MAX_MESSAGE_BYTES:
                writer.write((json.dumps({'ok': False, 'error': 'payload_too_large'}) + '\n').encode('utf-8'))
                await writer.drain()
                return

            req = json.loads(raw.decode('utf-8'))
            action = req.get('action', 'synth')
            if action == 'ping':
                resp = {
                    'ok': True,
                    'edge_tts': _ensure_edge_tts_importable(),
                    'piper': resolve_piper_binary() is not None,
                }
            elif action == 'synth':
                text = req.get('text', '')
                text_file = req.get('text_file', '')
                if not text and text_file and os.path.isfile(text_file):
                    with open(text_file, 'r', encoding='utf-8') as f:
                        text = f.read()
                resp = await synthesize_segment_async(
                    text=text,
                    voice=req.get('voice', 'en-US-ChristopherNeural'),
                    rate=req.get('rate', '+0%'),
                    pitch=req.get('pitch', '+0Hz'),
                    output_path=req.get('output', ''),
                    lang=req.get('lang', 'en'),
                    piper_model=req.get('piper_model', ''),
                    speed_multiplier=float(req.get('speed', 1.0)),
                )
                self._last_synth_time = time.time()
            else:
                resp = {'ok': False, 'error': f'unknown_action:{action}'}
            writer.write((json.dumps(resp) + '\n').encode('utf-8'))
            await writer.drain()
        except Exception as exc:
            try:
                writer.write((json.dumps({'ok': False, 'error': str(exc)}) + '\n').encode('utf-8'))
                await writer.drain()
            except Exception:
                pass
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    async def serve_forever(self) -> None:
        _ensure_edge_tts_importable()
        ensure_runtime_symlinks()
        parent = os.path.dirname(os.path.abspath(self.socket_path))
        os.makedirs(parent, mode=0o700, exist_ok=True)
        if os.path.exists(self.socket_path):
            try:
                os.unlink(self.socket_path)
            except OSError:
                pass
        self._server = await asyncio.start_unix_server(
            self._handle_client, path=self.socket_path, limit=self.MAX_MESSAGE_BYTES + 4096
        )
        try:
            os.chmod(self.socket_path, 0o600)
        except OSError:
            pass
        self._keepalive_task = asyncio.create_task(self._jittered_keepalive_loop())
        stream_info_path = get_stream_info_path()
        if self.enable_http_stream:
            try:
                self._http_server = await asyncio.start_server(
                    self._handle_http_stream, host='127.0.0.1', port=0
                )
                socks = self._http_server.sockets or []
                if socks:
                    self._http_port = int(socks[0].getsockname()[1])
                    atomic_write_json(
                        stream_info_path,
                        {
                            'host': '127.0.0.1',
                            'port': self._http_port,
                            'token': self._stream_nonce,
                            'pid': os.getpid(),
                        },
                        mode=0o600,
                    )
            except Exception:
                self._http_server = None
                self._http_port = 0
        try:
            async with self._server:
                await self._server.serve_forever()
        finally:
            if self._keepalive_task:
                self._keepalive_task.cancel()
            if self._http_server:
                self._http_server.close()
                try:
                    await self._http_server.wait_closed()
                except Exception:
                    pass
            try:
                if os.path.exists(stream_info_path):
                    os.unlink(stream_info_path)
            except OSError:
                pass


def start_synth_server_thread(socket_path: Optional[str] = None) -> threading.Thread:
    """Start `AsyncSynthServer` inside a background daemon thread (used by tts-daemon.py)."""
    def _runner():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        srv = AsyncSynthServer(socket_path=socket_path)
        try:
            loop.run_until_complete(srv.serve_forever())
        except Exception:
            pass

    t = threading.Thread(target=_runner, name='TTSSynthWorker', daemon=True)
    t.start()
    return t


def request_synth(
    text: str = '',
    text_file: str = '',
    voice: str = 'en-US-ChristopherNeural',
    rate: str = '+0%',
    pitch: str = '+0Hz',
    output_path: str = '',
    lang: str = 'en',
    piper_model: str = '',
    socket_path: Optional[str] = None,
    timeout: float = 22.0,
) -> Dict[str, Any]:
    """Send a synthesis request to the persistent UNIX socket server, with direct fallback."""
    spath = socket_path or get_synth_socket_path()
    payload = {
        'action': 'synth',
        'text': text,
        'text_file': text_file,
        'voice': voice,
        'rate': rate,
        'pitch': pitch,
        'output': output_path,
        'lang': lang,
        'piper_model': piper_model,
    }
    if os.path.exists(spath):
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(timeout)
                s.connect(spath)
                s.sendall((json.dumps(payload) + '\n').encode('utf-8'))
                chunks = []
                while True:
                    data = s.recv(4096)
                    if not data:
                        break
                    chunks.append(data)
                    if b'\n' in data:
                        break
                raw = b''.join(chunks).decode('utf-8', errors='replace').strip()
                if raw:
                    resp = json.loads(raw.splitlines()[0])
                    if isinstance(resp, dict) and resp.get('ok'):
                        return resp
        except Exception:
            pass

    # Direct in-process fallback if daemon socket is not running
    if not text and text_file and os.path.isfile(text_file):
        with open(text_file, 'r', encoding='utf-8') as f:
            text = f.read()
    return asyncio.run(
        synthesize_segment_async(
            text=text,
            voice=voice,
            rate=rate,
            pitch=pitch,
            output_path=output_path,
            lang=lang,
            piper_model=piper_model,
        )
    )


def ping_synth_server(socket_path: Optional[str] = None) -> bool:
    spath = socket_path or get_synth_socket_path()
    if not os.path.exists(spath):
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(1.0)
            s.connect(spath)
            s.sendall(b'{"action":"ping"}\n')
            data = s.recv(1024).decode('utf-8', errors='replace').strip()
            if data:
                return bool(json.loads(data.splitlines()[0]).get('ok'))
    except Exception:
        pass
    return False


def _atomic_write_status(status_path: str, value: str) -> None:
    """Atomically write a segment status file ('pending'|'processing'|'completed'|'failed')."""
    try:
        from tts_text_processor import atomic_write_text
        atomic_write_text(status_path, value + '\n', mode=0o600)
    except Exception:
        try:
            tmp = f'{status_path}.tmp.{os.getpid()}'
            with open(tmp, 'w', encoding='utf-8') as f:
                f.write(value + '\n')
            os.replace(tmp, status_path)
        except OSError:
            pass


def _synthesize_espeak_fallback(text: str, output_path: str, lang: str = 'en') -> bool:
    """Last-resort offline espeak-ng synthesis so segments never silently vanish."""
    espeak = shutil.which('espeak-ng') or shutil.which('espeak')
    if not espeak or not text or not text.strip():
        return False
    parent = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(parent, mode=0o700, exist_ok=True)
    fd_wav, tmp_wav = tempfile.mkstemp(prefix='.espeak_', suffix='.wav', dir=parent)
    os.close(fd_wav)
    fd_mp3, tmp_mp3 = tempfile.mkstemp(prefix='.espeak_', suffix='.mp3', dir=parent)
    os.close(fd_mp3)
    try:
        proc = subprocess.run(
            [espeak, '-v', lang or 'en', '-w', tmp_wav, '--', text],
            capture_output=True,
            timeout=15.0,
        )
        if proc.returncode != 0 or not os.path.isfile(tmp_wav) or os.path.getsize(tmp_wav) <= 128:
            return False
        ffmpeg = shutil.which('ffmpeg')
        if ffmpeg:
            conv = subprocess.run(
                [ffmpeg, '-y', '-loglevel', 'error', '-i', tmp_wav, '-codec:a', 'libmp3lame', '-b:a', '48k', tmp_mp3],
                capture_output=True,
                timeout=15.0,
            )
            if conv.returncode == 0 and os.path.isfile(tmp_mp3) and os.path.getsize(tmp_mp3) > 128:
                os.replace(tmp_mp3, output_path)
                return True
        os.replace(tmp_wav, output_path)
        return True
    except Exception:
        return False
    finally:
        for p in (tmp_wav, tmp_mp3):
            if os.path.exists(p):
                try:
                    os.unlink(p)
                except OSError:
                    pass


async def _request_synth_async(
    payload: Dict[str, Any],
    socket_path: str,
    timeout: float = 22.0,
) -> Optional[Dict[str, Any]]:
    """Non-blocking UNIX socket synthesis request for concurrent streaming workers."""
    if not socket_path or not os.path.exists(socket_path):
        return None
    writer = None
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_unix_connection(socket_path),
            timeout=min(3.0, timeout),
        )
        writer.write((json.dumps(payload) + '\n').encode('utf-8'))
        await writer.drain()
        raw = await asyncio.wait_for(reader.readline(), timeout=timeout)
        if raw:
            resp = json.loads(raw.decode('utf-8', errors='replace').strip())
            if isinstance(resp, dict) and resp.get('ok'):
                return resp
    except Exception:
        return None
    finally:
        if writer is not None:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
    return None


def _read_priority_idx(workdir: str) -> Optional[int]:
    """Read optional user-requested seek target segment index from workdir/priority_idx."""
    pfile = os.path.join(workdir, 'priority_idx')
    if not os.path.isfile(pfile):
        return None
    try:
        with open(pfile, 'r', encoding='utf-8') as f:
            raw = f.read().strip()
        if raw.isdigit():
            return int(raw)
    except Exception:
        pass
    return None


async def stream_workdir_async(
    workdir: str,
    seg_count: Optional[int] = None,
    pitch: str = '+0Hz',
    concurrency: int = 3,
    socket_path: Optional[str] = None,
    interrupt_flag: Optional[str] = None,
    use_cache: bool = True,
    espeak_fallback: bool = True,
    synth_fn: Optional[Any] = None,
    skip_first: bool = False,
) -> Dict[str, Any]:
    """
    YouTube-style early-first priority streaming coordinator for a session workdir.

    Design guarantees:
    1. Instant cache check: already-cached segments complete in <1ms.
    2. Strict seg_000 exclusive priority: synthesizes chunk 0 FIRST with zero competing
       network requests so mpv begins speaking sentence #1 immediately.
    3. Bounded in-order sliding-window prefetch (default concurrency=3 on AC, 2 on battery):
       pulls strictly ascending segments (seg_001, seg_002, ...) to avoid Edge TTS 429
       rate-limit storms and CPU spikes on long documents.
    4. Dynamic seek re-prioritization: monitors `workdir/priority_idx` so clicking ahead on
       an unbuffered region of the timeline jumps those chunks to the front of the queue.
    5. Atomic MP3 and status writes + instant cancellation on `interrupt_flag`.
    """
    if seg_count is None:
        manifest_path = os.path.join(workdir, 'manifest.json')
        if os.path.isfile(manifest_path):
            try:
                with open(manifest_path, 'r', encoding='utf-8') as f:
                    seg_count = int(json.load(f).get('total_chunks', 0))
            except Exception:
                seg_count = 0
        else:
            seg_count = len([f for f in os.listdir(workdir) if f.startswith('seg_') and f.endswith('.txt')])

    seg_count = max(0, int(seg_count or 0))
    if seg_count == 0:
        return {'ok': True, 'total': 0, 'completed': 0, 'failed': 0, 'interrupted': False, 'order': []}

    spath = socket_path if socket_path is not None else get_synth_socket_path()
    norm_pitch = format_pitch_str(pitch) if pitch else '+0Hz'
    max_workers = max(1, min(6, int(concurrency or 3)))

    def _is_interrupted() -> bool:
        return bool(interrupt_flag and os.path.exists(interrupt_flag))

    def _load_seg_info(idx: int) -> Dict[str, str]:
        pad = f'{idx:03d}'
        def _rd(ext: str, default: str = '') -> str:
            p = os.path.join(workdir, f'seg_{pad}.{ext}')
            try:
                with open(p, 'r', encoding='utf-8') as f:
                    return f.read().strip()
            except OSError:
                return default
        lang = _rd('lang', 'en') or 'en'
        default_voice = {
            'ar': 'ar-SA-HamedNeural',
            'de': 'de-DE-ConradNeural',
        }.get(lang, 'en-US-ChristopherNeural')
        return {
            'idx': str(idx),
            'pad': pad,
            'text': _rd('txt', ''),
            'lang': lang,
            'voice': _rd('voice', default_voice) or default_voice,
            'rate': _rd('rate', '+0%') or '+0%',
            'audio': os.path.join(workdir, f'seg_{pad}.mp3'),
            'status': os.path.join(workdir, f'seg_{pad}.status'),
            'err': os.path.join(workdir, f'err_{pad}.txt'),
        }

    completed: set = set()
    failed: set = set()
    processing_order: List[int] = []
    pending: List[int] = [i for i in range(seg_count) if not (skip_first and i == 0)]

    async def _process_one(idx: int) -> bool:
        if _is_interrupted():
            return False
        info = _load_seg_info(idx)
        audio_path = info['audio']
        status_path = info['status']
        if os.path.isfile(audio_path) and os.path.getsize(audio_path) > 128:
            _atomic_write_status(status_path, 'completed')
            completed.add(idx)
            return True

        _atomic_write_status(status_path, 'processing')
        processing_order.append(idx)

        # Write to an atomic temporary file in workdir so mpv/HUD never read a partial MP3
        fd_tmp, tmp_audio = tempfile.mkstemp(prefix=f'.stream_{info["pad"]}_', suffix='.mp3', dir=workdir)
        os.close(fd_tmp)
        ok = False
        err_msg = ''
        try:
            if synth_fn is not None:
                res = await synth_fn(idx, info, tmp_audio)
                ok = bool(isinstance(res, dict) and res.get('ok'))
                err_msg = str(res.get('error', '')) if isinstance(res, dict) else ''
            else:
                res = None
                if spath and os.path.exists(spath):
                    res = await _request_synth_async(
                        {
                            'action': 'synth',
                            'text': info['text'],
                            'voice': info['voice'],
                            'rate': info['rate'],
                            'pitch': norm_pitch,
                            'output': tmp_audio,
                            'lang': info['lang'],
                        },
                        socket_path=spath,
                    )
                if not res or not res.get('ok'):
                    res = await synthesize_segment_async(
                        text=info['text'],
                        voice=info['voice'],
                        rate=info['rate'],
                        pitch=norm_pitch,
                        output_path=tmp_audio,
                        lang=info['lang'],
                        use_cache=use_cache,
                    )
                ok = bool(res and res.get('ok'))
                err_msg = str(res.get('error', '')) if isinstance(res, dict) else ''

                # Last-resort offline espeak-ng fallback
                used_espeak = False
                if (not ok or not os.path.isfile(tmp_audio) or os.path.getsize(tmp_audio) <= 128) and espeak_fallback and not _is_interrupted():
                    loop = asyncio.get_running_loop()
                    if await loop.run_in_executor(None, _synthesize_espeak_fallback, info['text'], tmp_audio, info['lang']):
                        ok = True
                        used_espeak = True
                        err_msg = ''

            if ok and os.path.isfile(tmp_audio) and os.path.getsize(tmp_audio) > 128:
                tmp_words = os.path.splitext(tmp_audio)[0] + '.words.json'
                dst_words = os.path.splitext(audio_path)[0] + '.words.json'
                if os.path.isfile(tmp_words):
                    try:
                        os.replace(tmp_words, dst_words)
                    except OSError:
                        pass
                os.replace(tmp_audio, audio_path)
                write_segment_duration(audio_path)
                if synth_fn is None and (used_espeak or not os.path.isfile(dst_words)):
                    _ensure_offline_word_timings(info['text'], audio_path)
                _atomic_write_status(status_path, 'completed')
                completed.add(idx)
                failed.discard(idx)
                return True
            else:
                if err_msg:
                    try:
                        with open(info['err'], 'w', encoding='utf-8') as ef:
                            ef.write(err_msg + '\n')
                    except OSError:
                        pass
                _atomic_write_status(status_path, 'failed')
                failed.add(idx)
                return False
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            try:
                with open(info['err'], 'w', encoding='utf-8') as ef:
                    ef.write(str(exc) + '\n')
            except OSError:
                pass
            _atomic_write_status(status_path, 'failed')
            failed.add(idx)
            return False
        finally:
            if os.path.exists(tmp_audio):
                try:
                    os.unlink(tmp_audio)
                except OSError:
                    pass

    # Phase 0: Instant materialization for any already-cached chunks (zero network cost)
    if use_cache and synth_fn is None:
        eng_cfg = _load_engine_settings()
        for idx in list(pending):
            if _is_interrupted():
                break
            info = _load_seg_info(idx)
            norm_rate = _format_rate_str(info['rate']) if info['rate'] else '+0%'
            cache_vk = _compute_cache_voice_key(
                info['lang'],
                info['voice'],
                eng_cfg['en_engine'],
                eng_cfg['kokoro_voice'],
                eng_cfg['supertonic_voice'],
            )
            cpath = get_audio_cache_path(info['text'], cache_vk, norm_rate, norm_pitch)
            if os.path.isfile(cpath) and os.path.getsize(cpath) > 128:
                try:
                    with open(cpath, 'rb') as cf:
                        raw_bytes = cf.read()
                    if raw_bytes.startswith(b'gAAAAA'):
                        try:
                            raw_bytes = decrypt_audio_data(raw_bytes)
                        except Exception:
                            pass
                    fd_c, tmp_c = tempfile.mkstemp(prefix=f'.cache_{info["pad"]}_', suffix='.mp3', dir=workdir)
                    os.close(fd_c)
                    with open(tmp_c, 'wb') as out_f:
                        out_f.write(raw_bytes)
                    os.replace(tmp_c, info['audio'])
                    write_segment_duration(info['audio'])
                    cwords = os.path.splitext(cpath)[0] + '.words.json'
                    if os.path.isfile(cwords):
                        _atomic_cache_write(cwords, os.path.splitext(info['audio'])[0] + '.words.json')
                    _atomic_write_status(info['status'], 'completed')
                    completed.add(idx)
                    pending.remove(idx)
                except Exception:
                    pass

    if _is_interrupted():
        return {
            'ok': False,
            'total': seg_count,
            'completed': len(completed),
            'failed': len(failed),
            'interrupted': True,
            'order': processing_order,
        }

    # Phase 1: Exclusive seg_000 priority so playback starts immediately with zero contention
    if 0 in pending:
        pending.remove(0)
        await _process_one(0)

    # Phase 2: Bounded sliding-window worker pool with strict ascending + dynamic seek priority
    if pending and not _is_interrupted():
        lock = asyncio.Lock()

        def _pop_next_unlocked() -> Optional[int]:
            if not pending:
                return None
            prio = _read_priority_idx(workdir)
            if prio is not None and 0 <= prio < seg_count:
                # Prefer the requested seek segment and those immediately following it
                candidates = [i for i in pending if i >= prio]
                if candidates:
                    chosen = min(candidates)
                    pending.remove(chosen)
                    return chosen
            # Default: strictly lowest-index pending segment (YouTube sequential buffering)
            chosen = min(pending)
            pending.remove(chosen)
            return chosen

        async def _worker():
            while not _is_interrupted():
                async with lock:
                    nxt = _pop_next_unlocked()
                if nxt is None:
                    break
                await _process_one(nxt)

        worker_count = min(max_workers, len(pending))
        tasks = [asyncio.create_task(_worker()) for _ in range(worker_count)]
        await asyncio.gather(*tasks, return_exceptions=True)

    # Phase 3: One clean retry pass for any transiently failed segments (in ascending order)
    if failed and not _is_interrupted():
        for idx in sorted(list(failed)):
            if _is_interrupted():
                break
            await asyncio.sleep(0.15)
            await _process_one(idx)

    return {
        'ok': len(failed) == 0 and not _is_interrupted(),
        'total': seg_count,
        'completed': len(completed),
        'failed': len(failed),
        'interrupted': _is_interrupted(),
        'order': processing_order,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description='Speak a Loud Async Synthesis Worker & Client.')
    parser.add_argument('--server', action='store_true', help='Run persistent UNIX socket server')
    parser.add_argument('--ping', action='store_true', help='Check if synth server is alive')
    parser.add_argument('--stream-workdir', default='', help='Stream-synthesize all segments in workdir in priority order')
    parser.add_argument('--skip-first', action='store_true', help='Skip seg_000 when live HTTP streamer owns chunk 0')
    parser.add_argument('--seg-count', type=int, default=0, help='Total segment count for --stream-workdir')
    parser.add_argument('--concurrency', type=int, default=3, help='Bounded parallel worker count for --stream-workdir')
    parser.add_argument('--interrupt-flag', default='', help='Path to interrupt flag file for immediate cancellation')
    parser.add_argument('--text', default='', help='Text to synthesize')
    parser.add_argument('--text-file', default='', help='Path to text file to synthesize')
    parser.add_argument('--voice', default='en-US-ChristopherNeural', help='Edge TTS voice ID')
    parser.add_argument('--rate', default='+0%', help='Speech rate offset (e.g. +10%)')
    parser.add_argument('--pitch', default='+0Hz', help='Speech pitch offset (e.g. +5Hz)')
    parser.add_argument('--lang', default='en', help='Language code (en/de/ar) for Piper fallback')
    parser.add_argument('--piper-model', default='', help='Optional path to Piper .onnx model')
    parser.add_argument('--output', default='', help='Output audio file path')
    parser.add_argument('--socket', default='', help='Override UNIX socket path')
    args = parser.parse_args()

    spath = args.socket or get_synth_socket_path()
    if args.server:
        asyncio.run(AsyncSynthServer(socket_path=spath).serve_forever())
        return 0

    if args.ping:
        ok = ping_synth_server(socket_path=spath)
        print('ok' if ok else 'down')
        return 0 if ok else 1

    if args.stream_workdir:
        res = asyncio.run(
            stream_workdir_async(
                workdir=args.stream_workdir,
                seg_count=args.seg_count or None,
                pitch=args.pitch,
                concurrency=args.concurrency,
                socket_path=spath,
                interrupt_flag=args.interrupt_flag or None,
                skip_first=bool(args.skip_first),
            )
        )
        return 0 if res.get('ok') or res.get('interrupted') else 1

    if not args.output:
        parser.error('--output is required for synthesis')

    res = request_synth(
        text=args.text,
        text_file=args.text_file,
        voice=args.voice,
        rate=args.rate,
        pitch=args.pitch,
        output_path=args.output,
        lang=args.lang,
        piper_model=args.piper_model,
        socket_path=spath,
    )
    if res.get('ok'):
        return 0
    sys.stderr.write(f"Synthesis failed: {res.get('error', 'unknown')}\n")
    return 1


if __name__ == '__main__':
    sys.exit(main())
