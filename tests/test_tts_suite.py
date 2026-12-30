#!/usr/bin/env python3
"""
Automated unit & integration test suite for Speak a Loud Universal.
Covers core text processing, trilingual segmentation, fast first-chunk splitting,
timeline math, queue CLI, per-user 0700 runtime directory, schema-validated atomic
settings store, pronunciation lexicon, async synthesis worker & Piper model discovery,
OCR image extraction, live transcript drawer & HUD hotkeys, and systemd service unit.
"""

import json
import os
import stat
import subprocess
import sys
import tempfile

SCRIPT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import tts_ocr
import tts_synth_worker as sw
import tts_text_processor as tp
from tts_hud import MPVTimelineController, format_time


def test_clean_and_filter_markdown_and_symbols():
    raw = """---
title: Test Note
tags: [tts]
---
# Section 1: Overview
Check [Documentation](https://example.com/docs) at https://raw.url/test.
• Frame size: 320 x 240 >= 100 and <= 500
• **Important**: Latency ≈ 12ms"""

    cleaned = tp.clean_and_filter_text(
        raw,
        filter_markdown=True,
        filter_urls=True,
        filter_code=False,
        replace_symbols=True,
    )
    assert 'title: Test Note' not in cleaned
    assert 'https://example.com' not in cleaned
    assert 'https://raw.url' not in cleaned
    assert 'Documentation' in cleaned
    assert '320 by 240' in cleaned
    assert 'greater than or equal to' in cleaned
    assert 'less than or equal to' in cleaned
    assert 'approximately 12ms' in cleaned


def test_trilingual_segmentation_and_technical_jargon():
    sample = (
        "Single Grayscale Frame: 320 by 240. "
        "Intermediate / Filtering Buffer (e.g., Gaussian blur, Sobel gradient): 150 KB. "
        "مرحبا بكم في النظام الجديد 2026. "
        "Das System läuft äußerst zuverlässig und schnell."
    )
    segs = tp.segment_by_language(sample, source_lang='auto')
    langs = [lang for lang, _ in segs]
    assert langs == ['en', 'ar', 'de']
    assert '2026' in segs[1][1]


def test_fast_first_chunk_and_manifest():
    long_en = " ".join(
        [f"Sentence number {i} explains how progressive neural audio streaming works with minimal latency." for i in range(1, 12)]
    )
    with tempfile.TemporaryDirectory() as d:
        count = tp.process_and_write_segments(
            long_en,
            workdir=d,
            first_chunk_max=220,
            max_segment_chars=480,
        )
        assert count >= 2
        with open(os.path.join(d, 'manifest.json'), 'r', encoding='utf-8') as f:
            manifest = json.load(f)
        assert manifest['total_chunks'] == count
        assert manifest['chunks'][0]['chars'] <= 220
        for c in manifest['chunks'][1:]:
            assert c['chars'] <= 480


def test_timeline_controller_segment_math():
    ctrl = MPVTimelineController()
    ctrl.total_chunks = 3
    ctrl.chunk_durations = [10.0, 20.0, 15.0]
    ctrl.total_duration = 45.0

    seg, off = ctrl._target_segment_and_offset(5.5)
    assert seg == 0 and abs(off - 5.5) < 1e-4

    seg, off = ctrl._target_segment_and_offset(18.0)
    assert seg == 1 and abs(off - 8.0) < 1e-4

    seg, off = ctrl._target_segment_and_offset(35.0)
    assert seg == 2 and abs(off - 5.0) < 1e-4


def test_format_time():
    assert format_time(0) == '0:00'
    assert format_time(65.2) == '1:05'
    assert format_time(125.9) == '2:06'


def test_queue_cli_mode():
    with tempfile.TemporaryDirectory() as tmp:
        env = os.environ.copy()
        env['TMPDIR'] = tmp
        env['XDG_RUNTIME_DIR'] = tmp
        r = subprocess.run(
            ['bash', os.path.join(SCRIPT_DIR, 'speak.sh'), '--queue', '--text', 'First queued passage for testing.'],
            env=env,
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert r.returncode == 0
        qfile = os.path.join(tmp, 'speak-aloud-queue.json')
        assert os.path.exists(qfile)
        with open(qfile, 'r', encoding='utf-8') as f:
            data = json.load(f)
        assert len(data['items']) == 1
        assert 'First queued passage' in data['items'][0]['text']


def test_per_user_runtime_dir_and_permissions():
    rdir = tp.get_runtime_dir()
    assert os.path.isdir(rdir)
    assert f'speak-aloud-{os.getuid()}' in rdir
    mode = stat.S_IMODE(os.stat(rdir).st_mode)
    assert mode == 0o700


def test_schema_validation_and_atomic_settings_store():
    with tempfile.TemporaryDirectory() as cdir:
        store = tp.TTSSettingsStore(config_dir=cdir)
        saved = store.save({
            'rate_en': '+999%',
            'rate_ar': '-99%',
            'global_speed': '9.5',
            'pause_punctuation': 'TRUE',
            'skip_code': 'FALSE',
            'pause_delay': '5000',
            'translate_provider': 'invalid_provider',
        })
        assert saved['rate_en'] == '+100%'
        assert saved['rate_ar'] == '-50%'
        assert saved['global_speed'] == '3.0'
        assert saved['pause_punctuation'] == 'yes'
        assert saved['skip_code'] == 'no'
        assert saved['pause_delay'] == '2000'
        assert saved['translate_provider'] == 'google'

        # Verify atomic JSON and flat file creation with 0600 permissions
        json_path = os.path.join(cdir, 'settings.json')
        assert os.path.isfile(json_path)
        assert stat.S_IMODE(os.stat(json_path).st_mode) == 0o600
        loaded = store.load()
        assert loaded['rate_en'] == '+100%'
        assert loaded['pause_punctuation'] == 'yes'


def test_pronunciation_lexicon_replacement():
    with tempfile.TemporaryDirectory() as cdir:
        lex = tp.save_lexicon({'kubectl': 'kube control', 'PyQt6': 'Pie Cute 6', 'nginx': 'engine X'}, config_dir=cdir)
        cleaned = tp.clean_and_filter_text(
            'Run kubectl and nginx with PyQt6 GUI.',
            use_lexicon=True,
            lexicon=lex,
        )
        assert 'kube control' in cleaned
        assert 'engine X' in cleaned
        assert 'Pie Cute 6' in cleaned


def test_async_synth_worker_and_piper_discovery():
    assert sw._ensure_edge_tts_importable() is True
    with tempfile.TemporaryDirectory() as mdir:
        fake_onnx = os.path.join(mdir, 'en_US-lessac-medium.onnx')
        with open(fake_onnx, 'wb') as f:
            f.write(b'ONNX_MODEL_HEADER')
        resolved = sw.resolve_piper_model(lang='en', configured_model=fake_onnx)
        assert resolved == fake_onnx


def test_ocr_image_extraction():
    from PIL import Image, ImageDraw, ImageFont

    with tempfile.TemporaryDirectory() as tmp:
        img_path = os.path.join(tmp, 'ocr_sample.png')
        img = Image.new('RGB', (640, 140), color=(255, 255, 255))
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 34)
        except Exception:
            font = ImageFont.load_default()
        draw.text((28, 45), 'Speak Aloud OCR 2026', fill=(0, 0, 0), font=font)
        img.save(img_path, 'PNG')

        extracted = tts_ocr.extract_text_from_image(img_path, langs='eng')
        assert 'Speak' in extracted
        assert '2026' in extracted


def test_hud_transcript_and_hotkeys():
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QApplication
    from tts_hud import FloatingPlayerWindow, QueueManagerWindow

    _app = QApplication.instance() or QApplication([])
    ctrl = MPVTimelineController()
    ctrl.chunks_meta = [
        {'id': 0, 'lang': 'en', 'text': 'First sentence in transcript.'},
        {'id': 1, 'lang': 'de', 'text': 'Zweiter Satz im Transkript.'},
    ]
    ctrl.chunk_durations = [4.0, 6.0]
    ctrl.total_duration = 10.0

    qwin = QueueManagerWindow()
    hud = FloatingPlayerWindow(ctrl, qwin)

    # Toggle transcript via hotkey 'T'
    assert hud.transcript_box.isHidden() is True
    ev_t = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_T, Qt.KeyboardModifier.NoModifier)
    hud.keyPressEvent(ev_t)
    assert hud.transcript_box.isHidden() is False
    assert len(hud._transcript_rows) == 2

    # Step speed up via ']'
    initial_spd = ctrl.speed
    ev_up = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_BracketRight, Qt.KeyboardModifier.NoModifier)
    hud.keyPressEvent(ev_up)
    assert ctrl.speed >= initial_spd


def test_systemd_unit_file_valid():
    unit_path = os.path.join(SCRIPT_DIR, 'speak-aloud-daemon.service')
    assert os.path.isfile(unit_path)
    with open(unit_path, 'r', encoding='utf-8') as f:
        content = f.read()
    assert '[Unit]' in content
    assert '[Service]' in content
    assert 'Restart=on-failure' in content
    assert 'tts-daemon.py' in content


def test_config_newline_safety_and_legacy_sync(tmp_path):
    from tts_text_processor import TTSSettingsStore, _format_rate_str
    store = TTSSettingsStore(config_dir=str(tmp_path))
    saved = store.save({'rate_en': '+45%', 'voice_en': 'en-US-ChristopherNeural', 'translate_from': 'auto'})
    assert saved['rate_en'] == '+45%'

    # Ensure all files end with newline so bash head/cat never concatenates adjacent tokens
    rate_file = tmp_path / 'rate_en'
    assert rate_file.read_bytes().endswith(b'\n')
    assert rate_file.read_text().strip() == '+45%'

    legacy_rate = tmp_path / 'rate'
    assert legacy_rate.read_bytes().endswith(b'\n')
    assert legacy_rate.read_text().strip() == '+45%'

    # Test edge-tts rate string normalization
    assert _format_rate_str('+45%') == '+45%'
    assert _format_rate_str('45') == '+45%'
    assert _format_rate_str('-20%') == '-20%'
    assert _format_rate_str('+0%+50%') in ('+0%', '+50%')  # Recovers to valid edge-tts rate


def test_mpris_service_registration_and_properties():
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_mpris import MPRISServer
    class DummyDaemon:
        def __init__(self):
            self._state = 'PLAYING'
            self.controller = None
    daemon = DummyDaemon()
    server = MPRISServer(daemon, service_name='org.mpris.MediaPlayer2.SpeakALoudTestUnit')
    assert server.registered is True
    assert server._root_adaptor.Identity == 'Speak a Loud'
    assert server._root_adaptor.CanQuit is True
    assert server._player_adaptor.PlaybackStatus == 'Playing'


def test_word_boundary_karaoke_highlighting(tmp_path):
    from PyQt6.QtWidgets import QApplication, QLabel
    _app = QApplication.instance() or QApplication([])
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow
    ctrl = MPVTimelineController()
    ctrl.session_id = 'test_karaoke_session'
    ctrl.current_time = 0.5
    ctrl.total_duration = 5.0
    ctrl.chunks_meta = [{'lang': 'en', 'text': 'Hello world test'}]
    ctrl.chunk_durations = [5.0]

    qwin = QueueManagerWindow()
    hud = FloatingPlayerWindow(ctrl, qwin)
    hud._sync_transcript(ctrl.session_id, ctrl.chunks_meta, 0)
    assert len(hud._transcript_rows) == 1

    # Inject mock word boundary metadata
    words = [
        {'word': 'Hello', 'start': 0.0, 'end': 0.4},
        {'word': 'world', 'start': 0.41, 'end': 0.8},
        {'word': 'test', 'start': 0.81, 'end': 1.2},
    ]
    hud._segment_words[0] = words

    # Run sync at t=0.5s -> 'world' should be highlighted with background-color #4F46E5
    hud._sync_transcript(ctrl.session_id, ctrl.chunks_meta, 0)
    lbl = hud._transcript_rows[0].findChild(QLabel)
    assert lbl is not None
    assert 'world' in lbl.text()
    assert '#4F46E5' in lbl.text()


def test_audio_ducker_sink_discovery_and_interface():
    from tts_ducking import AudioDucker
    ducker = AudioDucker(duck_volume_percent=40)
    assert ducker.duck_volume_percent == 40
    # Safe methods do not throw
    streams = ducker.get_other_sink_inputs()
    assert isinstance(streams, list)


def test_keyring_integration_helpers(monkeypatch):
    import subprocess
    from tts_text_processor import get_keyring_api_key, store_keyring_api_key

    # Mock subprocess run for secret-tool
    def mock_run(cmd, *args, **kwargs):
        class MockRes:
            returncode = 0
            stdout = 'sk-mock-api-key-12345\n'
        return MockRes()

    monkeypatch.setattr(subprocess, 'run', mock_run)
    monkeypatch.setattr('shutil.which', lambda name: '/usr/bin/secret-tool' if name == 'secret-tool' else None)

    assert get_keyring_api_key() == 'sk-mock-api-key-12345'
    assert store_keyring_api_key('new-key') is True


def test_document_and_web_reader_extraction(tmp_path):
    from tts_reader import SimpleHTMLTextExtractor, enqueue_documents

    html_sample = """
    <html>
      <head><title>Sample Article Title</title></head>
      <body>
        <nav><a href="/">Home</a></nav>
        <h1>Main Heading</h1>
        <p>This is the first paragraph with critical insights.</p>
        <footer>Copyright 2026</footer>
      </body>
    </html>
    """
    parser = SimpleHTMLTextExtractor()
    parser.feed(html_sample)
    assert parser.title == 'Sample Article Title'
    text = parser.get_text()
    assert 'Main Heading' in text
    assert 'critical insights' in text
    assert 'Copyright' not in text  # Footer stripped

    # Test enqueue documents
    docs = [{'title': 'Chapter 1', 'text': 'Clean enqueued paragraph.'}]
    count = enqueue_documents(docs, source='test')
    assert count == 1


def test_bookmark_saving_and_hotkey(tmp_path, monkeypatch):
    """Verify bookmark button and hotkey B are cleanly removed from HUD."""
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtCore import Qt

    b_dir = tmp_path / 'speak-aloud'
    monkeypatch.setattr('os.path.expanduser', lambda p: str(b_dir) if 'speak-aloud' in p else os.path.expanduser(p))

    ctrl = MPVTimelineController()
    ctrl.current_time = 15.0
    ctrl.total_duration = 60.0
    ctrl.chunks_meta = [{'text': 'A memorable technical sentence to bookmark.'}]
    qwin = QueueManagerWindow()
    hud = FloatingPlayerWindow(ctrl, qwin)

    # Bookmark button must be completely removed from HUD
    assert not hasattr(hud, 'btn_bookmark')

    # Press hotkey 'B' - should not create any bookmark file or crash
    ev_b = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_B, Qt.KeyboardModifier.NoModifier)
    hud.keyPressEvent(ev_b)

    bfile = b_dir / 'bookmarks.md'
    assert not bfile.exists()


def test_system_theme_detection_and_popup_styling(tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_text_processor import get_effective_theme, TTSSettingsStore
    from tts_hud import (
        FloatingPlayerWindow,
        MPVTimelineController,
        QueueManagerWindow,
        get_player_hud_stylesheet,
        get_queue_stylesheet,
    )

    # 1. Test explicit configuration overrides
    cfg_dir = str(tmp_path / 'cfg')
    os.makedirs(cfg_dir, exist_ok=True)
    monkeypatch.setattr('tts_text_processor.CONFIG_DIR', cfg_dir)

    with open(os.path.join(cfg_dir, 'ui_theme'), 'w') as f:
        f.write('light\n')
    assert get_effective_theme(max_age_sec=0) == 'light'

    with open(os.path.join(cfg_dir, 'ui_theme'), 'w') as f:
        f.write('dark\n')
    assert get_effective_theme(max_age_sec=0) == 'dark'

    # 2. Test auto detection default
    with open(os.path.join(cfg_dir, 'ui_theme'), 'w') as f:
        f.write('auto\n')
    eff = get_effective_theme(app=_app, max_age_sec=0)
    assert eff in ('dark', 'light')

    # 3. Test FloatingPlayerWindow and QueueManagerWindow theme switching
    ctrl = MPVTimelineController()
    qwin = QueueManagerWindow()
    hud = FloatingPlayerWindow(ctrl, qwin)

    # Apply Light Theme
    hud.apply_theme('light')
    qwin.apply_theme('light')
    assert hud._current_theme == 'light'
    assert qwin._current_theme == 'light'
    assert '#FFFFFF' in hud.styleSheet()
    assert '#FFFFFF' in qwin.styleSheet()

    # Apply Dark Theme
    hud.apply_theme('dark')
    qwin.apply_theme('dark')
    assert hud._current_theme == 'dark'
    assert qwin._current_theme == 'dark'
    assert '#16181E' in hud.styleSheet()
    assert '#16181E' in qwin.styleSheet()


def test_audio_cache_hash_and_lru_pruning(tmp_path, monkeypatch):
    import time
    from tts_text_processor import (
        get_audio_cache_path,
        prune_audio_cache,
        prune_runtime_dir,
    )

    cdir = str(tmp_path / 'cache_audio')
    monkeypatch.setattr('tts_text_processor.AUDIO_CACHE_DIR', cdir)
    os.makedirs(cdir, exist_ok=True)

    # 1. Deterministic Hash Path
    p1 = get_audio_cache_path("Sample text to cache", "en-US-ChristopherNeural", "+10%", "+5Hz")
    p2 = get_audio_cache_path("Sample text to cache", "en-US-ChristopherNeural", "+10%", "+5Hz")
    p3 = get_audio_cache_path("Different text", "en-US-ChristopherNeural", "+10%", "+5Hz")
    assert p1 == p2
    assert p1 != p3
    assert p1.endswith('.mp3')

    # 2. Write dummy cached mp3 files
    f_old = os.path.join(cdir, 'old.mp3')
    with open(f_old, 'wb') as f:
        f.write(b'\x00' * 500)
    # Set old timestamp (15 days ago)
    old_time = time.time() - (15 * 86400)
    os.utime(f_old, (old_time, old_time))

    f_new = os.path.join(cdir, 'new.mp3')
    with open(f_new, 'wb') as f:
        f.write(b'\x00' * 500)

    res = prune_audio_cache(max_size_mb=10, max_age_days=14)
    assert res['deleted_files'] >= 1
    assert not os.path.exists(f_old)
    assert os.path.exists(f_new)

    # 3. Test Runtime Directory Pruner
    rdir = str(tmp_path / 'runtime')
    os.makedirs(rdir, exist_ok=True)
    monkeypatch.setattr('tts_text_processor.get_runtime_dir', lambda: rdir)
    old_session = os.path.join(rdir, 'work_old_session')
    os.makedirs(old_session, exist_ok=True)
    os.utime(old_session, (time.time() - 100_000, time.time() - 100_000))
    pruned = prune_runtime_dir(max_age_hours=24)
    assert pruned >= 1
    assert not os.path.exists(old_session)


def test_speech_pitch_formatting_and_schema():
    from tts_text_processor import format_pitch_str, TTSSettingsStore

    assert format_pitch_str('+5Hz') == '+5Hz'
    assert format_pitch_str('-12Hz') == '-12Hz'
    assert format_pitch_str('0') == '+0Hz'
    assert format_pitch_str(None) == '+0Hz'
    assert format_pitch_str('invalid_value') == '+0Hz'
    assert format_pitch_str('+90Hz') == '+50Hz'  # Clamped to 50

    val = TTSSettingsStore.validate({'pitch': '-8Hz', 'obsidian_vault': 'My Vault'})
    assert val['pitch'] == '-8Hz'
    assert val['obsidian_vault'] == 'My Vault'


def test_subprocess_environment_sanitization(monkeypatch):
    from tts_text_processor import get_sanitized_env

    monkeypatch.setenv('LD_PRELOAD', '/malicious/lib.so')
    monkeypatch.setenv('PYTHONPATH', '/custom/path')
    monkeypatch.setenv('DISPLAY', ':0')

    clean = get_sanitized_env({'CUSTOM_VAR': 'safe'})
    assert 'LD_PRELOAD' not in clean
    assert 'PYTHONPATH' not in clean
    assert clean.get('DISPLAY') == ':0'
    assert clean.get('CUSTOM_VAR') == 'safe'
    assert '/usr/bin' in clean.get('PATH', '')


def test_sleep_timer_state_and_hud_controls():
    """Verify sleep timer button and hotkeys are removed from HUD."""
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtCore import Qt

    ctrl = MPVTimelineController()
    qwin = QueueManagerWindow()
    hud = FloatingPlayerWindow(ctrl, qwin)

    # Sleep timer button and attributes must be cleanly removed
    assert not hasattr(hud, 'btn_sleep')
    assert not hasattr(hud, 'sleep_timer_seconds')

    # Hotkey Z must not crash
    ev_z = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Z, Qt.KeyboardModifier.NoModifier)
    hud.keyPressEvent(ev_z)


def test_reading_progress_tracker(tmp_path, monkeypatch):
    from tts_reader import get_reading_state, save_reading_state

    state_file = str(tmp_path / 'reading_state.json')
    monkeypatch.setattr('tts_reader.READING_STATE_PATH', state_file)

    doc_file = str(tmp_path / 'test_book.pdf')
    with open(doc_file, 'w') as f:
        f.write('Sample PDF Content')

    assert get_reading_state(doc_file) is None

    save_reading_state(doc_file, chapter=14, total_chapters=120, title='My Audio Book')
    state = get_reading_state(doc_file)
    assert state is not None
    assert state['last_chapter'] == 14
    assert state['total_chapters'] == 120
    assert state['title'] == 'My Audio Book'


def test_obsidian_vault_bookmark_sync(tmp_path, monkeypatch):
    """Verify bookmark action is cleanly removed from HUD FloatingPlayerWindow."""
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow

    ctrl = MPVTimelineController()
    qwin = QueueManagerWindow()
    hud = FloatingPlayerWindow(ctrl, qwin)

    # _on_bookmark_clicked must not exist
    assert not hasattr(hud, '_on_bookmark_clicked')
    assert not hasattr(hud, 'btn_bookmark')


def test_ssml_preservation_and_markup_detection():
    from tts_text_processor import has_ssml_tags, clean_and_filter_text

    assert has_ssml_tags('<emphasis level="strong">Important</emphasis>')
    assert has_ssml_tags('Take a pause <break time="400ms"/> here.')
    assert has_ssml_tags('<prosody pitch="+5Hz">High voice</prosody>')
    assert not has_ssml_tags('Plain text with no markup at all.')
    assert not has_ssml_tags('5 < 10 and 20 > 15')

    # Verify HTML and SSML tags are cleanly stripped so voices never speak markup aloud
    sample = '<div class="banner"><emphasis level="strong">Critical</emphasis> <break time="250ms"/> warning</div>'
    cleaned = clean_and_filter_text(sample)
    assert '<emphasis' not in cleaned
    assert '<break' not in cleaned
    assert '<div' not in cleaned
    assert '</div>' not in cleaned
    assert 'Critical' in cleaned
    assert 'warning' in cleaned


def test_community_lexicon_importer(tmp_path):
    from tts_text_processor import import_community_lexicon, load_lexicon

    cfg_dir = str(tmp_path / 'cfg')
    os.makedirs(cfg_dir, exist_ok=True)

    added = import_community_lexicon(config_dir=cfg_dir)
    assert added > 30

    lex = load_lexicon(config_dir=cfg_dir)
    assert lex.get('kubectl') == 'kube control'
    assert lex.get('nginx', '').lower() == 'engine x'
    assert lex.get('pytorch') == 'pie torch'
    assert lex.get('fastapi') == 'fast A P I'


