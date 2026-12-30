#!/usr/bin/env python3
"""
Playback Backend & Audio Assembly Facade (`tts_player_backend.py`) — Item #19.

Provides a clean, modular entry point for:
  - `build_mpv_cmd` & `VOICE_CLARITY_EQ_FILTER` (shared mpv launch builder)
  - `measure_audio_duration` & `write_segment_duration` (accurate WAV/MP3/ffprobe duration measurement)
  - `assemble_full_mp3` (ffmpeg concat & normalization for mixed MP3/WAV segments)
  - `group_chunks_into_sentences` (natural sentence grouping for subtitles & transcript)
  - `MPVTimelineController` (IPC client, single-file full.mp3 playback, transport state machine)
"""

from tts_text_processor import (
    VOICE_CLARITY_EQ_FILTER,
    assemble_full_mp3,
    build_mpv_cmd,
    get_mpv_audio_env,
    get_mpv_owner_path,
    get_mpv_pid_path,
    get_mpv_socket_path,
    group_chunks_into_sentences,
    measure_audio_duration,
    resolve_mpv_binary,
    write_segment_duration,
)


def get_timeline_controller_class():
    """Return `MPVTimelineController` lazily to avoid importing PyQt6 for headless backend callers."""
    from tts_hud import MPVTimelineController
    return MPVTimelineController


__all__ = [
    'VOICE_CLARITY_EQ_FILTER',
    'assemble_full_mp3',
    'build_mpv_cmd',
    'get_mpv_audio_env',
    'get_mpv_owner_path',
    'get_mpv_pid_path',
    'get_mpv_socket_path',
    'get_timeline_controller_class',
    'group_chunks_into_sentences',
    'measure_audio_duration',
    'resolve_mpv_binary',
    'write_segment_duration',
]
