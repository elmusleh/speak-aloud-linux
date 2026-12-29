#!/usr/bin/env python3
"""
Modular HUD Widgets Facade (`tts_hud_widgets.py`) — Item #19.

Cleanly exports the decoupled PyQt6 HUD components:
  - `ClickJumpSlider` — YouTube-style buffered timeline scrubber
  - `IdleCornerOrb` — OpenWhisper-style idle floating corner orb
  - `SubtitlesWindow` — Movie-style sentence-synced subtitle bar
  - `LiveTranscriptWindow` — Resizable sentence-grouped live transcript drawer
  - `QueueManagerWindow` — Playback Queue + Recent History + Queue Mode panel
  - `FloatingPlayerWindow` — Main floating HUD transport window
"""

from tts_hud import (
    ClickJumpSlider,
    FloatingPlayerWindow,
    IdleCornerOrb,
    LiveTranscriptWindow,
    QueueManagerWindow,
    SubtitlesWindow,
)

__all__ = [
    'ClickJumpSlider',
    'FloatingPlayerWindow',
    'IdleCornerOrb',
    'LiveTranscriptWindow',
    'QueueManagerWindow',
    'SubtitlesWindow',
]