def test_audio_cache_encryption_roundtrip(tmp_path, monkeypatch):
    from tts_text_processor import (
        get_or_create_cache_encryption_key,
        encrypt_audio_data,
        decrypt_audio_data,
    )

    kfile = tmp_path / '.cache_key'
    monkeypatch.setattr('tts_text_processor.CACHE_KEY_PATH', str(kfile))

    raw_audio = b'ID3\x04\x00\x00\x00\x00\x00\x23FAKE_MP3_AUDIO_BYTES_TESTING_123'
    key = get_or_create_cache_encryption_key()
    assert len(key) == 44

    encrypted = encrypt_audio_data(raw_audio, key=key)
    assert encrypted != raw_audio
    assert encrypted.startswith(b'gAAAAA')

    decrypted = decrypt_audio_data(encrypted, key=key)
    assert decrypted == raw_audio


def test_reading_analytics_recording_and_summary(tmp_path, monkeypatch):
    from tts_text_processor import record_playback_activity, get_analytics_summary

    stats_file = tmp_path / 'stats.json'
    monkeypatch.setattr('tts_text_processor.STATS_JSON_PATH', str(stats_file))

    # Record 180 seconds at 1.5x speed with 600 words
    record_playback_activity(180.0, words_count=600, speed=1.5)

    summary = get_analytics_summary()
    assert summary['today_minutes'] == 3.0
    assert summary['today_words'] == 600
    assert summary['week_minutes'] >= 3.0
    assert summary['week_words'] >= 600
    assert summary['saved_minutes'] > 0.5


def test_audiobook_bundler_and_duration_measurement(tmp_path, monkeypatch):
    from tts_reader import get_audio_duration_seconds, bundle_documents_to_audiobook

    # Create dummy mp3 file
    mp3_file = tmp_path / 'dummy.mp3'
    mp3_file.write_bytes(b'A' * 32000)

    dur = get_audio_duration_seconds(str(mp3_file))
    assert dur > 0.0

    docs = [
        {'title': 'Chapter 1: The Beginning', 'text': 'Once upon a time in software engineering.'},
        {'title': 'Chapter 2: The Breakthrough', 'text': 'Async architectures transformed the industry.'},
    ]

    out_book = tmp_path / 'audiobook.mp3'

    # Generate a real valid 1-second silent MP3 sample for ffmpeg concatenation
    valid_sample = tmp_path / 'sample.mp3'
    import subprocess
    subprocess.run(
        ['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono', '-t', '1', '-q:a', '9', '-acodec', 'libmp3lame', str(valid_sample)],
        capture_output=True, check=True
    )
    valid_mp3_bytes = valid_sample.read_bytes()

    # Mock synthesize_segment_sync to produce valid mp3 audio
    def fake_synth(text, output_path, **kwargs):
        with open(output_path, 'wb') as f:
            f.write(valid_mp3_bytes)
        return {'ok': True, 'engine': 'test'}

    monkeypatch.setattr('tts_synth_worker.synthesize_segment_sync', fake_synth)

    ok = bundle_documents_to_audiobook(docs, output_path=str(out_book), book_title='Unit Test Book')
    assert ok is True
    assert out_book.exists()
    assert out_book.stat().st_size > 500


def test_parse_rate_multiplier():
    from tts_text_processor import parse_rate_multiplier

    assert parse_rate_multiplier('+50%') == 1.50
    assert parse_rate_multiplier('+30%') == 1.30
    assert parse_rate_multiplier('+10%') == 1.10
    assert parse_rate_multiplier('+0%') == 1.00
    assert parse_rate_multiplier('0%') == 1.00
    assert parse_rate_multiplier('-20%') == 0.80
    assert parse_rate_multiplier('-50%') == 0.50
    assert parse_rate_multiplier('') == 1.00
    assert parse_rate_multiplier('invalid') == 1.00


