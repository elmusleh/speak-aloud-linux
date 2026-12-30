"""Pytest global isolation fixtures for Speak a Loud tests.

Guarantees NO test can ever read/write the user's real `~/.config/tts_settings/`,
append to `~/.local/share/speak-aloud/{daemon.log,history.jsonl,stats.json}`,
or touch the live running `tts-daemon`, `daemon.lock`, `mpv.sock`, `hud.sock`,
or `inprocess_engine` marker — even for modules that compute paths at import time.
"""

import os
import tempfile
import pytest

# Establish isolated fallback dirs BEFORE test modules import tts_hud / tts_text_processor
_SESSION_TMP = tempfile.mkdtemp(prefix='speak-aloud-pytest-')
_SESSION_XDG = os.path.join(_SESSION_TMP, 'xdg_runtime')
_SESSION_DATA = os.path.join(_SESSION_TMP, 'xdg_data')
_SESSION_CFG = os.path.join(_SESSION_TMP, 'tts_settings')
os.makedirs(_SESSION_XDG, mode=0o700, exist_ok=True)
os.makedirs(_SESSION_DATA, mode=0o700, exist_ok=True)
os.makedirs(_SESSION_CFG, mode=0o700, exist_ok=True)
os.environ['XDG_RUNTIME_DIR'] = _SESSION_XDG
os.environ['XDG_DATA_HOME'] = _SESSION_DATA


@pytest.fixture(autouse=True)
def _isolate_live_runtime_and_config(tmp_path, monkeypatch):
    """Redirect ALL runtime sockets, workdir, data logs, and config paths to per-test tmp_path."""
    xdg_dir = tmp_path / 'xdg_runtime'
    xdg_dir.mkdir(mode=0o700, exist_ok=True)
    data_home = tmp_path / 'xdg_data'
    data_dir = data_home / 'speak-aloud'
    data_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    rdir = xdg_dir / f'speak-aloud-{os.getuid()}'
    rdir.mkdir(mode=0o700, exist_ok=True)
    wdir = rdir / 'work'
    wdir.mkdir(mode=0o700, exist_ok=True)
    cdir = tmp_path / 'tts_settings'
    cdir.mkdir(mode=0o700, exist_ok=True)

    monkeypatch.setenv('XDG_RUNTIME_DIR', str(xdg_dir))
    monkeypatch.setenv('XDG_DATA_HOME', str(data_home))

    # Patch already-imported modules that cache paths as module-level globals
    import sys

    tp = sys.modules.get('tts_text_processor')
    if tp is not None:
        monkeypatch.setattr(tp, 'CONFIG_DIR', str(cdir), raising=False)
        monkeypatch.setattr(tp, 'DATA_DIR', str(data_dir), raising=False)
        monkeypatch.setattr(tp, 'HISTORY_FILE', str(data_dir / 'history.jsonl'), raising=False)
        monkeypatch.setattr(tp, 'STATS_FILE', str(data_dir / 'stats.json'), raising=False)
        monkeypatch.setattr(tp, 'BOOKMARKS_FILE', str(data_dir / 'bookmarks.md'), raising=False)

    hud = sys.modules.get('tts_hud')
    if hud is not None:
        monkeypatch.setattr(hud, 'CONFIG_DIR', str(cdir), raising=False)
        monkeypatch.setattr(hud, 'RUNTIME_DIR', str(rdir), raising=False)
        monkeypatch.setattr(hud, 'WORK_DIR', str(wdir), raising=False)
        monkeypatch.setattr(hud, 'STATUS_FILE', str(rdir / 'status'), raising=False)
        monkeypatch.setattr(hud, 'MPV_SOCKET', str(rdir / 'mpv.sock'), raising=False)
        monkeypatch.setattr(hud, 'MPV_PID_FILE', str(rdir / 'mpv.pid'), raising=False)
        monkeypatch.setattr(hud, 'MPV_OWNER_FILE', str(rdir / 'mpv_owner'), raising=False)
        monkeypatch.setattr(hud, 'HUD_SOCKET', str(rdir / 'hud.sock'), raising=False)
        monkeypatch.setattr(hud, 'QUEUE_FILE', str(rdir / 'queue.json'), raising=False)
        monkeypatch.setattr(hud, 'QUEUE_MODE_FILE', str(cdir / 'queue_mode'), raising=False)

    sw = sys.modules.get('tts_synth_worker')
    if sw is not None:
        monkeypatch.setattr(sw, 'CONFIG_DIR', str(cdir), raising=False)

    ts = sys.modules.get('tts-settings')
    if ts is not None:
        monkeypatch.setattr(ts, 'CONFIG_DIR', str(cdir), raising=False)
