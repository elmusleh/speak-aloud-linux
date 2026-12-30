"""Pytest global isolation fixtures for Speak a Loud tests.

Guarantees no test can ever touch the user's live running `tts-daemon`,
`daemon.lock`, `mpv.sock`, `hud.sock`, or `inprocess_engine` marker.
"""

import pytest


@pytest.fixture(autouse=True)
def _isolate_xdg_runtime_dir(tmp_path, monkeypatch):
    rdir = tmp_path / 'xdg_runtime'
    rdir.mkdir(mode=0o700, exist_ok=True)
    monkeypatch.setenv('XDG_RUNTIME_DIR', str(rdir))