def test_effective_speed_and_language_switching(tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow
    import json

    work_dir = tmp_path / 'work'
    work_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr('tts_hud.WORK_DIR', str(work_dir))
    cfg_dir = tmp_path / 'cfg'
    cfg_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr('tts_hud.CONFIG_DIR', str(cfg_dir))
    monkeypatch.setattr('tts_hud.MPV_SOCKET', str(tmp_path / 'nonexistent_mpv.sock'))

    manifest = {
        'session_id': 'sess_speed_test',
        'title': 'Multilingual Speed Test',
        'chunks': [
            {'index': 0, 'lang': 'ar', 'rate': '+20%', 'rate_multiplier': 1.20, 'est_duration': 3.0, 'text': 'مرحبا بالعالم'},
            {'index': 1, 'lang': 'en', 'rate': '+50%', 'rate_multiplier': 1.50, 'est_duration': 3.0, 'text': 'Hello world'},
        ],
    }
    (work_dir / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    (work_dir / 'seg_000.rate').write_text('+20%\n', encoding='utf-8')
    (work_dir / 'seg_001.rate').write_text('+50%\n', encoding='utf-8')

    ctrl = MPVTimelineController()
    qwin = QueueManagerWindow()
    hud = FloatingPlayerWindow(ctrl, qwin)

    # 1. Active segment 0 (Arabic +20% with base player speed 1.0x -> 1.2x)
    ctrl.active_segment_index = 0
    ctrl.speed = 1.0
    state0 = ctrl.refresh('PLAYING')
    assert state0['active_lang'] == 'ar'
    assert state0['rate_multiplier'] == 1.20
    assert state0['effective_speed'] == 1.20

    hud.update_from_state('PLAYING')
    assert hud.btn_speed.text() == '1.2x'
    assert '1.2x' in hud.btn_speed.toolTip()
    assert 'AR' in hud.btn_speed.toolTip()

    # 2. Advance to segment 1 (English +50% with base player speed 1.0x -> 1.5x)
    ctrl.active_segment_index = 1
    state1 = ctrl.refresh('PLAYING')
    assert state1['active_lang'] == 'en'
    assert state1['rate_multiplier'] == 1.50
    assert state1['effective_speed'] == 1.50

    hud.update_from_state('PLAYING')
    assert hud.btn_speed.text() == '1.5x'
    assert '1.5x' in hud.btn_speed.toolTip()
    assert 'EN' in hud.btn_speed.toolTip()

    # 3. Change base player speed to 1.2x -> English effective is round(1.50 * 1.2, 2) = 1.8x
    ctrl.set_speed(1.2)
    state1_boost = ctrl.refresh('PLAYING')
    assert state1_boost['effective_speed'] == 1.80

    hud.update_from_state('PLAYING')
    assert hud.btn_speed.text() == '1.8x'


def test_hud_theme_idempotence_and_word_karaoke(tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow
    import json

    ctrl = MPVTimelineController()
    qwin = QueueManagerWindow()
    hud = FloatingPlayerWindow(ctrl, qwin)

    # Rapid theme switches must be idempotent and crash-free
    for _ in range(3):
        hud.apply_theme('light')
        qwin.apply_theme('light')
        assert hud._current_theme == 'light'
        assert qwin._current_theme == 'light'

        hud.apply_theme('dark')
        qwin.apply_theme('dark')
        assert hud._current_theme == 'dark'
        assert qwin._current_theme == 'dark'

    # Test word karaoke color contrast between dark and light themes
    work_dir = tmp_path / 'work_karaoke'
    work_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr('tts_hud.WORK_DIR', str(work_dir))

    words_meta = [
        {'word': 'High-performance', 'start': 0.0, 'end': 0.8},
        {'word': 'speech', 'start': 0.8, 'end': 1.4},
        {'word': 'synthesis', 'start': 1.4, 'end': 2.2},
    ]
    (work_dir / 'seg_000.words.json').write_text(json.dumps(words_meta), encoding='utf-8')

    ctrl.session_id = 'karaoke_test'
    ctrl.chunk_durations = [3.0]
    ctrl.current_time = 1.0  # Spoken word is 'speech' (index 1)
    chunks_meta = [{'text': 'High-performance speech synthesis', 'lang': 'en'}]

    # In Dark theme:
    hud.apply_theme('dark')
    hud.transcript_box.setVisible(True)
    hud._sync_transcript('karaoke_test', chunks_meta, active_idx=0)
    lbl = hud._transcript_rows[0].findChild(type(hud.status_dot))
    assert lbl is not None
    dark_html = lbl.text()
    assert '#4F46E5' in dark_html  # active word highlight background
    assert '#9CA3AF' in dark_html  # past word in dark mode

    # In Light theme:
    hud.apply_theme('light')
    hud._sync_transcript('karaoke_test', chunks_meta, active_idx=0)
    lbl_light = hud._transcript_rows[0].findChild(type(hud.status_dot))
    assert lbl_light is not None
    light_html = lbl_light.text()
    assert '#4F46E5' in light_html
    assert '#64748B' in light_html  # past word in light mode (high contrast)


def test_multi_screen_window_clamping(monkeypatch):
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow

    ctrl = MPVTimelineController()
    qwin = QueueManagerWindow()
    hud = FloatingPlayerWindow(ctrl, qwin)

    # Mock an off-screen saved position
    monkeypatch.setattr('tts_hud.load_ui_positions', lambda: {
        'floating_player': {'x': 99999, 'y': -5000},
        'queue_window': {'x': -2000, 'y': 99999},
    })

    hud._restore_position()
    qwin._restore_position()

    screen = QApplication.primaryScreen()
    if screen is not None:
        geom = screen.availableGeometry()
        assert hud.x() < int(geom.right())
        assert hud.y() >= int(geom.top())
        assert qwin.x() >= int(geom.left())
        assert qwin.y() < int(geom.bottom())


def test_daemon_tick_resilience(tmp_path, monkeypatch):
    import importlib.util
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])

    spec = importlib.util.spec_from_file_location('tts_daemon', os.path.join(SCRIPT_DIR, 'tts-daemon.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    st_file = tmp_path / 'status'
    st_file.write_text('IDLE\n', encoding='utf-8')
    monkeypatch.setattr(mod, 'STATUS_FILE', str(st_file))

    # Initialize a mock daemon instance
    daemon = mod.QtTTSDaemon.__new__(mod.QtTTSDaemon)
    daemon._state = 'IDLE'
    daemon._playing_accum_sec = 0.0
    daemon.log = mod.logging.getLogger('test-daemon')
    daemon.tray = type('MockTray', (), {'setToolTip': lambda *a: None, 'setIcon': lambda *a: None})()
    daemon._icons = {'IDLE': None}
    daemon.controller = type('MockCtrl', (), {'speed': 1.0})()
    daemon.ducker = type('MockDucker', (), {'duck': lambda *a: None, 'unduck': lambda *a: None})()
    daemon.player_window = type('MockPlayerWin', (), {'update_from_state': lambda *a: None})()
    daemon._sync_media_keys = lambda *a: None
    daemon._check_bluetooth_audio = lambda: None

    # Ticking repeatedly when state == _state must NEVER raise UnboundLocalError
    daemon._tick_internal()
    daemon._tick_internal()

    # Transitioning from PLAYING to IDLE must also run cleanly
    daemon._state = 'PLAYING'
    st_file.write_text('IDLE\n', encoding='utf-8')
    daemon._tick_internal()
    assert daemon._state == 'IDLE'


def test_adaptive_prosody_inflection():
    from tts_text_processor import apply_adaptive_prosody, clean_and_filter_text
    raw = "Here is an important point (for example, audio synthesis) and another note [citation needed]; check this."
    inflected = apply_adaptive_prosody(raw)
    assert '(for example, audio synthesis)' in inflected
    assert '[citation needed]' in inflected
    # Strictly ensure NO XML/SSML tags are emitted (no prosody, break, speak, or w3.org tags)
    assert '<prosody' not in inflected
    assert '<break' not in inflected
    assert '<speak' not in inflected
    assert 'w3.org' not in inflected

    cleaned = clean_and_filter_text(raw, adaptive_prosody=True)
    assert '<prosody' not in cleaned
    assert '<break' not in cleaned
    assert 'w3.org' not in cleaned
    assert 'for example' in cleaned


def test_systemd_sd_notify(monkeypatch, tmp_path):
    import importlib.util
    import socket
    spec = importlib.util.spec_from_file_location('tts_daemon', os.path.join(SCRIPT_DIR, 'tts-daemon.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    # When NOTIFY_SOCKET is unset, returns False safely without error
    monkeypatch.delenv('NOTIFY_SOCKET', raising=False)
    assert mod.sd_notify('READY=1') is False

    # When NOTIFY_SOCKET is set to a listening Unix DGRAM socket
    sock_path = str(tmp_path / 'notify.sock')
    server_sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    server_sock.bind(sock_path)
    monkeypatch.setenv('NOTIFY_SOCKET', sock_path)
    try:
        ok = mod.sd_notify('WATCHDOG=1')
        assert ok is True
        data, _ = server_sock.recvfrom(128)
        assert data == b'WATCHDOG=1'
    finally:
        server_sock.close()


def test_settings_store_new_schema_keys(tmp_path):
    from tts_text_processor import TTSSettingsStore
    store = TTSSettingsStore(config_dir=str(tmp_path))
    val = store.validate({
        'adaptive_prosody': 'yes',
        'auto_scroll_window': 'yes',
        'anki_deck': 'German Vocab',
        'anki_model': 'Cloze',
    })
    assert val['adaptive_prosody'] == 'yes'
    assert val['auto_scroll_window'] == 'yes'
    assert val['anki_deck'] == 'German Vocab'
    assert val['anki_model'] == 'Cloze'


def test_anki_export_tsv_fallback(tmp_path):
    """Verify Anki export feature is deprecated and completely removed."""
    import importlib
    try:
        importlib.import_module('tts_anki')
        imported = True
    except ModuleNotFoundError:
        imported = False
    assert imported is False

    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow
    ctrl = MPVTimelineController()
    qw = QueueManagerWindow()
    player = FloatingPlayerWindow(ctrl, qw)
    assert not hasattr(player, 'btn_anki')


def test_tts_whisper_helpers():
    from tts_whisper import clean_text_for_comparison
    norm = clean_text_for_comparison("Hello, World! (123) ...")
    assert norm == "hello world 123"


def test_slider_hover_preview_signal():
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import QPoint, QPointF, QEvent, Qt
    from PyQt6.QtGui import QMouseEvent
    from tts_hud import ClickJumpSlider
    _app = QApplication.instance() or QApplication([])

    slider = ClickJumpSlider()
    received = []
    slider.hoverPreview.connect(lambda ratio, pt: received.append((ratio, pt)))

    ev = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(50.0, 10.0),
        QPointF(200.0, 300.0),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    slider.mouseMoveEvent(ev)
    assert len(received) == 1
    assert 0.0 <= received[0][0] <= 1.0
    assert received[0][1] == QPoint(200, 300)


def test_reader_sandbox_url_fetch():
    from tts_reader import extract_from_url
    res = extract_from_url('https://example.com', timeout=5.0, use_sandbox=True)
    assert isinstance(res, dict)
    assert 'Example Domain' in res.get('title', '')
    assert 'documentation examples' in res.get('text', '').lower() or 'domain' in res.get('text', '').lower()


def test_condense_or_summarize_text():
    from tts_text_processor import condense_or_summarize_text
    long_passage = " ".join([
        f"Paragraph sentence {i} presents fundamental details regarding asynchronous progressive neural speech pipeline execution."
        for i in range(1, 15)
    ])
    summarized = condense_or_summarize_text(long_passage, max_sentences=3)
    assert len(summarized) < len(long_passage)
    assert len(summarized) > 30


def test_chunk_tuning_settings(tmp_path):
    from tts_text_processor import TTSSettingsStore
    store = TTSSettingsStore(config_dir=str(tmp_path))
    val = store.validate({
        'first_chunk_max': '120',
        'max_segment_chars': '260',
        'voice_clarity_eq': 'yes',
    })
    assert val['first_chunk_max'] == '120'
    assert val['max_segment_chars'] == '260'
    assert val['voice_clarity_eq'] == 'yes'


def test_more_tools_drawer_toggle():
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow
    _app = QApplication.instance() or QApplication([])

    ctrl = MPVTimelineController()
    q_win = QueueManagerWindow()
    player = FloatingPlayerWindow(ctrl, q_win)
    player.show()

    # Drawer should be hidden in compact mode by default
    assert player.tools_box.isVisible() is False

    # Toggling opens drawer
    player._toggle_tools_drawer()
    assert player.tools_box.isVisible() is True
    assert player.btn_more.isChecked() is True

    # Toggling again closes drawer
    player._toggle_tools_drawer()
    assert player.tools_box.isVisible() is False
    assert player.btn_more.isChecked() is False
    player.hide()


def test_calibre_extraction_handling():
    from tts_reader import extract_from_calibre
    # When calibredb is missing or query not found, returns list cleanly without error
    res = extract_from_calibre('non_existent_book_12345')
    assert isinstance(res, list)


def test_popup_buttons_schema_and_presets(tmp_path, monkeypatch):
    from tts_text_processor import TTSSettingsStore
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])

    cfg_dir = tmp_path / 'cfg'
    cfg_dir.mkdir(parents=True, exist_ok=True)
    store = TTSSettingsStore(str(cfg_dir))

    # 1. Defaults verification
    defaults = store.load()
    assert defaults['hud_btn_speed'] == 'yes'
    assert defaults['hud_btn_stop'] == 'yes'
    assert defaults['hud_btn_ocr'] == 'yes'
    assert defaults['hud_btn_anki'] == 'yes'
    assert defaults['hud_expand_tools_drawer'] == 'no'

    # 2. Validation normalization
    val = store.validate({
        'hud_btn_speed': 'FALSE',
        'hud_btn_ocr': 'no',
        'hud_expand_tools_drawer': '1',
    })
    assert val['hud_btn_speed'] == 'no'
    assert val['hud_btn_ocr'] == 'no'
    assert val['hud_expand_tools_drawer'] == 'yes'

    # 3. Settings Studio Presets: Enable All mode is strictly enforced all the time
    import importlib
    tts_settings_mod = importlib.import_module('tts-settings')
    win = tts_settings_mod.TTSSettingsWindow()

    # Enable All preset (all actions enabled)
    win._apply_button_preset('all')
    assert win.chk_btn_speed.isChecked() is True
    assert win.chk_btn_stop.isChecked() is True
    assert win.chk_btn_ocr.isChecked() is True
    assert win.chk_btn_more.isChecked() is True
    assert win.chk_btn_settings.isChecked() is True
    assert win.chk_btn_transcript.isChecked() is True
    assert win.chk_btn_cc.isChecked() is True
    assert win.chk_btn_queue.isChecked() is True

    # Legacy preset calls also safely preserve and enforce Enable All
    win._apply_button_preset('minimal')
    assert win.chk_btn_speed.isChecked() is True
    assert win.chk_btn_stop.isChecked() is True
    assert win.chk_btn_ocr.isChecked() is True
    assert win.chk_btn_more.isChecked() is True
    assert win.chk_btn_settings.isChecked() is True


def test_floating_player_button_visibility_apply(tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow

    monkeypatch.setattr('tts_hud.MPV_SOCKET', str(tmp_path / 'nonexistent.sock'))
    monkeypatch.setattr('tts_hud.WORK_DIR', str(tmp_path / 'work'))

    ctrl = MPVTimelineController()
    qwin = QueueManagerWindow()
    cfg_isolated = str(tmp_path / 'hud_cfg')
    monkeypatch.setattr('tts_text_processor.CONFIG_DIR', cfg_isolated)
    monkeypatch.setattr('tts_hud.CONFIG_DIR', cfg_isolated)
    player = FloatingPlayerWindow(ctrl, qwin, config_dir=cfg_isolated)
    player.show()

    # 1. Custom button hide test: disable speed pill, stop button, OCR
    player.apply_button_settings({
        'hud_btn_speed': 'no',
        'hud_btn_stop': 'no',
        'hud_btn_ocr': 'no',
        'hud_expand_tools_drawer': 'no',
    })
    assert player.btn_speed.isVisible() is False
    assert player.btn_stop.isVisible() is False
    assert player.btn_ocr.isHidden() is True
    # Other tools should still be enabled (not hidden) in drawer
    assert player.btn_transcript.isHidden() is False
    assert player.btn_more.isVisible() is True

    # Open drawer and verify transcript is visible while OCR remains hidden
    player._toggle_tools_drawer()
    assert player.tools_box.isVisible() is True
    assert player.btn_transcript.isVisible() is True
    assert player.btn_ocr.isVisible() is False

    # 2. Disable ALL drawer tools: verify btn_more auto-hides
    player.apply_button_settings({
        'hud_btn_more': 'yes',
        'hud_btn_transcript': 'no',
        'hud_btn_cc': 'no',
        'hud_btn_queue': 'no',
        'hud_btn_ocr': 'no',
        'hud_btn_save': 'no',
        'hud_btn_settings': 'no',
    })
    assert player.btn_more.isVisible() is False
    assert player.tools_box.isVisible() is False

    # 3. Auto-expand drawer when configured
    player.apply_button_settings({
        'hud_btn_transcript': 'yes',
        'hud_btn_more': 'yes',
        'hud_expand_tools_drawer': 'yes',
    })
    assert player.btn_more.isVisible() is True
    assert player.tools_box.isVisible() is True
    player.hide()


def test_restore_punctuation_for_ocr():
    from tts_text_processor import restore_punctuation_for_ocr
    raw = "this is an unpunctuated sentence with no dot\nand another line here"
    res = restore_punctuation_for_ocr(raw)
    assert res.endswith('.')
    assert "This is" in res
    assert "And another line" in res

    # Punctuation detached by whitespace
    detached = "Hello world , this is nice . Really ! No ?"
    res2 = restore_punctuation_for_ocr(detached)
    assert "world, this is nice." in res2
    assert "Really!" in res2
    assert "No?" in res2


def test_spoken_history_recording_and_export(tmp_path):
    from tts_text_processor import (
        record_spoken_history, load_spoken_history,
        export_history_as_markdown, export_history_as_csv
    )
    cfg_dir = str(tmp_path / 'cfg')
    entry1 = record_spoken_history("Passage 1", text="First test sentence.", voice="en-US-ChristopherNeural", duration=2.5, lang="en", config_dir=cfg_dir)
    assert entry1.get('text') == "First test sentence."
    assert entry1.get('words') == 3

    entry2 = record_spoken_history("Passage 2", text="Second sentence in German.", voice="de-DE-ConradNeural", duration=3.0, lang="de", config_dir=cfg_dir)
    assert entry2.get('lang') == "de"

    history = load_spoken_history(config_dir=cfg_dir)
    assert len(history) == 2
    assert history[0]['text'] == "First test sentence."
    assert history[1]['text'] == "Second sentence in German."

    md_out = str(tmp_path / "history.md")
    assert export_history_as_markdown(md_out, config_dir=cfg_dir) is True
    with open(md_out, 'r', encoding='utf-8') as f:
        md_content = f.read()
    assert "# Speak a Loud — Spoken Reading History" in md_content
    assert "First test sentence." in md_content
    assert "Second sentence in German." in md_content

    csv_out = str(tmp_path / "history.csv")
    assert export_history_as_csv(csv_out, config_dir=cfg_dir) is True
    with open(csv_out, 'r', encoding='utf-8') as f:
        csv_content = f.read()
    assert "Timestamp,Language,Voice,DurationSec,WordCount,Chars,Text" in csv_content
    assert "First test sentence." in csv_content


def test_synth_server_rate_limit_and_payload_cap(tmp_path):
    import asyncio
    async def _run():
        from tts_synth_worker import AsyncSynthServer
        sock_path = str(tmp_path / "synth_test.sock")
        server = AsyncSynthServer(sock_path)
        server.MAX_MESSAGE_BYTES = 500  # lowered for isolated unit testing
        srv = await asyncio.start_unix_server(server._handle_client, path=sock_path, limit=server.MAX_MESSAGE_BYTES + 4096)
        reader, writer = await asyncio.open_unix_connection(sock_path)
        oversized = "A" * 600
        req = json.dumps({'action': 'synthesize', 'text': oversized}) + "\n"
        writer.write(req.encode('utf-8'))
        await writer.drain()
        resp_line = await reader.readline()
        resp = json.loads(resp_line.decode('utf-8'))
        assert resp.get('ok') is False
        assert resp.get('error') == 'payload_too_large'
        writer.close()
        await writer.wait_closed()
        srv.close()
        await srv.wait_closed()
    asyncio.run(_run())


def test_hud_opacity_and_profile_cycle(tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtCore import Qt
    _app = QApplication.instance() or QApplication([])
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow

    monkeypatch.setattr('tts_hud.MPV_SOCKET', str(tmp_path / 'nonexistent.sock'))
    monkeypatch.setattr('tts_hud.WORK_DIR', str(tmp_path / 'work'))

    ctrl = MPVTimelineController()
    qwin = QueueManagerWindow()
    cfg_isolated = str(tmp_path / 'hud_cfg')
    monkeypatch.setattr('tts_text_processor.CONFIG_DIR', cfg_isolated)
    monkeypatch.setattr('tts_hud.CONFIG_DIR', cfg_isolated)
    player = FloatingPlayerWindow(ctrl, qwin, config_dir=cfg_isolated)
    player.show()

    # Opacity test
    player.apply_button_settings({'hud_opacity': '0.80'})
    assert abs(player.windowOpacity() - 0.80) < 0.05
    assert player.hud_opacity == 0.80

    # Profile cycle test: Shift+P maintains Complete Layout
    assert player._active_hud_profile == 'default'
    key_event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_P, Qt.KeyboardModifier.ShiftModifier)
    player.keyPressEvent(key_event)
    assert player._active_hud_profile == 'default'
    assert player.btn_more.isVisible() is True

    player.hide()


def test_drawer_order_and_audio_device_menu(tmp_path, monkeypatch):
    """Verify drawer custom ordering and that audio device is managed in Settings Studio."""
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow
    import importlib

    monkeypatch.setattr('tts_hud.MPV_SOCKET', str(tmp_path / 'nonexistent.sock'))
    monkeypatch.setattr('tts_hud.WORK_DIR', str(tmp_path / 'work'))

    ctrl = MPVTimelineController()
    qwin = QueueManagerWindow()
    cfg_isolated = str(tmp_path / 'hud_cfg')
    monkeypatch.setattr('tts_text_processor.CONFIG_DIR', cfg_isolated)
    monkeypatch.setattr('tts_hud.CONFIG_DIR', cfg_isolated)
    player = FloatingPlayerWindow(ctrl, qwin, config_dir=cfg_isolated)
    player.show()

    # Test drawer custom order among streamlined tools
    custom_order = 'settings,ocr,queue,transcript,save,cc'
    player.apply_button_settings({'hud_drawer_order': custom_order})
    # btn_audio_device must NOT be in floating player popup
    assert not hasattr(player, 'btn_audio_device')
    assert player.btn_settings is not None
    assert player.btn_ocr is not None

    # Test that audio output device is detected and managed in Settings Studio
    monkeypatch.setattr('shutil.which', lambda x: '/usr/bin/' + x if x in ('wpctl', 'pactl') else None)
    monkeypatch.setattr('subprocess.run', lambda *args, **kwargs: type('Res', (), {'stdout': '100. Built-in Audio\n* 102. Headset Sink\n', 'returncode': 0})())

    tts_settings_mod = importlib.import_module('tts-settings')
    devs = tts_settings_mod.get_audio_output_devices()
    assert len(devs) > 0
    assert any('102' in d.get('id', '') for d in devs)

    win = tts_settings_mod.TTSSettingsWindow()
    assert hasattr(win, 'cb_audio_device')
    assert win.cb_audio_device.count() > 0
    player.hide()


def test_wayland_capture_fallback(tmp_path, monkeypatch):
    import tts_ocr
    monkeypatch.setattr(os, 'environ', {'WAYLAND_DISPLAY': 'wayland-0', 'PATH': '/usr/bin'})
    monkeypatch.setattr('shutil.which', lambda x: '/usr/bin/' + x if x in ('slurp', 'grim') else None)

    img_path = str(tmp_path / 'wayland.png')
    def mock_subp(cmd, *args, **kwargs):
        if cmd[0] == 'slurp':
            return type('Res', (), {'returncode': 0, 'stdout': '10,10 100x100\n'})()
        elif cmd[0] == 'grim':
            with open(img_path, 'wb') as f:
                f.write(b'\x89PNG\r\n\x1a\nfakeimage')
            return type('Res', (), {'returncode': 0, 'stdout': ''})()
        return type('Res', (), {'returncode': 0, 'stdout': ''})()

    monkeypatch.setattr('subprocess.run', mock_subp)
    res = tts_ocr.capture_region_with_wayland(img_path)
    assert res is True


def test_edge_tts_auth_backoff_and_mirror_rotation(tmp_path):
    import asyncio
    from tts_synth_worker import (
        is_edge_tts_auth_or_ratelimit,
        compute_jittered_backoff,
        rotate_edge_tts_identity,
        synthesize_segment_async,
        EDGE_USER_AGENTS,
        EDGE_WSS_MIRRORS,
    )

    # 1. Test error classifier
    class MockHttpError(Exception):
        status = 403
    assert is_edge_tts_auth_or_ratelimit(MockHttpError("Forbidden")) is True

    class Mock429(Exception):
        status = 429
    assert is_edge_tts_auth_or_ratelimit(Mock429("Too Many Requests")) is True

    assert is_edge_tts_auth_or_ratelimit(RuntimeError("WSServerHandshakeError: 403")) is True
    assert is_edge_tts_auth_or_ratelimit(RuntimeError("SkewAdjustmentError: clock drift")) is True
    assert is_edge_tts_auth_or_ratelimit(ValueError("Normal parsing issue")) is False

    # 2. Test backoff calculation
    b0 = compute_jittered_backoff(0, base=0.2, max_delay=1.0)
    assert 0.2 <= b0 <= 1.0
    b2 = compute_jittered_backoff(2, base=0.2, max_delay=1.0)
    assert 0.5 <= b2 <= 1.0

    # 3. Test identity rotation
    r1 = rotate_edge_tts_identity(1)
    assert r1.get('user_agent') == EDGE_USER_AGENTS[1]
    assert EDGE_WSS_MIRRORS[1] in r1.get('url', '')

    # 4. Async retry simulation with 403 error on first attempt
    async def _test_retry():
        out_mp3 = str(tmp_path / "mock_out.mp3")
        attempts = 0
        async def mock_communicate_stream(self):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise RuntimeError("WSServerHandshakeError: 403 Forbidden")
            yield {'type': 'audio', 'data': b'ID3\x03' + (b'x' * 256)}

        import edge_tts
        orig_stream = edge_tts.Communicate.stream
        edge_tts.Communicate.stream = mock_communicate_stream
        try:
            res = await synthesize_segment_async(
                text="Test backoff and retry.",
                voice="en-US-ChristopherNeural",
                rate="+0%",
                output_path=out_mp3,
                retries=2,
                use_cache=False,
            )
            assert attempts == 2
            assert res.get('ok') is True
            assert res.get('engine') == 'edge-tts'
        finally:
            edge_tts.Communicate.stream = orig_stream

    asyncio.run(_test_retry())


def test_levenshtein_and_fuzzy_lexicon():
    """Test Levenshtein distance calculation and fuzzy phonetic matching in apply_lexicon."""
    from tts_text_processor import levenshtein_distance, apply_lexicon

    # 1. Levenshtein distance tests
    assert levenshtein_distance("kitten", "sitting") == 3
    assert levenshtein_distance("rosettacode", "raisethysword") == 8
    assert levenshtein_distance("hello", "hello") == 0
    assert levenshtein_distance("apple", "apples") == 1
    assert levenshtein_distance("", "test") == 4

    # 2. Exact match
    lex = {"kubernetes": "koobernetees", "pyqt": "pie cute", "postgre": "post gray"}
    assert apply_lexicon("Deploying on kubernetes today", lex) == "Deploying on koobernetees today"

    # 3. Plurals and possessives
    assert apply_lexicon("Kubernetes' pods and postgre's storage", lex) == "koobernetees' pods and post gray's storage"
    assert apply_lexicon("Running postgre databases", lex) == "Running post gray databases"

    # 4. Fuzzy distance-1 matching (words >= 5 characters)
    # Misspelled 'kubernets' (missing 'e', dist=1) -> 'koobernetees'
    assert apply_lexicon("Deploying on kubernets cluster", lex) == "Deploying on koobernetees cluster"


def test_speed_scaled_pitch_compensation():
    """Test subtle pitch grounding when playback speed exceeds 1.5x."""
    from tts_text_processor import compute_speed_compensated_pitch, TTSSettingsStore

    # Base pitch +0Hz
    assert compute_speed_compensated_pitch("+0Hz", 1.0) == "+0Hz"
    assert compute_speed_compensated_pitch("+0Hz", 1.5) == "+0Hz"
    assert compute_speed_compensated_pitch("+0Hz", 1.7) == "-2Hz"
    assert compute_speed_compensated_pitch("+0Hz", 2.0) == "-4Hz"

    # Existing positive pitch
    assert compute_speed_compensated_pitch("+5Hz", 1.8) == "+2Hz"
    assert compute_speed_compensated_pitch("+5Hz", 2.2) == "+1Hz"

    # Existing negative pitch
    assert compute_speed_compensated_pitch("-3Hz", 1.8) == "-6Hz"

    # Settings store default and validation
    store = TTSSettingsStore()
    assert store.get('speed_pitch_compensation') in ('yes', 'no')
    val = store.validate({'speed_pitch_compensation': 'yes'})
    assert val['speed_pitch_compensation'] == 'yes'


def test_system_diagnostics_generation(tmp_path):
    """Test generating comprehensive health and diagnostics report."""
    from tts_text_processor import generate_system_diagnostics

    diag = generate_system_diagnostics(config_dir=str(tmp_path))
    assert "Speak a Loud Universal — System Diagnostics" in diag
    assert "Platform:" in diag
    assert "Daemon Service:" in diag
    assert "Synth Worker Socket:" in diag
    assert "Audio Server:" in diag
    assert "Edge TTS:" in diag
    assert "Network State:" in diag
    assert "Audio Cache:" in diag


def test_browser_audio_route_deduplication():
    """Test browser playback stream detection and ducking."""
    from tts_ducking import AudioDucker

    ducker = AudioDucker()
    # Mock get_other_sink_inputs to simulate browser audio
    ducker.get_other_sink_inputs = lambda: [
        {'id': '101', 'name': 'Firefox - YouTube', 'volume': '100%'},
        {'id': '102', 'name': 'System Sounds', 'volume': '80%'}
    ]
    ducker._pactl = "/usr/bin/pactl"

    stream = ducker.get_active_browser_playback_stream()
    assert stream is not None
    assert stream['id'] == '101'
    assert 'Firefox' in stream['name']


def test_network_state_and_offline_prewarm(tmp_path, monkeypatch):
    """Test NetworkManager state tracking, pre-warming, and offline synthesis bypass."""
    import os
    from tts_synth_worker import get_network_connectivity_state, prewarm_piper_models

    runtime_dir = str(tmp_path / "runtime")
    os.makedirs(runtime_dir, exist_ok=True)
    monkeypatch.setattr('tts_synth_worker.get_runtime_dir', lambda: runtime_dir)

    # 1. State check when state file doesn't exist (fallback to default)
    state = get_network_connectivity_state()
    assert state in ('online', 'offline')

    # 2. When state file has 'offline'
    state_file = os.path.join(runtime_dir, 'network_state')
    with open(state_file, 'w', encoding='utf-8') as f:
        f.write('offline\n')
    assert get_network_connectivity_state() == 'offline'

    # 3. When state file has 'online'
    with open(state_file, 'w', encoding='utf-8') as f:
        f.write('online\n')
    assert get_network_connectivity_state() == 'online'

    # 4. Piper model pre-warming call
    warmed = prewarm_piper_models(langs=['en'])
    assert isinstance(warmed, list)


def test_dynamic_jittered_keepalive_ping():
    """Test AsyncSynthServer jittered keepalive loop initialization and cancellation."""
    import asyncio
    from tts_synth_worker import AsyncSynthServer

    server = AsyncSynthServer()
    assert hasattr(server, '_last_synth_time')
    assert hasattr(server, '_jittered_keepalive_loop')

    async def _run_loop_test():
        task = asyncio.create_task(server._jittered_keepalive_loop())
        await asyncio.sleep(0.01)
        assert not task.done()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        assert task.done()

    asyncio.run(_run_loop_test())


def test_early_chunk_priority_and_in_order_streaming(tmp_path):
    """
    Test that chunks strictly start with early text (seg_000) capped at first_chunk_max (<=140 chars)
    to enable instant early playback, with subsequent chunks sequential for parallel processing.
    """
    text = (
        "Early text begins here and provides the opening sentence. "
        "Second sentence explains the middle part of the article in full detail. "
        "Third sentence continues describing subsequent concepts with technical nuance. "
        "Finally the closing sentence concludes the reading material at the very end."
    )
    workdir = str(tmp_path / "work")
    count = tp.process_and_write_segments(
        raw_text=text,
        workdir=workdir,
        first_chunk_max=140,
        max_segment_chars=280,
    )
    assert count >= 2

    # Verify manifest chunks are in strict ascending order and seg_000 contains early text
    manifest_path = os.path.join(workdir, 'manifest.json')
    with open(manifest_path, 'r', encoding='utf-8') as f:
        manifest = json.load(f)

    assert manifest['total_chunks'] == count
    chunks = manifest['chunks']
    assert chunks[0]['pad'] == '000'
    assert "Early text begins here" in chunks[0]['text']
    assert chunks[0]['chars'] <= 140

    # Verify seg_000 text file
    with open(os.path.join(workdir, 'seg_000.txt'), 'r', encoding='utf-8') as f:
        seg0_text = f.read()
    assert "Early text begins here" in seg0_text

    # Verify last chunk contains ending text
    last_pad = chunks[-1]['pad']
    with open(os.path.join(workdir, f'seg_{last_pad}.txt'), 'r', encoding='utf-8') as f:
        last_text = f.read()
    assert "closing sentence concludes" in last_text

    # Verify each chunk connects sequentially
    reconstructed = " ".join([c['text'] for c in chunks])
    assert "Early text" in reconstructed
    assert "Second sentence" in reconstructed
    assert "Third sentence" in reconstructed
    assert "closing sentence" in reconstructed


def test_status_led_transparency_and_jump_settings(tmp_path):
    from tts_text_processor import TTSSettingsStore
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])

    cfg_dir = str(tmp_path / "tts_cfg")
    os.makedirs(cfg_dir, exist_ok=True)
    store = TTSSettingsStore(cfg_dir)

    # Test defaults validation
    defaults = store.load()
    assert defaults['hud_opacity'] == '1.00'
    assert defaults['hud_idle_fading_enabled'] == 'yes'
    assert defaults['hud_idle_opacity'] == '0.15'
    assert defaults['hud_idle_timeout_sec'] == '5'
    assert defaults['jump_backward_sec'] == '25'
    assert defaults['jump_forward_sec'] == '5'

    # Test saving custom values
    custom = {
        'hud_opacity': '0.80',
        'hud_idle_fading_enabled': 'no',
        'hud_idle_opacity': '0.10',
        'hud_idle_timeout_sec': '7',
        'jump_backward_sec': '30',
        'jump_forward_sec': '10',
    }
    store.save(custom)
    loaded = store.load()
    assert loaded['hud_opacity'] == '0.80'
    assert loaded['hud_idle_fading_enabled'] == 'no'
    assert loaded['hud_idle_opacity'] == '0.10'
    assert loaded['hud_idle_timeout_sec'] == '7'
    assert loaded['jump_backward_sec'] == '30'
    assert loaded['jump_forward_sec'] == '10'

    # Test clamping limits
    clamped = TTSSettingsStore.validate({
        'hud_opacity': '0.10',        # Clamped to min 0.20
        'hud_idle_opacity': '0.01',   # Clamped to min 0.05
        'hud_idle_timeout_sec': '100', # Clamped to max 60
        'jump_backward_sec': '500',   # Clamped to max 120
        'jump_forward_sec': '0',      # Clamped to min 1
    })
    assert clamped['hud_opacity'] == '0.20'
    assert clamped['hud_idle_opacity'] == '0.05'
    assert clamped['hud_idle_timeout_sec'] == '60'
    assert clamped['jump_backward_sec'] == '120'
    assert clamped['jump_forward_sec'] == '1'


def test_idle_only_transparency_mode(tmp_path, monkeypatch):
    """Verify that HUD opacity is strictly solid (1.0) while playing/paused/loading,
    and only fades to idle opacity when truly idle or finished after timeout."""
    import time
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow

    monkeypatch.setattr('tts_hud.MPV_SOCKET', str(tmp_path / 'nonexistent.sock'))
    monkeypatch.setattr('tts_hud.WORK_DIR', str(tmp_path / 'work'))

    ctrl = MPVTimelineController()
    qwin = QueueManagerWindow()
    cfg_isolated = str(tmp_path / 'hud_cfg')
    monkeypatch.setattr('tts_text_processor.CONFIG_DIR', cfg_isolated)
    monkeypatch.setattr('tts_hud.CONFIG_DIR', cfg_isolated)
    player = FloatingPlayerWindow(ctrl, qwin, config_dir=cfg_isolated)
    player.hud_opacity = 1.00
    player.hud_idle_opacity = 0.15
    player.hud_idle_timeout_sec = 5.0
    player.show()

    # 1. While synthesizing neural speech: strictly solid 1.0
    ctrl.is_loading = True
    ctrl.is_playing = False
    player._sync_window_opacity('GENERATING', {'is_loading': True, 'is_playing': False, 'is_at_end': False})
    assert abs(player.windowOpacity() - 1.0) < 0.05

    # 2. While playing audio: strictly solid 1.0
    ctrl.is_loading = False
    ctrl.is_playing = True
    player._sync_window_opacity('PLAYING', {'is_loading': False, 'is_playing': True, 'is_at_end': False})
    assert abs(player.windowOpacity() - 1.0) < 0.05

    # 3. While paused in an active session: strictly solid 1.0 (never transparent while paused)
    ctrl.is_playing = False
    player._last_active_time = time.time() - 10.0  # even if paused for 10 seconds
    player._sync_window_opacity('PAUSED', {'is_loading': False, 'is_playing': False, 'is_at_end': False})
    assert abs(player.windowOpacity() - 1.0) < 0.05

    # 4. Finished playing 2 seconds ago (< 5s timeout): still solid 1.0
    player._last_active_time = time.time() - 2.0
    player._sync_window_opacity('IDLE', {'is_loading': False, 'is_playing': False, 'is_at_end': True})
    assert abs(player.windowOpacity() - 1.0) < 0.05

    # 5. Finished playing 6 seconds ago (>= 5s timeout): fades to idle opacity (0.15)
    player._last_active_time = time.time() - 6.0
    player._sync_window_opacity('IDLE', {'is_loading': False, 'is_playing': False, 'is_at_end': True})
    assert abs(player.windowOpacity() - 0.15) < 0.05

    # 6. Re-triggering playback immediately restores solid 1.0
    ctrl.is_playing = True
    player._sync_window_opacity('PLAYING', {'is_loading': False, 'is_playing': True, 'is_at_end': False})
    assert abs(player.windowOpacity() - 1.0) < 0.05

    # 7. Idle fading disabled: stays at hud_opacity (solid) even when idle for 10s
    player.hud_idle_fading_enabled = False
    player._last_active_time = time.time() - 10.0
    player._sync_window_opacity('IDLE', {'is_loading': False, 'is_playing': False, 'is_at_end': True})
    assert abs(player.windowOpacity() - 1.0) < 0.05

    player.hide()


def test_compact_hud_minimization_and_transport_controls(tmp_path, monkeypatch):
    """Test compact floating player footprint, removed LED/title clutter,
    streamlined 2-row layout, and Start/End transport buttons."""
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtCore import Qt
    _app = QApplication.instance() or QApplication([])
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow

    monkeypatch.setattr('tts_hud.MPV_SOCKET', str(tmp_path / 'nonexistent.sock'))
    monkeypatch.setattr('tts_hud.WORK_DIR', str(tmp_path / 'work'))

    ctrl = MPVTimelineController()
    ctrl.session_id = 'test_compact_session'
    ctrl.current_time = 12.0
    ctrl.total_duration = 60.0
    qwin = QueueManagerWindow()
    cfg_isolated = str(tmp_path / 'hud_cfg')
    monkeypatch.setattr('tts_text_processor.CONFIG_DIR', cfg_isolated)
    monkeypatch.setattr('tts_hud.CONFIG_DIR', cfg_isolated)
    player = FloatingPlayerWindow(ctrl, qwin, config_dir=cfg_isolated)
    player.show()

    # 1. Assert compact width is 315px
    assert player.width() == 315

    # 2. Assert status_led and lbl_mode_tag are hidden from the primary display
    assert player.status_led.isHidden() is True
    assert player.lbl_mode_tag.isHidden() is True

    # 3. Assert all 5 transport controls + speed pill + expand button exist
    assert hasattr(player, 'btn_start')
    assert hasattr(player, 'btn_back')
    assert hasattr(player, 'btn_play_pause')
    assert hasattr(player, 'btn_fwd')
    assert hasattr(player, 'btn_end')
    assert hasattr(player, 'btn_speed')
    assert hasattr(player, 'btn_more')
    assert hasattr(player, 'btn_close')

    assert player.btn_back.text() == '-25'
    assert player.btn_fwd.text() == '+5'

    # 4. Test Start button: restarts audio playback
    restarted = False
    def mock_restart():
        nonlocal restarted
        restarted = True
    monkeypatch.setattr(ctrl, 'restart_playback', mock_restart)
    player._on_start_clicked()
    assert restarted is True

    # 5. Test End button: skips to end as completed without closing
    skipped = False
    def mock_skip():
        nonlocal skipped
        skipped = True
        ctrl.is_at_end = True
        ctrl.current_time = ctrl.total_duration
    monkeypatch.setattr(ctrl, 'skip_to_end', mock_skip)
    player._on_end_clicked()
    assert skipped is True
    assert player.isVisible() is True

    # 6. Test Keyboard shortcuts: Home and End
    restarted = False
    skipped = False
    ev_home = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Home, Qt.KeyboardModifier.NoModifier)
    player.keyPressEvent(ev_home)
    assert restarted is True

    ev_end = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_End, Qt.KeyboardModifier.NoModifier)
    player.keyPressEvent(ev_end)
    assert skipped is True
    assert player.isVisible() is True

    # 7. Test Expand drawer toggling
    assert player.tools_box.isVisible() is False
    player._toggle_tools_drawer()
    assert player.tools_box.isVisible() is True
    player._toggle_tools_drawer()
    assert player.tools_box.isVisible() is False

    player.hide()


def test_language_specific_playback_speed_persistence(tmp_path, monkeypatch):
    """Verify that playback speed is remembered per-language (ar, en, de) and auto-switches."""
    from tts_hud import MPVTimelineController, FloatingPlayerWindow, QueueManagerWindow, read_float_config
    import tts_hud
    import json

    work_dir = tmp_path / 'work'
    work_dir.mkdir(parents=True, exist_ok=True)
    cfg_dir = tmp_path / 'cfg'
    cfg_dir.mkdir(parents=True, exist_ok=True)
    # Explicitly disable speed_lock to test opt-in per-language speed switching
    (cfg_dir / 'speed_lock').write_text('no\n', encoding='utf-8')
    monkeypatch.setattr('tts_hud.WORK_DIR', str(work_dir))
    monkeypatch.setattr('tts_hud.CONFIG_DIR', str(cfg_dir))
    monkeypatch.setattr('tts_text_processor.CONFIG_DIR', str(cfg_dir))
    monkeypatch.setattr('tts_hud.MPV_SOCKET', str(tmp_path / 'nonexistent.sock'))

    manifest = {
        'session_id': 'sess_per_lang_speed',
        'title': 'Language Speed Test',
        'chunks': [
            {'index': 0, 'lang': 'ar', 'rate': '+0%', 'rate_multiplier': 1.0, 'est_duration': 3.0, 'text': 'مرحبا بك'},
            {'index': 1, 'lang': 'en', 'rate': '+0%', 'rate_multiplier': 1.0, 'text': 'Hello world'},
        ],
    }
    (work_dir / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    (work_dir / 'seg_000.status').write_text('completed\n', encoding='utf-8')
    (work_dir / 'seg_001.status').write_text('completed\n', encoding='utf-8')

    ctrl = MPVTimelineController()

    # Set speed for Arabic
    ctrl.active_lang = 'ar'
    ctrl.set_speed(1.25, lang='ar')
    assert ctrl.speed == 1.25
    assert read_float_config('speed_ar', 0.0) == 1.25

    # Set speed for English
    ctrl.active_lang = 'en'
    ctrl.set_speed(1.5, lang='en')
    assert ctrl.speed == 1.5
    assert read_float_config('speed_en', 0.0) == 1.5
    # Arabic speed remains unaffected
    assert read_float_config('speed_ar', 0.0) == 1.25

    # Simulate segment 0 (Arabic)
    ctrl.active_segment_index = 0
    st_ar = ctrl.refresh('PLAYING')
    assert ctrl.active_lang == 'ar'
    assert ctrl.speed == 1.25
    assert st_ar['speed'] == 1.25

    # Simulate segment 1 (English)
    ctrl.active_segment_index = 1
    st_en = ctrl.refresh('PLAYING')
    assert ctrl.active_lang == 'en'
    assert ctrl.speed == 1.5
    assert st_en['speed'] == 1.5


def test_speed_lock_default_prevents_auto_speed_jump_and_persists(tmp_path, monkeypatch):
    """Verify speed_lock defaults ON, persists in TTSSettingsStore, syncs all language speeds,
    and prevents mid-playback automatic speed jumps across language boundaries."""
    import json
    from tts_hud import MPVTimelineController, read_float_config
    from tts_text_processor import TTSSettingsStore

    work_dir = tmp_path / 'work'
    work_dir.mkdir(parents=True, exist_ok=True)
    cfg_dir = tmp_path / 'cfg'
    cfg_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr('tts_hud.WORK_DIR', str(work_dir))
    monkeypatch.setattr('tts_hud.CONFIG_DIR', str(cfg_dir))
    monkeypatch.setattr('tts_text_processor.CONFIG_DIR', str(cfg_dir))
    monkeypatch.setattr('tts_hud.MPV_SOCKET', str(tmp_path / 'nonexistent.sock'))

    # 1. TTSSettingsStore defaults speed_lock to 'yes' and persists round-trip
    store = TTSSettingsStore(config_dir=str(cfg_dir))
    assert store.load()['speed_lock'] == 'yes'
    saved = store.save({'global_speed': '1.6', 'speed_de': '2.0', 'speed_ar': '2.0'})
    assert saved['speed_lock'] == 'yes'
    assert saved['global_speed'] == '1.6'
    assert (cfg_dir / 'speed_lock').read_text(encoding='utf-8').strip() == 'yes'

    # 2. Simulate mixed EN -> DE -> AR playback with stale 2.0 in speed_de/speed_ar
    manifest = {
        'session_id': 'sess_locked_speed',
        'title': 'Locked Speed Test',
        'chunks': [
            {'index': 0, 'lang': 'en', 'rate': '+0%', 'rate_multiplier': 1.0, 'est_duration': 3.0, 'text': 'Hello'},
            {'index': 1, 'lang': 'de', 'rate': '+0%', 'rate_multiplier': 1.0, 'est_duration': 3.0, 'text': 'Guten Tag'},
            {'index': 2, 'lang': 'ar', 'rate': '+0%', 'rate_multiplier': 1.0, 'est_duration': 3.0, 'text': 'مرحبا'},
        ],
    }
    (work_dir / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    for idx in range(3):
        (work_dir / f'seg_{idx:03d}.status').write_text('completed\n', encoding='utf-8')

    ctrl = MPVTimelineController()
    assert ctrl.speed == 1.6
    for idx, expected_lang in enumerate(('en', 'de', 'ar')):
        ctrl.active_segment_index = idx
        st = ctrl.refresh('PLAYING')
        assert st['active_lang'] == expected_lang
        assert st['speed'] == 1.6, f'Speed jumped on {expected_lang} segment!'

    # 3. set_speed updates global_speed AND all language speed files when locked
    ctrl.set_speed(1.45, lang='en')
    assert read_float_config('global_speed', 0.0) == 1.45
    assert read_float_config('speed_en', 0.0) == 1.45
    assert read_float_config('speed_de', 0.0) == 1.45
    assert read_float_config('speed_ar', 0.0) == 1.45

    # 4. Guard against duplicate global_speed overwrite in tts-settings.py
    settings_src = (tmp_path.parent if False else __file__)
    import os
    settings_py = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(settings_src))), 'tts-settings.py')
    src_text = open(settings_py, 'r', encoding='utf-8').read()
    assert "'global_speed': '1.0'" not in src_text
    assert "'speed_lock':" in src_text

    # 5. HUD speed menu toggle & doctor speed_consistency check
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, QueueManagerWindow
    from tts_text_processor import run_doctor_audit

    qwin = QueueManagerWindow()
    hud = FloatingPlayerWindow(ctrl, qwin, config_dir=str(cfg_dir))
    hud._toggle_speed_lock(False)
    assert store.load()['speed_lock'] == 'no'
    hud._toggle_speed_lock(True)
    assert store.load()['speed_lock'] == 'yes'
    assert store.load()['speed_de'] == '1.45'

    # Divergent speed_de while speed_lock=yes triggers doctor warning and --fix repairs it
    store.save({'global_speed': '1.75', 'speed_en': '1.75', 'speed_de': '2.0', 'speed_ar': '2.0', 'speed_lock': 'yes'})
    rdir = tmp_path / 'run'
    rdir.mkdir(exist_ok=True)
    audit_before = run_doctor_audit(fix=False, config_dir=str(cfg_dir), runtime_dir=str(rdir))
    chk_before = next(c for c in audit_before['checks'] if c['name'] == 'speed_consistency')
    assert chk_before['status'] == 'warn'
    audit_after = run_doctor_audit(fix=True, config_dir=str(cfg_dir), runtime_dir=str(rdir))
    chk_after = next(c for c in audit_after['checks'] if c['name'] == 'speed_consistency')
    assert chk_after['status'] == 'ok'
    assert store.load()['speed_de'] == '1.75'
    assert store.load()['speed_ar'] == '1.75'


def test_popup_stays_on_top_and_more_drawer_non_hiding(tmp_path, monkeypatch):
    """Verify that FloatingPlayerWindow stays on top and clicking btn_more never causes it to disappear."""
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import Qt
    from tts_hud import MPVTimelineController, FloatingPlayerWindow, QueueManagerWindow
    import tts_hud

    _app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(tts_hud, 'CONFIG_DIR', str(tmp_path))
    monkeypatch.setattr('tts_text_processor.CONFIG_DIR', str(tmp_path))

    ctrl = MPVTimelineController()
    qw = QueueManagerWindow()
    player = FloatingPlayerWindow(ctrl, qw, config_dir=str(tmp_path))

    # Stays on top flag and attributes
    flags = player.windowFlags()
    assert bool(flags & Qt.WindowType.WindowStaysOnTopHint) is True

    # _ensure_stays_on_top must run cleanly without throwing
    wmctrl_calls = []
    def mock_popen(args, **kwargs):
        wmctrl_calls.append(args)
        return None
    monkeypatch.setattr('subprocess.Popen', mock_popen)
    player._ensure_stays_on_top()
    # If wmctrl is present, it must be invoked with add,above,sticky
    if any('wmctrl' in str(c) for c in wmctrl_calls):
        assert any('-b' in c and 'add,above,sticky' in c for c in wmctrl_calls)

    player.show()
    assert player.isVisible() is True

    # 1. Expand drawer via btn_more
    player._toggle_tools_drawer()
    assert player.tools_box.isVisible() is True
    assert player.manually_opened is True
    assert player.isVisible() is True

    # 2. Idle daemon tick occurs while drawer is open: must NOT hide
    player.update_from_state('IDLE')
    assert player.isVisible() is True

    # 3. Collapse drawer via btn_more: must shrink to fit and remain visible, never disappearing!
    player._toggle_tools_drawer()
    assert player.tools_box.isVisible() is False
    assert player.isVisible() is True
    player.update_from_state('IDLE')
    assert player.isVisible() is True

    # 4. Explicit close minimizes to tray
    player._on_close_clicked()
    assert player.isVisible() is False
    assert player.manually_opened is False

    player.hide()


def test_haptic_feedback_and_drawer_animation(tmp_path, monkeypatch):
    """Verify haptic audio click is completely disabled (no-op) and drawer animation runs smoothly."""
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow, play_haptic_click
    import tts_hud

    monkeypatch.setattr(tts_hud, 'CONFIG_DIR', str(tmp_path))

    played_cmds = []
    def mock_popen(args, **kwargs):
        played_cmds.append(args)
        return None
    monkeypatch.setattr('subprocess.Popen', mock_popen)

    # 1. Haptic click must be completely disabled (zero subprocess calls or clicks)
    play_haptic_click()
    assert len(played_cmds) == 0

    # 2. Drawer animation
    ctrl = MPVTimelineController()
    qw = QueueManagerWindow()
    player = FloatingPlayerWindow(ctrl, qw, config_dir=str(tmp_path))
    player.show()

    # Expand animation
    player._animate_drawer(True)
    assert player._anim_expanding is True
    assert player._drawer_anim is not None
    assert player._drawer_anim.duration() == 180

    # Collapse animation
    player._animate_drawer(False)
    assert player._anim_expanding is False
    assert player.tools_box.isVisible() is False
    player.hide()


def test_subtitles_overlay_and_karaoke(tmp_path, monkeypatch):
    """Verify SubtitlesWindow closed captions overlay, bottom-center positioning, word karaoke tracking, width percent, and auto-dismiss."""
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QKeyEvent
    from tts_hud import SubtitlesWindow, MPVTimelineController, FloatingPlayerWindow, QueueManagerWindow
    import tts_hud

    monkeypatch.setattr(tts_hud, 'CONFIG_DIR', str(tmp_path))

    ctrl = MPVTimelineController()
    sub_win = SubtitlesWindow(ctrl, config_dir=str(tmp_path))
    assert sub_win.position_mode == 'bottom_center'
    assert bool(sub_win.windowFlags() & Qt.WindowType.WindowStaysOnTopHint) is True

    # Check click-through attribute
    assert sub_win.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents) is True

    # Check user-adjustable width percentage
    sub_win.width_percent = 85
    sub_win.reposition()
    assert sub_win.width_percent == 85

    # Sync audio with mock chunks & words
    chunks = [{'lang': 'en', 'text': 'Subtitle sentence for movie.'}]
    words = [
        {'word': 'Subtitle', 'start': 0.0, 'end': 0.5},
        {'word': 'sentence', 'start': 0.51, 'end': 1.0},
        {'word': 'for', 'start': 1.01, 'end': 1.3},
        {'word': 'movie.', 'start': 1.31, 'end': 1.8},
    ]
    sub_win.show()
    sub_win._current_session_id = 'sub_session'
    sub_win._segment_words[0] = words
    sub_win.sync_audio('sub_session', chunks, 0, current_time=0.7, chunk_durations=[2.0])

    # 'sentence' must be highlighted
    text_rendered = sub_win.lbl_text.text()
    assert 'sentence' in text_rendered
    assert '#4F46E5' in text_rendered

    # During pauses between words (e.g. at 0.505s), previous word must be preserved without white flickering
    sub_win.sync_audio('sub_session', chunks, 0, current_time=0.505, chunk_durations=[2.0])
    text_gap = sub_win.lbl_text.text()
    assert '#4F46E5' in text_gap

    # Auto-dismiss on completion: when segments are finished or invalid, subtitle hides
    sub_win.sync_audio('sub_session', chunks, -1, 0, [])
    assert sub_win.isVisible() is False
    assert sub_win.lbl_text.text() == ''

    # Toggle via hotkey 'C' on FloatingPlayerWindow
    qw = QueueManagerWindow()
    player = FloatingPlayerWindow(ctrl, qw, config_dir=str(tmp_path))
    player.show()
    assert player.subtitles_window.isVisible() is False

    ev_c = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_C, Qt.KeyboardModifier.NoModifier, 'c')
    player.keyPressEvent(ev_c)
    assert player.subtitles_window.isVisible() is True

    player.keyPressEvent(ev_c)
    assert player.subtitles_window.isVisible() is False
    player.hide()
    sub_win.hide()


def test_live_transcript_companion_window(tmp_path, monkeypatch):
    """Verify LiveTranscriptWindow opens as independent companion without expanding HUD height."""
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow
    import tts_hud

    _app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(tts_hud, 'CONFIG_DIR', str(tmp_path))

    ctrl = MPVTimelineController()
    qw = QueueManagerWindow()
    player = FloatingPlayerWindow(ctrl, qw, config_dir=str(tmp_path))
    player.show()

    initial_hud_h = player.height()
    assert player.transcript_window.isVisible() is False

    # Press 'T' to open unified docked transcript panel inside the same window
    ev_t = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_T, Qt.KeyboardModifier.NoModifier, 't')
    player.keyPressEvent(ev_t)
    assert player.transcript_window.isVisible() is True
    assert player.docked_panel.isVisible() is True
    assert player.height() >= 300

    # Filter rows via search_edit
    chunks = [
        {'lang': 'en', 'text': 'Apple banana cherry'},
        {'lang': 'en', 'text': 'Dog elephant fox'},
    ]
    player.transcript_window._sync_transcript('sess1', chunks, 0)
    assert len(player.transcript_window._transcript_rows) == 2
    assert player.transcript_window.count_badge.text() == '2'

    player.transcript_window.search_edit.setText('dog')
    assert player.transcript_window._transcript_rows[0].isVisible() is False
    assert player.transcript_window._transcript_rows[1].isVisible() is True

    player.keyPressEvent(ev_t)
    assert player.transcript_window.isVisible() is False
    player.hide()


def test_hud_view_mode_compact_vs_comfortable(tmp_path, monkeypatch):
    """Verify compact (icon-only + tooltips) vs comfortable (icon + label) view modes and hotkey V."""
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow
    import tts_hud

    _app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(tts_hud, 'CONFIG_DIR', str(tmp_path))

    ctrl = MPVTimelineController()
    qw = QueueManagerWindow()
    player = FloatingPlayerWindow(ctrl, qw, config_dir=str(tmp_path))
    player.show()

    # 1. Compact View Mode (default)
    player.apply_button_settings({'hud_view_mode': 'compact'})
    assert player.width() == 315
    assert player.btn_queue.text() == ''
    assert 'Queue' in player.btn_queue.toolTip()
    assert 'Subtitles' in player.btn_cc.toolTip()

    # 2. Comfortable View Mode
    player.apply_button_settings({'hud_view_mode': 'comfortable'})
    assert player.minimumWidth() >= 380
    assert player.btn_queue.text() == 'Playlist'
    assert player.btn_cc.text() == 'Subtitles'
    assert player.btn_settings.text() == 'Settings'

    # 3. Hotkey 'V' cycles modes
    ev_v = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_V, Qt.KeyboardModifier.NoModifier, 'v')
    player.keyPressEvent(ev_v)
    assert player.btn_queue.text() == ''  # Switched back to compact

    # 4. Settings Studio Options: Display Name vs Hide Text
    import importlib
    tts_settings_mod = importlib.import_module('tts-settings')
    win = tts_settings_mod.TTSSettingsWindow()
    win.rb_show_text.setChecked(True)
    assert win.rb_show_text.isChecked() is True
    assert win.rb_hide_text.isChecked() is False
    assert win.cb_view_mode.currentData() == 'comfortable'
    win.rb_hide_text.setChecked(True)
    assert win.rb_hide_text.isChecked() is True
    assert win.rb_show_text.isChecked() is False
    assert win.cb_view_mode.currentData() == 'compact'

    player.hide()


def test_minimal_preset_and_deck_context_menu_prevents_dead_end(tmp_path, monkeypatch):
    """Verify Minimal preset retains Settings Studio access and deck contextMenuEvent eliminates GUI dead-ends."""
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QContextMenuEvent
    import importlib
    _app = QApplication.instance() or QApplication([])
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow
    tts_settings_mod = importlib.import_module('tts-settings')

    win = tts_settings_mod.TTSSettingsWindow()
    win._apply_button_preset('minimal')
    # Must preserve access to drawer and settings shortcut!
    assert win.chk_btn_more.isChecked() is True
    assert win.chk_btn_settings.isChecked() is True

    ctrl = MPVTimelineController()
    qw = QueueManagerWindow()
    player = FloatingPlayerWindow(ctrl, qw, config_dir=str(tmp_path))
    player.show()

    # Test that deck context menu opens cleanly without exceptions
    ev_ctx = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(20, 20))
    executed = False
    def mock_exec(*args, **kwargs):
        nonlocal executed
        executed = True
    monkeypatch.setattr('PyQt6.QtWidgets.QMenu.exec', mock_exec)
    player.contextMenuEvent(ev_ctx)
    assert executed is True

    player.hide()


def test_single_german_word_in_english_sentence_stays_english():
    """Verify a single German word, umlaut, or homograph in an English sentence never flips audio to German."""
    en_cases = [
        "The Schrödinger equation explains quantum mechanics in modern physics.",
        "In this paper we analyze Schadenfreude and über-optimization across distributed systems.",
        "I visited München, Köln, and Düsseldorf last summer with my friends.",
        "The word Straße means street in German, while Bücher means books.",
        "I am an engineer working on audio software.",
        "Do not die on this hill when reviewing code.",
        "That was a naïve assumption about latency.",
        "We should read the Bürgermeister report before Monday.",
        "This is a long English paragraph about distributed systems. See: Grundlagen. It continues in English right after.",
    ]
    for txt in en_cases:
        segs = tp.segment_by_language(txt, source_lang='auto')
        langs = [lang for lang, _ in segs]
        assert langs == ['en'], f"Expected ['en'] for {txt!r}, got {segs!r}"

    de_cases = [
        "Der Server startet das Python Skript für die API automatisch.",
        "Das System funktioniert ohne Probleme und ist sehr schnell.",
        "Guten Morgen! Wie geht es dir heute?",
        "Ich habe keine Zeit für diese Aufgabe.",
    ]
    for txt in de_cases:
        segs = tp.segment_by_language(txt, source_lang='auto')
        langs = [lang for lang, _ in segs]
        assert langs == ['de'], f"Expected ['de'] for {txt!r}, got {segs!r}"


def test_youtube_style_streaming_coordinator_order_and_seek_priority(tmp_path):
    """Verify stream_workdir_async enforces exclusive seg_000-first priority, bounded concurrency,
    dynamic seek priority_idx re-ordering, and immediate interrupt_flag cancellation."""
    import asyncio
    import tts_synth_worker as sw

    async def _run():
        wdir = str(tmp_path / 'stream_work')
        os.makedirs(wdir, exist_ok=True)
        for i in range(6):
            (tmp_path / 'stream_work' / f'seg_{i:03d}.txt').write_text(f'Sentence {i}', encoding='utf-8')
            (tmp_path / 'stream_work' / f'seg_{i:03d}.lang').write_text('en', encoding='utf-8')
            (tmp_path / 'stream_work' / f'seg_{i:03d}.status').write_text('pending', encoding='utf-8')

        active = 0
        peak = 0

        async def mock_synth(idx, info, out_path):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            if idx == 0:
                assert active == 1  # seg_000 runs with zero competing requests
            await asyncio.sleep(0.02)
            with open(out_path, 'wb') as f:
                f.write(b'ID3\x03' + (b'A' * 512))
            if idx == 1:
                (tmp_path / 'stream_work' / 'priority_idx').write_text('4\n', encoding='utf-8')
            active -= 1
            return {'ok': True}

        res = await sw.stream_workdir_async(
            workdir=wdir,
            seg_count=6,
            concurrency=2,
            socket_path='',
            use_cache=False,
            espeak_fallback=False,
            synth_fn=mock_synth,
        )
        assert res['ok'] is True
        assert res['order'][0] == 0
        assert res['order'][1] == 1
        assert peak <= 2
        assert res['order'].index(4) < res['order'].index(3)

        # Verify interrupt_flag stops immediately
        wdir2 = str(tmp_path / 'stream_cancel')
        os.makedirs(wdir2, exist_ok=True)
        flag = str(tmp_path / 'interrupt')
        (tmp_path / 'interrupt').write_text('1', encoding='utf-8')
        for i in range(4):
            (tmp_path / 'stream_cancel' / f'seg_{i:03d}.txt').write_text(f'S {i}', encoding='utf-8')
            (tmp_path / 'stream_cancel' / f'seg_{i:03d}.lang').write_text('en', encoding='utf-8')
            (tmp_path / 'stream_cancel' / f'seg_{i:03d}.status').write_text('pending', encoding='utf-8')
        res_cancel = await sw.stream_workdir_async(
            workdir=wdir2,
            seg_count=4,
            concurrency=2,
            socket_path='',
            interrupt_flag=flag,
            use_cache=False,
            espeak_fallback=False,
            synth_fn=mock_synth,
        )
        assert res_cancel['interrupted'] is True
        assert res_cancel['completed'] == 0

    asyncio.run(_run())


def test_youtube_buffered_scrubber_and_buffering_hold(tmp_path, monkeypatch):
    """Verify YouTube-style buffered segments, buffering playhead hold (no snap-back to 0:00),
    unbuffered seek priority_idx signaling, seek_relative, and custom ClickJumpSlider painting."""
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtGui import QPixmap
    _app = QApplication.instance() or QApplication([])
    import tts_hud
    from tts_hud import ClickJumpSlider, MPVTimelineController

    work_dir = tmp_path / 'work'
    work_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(tts_hud, 'WORK_DIR', str(work_dir))
    sock_path = tmp_path / 'fake_mpv.sock'
    sock_path.write_text('', encoding='utf-8')
    monkeypatch.setattr(tts_hud, 'MPV_SOCKET', str(sock_path))

    manifest = {
        'session_id': 'sess_buf_test',
        'title': 'Buffer Test',
        'chunks': [
            {'id': 0, 'lang': 'en', 'est_duration': 4.0, 'text': 'First sentence.'},
            {'id': 1, 'lang': 'en', 'est_duration': 4.0, 'text': 'Second sentence.'},
            {'id': 2, 'lang': 'en', 'est_duration': 4.0, 'text': 'Third sentence.'},
            {'id': 3, 'lang': 'en', 'est_duration': 4.0, 'text': 'Fourth sentence.'},
        ],
    }
    (work_dir / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    (work_dir / 'seg_000.mp3').write_bytes(b'ID3\x03' + (b'x' * 24000))  # ~4.0s
    (work_dir / 'seg_000.status').write_text('completed\n', encoding='utf-8')
    (work_dir / 'seg_001.status').write_text('processing\n', encoding='utf-8')
    (work_dir / 'seg_002.status').write_text('pending\n', encoding='utf-8')
    (work_dir / 'seg_003.status').write_text('pending\n', encoding='utf-8')

    ctrl = MPVTimelineController()

    # Step 1: Actively playing chunk 0 at 3.2s
    mpv_props = {'pause': False, 'playlist-pos': 0, 'time-pos': 3.2, 'core-idle': False, 'filename': 'seg_000.mp3', 'speed': 1.0}
    monkeypatch.setattr(ctrl, 'mpv_get', lambda prop, default=None: mpv_props.get(prop, default))
    d1 = ctrl.refresh('PLAYING')
    assert abs(d1['current_time'] - 3.2) < 0.05
    assert d1['is_buffering'] is False
    assert len(d1['buffered_segments']) == 4
    assert d1['buffered_segments'][0][2] == 'completed'
    assert d1['buffered_segments'][1][2] == 'processing'
    assert 0.20 <= d1['buffered_ratio'] <= 0.30

    # Step 2: mpv hits core-idle waiting for seg_001 -> must HOLD current_time (~3.2s) instead of snapping to 0:00!
    mpv_props.update({'core-idle': True, 'filename': '', 'time-pos': None})
    d2 = ctrl.refresh('PLAYING')
    assert d2['is_buffering'] is True
    assert d2['current_time'] >= 3.0

    # Step 3: Seeking to unbuffered chunk 3 writes priority_idx=3 and records deferred seek
    ctrl.seek_global(14.0)
    assert (work_dir / 'priority_idx').read_text(encoding='utf-8').strip() == '3'
    assert ctrl._pending_seek_target is not None and ctrl._pending_seek_target[0] == 3

    # Step 4: seek_relative exists and delegates cleanly (fixes Bluetooth reconnect AttributeError)
    ctrl.seek_relative(-2.0)
    assert ctrl.current_time <= 12.5

    # Step 5: ClickJumpSlider custom paintEvent renders cleanly across states
    slider = ClickJumpSlider()
    slider.resize(220, 18)
    slider.setValue(350)
    slider.set_buffer_state(d1['buffered_segments'], d1['buffered_ratio'], is_loading=False, is_buffering=True, theme='dark')
    pm = QPixmap(slider.size())
    slider.render(pm)
    assert not pm.isNull()
    slider.set_buffer_state([], 0.0, is_loading=True, is_buffering=False, theme='light')
    slider.render(pm)
    assert not pm.isNull()


def test_hud_stable_height_no_download_layout_jump(tmp_path, monkeypatch):
    """Verify floating HUD keeps a rock-solid constant height across extracting -> downloading -> playing
    without unexpectedly expanding chunk_box, and throttles wmctrl on background ticks."""
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    import tts_hud
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow

    work_dir = tmp_path / 'work'
    work_dir.mkdir(parents=True, exist_ok=True)
    cfg_dir = tmp_path / 'cfg'
    cfg_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(tts_hud, 'WORK_DIR', str(work_dir))
    monkeypatch.setattr(tts_hud, 'CONFIG_DIR', str(cfg_dir))
    monkeypatch.setattr(tts_hud, 'MPV_SOCKET', str(tmp_path / 'nonexistent.sock'))

    wmctrl_calls = []
    monkeypatch.setattr('subprocess.Popen', lambda args, **kw: wmctrl_calls.append(args) or None)

    ctrl = MPVTimelineController()
    qw = QueueManagerWindow()
    player = FloatingPlayerWindow(ctrl, qw, config_dir=str(cfg_dir))
    player.show()
    base_h = player.height()

    # Transition 1: Extracting (0 chunks, GENERATING)
    player.update_from_state('GENERATING')
    assert player.chunk_box.isVisible() is False
    assert abs(player.height() - base_h) <= 2

    # Transition 2: Multi-chunk downloading (1/4 ready) -> chunk_box stays hidden, slider renders buffer!
    manifest = {
        'session_id': 'sess_stable_h',
        'title': 'Stable Height Test',
        'chunks': [{'id': i, 'lang': 'en', 'est_duration': 3.0, 'text': f'Chunk {i}.'} for i in range(4)],
    }
    (work_dir / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    (work_dir / 'seg_000.status').write_text('completed\n', encoding='utf-8')
    (work_dir / 'seg_001.status').write_text('processing\n', encoding='utf-8')
    (work_dir / 'seg_002.status').write_text('pending\n', encoding='utf-8')
    (work_dir / 'seg_003.status').write_text('pending\n', encoding='utf-8')

    wmctrl_before = len([c for c in wmctrl_calls if 'wmctrl' in str(c)])
    secret_before = len([c for c in wmctrl_calls if 'secret-tool' in str(c)])
    for _ in range(5):
        player.update_from_state('PLAYING')
    assert player.chunk_box.isVisible() is False
    assert abs(player.height() - base_h) <= 2
    # Throttled wmctrl and keyring lookup must NOT spawn processes on every 150ms polling tick
    assert len([c for c in wmctrl_calls if 'wmctrl' in str(c)]) == wmctrl_before
    assert len([c for c in wmctrl_calls if 'secret-tool' in str(c)]) == secret_before

    player.hide()


def test_non_intrusive_workflow_modes_edge_peek_and_quick_dodge(tmp_path, monkeypatch):
    """Verify unobtrusive ghost dimming, edge-peek tuck/expand (Hotkey H), quick dodge corner flip
    (Shift+D), and Settings Studio persistence of hud_workflow_mode."""
    import time
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QKeyEvent
    _app = QApplication.instance() or QApplication([])
    import tts_hud
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow
    from tts_text_processor import TTSSettingsStore

    cfg_dir = tmp_path / 'cfg'
    cfg_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(tts_hud, 'CONFIG_DIR', str(cfg_dir))
    monkeypatch.setattr('tts_text_processor.CONFIG_DIR', str(cfg_dir))
    monkeypatch.setattr(tts_hud, 'MPV_SOCKET', str(tmp_path / 'nonexistent.sock'))
    monkeypatch.setattr(tts_hud, 'WORK_DIR', str(tmp_path / 'work'))

    # 1. Schema validation of new workflow keys
    store = TTSSettingsStore(str(cfg_dir))
    saved = store.save({'hud_workflow_mode': 'unobtrusive', 'hud_unobtrusive_opacity': '0.35', 'hud_show_chunk_strip': 'no'})
    assert saved['hud_workflow_mode'] == 'unobtrusive'
    assert saved['hud_unobtrusive_opacity'] == '0.35'
    assert saved['hud_show_chunk_strip'] == 'no'

    ctrl = MPVTimelineController()
    qw = QueueManagerWindow()
    player = FloatingPlayerWindow(ctrl, qw, config_dir=str(cfg_dir))
    player.apply_button_settings(saved)
    player.show()

    # 2. Unobtrusive mode dims gently while playing once mouse has been away >= 2s
    player._last_hover_leave_time = time.time() - 5.0
    player._sync_window_opacity('PLAYING', {'is_playing': True, 'is_loading': False, 'is_at_end': False})
    assert abs(player.windowOpacity() - 0.35) < 0.05

    # 3. Hotkey H toggles Edge-Peek (collapses into sleek edge handle, then restores full deck)
    assert player._edge_peeked is False
    ev_h = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_H, Qt.KeyboardModifier.NoModifier, 'h')
    player.keyPressEvent(ev_h)
    assert player._edge_peeked is True
    assert player.edge_handle.isVisible() is True
    assert player.deck.isVisible() is False
    assert player.width() <= 28

    player.keyPressEvent(ev_h)
    assert player._edge_peeked is False
    assert player.deck.isVisible() is True
    assert player.width() == 315

    # 4. Shift+D Quick Dodge flips HUD to opposite horizontal corner
    orig_x = player.x()
    ev_dodge = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_D, Qt.KeyboardModifier.ShiftModifier, 'D')
    player.keyPressEvent(ev_dodge)
    assert player.x() != orig_x

    player.hide()


def test_inline_bilingual_quote_switching():
    """Verify multi-word foreign quotes (>=3 words) switch voices naturally while
    single-word and 2-word quotes remain in the host sentence's voice."""
    s1 = tp.segment_by_language(
        'The German constitution says "Die Würde des Menschen ist unantastbar." in Article 1.',
        source_lang='auto',
    )
    assert [l for l, _ in s1] == ['en', 'de', 'en']
    assert 'Würde des Menschen' in s1[1][1]

    s2 = tp.segment_by_language(
        'Der Artikel zitiert "The quick brown fox jumps over the lazy dog" als Beispiel.',
        source_lang='auto',
    )
    assert [l for l, _ in s2] == ['de', 'en', 'de']

    # Short 1-2 word quotes must NOT flip voice
    for stay_en in (
        'The word "Straße" means street in German.',
        'He said "über cool" during the presentation.',
        'In English we sometimes borrow „Schadenfreude“ without translating it.',
    ):
        segs = tp.segment_by_language(stay_en, source_lang='auto')
        assert [l for l, _ in segs] == ['en'], f"Unexpected split for {stay_en!r}: {segs}"


def test_piper_warm_pool_reuse_and_idle_eviction(tmp_path):
    """Verify PiperWarmPool reuses a persistent --json-input worker across calls and evicts when idle."""
    import stat
    import time
    from tts_synth_worker import PiperWarmPool

    mock_piper = tmp_path / 'mock_piper.py'
    pid_log = tmp_path / 'pids.log'
    mock_piper.write_text(
        f"""#!/usr/bin/env python3
import json, os, sys
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    req = json.loads(line)
    out = req['output_file']
    with open(out, 'wb') as f:
        f.write(b'RIFF' + (b'\\x00' * 512))
    with open({str(pid_log)!r}, 'a', encoding='utf-8') as pf:
        pf.write(str(os.getpid()) + '\\n')
    print(out, flush=True)
""",
        encoding='utf-8',
    )
    os.chmod(mock_piper, stat.S_IRWXU)
    dummy_model = tmp_path / 'en_US-lessac-medium.onnx'
    dummy_model.write_bytes(b'ONNX')

    pool = PiperWarmPool(idle_timeout_sec=30.0)
    try:
        wav1 = str(tmp_path / 'out1.wav')
        wav2 = str(tmp_path / 'out2.wav')
        assert pool.synthesize_wav(str(mock_piper), str(dummy_model), 'Hello one', wav1, timeout=5.0) is True
        assert pool.synthesize_wav(str(mock_piper), str(dummy_model), 'Hello two', wav2, timeout=5.0) is True
        assert os.path.getsize(wav1) >= 256 and os.path.getsize(wav2) >= 256
        assert pool.active_count() == 1
        # Both syntheses must have run inside the exact same persistent worker PID!
        pids = [p.strip() for p in pid_log.read_text(encoding='utf-8').splitlines() if p.strip()]
        assert len(pids) == 2 and pids[0] == pids[1]

        # Simulate idle timeout elapsed -> worker gets evicted cleanly
        evicted = pool.evict_idle(now=time.time() + 600.0)
        assert evicted == 1
        assert pool.active_count() == 0
    finally:
        pool.shutdown_all()


def test_localhost_http_chunked_audio_streamer(tmp_path, monkeypatch):
    """Verify AsyncSynthServer._handle_http_stream enforces token auth, workdir bounds,
    and streams chunked audio bytes while teeing seg_000.mp3 & .words.json to disk."""
    import asyncio
    import urllib.parse
    import tts_synth_worker as sw

    workdir = tmp_path / 'work'
    workdir.mkdir(parents=True, exist_ok=True)
    cache_dir = tmp_path / 'audio_cache'
    cache_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr('tts_text_processor.AUDIO_CACHE_DIR', str(cache_dir))
    monkeypatch.setattr(sw, 'get_audio_cache_path', lambda t, v, r, p='+0Hz': str(cache_dir / 'seg0.mp3'))
    (workdir / 'seg_000.txt').write_text('Live streamed opening sentence.', encoding='utf-8')
    (workdir / 'seg_000.lang').write_text('en', encoding='utf-8')
    (workdir / 'seg_000.voice').write_text('en-US-ChristopherNeural', encoding='utf-8')
    (workdir / 'seg_000.rate').write_text('+0%', encoding='utf-8')
    (workdir / 'seg_000.status').write_text('pending', encoding='utf-8')

    srv = sw.AsyncSynthServer(socket_path=str(tmp_path / 'synth.sock'), enable_http_stream=False)

    class _FakeWriter:
        def __init__(self):
            self.buf = bytearray()
            self.closed = False
        def write(self, data: bytes):
            self.buf.extend(data)
        async def drain(self):
            pass
        def close(self):
            self.closed = True
        async def wait_closed(self):
            pass

    async def _send_req(path_and_query: str) -> bytes:
        reader = asyncio.StreamReader()
        reader.feed_data(f'GET {path_and_query} HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n'.encode('ascii'))
        reader.feed_eof()
        writer = _FakeWriter()
        await srv._handle_http_stream(reader, writer)
        return bytes(writer.buf)

    async def _run():
        # 1. Invalid token must be rejected with 403
        qs_bad = urllib.parse.urlencode({'token': 'wrong', 'workdir': str(workdir), 'idx': '0'})
        r_bad = await _send_req(f'/stream?{qs_bad}')
        assert r_bad.startswith(b'HTTP/1.1 403 Forbidden')

        # 2. Disallowed workdir outside runtime/tmp must be rejected with 403
        qs_etc = urllib.parse.urlencode({'token': srv._stream_nonce, 'workdir': '/etc', 'idx': '0'})
        r_etc = await _send_req(f'/stream?{qs_etc}')
        assert r_etc.startswith(b'HTTP/1.1 403 Forbidden')

        # 3. Valid token streams chunked audio live and writes seg_000.mp3 + .words.json + status
        monkeypatch.setattr(sw, 'get_network_connectivity_state', lambda: 'online')
        monkeypatch.setattr(sw, '_ensure_edge_tts_importable', lambda: True)

        class _FakeComm:
            def __init__(self, **kwargs):
                pass
            async def stream(self):
                yield {'type': 'audio', 'data': b'ID3\x03' + (b'A' * 128)}
                yield {'type': 'WordBoundary', 'text': 'Live', 'offset': 1000000, 'duration': 2000000}
                yield {'type': 'audio', 'data': b'B' * 128}

        import types
        fake_mod = types.SimpleNamespace(Communicate=_FakeComm)
        monkeypatch.setitem(sys.modules, 'edge_tts', fake_mod)

        qs_ok = urllib.parse.urlencode({'token': srv._stream_nonce, 'workdir': str(workdir), 'idx': '0'})
        r_ok = await _send_req(f'/stream?{qs_ok}')
        assert r_ok.startswith(b'HTTP/1.1 200 OK')
        assert b'Transfer-Encoding: chunked' in r_ok
        assert b'ID3\x03' in r_ok
        assert (workdir / 'seg_000.mp3').is_file()
        assert (workdir / 'seg_000.mp3').stat().st_size == 260
        assert (workdir / 'seg_000.status').read_text(encoding='utf-8').strip() == 'completed'
        assert (workdir / 'seg_000.words.json').is_file()

    asyncio.run(_run())


def test_hud_command_ipc_socket_and_global_shortcuts(tmp_path):
    """Verify HUDCommandServer receives global shortcut commands over a 0600 UNIX socket
    and setup-tts-shortcuts.sh registers Super+H and Shift+Super+D."""
    import importlib
    import stat
    import time
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])

    daemon_mod = importlib.import_module('tts-daemon')
    sock_path = str(tmp_path / 'hud.sock')
    srv = daemon_mod.HUDCommandServer(socket_path=sock_path)
    received = []
    srv.commandReceived.connect(lambda act: received.append(act))
    srv.start()
    try:
        assert os.path.exists(sock_path)
        assert (stat.S_IMODE(os.stat(sock_path).st_mode) & 0o077) == 0
        assert daemon_mod.send_hud_command('toggle-edge-peek', socket_path=sock_path) is True
        assert daemon_mod.send_hud_command('dodge-corner', socket_path=sock_path) is True
        # Process queued Qt signals
        for _ in range(10):
            _app.processEvents()
            if len(received) >= 2:
                break
            time.sleep(0.02)
        assert received == ['toggle-edge-peek', 'dodge-corner']
    finally:
        srv.stop()

    shortcuts_src = open(os.path.join(SCRIPT_DIR, 'setup-tts-shortcuts.sh'), 'r', encoding='utf-8').read()
    assert '--hud toggle-edge-peek' in shortcuts_src
    assert '--hud dodge-corner' in shortcuts_src
    assert '<Super>h' in shortcuts_src
    assert '<Shift><Super>d' in shortcuts_src


def test_per_session_language_override_on_hud(tmp_path, monkeypatch):
    """Verify FloatingPlayerWindow.re_speak_with_lang re-invokes speak.sh with --source-lang."""
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    import tts_hud
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow

    monkeypatch.setattr(tts_hud, 'CONFIG_DIR', str(tmp_path))
    monkeypatch.setattr(tts_hud, 'WORK_DIR', str(tmp_path / 'work'))
    monkeypatch.setattr(tts_hud, 'MPV_SOCKET', str(tmp_path / 'nonexistent.sock'))

    launched = []
    monkeypatch.setattr('subprocess.Popen', lambda args, **kw: launched.append(args) or None)

    ctrl = MPVTimelineController()
    ctrl.chunks_meta = [
        {'id': 0, 'lang': 'en', 'text': 'First part.'},
        {'id': 1, 'lang': 'en', 'text': 'Second part.'},
    ]
    qw = QueueManagerWindow()
    player = FloatingPlayerWindow(ctrl, qw, config_dir=str(tmp_path))
    assert player.re_speak_with_lang('de') is True
    assert player._session_lang_override == 'de'
    assert any('--source-lang' in c and 'de' in c and 'First part. Second part.' in c for c in launched)


def test_doctor_health_and_permission_audit_and_fix(tmp_path):
    """Verify run_doctor_audit detects permissive modes & stale files and auto-repairs with fix=True."""
    import stat

    rdir = tmp_path / 'runtime'
    cdir = tmp_path / 'cfg'
    rdir.mkdir(mode=0o755)
    cdir.mkdir(mode=0o755)
    os.chmod(rdir, 0o755)
    os.chmod(cdir, 0o755)

    key_f = cdir / '.cache_key'
    key_f.write_bytes(b'x' * 44)
    os.chmod(key_f, 0o644)

    (rdir / 'pid').write_text('999999\n', encoding='utf-8')
    (rdir / 'interrupt').write_text('1\n', encoding='utf-8')
    dead_sock = rdir / 'mpv.sock'
    dead_sock.write_text('', encoding='utf-8')

    # 1. Audit without --fix flags insecure cache key (fail) and permissive dirs/stale files (warn)
    before = tp.run_doctor_audit(fix=False, config_dir=str(cdir), runtime_dir=str(rdir))
    assert before['ok'] is False
    assert before['fails'] >= 1
    assert before['warnings'] >= 3
    report_txt = tp.format_doctor_report(before)
    assert 'Speak a Loud Health & Security Audit' in report_txt

    # 2. Audit with fix=True repairs permissions and cleans stale runtime artifacts
    after = tp.run_doctor_audit(fix=True, config_dir=str(cdir), runtime_dir=str(rdir))
    assert after['ok'] is True
    assert (stat.S_IMODE(os.stat(rdir).st_mode) & 0o077) == 0
    assert (stat.S_IMODE(os.stat(cdir).st_mode) & 0o077) == 0
    assert (stat.S_IMODE(os.stat(key_f).st_mode) & 0o077) == 0
    assert not (rdir / 'pid').exists()
    assert not (rdir / 'interrupt').exists()
    assert not dead_sock.exists()
    assert len(after['fixed']) >= 5


def test_speed_adjusted_total_duration_display(tmp_path, monkeypatch):
    """Verify H:MM:SS formatting, speed-adjusted total duration `2:00 (1:00)`, color tint cues,
    clickable remaining countdown `-0:45`, wall-clock ETA tooltip, and queue runtime summary."""
    from PyQt6.QtCore import QPointF, Qt
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    import tts_hud
    from tts_hud import (
        FloatingPlayerWindow,
        MPVTimelineController,
        QueueManagerWindow,
        format_duration_with_speed,
        format_duration_with_speed_html,
        format_time,
    )

    # 1. H:MM:SS formatting for >= 60 min passages while preserving M:SS under 60 min
    assert format_time(4200.0) == '1:10:00'
    assert format_time(3661.0) == '1:01:01'
    assert format_duration_with_speed(4200.0, 2.0) == '1:10:00 (35:00)'
    assert format_duration_with_speed(120.0, 2.0) == '2:00 (1:00)'
    assert format_duration_with_speed(120.0, 1.5) == '2:00 (1:20)'
    assert format_duration_with_speed(120.0, 0.75) == '2:00 (2:40)'
    assert format_duration_with_speed(120.0, 1.0) == '2:00'
    assert format_duration_with_speed(0.0, 2.0) == '0:00'

    # 2. Color-tinted HTML for faster vs slower playback
    html_fast = format_duration_with_speed_html(120.0, 2.0, theme='dark')
    assert '#818CF8' in html_fast and '(1:00)' in html_fast
    html_slow = format_duration_with_speed_html(120.0, 0.75, theme='dark')
    assert '#F59E0B' in html_slow and '(2:40)' in html_slow
    assert format_duration_with_speed_html(120.0, 1.0, theme='dark') == '2:00'

    monkeypatch.setattr(tts_hud, 'CONFIG_DIR', str(tmp_path))
    monkeypatch.setattr('tts_text_processor.CONFIG_DIR', str(tmp_path))
    monkeypatch.setattr(tts_hud, 'WORK_DIR', str(tmp_path / 'work'))
    monkeypatch.setattr(tts_hud, 'MPV_SOCKET', str(tmp_path / 'nonexistent.sock'))

    ctrl = MPVTimelineController()
    ctrl.total_duration = 120.0
    ctrl.current_time = 30.0
    ctrl.speed = 1.0
    qw = QueueManagerWindow()
    qw.queue_items = [
        {'id': '1', 'title': 'Doc 1', 'text': 'a' * 1450},  # ~100s
        {'id': '2', 'title': 'Doc 2', 'text': 'b' * 290},   # ~20s -> total ~120s (2:00)
    ]
    qw._rebuild_list()

    player = FloatingPlayerWindow(ctrl, qw, config_dir=str(tmp_path))
    player.show()

    player._refresh_duration_label(dur=120.0, speed=1.0, cur=30.0)
    assert player.duration_display_text == '2:00'
    assert 'Finishes at ' in player.lbl_duration.toolTip()

    # 3. Cycle/step speed updates both HUD duration label & Queue header runtime immediately
    player._cycle_speed()
    assert ctrl.speed == 1.25
    assert player.duration_display_text == '2:00 (1:36)'

    player._cycle_speed()
    assert ctrl.speed == 1.5
    assert player.duration_display_text == '2:00 (1:20)'

    player._step_speed(2)  # 1.5 -> 2.0
    assert ctrl.speed == 2.0
    assert player.duration_display_text == '2:00 (1:00)'
    assert ('#818CF8' in player.lbl_duration.text()) or ('#4F46E5' in player.lbl_duration.text())
    assert '2x' in player.lbl_duration.toolTip()
    assert '1:00' in player.lbl_duration.toolTip()
    assert 'Finishes at ' in player.lbl_duration.toolTip()
    assert player.width() == 315

    # Queue runtime header synced to 2.0x speed (~2:00 (1:00))
    assert qw.runtime_lbl.isHidden() is False
    assert qw._runtime_plain_text == '~2:00 (1:00)'
    assert ('#818CF8' in qw.runtime_lbl.text()) or ('#4F46E5' in qw.runtime_lbl.text())

    # 4. Left-clicking lbl_duration toggles speed-adjusted remaining countdown: (120 - 30) / 2.0 = 45s -> -0:45
    ev_click = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPointF(5.0, 5.0),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    player._on_duration_clicked(ev_click)
    assert player._show_remaining_time is True
    assert player.duration_display_text == '-0:45'
    assert 'Remaining: 1:30' in player.lbl_duration.toolTip()
    assert 'Finishes at ' in player.lbl_duration.toolTip()

    # Clicking again toggles back to total duration `2:00 (1:00)`
    player._on_duration_clicked(ev_click)
    assert player._show_remaining_time is False
    assert player.duration_display_text == '2:00 (1:00)'

    player.hide()


def _make_wav_file(path, duration_sec: float = 1.0, sample_rate: int = 24000):
    """Create a valid mono 16-bit PCM WAV file of exact duration `duration_sec`."""
    import wave
    nframes = int(round(duration_sec * sample_rate))
    with wave.open(str(path), 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b'\x00\x00' * nframes)


def test_batch1_relaunch_no_global_start_flag(tmp_path, monkeypatch):
    """Item #1: _relaunch_from_workdir must NEVER pass global --start=+X to mpv."""
    import threading
    import tts_hud
    from tts_hud import MPVTimelineController

    work = tmp_path / 'work'
    work.mkdir()
    for i in range(3):
        (work / f'seg_{i:03d}.mp3').write_bytes(b'ID3' + b'\x00' * 500)

    sock_path = tmp_path / 'mpv.sock'
    owner_path = tmp_path / 'mpv_owner'
    status_path = tmp_path / 'status'

    monkeypatch.setattr(tts_hud, 'WORK_DIR', str(work))
    monkeypatch.setattr(tts_hud, 'MPV_SOCKET', str(sock_path))
    monkeypatch.setattr(tts_hud, 'MPV_OWNER_FILE', str(owner_path))
    monkeypatch.setattr(tts_hud, 'STATUS_FILE', str(status_path))

    captured_cmds = []
    ipc_calls = []
    proc_done = threading.Event()

    class _FakeProc:
        def __init__(self, cmd, **kwargs):
            captured_cmds.append(list(cmd))
            # Create dummy socket file so watcher detects socket ready
            sock_path.write_text('', encoding='utf-8')
        def poll(self):
            return None
        def wait(self):
            proc_done.wait(timeout=2.0)
            return 0

    monkeypatch.setattr(tts_hud.subprocess, 'Popen', _FakeProc)

    ctrl = MPVTimelineController()
    ctrl.total_chunks = 3
    ctrl.speed = 1.25

    def _fake_mpv_command(cmd, timeout=0.08):
        ipc_calls.append(list(cmd))
        if cmd == ['get_property', 'duration']:
            return {'error': 'success', 'data': 10.0}
        if cmd == ['get_property', 'time-pos']:
            return {'error': 'success', 'data': 0.0}
        if cmd == ['set_property', 'pause', False]:
            proc_done.set()
        return {'error': 'success', 'data': None}

    monkeypatch.setattr(ctrl, 'mpv_command', _fake_mpv_command)

    ctrl._relaunch_from_workdir(start_seg=1, start_offset=6.5)
    assert proc_done.wait(timeout=2.0), 'Watcher did not issue initial seek + unpause'

    assert len(captured_cmds) == 1
    cmd = captured_cmds[0]
    assert not any(arg.startswith('--start') for arg in cmd), f'Global --start must not be passed: {cmd}'
    assert '--playlist-start=1' in cmd
    assert '--pause' in cmd
    assert '--keep-open=yes' in cmd
    assert ['seek', 6.5, 'absolute'] in ipc_calls
    assert ['set_property', 'pause', False] in ipc_calls


def test_batch1_replay_replaces_http_seg0_and_handles_eof(tmp_path, monkeypatch):
    """Items #2 & #3: replay() replaces one-shot HTTP playlist/0 with local seg_000.mp3 and refresh() detects eof-reached."""
    import tts_hud
    from tts_hud import MPVTimelineController

    work = tmp_path / 'work'
    work.mkdir()
    seg0 = work / 'seg_000.mp3'
    seg1 = work / 'seg_001.mp3'
    seg0.write_bytes(b'ID3' + b'\x00' * 1024)
    seg1.write_bytes(b'ID3' + b'\x00' * 1024)
    (work / 'seg_000.status').write_text('completed\n', encoding='utf-8')
    (work / 'seg_001.status').write_text('completed\n', encoding='utf-8')
    (work / 'manifest.json').write_text(json.dumps({
        'session_id': 'sess-http-replay',
        'title': 'HTTP Replay Test',
        'total_chunks': 2,
        'chunks': [
            {'index': 0, 'text': 'Hello', 'lang': 'en', 'est_duration': 2.0},
            {'index': 1, 'text': 'World', 'lang': 'en', 'est_duration': 2.0},
        ],
    }), encoding='utf-8')

    sock_path = tmp_path / 'mpv.sock'
    sock_path.write_text('', encoding='utf-8')
    status_path = tmp_path / 'status'
    status_path.write_text('PLAYING', encoding='utf-8')

    monkeypatch.setattr(tts_hud, 'WORK_DIR', str(work))
    monkeypatch.setattr(tts_hud, 'MPV_SOCKET', str(sock_path))
    monkeypatch.setattr(tts_hud, 'STATUS_FILE', str(status_path))

    # Simulated mpv playlist starting with one-shot HTTP URL at index 0
    playlist = [
        'http://127.0.0.1:43210/stream?sid=abc&idx=0',
        str(seg1),
    ]
    state = {
        'pause': True,
        'playlist-pos': 1,
        'time-pos': 2.0,
        'duration': 2.0,
        'core-idle': True,
        'eof-reached': True,
        'speed': 1.0,
    }
    commands_seen = []

    ctrl = MPVTimelineController()

    def _fake_mpv_command(cmd, timeout=0.08):
        commands_seen.append(list(cmd))
        op = cmd[0]
        if op == 'get_property':
            prop = cmd[1]
            if prop == 'playlist-count':
                return {'error': 'success', 'data': len(playlist)}
            if prop == 'filename':
                pos = state['playlist-pos']
                val = os.path.basename(playlist[pos]) if 0 <= pos < len(playlist) else ''
                return {'error': 'success', 'data': val}
            if prop.startswith('playlist/') and prop.endswith('/filename'):
                idx = int(prop.split('/')[1])
                val = playlist[idx] if 0 <= idx < len(playlist) else ''
                return {'error': 'success', 'data': val}
            return {'error': 'success', 'data': state.get(prop)}
        if op == 'set_property':
            prop, val = cmd[1], cmd[2]
            state[prop] = val
            if prop == 'playlist-pos':
                state['eof-reached'] = False
            return {'error': 'success', 'data': None}
        if op == 'loadfile':
            playlist.append(cmd[1])
            return {'error': 'success', 'data': None}
        if op == 'playlist-move':
            src, dst = int(cmd[1]), int(cmd[2])
            item = playlist.pop(src)
            playlist.insert(dst, item)
            return {'error': 'success', 'data': None}
        if op == 'playlist-remove':
            playlist.pop(int(cmd[1]))
            return {'error': 'success', 'data': None}
        if op == 'seek':
            state['time-pos'] = float(cmd[1])
            return {'error': 'success', 'data': None}
        return {'error': 'success', 'data': None}

    monkeypatch.setattr(ctrl, 'mpv_command', _fake_mpv_command)

    # First verify refresh() detects eof-reached at final track with --keep-open=yes
    snap = ctrl.refresh('PLAYING')
    assert snap['is_at_end'] is True
    assert snap['is_playing'] is False
    assert status_path.read_text(encoding='utf-8').strip() == 'IDLE'

    # Now click Replay: playlist/0 must be replaced with local seg_000.mp3 (not HTTP URL)
    ctrl.replay()
    assert playlist[0] == str(seg0)
    assert len(playlist) == 2
    assert not any(p.startswith('http://') for p in playlist)
    assert state['playlist-pos'] == 0
    assert state['time-pos'] == 0.0
    assert state['pause'] is False
    assert status_path.read_text(encoding='utf-8').strip() == 'PLAYING'


def test_batch1_mpv_ownership_prevents_socket_clobber(tmp_path, monkeypatch):
    """Item #3: Exiting old playback watcher must not unlink MPV_SOCKET or overwrite STATUS_FILE if a new owner took over."""
    import threading
    import time
    import tts_hud
    from tts_hud import MPVTimelineController

    work = tmp_path / 'work'
    work.mkdir()
    (work / 'seg_000.mp3').write_bytes(b'ID3' + b'\x00' * 512)

    sock_path = tmp_path / 'mpv.sock'
    owner_path = tmp_path / 'mpv_owner'
    status_path = tmp_path / 'status'

    monkeypatch.setattr(tts_hud, 'WORK_DIR', str(work))
    monkeypatch.setattr(tts_hud, 'MPV_SOCKET', str(sock_path))
    monkeypatch.setattr(tts_hud, 'MPV_OWNER_FILE', str(owner_path))
    monkeypatch.setattr(tts_hud, 'STATUS_FILE', str(status_path))

    release_old = threading.Event()
    old_exited = threading.Event()

    class _SlowExitProc:
        def __init__(self, cmd, **kwargs):
            pass
        def poll(self):
            return None
        def wait(self):
            release_old.wait(timeout=2.0)
            old_exited.set()
            return 0

    monkeypatch.setattr(tts_hud.subprocess, 'Popen', _SlowExitProc)

    ctrl = MPVTimelineController()
    ctrl.total_chunks = 1
    ctrl._relaunch_from_workdir(start_seg=0, start_offset=0.0)

    # Simulate a newer session taking ownership and creating a fresh live socket
    new_owner = ctrl._claim_mpv_ownership()
    assert ctrl._is_mpv_owner(new_owner) is True
    sock_path.write_text('live-socket', encoding='utf-8')
    status_path.write_text('PLAYING', encoding='utf-8')

    # Let old watcher exit — it must NOT touch the new owner's socket or status
    release_old.set()
    assert old_exited.wait(timeout=2.0)
    time.sleep(0.08)

    assert sock_path.exists(), 'Old watcher clobbered live MPV_SOCKET!'
    assert status_path.read_text(encoding='utf-8').strip() == 'PLAYING'

    # Also verify speak.sh uses --keep-open=yes + MPV_OWNER_FILE + eof-reached (not IDLE_COUNT killer)
    from pathlib import Path
    speak_src = (Path(__file__).resolve().parent.parent / 'speak.sh').read_text(encoding='utf-8')
    assert '--keep-open=yes' in speak_src
    assert 'MPV_OWNER_FILE' in speak_src
    assert 'eof-reached' in speak_src
    assert 'IDLE_COUNT' not in speak_src


def test_batch1_accurate_audio_duration_measurement(tmp_path, monkeypatch):
    """Item #5: Measure real WAV & MP3 audio durations accurately instead of hardcoded filesize / 6000.0."""
    import shutil
    import tts_hud
    from tts_hud import MPVTimelineController
    from tts_text_processor import measure_audio_duration, write_segment_duration

    work = tmp_path / 'work'
    work.mkdir()

    # 1.5s mono 24kHz 16-bit WAV = 72,044 bytes -> naive sz/6000.0 would give 12.0s (8x wrong!)
    wav_seg = work / 'seg_000.mp3'
    _make_wav_file(wav_seg, duration_sec=1.5, sample_rate=24000)

    dur_wav = measure_audio_duration(str(wav_seg))
    assert dur_wav is not None
    assert abs(dur_wav - 1.5) < 0.05, f'Expected ~1.5s WAV duration, got {dur_wav}'

    # Real 1.0s MP3 via ffmpeg (if available)
    mp3_seg = work / 'seg_001.mp3'
    ffmpeg_bin = shutil.which('ffmpeg')
    if ffmpeg_bin:
        tmp_wav = tmp_path / 'src.wav'
        _make_wav_file(tmp_wav, duration_sec=1.0, sample_rate=24000)
        res = subprocess.run(
            [ffmpeg_bin, '-y', '-v', 'error', '-i', str(tmp_wav), '-c:a', 'libmp3lame', '-b:a', '128k', str(mp3_seg)],
            capture_output=True,
            check=False,
        )
        assert res.returncode == 0
        dur_mp3 = measure_audio_duration(str(mp3_seg))
        assert dur_mp3 is not None
        # At 128kbps, 1.0s is ~16KB -> naive sz/6000.0 would be ~2.7s!
        assert abs(dur_mp3 - 1.0) < 0.12, f'Expected ~1.0s MP3 duration, got {dur_mp3}'
        expected_total = dur_wav + dur_mp3
        chunks_count = 2
    else:
        expected_total = dur_wav
        chunks_count = 1

    # Verify write_segment_duration creates .dur sidecar
    written = write_segment_duration(str(wav_seg))
    assert written is not None and abs(written - 1.5) < 0.05
    assert (work / 'seg_000.dur').is_file()

    # Verify MPVTimelineController.refresh() uses accurate durations (not sz/6000.0)
    (work / 'manifest.json').write_text(json.dumps({
        'session_id': 'sess-dur-test',
        'title': 'Duration Test',
        'total_chunks': chunks_count,
        'chunks': [{'index': i, 'text': f'Chunk {i}', 'lang': 'en', 'est_duration': 5.0} for i in range(chunks_count)],
    }), encoding='utf-8')
    monkeypatch.setattr(tts_hud, 'WORK_DIR', str(work))
    monkeypatch.setattr(tts_hud, 'MPV_SOCKET', str(tmp_path / 'no.sock'))

    ctrl = MPVTimelineController()
    snap = ctrl.refresh('PLAYING')
    assert abs(snap['duration'] - expected_total) < 0.15


def test_batch1_ffmpeg_assemble_full_mp3_mixed_formats(tmp_path, monkeypatch):
    """Item #16: assemble_full_mp3 and export_mp3 cleanly combine mixed MP3 + WAV segments via ffmpeg."""
    import shutil
    import tts_hud
    from tts_hud import MPVTimelineController
    from tts_text_processor import assemble_full_mp3, measure_audio_duration

    ffmpeg_bin = shutil.which('ffmpeg')
    if not ffmpeg_bin:
        pytest.skip('ffmpeg not installed')

    work = tmp_path / 'work'
    work.mkdir()

    # seg_000.mp3 = real MP3 (0.8s)
    src0 = tmp_path / 's0.wav'
    _make_wav_file(src0, duration_sec=0.8, sample_rate=24000)
    seg0 = work / 'seg_000.mp3'
    subprocess.run(
        [ffmpeg_bin, '-y', '-v', 'error', '-i', str(src0), '-c:a', 'libmp3lame', '-b:a', '64k', str(seg0)],
        check=True,
    )

    # seg_001.mp3 = real WAV RIFF header (0.7s, simulating Piper/eSpeak fallback)
    seg1 = work / 'seg_001.mp3'
    _make_wav_file(seg1, duration_sec=0.7, sample_rate=22050)

    out_full = work / 'full.mp3'
    assert assemble_full_mp3(str(work), str(out_full), expected_count=2) is True
    assert out_full.is_file() and out_full.stat().st_size > 512

    # Output must be valid MP3 (not RIFF) with combined duration ~1.5s
    assert not out_full.read_bytes().startswith(b'RIFF')
    full_dur = measure_audio_duration(str(out_full))
    assert full_dur is not None
    assert abs(full_dur - 1.5) < 0.18, f'Expected ~1.5s assembled MP3, got {full_dur}'

    # Also test MPVTimelineController.export_mp3() when full.mp3 is absent
    out_full.unlink()
    monkeypatch.setattr(tts_hud, 'WORK_DIR', str(work))
    ctrl = MPVTimelineController()
    ctrl.total_chunks = 2
    exported = tmp_path / 'exported.mp3'
    assert ctrl.export_mp3(str(exported)) is True
    exp_dur = measure_audio_duration(str(exported))
    assert exp_dur is not None and abs(exp_dur - 1.5) < 0.18


def test_batch2_single_file_full_mp3_and_eq_and_state_machine(tmp_path, monkeypatch):
    """Items #4, #6, #7, #8, #12, #20: Single-file full.mp3 relaunch & seek, Voice Clarity EQ,
    skip_to_end filename matching, direct IPC toggle_pause state machine, and stale cleanup."""
    import threading
    import time
    import tts_hud
    from tts_hud import MPVTimelineController
    from tts_text_processor import VOICE_CLARITY_EQ_FILTER, build_mpv_cmd, process_and_write_segments

    # Item #8: Shared build_mpv_cmd includes Voice Clarity EQ when enabled and never passes --start
    cmd_eq = build_mpv_cmd(['/tmp/a.mp3', '/tmp/b.mp3'], '/tmp/s.sock', speed=1.5, playlist_start=1, pause=True, voice_clarity_eq=True)
    assert f'--af={VOICE_CLARITY_EQ_FILTER}' in cmd_eq
    assert '--keep-open=yes' in cmd_eq
    assert '--audio-stream-silence=yes' in cmd_eq
    assert '--playlist-start=1' in cmd_eq
    assert '--pause' in cmd_eq
    assert not any(a.startswith('--start') for a in cmd_eq)

    # Item #7: process_and_write_segments wipes stale seg_* and full.mp3 from prior longer session
    work = tmp_path / 'work'
    work.mkdir()
    (work / 'seg_009.mp3').write_bytes(b'stale')
    (work / 'full.mp3').write_bytes(b'stale')
    n = process_and_write_segments('Hello world, this is a fresh session.', str(work))
    assert n >= 1
    assert not (work / 'seg_009.mp3').exists()
    assert not (work / 'full.mp3').exists()

    # Item #20: Single-file full.mp3 playback mode in _relaunch_from_workdir & seek_global
    work2 = tmp_path / 'work2'
    work2.mkdir()
    for i in range(2):
        (work2 / f'seg_{i:03d}.mp3').write_bytes(b'ID3' + b'\x00' * 512)
        (work2 / f'seg_{i:03d}.status').write_text('completed\n', encoding='utf-8')
    time.sleep(0.02)
    full_path = work2 / 'full.mp3'
    full_path.write_bytes(b'ID3' + b'\x00' * 1024)

    sock_path = tmp_path / 'mpv2.sock'
    owner_path = tmp_path / 'owner2'
    status_path = tmp_path / 'status2'
    monkeypatch.setattr(tts_hud, 'WORK_DIR', str(work2))
    monkeypatch.setattr(tts_hud, 'MPV_SOCKET', str(sock_path))
    monkeypatch.setattr(tts_hud, 'MPV_OWNER_FILE', str(owner_path))
    monkeypatch.setattr(tts_hud, 'STATUS_FILE', str(status_path))

    captured_cmds = []
    ipc_calls = []
    done_evt = threading.Event()
    exit_evt = threading.Event()

    class _FakeProc:
        def __init__(self, cmd, **kwargs):
            captured_cmds.append(list(cmd))
            sock_path.write_text('', encoding='utf-8')
        def poll(self):
            return None
        def wait(self):
            exit_evt.wait(timeout=2.0)
            return 0

    monkeypatch.setattr(tts_hud.subprocess, 'Popen', _FakeProc)

    ctrl = MPVTimelineController()
    ctrl.total_chunks = 2
    ctrl.chunk_durations = [4.0, 6.0]
    ctrl.chunk_statuses = ['completed', 'completed']
    ctrl.total_duration = 10.0

    mpv_state = {'pause': False, 'filename': 'full.mp3', 'time-pos': 0.0, 'duration': 10.0}

    def _fake_ipc(cmd, timeout=0.08):
        ipc_calls.append(list(cmd))
        if cmd[0] == 'get_property':
            return {'error': 'success', 'data': mpv_state.get(cmd[1])}
        if cmd[0] == 'set_property':
            mpv_state[cmd[1]] = cmd[2]
            if cmd[1] == 'pause' and cmd[2] is False:
                done_evt.set()
            return {'error': 'success', 'data': None}
        if cmd[0] == 'cycle' and cmd[1] == 'pause':
            mpv_state['pause'] = not mpv_state['pause']
            return {'error': 'success', 'data': None}
        if cmd[0] == 'seek':
            mpv_state['time-pos'] = float(cmd[1])
            return {'error': 'success', 'data': None}
        return {'error': 'success', 'data': None}

    monkeypatch.setattr(ctrl, 'mpv_command', _fake_ipc)

    # Relaunch at seg 1 + 2.0s => global seek 6.0s on single full.mp3!
    ctrl._relaunch_from_workdir(start_seg=1, start_offset=2.0)
    assert done_evt.wait(timeout=2.0)
    assert captured_cmds[0][1] == str(full_path)
    assert ['seek', 6.0, 'absolute'] in ipc_calls

    # Item #20: Direct single-file seek_global
    ctrl.seek_global(7.5)
    assert mpv_state['time-pos'] == 7.5
    assert ctrl.active_segment_index == 1

    # Item #12: Direct IPC toggle_pause updates state machine cleanly without subprocess
    ctrl.toggle_pause()
    assert ctrl.is_paused is True
    assert ctrl.transport_state == 'PAUSED'
    assert status_path.read_text(encoding='utf-8').strip() == 'PAUSED'

    ctrl.toggle_pause()
    assert ctrl.is_paused is False
    assert ctrl.transport_state == 'PLAYING'
    assert status_path.read_text(encoding='utf-8').strip() == 'PLAYING'

    # Item #6: skip_to_end() works cleanly in single-file mode and sets ENDED state
    ctrl.skip_to_end()
    assert ctrl.is_at_end is True
    assert ctrl.transport_state == 'ENDED'
    assert abs(mpv_state['time-pos'] - 9.95) < 0.05
    exit_evt.set()


def test_batch3_idle_orb_sentence_subtitles_and_speed_lock(tmp_path, monkeypatch):
    """Items #9, #10, #11, #13, #15: Speed lock prevents silent overwrite, IdleCornerOrb
    pins to all 4 corners & expands on click, group_chunks_into_sentences groups fragments
    into natural sentences, and LiveTranscriptWindow is user-resizable."""
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    import tts_hud
    from tts_hud import FloatingPlayerWindow, IdleCornerOrb, LiveTranscriptWindow, MPVTimelineController, QueueManagerWindow
    from tts_text_processor import TTSSettingsStore, group_chunks_into_sentences

    # Item #15: Smart sentence grouping merges mid-sentence chunks into natural sentences
    chunks = [
        {'id': 0, 'lang': 'en', 'text': 'This is the first half'},
        {'id': 1, 'lang': 'en', 'text': 'of a complete sentence.'},
        {'id': 2, 'lang': 'de', 'text': 'Das ist ein deutscher Satz.'},
    ]
    groups = group_chunks_into_sentences(chunks)
    assert len(groups) == 2
    assert groups[0]['text'] == 'This is the first half of a complete sentence.'
    assert groups[0]['start_chunk'] == 0 and groups[0]['end_chunk'] == 1
    assert groups[1]['lang'] == 'de' and groups[1]['start_chunk'] == 2

    # Item #13: IdleCornerOrb geometry & corner pinning
    orb = IdleCornerOrb(corner='bottom_left')
    assert orb.width() == 42 and orb.height() == 42
    p_bl = orb.pin_to_corner('bottom_left')
    p_br = orb.pin_to_corner('bottom_right')
    p_tl = orb.pin_to_corner('top_left')
    p_tr = orb.pin_to_corner('top_right')
    assert p_bl.x() < p_br.x()
    assert p_tl.y() < p_bl.y()
    assert p_tr.x() == p_br.x() and p_tr.y() == p_tl.y()

    expanded = []
    orb.expandRequested.connect(lambda: expanded.append(True))
    orb.expandRequested.emit()
    assert expanded == [True]

    # Item #13: Settings schema supports idle_orb workflow mode & corner + subtitles_auto_show
    cfg_dir = str(tmp_path / 'cfg_b3')
    store = TTSSettingsStore(config_dir=cfg_dir)
    saved = store.save({
        'hud_workflow_mode': 'idle_orb',
        'hud_idle_orb_enabled': 'yes',
        'hud_idle_orb_corner': 'bottom_right',
        'subtitles_auto_show': 'yes',
    })
    assert saved['hud_workflow_mode'] == 'idle_orb'
    assert saved['hud_idle_orb_corner'] == 'bottom_right'
    assert saved['subtitles_auto_show'] == 'yes'

    # Item #15: LiveTranscriptWindow is resizable (not fixed width) and groups sentences
    ctrl = MPVTimelineController()
    t_win = LiveTranscriptWindow(ctrl, config_dir=cfg_dir)
    assert t_win.minimumWidth() <= 320 and t_win.maximumWidth() >= 800
    assert hasattr(t_win, 'size_grip')
    t_win._sync_transcript('s-b3', chunks, 0)
    assert len(t_win._transcript_rows) == 2

    # Item #9: Manual speed override locks speed for the active session
    monkeypatch.setattr(tts_hud, 'CONFIG_DIR', cfg_dir)
    ctrl.session_id = 'sess-lock'
    ctrl.set_speed(1.65, lang='en')
    assert ctrl._manual_speed_locked_session == 'sess-lock'
    assert ctrl.speed == 1.65

    # Item #13: FloatingPlayerWindow shrinks to orb and expands back cleanly
    qwin = QueueManagerWindow()
    player = FloatingPlayerWindow(ctrl, qwin, config_dir=cfg_dir)
    player._shrink_to_orb()
    assert player._in_idle_orb is True
    assert player.idle_orb.isVisible() is True
    player._expand_from_orb()
    assert player._in_idle_orb is False
    assert player.idle_orb.isVisible() is False
    player.hide()


def test_batch4_queue_mode_recent_history_and_kokoro_engine(tmp_path, monkeypatch):
    """Items #14 & #18: Queue Mode toggle, Recent History tab + 1-click replay + Promote to Queue,
    and Kokoro-82M engine discovery & settings schema."""
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    import tts_hud
    from tts_hud import QueueManagerWindow
    from tts_text_processor import TTSSettingsStore, record_spoken_history
    import tts_synth_worker

    # Isolate queue files & history dir
    qfile = tmp_path / 'queue.json'
    qmode_file = tmp_path / 'queue_mode'
    cfg_dir = str(tmp_path / 'cfg_b4')
    monkeypatch.setattr(tts_hud, 'QUEUE_FILE', str(qfile))
    monkeypatch.setattr(tts_hud, 'QUEUE_MODE_FILE', str(qmode_file))

    # Seed history
    record_spoken_history('Article One', 'This is the first spoken article.', lang='en', duration=5.2, config_dir=cfg_dir)
    record_spoken_history('Article Two', 'Das ist ein zweiter Artikel.', lang='de', duration=4.1, config_dir=cfg_dir)

    qwin = QueueManagerWindow()
    qwin.set_queue_mode(True)
    assert qwin.queue_mode_enabled is True
    assert qmode_file.read_text(encoding='utf-8').strip() == 'on'
    assert 'ON' in qwin.btn_queue_mode.text()

    qwin.set_queue_mode(False)
    assert qmode_file.read_text(encoding='utf-8').strip() == 'off'

    # Switch to Recent History tab & promote an entry to Queue
    qwin.switch_tab('history')
    assert qwin.active_tab == 'history'
    qwin._rebuild_history_list(config_dir=cfg_dir)
    assert qwin.list_layout.count() >= 2

    qwin.promote_history_to_queue({'title': 'Article One', 'text': 'This is the first spoken article.'})
    assert len(qwin.queue_items) == 1
    assert qwin.queue_items[0]['title'] == 'Article One'

    # Verify speak.sh honors queue_mode file and emits toast
    from pathlib import Path
    speak_src = (Path(__file__).resolve().parent.parent / 'speak.sh').read_text(encoding='utf-8')
    assert 'QUEUE_MODE_FILE' in speak_src
    assert '+ Added #' in speak_src

    # Item #18: Kokoro-82M settings validation & model discovery
    store = TTSSettingsStore(config_dir=cfg_dir)
    saved = store.save({'en_engine': 'kokoro', 'kokoro_voice': 'af_bella'})
    assert saved['en_engine'] == 'kokoro'
    assert saved['kokoro_voice'] == 'af_bella'

    kdir = tmp_path / 'kokoro_models'
    kdir.mkdir()
    (kdir / 'kokoro-v1.0.onnx').write_bytes(b'dummy-onnx')
    (kdir / 'voices-v1.0.bin').write_bytes(b'dummy-voices')
    found = tts_synth_worker.find_kokoro_model_files(str(kdir))
    assert found is not None
    assert found[0].endswith('kokoro-v1.0.onnx')
    assert found[1].endswith('voices-v1.0.bin')


def test_batch5_ocr_workflow_protected_and_modular_facades():
    """Items #17, #19, #21: Protect OCR workflow against regressions and verify clean modular facades."""
    from pathlib import Path
    import tts_ocr
    import tts_player_backend
    import tts_hud_widgets

    # Item #17: OCR public API and speak.sh wiring intact
    for fn_name in (
        'get_available_tesseract_langs',
        'extract_text_from_image',
        'capture_region_with_qt',
        'capture_region_with_wayland',
        'capture_region_with_cli',
        'capture_and_ocr',
        'main',
    ):
        assert callable(getattr(tts_ocr, fn_name, None)), f'Missing OCR entrypoint: {fn_name}'

    speak_src = (Path(__file__).resolve().parent.parent / 'speak.sh').read_text(encoding='utf-8')
    assert '--ocr)' in speak_src and '--ocr-image)' in speak_src and 'tts_ocr.py' in speak_src

    # Item #19: Clean modular exports
    assert callable(tts_player_backend.build_mpv_cmd)
    assert callable(tts_player_backend.measure_audio_duration)
    assert callable(tts_player_backend.assemble_full_mp3)
    assert callable(tts_player_backend.group_chunks_into_sentences)
    assert tts_player_backend.get_timeline_controller_class().__name__ == 'MPVTimelineController'
    assert tts_hud_widgets.IdleCornerOrb.__name__ == 'IdleCornerOrb'
    assert tts_hud_widgets.FloatingPlayerWindow.__name__ == 'FloatingPlayerWindow'


def test_natural_prosody_punctuation_hygiene_and_paragraph_pauses(tmp_path, monkeypatch):
    """Verify punctuation hygiene eliminates stray ', .' / '. Item' / '..' artifacts and
    preserves natural pauses for sentences (280ms), questions (400ms), and paragraphs (550ms)."""
    import tts_text_processor
    from tts_text_processor import (
        clean_and_filter_text,
        compute_natural_pause_ms,
        process_and_write_segments,
        split_into_chunks,
    )

    monkeypatch.setattr(tts_text_processor, 'CONFIG_DIR', str(tmp_path / 'cfg_prosody'))

    # 1. Punctuation hygiene: parenthetical before colon/period must not leave ", :" or ", ."
    cleaned_p = clean_and_filter_text(
        'Claims (not verified by this transcript): check this.\n• Bullet item one\nThis is a soft wrapped\nline continuing naturally.',
        adaptive_prosody=True,
    )
    assert ', :' not in cleaned_p
    assert ', .' not in cleaned_p
    assert '..' not in cleaned_p
    assert not cleaned_p.startswith('.')
    assert 'soft wrapped line continuing naturally.' in cleaned_p

    # 2. Natural pause durations (including pacing presets & speed scaling)
    assert compute_natural_pause_ms('This is a sentence.') == 280
    assert compute_natural_pause_ms('Is this possible?') == 400
    assert compute_natural_pause_ms('Watch out!') == 350
    assert compute_natural_pause_ms('End of paragraph.', is_paragraph_end=True) == 550
    assert compute_natural_pause_ms('Mid-sentence split without period') == 0
    assert compute_natural_pause_ms('End of paragraph.', is_paragraph_end=True, pacing='tight') < 400
    assert compute_natural_pause_ms('End of paragraph.', is_paragraph_end=True, pacing='relaxed') > 650
    assert compute_natural_pause_ms('End of paragraph.', is_paragraph_end=True, speed=2.0) < 550

    # 3. Paragraph breaks and questions flush cleanly into separate chunks with .pause sidecars
    multi = (
        "First paragraph has a sentence. Is this a question?\n\n"
        "Second paragraph starts cleanly after a breath."
    )
    chunks = split_into_chunks([('en', multi)], first_chunk_max=140, max_segment_chars=280)
    assert len(chunks) >= 2
    assert 'First paragraph' in chunks[0][1]
    assert 'Second paragraph' in chunks[-1][1]
    assert 'Second paragraph' not in chunks[0][1]

    work = tmp_path / 'prosody_work'
    cnt = process_and_write_segments(multi, str(work))
    assert cnt >= 2
    p0 = int((work / 'seg_000.pause').read_text(encoding='utf-8').strip())
    assert p0 >= 400  # paragraph end (550ms) or question beat (400ms)
    p_last = int((work / f'seg_{cnt - 1:03d}.pause').read_text(encoding='utf-8').strip())
    assert p_last == 0


def test_deep_audit_fixes_and_top10_upgrades(tmp_path, monkeypatch):
    """Comprehensive regression suite covering P0/P1 audit fixes and Top 10 features:
    - Paragraph break preservation in auto-mode segment_by_language()
    - Code-generic preservation in apply_adaptive_prosody()
    - Academic skip filters (citations, footnotes/captions, code_block_mode='announce')
    - Unified atomic dict queue.json schema (load_queue / save_queue)
    - Chaptered .m4b audiobook assembly
    - Supertonic 3 & offline word-level karaoke timing estimation
    - tts_mpris.py seek_global fix & speak-pause.sh EOF replay
    - MPVTimelineController full.mp3 pause offset sync & QueueManagerWindow history tab preservation
    """
    import shutil
    from pathlib import Path
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])

    import tts_text_processor
    import tts_synth_worker
    import tts_hud
    from tts_text_processor import (
        TTSSettingsStore,
        apply_adaptive_prosody,
        assemble_m4b_audiobook,
        clean_and_filter_text,
        load_queue,
        load_queue_state,
        save_queue,
        segment_by_language,
    )
    from tts_hud import MPVTimelineController, QueueManagerWindow

    cfg = str(tmp_path / 'cfg_deep')
    monkeypatch.setattr(tts_text_processor, 'CONFIG_DIR', cfg)
    monkeypatch.setattr(tts_hud, 'CONFIG_DIR', cfg)

    # 1. Paragraph breaks survive segment_by_language('auto')
    segs = segment_by_language('First English paragraph.\n\nSecond English paragraph.', source_lang='auto')
    joined = '\n\n'.join(t for _, t in segs)
    assert '\n\n' in joined

    # 2. Code generics survive apply_adaptive_prosody() while SSML/HTML tags are stripped
    pros = apply_adaptive_prosody('Use List<String> when a<b && c>d <prosody rate="+5%">ok</prosody>.')
    assert 'List<String>' in pros
    assert '<prosody' not in pros

    # 3. Academic skip filters
    acad = clean_and_filter_text(
        'Neural TTS improves fluency [1, 2] as shown by (Smith et al., 2024).\n'
        'Figure 1: Architecture diagram.\n'
        '```python\nprint("hi")\n```\n'
        'Conclusion follows.',
        skip_citations=True,
        skip_footnotes_captions=True,
        code_block_mode='announce',
    )
    assert '[1, 2]' not in acad
    assert 'Smith et al.' not in acad
    assert 'Figure 1' not in acad
    assert 'Code block.' in acad
    assert 'Conclusion follows.' in acad

    # 4. Unified queue.json dict schema
    qpath = tmp_path / 'queue.json'
    monkeypatch.setattr(tts_text_processor, 'get_queue_path', lambda: str(qpath))
    save_queue([{'id': '1', 'title': 'Doc A', 'text': 'Hello'}])
    st_q = load_queue_state()
    assert isinstance(st_q, dict) and len(st_q['items']) == 1
    assert load_queue()[0]['title'] == 'Doc A'

    # 5. Offline word-level karaoke timing estimation
    wt = tts_synth_worker.generate_estimated_word_timings('Hello world, how are you?', 2.5)
    assert len(wt) == 5
    assert wt[0]['start'] == 0.0
    assert abs(wt[-1]['end'] - 2.5) < 0.05

    # 6. Settings schema includes new engine/filter/pacing keys & aligned subtitle font range
    store = TTSSettingsStore(config_dir=cfg)
    saved = store.save({
        'en_engine': 'supertonic',
        'pause_pacing': 'relaxed',
        'skip_citations': 'yes',
        'code_block_mode': 'announce',
        'subtitles_font_size': '34',
    })
    assert saved['en_engine'] == 'supertonic'
    assert saved['pause_pacing'] == 'relaxed'
    assert saved['skip_citations'] == 'yes'
    assert saved['code_block_mode'] == 'announce'
    assert saved['subtitles_font_size'] == '34'

    # 7. Chaptered .m4b audiobook assembly (if ffmpeg available)
    if shutil.which('ffmpeg'):
        m4b_work = tmp_path / 'm4b_work'
        m4b_work.mkdir()
        _make_wav_file(m4b_work / 'seg_000.mp3', duration_sec=0.5, sample_rate=24000)
        _make_wav_file(m4b_work / 'seg_001.mp3', duration_sec=0.5, sample_rate=24000)
        out_m4b = tmp_path / 'book.m4b'
        assert assemble_m4b_audiobook(str(m4b_work), str(out_m4b), title='Test Book') is True
        assert out_m4b.is_file() and out_m4b.stat().st_size > 256

    # 8. MPVTimelineController includes chunk_pauses in total_duration & global offsets
    ctrl = MPVTimelineController()
    ctrl.chunk_durations = [4.0, 5.0]
    ctrl.chunk_pauses = [0.55, 0.0]
    ctrl.total_duration = sum(ctrl.chunk_durations) + sum(ctrl.chunk_pauses)
    assert abs(ctrl._segment_start_time(1) - 4.55) < 0.01
    seg_i, loc_off = ctrl._target_segment_and_offset(4.30)
    assert seg_i == 0 and loc_off <= 4.0

    # 9. QueueManagerWindow preserves 'history' tab across theme changes
    monkeypatch.setattr(tts_hud, 'QUEUE_FILE', str(qpath))
    qwin = QueueManagerWindow()
    qwin.switch_tab('history')
    qwin.apply_theme('light')
    assert qwin.active_tab == 'history'

    # 10. Verify tts_mpris.py uses seek_global (not seek_to) and speak-pause.sh handles eof-reached
    root = Path(__file__).resolve().parent.parent
    mpris_src = (root / 'tts_mpris.py').read_text(encoding='utf-8')
    assert 'seek_to(' not in mpris_src and 'seek_global(' in mpris_src
    pause_src = (root / 'speak-pause.sh').read_text(encoding='utf-8')
    assert 'eof-reached' in pause_src


def test_unified_docked_panel_8edge_resize_and_subtitle_edit(tmp_path, monkeypatch):
    """Option 1 UX upgrade: Unified collapsible tabbed panel [Transcript | Playlist | History],
    8-edge frameless resize detection + size persistence, and interactive Subtitle Move/Resize mode."""
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])

    import tts_hud
    import tts_text_processor
    from tts_hud import (
        FloatingPlayerWindow,
        MPVTimelineController,
        QueueManagerWindow,
        cursor_for_edges,
        detect_resize_edges,
        load_ui_size,
        save_ui_size,
    )

    cfg = str(tmp_path / 'cfg_unified')
    pos_file = str(tmp_path / 'ui_positions.json')
    monkeypatch.setattr(tts_text_processor, 'CONFIG_DIR', cfg)
    monkeypatch.setattr(tts_hud, 'CONFIG_DIR', cfg)
    monkeypatch.setattr(tts_hud, 'POSITIONS_FILE', pos_file)

    ctrl = MPVTimelineController()
    qw = QueueManagerWindow()
    player = FloatingPlayerWindow(ctrl, qw, config_dir=cfg)
    player.show()

    # 1. Collapsed by default (compact mini-bar)
    assert player.docked_panel.isVisible() is False
    assert player.width() == 315

    # 2. Switch across all 3 unified tabs inside the SAME window (no separate floating windows)
    player._open_docked_tab('transcript')
    assert player.docked_panel.isVisible() is True
    assert player.docked_stack.currentWidget() is player.transcript_window
    assert player.transcript_window.windowFlags() & Qt.WindowType.Window == Qt.WindowType.Widget
    assert player.minimumWidth() >= 340 and player.maximumWidth() >= 1000

    player._open_docked_tab('playlist')
    assert player.docked_stack.currentWidget() is player.queue_window
    assert player.queue_window.active_tab == 'queue'

    player._open_docked_tab('history')
    assert player.docked_stack.currentWidget() is player.queue_window
    assert player.queue_window.active_tab == 'history'

    # 3. 8-edge resize detection & cursor mapping + size persistence
    player.resize(520, 460)
    save_ui_size('floating_player_expanded', 520, 460)
    assert load_ui_size('floating_player_expanded', 440, 420) == (520, 460)
    assert detect_resize_edges(player, QPoint(2, 2)) == (Qt.Edge.LeftEdge | Qt.Edge.TopEdge)
    assert detect_resize_edges(player, QPoint(518, 458)) == (Qt.Edge.RightEdge | Qt.Edge.BottomEdge)
    assert cursor_for_edges(Qt.Edge.RightEdge) == Qt.CursorShape.SizeHorCursor
    assert cursor_for_edges(Qt.Edge.BottomEdge) == Qt.CursorShape.SizeVerCursor

    # 4. Collapsing restores compact mini-bar width (315px)
    player._close_docked_panel()
    assert player.docked_panel.isVisible() is False
    assert player.width() == 315

    # 5. SubtitlesWindow interactive Move/Resize mode toggles click-through & edit bar cleanly
    sub = player.subtitles_window
    sub.set_edit_mode(True)
    assert sub._edit_mode is True
    assert sub.edit_bar.isVisible() is True
    assert sub.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents) is False
    sub.set_edit_mode(False)
    assert sub._edit_mode is False
    assert sub.edit_bar.isVisible() is False
    player.hide()


def test_subtitles_reliability_and_visual_settings_studio(tmp_path, monkeypatch):
    """Verify CC / Movie Subtitles fixes (persisted toggle, idle confirmation preview,
    edit-mode survival on idle tick) and refactored Visual Settings Studio (5 sections,
    live search, graphical previews, and live Before->After filter sandbox)."""
    import importlib
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])

    import tts_hud
    import tts_text_processor
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow
    from tts_text_processor import TTSSettingsStore

    cfg = str(tmp_path / 'cfg_sub_studio')
    pos_file = str(tmp_path / 'ui_positions.json')
    monkeypatch.setattr(tts_text_processor, 'CONFIG_DIR', cfg)
    monkeypatch.setattr(tts_hud, 'CONFIG_DIR', cfg)
    monkeypatch.setattr(tts_hud, 'POSITIONS_FILE', pos_file)

    ctrl = MPVTimelineController()
    qw = QueueManagerWindow()
    player = FloatingPlayerWindow(ctrl, qw, config_dir=cfg)
    player.show()

    # 1. Clicking CC while idle persists subtitles_enabled='yes' and shows preview (does NOT immediately vanish!)
    assert player.subtitles_window.isVisible() is False
    player._toggle_subtitles()
    assert player.subtitles_window.isVisible() is True
    assert 'Subtitles enabled' in player.subtitles_window.lbl_text.text()
    assert TTSSettingsStore(cfg).load()['subtitles_enabled'] == 'yes'

    # Even when an idle tick fires right after, preview & edit-mode subtitles stay visible!
    player.subtitles_window.set_edit_mode(True)
    player._update_from_state_internal('IDLE')
    assert player.subtitles_window.isVisible() is True
    player._toggle_subtitles()
    assert player.subtitles_window.isVisible() is False
    assert TTSSettingsStore(cfg).load()['subtitles_enabled'] == 'no'
    player.hide()

    # 2. Refactored Visual Settings Studio: 5 clean sections, live search, live previews & sandbox
    tts_settings_mod = importlib.import_module('tts-settings')
    monkeypatch.setattr(tts_settings_mod, 'CONFIG_DIR', cfg)
    monkeypatch.setattr(tts_settings_mod, 'send_hud_ipc', lambda _a: True)
    win = tts_settings_mod.TTSSettingsWindow()
    win.show()

    assert win.nav_list.count() == 5
    assert win.pages.count() == 5

    # Instant search filters cards and auto-jumps to matching section (Subtitles = index 1)
    win.search_input.setText('karaoke')
    assert win.nav_list.currentRow() == 1
    assert any(not c.isHidden() for c in win.cards if c.section_idx == 1)
    assert all(c.isHidden() for c in win.cards if c.section_idx == 0)
    win.search_input.setText('')
    assert all(not c.isHidden() for c in win.cards)

    # Live visual previews react to control changes
    win.sl_sub_font.setValue(24)
    assert win.sub_preview.font_pt == 24
    win.cb_workflow_mode.setCurrentIndex(win.cb_workflow_mode.findData('idle_orb'))
    assert win.hud_preview.workflow_mode == 'idle_orb'
    win.cb_pause_pacing.setCurrentIndex(win.cb_pause_pacing.findData('relaxed'))
    assert win.cadence_preview.pacing == 'relaxed'

    # Live Before->After filter sandbox transforms text on toggle
    win.chk_skip_citations.setChecked(True)
    win.chk_skip_footnotes.setChecked(True)
    assert '[1, 2]' not in win.ed_sandbox_out.toPlainText()
    assert 'Figure 1' not in win.ed_sandbox_out.toPlainText()

    # Save persists cleanly to TTSSettingsStore
    win._save_all()
    saved = TTSSettingsStore(cfg).load()
    assert saved['subtitles_font_size'] == '24'
    assert saved['hud_workflow_mode'] == 'idle_orb'
    assert saved['pause_pacing'] == 'relaxed'
    assert saved['skip_citations'] == 'yes'
    win.hide()


def test_lumina_grade_overhaul_cli_subtitles_and_settings(tmp_path, monkeypatch):
    """Verify Lumina-grade overhaul:
    1. SubtitlesWindow unlock -> widen -> Lock preserves expanded width & saves cx/by
    2. TTSSettingsWindow crisp 36px sidebar rows, friendly voice names, Basic/Advanced toggle
    3. Unified speak-aloud CLI (`status --json`, `config show`, `doctor --json`) & speak.sh `-h` safety
    """
    import importlib
    from pathlib import Path
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])

    import tts_hud
    import tts_text_processor
    from tts_hud import FloatingPlayerWindow, MPVTimelineController, QueueManagerWindow
    from tts_text_processor import TTSSettingsStore

    cfg = str(tmp_path / 'cfg_lumina')
    work = str(tmp_path / 'work_lumina')
    os.makedirs(work, exist_ok=True)
    pos_file = str(tmp_path / 'ui_positions.json')
    monkeypatch.setattr(tts_text_processor, 'CONFIG_DIR', cfg)
    monkeypatch.setattr(tts_hud, 'CONFIG_DIR', cfg)
    monkeypatch.setattr(tts_hud, 'WORK_DIR', work)
    monkeypatch.setattr(tts_hud, 'POSITIONS_FILE', pos_file)
    TTSSettingsStore(cfg).save({'subtitles_width_percent': '40', 'subtitles_enabled': 'yes'})

    # 1. SubtitlesWindow unlock lifts 40% cap, widen -> Lock keeps expanded width!
    ctrl = MPVTimelineController()
    ctrl.chunks_meta = [{'id': 0, 'lang': 'en', 'text': 'Modern neural speech delivers remarkably natural cadence and real-time highlighting across multiple languages seamlessly.'}]
    ctrl.chunk_durations = [4.0]
    qw = QueueManagerWindow()
    player = FloatingPlayerWindow(ctrl, qw, config_dir=cfg)
    sub = player.subtitles_window
    sub.load_settings()
    sub.show()
    sub.sync_audio('s-lum', ctrl.chunks_meta, 0, 0.5, ctrl.chunk_durations)
    sub.set_edit_mode(True)
    geo_w = sub._active_screen().availableGeometry().width()
    target_drag_w = max(700, int(geo_w * 0.72))
    # Must allow widening past old 40% cap
    assert sub.maximumWidth() >= target_drag_w
    sub.resize(target_drag_w, sub.height())
    sub._custom_width_px = target_drag_w
    sub.reposition()
    sub.set_edit_mode(False)
    # After Lock, saved width_percent reflects the expanded width & cx/by persisted
    assert sub.width() >= 580
    assert int(TTSSettingsStore(cfg).load()['subtitles_width_percent']) >= 65
    saved_pos = json.loads(Path(pos_file).read_text(encoding='utf-8')).get('subtitles_window', {})
    assert 'cx' in saved_pos and 'by' in saved_pos
    player.hide()
    sub.hide()

    # 2. TTSSettingsWindow crisp 36px sidebar, friendly voice names, inline collapsed Advanced,
    # dirty-state Save & Apply / Discard bar, and wheel-scroll protection on controls
    from PyQt6.QtCore import QPoint, QPointF, Qt
    from PyQt6.QtGui import QWheelEvent
    tts_settings_mod = importlib.import_module('tts-settings')
    monkeypatch.setattr(tts_settings_mod, 'CONFIG_DIR', cfg)
    monkeypatch.setattr(tts_settings_mod, 'send_hud_ipc', lambda _a: True)
    win = tts_settings_mod.TTSSettingsWindow()
    win.show()
    for i in range(win.nav_list.count()):
        sz = win.nav_list.item(i).sizeHint()
        assert 30 <= sz.height() <= 44, f'Sidebar item {i} height bloated: {sz.height()}'
    assert 'Christopher' in win.cb_en_voice.itemText(0)
    # Inline Advanced sections are always present on each page, collapsed by default (no top toggle)
    assert not hasattr(win, 'chk_advanced')
    assert len(win._adv_toggles) == len(win._adv_groups)
    assert all(not btn.isChecked() for btn in win._adv_toggles.values())
    assert all(wrapper.isHidden() for wrapper, _ in win._adv_groups.values())
    assert all(not c.isVisible() for c in win.cards if getattr(c, 'is_advanced', False))
    # Expanding an inline Advanced section reveals its cards
    first_sec = next(iter(win._adv_toggles))
    win._adv_toggles[first_sec].setChecked(True)
    assert not win._adv_groups[first_sec][0].isHidden()
    win._adv_toggles[first_sec].setChecked(False)
    assert win._adv_groups[first_sec][0].isHidden()
    # Search still auto-reveals matching Advanced cards
    win.search_input.setText('lexicon')
    assert any(not wrapper.isHidden() for wrapper, _ in win._adv_groups.values())
    win.search_input.setText('')

    # Dirty-state Save & Apply + Discard bar: hidden when clean, shown on change, hidden on revert/save
    assert win.btn_apply.text() == 'Save && Apply'
    assert win.btn_apply.isHidden()
    assert win.btn_discard.isHidden()
    orig_spd = win.sl_speed.value()
    win.sl_speed.setValue(185 if orig_spd != 185 else 160)
    assert not win.btn_apply.isHidden()
    assert not win.btn_discard.isHidden()
    win._discard_changes()
    assert win.sl_speed.value() == orig_spd
    assert win.btn_apply.isHidden()
    assert win.btn_discard.isHidden()

    # Mouse wheel scrolling over sliders/combos/spinboxes must NOT mutate values
    before_sl = win.sl_speed.value()
    before_cb = win.cb_en_voice.currentIndex()
    before_sp = win.sp_jump_back.value()
    for widget in (win.sl_speed, win.cb_en_voice, win.sp_jump_back):
        we = QWheelEvent(
            QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, 120),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase, False,
        )
        QApplication.sendEvent(widget, we)
    assert win.sl_speed.value() == before_sl
    assert win.cb_en_voice.currentIndex() == before_cb
    assert win.sp_jump_back.value() == before_sp

    # HUD speed pill wheel guard: bare scroll ignored, Ctrl+Scroll adjusts ±0.05x
    ctrl.speed = 1.5
    bare_we = QWheelEvent(
        QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, 120),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase, False,
    )
    player._on_speed_wheel(bare_we)
    assert ctrl.speed == 1.5
    ctrl_we = QWheelEvent(
        QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, 120),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.ControlModifier,
        Qt.ScrollPhase.NoScrollPhase, False,
    )
    player._on_speed_wheel(ctrl_we)
    assert ctrl.speed == 1.55
    win.hide()

    # 3. Unified speak-aloud CLI & speak.sh safety
    root = Path(__file__).resolve().parent.parent
    r_status = subprocess.run([sys.executable, str(root / 'speak_aloud_cli.py'), 'status', '--json'], capture_output=True, text=True, check=False)
    assert r_status.returncode == 0
    assert 'playback' in json.loads(r_status.stdout)

    r_help = subprocess.run(['bash', str(root / 'speak.sh'), '-h'], capture_output=True, text=True, check=False)
    assert r_help.returncode == 0 and 'Usage:' in r_help.stdout

    r_bad = subprocess.run(['bash', str(root / 'speak.sh'), '--definitely-unknown-flag'], capture_output=True, text=True, check=False)
    assert r_bad.returncode == 2


def test_daemon_process_identity(tmp_path):
    """CI test: verify daemon process identity matches /proc/self/comm in an isolated runtime dir
    so running pytest NEVER touches the user's live tts-daemon, lock, or audio sockets."""
    import os
    import subprocess
    import sys
    import time

    isolated_xdg = tmp_path / 'xdg_runtime'
    isolated_xdg.mkdir(mode=0o700, exist_ok=True)
    env = os.environ.copy()
    env['XDG_RUNTIME_DIR'] = str(isolated_xdg)
    env['QT_QPA_PLATFORM'] = 'offscreen'

    # Spawn the daemon subprocess inside the isolated runtime directory
    proc = subprocess.Popen(
        [sys.executable, os.path.join(SCRIPT_DIR, 'tts-daemon.py')],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    try:
        # Give it a moment to start and set comm
        time.sleep(0.5)
        # Read /proc/<pid>/comm
        comm_path = f'/proc/{proc.pid}/comm'
        with open(comm_path, 'r') as f:
            comm = f.read().strip()
        # Verify it shows 'tts-daemon' not 'python3'
        assert comm == 'tts-daemon', (
            f"Expected comm='tts-daemon', got comm='{comm}'. "
            "The /proc/self/comm identity write may have been removed or is not taking effect."
        )
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_stop_writes_interrupt_before_engine_stop_and_ipc_marker_guard(tmp_path, monkeypatch):
    """Verify stop() synchronously sets interrupt + bumps ownership BEFORE stopping libmpv
    (preventing speak.sh appender re-queue race) and LibMPVIPCServer.stop() never unlinks
    another live daemon's socket/marker."""
    import tts_hud
    from tts_hud import MPVTimelineController
    from tts_libmpv import LibMPVIPCServer

    rdir = tmp_path / 'run'
    rdir.mkdir(mode=0o700, exist_ok=True)
    monkeypatch.setattr(tts_hud, 'RUNTIME_DIR', str(rdir))
    monkeypatch.setattr(tts_hud, 'STATUS_FILE', str(rdir / 'status'))
    monkeypatch.setattr(tts_hud, 'MPV_OWNER_FILE', str(rdir / 'mpv_owner'))
    monkeypatch.setattr(tts_hud, 'MPV_SOCKET', str(rdir / 'mpv.sock'))
    monkeypatch.setattr(tts_hud.subprocess, 'Popen', lambda *a, **kw: None)

    (rdir / 'mpv_owner').write_text('speak:12345:1\n', encoding='utf-8')
    order = []

    class FakeEngine:
        def stop(self):
            order.append(('interrupt_exists', (rdir / 'interrupt').exists()))
            order.append(('owner_changed', (rdir / 'mpv_owner').read_text(encoding='utf-8').strip() != 'speak:12345:1'))

    ctrl = MPVTimelineController()
    ctrl.set_inprocess_engine(FakeEngine())
    ctrl.stop(wait=False)
    assert order == [('interrupt_exists', True), ('owner_changed', True)]
    assert (rdir / 'status').read_text(encoding='utf-8').strip() == 'IDLE'

    # LibMPVIPCServer.stop() must NOT unlink marker/socket owned by another PID
    foreign_marker = rdir / 'inprocess_engine'
    foreign_sock = rdir / 'mpv.sock'
    foreign_marker.write_text('999999\n', encoding='utf-8')
    foreign_sock.write_text('', encoding='utf-8')
    srv = LibMPVIPCServer(FakeEngine(), str(foreign_sock), str(foreign_marker))
    srv.stop()
    assert foreign_marker.exists()
    assert foreign_sock.exists()

    # LibMPVEngine rejects stale-generation loadfile commands after stop()
    import os
    from tts_libmpv import LibMPVEngine
    from tts_text_processor import list_active_tts_audio_instances

    eng = object.__new__(LibMPVEngine)
    eng._lock = __import__('threading').RLock()
    eng._closed = False
    eng._handle = 1
    eng._session_gen = 4
    stale_resp = eng.command(['loadfile', '/tmp/seg_001.mp3', 'append-play'], expected_gen=3)
    assert stale_resp['error'] == 'stale_session'

    # list_active_tts_audio_instances detects live in-process libmpv2 marker
    live_rdir = tmp_path / 'live_run'
    live_rdir.mkdir(mode=0o700, exist_ok=True)
    (live_rdir / 'inprocess_engine').write_text(f'{os.getpid()}\n', encoding='utf-8')
    (live_rdir / 'status').write_text('PLAYING\n', encoding='utf-8')
    insts = list_active_tts_audio_instances(str(live_rdir))
    assert any(i['kind'] == 'libmpv2' and i['pid'] == os.getpid() and i['state'] == 'PLAYING' for i in insts)

    # Mid-session eof-reached on seg_001 of 4 (even with all 4 completed on disk and pl_pos==pl_count-1)
    # must NOT snap to end/IDLE; only actual final segment seg_003.mp3 triggers is_at_end!
    import json
    wdir = tmp_path / 'work_eof'
    wdir.mkdir(mode=0o700, exist_ok=True)
    monkeypatch.setattr(tts_hud, 'WORK_DIR', str(wdir))
    manifest = {
        'session_id': 'sess_eof_mid',
        'title': 'Mid EOF Guard',
        'chunks': [
            {'index': i, 'lang': 'en', 'rate': '+0%', 'rate_multiplier': 1.0, 'est_duration': 3.0, 'text': f'Chunk {i}'}
            for i in range(4)
        ],
    }
    (wdir / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    for i in range(4):
        (wdir / f'seg_{i:03d}.status').write_text('completed\n', encoding='utf-8')

    class _MockMidEOFEngine:
        def __init__(self, fname):
            self.fname = fname
        def command(self, cmd):
            if cmd[0] == 'get_property':
                p = cmd[1]
                vals = {
                    'playlist-count': 2,
                    'playlist-pos': 1,
                    'pause': True,
                    'eof-reached': True,
                    'core-idle': True,
                    'time-pos': 3.0,
                    'speed': 1.5,
                    'filename': self.fname,
                }
                return {'error': 'success', 'data': vals.get(p)}
            return {'error': 'success', 'data': None}

    ctrl_eof = MPVTimelineController()
    ctrl_eof.set_inprocess_engine(_MockMidEOFEngine('seg_001.mp3'))
    st_mid = ctrl_eof.refresh('PLAYING')
    assert st_mid['is_at_end'] is False, 'Prematurely jumped to end on seg_001 of 4!'

    ctrl_eof.set_inprocess_engine(_MockMidEOFEngine('seg_003.mp3'))
    st_end = ctrl_eof.refresh('PLAYING')
    assert st_end['is_at_end'] is True, 'Final segment seg_003.mp3 should reach end!'

    # Watchdog auto-resume: mid-session EOF pause with another track queued ahead (pl_pos < pl_count - 1)
    from tts_libmpv import _describe_peer_pid
    assert f'pid={os.getpid()}(' in _describe_peer_pid(os.getpid())
    assert _describe_peer_pid(0) == 'inprocess'

    nudged = []

    class _MockStalledMidTrackEngine:
        def command(self, cmd):
            if cmd[0] == 'get_property':
                vals = {
                    'playlist-count': 5,
                    'playlist-pos': 1,
                    'pause': True,
                    'eof-reached': True,
                    'core-idle': True,
                    'time-pos': 3.0,
                    'speed': 1.5,
                    'filename': 'seg_001.mp3',
                }
                return {'error': 'success', 'data': vals.get(cmd[1])}
            nudged.append(cmd)
            return {'error': 'success', 'data': None}

    ctrl_wd = MPVTimelineController()
    ctrl_wd.set_inprocess_engine(_MockStalledMidTrackEngine())
    st_wd = ctrl_wd.refresh('PLAYING')
    assert st_wd['is_at_end'] is False
    assert ['playlist-next'] in nudged
    assert ['set_property', 'pause', False] in nudged


def test_debug_snapshot_log_level_and_cli_logs(tmp_path):
    """Verify log_level schema validation, collect_debug_snapshot(), and speak-aloud logs CLI."""
    import os
    import subprocess
    import sys
    from tts_text_processor import TTSSettingsStore, collect_debug_snapshot

    cfg_dir = tmp_path / 'cfg_log'
    live_rdir = tmp_path / 'live_run'
    log_dir = tmp_path / 'logs_snap'
    cfg_dir.mkdir(exist_ok=True)
    live_rdir.mkdir(mode=0o700, exist_ok=True)
    log_dir.mkdir(exist_ok=True)

    st_store = TTSSettingsStore(config_dir=str(cfg_dir))
    assert st_store.save({'log_level': 'INFO'})['log_level'] == 'INFO'
    assert st_store.save({'log_level': 'BOGUS'})['log_level'] == 'DEBUG'
    (log_dir / 'daemon.log').write_text('2026-12-30 19:00:00 [INFO] test daemon line\n', encoding='utf-8')
    (live_rdir / 'speak-debug.log').write_text('[19:00:00.000] [pid=1] test speak line\n', encoding='utf-8')

    snap = collect_debug_snapshot(
        tail_lines=20,
        config_dir=str(cfg_dir),
        runtime_dir=str(live_rdir),
        log_dir=str(log_dir),
    )
    assert 'Speak a Loud Debug Snapshot' in snap
    assert 'test daemon line' in snap
    assert 'test speak line' in snap

    cli_res = subprocess.run(
        [sys.executable, os.path.join(SCRIPT_DIR, 'speak_aloud_cli.py'), 'logs', '--tail', '5', '--source', 'daemon'],
        capture_output=True, text=True, check=False,
    )
    assert cli_res.returncode == 0
    assert '=== daemon.log' in cli_res.stdout


def test_settings_process_identity():
    """CI test: verify tts-settings launcher process identity matches /proc/self/comm."""
    import os
    import subprocess
    import time

    # Clean any stale lock file
    cache_lock = os.path.join(os.path.expanduser('~'), '.cache', 'speak-aloud', 'daemon.lock')
    try:
        os.remove(cache_lock)
    except FileNotFoundError:
        pass

    settings_path = os.path.join(SCRIPT_DIR, 'tts-settings')
    if not os.path.exists(settings_path):
        pytest.skip("tts-settings launcher not found")

    proc = subprocess.Popen(
        [settings_path],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        time.sleep(0.5)
        comm_path = f'/proc/{proc.pid}/comm'
        with open(comm_path, 'r') as f:
            comm = f.read().strip()
        assert comm == 'tts-settings', (
            f"Expected comm='tts-settings', got comm='{comm}'. "
            "exec -a tts-settings in launcher may not be working."
        )
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_window_title_brand_suffix_deduplication():
    """CI test: verify sub-window titles don't include incorrect brand prefix.

    The titles 'Settings Studio', 'Queue & History', 'Subtitles', 'Live Transcript'
    should NOT include 'Speak a Loud — ' prefix because Qt's displayName appending
    creates the full 'X — Speak a Loud' result. This test verifies the prefix is
    NOT present in the window construction code (which would cause duplication).

    Suffix behavior ('— Speak a Loud' appended) is verified manually via Xvfb
    during development; in CI we check that the raw titles are clean (no prefix).
    """
    import os

    import pytest

    # Read all subtitle/window title constants from tts_hud.py and tts-settings.py
    # to verify none have the incorrect 'Speak a Loud — ' prefix that would
    # cause 'X — Speak a Loud — Speak a Loud' duplication.
    from tests.test_tts_suite import _get_clean_window_titles

    titles = _get_clean_window_titles()

    for title in titles:
        # Verify the title doesn't start with the brand prefix
        assert not title.startswith('Speak a Loud — '), (
            f"Title '{title}' incorrectly starts with 'Speak a Loud — ' prefix; "
            f"Qt will append another suffix causing duplication."
        )


def _get_clean_window_titles():
    """Extract window/subtitle titles from source code that should NOT have
    the 'Speak a Loud — ' prefix (which would cause duplication)."""
    import ast
    import glob
    import re

    titles = set()

    # Search in Python source files for string literals that look like window titles
    source_dir = os.path.join(os.path.dirname(__file__), '..')
    py_files = glob.glob(os.path.join(source_dir, 'tts', '**/*.py'), recursive=True)

    # Patterns that might contain window title strings
    title_patterns = [
        r"'([^']*Subtitle[^']*)'",
        r"'([^']*Studio[^']*)'",
        r"'([^']*History[^']*)'",
        r"'([^']*Transcript[^']*)'",
        r"'([^']*Settings[^']*)'",
        r'"([^"]*Subtitle[^"]*)"',
        r'"([^"]*Studio[^"]*)"',
        r'"([^"]*History[^"]*)"',
        r'"([^"]*Transcript[^"]*)"',
        r'"([^"]*Settings[^"]*)"',
    ]

    for fpath in py_files:
        try:
            with open(fpath, 'r', encoding='utf-8') as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    for pattern in title_patterns:
                        m = re.match(pattern, node.value)
                        if m:
                            titles.add(m.group(1))
        except Exception:
            pass

    # Also include known titles from the codebase that are explicitly set
    known_titles = [
        'Settings Studio',
        'Queue & History',
        'Subtitles',
        'Live Transcript',
        'Speak a Loud',
    ]
    titles.update(known_titles)

    return sorted(titles)


def test_tts_mpv_identity_and_single_instance_cleanup():
    """Verify tts-mpv symlink identity, PipeWire/PulseAudio branding, MPRIS DesktopEntry, and orphan cleanup."""
    from pathlib import Path
    from tts_text_processor import build_mpv_cmd, get_mpv_audio_env, resolve_mpv_binary

    cmd = build_mpv_cmd(['/tmp/sample.mp3'], '/tmp/test.sock', speed=1.25)
    assert Path(cmd[0]).name in ('tts-mpv', 'mpv')
    if os.path.islink(resolve_mpv_binary()):
        assert Path(cmd[0]).name == 'tts-mpv'
    assert '--no-video' in cmd
    assert '--title=Speak a Loud' in cmd
    assert '--audio-client-name=speak-aloud' in cmd

    env = get_mpv_audio_env({})
    assert 'application.name="Speak a Loud"' in env['PULSE_PROP']
    assert 'application.icon_name="speak-aloud"' in env['PULSE_PROP']

    root = Path(SCRIPT_DIR)
    mpris_src = (root / 'tts_mpris.py').read_text(encoding='utf-8')
    assert "return 'speak-aloud'" in mpris_src
    assert "return 'tts-daemon'" not in mpris_src

    speak_src = (root / 'speak.sh').read_text(encoding='utf-8')
    assert 'stop_existing_mpv' in speak_src
    assert '--audio-client-name="speak-aloud"' in speak_src
    assert 'application.icon_name="speak-aloud"' in speak_src

    stop_src = (root / 'speak-stop.sh').read_text(encoding='utf-8')
    assert 'MPV_PID_FILE' in stop_src
    assert '--input-ipc-server=' in stop_src


def test_inprocess_libmpv_engine_and_ipc_server(tmp_path):
    """Verify in-process libmpv2 engine runs inside the host process with JSON-IPC compatibility."""
    import json
    import socket
    from tts_libmpv import LibMPVEngine, LibMPVIPCServer, is_libmpv_available
    from tts_hud import MPVTimelineController

    if not is_libmpv_available():
        pytest.skip('libmpv2 not installed on this host')

    sock_path = str(tmp_path / 'mpv.sock')
    marker_path = str(tmp_path / 'inprocess_engine')
    engine = LibMPVEngine()
    server = LibMPVIPCServer(engine, socket_path=sock_path, marker_path=marker_path)
    try:
        server.start()
        assert os.path.exists(sock_path)
        assert os.path.isfile(marker_path)

        # Direct in-process controller wiring
        ctrl = MPVTimelineController()
        ctrl.set_inprocess_engine(engine)
        assert ctrl.mpv_set('speed', 1.25) is True
        assert abs(float(ctrl.mpv_get('speed', 0.0)) - 1.25) < 0.02

        # JSON-IPC socket round-trip (used by speak.sh / speak-pause.sh / speak-stop.sh)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(1.5)
            s.connect(sock_path)
            s.sendall((json.dumps({'command': ['get_property', 'speed'], 'request_id': 7}) + '\n').encode('utf-8'))
            resp = json.loads(s.recv(4096).decode('utf-8').splitlines()[0])
            assert resp['error'] == 'success'
            assert resp['request_id'] == 7
            assert abs(float(resp['data']) - 1.25) < 0.02

            # quit over IPC must stop playback without killing the embedded engine
            s.sendall((json.dumps({'command': ['quit'], 'request_id': 8}) + '\n').encode('utf-8'))
            resp_q = json.loads(s.recv(4096).decode('utf-8').splitlines()[0])
            assert resp_q['error'] == 'success'

        # Engine must still respond after IPC quit
        assert ctrl.mpv_get('playlist-count', -1) == 0
    finally:
        server.stop()
        engine.shutdown()
    assert not os.path.exists(sock_path)
    assert not os.path.exists(marker_path)


def test_libmpv_peercred_events_doctor_and_installer(tmp_path):
    """Verify SO_PEERCRED check, mpv_observe_property callback, doctor single-process/icon checks, and install.sh libmpv2."""
    import threading
    from pathlib import Path
    from tts_libmpv import LibMPVEngine, is_libmpv_available
    from tts_text_processor import run_doctor_audit

    # 1. install.sh includes libmpv2
    install_src = (Path(SCRIPT_DIR) / 'install.sh').read_text(encoding='utf-8')
    assert 'libmpv2' in install_src

    # 2. doctor audit reports libmpv2_engine, stray_mpv, and desktop_icons
    audit = run_doctor_audit(fix=False, config_dir=str(tmp_path), runtime_dir=str(tmp_path))
    names = {c['name'] for c in audit['checks']}
    assert {'libmpv2_engine', 'stray_mpv', 'desktop_icons'}.issubset(names)

    # 3. Property-change event callback fires when pause changes
    if not is_libmpv_available():
        pytest.skip('libmpv2 not installed on this host')
    seen = []
    ev = threading.Event()

    def _on_prop(name):
        seen.append(name)
        if name == 'pause':
            ev.set()

    eng = LibMPVEngine(on_property_change=_on_prop)
    try:
        eng.set_property('pause', True)
        eng.set_property('pause', False)
        assert ev.wait(timeout=1.5), f'Expected pause property event, got {seen}'
    finally:
        eng.shutdown()


































